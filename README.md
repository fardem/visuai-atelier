# Visu.AI Atelier

Self-hosted web studio for AI image generation via [reAPI](https://reapi.ai): consistent start frames and reference images with presets, multi-reference editing and exact output sizes.

The full concept (German) is in [docs/concept.md](docs/concept.md).

## Status

Build phases 1 and 2 are done:

- Projects as cards: create new ones (optionally with a folder template) or pick any existing folder in the base folder; missing subfolders are added.
- Gallery with folder tree, search and cached thumbnails.
- User interface in English, German and Turkish.
- Public hand-over folder `webtemp` for reference images: random tokens, expiry, automatic cleanup, access log.
- Docker image and an example compose file.
- Generating with every GPT Image model at reAPI (GPT Image 2.6 and 2.5 in Sunburst and Flare, GPT Image 2), with Google's Nano Banana 3, 2.1 and 2 Lite, ByteDance's Seedream 5.5, 5.0 Pro, 5.0 Flash and 5.0 Lite and MiniMax H3 and H3 Highspeed, chosen as provider → model → channel, up to 16 references in the order you choose (image 1, image 2, …), exact output sizes. More providers follow.
- Price before sending, credit balance in the header, costs per month, model and channel.
- Inbox: name results with an asset ID (`F1_v1.png`, `F1-K1_v2.png`, …), keep them in the project or discard them.
- File management in the gallery: new folders, uploads (also by drag and drop), moving between folders and projects, renaming.

Presets, approval with write protection and editing in stages follow in later build phases.

## How it works

reAPI accepts reference images only as public HTTPS URLs. The Atelier copies the chosen references into `BASE_DIR/_webtemp/<token>/ref-01.png` and hands reAPI a link like `https://atelier.example.com/webtemp/<token>/ref-01.png`.

- A token has 256 bits of randomness and is new for every job.
- Files are named `ref-01.png`, `ref-02.jpg`, … so no project or file names leave the NAS.
- Only PNG, JPEG and WebP are served, by GET or HEAD only. There is no directory listing; anything else under `/webtemp` answers 404.
- Links stop working after `WEBTEMP_TTL_MINUTES` (default 60). A background job deletes expired folders every minute and at startup.
- Every request to `/webtemp` is logged (time, IP, first 8 characters of the token, file, status, client). The settings page shows the last 50.

Everything else needs the app's own login (see "Sign-in"). Authelia in front of the app is still recommended.

## Folders

```
<BASE_DIR>/
  _webtemp/       temporary public copies for reAPI, deleted automatically
  <Project>/
    Inbox/        new results, not yet named
    References/   sheets and approved reference images
    Images/       named, saved results
    _original/    unprocessed originals from the model
    _meta/        one JSON file per image
```

Folder names inside a project can be changed in `.env`. Folders whose names start with `_ . @ #` are never shown as projects (this also hides Synology's `@eaDir` and `#recycle`).

## Getting the code from GitHub

On the N100 (Debian or Ubuntu). `main` always holds the current version.

1. Install git if it is missing:

   ```bash
   sudo apt-get install -y git
   ```

2. Clone the repository into a folder of your choice, for example `/opt/visuai-atelier`:

   ```bash
   git clone https://github.com/fardem/visuai-atelier.git /opt/visuai-atelier
   ```

   ```bash
   cd /opt/visuai-atelier
   ```

3. Optional: a fixed version instead of the latest one:

   ```bash
   git switch --detach v0.1.0
   ```

   Released versions are git tags (`v0.1.0`, …). `git tag` lists them; `git switch main` goes back to the latest.

All following commands run in this folder. Relative paths in `.env` count from here, too.

### Updating

```bash
git pull
```

```bash
docker compose up -d --build
```

`git pull` never touches your `.env` and `docker-compose.yml`: the repository ships only `.env.example` and `docker-compose.example.yml`.

Read [CHANGELOG.md](CHANGELOG.md) before updating: it says when `.env` or `docker-compose.yml` need new or changed values. Version 0.6.1 needs one step when you update to it from an earlier version, so that your `docker-compose.yml` stays: see there. Version 0.6.0 renamed the project, container, image and marker file: follow its update steps there. `curl -fsS http://127.0.0.1:3060/healthz` shows the running version.

## Running with Docker

1. Copy the example configuration and the example compose file, and fill them in:

   ```bash
   cp .env.example .env
   ```

   ```bash
   cp docker-compose.example.yml docker-compose.yml
   ```

   Both copies are yours: git ignores them, so `git pull` never changes them.

   | Variable | Meaning |
   |---|---|
   | `HOST_BASE_DIR` | Folder of the NAS share with the projects, e.g. `../projects` or `/mnt/nas/atelier` |
   | `HOST_DATA_DIR` | Folder on the local disk for database and thumbnails, default `./data` (not on the NAS: SQLite locking over SMB/NFS is unreliable) |
   | `PUID`, `PGID` | User and group that own the files on the NAS share. `stat -c 'PUID=%u PGID=%g' <folder>` shows them for a folder SMB users already work in |
   | `FORWARDED_ALLOW_IPS` | Optional: who may set `X-Forwarded-For`, default the private ranges (see "Reverse proxy") |
   | `PUBLIC_BASE_URL` | Public HTTPS address of the app |
   | `WEBTEMP_TTL_MINUTES` | Lifetime of public reference links, default 60 |
   | `BASE_DIR_MARKER` | Marker file on the share, default `.visuai-atelier` (see step 3) |
   | `ACCESS_LOG_DAYS`, `THUMB_CACHE_DAYS` | Days to keep the access log and unused thumbnails, default 30 |
   | `FOLDER_TRASH`, `TRASH_DAYS` | Hidden trash folder in each project (default `_trash`, must start with `_` or `.`) and days until deleted images are removed for good, default 30 |
   | `THUMBNAIL_WORKERS` | Thumbnails rendered at the same time, default 2 |
   | `UPLOAD_MAX_MB` | Largest reference upload per request, default 200 |
   | `UMASK` | Optional: permission mask for new files and folders, e.g. `002` so the group may write too (files 664, folders 775), as Samba does. Empty: the container's default `022` |

   The reAPI key and addresses are not set here but in the app (see "Sign-in" and "reAPI settings" below). `REAPI_*` values still in `.env` are taken over once at the first start; delete them afterwards.

   The port (`3060`) and the NPMplus network are set in `docker-compose.yml`, like in any compose file.

   `HOST_BASE_DIR` and `HOST_DATA_DIR` may be relative or absolute. Relative paths count from the folder with `docker-compose.yml` and must start with `./` or `../`; a bare name such as `data` would become a Docker volume instead of a folder.

   `BASE_DIR` and `DATA_DIR` stay at `/atelier/base` and `/atelier/data`: these are the mount points inside the container.

2. Define a small helper in your shell that reads a value from `.env` (only for the next two steps):

   ```bash
   env_value() { sed -n "s/^$1=[[:space:]]*//p" .env | tail -n 1; }
   ```

   Create the data folder and give it to the app user (`PUID` and `PGID` from `.env`; as root, leave out `sudo`):

   ```bash
   mkdir -p "$(env_value HOST_DATA_DIR)"
   ```

   ```bash
   sudo chown "$(env_value PUID):$(env_value PGID)" "$(env_value HOST_DATA_DIR)"
   ```

3. Mark the NAS share once, so the app can tell it from an empty mount point:

   ```bash
   touch "$(env_value HOST_BASE_DIR)/.visuai-atelier"
   ```

   Without this file the app does not start. If the share is not mounted (for example right after a reboot), the container keeps restarting until it is, instead of writing projects to the local disk.

4. Build and start:

   ```bash
   docker compose up -d --build
   ```

5. Check:

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer is `{"status":"ok","version":"0.1.0"}` with the running version.

The app refuses to start if `BASE_DIR` is missing, not writable or lacks the marker file, for example when the NAS share is not mounted. `docker compose logs atelier` names the reason.

### Sign-in

The app has its own login. Only `/login`, `/setup`, `/healthz`, `/favicon.ico`, `/static/*` and `/webtemp/*` work without it.

1. At the first start there is no user. The log shows a setup code:

   ```bash
   docker compose logs atelier
   ```

   ```text
   WARNING ... No user yet. Open /setup and enter the code XXXX-XXXX
   ```

2. Open `/setup`, enter the code, a user name and a password of at least 10 characters.
3. Sessions last 30 days from the last use. **Sign out everywhere** on the settings page ends all of them; changing the password there ends the sessions on other devices.
4. Forgotten password: set a new one, which also ends all sessions.

   ```bash
   docker compose exec -it atelier python -m visuai_atelier.users reset-password <name>
   ```

After 10 failed attempts from one IP within 15 minutes, that IP is refused until the oldest failure leaves the window. Wrong current passwords on the password form count too. Each failure writes one log line, for example for CrowdSec:

```text
login failed ip=203.0.113.9 user="admin"
```

The password form logs `password change failed ip=… user="…"`.

### reAPI settings

Open **Settings → reAPI** and enter the key from <https://reapi.ai/settings/apikeys>. Without a key the app runs, but generating, price and balance are off. Base and MCP address are only changed if reAPI moves them. **Test connection** shows the credit balance; **Remove key** is refused while a job runs.

`REAPI_API_KEY`, `REAPI_BASE_URL` and `REAPI_MCP_URL` from an older `.env` are taken over once at the first start. Delete them from `.env` afterwards; the settings page lists any that remain.

### Security: who can reach the app

The app has its own login; Authelia in front of NPMplus is still recommended.

- `"3060:3060"` (default in `docker-compose.yml`): the whole LAN reaches the login page at `http://<server-ip>:3060`. Fine for a first test.
- `"127.0.0.1:3060:3060"`: only the server itself. Use this once NPMplus works; NPMplus reaches the app over its Docker network and does not need the port.
- Devices in the listed `FORWARDED_ALLOW_IPS` ranges are trusted to send `X-Forwarded-For`. A device in your own network could therefore fake its IP and avoid the login throttle.

## Reverse proxy (NPMplus) and Authelia

NPMplus reaches the app over its Docker network. In `docker-compose.yml`, remove `# ` in front of the two `networks:` lines in the service and in front of the `networks:` block at the end:

```yaml
    networks:
      - npm_external-net

networks:
  npm_external-net:
    # add this if the network is already existing!
    external: true
```

The network must exist (`docker network ls`). If NPMplus uses another one, put its name in both places. Then restart with `docker compose up -d`; the port keeps working.

Create a proxy host for your subdomain in NPMplus with HTTPS and Authelia in front:

| Field | Value |
|---|---|
| Scheme | `http` |
| Forward Hostname / IP | `visuai-atelier` |
| Forward Port | `3060` |

Reference uploads can be large. If an upload ends with "413 Request Entity Too Large" from NPMplus, add this to the proxy host's custom configuration (the value should be at least `UPLOAD_MAX_MB`):

```nginx
client_max_body_size 200m;
```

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

The access log shows the real client IP: NPMplus sends it in `X-Forwarded-For`, and the app accepts that header from the private ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), which covers NPMplus on the shared Docker network. To narrow it, set `FORWARDED_ALLOW_IPS` to the subnet that `docker network inspect npm_external-net` shows.

### Install as an app

In Edge or Chrome, open the Atelier and choose "Install app". It then gets its own window and a desktop icon. The manifest is requested with credentials, so it works behind Authelia.

## First test

1. Open the Atelier, create a project and put an image into its `References` folder.
2. Open **Settings**, choose the image under "Test public link" and create a test link.
3. Open the link in a private browser window: it must load without login.
4. Open the Atelier itself in a private window: it must show a login (Authelia's, if it is in front, then the app's own).
5. Check whether CrowdSec AppSec blocks the request. The access log on the settings page shows every request with its status.

## Generating

The **Generate** page is one card with the library on its right.

1. Choose a project, then **Generate**.
2. The model row holds chips for provider · model · channel and the model's settings (see "Choosing the model"). Below it are the prompt and the reference row. The prompt field grows with the text up to twice its height; drag its lower right corner to change that height. The height is kept in this browser.
3. The image row holds aspect ratio, size, number of images, the price and **Generate**. The price comes from reAPI's free `estimate_cost`; "Price unknown" means reAPI could not price it.
4. **Generate** sends exactly one job, also on a double click or with Ctrl/⌘+Enter. The page stays open and a line in the page head shows the last job with a link to its page. The job page updates every 2 seconds. Without JavaScript the form is sent as a normal POST and opens the job page.
5. Results land in `Inbox/` at the exact target size (e.g. 1920×1080), the untouched reAPI image in `_original/` (e.g. 1920×1088), and a JSON file with model, prompt, settings, references, task ID and actual credits in `_meta/`.
6. In the **Inbox**, **Keep** opens a small form: enter the asset ID from the screenplay (`F1`, `F1-K1`, `R2-A`, …); the next free name is suggested. **Save** moves the image into the chosen folder. **Discard** moves it into the project's trash (see "Gallery and files"). The download icon (↓) over the image saves it on your device, on the job page as well.

The prompt, the references, the chip values and the library folder are kept per project in this browser as a draft. **Clear prompt and references** empties the first two.

On a job page, **Repeat with these settings** opens **Generate** with the form filled from that job (`?from=<job id>`). **Undo** reverts it, and references that are no longer in the project are left out with a note. `?ref=<path>` adds a reference to the row.

### Library and lightbox

The library lists the images of `References/` and `Images/` under **References** and the 60 newest of `References/`, `Images/` and `Inbox/` under **Recent**. A filter field and a folder chip narrow the list.

- A click on an image adds it to the reference row; a click on a chosen image removes it.
- **Upload** takes PNG, JPEG and WebP; existing files are never overwritten.
- Files dragged from the file manager onto the card or the library are uploaded into `References/` and appended to the row. All or nothing: if one file is not an image or the upload is larger than `UPLOAD_MAX_MB` in total, nothing is uploaded and a message names the reason.
- If a chosen reference was moved or deleted, its tile shows "missing" and **Generate** stays blocked until it is removed.

Every image tile opens the lightbox: the ⤢ icon on a library image, a click on a tile in the gallery, the inbox, the trash and on the job page. ←/→ step through the images, Esc closes it. The details panel shows name, folder, **File** (`W × H · FORMAT · size`), date and, for a generated image, prompt, model, channel, options, format, credits and references. The actions depend on the page:

- **Gallery, library, job page:** **Use as reference** adds the image to the reference row; **Repeat with these settings** and **Open job** appear for a generated image. At the top right, ↓ downloads the image and the trash icon moves it into the project's trash, with **Undo**.
- **Inbox:** **Keep** and **Discard** sit in the details panel; after either, the next image opens. **Use as reference** opens **Generate** with the image in the reference row. Inbox images listed under **Recent** cannot be deleted there.
- **Trash:** read-only details and the download; no **Use as reference**, no **Repeat with these settings**.

### Order of the references

The chosen references stand in a row under the prompt, each with its number. The number is the order in which the model receives them, so in the prompt you refer to them as image 1, image 2, …:

> Put the red bag from image 2 into the scene from image 1. Keep the lighting of image 1.

New references are appended at the end. Drag a reference to another place to reorder; on a phone or tablet, hold it for a moment first, a quick swipe still scrolls. Tapping a reference's number makes it image 1. With the keyboard, select a reference and move it with the left and right arrow keys. ✕ removes it. Once the model's limit is reached (16 for GPT Image and MiniMax, 14 for Nano Banana 3 and 2.1 and Seedream 5.0 Lite, 10 for Nano Banana 2 Lite and the other Seedream models), the other library images are greyed out until you remove one. Choosing references needs JavaScript in the browser.

### Choosing the model

The model row has one chip for provider · model · channel (the channel is shown only when a model has more than one) and a chip for each of the model's settings. The **i** button shows the model's limits: references, images per job and prompt length. Aspect ratio and size work the same for every model; the Atelier always delivers the exact size.

| Model | Channels | Settings |
|---|---|---|
| GPT Image 2.6 Sunburst, Flare | standard, adobe, official | quality, complexity |
| GPT Image 2.5 Sunburst, Flare | standard, adobe, official | quality |
| GPT Image 2 | standard, adobe, official, beta | quality on adobe and official only |
| Nano Banana 3 (Google) | standard, official | thinking level |
| Nano Banana 2.1 (Google) | standard, official | thinking level |
| Nano Banana 2 Lite (Google) | standard | none |
| Seedream 5.5 (ByteDance) | standard | none |
| Seedream 5.0 Pro, Flash, Lite (ByteDance) | standard | none |
| MiniMax H3, H3 Highspeed | standard | prompt enhancement |

Sunburst is meant for details and consistency (references, start frames), Flare is fast and good at layouts. Standard is a flat price per image; official is billed by tokens and can cost much more at quality high, so check the price before sending.

GPT Image 2 standard and beta and the Nano Banana models make one image per request: with several images the Atelier sends one request per image, still as one job. If some of them fail (for example blocked by Google's content filter), the job keeps the images that arrived and says how many failed and why. Nano Banana 3 and 2.1 take a thinking level (minimal, medium, high; default high). Nano Banana 2 Lite is the cheapest of the three: it takes up to 10 references and 20,000 characters and always delivers about 1376×768 pixels at 16:9.

Seedream also makes one image per request. Seedream 5.5, 5.0 Pro and Flash and both MiniMax models are asked for the exact pixel size. Seedream's smallest size is about 0.9 megapixels: XGA (1024×768) is asked for at 1120×832 and scaled down, so nothing is upscaled. Seedream 5.0 Lite works in levels (2K, 3K, 4K) and takes up to 14 references, JPEG and PNG only and up to 36 megapixels (the Atelier hands WebP and larger images over as PNG that fits), and prompts up to 4,000 characters. Seedream 5.0 Pro charges an image even when its content filter blocks it.

MiniMax makes all images of a job in one request. Its setting **prompt enhancement** is on by default: MiniMax first rewrites a short prompt into a detailed description. Set it to off to send the prompt word for word; MiniMax allows that only without reference images, so with references the Atelier shows no price and sends nothing until you switch it on or remove them. MiniMax bills by tokens: the price before sending is reAPI's estimate and was higher than the actual charge in tests.

A size larger than the model delivers is marked **upscaled** in the size field: you can still choose it, but the Atelier scales the model's image up to the exact size, so it holds no more detail than the model's own. Today this applies to Nano Banana 2 Lite, where every size above about 1 megapixel is marked, and to 4K UHD on Seedream 5.0 Pro and Flash (limit about 4.6 megapixels); the other models deliver every size in the list.

When you switch to another model, settings it also knows stay, the others take its defaults. The last choice is kept. If more references are chosen than the new model takes, the extra ones are marked and a note says how many to remove; a prompt that is too long gets a note as well. **Generate** stays blocked until both fit; nothing is removed or shortened for you.

If the answer from reAPI is lost while sending, the job shows "Outcome unknown". The app never sends it again by itself: check the task list at reAPI first.

**Jobs** lists the jobs of the project with a status chip; while a job runs, the list reloads every 3 seconds. **Costs** shows cards for today, the last 30 days and all time, and the credits reAPI actually charged per month, model and channel (1 credit = $0.001).

### Check the reAPI connection (free)

Click **Test connection** under Settings → reAPI. It shows the credit balance and costs nothing.

On the command line, the same check reads the key and addresses from the database:

```bash
docker compose exec atelier python -m visuai_atelier.reapi.mcp
```

It prints the credit balance and the price of one Full HD image. Neither costs anything.

## Projects

**Projects** shows one card per project: a mosaic of its four newest images, "{n} images · {m} in inbox", the last activity and a badge on the current project. A click on a card selects the project and opens its **Generate** page. The numbers are cached for 60 seconds. Choosing another project in the top bar keeps the kind of page that is open.

**New project** has the option **Create folder template** (checked by default) and lists the folders it creates. The template is a card on the **Settings** page: one path per line, checked like folder names and starting with the references or the images folder (`FOLDER_REFERENCES`, `FOLDER_IMAGES`). It is stored in the database (`ui.folder_template`).

## Inbox

The **Inbox** page groups the results by job, each group with model, format, age, prompt and a link to the job.

- **Keep** opens a small form (see "Generating", step 6).
- **Discard** moves the image into the project's trash, and the notice offers **Undo**. Tick several images to discard them together.
- A click on an image opens the lightbox with **Keep** and **Discard** in the details panel; after either, the next image opens.

## Gallery and files

The gallery works like a small file manager, also from outside the house where there is no SMB access to the NAS.

A folder tree on the left lists the folders with their number of images; **Inbox** and **Trash** are linked below it. On a phone the tree is the **Folders** chip. Breadcrumbs above the images and chips for the subfolders open a folder on its own.

The gallery shows every image below the open folder, in one section per folder with its path and the number of images; click a section's heading to fold it. The open folder comes first, the others by path. `Inbox` and hidden folders are left out (the inbox has its own page). The search field filters by name. **Sort** orders the images inside each section: newest first (default), oldest first, name A–Z or name Z–A; names sort naturally (`F2` before `F10`). **View** switches between large and small tiles. Both choices are kept.

In the top level of a project and in every visible folder except `Inbox`:

- **Click on an image** opens the lightbox. Over each image, with the checkbox and the tools: rename, ↓ saves it on your device under its own name (also in the installed app on a phone), the trash can deletes it. With a mouse they appear when you point at the image; on a phone they are always there.
- **New folder** creates one folder in the open folder. Names follow the same rules as project names (valid on Windows/SMB).
- **Upload** puts images into the open folder: choose files or drop them anywhere on the page. PNG, JPEG and WebP only, checked by content; if one file is not an image, none is kept. An existing name gets `-2`, `-3`, … and is never overwritten.
- **Selection bar**: tick images (also in several sections; **Select all** works per section). The bar offers **Move to**, **Use as reference** and **Delete**.
- **Move to**: choose a project and a folder, then **Move**. Images already in the target folder are skipped. A name that already exists in the target folder, in any letter case, is skipped and listed; nothing is renamed automatically. The notice links to the target folder.
- **Rename** (pencil icon in the tile tools): enter the new name; the extension stays (typing it again does no harm).
- **Drag onto a folder**: dragging images onto a folder in the tree moves them there. A drop on the same folder or on **Inbox** is refused with a notice.
- **Delete**: the trash icon over an image, or **Delete** in the selection bar for the ticked ones. A question comes first, with the focus on **Cancel**, so Enter or Esc never delete. Images are not removed at once: they go into the project's trash, and the notice offers **Undo**.
- **Trash** (link in the tree, with the number of images): each deleted image shows the folder it came from, the day it was deleted and the days left. **Restore** puts an image back where it was; a missing folder is made again, and a name taken meanwhile gets `-2`. **Delete for good** (trash icon, with a question) removes it at once. After `TRASH_DAYS` days (30) the app removes deleted images by itself.

On the NAS the trash is a hidden folder in the project, one folder per day (`_trash/2026-12-18/Images/F1.png`, the folder path kept). A generated image takes its JSON along (`_trash/<day>/_meta/`) and disappears from its job page; restored, it counts as saved again. `_original/` keeps the raw file, as with **Discard** in the inbox.

Generated images take their JSON file from `_meta/` along. Moved into another project, the JSON is copied there (`moved_from`), and the old one notes where the image went (`moved_to`); costs, history and `_original/` stay with the project where the image was made. Moved back there, it counts as a saved result of its job again. If the JSON or the database cannot follow, the move is undone.

`Inbox` is view-only in the gallery: keep or discard new results on the **Inbox** page. Hidden folders (`_meta`, `_original`, anything starting with `_ . @ #`) are never shown, never a source and never a target. Deleting folders and renaming folders are not part of the app; use SMB for that.

## Versioning

- The version follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. Before 1.0.0 every release may change behaviour.
- It is set in one place, `src/visuai_atelier/__init__.py`, and shown in the page footer and at `/healthz`.
- Every change is listed in [CHANGELOG.md](CHANGELOG.md). A test fails if the current version has no changelog section.
- Releases are tagged `vX.Y.Z` on `main`.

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
.venv/bin/uvicorn visuai_atelier.main:create_app --factory --reload
```
