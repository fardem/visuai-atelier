# Visu.AI Atelier

Self-hosted web studio for AI image and video generation via [reAPI](https://reapi.ai), [kie.ai](https://kie.ai) and [BeatAPI](https://beatapi.io). It keeps reference images and results per project on a NAS share, sends up to 16 references to the model in a fixed order and stores every result at the exact target size.

The concept (German) is in [docs/concept.md](docs/concept.md).

![Generate page](docs/screenshots/generate.webp)

## Contents

- [Pages](#pages): [Generate](#generate), [Presets and snippets](#presets-and-snippets), [Video](#video), [Library and Large view](#library-and-large-view), [Projects](#projects), [Inbox](#inbox), [Gallery and files](#gallery-and-files), [Jobs and costs](#jobs-and-costs), [Message when a job ends](#message-when-a-job-ends), [Trash](#trash), [Settings](#settings), [Sign-in](#sign-in)
- [On the phone](#on-the-phone)
- [How it works](#how-it-works)
- [Folders](#folders)
- [Installation](#installation)
- [First test](#first-test)
- [Check the connection](#check-the-connection)
- [Models](#models)
- [Versioning](#versioning)
- [Development](#development)

## Pages

The top bar holds the project chip, the pages, the balance of each service, the language chip (English, Deutsch, Türkçe), Settings and Sign out. The pointer over the balance shows the credits of reAPI and kie.ai as well as the dollars. The balance is cached for 60 seconds.

### Generate

The screenshot at the top shows this page.

- Image | Video switches between the two kinds of job. Each keeps its own draft. The points below hold for both; what differs for clips is under [Video](#video).
- Model row: provider · model · channel, the service, the settings of the model, and `i` for its limits. See [Models](#models).
- Service: reAPI, kie.ai or BeatAPI, with the price at each. A dash means no price for this job; for clips also that the service does not have the chosen resolution or length. The preselection comes from the chosen preset or from [Settings](#settings); a change applies to the model group until the page is reloaded.
- The prompt grows up to 12 lines. ✕ in the prompt is Clear prompt and references.
- The mark on each reference is the name under which the model knows it: `Image 1` for most models, `@Image 1`, `@Image1`, `@image1`, `@image_1`, `Image1`, `reference image 1` or `<Picture 1>` for some. Use the same name in the prompt:

  > Put the red bag from Image 2 into the scene from Image 1. Keep the lighting of Image 1.

- Drag a reference to reorder; on a touch screen, hold it first. A click on its mark makes it the first. ✕ removes it.
- Role: a short text under each reference, for example "red boat, shape and colour". It is sent before the prompt as `Image 1: red boat, shape and colour`. Empty roles are left out. Send roles switches them off, the texts stay. Enter goes to the next role.
- The app remembers the role last sent with an image and fills it in the next time. To make it forget a role, empty the field and send.
- The counter counts the whole text that is sent: roles, text before the prompt, prompt, text after it. A click on it shows the parts. Without roles and texts the prompt is sent exactly as typed.
- Aspect ratios: 16:9, 9:16, 4:3, 3:4, 1:1, 21:9. Sizes: XGA (1024×768) to 4K UHD (3840×2160).
- The price is an estimate in US dollars. For reAPI it comes from its free `estimate_cost`, for kie.ai and BeatAPI from price lists in the app (`kie/prices.py`, `beatapi/prices.py`), in which the daily check on the [Settings](#settings) page replaces changed prices. "Price unknown" means there is no estimate for the job.
- If reAPI no longer offers the chosen model or has changed its fields, a line below the model says so. The job can still be sent. The line about changed fields goes away with Mark as read in Settings.
- If a service refused the last job with the model because it no longer offers it, a line says so.
- Generate or Ctrl/⌘+Enter sends exactly one job, also on a double click. The message after sending and the line Last job name the service.
- Some video models need an image. Without one, a line says so and Generate stays blocked.
- A reference that was moved or deleted shows "missing", and Generate stays blocked until it is removed.
- From 1100 px window width, the line between the card and the Library can be dragged. A double click restores the default width; ← and → move the line by 2 %, with Shift by 10 %.

Prompt, the texts around it, references, roles, chip values, the chosen preset and the Library folder are saved on the server within 3 seconds, per user, project and kind of job, so another device goes on with them; without a connection they stay in the browser until the server has them. If a prompt was changed in two places, a line above the card offers both versions. A second tab of the same browser does not change the text in the first. The width of the card is kept in the browser.

Each image leaves three files in the project:

- `Inbox/<job>_<n>.png`: PNG at the exact target size, e.g. 1920×1080.
- `_original/<job>_<n>.<ext>`: the file as the service delivered it, e.g. 1920×1088.
- `_meta/<job>_<n>.json`: service, model, the text sent, the typed prompt, roles, settings, references, task ID and cost.

### Presets and snippets

They stand as tags above the Library, in one row while everything fits and otherwise in one row each; below 1100 px window width, the presets stand next to Image | Video and the snippets below the prompt. The pencil or All opens the list, where entries are edited and sorted; from 12 entries on it has a filter. `+` creates a new entry.

- A preset holds the model, the channel, the settings, ratio, size and number of images, for clips inputs, resolution and length, and a text before and after the prompt. Images and clips have separate presets.
- A click sets all values of the preset. Prompt, references and roles stay. If this replaces values you set yourself, the message offers Undo.
- The chosen preset is yellow. If a value differs, its border is dashed and the chip is yellow. A click on the chosen preset opens Edit and, if a value differs, Update preset, Save as new preset and Reset.
- The texts before and after the prompt stand above and below it. A click opens one for this job; Leave out takes it out of the job. The preset stays as it is.
- Service of a preset: As in Settings, or one service for good. If the fixed service has no key, is switched off or does not have the model, another one is used and the message names both.
- A snippet is put in at the caret. It is yellow while its text stands in the prompt; another click takes it out. `+` takes the marked text of the prompt.
- Both apply to all projects or to the current one. Drag a tag or a line of the list to change the order; in the list also Alt+↑ and Alt+↓.
- If a project is gone, its entries stay in the list, marked "without a project". Edit assigns them again.

### Video

![Generate page for video](docs/screenshots/generate-video.webp)

- The first chosen image is the start frame, the second the end frame. Drag to swap them. Without a frame the clip is made from the prompt alone, if the model can do that.
- Models that take both frames and references have the chip Frames / References. A job takes one of the two. Only references: Muse Video 2 on kie.ai and BeatAPI, PixVerse V7 on BeatAPI. If another model or service turns frames into references or the other way round, a line below the images says so.
- Length: type the seconds or use the slider. The range is that of the model, at most 45 s.
- Times in the prompt set the length: sections from 0 such as `0–2 s … 2–5 s … 5–8 s` or `0:00–0:05`, `Duration: 8 s`, `8-second shot`, also in German and Turkish. If the model does not offer that length, the next longer one is set. A length you set yourself stays until the times in the prompt change. Without times in the prompt, those in the text after it count, then those in the text before it, then the length of the preset.
- Start and end frames have no roles.
- With a start frame the clip has its aspect ratio, and the ratio chip is hidden. Veo 3.1 and Gemini Omni keep the chip; Gemini Omni crops the frames to the ratio. Grok on kie.ai also follows a reference. HappyWan on BeatAPI takes the nearest of its ratios, for example 4:3 for a start frame in 3:2.
- Generate asks first and shows model, resolution, length and price. One job makes one clip.
- Some resolutions come as H.265 and are marked so. If the browser does not play H.265, a line below the prompt says so. The preview image is always shown.
- A clip leaves two files: `Inbox/<job>_<n>.mp4` as the service delivered it, and `_meta/<job>_<n>.json`. There is no copy in `_original/`.
- A running clip is polled for up to 2 hours. After that the job is failed; Check again fetches it.

### Library and Large view

The Library has three tabs. References lists the images of the folders ticked under Folder order on the [Settings](#settings) page. With none ticked it lists every folder that the gallery shows, except `Inbox/`. The folders stand in the order of that card. Recent shows the 60 newest of these folders and `Inbox/`. Images directly in the project folder are not listed. Selected shows the references of the card in their order, from every folder and `Inbox/`. Filter and Folder narrow the list; Selected has no Folder.

- Sort (References only): Newest first (default), Oldest first, Name A–Z, Name Z–A. The folder order comes before the sorting.
- Per page: 25, 50 (default) or 100, next to the pages below the tiles. Sort and Per page are kept; Per page also applies to the gallery.
- A chosen reference stays in the row when its tile is on another page.
- An image deselected under Selected stays there until the list is loaded again.
- Tiles show the name without its extension; the extension stands next to the folder. After an upload the Library shows page 1.

- A click on an image adds it to the reference row; a second click removes it.
- Upload, the `+` tile (Choose files) and files dragged from the file manager onto the card or the Library go into the references folder and join the row.
- PNG, JPEG and WebP only, checked by content. If one file is not an image or the upload is larger than `UPLOAD_MAX_MB` in total, nothing is stored and a message names the reason.
- Existing files are never overwritten: a taken name gets `-2`, `-3`, ….

The Large view opens from every image tile: ⤢ (Show large) on a Library image, a click on a tile in the gallery, the inbox, the trash and on a job page. ← and → step through the images, Esc closes it.

![Large view](docs/screenshots/lightbox.webp)

The details show the service, the processing time and the cost of a generated image or clip. A clip plays in the Large view. In the gallery and the inbox it carries a mark with its length. The details of a clip hold these tools:

- `<` and `>` (keys `,` and `.`) step one frame.
- Save: This frame and Last frame store a PNG at the size of the clip. Use as start frame puts it into the references folder and opens Generate with it; the prompt of the draft stays. Only save puts it into `Images/`.
- Frames can be saved from clips whose short edge has at least 1080 pixels, in 21:9 also from slightly flatter ones. For a clip ordered below 1080p, Generate again in 1080p opens Generate with its settings, if the model offers 1080p.
- If the browser cannot play a clip, a message says so. Last frame and Download work all the same.

The actions depend on the page:

- Gallery, Library, job page: Use as reference; Repeat with these settings and Open job for a generated image; Download and Delete at the top right. Delete moves the image into the project's trash and offers Undo. Inbox images under Recent cannot be deleted there.
- Rename (pencil next to the name): for images in the folders of the gallery, not in the Inbox or the Trash. The extension stays.
- Inbox: the same actions without Delete, plus File name, Folder, Save and Discard in the details. Folder and File name are the ones of the Inbox page. After Save or Discard the next image opens.
- Trash: no Use as reference, no Repeat with these settings and no Delete.

### Projects

![Projects page](docs/screenshots/projects.webp)

- Every folder directly in `BASE_DIR` is a project. The numbers on a card are cached for 60 seconds.
- A click on a card opens the project's Generate page. The project chip in the top bar switches projects and stays on the same kind of page.
- New project asks for the Project name: up to 64 characters, valid on Windows and SMB, not starting with `_ . @ #`. With Create folder template (on by default), the project also gets the folders of the Folder template on the Settings page.
- Every project gets `Inbox/`, `Images/`, `_original/` and `_meta/`, a new one also the references folder. Selecting an existing folder adds the missing ones.
- Folders starting with `_ . @ #` are never projects; this also hides Synology's `@eaDir` and `#recycle`. Folders with names that are not valid on Windows are listed under "Folders that cannot be used".

### Inbox

![Inbox page](docs/screenshots/inbox.webp)

- Folder stands in the head of each job and counts for all its images. It defaults to the references folder, for clips to `Shots`. A click into the field lists all folders; a new path is created.
- File name stands above each image. The suggestion follows the name saved last in the project, with the next free number in the folder: `boat_night_v2.png` leads to `boat_night_v3.png`, `boat.png` to `boat_v2.png`. Additions after the number, as in `boat_night_v2_C3.png`, are left out. Before the first Save the field is empty. A name too long for the field shows its end.
- A name typed by hand stays when the folder changes or another image is saved. An emptied field takes the suggestion again.
- Save, or Enter in the field, moves the image into the folder and renames its JSON in `_meta/` to match. A name that exists in the folder is refused, and the field shows the next free one; nothing is overwritten.
- Discard (trash icon, or tick several images and Discard) moves images into the project's trash and offers Undo. The JSON stays, the file in `_original/` until the image is removed for good ([Trash](#trash)).

### Gallery and files

The gallery manages the images and clips of a project, also from outside the home network where the NAS share is not reachable.

![Gallery page](docs/screenshots/gallery.webp)

- The folder tree also links to Inbox and Trash. Folders stand in the order set under Folder order on the [Settings](#settings) page, here and in every folder list.
- The gallery shows every image below the open folder, in one foldable section per folder. `Inbox` and hidden folders are left out.
- Filter by name; Sort: Newest first (default), Oldest first, Name A–Z, Name Z–A (`F2` before `F10`); View: Large or Small; Per page: 25, 50 or 100, counted across the sections. Sort, View and Per page are kept.
- Each tile has a checkbox, Rename, Download and Delete. With a mouse they appear on hover.
- Upload (button, or drop files anywhere on the page) puts images (PNG, JPEG, WebP) and clips (MP4, MOV) into the open folder, checked by content. The other rules are those of the [Library upload](#library-and-large-view).
- New folder creates one folder in the open folder. Folder names follow the rules for project names.
- Ticked images (Select all works per section, on the shown page) open the selection bar: Move to, Use as reference, Delete.
- Move to: choose a project and a folder, then Move. A name that exists in the target folder in any letter case is skipped and listed. Dragging tiles onto a folder in the tree moves them too; a drop on the same folder or on Inbox is refused.
- Rename keeps the extension.
- Delete asks first. The images go into the project's trash, and the notice offers Undo.
- After Rename, Delete, Move and Undo the gallery shows the same filter and page, also when an action is refused.
- Tiles show the name and, at the end of the line, the extension.

A generated image takes its JSON from `_meta/` along. Moved into another project, the JSON is copied there (`moved_from`) and the old one notes the target (`moved_to`). Costs, job history and `_original/` stay with the project where the image was made. If the JSON or the database cannot follow, the move is undone.

The app does not delete or rename folders; use SMB for that.

### Jobs and costs

![Jobs page](docs/screenshots/jobs.webp)

- Jobs lists the latest 200 jobs of the project, running ones first, each with a status chip, the service and the processing time. The chip of a failed job shows the message on hover. While a job runs, the list reloads every 3 seconds.
- A job page shows the status (updated every 2 seconds), the service, the processing time, the prompt with Copy, the texts before and after it, the settings, the references with their roles and the results with Download. Copy text sent appears if the text sent differs from the prompt. Repeat with these settings opens Generate filled from the job (`?from=<job id>`); references that are no longer in the project are left out with a note.
- Processing time runs from sending until the results are stored on the server, or until the job ends with an error. After Check again it runs until that fetch.
- If some images of a job fail, for example blocked by a content filter, the job keeps the others and says how many failed and why.
- Outcome unknown means the answer from the service was lost while sending. The app never sends such a job again: check the task list at the service first. If the job has several images, the ones without a task are shown as failed after Check again.
- Check again, on a failed or unknown job with a task ID, asks the service once more and fetches finished images. It sends nothing.
- Results are fetched only from public `https://` addresses, also after a redirect. If a service names another address, the job fails and shows its host.
- After a restart, jobs with a task ID are polled again. Jobs without one are marked failed or unknown and never sent again.

![Costs page](docs/screenshots/costs.webp)

Costs shows what the services charged for the project's jobs in US dollars: Today (UTC), Last 30 days, All time, the balance of each service, and a table per month, service, model and channel. 1 credit is $0.001 at reAPI, $0.005 at kie.ai and $1 at BeatAPI. A line below gives the number of jobs with unknown cost and their estimate.

### Message when a job ends

The message names the state, the project, the number and kind of the results and the start of the prompt.

- While a page of the Atelier is in front, the message appears in the app with a link to the job. It is left out where the job itself is shown: on its page, in the list of jobs and in the line Last job.
- Otherwise the browser shows it as a message of the operating system. A click opens the job. Switch this on under Settings, Message when a job ends, in each browser that should show it.
- If it is off or not possible, the title of the tab carries `●` until the tab is in front; then the message appears in the app.

Limits:

- A tab of the Atelier has to be open.
- A page knows the jobs that ran when it was opened and those sent from this browser since. A job sent from another device is reported after the next change of page.
- Messages of the browser need https or `localhost`. Chrome on Android and Safari on the iPhone do not offer them to a page.
- In the background browsers slow a tab down: the message comes up to a minute late, and from a tab put to sleep only once it is opened again.

### Trash

![Trash page](docs/screenshots/trash.webp)

- Each project has its own trash.
- Restore puts an image back. A missing folder is created again, and a name taken meanwhile gets `-2`. A discarded inbox result returns to the inbox.
- Delete for good (trash icon on the tile, confirmed) removes the image at once.
- After `TRASH_DAYS` days (default 30), the housekeeping removes deleted images. It runs at start and every hour.
- When a generated image is removed for good, its file in `_original/` goes too. The original of an image that was moved into another project and deleted there stays.
- On the NAS the trash is the hidden folder `_trash` in the project, one folder per day, with the folder path kept: `_trash/2026-12-18/Images/F1.png`. A generated image's JSON goes into `_trash/<day>/_meta/`, and the image disappears from its job page; restored, it counts as saved again.

### Settings

![Settings page](docs/screenshots/settings.webp)

The page has three groups: Connection and account, Folders, Public links and server.

- Services: one line per service with the number of its model groups, Active, the balance in dollars, for reAPI and kie.ai also in credits, and the state of its key.
  - Active off hides the service on Generate; running jobs are still fetched. Without a key it cannot be switched on. The first key switches it on.
  - A click on the key opens the setup. New key empty keeps the current key. Test connection asks for the balance with the values in the form. Remove key is refused while a job of the service runs. The addresses must use `https://` and must not point to a private or local address.
  - Below stand the model groups. Each belongs to one service; a click moves it there and saves at once. Its service is preselected on Generate. If that service does not have the model, has no key or is off, another one is preselected. A group that a service does not have is not listed there.
- Daily check: the first page opened on a day starts it in the background. The app compares the models of reAPI and the fields they accept with what the first check saw, and its own prices for kie.ai and BeatAPI with their public price lists. It creates no job and costs nothing. A changed price is taken over and counts for the next estimate. Only reported are: the prices of GPT Image 2.6, which kie.ai lists per token, a price that is more than three times the one in use or less than a third of it, and a row without a clear price. New models and changed fields need an update of the app. After an error the next page an hour later tries again. New findings put a yellow dot on Settings (on the phone also on More) until Mark as read. New models at kie.ai and BeatAPI are not reported.
- Account: Sign out everywhere ends all sessions. Change password ends the sessions on other devices.
- Two-factor sign-in: Set up shows a QR code and the key for an authenticator app. Switch on needs a code from the app and the current password; it shows 10 recovery codes once and ends the sessions on other devices. New recovery codes and Switch off need the current password.
- Message when a job ends: Switch on asks the browser for permission and shows a test message. It applies to this browser only; see [Message when a job ends](#message-when-a-job-ends).
- Folder template: the folders of new projects, one path per line, for example `Referenzen/Characters` or `Assets/Props`, not in `Inbox/`. Default: `Referenzen`, `Shots`, `Assets`, `Images`. Folder for references names the folder for uploaded references. A project that has only the folder from `FOLDER_REFERENCES` keeps using it.
- Folder order: the order of the top folders in the gallery, on Generate, in Move to and in the Inbox, for every project. A folder moves by dragging or with ↑ and ↓. Subfolders stand below their folder by name. Ticked folders appear in the Library; none ticked: all.
- Server: the values from `.env`, read-only. Changes apply after a restart.
- Test public link: see [First test](#first-test).
- Recent public access: the newest 10 requests to `/webtemp`. Show all lists the last 50.

### Sign-in

![Sign-in page](docs/screenshots/sign-in.webp)

- Without a session only `/login`, `/login/code`, `/setup`, `/healthz`, `/favicon.ico`, `/static/*` and `/webtemp/*` answer.
- A session lasts 30 days from its last use.
- With two-factor sign-in on, the password leads to six boxes for the code from the app. The last digit signs in; pasting fills all boxes. Each code works once. After 5 wrong codes or 5 minutes the password is asked again. Use a recovery code takes one of the recovery codes instead; each works once.
- After 10 failed attempts from one IP within 15 minutes, that IP is refused until the oldest of these failures is 15 minutes old. An IPv6 address counts with its whole /64 network. Wrong setup codes, wrong codes from the app and wrong current passwords on the Settings page count too.
- After 10 wrong codes for one user within 15 minutes, the code step refuses that user, from any IP, until the oldest of them is 15 minutes old.
- Each failure writes one log line, for example for CrowdSec: `login failed ip=203.0.113.9 user="admin"`. A wrong code from the app writes `login code failed ip=… user="…"`, the Settings page `password change failed` or `two-factor change failed`.
- Each sign-in needs 64 MiB of memory for a moment (scrypt); at most two run at once.

The first user and a forgotten password: see [Installation](#first-user-and-forgotten-password).

## On the phone

A tab bar at the bottom holds Projects, Generate, Inbox, Gallery and More (Jobs, Costs, Trash, Settings, language, Sign out).

<table>
  <tr>
    <td><img src="docs/screenshots/phone-generate.webp" alt="Generate page on a phone" width="260"></td>
    <td><img src="docs/screenshots/phone-gallery.webp" alt="Gallery page on a phone" width="260"></td>
    <td><img src="docs/screenshots/phone-lightbox.webp" alt="Large view on a phone" width="260"></td>
  </tr>
  <tr>
    <td>Generate: the Library follows below the job card.</td>
    <td>Gallery: the Folders chip replaces the tree; the tile tools are always visible.</td>
    <td>Large view: the details follow below the image.</td>
  </tr>
</table>

## How it works

The services accept reference images only as public HTTPS URLs. For each job the Atelier copies the chosen references into `BASE_DIR/_webtemp/<token>/` and hands the service links like `https://atelier.example.com/webtemp/<token>/ref-01.png`.

- The token has 256 bits of randomness and is new for every job.
- The files are named `ref-01.png`, `ref-02.jpg`, …, so no project or file names leave the NAS.
- A reference that a model does not take in its format or size is handed over as a PNG that fits.
- `/webtemp` serves only these PNG, JPEG and WebP files, by GET or HEAD. There is no directory listing; other paths answer 404.
- The copies are deleted when the job has finished (`WEBTEMP_DELETE_ON_COMPLETE=true`). The links stop working after `WEBTEMP_TTL_MINUTES` (default 60) in any case. A background task deletes expired folders every minute and at start.
- Every request to `/webtemp` is logged: time, IP, the first 8 characters of the token, file, status and client.

Everything else needs the app's own login ([Sign-in](#sign-in)). Authelia in front of the app is still recommended.

## Folders

```
<BASE_DIR>/                  NAS share
  .visuai-atelier            marker file (BASE_DIR_MARKER)
  _webtemp/                  temporary public copies for the services
  <Project>/
    Inbox/                   new results, not yet named
    Referenzen/              reference images and sheets
    Shots/                   finished video files
    Assets/                  objects, locations, costumes
    Images/                  other images
    _original/               images as the service delivered them
    _meta/                   one JSON file per generated image or clip
    _trash/                  deleted images, one folder per day
<DATA_DIR>/                  local disk
  atelier.db                 SQLite: users, sessions, jobs, presets, drafts, settings, trash, access log
  atelier.db.v<number>       copy from before a database change, see Updating
  thumbs/                    thumbnail cache
```

`Referenzen`, `Shots` and `Assets` come from the Folder template on the [Settings](#settings) page, the other names from `.env` (`FOLDER_*`). `atelier.db` and its copies hold the keys of the services in plain text. The app gives them mode 600, whatever `UMASK` says: only `PUID` and root can read them. Protect backups of `DATA_DIR` like a password.

## Installation

### Getting the files

On the server (Debian or Ubuntu). The image `fardem/visuai-atelier` comes from Docker Hub; the server only needs `.env` and `docker-compose.yml`.

1. Create a folder for the app, for example `/opt/visuai-atelier`:

   ```bash
   mkdir -p /opt/visuai-atelier
   ```

   ```bash
   cd /opt/visuai-atelier
   ```

2. Download the example configuration as `.env` and the example compose file as `docker-compose.yml`:

   ```bash
   curl -fsSL -o .env https://raw.githubusercontent.com/fardem/visuai-atelier/main/.env.example
   ```

   ```bash
   curl -fsSL -o docker-compose.yml https://raw.githubusercontent.com/fardem/visuai-atelier/main/docker-compose.example.yml
   ```

All following commands run in this folder. Relative paths in `.env` count from here, too.

The downloaded `docker-compose.yml`:

```yaml
# Example for docker-compose.yml; CHANGELOG.md names changes of this example to carry over.
services:
  atelier:
    # To update, set the new version here: README section "Updating".
    image: fardem/visuai-atelier:0.19.0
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

### Running with Docker

1. Fill in `.env`:

   | Variable | Default | Meaning |
   |---|---|---|
   | `HOST_BASE_DIR` | required, e.g. `../projects` | Folder of the NAS share with the projects |
   | `HOST_DATA_DIR` | required, e.g. `./data` | Folder on the local disk for database and thumbnails. Not on the NAS: SQLite locking over SMB/NFS is unreliable |
   | `PUID`, `PGID` | `1000` | User and group that own new files on the share. `stat -c 'PUID=%u PGID=%g' <folder>` shows them for a folder SMB users already work in |
   | `PUBLIC_BASE_URL` | required | Public HTTPS address of the app, as the services and the browser reach it |
   | `FORWARDED_ALLOW_IPS` | `10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` | Proxies that may set `X-Forwarded-For` (see [Reverse proxy](#reverse-proxy-npmplus-and-authelia)) |
   | `UMASK` | empty: `022` | Permission mask for new files and folders. `002` lets the group write too (files 664, folders 775), as Samba does |
   | `UPLOAD_MAX_MB` | `200` | Largest upload per request, all files together |
   | `WEBTEMP_TTL_MINUTES` | `60` | Minutes until a public reference link expires (1 to 1440) |
   | `TRASH_DAYS` | `30` | Days until deleted images and their originals are removed for good |
   | `ACCESS_LOG_DAYS`, `THUMB_CACHE_DAYS` | `30` | Days to keep the access log and unused thumbnails |
   | `THUMBNAIL_WORKERS` | `2` | Thumbnails rendered at the same time |
   | `BASE_DIR_MARKER` | `.visuai-atelier` | Marker file on the share (step 3). Empty: no check |
   | `DEFAULT_LANGUAGE` | `en` | `en`, `de` or `tr`; the language chosen in the app wins |

   `HOST_BASE_DIR` and `HOST_DATA_DIR` may be relative or absolute. A relative path counts from the folder with `docker-compose.yml` and starts with `./` or `../`; a bare name such as `data` becomes a Docker volume instead of a folder.

   `BASE_DIR` and `DATA_DIR` stay at `/atelier/base` and `/atelier/data`: the mount points inside the container. The comments in `.env` describe the other settings (folder names, hand-over). The port (`3060`) and the NPMplus network are set in `docker-compose.yml`.

2. Define a helper that reads a value from `.env` (only for the next two steps):

   ```bash
   env_value() { sed -n "s/^$1=[[:space:]]*//p" .env | tail -n 1; }
   ```

   Create the data folder and give it to the app user (as root, leave out `sudo`):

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

   Without this file the app does not start. If the share is not mounted, for example right after a reboot, the container restarts until it is, instead of writing projects to the local disk. `docker compose logs atelier` names the reason.

4. Start. The first start downloads the image:

   ```bash
   docker compose up -d
   ```

5. Check:

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer is `{"status":"ok","version":"0.19.0"}` with the running version.

### First user and forgotten password

1. At the first start there is no user, and the log shows a setup code:

   ```bash
   docker compose logs atelier
   ```

   ```text
   No user yet. Open /setup and enter the code XXXX-XXXX
   ```

2. Open `/setup` and enter the setup code, a username and a password of at least 10 characters. The code is new at every start until the first user exists.
3. A forgotten password is set anew on the command line; this also ends all sessions of the user:

   ```bash
   docker compose exec -it atelier python -m visuai_atelier.users reset-password <name>
   ```

4. Two-factor sign-in without the phone and without recovery codes: switch it off on the command line, then sign in with the password:

   ```bash
   docker compose exec -it atelier python -m visuai_atelier.users disable-2fa <name>
   ```

### Keys of the services

Open Settings, click Set up at the service and enter its key: reAPI from <https://reapi.ai/settings/apikeys>, kie.ai from <https://kie.ai/api-key>, BeatAPI from <https://beatapi.io/dashboard/apikeys>. One of them is enough. Most models at BeatAPI need an account with a deposit. Without a key the app runs, but generating, prices and the balance are off. The addresses only change if a service moves them.

`REAPI_API_KEY`, `REAPI_BASE_URL` and `REAPI_MCP_URL` from an older `.env` fill only entries the app does not have yet. Delete them from `.env` afterwards; the card Services lists any that remain.

### Security: who can reach the app

- `"3060:3060"` (default in `docker-compose.yml`): the whole LAN reaches the login page at `http://<server-ip>:3060`. Enough for a first test.
- `"127.0.0.1:3060:3060"`: only the server itself. Use this once NPMplus works; NPMplus reaches the app over its Docker network and does not need the port.
- Devices in the `FORWARDED_ALLOW_IPS` ranges are trusted to send `X-Forwarded-For`. A device in these ranges can therefore fake its IP and avoid the login throttle.

### Reverse proxy (NPMplus) and Authelia

NPMplus reaches the app over its Docker network. In `docker-compose.yml`, remove `# ` in front of the two `networks:` lines in the service and in front of the `networks:` block at the end:

```yaml
    networks:
      - npm_external-net

networks:
  npm_external-net:
    # created by NPMplus, so compose only joins it
    external: true
```

The network must exist (`docker network ls`). If NPMplus uses another one, put its name in both places. Then restart with `docker compose up -d`; the port keeps working.

Create a proxy host for the subdomain in NPMplus, with HTTPS and Authelia in front:

| Field | Value |
|---|---|
| Scheme | `http` |
| Forward Hostname / IP | `visuai-atelier` |
| Forward Port | `3060` |

If an upload ends with "413 Request Entity Too Large" from NPMplus, add this to the proxy host's custom configuration, with a value of at least `UPLOAD_MAX_MB`:

```nginx
client_max_body_size 200m;
```

Authelia needs one exception: the services fetch the references from `/webtemp/` without a login. The rule for `/webtemp/` must come before the general rule:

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

NPMplus sends the client IP in `X-Forwarded-For`. The app accepts that header from the private ranges, which covers NPMplus on the shared Docker network. To narrow it, set `FORWARDED_ALLOW_IPS` to the subnet that `docker network inspect npm_external-net` shows.

### Install as an app

In Edge or Chrome, open the Atelier and choose "Install app". It then has its own window and a desktop icon. This also works behind Authelia.

### Updating

Read [CHANGELOG.md](CHANGELOG.md) first: each version says whether `.env` or `docker-compose.yml` need changes, and lists update steps where one is needed.

1. In `docker-compose.yml`, set the new version in the line `image: fardem/visuai-atelier:0.19.0`.
2. Download the image and restart:

   ```bash
   docker compose up -d
   ```

`curl -fsS http://127.0.0.1:3060/healthz` shows the running version.

If a version changes the database, the app first copies it to `atelier.db.v<number>` in `DATA_DIR`; the number is the old database version. [CHANGELOG.md](CHANGELOG.md) names the versions that change the database.

Going back to an older version: if the database has not changed since then, step 2 is enough. Otherwise the older version needs the copy. Jobs since the update are then missing from the database; their images stay on the share.

1. Stop the app and put the copy back (`HOST_DATA_DIR` is `./data` here, the old database version 9; as root, leave out `sudo`):

   ```bash
   docker compose stop
   ```

   ```bash
   sudo cp -a data/atelier.db.v9 data/atelier.db.old && sudo rm -f data/atelier.db data/atelier.db-wal data/atelier.db-shm && sudo mv data/atelier.db.old data/atelier.db
   ```

2. In `docker-compose.yml`, set the old version, then start with `docker compose up -d`.

### Upgrading from 0.8

At the first start the database is migrated from version 3 to 10. Migrations only go forward: going back to 0.8.0 needs the copies from step 1.

1. Stop the app. Note the commit that `git rev-parse` prints: 0.8.0 has no tag. Copy the data folder (`HOST_DATA_DIR`, here `./data`; as root, leave out `sudo`) and `.env`: step 4 removes the reAPI key from `.env`, and 0.8.0 reads the key only from there.

   ```bash
   docker compose stop
   ```

   ```bash
   git rev-parse --short HEAD
   ```

   ```bash
   sudo cp -a data data-0.8.0
   ```

   ```bash
   cp .env .env-0.8.0
   ```

2. Update and start. In `docker-compose.yml`, replace the two lines `build: .` and `image: visuai-atelier` with `image: fardem/visuai-atelier:0.19.0`, then:

   ```bash
   docker compose up -d
   ```

3. Create the first user with the setup code from the log: see [First user and forgotten password](#first-user-and-forgotten-password). Authelia stays in front; the app's own sign-in follows. The Authelia rule for `/webtemp/` stays as it is.
4. At the start in step 2 the app takes `REAPI_API_KEY`, `REAPI_BASE_URL` and `REAPI_MCP_URL` over from `.env` ([Keys of the services](#keys-of-the-services)). Open Settings; under Services, reAPI shows the balance. Delete the three lines from `.env`, then restart:

   ```bash
   docker compose up -d
   ```

   The card Services then lists no values from `.env`.

5. Check the version, then run the [First test](#first-test):

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer contains `"version":"0.19.0"`.

6. Close the installed app (Edge, Chrome) once and open it again.

`.env` and `docker-compose.yml` need no other change. The comment "The app has no login of its own" in an old `docker-compose.yml` is outdated and has no effect. The Alibaba and Kuaishou models need no setting; they appear in the model chip.

Back to 0.8.0 (`<commit>` is the commit from step 1; as root, leave out `sudo`):

```bash
docker compose stop
```

```bash
git checkout <commit>
```

```bash
test -d data-0.8.0 && sudo rm -rf data && sudo cp -a data-0.8.0 data
```

```bash
cp .env-0.8.0 .env
```

0.8.0 has no image on Docker Hub. In `docker-compose.yml`, replace the line `image: fardem/visuai-atelier:0.19.0` with the two lines `build: .` and `image: visuai-atelier`, then build and start:

```bash
docker compose up -d --build
```

`data` must be deleted, not copied over: a leftover `atelier.db-wal` or `atelier.db-shm` from 0.19.0 would be applied to the 0.8.0 database and damage it. Jobs since the upgrade are then missing from the database; their images stay on the share.

## First test

1. Open the Atelier, create a project and put an image into its `Referenzen` folder.
2. Open Settings, choose the image under Test public link and click Create test link.
3. Open the link in a private browser window: it must load without login.
4. Open the Atelier itself in a private window: it must show a login (Authelia's, if it is in front, then the app's own).
5. Check whether CrowdSec AppSec blocks the request. Recent public access on the Settings page shows every request with its status.

## Check the connection

Settings → Services → the key of a service → Test connection shows the balance and costs nothing.

For reAPI, the same check runs on the command line with the key and addresses from the database:

```bash
docker compose exec atelier python -m visuai_atelier.reapi.mcp
```

It prints the credit balance and the price of one GPT Image 2.6 Sunburst image at 1920×1088. Neither costs anything.

Whether the kie.ai prices in the app still match its public price list:

```bash
docker compose exec atelier python -m visuai_atelier.kie.price_check
```

It lists every price that differs from `kie/prices.py`, also those that the daily check has taken over, and changes nothing. The same for BeatAPI:

```bash
docker compose exec atelier python -m visuai_atelier.beatapi.price_check
```

## Models

The model chip opens three columns: Provider, Model and Channel. Choosing a provider selects its first model; the channel column appears only for a model with more than one channel. Default: OpenAI · GPT Image 2.6 Sunburst · standard, 16:9 Full HD, 1 image. Default for video: Kuaishou · Kling 4.5 Preview, 480p, 5 s. Without a draft, Generate opens with the settings of the last job sent; the service always comes from the settings.

### Models on reAPI

| Provider | Model | Channels | Settings (default) | References | Prompt characters | Images per job |
|---|---|---|---|---|---|---|
| OpenAI | GPT Image 2.6 Sunburst, Flare | standard, adobe, official | Quality (max), Complexity (high) | 16 | 32,000 | 10 |
| OpenAI | GPT Image 2.5 Sunburst, Flare | standard, adobe, official | Quality (max) | 16 | 32,000 | 10 |
| OpenAI | GPT Image 2 | standard, adobe, official, beta | Quality (high), on adobe and official only | 16 | 32,000 | 10 |
| Google | Nano Banana 3 | standard, official | Thinking (high) | 14 | 262,144 | 10 |
| Google | Nano Banana 2.1 | standard, official | Thinking (high) | 14 | 262,144 | 10 |
| Google | Nano Banana 2 Lite | standard | none | 10 | 20,000 | 10 |
| ByteDance | Seedream 5.5 | standard | none | 10 | 32,000 | 10 |
| ByteDance | Seedream 5.0 Pro, Flash | standard | none | 10 | 32,000 | 10 |
| ByteDance | Seedream 5.0 Lite | standard | none | 14 | 4,000 | 10 |
| MiniMax | MiniMax H3, H3 Highspeed | standard | Prompt enhancement (on) | 16 | 32,000 | 10 |
| Alibaba | Qwen Image 3.0 Pro | standard | Prompt enhancement (off) | 3 | 20,000 | 6 |
| Alibaba | Qwen Image 3.0 | standard | Prompt enhancement (off) | 3 | 20,000 | 6 |
| Alibaba | Qwen Image 2.1 | standard | Prompt enhancement (on) | 10 | 5,000 | 10 |
| Alibaba | Qwen Image 2 | standard | none | 1 | 800 | 10 |
| Alibaba | Wan 2.7 Image Pro | standard | Thinking mode (on) | 9 | 5,000 | 4 |
| Alibaba | Wan 2.7 Image | standard | Thinking mode (on) | 9 | 5,000 | 4 |
| Alibaba | Z-Image Pro | standard | Prompt enhancement (off) | none | 32,000 | 10 |
| Alibaba | Z-Image | standard | none | none | 1,000 | 10 |
| Kuaishou | Kling Image 4 | standard | none | 10 | 21,000 | 9 |
| Black Forest Labs | FLUX 3 Image | standard | none | 10 | 20,000 | 10 |
| Black Forest Labs | FLUX.2 Pro | standard | none | 8 | 20,000 | 10 |
| Meta | Muse Image 2 | standard | none | 10 | 32,000 | 10 |

- Channels: on GPT Image and Nano Banana, standard is a flat price per image; adobe is priced by quality level, official is billed by tokens. MiniMax is billed by tokens although its channel is named standard. Official at a high quality can cost much more; check the price before sending.
- Qwen Image 3.0, 3.0 Pro and Kling Image 4 charge 3 credits per reference.
- Sunburst is meant for details and consistency (references, start frames). Flare is fast and good at layouts.
- On a model change, settings the new model also has keep their value; the others take its defaults. If more references are chosen than the new model takes, or the prompt is too long, a note says so and Generate stays blocked. Nothing is removed or shortened automatically.
- Z-Image and Z-Image Pro take no reference images. The Library shows "This model takes no reference images." and adds no image to the row.
- The size goes to the model in one of three forms. The Atelier then scales the result to cover the target size and crops the centre.
  - Pixel size: GPT Image 2.6 and 2.5, Seedream 5.5, 5.0 Pro and 5.0 Flash, both MiniMax models, Qwen Image 3.0 and 3.0 Pro, both Wan 2.7 models, Z-Image Pro, FLUX.2 Pro and Muse Image 2. For GPT Image, FLUX and Muse the Atelier rounds both edges up to a multiple of 16 (1920×1088).
  - Aspect ratio and level: GPT Image 2, Nano Banana 3 and 2.1 (1k, 2k, 4k), Seedream 5.0 Lite (2K, 3K, 4K), Qwen Image 2.1 (1K, 2K), Kling Image 4 (2k, 4k) and FLUX 3 Image (1k, 1.5k, 2k, 4k).
  - Aspect ratio only: Nano Banana 2 Lite, Qwen Image 2 and Z-Image. Z-Image gets 21:9 as 16:9; Qwen Image 2 does too when no reference is chosen.
- A size larger than the model delivers is marked "upscaled" in the size list. This applies to:
  - 4K UHD on Seedream 5.0 Pro and Flash and Muse Image 2 (limit about 4.6 megapixels), Qwen Image 3.0, 3.0 Pro and 2.1, both Wan 2.7 models and Z-Image Pro
  - 4K UHD and 1:1 in 2K on FLUX.2 Pro (limit 4 megapixels)
  - Nano Banana 2 Lite above about 1 megapixel (it delivers about 1376×768 at 16:9)
  - Qwen Image 2 above 2,073,600 pixels (1920×1080) and Z-Image above 921,600 pixels (1280×720)
- Wan 2.7 Image Pro delivers 4K UHD at full size when no reference is chosen; the size list marks it "upscaled" all the same.
- Seedream's smallest size is about 0.9 megapixels: XGA (1024×768) is asked for at 1120×832 and scaled down.
- GPT Image 2 standard and beta, Nano Banana, Seedream, Qwen Image 2.1 and 2, both Z-Image models, both FLUX models and Muse Image 2 make one image per request; the Atelier sends one request per image, still as one job. The other models make all images of a job in one request.
- Nano Banana 3 and 2.1 take Thinking: minimal, medium or high.
- Wan 2.7 Image and Image Pro take Thinking mode: on or off. It acts only without reference images.
- Seedream 5.0 Lite takes JPEG and PNG references up to 36 megapixels; the Atelier hands WebP and larger images over as PNG that fits.
- Kling Image 4 takes JPEG and PNG references only; the Atelier hands WebP over as PNG. reAPI requires each side of a Kling reference to be at least 300 px and its aspect ratio to lie between 2:5 and 5:2.
- Seedream 5.0 Pro charges an image even when its content filter blocks it.
- Muse Image 2 takes references of together 11 MiB; larger ones are handed over smaller.
- MiniMax Prompt enhancement on: MiniMax first rewrites a short prompt into a detailed description. Off sends the prompt word for word; MiniMax allows that only without references, so with references the Atelier shows "Price unknown" and sends nothing.
- Prompt enhancement on Qwen Image 3.0, 3.0 Pro and 2.1 and Z-Image Pro: on lets the model expand the prompt. Off sends the prompt word for word, also with references.

### Models on kie.ai

kie.ai has 23 image models. MiniMax H3 Highspeed, Z-Image Pro, FLUX 3 Image and Muse Image 2 are missing; FLUX 3 Klein is on kie.ai only. There are no channels. Settings, limits and prices differ from reAPI:

| Model | Settings (default) | References | Prompt characters | Images per job |
|---|---|---|---|---|
| GPT Image 2.6 Sunburst, Flare | Quality (max), Complexity (high) | 16 | 32,000 | 10 |
| GPT Image 2.5 Sunburst, Flare | none | 16 | 20,000 | 10 |
| GPT Image 2 | none | 16 | 20,000 | 10 |
| Nano Banana 3 | none | 14 | 20,000 | 10 |
| Nano Banana 2.1, 2 Lite | none | 10 | 20,000 | 10 |
| Seedream 5.5, 5.0 Pro, 5.0 Flash | none | 10 | 5,000 | 10 |
| Seedream 5.0 Lite | none | 14 | 2,995 | 10 |
| MiniMax H3 | Prompt enhancement (on) | 16 | 5,000 | 10 |
| Qwen Image 3.0, 3.0 Pro | Prompt enhancement (off) | 3 | 5,000 | 10 |
| Qwen Image 2.1 | Prompt enhancement (on) | 10 | 5,000 | 10 |
| Qwen Image 2 | none | 3 | 800 | 10 |
| Wan 2.7 Image, Image Pro | Thinking mode (on) | 9 | 5,000 | 4 |
| Z-Image | none | none | 1,000 | 10 |
| Kling Image 4 | none | 10 | 20,000 | 9 |
| FLUX.2 Pro | none | 8 | 5,000 | 10 |
| FLUX 3 Klein | Prompt enhancement (on) | 10 | 5,000 | 4 |

- GPT Image 2.6 is billed by Quality and level: one Sunburst image in Full HD at max costs about $0.15, on reAPI's standard channel $0.01. With Quality auto the price is unknown.
- All models except MiniMax H3 take an aspect ratio and, where the model has one, a level. The Atelier asks for the smallest level that covers the target size. MiniMax H3 takes the exact pixel size.
- Marked "upscaled": sizes above about 4.2 megapixels on Seedream 5.0 Pro and Flash, the Qwen models, both Wan 2.7 models and FLUX.2 Pro, above about 1 megapixel on Nano Banana 2 Lite and above 1280×720 on Z-Image.
- MiniMax H3 allows Prompt enhancement off with references too.

### Models on BeatAPI

BeatAPI has 16 image models. All have the channel standard; GPT Image 2.6 and Seedream 5.5 also have official.

| Model | Channels | Settings (default) | References | Prompt characters | Images per job |
|---|---|---|---|---|---|
| GPT Image 2.6 Sunburst, Flare | standard, official | Quality (max), on official only | 16 | 5,000 | 10 |
| GPT Image 2.5 Sunburst, Flare | standard | none | 16 | 5,000 | 10 |
| GPT Image 2 | standard | none | 16 | 5,000 | 10 |
| Nano Banana 3, 2.1, 2 Lite | standard | none | 14 | 5,000 | 10 |
| Seedream 5.5 | standard, official | none | 10 | 5,000 | 10 |
| Seedream 5.0 Pro | standard | none | 10 | 5,000 | 10 |
| Seedream 5.0 Lite | standard | none | 6 | 5,000 | 10 |
| MiniMax H3, H3 Highspeed | standard | none | 16 | 5,000 | 10 |
| Qwen Image 2.1 | standard | Prompt enhancement (on) | 10 | 5,000 | 10 |
| Kling Image 4 | standard | none | 10 | 20,000 | 9 |
| Muse Image 2 | standard | none | 10 | 5,000 | 10 |

- Standard is a fixed price per image, except on MiniMax H3, which is billed by tokens. On official, GPT Image 2.6 is billed by tokens and Seedream 5.5 per image and reference.
- One GPT Image 2.6 Sunburst image in Full HD costs $0.015 on standard and about $0.13 on official at max.
- Seedream 5.5 in Full HD, except in 21:9, costs less on official than on standard with at most one reference, more with several.
- Seedream 5.0 Pro and Lite and Kling Image 4 charge for each reference.
- Marked "upscaled": sizes above about 4.2 megapixels on Seedream 5.5 official, Seedream 5.0 Pro and Lite and Qwen Image 2.1, above about 2.4 megapixels on Muse Image 2 and above about 1 megapixel on Nano Banana 2 Lite.
- BeatAPI limits the number of new tasks per minute, for example to 10. Each image is a task of its own, except on Kling Image 4. The Atelier waits up to three minutes for a free place.
- If the answer to a request is lost, the Atelier asks again with the same key; BeatAPI then creates no second task.

### Video models

| Model | Service | Resolutions | Length | Frames | References | Sound |
|---|---|---|---|---|---|---|
| Kling 4.5 Preview | reAPI, kie.ai | 480p, 1080p | 3–45 s | start, end | none | always on |
| Kling 4.5 Preview | BeatAPI | 480p, 1080p | 4–45 s | start, end | none | on/off |
| PixVerse V7 | reAPI, kie.ai | 480p, 720p, 1080p, 2K | 3–45 s | start | 30 | on/off |
| PixVerse V7 | BeatAPI | 480p, 720p, 1080p, 2K | 4–45 s | none | 30 | always on |
| PixVerse V6 | reAPI, kie.ai | 360p, 540p, 720p, 1080p | 1–15 s | start, end | none | on/off |
| HappyWan | reAPI, kie.ai | 480p, 720p, 1080p | 2–45 s | start, end | 50 | on/off |
| HappyWan Prime | reAPI, kie.ai | 480p, 720p, 1080p, 4K | 2–45 s | start, end | 50 | on/off |
| HappyWan, HappyWan Prime | BeatAPI | 480p, 720p, 1080p | 4–45 s | start, end | 50 | on/off |
| Seedance 2.6 | all | 720p, 1080p, 4K | 4–30 s | start, end | 30 | on/off |
| Seedance 2.5 | all | 480p, 720p, 1080p, 4K | 4–30 s | start, end | 30 | on/off |
| Veo 3.1 Lite | kie.ai | 720p, 1080p, 4K | 4, 6, 8 s | start, end | 3 (8 s) | always on |
| Veo 3.1 Lite | reAPI | 720p, 1080p, 4K | 8 s | none | none | none |
| Veo 3.1 Lite, Fast | BeatAPI | 720p, 1080p, 4K | 8 s | start, end | 3 | always on |
| Veo 3.1 Quality | reAPI | 720p, 1080p, 4K | 8 s | start, end | none | none |
| Gemini Omni 1.2 Flash | reAPI, kie.ai | 360p, 720p, 1080p, 4K | 3–15 s | start, end | 6 | always on |
| Gemini Omni 1.2 Flash | BeatAPI | 720p, 1080p, 4K | 3–15 s | start, end | 6 | always on |
| FLUX 3 Video | reAPI | 720p, 1080p | 5–20 s | start, end | none | on/off |
| Muse Video 2 | reAPI | 720p | 4–30 s | start, end | 20 | always on |
| Muse Video 2 | kie.ai | 720p | 4–30 s | none | 20 | always on |
| Muse Video 2 | BeatAPI | 720p | 4–30 s | none | 20 | on/off |
| Vidu Q4 | reAPI, kie.ai | 540p, 720p, 1080p, 2K, 4K | 3–16 s | start | 15 | on/off |
| Grok Imagine Video 1.5 | reAPI | 480p, 720p | 6–15 s | start | none | always on |
| Grok Imagine Video 1.5 | kie.ai | 480p, 720p, 1080p | 1–15 s | start, end | 1 | on/off |
| Grok Imagine Video 1.5 | BeatAPI | 480p, 720p, 1080p | 1–15 s | start | 7 | always on |

- Vidu Q4, Grok on reAPI and PixVerse V7 on BeatAPI need an image. The others also make a clip from the prompt alone.
- Grok on kie.ai: with an end frame from 3 s on. Grok in 1080p takes one image at most.
- Gemini Omni: with a start and an end frame up to 10 s. It has 16:9 and 9:16 only.
- Veo 3.1 Quality is untested: another service switched it off on 2026-12-12, reAPI still lists it. The Veo 3.1 models on reAPI deliver without sound, according to its documentation.

- PixVerse V6 on reAPI makes a clip with start and end frame only in 5 or 8 s.
- Seedance 2.5 on reAPI has three channels: pr (up to 1080p), eco (720p and 1080p) and face (all four).
- Delivered as H.265: Seedance 2.6 in 1080p and 4K, Vidu Q4 in 2K and 4K, Seedance 2.5 and HappyWan Prime in 4K.
- FLUX 3 Video delivers 1280×704 at 720p and 16:9.

## Versioning

- The version follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. Before 1.0.0, every release may change behaviour.
- It is set in one place, `src/visuai_atelier/__init__.py`, and shown in the page footer and at `/healthz`.
- Every change is listed in [CHANGELOG.md](CHANGELOG.md). A test fails if the current version has no section there.
- The image tag in `docker-compose.example.yml` is the version, and `README.md` and `DOCKERHUB.md` show that file word for word. A test fails if they differ.

### Release

A tag `v<version>` runs `.github/workflows/release.yml`:

1. the tests, and a check that the tag matches `__version__`;
2. the image `fardem/visuai-atelier` for `linux/amd64` and `linux/arm64` on Docker Hub, with the tags `<version>`, `<major>.<minor>` and `latest`;
3. the GitHub release, with the version's section of `CHANGELOG.md` as its text.

The Docker Hub page shows `DOCKERHUB.md`. `.github/workflows/dockerhub-description.yml` copies it there whenever it changes on `main`; Actions → Docker Hub description → Run workflow does it by hand.

Both workflows need the repository secret `DOCKERHUB_TOKEN`: a Docker Hub access token of `fardem` with Read, Write, Delete. GitHub: Settings → Secrets and variables → Actions.

After the release commit is on `main`, create the tag in one of two ways:

- GitHub: Releases → Draft a new release → tag `v0.19.0`, target `main` → Publish release. The workflow then writes the text.
- Command line:

  ```bash
  git tag v0.19.0
  ```

  ```bash
  git push origin v0.19.0
  ```

GitHub → Actions → Release shows the run. If it fails because `DOCKERHUB_TOKEN` is missing or wrong, set the secret and click Re-run all jobs.

## Development

Requires Python 3.13.

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -c constraints.txt -e '.[dev]'
```

```bash
timeout 600 .venv/bin/pytest
```

The browser tests open the pages in Chromium, with fake services. They run only when asked for:

```bash
.venv/bin/pip install -c constraints.txt -e '.[dev,browser]'
```

```bash
.venv/bin/playwright install --with-deps chromium
```

```bash
timeout 1200 .venv/bin/pytest -m browser
```

`CHROMIUM_PATH` names a Chromium that is already installed; the second command is then not needed.

`constraints.txt` holds the package versions of the image and the tests. To update them, install the newest ones, run the tests, then write the file again:

```bash
.venv/bin/pip install -U --upgrade-strategy eager -e '.[dev,browser]'
```

```bash
.venv/bin/pip freeze --exclude-editable > constraints.txt
```

`scripts/measure_share.py` times the folder listings on the real share, to compare two versions. It only reads and takes half a minute:

```bash
docker compose exec -T atelier python - < scripts/measure_share.py
```

Run locally with a `.env` whose `BASE_DIR` and `DATA_DIR` point to local folders, with the marker file in `BASE_DIR` or `BASE_DIR_MARKER=` empty:

```bash
.venv/bin/uvicorn visuai_atelier.main:create_app --factory --reload
```
