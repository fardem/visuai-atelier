# Visu.AI Atelier

Self-hosted web studio for AI image and video generation via [reAPI](https://reapi.ai), [kie.ai](https://kie.ai) and [BeatAPI](https://beatapi.io). It keeps reference images and results per project on a NAS share, sends references to the model in a fixed order and stores images at the exact target size; clips are stored as the service delivers them.

The concept (German) is in [docs/concept.md](docs/concept.md).

![Generate page](docs/screenshots/generate.webp)

## Contents

- [Pages](#pages): [Generate](#generate), [Presets and snippets](#presets-and-snippets), [Video](#video), [Library and Large view](#library-and-large-view), [Projects](#projects), [Inbox](#inbox), [Gallery and files](#gallery-and-files), [Storage folders](#storage-folders), [Jobs and costs](#jobs-and-costs), [Message when a job ends](#message-when-a-job-ends), [Trash](#trash), [Settings](#settings), [Sign-in](#sign-in)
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
- Model row: provider · model · channel, the service, the settings of the model, and `i` for its limits. See [Models](#models). A setting keeps its value when a model or service in between does not have it.
- Service: the menu lists the services that offer the model, have a key and are active. Each shows its price or the reason why it cannot do the job, for example `no 1080p` or `References: max. 10`. The preselection comes from the chosen preset or from [Settings](#settings); a change applies to the model group until the page is reloaded.
- The prompt grows up to 12 lines. ✕ in the prompt is Clear prompt and references.
- The mark on each reference is the name under which the model knows it: `Image 1` for most models, `@Image 1`, `@Image1`, `@image1`, `@image_1`, `Image1`, `reference image 1` or `<Picture 1>` for some. Use the same name in the prompt:

  > Put the red bag from Image 2 into the scene from Image 1. Keep the lighting of Image 1.

  If the prompt names a number without a chosen image, a note says so. It does not block Generate.
- Drag a reference to reorder; on a touch screen, hold it first. A click on its mark makes it the first. ✕ removes it.
- Role: a short text under each reference, for example "red boat, shape and colour". It is sent before the prompt as `Image 1: red boat, shape and colour`. Empty roles are left out. Send roles switches them off, the texts stay. Enter goes to the next role.
- The app remembers the role last sent with an image and fills it in the next time. To make it forget a role, empty the field and send.
- The counter counts the whole text that is sent: roles, text before the prompt, prompt, text after it. A click on it shows the parts. Without roles and texts the prompt is sent exactly as typed.
- If more references are chosen than the model takes, or the text is too long, a note says so and Generate stays blocked. Nothing is removed or shortened automatically.
- Aspect ratios: 16:9, 9:16, 4:3, 3:4, 1:1, 21:9. Sizes: XGA (1024×768) to 4K UHD (3840×2160).
- The price is an estimate in US dollars. For reAPI it comes from its free `estimate_cost`, for kie.ai and BeatAPI from price lists in the app (`kie/prices.py`, `beatapi/prices.py`), in which the daily check on the [Settings](#settings) page replaces changed prices. "Price unknown" means there is no estimate for the job, or the service did not answer in time.
- A line below the model says if the service no longer offers it, has changed its fields or refused the last job with it for that reason. The job can still be sent. The line about changed fields goes away with Mark as read in Settings.
- Generate or Ctrl/⌘+Enter sends exactly one job, also on a double click: the button is blocked for one second after the start. It is also blocked while files are uploaded.
- The line Last job names model, service and state, links to the job and to its images in the Inbox, and gives the reason if the job failed.
- A reference shows "missing" if it was deleted, moved to another project, or renamed or moved on the NAS. Generate stays blocked until it is removed. An image that the app renamed, moved within the project or saved from the Inbox stays in the draft and in earlier jobs.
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
- The texts before and after the prompt stand above and below it. A click opens one for this job; Leave out takes it out of the job. The preset stays as it is. Texts typed for a new preset apply to the form at once.
- Service of a preset: As in Settings, or one service for good. If the fixed service has no key, is switched off or does not have the model, another one is used and the message names both.
- A snippet is put in at the caret. It is yellow while its text stands in the prompt; another click takes it out. `+` takes the marked text of the prompt.
- Both apply to all projects or to the current one. Drag a tag or a line of the list to change the order; in the list also Alt+↑ and Alt+↓.
- If a project is gone, its entries stay in the list, marked "without a project". Edit assigns them again.

### Video

![Generate page for video](docs/screenshots/generate-video.webp)

- The first chosen image is the start frame, the second the end frame. Drag to swap them. Without a frame the clip is made from the prompt alone. Some models need an image; without one, a line says so and Generate stays blocked.
- Models that take both frames and references have the chip Frames / References. A job takes one of the two. If another model or service turns frames into references or the other way round, a line below the images says so.
- Length: type the seconds or use the slider. The range is that of the model, at most 45 s.
- Times in the prompt set the length: sections from 0 such as `0–2 s … 2–5 s … 5–8 s` or `0:00–0:05`, `Duration: 8 s`, `8-second shot`, also in German and Turkish. If the model does not offer that length, the next longer one is set. A length you set yourself stays until the times in the prompt change. Without times in the prompt, those in the text after it count, then those in the text before it, then the length of the preset.
- Start and end frames have no roles.
- With a start frame the clip has its aspect ratio, and the ratio chip is hidden. Veo 3.1 and Gemini Omni keep the chip; Gemini Omni crops the frames to the ratio. Grok on kie.ai also follows a reference. HappyWan on BeatAPI takes the nearest of its ratios, for example 4:3 for a start frame in 3:2.
- Generate asks first and shows model, resolution, length and price. One job makes one clip.
- Extend clip in the [Large view](#library-and-large-view) opens this page with the clip as the source. See [Extend a clip](#extend-a-clip).
- Some resolutions come as H.265 and are marked so. If the browser does not play H.265, a line below the prompt says so. The preview image is always shown.
- A clip leaves two files: `Inbox/<job>_<n>.mp4` as the service delivered it, and `_meta/<job>_<n>.json`. There is no copy in `_original/`.
- A running clip is polled for up to 2 hours. After that its outcome is unknown; Check again asks once more.

#### Extend a clip

![Generate page with a clip to extend](docs/screenshots/extend-clip.webp)

Muse Video 2 continues a clip with the same people and the same place, at reAPI, kie.ai and BeatAPI. The source can be any clip of the project, also an uploaded one.

- The result is a clip of its own. It starts with the last frame of the source and holds only the new part. The Atelier does not join the two.
- Describe in the prompt what happens next. At reAPI and kie.ai a sentence that names the source is sent before the prompt, for example `Continue from the last frame of @Video1.`; the counter shows it with the other parts.
- The new clip has the ratio of the model that is nearest to the source.
- The source can have up to 40 MB at reAPI and 47 MB at BeatAPI. For a larger one, use its last frame as the start frame.
- While a clip is in the card, the model menu lists only models that extend clips, and images cannot be added. ✕ on the clip brings both back.

### Library and Large view

The Library has three tabs. References lists the images of the folders ticked under Folder order and storage folders on the [Settings](#settings) page. With none ticked it lists every folder that the gallery shows, except `Inbox/`. The folders stand in the order of that card. Recent shows the 60 newest of these folders and `Inbox/`. Images directly in the project folder are not listed. Selected shows the references of the card in their order, from every folder and `Inbox/`. Filter and Folder narrow the list; Selected has no Folder.

- Sort (References only): Newest first (default), Oldest first, Name A–Z, Name Z–A. The folder order comes before the sorting.
- Per page: 25, 50 (default) or 100, next to the pages below the tiles. Sort and Per page are kept; Per page also applies to the gallery.
- A click on an image adds it to the reference row; a second click removes it. It stays in the row when its tile is on another page. An image deselected under Selected stays there until the list is loaded again.
- Tiles show the name without its extension; the extension stands next to the folder. The filter does not tell i, ı and İ apart.
- Upload, the `+` tile (Choose files) and files dragged from the file manager onto the card or the Library go into the references folder and join the row. The Library then shows page 1.
- PNG, JPEG and WebP only, checked by content. The size is checked before sending. If one file is not an image or the upload is larger than `UPLOAD_MAX_MB` in total, nothing is stored and a message names the reason.
- Existing files are never overwritten: a taken name gets `-2`, `-3`, …. Characters that Windows does not allow, and `_ . @ #` at the start, are left out of the name.

The Large view opens from every image tile: ⤢ (Show large) on a Library image, a click on a tile in the gallery, the inbox, the trash and on a job page. ← and → step through the images, Esc closes it. A click on an image that is larger than shown gives its own size (1:1), a second click fits it again.

![Large view](docs/screenshots/lightbox.webp)

The details show the service, the processing time and the cost of a generated image or clip. A clip plays in the Large view; the space bar starts and stops it. In the gallery and the inbox it carries a mark with its length. The details of a clip hold these tools:

- `<` and `>` (keys `,` and `.`) step one frame.
- Save: This frame and Last frame store a PNG at the size of the clip. Use as start frame puts it into the references folder and opens Generate with it; the prompt of the draft stays. Only save puts it into `Images/`.
- Frames can be saved from a clip of any size. For a clip ordered below 1080p, Generate again in 1080p opens Generate with its settings, if the model offers 1080p.
- Extend clip opens Generate with the clip as the source ([Extend a clip](#extend-a-clip)). It is there when a service that offers it is active.
- If the browser cannot play a clip, a message says so. Last frame and Download work all the same.

The actions depend on the page:

- Gallery, Library, job page: Use as reference and Use as start frame for an image; Repeat with these settings and Open job for a generated image; Download and Delete at the top right. Delete moves the image into the project's trash and offers Undo. Inbox images under Recent cannot be deleted there.
- Use as start frame opens Generate for a clip. The image replaces the ones chosen there; Undo brings them back.
- Job page: instead of Open job, an image still in the Inbox has Name and save in the inbox.
- Rename (pencil next to the name): for every file in the folders of the gallery, not in the Inbox or the Trash. The extension stays.
- Inbox: the same actions without Delete, plus File name, Folder, Save and Discard in the details. Folder and File name are the ones of the Inbox page. After Save or Discard the next image opens.
- Trash: no Use as reference, no Use as start frame, no Repeat with these settings and no Delete.

### Projects

![Projects page](docs/screenshots/projects.webp)

- Every folder directly in `BASE_DIR` is a project. The numbers on a card are cached for 60 seconds.
- A click on a card opens the project's Generate page. The project chip in the top bar switches projects and stays on the same kind of page.
- New project asks for the Project name: up to 64 characters, valid on Windows and SMB, not starting with `_ . @ #`. With Create folder template (on by default), the project also gets the folders of the Folder template on the Settings page.
- Rename project (pencil on the card) also renames the folder on the NAS. Jobs, costs, presets and drafts stay with the project, and addresses with the old name lead to the new one. It is refused while a job runs in the project, and if the NAS does not allow it, for example because a file in the folder is open.
- Every project gets `Inbox/`, `Images/`, `_original/` and `_meta/`, a new one also the references folder. Selecting an existing folder adds the missing ones. If the app may not create folders there, the project opens with a note.
- Folders starting with `_ . @ #` are never projects; this also hides Synology's `@eaDir` and `#recycle`. Folders with names that are not valid on Windows are listed under "Folders that cannot be used", with the reason.
- If the share is not mounted, the pages say that the folder with the projects cannot be reached. Reload tries again.

### Inbox

![Inbox page](docs/screenshots/inbox.webp)

- Folder stands in the head of each job and counts for all its images. It defaults to the references folder, for clips to `Shots`. A click into the field lists all folders; a new path is created.
- File name stands above each image, without the extension, which stays as it is. The suggestion follows the name saved last in the project, with the next free number in the folder: `boat_night_v2` leads to `boat_night_v3`, `boat` to `boat_v2`. Additions after the number, as in `boat_night_v2_C3`, are left out. Before the first Save the field is empty. A name too long for the field shows its end.
- A name typed by hand stays when the folder changes or another image is saved. An emptied field takes the suggestion again.
- Save, or Enter in the field, moves the image into the folder and renames its JSON in `_meta/` to match. A name that exists in the folder is refused, and the field shows the next free one; nothing is overwritten.
- Discard (trash icon) moves an image into the project's trash and offers Undo. The JSON stays, the file in `_original/` until the image is removed for good ([Trash](#trash)).
- Ticked images open the selection bar with Save and Discard. Save takes each image with its own name and folder.
- If a file was deleted on the NAS, its tile shows "missing". Save then removes the entry.
- If a job ends while the page is open, a line with Reload announces its results. Typed names stay.

### Gallery and files

The gallery manages the images and clips of a project, also from outside the home network where the NAS share is not reachable.

![Gallery page](docs/screenshots/gallery.webp)

- The folder tree also links to Inbox and Trash. Folders stand in the order set under Folder order and storage folders on the [Settings](#settings) page, here and in every folder list. They are listed up to six levels deep.
- The gallery shows every image and clip below the open folder, in one foldable section per folder. `Inbox`, folders starting with `_ . @ #` and files starting with a dot are left out.
- Filter by name; Sort: Newest first (default), Oldest first, Name A–Z, Name Z–A (`F2` before `F10`); View: Large or Small; Per page: 25, 50 or 100, counted across the sections. Sort, View and Per page are kept.
- Each tile has a checkbox, Rename, Download and Delete. With a mouse they appear on hover. Tiles show the name and, at the end of the line, the extension.
- Upload (button, or drop files anywhere on the page) puts images (PNG, JPEG, WebP) and clips (MP4, MOV) into the open folder, checked by content. The other rules are those of the [Library upload](#library-and-large-view). The notice names files that were stored under another name.
- New folder creates one folder in the open folder. Folder names follow the rules for project names.
- Ticked images (Select all works per section, on the shown page) open the selection bar: Move to, Use as reference, Delete. Only images can be references.
- Move to: choose a project and a folder, then Move. A name that exists in the target folder in any letter case is skipped and listed. Dragging tiles onto a folder in the tree moves them too; a drop on the same folder or on Inbox is refused. For up to 20 files the notice offers Undo.
- Rename keeps the extension. Delete asks first. The files go into the project's trash, and the notice offers Undo.
- After Rename, Delete, Move and Undo the gallery shows the same filter and page, also when an action is refused.

A generated image takes its JSON from `_meta/` along. Moved into another project, the JSON is copied there (`moved_from`) and the old one notes the target (`moved_to`). Costs, job history and `_original/` stay with the project where the image was made. If the JSON or the database cannot follow, the move is undone.

The app does not delete folders and renames only project folders; use SMB for the rest.

### Storage folders

A storage folder also holds other files than images and clips, for example music, subtitles and PDFs. On the [Settings](#settings) page, the chip Storage folder sets for each top folder which kinds of files it takes:

![Storage folder](docs/screenshots/storage.webp)

| Kind | Files | A click opens |
|---|---|---|
| Image | PNG, JPEG, WebP | the Large view |
| Video | MP4, MOV | the Large view |
| Audio | WAV, MP3, FLAC, M4A, AIFF | the Large view with the player of the browser; only Safari plays AIFF |
| Text files | TXT, SRT, MD, PDF | the Large view with the first 200 KB; PDF in a new tab |
| Other files (any file) | all files | the menu of the file |

- Upload and Save in the Inbox refuse files of other kinds; if one file of an upload is refused, none is stored. Move to leaves such files where they are and names them. Images and clips are checked by content, other files by their extension. A folder that takes any file also stores unreadable images and clips.
- The folder shows every file in it, also kinds that it does not take. Only files starting with a dot, `Thumbs.db` and `desktop.ini` are left out. The view of the whole project shows only its images and clips.
- View: List (default) or Tiles. A click on Name, Type, Size or Date (UTC) sorts the list, a second click turns the order round.
- The menu ⋯ of a file holds Download, Rename, Move and Delete, and Open for files that the app or the browser can show. A click on a name never downloads the file.

### Jobs and costs

![Jobs page](docs/screenshots/jobs.webp)

- Jobs lists the latest 200 jobs of the project, running ones first, each with a status chip, the service and the processing time. The chip of a failed job shows the message on hover. While a job runs, the list reloads every 3 seconds.
- A job page shows the status (updated every 2 seconds), the service, the processing time, the prompt with Copy, the texts before and after it, the settings, the references with their roles and the results with Download. Copy text sent appears if the text sent differs from the prompt. Repeat with these settings opens Generate filled from the job (`?from=<job id>`); references that are no longer in the project are left out with a note.
- Processing time runs from sending until the results are stored on the server, or until the job ends with an error. After Check again it runs until that fetch.
- Up to 32 jobs run at the same time; further ones wait.
- A job keeps its finished images if others are missing, for example because a content filter blocked them, a file could not be downloaded or a task got no final status. It says how many are missing and why.
- Outcome unknown usually has one of these causes: the answer from the service was lost or the app restarted while sending, the service refused the status request, or there was no final status after 30 minutes (clips: 2 hours). The app never sends such a job again. If the answer was lost, check the task list at the service before sending the job anew.
- Check again, on a failed or unknown job with a task ID, asks the service once more and fetches only the images that are missing. It sends nothing. Images without a task are then shown as failed.
- Results are fetched only from public `https://` addresses, also after a redirect. If a service names another address, the job fails and shows its host.
- After a restart, all open jobs with a task ID are polled again at once. Jobs without one are marked failed or unknown and never sent again.

![Costs page](docs/screenshots/costs.webp)

Costs is the second tab of the Jobs page. It shows what the services charged in US dollars: Today (UTC), Last 30 days, All time, the balance of each service, and a table per month, service, model and channel. This project | All projects switches between the project and the sum of all; All projects also counts projects whose folder no longer exists. 1 credit is $0.001 at reAPI, $0.005 at kie.ai and $1 at BeatAPI. A line below counts the jobs whose cost is not fully known and gives the estimate for the missing part.

### Message when a job ends

The message names the state, the project, the number and kind of the results and the start of the prompt.

- While a page of the Atelier is in front, the message appears in the app with a link to the job. It is left out if the job is visible in the window: on its page, in the list of jobs or in the line Last job.
- Otherwise the browser shows it as a message of the operating system. A click opens the job. Switch this on under Settings, Message when a job ends, in each browser that should show it.
- If it is off or not possible, the title of the tab carries `●` until the tab is in front; then the message appears in the app.

Limits:

- A tab of the Atelier has to be open. A page knows the jobs that ran when it was opened and those sent from this browser since. A job sent from another device is reported after the next change of page.
- Messages of the browser need https or `localhost`. Chrome on Android and Safari on the iPhone do not offer them to a page.
- In the background browsers slow a tab down: the message comes up to a minute late, and from a tab put to sleep only once it is opened again.

### Trash

![Trash page](docs/screenshots/trash.webp)

- Each project has its own trash, for images, clips and the files of storage folders.
- Restore puts a file back. A missing folder is created again, and a name taken meanwhile gets `-2`. A discarded inbox result returns to the inbox.
- Delete for good (trash icon on the tile, confirmed) removes the file at once. Ticked files, or all with Select all, open the selection bar with Restore and Delete for good.
- After `TRASH_DAYS` days (default 30), the housekeeping removes deleted files. It runs at start and every hour.
- When a generated image is removed for good, its file in `_original/` goes too. The original of an image that was moved into another project and deleted there stays.
- On the NAS the trash is the hidden folder `_trash` in the project, one folder per day, with the folder path kept: `_trash/2026-12-18/Images/F1.png`. A generated image's JSON goes into `_trash/<day>/_meta/`, and the image disappears from its job page; restored, it counts as saved again.

### Settings

![Settings page](docs/screenshots/settings.webp)

The page has three groups: Connection and account, Folders, Public links and server.

- Services: one line per service with the number of its model groups, Active, the balance in dollars, for reAPI and kie.ai also in credits, and the state of its key.
  - Active off hides the service on Generate; running jobs are still fetched. Without a key it cannot be switched on. The first key switches it on.
  - A click on the key opens the setup. New key empty keeps the current key. Test connection asks for the balance with the values in the form. Remove key is refused while a job of the service runs. The addresses must use `https://` and must not point to a private or local address.
  - Below stand the model groups. Each belongs to one service; a click moves it there and saves at once. Its service is preselected on Generate. If that service does not have the model, has no key or is off, another one is preselected. A group that a service does not have is not listed there.
- Daily check: the first page opened on a day starts it in the background. It creates no job and costs nothing. New findings put a yellow dot on Settings (on the phone also on More) until Mark as read. After an error the next page an hour later tries again.
  - Models: for reAPI and BeatAPI the app compares the models and the fields they accept with what the first check saw. A model of kie.ai counts as gone when its price list no longer has a row for it. New models are reported for reAPI only. New models and changed fields need an update of the app.
  - Prices: for kie.ai and BeatAPI it compares its own prices with their public price lists. A changed price is taken over and counts for the next estimate. Only reported are: the prices of GPT Image 2.6, which kie.ai lists per token, a price that is more than three times the one in use or less than a third of it, and a row without a clear price.
- Account: Sign out everywhere ends all sessions. Change password ends the sessions on other devices.
- Two-factor sign-in: Set up shows a QR code and the key for an authenticator app. Switch on needs a code from the app and the current password; it shows 10 recovery codes once and ends the sessions on other devices. New recovery codes and Switch off need the current password.
- Message when a job ends: Switch on asks the browser for permission and shows a test message. It applies to this browser only; see [Message when a job ends](#message-when-a-job-ends).
- Folder template: the folders of new projects, one path per line, for example `Referenzen/Characters` or `Assets/Props`, not in `Inbox/`. Default: `Referenzen`, `Shots`, `Assets`, `Images`. Folder for references names the folder for uploaded references. A project that has only the folder from `FOLDER_REFERENCES` keeps using it.
- Folder order and storage folders: lists the top folders of the template and of all projects by name, for every project.
  - Order: for the gallery, Generate, Move to and the Inbox. A folder moves by dragging or with ↑ and ↓. Subfolders stand below their folder by name.
  - Ticked folders appear in the Library; none ticked: all.
  - The chip Storage folder sets the kinds of files that the folder and its subfolders take; see [Storage folders](#storage-folders). Without a kind it is a normal folder. The folder for references, `Images` and the folders that the app fills itself have no chip.
- Server: the values from `.env`, read-only. Changes apply after a restart.
- Test public link: see [First test](#first-test).
- Recent public access: the newest 10 requests to `/webtemp`. Show all lists up to 50.

### Sign-in

![Sign-in page](docs/screenshots/sign-in.webp)

- Without a session only `/login`, `/login/code`, `/setup`, `/healthz`, `/favicon.ico`, `/static/*` and `/webtemp/*` answer. A session lasts 30 days from its last use.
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

The services accept reference images and clips only as public HTTPS URLs. For each job the Atelier copies the chosen references, or the clip to extend, into `BASE_DIR/_webtemp/<token>/` and hands the service links like `https://atelier.example.com/webtemp/<token>/ref-01.png`.

- The token has 256 bits of randomness and is new for every job.
- The files are named `ref-01.png`, `ref-02.jpg`, …, so no project or file names leave the NAS.
- A reference that a model does not take in its format or size is handed over as a PNG that fits.
- `/webtemp` serves only these PNG, JPEG, WebP, MP4 and MOV files, by GET or HEAD. There is no directory listing; other paths answer 404.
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
    Extras/                  storage folder for audio, text and other files
    _original/               images as the service delivered them
    _meta/                   one JSON file per generated image or clip
    _trash/                  deleted files, one folder per day
<DATA_DIR>/                  local disk
  atelier.db                 SQLite: users, sessions, jobs, presets, drafts, settings, trash, access log
  atelier.db.v<number>       copy from before a database change, see Updating
  thumbs/                    thumbnail cache
```

`Referenzen`, `Shots` and `Assets` come from the Folder template on the [Settings](#settings) page, `Extras` is an example of a further folder, the other names come from `.env` (`FOLDER_*`). `atelier.db` and its copies hold the keys of the services in plain text. The app gives them mode 600, whatever `UMASK` says: only `PUID` and root can read them. Protect every [backup](#backup) of `DATA_DIR` like a password.

## Installation

### Getting the files

On the server (Debian or Ubuntu), with Docker and the Compose plugin. The image `fardem/visuai-atelier` comes from Docker Hub; the server only needs `.env` and `docker-compose.yml`.

1. Create a folder for the app and change into it. All following commands run there:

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

The comments in `docker-compose.yml` explain its settings. The port (`3060`) and the network of NPMplus are set there.

### Running with Docker

1. Fill in `.env`. These values have to fit the server; the comments in the file describe the others:

   | Variable | Default | Meaning |
   |---|---|---|
   | `HOST_BASE_DIR` | `../projects` | Folder of the NAS share with the projects, for example `/mnt/nas/atelier` |
   | `HOST_DATA_DIR` | `./data` | Folder on the local disk for database and thumbnails. Not on the NAS: SQLite locking over SMB/NFS is unreliable |
   | `PUID`, `PGID` | `1000` | User and group that own new files on the share. `stat -c 'PUID=%u PGID=%g' <folder>` shows them for a folder SMB users already work in |
   | `PUBLIC_BASE_URL` | `https://atelier.example.com` | Public HTTPS address of the app, as the services and the browser reach it |

   A relative path counts from the folder with `docker-compose.yml` and starts with `./` or `../`.

2. Create the data folder for the app user and mark the NAS share, with the paths and IDs from `.env` (here the defaults; as root, leave out `sudo`):

   ```bash
   mkdir -p ./data && sudo chown 1000:1000 ./data
   ```

   ```bash
   touch ../projects/.visuai-atelier
   ```

   Without the marker file the app does not start. If the share is not mounted, for example right after a reboot, the container restarts until it is, instead of writing projects to the local disk. `docker compose logs atelier` names the reason.

3. Start. The first start downloads the image:

   ```bash
   docker compose up -d
   ```

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer is `{"status":"ok","version":"<version>"}` with the running version.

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

If an upload is refused with "413 Request Entity Too Large" from NPMplus, on Generate with a message that names 413, add this to the proxy host's custom configuration, with a value of at least `UPLOAD_MAX_MB`:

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

If the sign-in of Authelia ends while a page is open, the page says "The sign-in has expired. Reload the page." If the app's own sign-in ends, the sign-in page opens at the next request, and signing in leads back to the open page.

NPMplus sends the client IP in `X-Forwarded-For`. The app accepts that header from the private ranges, which covers NPMplus on the shared Docker network. To narrow it, set `FORWARDED_ALLOW_IPS` to the subnet that `docker network inspect npm_external-net` shows.

### Install as an app

In Edge or Chrome, open the Atelier and choose "Install app". It then has its own window and a desktop icon. This also works behind Authelia.

### Backup

Before an update, copy the data folder (`HOST_DATA_DIR`, here `./data`), `.env` and `docker-compose.yml` while the app is stopped. `<folder>` is a new folder outside this one; as root, leave out `sudo`:

```bash
docker compose stop && sudo mkdir -m 700 <folder> && sudo cp -a data .env docker-compose.yml <folder>/; docker compose start
```

The subfolder `thumbs/` can be left out; the app makes the thumbnails again. The images and clips are on the NAS share (`HOST_BASE_DIR`) and need a backup of their own. To restore, move the present data folder away first and do not copy over it: a leftover `atelier.db-wal` would damage the database.

### Updating

Read [CHANGELOG.md](CHANGELOG.md) first: each version says whether `.env` or `docker-compose.yml` need changes, and lists update steps where one is needed.

1. In `docker-compose.yml`, set the new version in the line `image: fardem/visuai-atelier:<version>`.
2. Download the image and restart:

   ```bash
   docker compose up -d
   ```

If `docker-compose.yml` has `build: .` instead of an image, `git pull && docker compose up -d --build` replaces both steps.

`curl -fsS http://127.0.0.1:3060/healthz` shows the running version, `docker compose logs -t atelier` the log with the time of each line.

If a version changes the database, the app first copies it to `atelier.db.v<number>` in `DATA_DIR`; the number is the old database version. [CHANGELOG.md](CHANGELOG.md) names the versions that change the database.

Going back to an older version: if the database has not changed since then, set the old version and start. Otherwise the older version needs the copy. From 0.20.0 on, the app does not start with a newer database and names the copy in the log. 0.19.0 and older start without a message and need the copy all the same. Jobs since the update are then missing from the database; their images stay on the share.

1. Stop the app, move the newer database away and put the copy back (`HOST_DATA_DIR` is `./data` here, `<number>` the number of the copy, `<version>` the version you leave; as root, leave out `sudo`). If the folder `from-<version>` exists already, nothing is moved; take another name:

   ```bash
   docker compose stop
   ```

   ```bash
   sudo mkdir data/from-<version> && sudo mv data/atelier.db* data/from-<version>/ && sudo cp -a data/from-<version>/atelier.db.v<number> data/atelier.db
   ```

2. In `docker-compose.yml`, set the old version, then start with `docker compose up -d`.

## First test

1. Open the Atelier, create a project and put an image into its `Referenzen` folder.
2. Open Settings, choose the image under Test public link and click Create test link.
3. Open the link in a private browser window: it must load without login.
4. Open the Atelier itself in a private window: it must show a login (Authelia's, if it is in front, then the app's own).
5. Check whether CrowdSec AppSec blocks the request. Recent public access on the Settings page shows every request with its status.

## Check the connection

Settings → Services → the key of a service → Test connection shows the balance and costs nothing.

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

The cells name the channels. ✓ means the channel standard only, – that the service does not have the model. References, images per job, prompt length, resolutions and lengths differ per service; Generate shows them under `i` and in the menus. Sunburst is meant for details and consistency (references, start frames), Flare is fast and good at layouts.

Images:

| Provider | Model | reAPI | kie.ai | BeatAPI |
|---|---|---|---|---|
| OpenAI | GPT Image 2.6 Sunburst | standard, adobe, official | ✓ | standard, official |
| OpenAI | GPT Image 2.6 Flare | standard, adobe, official | ✓ | standard, official |
| OpenAI | GPT Image 2.5 Sunburst | standard, adobe, official | ✓ | ✓ |
| OpenAI | GPT Image 2.5 Flare | standard, adobe, official | ✓ | ✓ |
| OpenAI | GPT Image 2 | standard, adobe, official, beta | ✓ | ✓ |
| Google | Nano Banana 3 | standard, official | ✓ | ✓ |
| Google | Nano Banana 2.1 | standard, official | ✓ | ✓ |
| Google | Nano Banana 2 Lite | ✓ | ✓ | ✓ |
| ByteDance | Seedream 5.5 | ✓ | ✓ | standard, official |
| ByteDance | Seedream 5.0 Pro | ✓ | ✓ | ✓ |
| ByteDance | Seedream 5.0 Flash | ✓ | ✓ | – |
| ByteDance | Seedream 5.0 Lite | ✓ | ✓ | ✓ |
| MiniMax | MiniMax H3 | ✓ | ✓ | ✓ |
| MiniMax | MiniMax H3 Highspeed | ✓ | – | ✓ |
| Alibaba | Qwen Image 3.0 Pro | ✓ | ✓ | – |
| Alibaba | Qwen Image 3.0 | ✓ | ✓ | – |
| Alibaba | Qwen Image 2.1 | ✓ | ✓ | ✓ |
| Alibaba | Qwen Image 2 | ✓ | ✓ | – |
| Alibaba | Wan 2.7 Image Pro | ✓ | ✓ | – |
| Alibaba | Wan 2.7 Image | ✓ | ✓ | – |
| Alibaba | Z-Image Pro | ✓ | – | – |
| Alibaba | Z-Image | ✓ | ✓ | – |
| Kuaishou | Kling Image 4 | ✓ | ✓ | ✓ |
| Black Forest Labs | FLUX 3.1 Image | ✓ | – | – |
| Black Forest Labs | FLUX 3 Klein | – | ✓ | – |
| Black Forest Labs | FLUX.2 Pro | ✓ | ✓ | – |
| Meta | Muse Image 2 | ✓ | – | ✓ |

Video:

| Provider | Model | reAPI | kie.ai | BeatAPI |
|---|---|---|---|---|
| Kuaishou | Kling 4.5 Preview | ✓ | ✓ | ✓ |
| PixVerse | PixVerse V7 | ✓ | ✓ | ✓ |
| PixVerse | PixVerse V6 | ✓ | ✓ | – |
| Alibaba | HappyWan Prime | ✓ | ✓ | ✓ |
| Alibaba | HappyWan | ✓ | ✓ | ✓ |
| ByteDance | Seedance 2.6 | ✓ | – | ✓ |
| ByteDance | Seedance 2.5 | pr, eco, face | – | ✓ |
| Google | Veo 3.1 Lite | ✓ | ✓ | – |
| Google | Veo 3.1 Quality | ✓ | – | – |
| Google | Gemini Omni 1.2 Flash | ✓ | ✓ | ✓ |
| Black Forest Labs | FLUX 3 Video | ✓ | – | – |
| Meta | Muse Video 2 | ✓ | ✓ | ✓ |
| Vidu | Vidu Q4 | ✓ | ✓ | – |
| xAI | Grok Imagine Video 1.5 | ✓ | ✓ | ✓ |

- Billing: standard is a fixed price per image, beta on GPT Image 2 a higher one with the same settings, adobe is priced by quality level, official is billed by tokens, on Seedream 5.5 per image and reference. MiniMax at reAPI and BeatAPI and GPT Image 2.6 at kie.ai are billed by tokens, too. Official at a high quality can cost much more than standard; check the price before sending.
- Seedance 2.5 at reAPI: the channel pr offers 480p to 1080p, eco 720p and 1080p, face 480p to 4K.
- Charged per reference as well: Qwen Image 3.0, 3.0 Pro and Kling Image 4 at reAPI and kie.ai, Seedream 5.5, 5.0 Pro and MiniMax H3 at kie.ai, Seedream 5.0 Pro, 5.0 Lite and Kling Image 4 at BeatAPI. Seedream 5.0 Pro at reAPI charges an image even when its content filter blocks it.
- GPT Image standard at BeatAPI is asked for sizes up to HD at the level 1K and for everything larger at 4K. 2K and 4K cost the same there.
- The size goes to the model as exact pixels or as aspect ratio and level. The Atelier then scales the result to cover the target size and crops the centre. Models that take only multiples of 16 pixels, such as GPT Image 2.6, are asked for 1920×1088 instead of 1920×1080.
- "upscaled" marks a size larger than the model delivers, for example 4K UHD on GPT Image standard at reAPI and 1080p and 4K on Gemini Omni at reAPI.
- "cropped from 16:9" marks 21:9 on models without that ratio: Z-Image, FLUX.2 Pro at kie.ai, Seedream 5.0 Lite and Muse Image 2 at BeatAPI, and Qwen Image 2 without a reference.
- References that a model does not take in their format or size are handed over as a PNG that fits, for example WebP for Kling Image 4 and images above 36 megapixels for Seedream 5.0 Lite. Z-Image and Z-Image Pro take no references. Kling Image 4 at reAPI and Kling 4.5 at BeatAPI need images with at least 300 px per side and a ratio between 2:5 and 5:2. The app does not check this.
- Prompt enhancement lets the model rewrite the prompt; off sends it word for word. MiniMax H3 at reAPI allows off only without references. Thinking mode on Wan 2.7 acts only without references.
- Most models make one image per request. The Atelier then sends one request per image, still as one job. All images in one request: GPT Image 2.6, GPT Image 2.5 and 2 on adobe and official, MiniMax H3, Qwen Image 3.0 and 3.0 Pro at reAPI; Wan 2.7 and Kling Image 4 at every service; FLUX 3 Klein.
- BeatAPI limits the number of new tasks per minute, for example to 10. The Atelier waits up to three minutes for a free place. If the answer to a request is lost, it asks again with the same key; BeatAPI then creates no second task.
- An image is required by Vidu Q4, Grok Imagine Video 1.5 at reAPI and PixVerse V7 at BeatAPI. References only, no frames: Muse Video 2 at kie.ai and BeatAPI, PixVerse V7 at BeatAPI.
- Kling 4.5 takes references only at BeatAPI, up to 9. According to its documentation, such a clip may briefly show a collage of the references at the start.
- Delivered as H.265: Seedance 2.6 in 1080p and 4K, Vidu Q4 in 2K and 4K, Seedance 2.5 and HappyWan Prime in 4K.
- The Veo 3.1 models at reAPI deliver without sound, according to its documentation. Veo 3.1 Quality is untested.

## Versioning

- The version follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. Before 1.0.0, every release may change behaviour.
- It is set in one place, `src/visuai_atelier/__init__.py`, and shown in the page footer and at `/healthz`.
- Every change is listed in [CHANGELOG.md](CHANGELOG.md). A test fails if the current version has no section there.
- The image tag in `docker-compose.example.yml` is the version, and `DOCKERHUB.md` shows that file word for word. A test fails if they differ, another one if the tables under [Models](#models) do not match `src/visuai_atelier/models/catalog.py`.

### Release

A tag `v<version>` runs `.github/workflows/release.yml`:

1. the tests, and a check that the tag matches `__version__`;
2. the image `fardem/visuai-atelier` for `linux/amd64` and `linux/arm64` on Docker Hub, with the tags `<version>`, `<major>.<minor>` and `latest`;
3. the GitHub release, with the version's section of `CHANGELOG.md` as its text.

The Docker Hub page shows `DOCKERHUB.md`. `.github/workflows/dockerhub-description.yml` copies it there whenever it changes on `main`; Actions → Docker Hub description → Run workflow does it by hand.

Both workflows need the repository secret `DOCKERHUB_TOKEN`: a Docker Hub access token of `fardem` with Read, Write, Delete. GitHub: Settings → Secrets and variables → Actions.

After the release commit is on `main`, create the tag with `git tag v<version> && git push origin v<version>`, or on GitHub: Releases → Draft a new release → tag `v<version>`, target `main` → Publish release. The workflow then writes the text.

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

`constraints.txt` holds the package versions of the image and the tests. To update them, install the newest ones into an emptied virtual environment, run the tests, then write the file again. In a used one, packages that are no longer needed would come back:

```bash
python3 -m venv --clear .venv && .venv/bin/pip install -U --upgrade-strategy eager -e '.[dev,browser]'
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
