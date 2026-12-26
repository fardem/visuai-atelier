# Visu.AI Atelier

Self-hosted web studio for AI image and video generation via [reAPI](https://reapi.ai), [kie.ai](https://kie.ai) and [BeatAPI](https://beatapi.io). It keeps reference images and results per project on a NAS share, sends references to the model in a fixed order and stores images at the exact target size; clips are stored as the service delivers them.

![Generate page](https://raw.githubusercontent.com/fardem/visuai-atelier/main/docs/screenshots/generate.webp)

Source, documentation and changelog: <https://github.com/fardem/visuai-atelier>

## Tags

| Tag | Content |
|---|---|
| `MAJOR.MINOR.PATCH` | One release. Use this kind of tag in `docker-compose.yml`. |
| `MAJOR.MINOR` | The newest patch release of that version. |
| `latest` | The newest release. |

Images for `linux/amd64` and `linux/arm64`.

## Installation with Docker Compose

On the server, with Docker and the Compose plugin. The values below are the defaults from `.env`.

1. Create a folder for the app and change into it:

   ```bash
   mkdir -p /opt/visuai-atelier && cd /opt/visuai-atelier
   ```

2. Download the example configuration as `.env` and the example compose file as `docker-compose.yml`:

   ```bash
   curl -fsSL -o .env https://raw.githubusercontent.com/fardem/visuai-atelier/main/.env.example
   ```

   ```bash
   curl -fsSL -o docker-compose.yml https://raw.githubusercontent.com/fardem/visuai-atelier/main/docker-compose.example.yml
   ```

3. Fill in `.env`. These values have to fit the server:

   | Variable | Default | Meaning |
   |---|---|---|
   | `HOST_BASE_DIR` | `../projects` | Folder of the NAS share with the projects, for example `/mnt/nas/atelier` |
   | `HOST_DATA_DIR` | `./data` | Folder on the local disk for database and thumbnails. Not on the NAS: SQLite locking over SMB/NFS is unreliable |
   | `PUID`, `PGID` | `1000` | User and group that own new files on the share |
   | `PUBLIC_BASE_URL` | `https://atelier.example.com` | Public HTTPS address of the app; the services fetch the reference images from it |

   A relative path counts from the folder with `docker-compose.yml` and starts with `./` or `../`. The comments in `.env` describe the other settings.

4. Create the data folder for the app user and mark the NAS share, with the paths and IDs from `.env` (here the defaults). Without the marker file the app does not start, so an unmounted share never fills the local disk:

   ```bash
   mkdir -p ./data && sudo chown 1000:1000 ./data
   ```

   ```bash
   touch ../projects/.visuai-atelier
   ```

5. Start. The first start downloads the image:

   ```bash
   docker compose up -d
   ```

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer contains the running version.

6. Create the first user: the log shows a setup code; open `http://<server-ip>:3060/setup` and enter it with a username and a password.

   ```bash
   docker compose logs atelier
   ```

7. Enter the key of reAPI, kie.ai or BeatAPI on the Settings page.

In the README: reverse proxy and Authelia under [Installation](https://github.com/fardem/visuai-atelier#installation), the public folder for the services under [How it works](https://github.com/fardem/visuai-atelier#how-it-works).

## docker-compose.yml

The downloaded file:

```yaml
# Example for docker-compose.yml; CHANGELOG.md names changes of this example to carry over.
services:
  atelier:
    # To update, set the new version here: README section "Updating".
    image: fardem/visuai-atelier:0.20.0
    container_name: visuai-atelier
    restart: unless-stopped
    env_file: .env
    environment:
      # Set in .env; without it the private ranges Docker picks its networks from.
      FORWARDED_ALLOW_IPS: "${FORWARDED_ALLOW_IPS:-10.0.0.0/8,172.16.0.0/12,192.168.0.0/16}"
    # PUID and PGID from .env: owner of new files on the NAS.
    user: "${PUID:-1000}:${PGID:-1000}"
    ports:
      # Server port on the left: http://<server-ip>:3060. With "127.0.0.1:3060:3060" only a proxy on this
      # server reaches the app. The app has its own login; Authelia in front is recommended.
      - "3060:3060"
    volumes:
      # NAS share with the projects (BASE_DIR inside the container).
      - "${HOST_BASE_DIR:?set HOST_BASE_DIR in .env}:/atelier/base"
      # Local disk for the database and thumbnails (DATA_DIR inside the container).
      - "${HOST_DATA_DIR:?set HOST_DATA_DIR in .env}:/atelier/data"
    # For NPMplus: remove "# " in front of the next two lines and of the "networks:" block at the end;
    # NPMplus then forwards to visuai-atelier:3060, and the port above keeps working.
    # networks:
    #   - npm_external-net

# networks:
#   npm_external-net:
#     # created by NPMplus, so compose only joins it
#     external: true
```

| Line | Effect | Change it |
|---|---|---|
| `image` | Version of the image | When updating |
| `container_name` | Name of the container; NPMplus forwards to `visuai-atelier:3060` | No |
| `restart: unless-stopped` | Starts the container again after a reboot or a crash. Without the marker file on the share it restarts until the share is mounted | No |
| `env_file: .env` | Passes all settings from `.env` to the app | No |
| `environment` | `FORWARDED_ALLOW_IPS`: proxies that may send the client IP | Only in `.env` |
| `user` | Owner of new files on the share: `PUID:PGID` | Only in `.env` |
| `ports` | Port on the server, left of the colon | If 3060 is taken, or `127.0.0.1:3060:3060` so that only a proxy on this server reaches the app |
| `volumes` | Share (`HOST_BASE_DIR`) and data folder (`HOST_DATA_DIR`) | Only in `.env` |
| `networks` | Docker network of NPMplus | Only with NPMplus: remove `# ` as the comment says |

## Updating

Read the [changelog](https://github.com/fardem/visuai-atelier/blob/main/CHANGELOG.md) first: some versions need changes to `.env` or `docker-compose.yml`, and database migrations only go forward.

1. In `docker-compose.yml`, set the new version in the line `image: fardem/visuai-atelier:<version>`.
2. Download the image and restart:

   ```bash
   docker compose up -d
   ```

## Container

| Path or port | Content |
|---|---|
| `/atelier/base` | NAS share with the projects (`BASE_DIR`) |
| `/atelier/data` | SQLite database and thumbnails (`DATA_DIR`) |
| `3060` | Web interface; `/healthz` shows the running version |

- The container runs as `PUID:PGID` from `.env`, set by `user:` in `docker-compose.yml`. Without `user:` it runs as `10001:10001`.
- The services fetch reference images from `PUBLIC_BASE_URL/webtemp/`. That path must be reachable from the internet over HTTPS; everything else needs the app's own login.
- `atelier.db` in `/atelier/data` holds the keys of the services in plain text. Protect backups of this folder like a password.

## License

[MIT](https://github.com/fardem/visuai-atelier/blob/main/LICENSE)
