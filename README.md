# Visu.AI.l Atelier

Self-hosted web studio for AI image generation via [reAPI](https://reapi.ai): consistent start frames and reference images with presets, multi-reference editing and exact output sizes.

The full concept (German) is in [docs/concept.md](docs/concept.md).

## Status

Build phase 1 is done:

- Projects: create new ones or pick any existing folder in the base folder; missing subfolders are added.
- Gallery with cached thumbnails.
- User interface in English, German and Turkish.
- Public hand-over folder `webtemp` for reference images: random tokens, expiry, automatic cleanup, access log.
- Docker image and docker-compose file.

Image generation (GPT Image 2.6) follows in build phase 2.

## How it works

reAPI accepts reference images only as public HTTPS URLs. The Atelier copies the chosen references into `BASE_DIR/_webtemp/<token>/ref-01.png` and hands reAPI a link like `https://atelier.example.com/webtemp/<token>/ref-01.png`.

- A token has 256 bits of randomness and is new for every job.
- Files are named `ref-01.png`, `ref-02.jpg`, … so no project or file names leave the NAS.
- Only PNG, JPEG and WebP are served, by GET or HEAD only. There is no directory listing; anything else under `/webtemp` answers 404.
- Links stop working after `WEBTEMP_TTL_MINUTES` (default 60). A background job deletes expired folders every minute and at startup.
- Every request to `/webtemp` is logged (time, IP, first 8 characters of the token, file, status, client). The settings page shows the last 50.

Everything else needs a login through Authelia in front of the app. The app itself has no login.

## Folders

```
<BASE_DIR>/
  _webtemp/       temporary public copies for reAPI, deleted automatically
  <Project>/
    Eingang/      new results, not yet named
    Referenzen/   sheets and approved reference images
    Bilder/       named, saved results
    _original/    unprocessed originals from the model
    _meta/        one JSON file per image
```

Folder names inside a project can be changed in `.env`. Folders whose names start with `_ . @ #` are never shown as projects (this also hides Synology's `@eaDir` and `#recycle`).

## Running with Docker

1. Copy the example configuration and fill it in:

   ```bash
   cp .env.example .env
   ```

   | Variable | Meaning |
   |---|---|
   | `HOST_BASE_DIR` | Host path of the NAS share with the projects |
   | `HOST_DATA_DIR` | Host path on the local disk for database and thumbnails (not on the NAS: SQLite locking over SMB/NFS is unreliable) |
   | `PUID`, `PGID` | User and group that own the files on the NAS share |
   | `APP_PUBLISH` | Where the port is published, e.g. `127.0.0.1:8080` |
   | `ATELIER_SUBNET` | Subnet of the app's Docker network, default `172.30.80.0/24`; change it only if it overlaps another network |
   | `PUBLIC_BASE_URL` | Public HTTPS address of the app |
   | `REAPI_API_KEY` | reAPI key (needed from build phase 2 on) |
   | `WEBTEMP_TTL_MINUTES` | Lifetime of public reference links, default 60 |

   `BASE_DIR` and `DATA_DIR` stay at `/atelier/base` and `/atelier/data`: these are the mount points inside the container.

2. Create the data folder and give it to the app user:

   ```bash
   sudo mkdir -p /opt/visuail-atelier/data && sudo chown 1000:1000 /opt/visuail-atelier/data
   ```

3. Build and start:

   ```bash
   docker compose up -d --build
   ```

4. Check:

   ```bash
   curl -fsS http://127.0.0.1:8080/healthz
   ```

   The answer is `{"status":"ok"}`.

The app refuses to start if `BASE_DIR` is missing or not writable, for example when the NAS share is not mounted.

### Security: publish the port only to the proxy

The app trusts Authelia for the login. Never publish the port on all interfaces (`0.0.0.0`); bind it to `127.0.0.1` or to the Docker network that NPMplus uses. Otherwise the interface is reachable without login.

## Reverse proxy (NPMplus) and Authelia

Create a proxy host for your subdomain in NPMplus with HTTPS, pointing to the published port, with Authelia in front.

Authelia needs one exception: `/webtemp/` must be reachable without login, because reAPI fetches the reference images from there. The rule for `/webtemp/` must come **before** the general rule:

```yaml
access_control:
  rules:
    - domain: 'atelier.example.com'
      resources:
        - '^/webtemp/.*$'
      policy: bypass
    - domain: 'atelier.example.com'
      policy: two_factor
```

The access log shows the real client IP: NPMplus sends it in `X-Forwarded-For`, and the app accepts that header only from its own Docker network (`ATELIER_SUBNET`), which is where requests through the published port come from. If NPMplus reaches the app another way, for example over a shared Docker network, set `FORWARDED_ALLOW_IPS` to that network's subnet.

### Install as an app

In Edge or Chrome, open the Atelier and choose "Install app". It then gets its own window and a desktop icon. The manifest is requested with credentials, so it works behind Authelia.

## First test

1. Open the Atelier, create a project and put an image into its `Referenzen` folder.
2. Open **Settings**, choose the image under "Test public link" and create a test link.
3. Open the link in a private browser window: it must load without login.
4. Open the Atelier itself in a private window: it must show the Authelia login.
5. Check whether CrowdSec AppSec blocks the request. The access log on the settings page shows every request with its status.

A real reAPI job with the link as reference (about $0.01) follows in build phase 2.

## Development

Requires Python 3.13.

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e '.[dev]'
```

```bash
.venv/bin/pytest
```

Run locally with a `.env` whose `BASE_DIR` and `DATA_DIR` point to local folders:

```bash
.venv/bin/uvicorn visuail_atelier.main:create_app --factory --reload
```
