# Changelog

All notable changes to Visu.AI Atelier are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).
Before 1.0.0, any release may change behaviour or configuration; the notes say when `.env` needs attention.

## [0.20.1] - 2027-01-01

Clips that can be extended, frames from clips of any size, and the models and limits at BeatAPI as of 2027-01-01. The database, `.env` and `docker-compose.yml` stay as they are.

### Added

- Large view: Extend clip opens Generate with the clip as the source. Muse Video 2 at reAPI, kie.ai and BeatAPI continues it with the same people and place. The result is a clip of its own that holds only the new part. `/webtemp` serves MP4 and MOV files for this.
- Kling 4.5 at BeatAPI takes up to 9 references instead of a start and end frame.

### Changed

- Large view: This frame and Last frame work for clips of any size, no longer only from 1080p on. The PNG has the size of the clip.
- Longer prompts at BeatAPI, up to now 5,000 characters: 32,000 for GPT Image, Nano Banana, MiniMax H3, Muse Image 2, Muse Video 2 and Gemini Omni, 22,000 for Kling 4.5, 20,000 for PixVerse V7, 15,000 for Seedance, 12,000 for Seedream.
- Muse Image 2 at BeatAPI costs $0.0035 instead of $0.008.
- Veo starts at kie.ai instead of BeatAPI. An assignment to another service stays.
- Images for Kling 4.5 at BeatAPI that are not PNG or JPEG are handed over as PNG.

### Removed

- Veo 3.1 at BeatAPI: the service no longer offers it. Veo 3.1 Lite stays on reAPI and kie.ai, Veo 3.1 Quality on reAPI.
- Veo 3.1 Fast: no service offers it any more. Earlier jobs and drafts open with Veo 3.1 Lite, presets name the missing model.

### Fixed

- Daily check: for a model that BeatAPI no longer offers, its rows missing in the price list are not reported as well.

## [0.20.0] - 2026-12-26

Storage folders for any kind of file, projects that can be renamed, and costs across all projects. The database changes from version 10 to 11. `.env` and `docker-compose.yml` stay as they are.

### Added

- Storage folders: in Settings under Folder order and storage folders, each top folder can take chosen kinds of files: images, clips, audio, text files or any file. The gallery shows such a folder as a list or as tiles, with Open, Download, Rename, Move and Delete in a menu.
- The Large view plays audio files and shows the start of TXT, SRT and MD files. PDF files open in a new tab.
- Projects: the pencil on a card renames the project and its folder on the NAS. Jobs, costs, presets and drafts stay with it, and addresses with the old name lead to the new one.
- Costs: All projects shows the sum of every project, also of those whose folder no longer exists.
- Inbox: ticked images can be saved together, each with its own name and folder.
- Inbox: "missing" marks an image whose file was deleted on the NAS. Save then removes the entry.
- Trash: ticked files can be restored or deleted for good together.
- Gallery: Undo after Move to, for up to 20 files.
- Large view: Use as start frame opens Generate for a clip with the image. A click on an image shows it in its own size (1:1). The space bar starts and stops a clip.
- Image model FLUX 3.1 Image on reAPI, in the exact pixel size.
- Generate: a note if the prompt names an image number that is not chosen.
- Generate: the line Last job links to the images in the Inbox and gives the reason of a failed job.
- Size list: "cropped from 16:9" marks 21:9 on models that do not have this ratio. "upscaled" now also marks 4K UHD on GPT Image standard at reAPI, and for clips 1080p and 4K on Gemini Omni at reAPI.
- Daily check: at BeatAPI it compares the models and their fields as well. A model of kie.ai counts as no longer offered when its price list has no row for it.
- A page of its own for a missing NAS share, an unknown address and an error of the app. Actions on an open page name the missing share as well.

### Changed

- The app does not start with the database of a newer version. The log names the copy to put back. This applies from 0.20.0 on: 0.19.0 and older start without a message.
- Generate: the menu Service lists only services that have a key and are active. Instead of a dash it names the reason why a service cannot do the job, for example "no 1080p".
- Generate is blocked while files are uploaded, and the size of an upload is checked before sending.
- Generate: settings such as Quality keep their value when a model or service in between does not have them. Texts typed for a new preset apply to the form at once.
- Gemini Omni starts at BeatAPI instead of kie.ai. Once any model group has been assigned in Settings, the stored assignment stays; a click on Gemini Omni at BeatAPI changes it.
- Inbox: File name shows the name without its extension, which stays as it is.
- Images that are renamed, moved within the project or saved from the Inbox stay in drafts and earlier jobs. "missing" marks only images that were deleted, moved to another project, or renamed or moved on the NAS.
- Up to 32 jobs run at the same time. After a restart no job waits for another.
- Gallery and Library also show files whose name starts with `_`, `@` or `#`. An uploaded file keeps more of its name: `_MG_1234.jpg` becomes `MG_1234.jpg` instead of `image.jpg`, and the notice names the changed names.
- Gallery: after Rename and Delete at a tile the page keeps its place.
- Costs: the line below the table counts every job whose cost is not fully known, and its amount is only the missing part. The balances load after the page.
- The message when a job ends is left out only if the job is visible in the window. The numbers at the Inbox and the tab Recent follow without a new page, and an open Inbox names new results with a link to reload.
- Settings: the card Server shows every setting from `.env`. Projects names the reason why a folder cannot be used.
- A project in which the app may not create folders opens with a note instead of an error page.
- Texts of the interface are shorter. The limits of a model stand only under `i`.
- Log: messages of the app appear without a time, `docker compose logs -t` shows it. Requests to `/healthz` are left out. A wrong value in `.env` ends the start with one line that names it. Recent public access keeps at most 10,000 requests.

### Removed

- `REAPI_API_KEY`, `REAPI_BASE_URL` and `REAPI_MCP_URL` are no longer taken over from `.env`. After an update straight from 0.8, the key has to be entered in Settings.
- `HANDOVER_BACKEND`: references are always handed over through the folder `_webtemp`. The line in an older `.env` has no effect.
- The command `python -m visuai_atelier.reapi.mcp`. Test connection in Settings checks the key.
- Seedance at kie.ai. It is on reAPI and BeatAPI; presets and earlier jobs open there.
- FLUX 3 Image. Presets, drafts and earlier jobs open with FLUX 3.1 Image.

### Fixed

- GPT Image at BeatAPI in standard: the service refused every job since it no longer takes pixel sizes there. Sizes up to HD are now ordered in 1K, larger ones in 4K, with the new prices and at most 10 references.
- GPT Image 2.5 standard on reAPI: a job with several images brought only one. Now all arrive, and all are charged.
- A second click on Generate could send a second paid job.
- A job without references was sent and charged although its project folder was missing, and its images could not be stored. Now it is not sent.
- A job keeps its finished images if another one gets no final status or cannot be downloaded. Check again then fetches only the missing ones.
- A gateway error while sending ends as Outcome unknown instead of Failed, because the service may have taken the job.
- Images that were never sent no longer count as possibly charged.
- Messages of the app about a job appear in the chosen language.
- An expired sign-in is named as such, also behind Authelia, and signing in leads back to the open page.
- Uploads refuse damaged images, for example a JPEG that ends too early.
- A renamed or replaced image no longer shows its former content.
- Many references no longer make Generate fail because the address is too long.
- A service that does not answer no longer holds up the prices of the others, and new thumbnails no longer hold up the rest of the app.
- Filters find names with the Turkish letters ı and İ.
- Generate no longer marks references as missing while the NAS share is not reachable, and a new project is refused then.
- Leftovers of uploads that broke off are removed after a day.
- The menu of a preset follows a change that is still being saved.
- Menus, long names and wide tables stay in the window on a phone.

### Updating from 0.19.0

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.20.0`, then download the image and start:

```bash
docker compose up -d
```

`.env` and `docker-compose.yml` need no other change. At the first start the app copies the database to `atelier.db.v10` in `HOST_DATA_DIR`. Going back to 0.19.0 needs this copy; the steps stand in the README under Updating.

## [0.19.0] - 2026-12-23

BeatAPI is the third service, and Gemini Omni 1.2 Flash joins the video models. The database and `.env` stay as they are.

### Added

- Service BeatAPI with 16 image models and 11 video models. The key is entered in Settings under Services. Models, limits and channels stand in the README under Models on BeatAPI and Video models.
- Video model Gemini Omni 1.2 Flash on all three services, with its own model group.
- Channels at BeatAPI: standard with a fixed price, and official for GPT Image 2.6 and Seedream 5.5.
- Kling Video, HappyWan and Veo start at BeatAPI, Gemini Omni at kie.ai. If that service has no key, another one is used. Existing assignments stay.
- The daily check compares the BeatAPI prices with its public price list and takes changed ones over. They can also be compared with `python -m visuai_atelier.beatapi.price_check`.
- Generate warns if a service refused the last job with the model because it no longer offers it.

### Changed

- Header: the balances stand one below the other from 1280 to 1439 px window width, too. The word Balance is shown from 1536 px on. While the balances load, each service already has its line.
- Settings: Message when a job ends stands on the right below Two-factor sign-in.
- Costs: all cards stand in one row from 1000 px on.
- Presets: the choice of the service names only the service, without Always.
- Grok: the note below the resolutions says that 1080p takes one image at most, as a frame or a reference.
- If the answer of BeatAPI to a request is lost, the app asks again for up to three minutes with the same key, so that no second task is created.

### Removed

- Veo 3.1 Fast on reAPI: the service refuses it. It is on BeatAPI.

### Fixed

- Service chip of a clip: a service that does not have the chosen resolution or length shows a dash instead of the price of another one.
- If the answer to one image of a job is lost, Check again names the images without a task. Before, they were missing without a note.
- After a restart while the images of a job were being sent, the images not sent yet are shown as failed. Before, they were missing without a note.

### Updating from 0.18.0

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.19.0`, then download the image and start:

```bash
docker compose up -d
```

## [0.18.0] - 2026-12-22

One card in Settings for all services, four new models, and shorter rows on Generate and in the large view. The database and `.env` stay as they are.

### Added

- Video models: Muse Video 2 and Vidu Q4 on reAPI and kie.ai, Grok Imagine Video 1.5 on both. Image model: Muse Image 2 on reAPI. Lengths, resolutions and limits stand in the README under Video models.
- Four model groups: Muse Image and Muse Video start at reAPI, Vidu and Grok Video at kie.ai, where they cost less. If that service has no key, another one is used. Existing assignments stay.
- Models that need an image: without one, a line says so and Generate stays blocked. The price is shown all the same.
- If another model or service turns start and end frame into references, or the other way round, a line below the images says so.
- The daily check compares the kie.ai prices of the new models, too.

### Changed

- Settings: the card Services replaces the cards reAPI, kie.ai and Service per model group. Each service has one line with the number of its model groups, Active, its balance and the state of its key. A click on the key opens the setup with key, addresses and Test connection.
- Active is saved with the click and no longer with Save. Without a key it cannot be switched on; the first key switches it on.
- A model group is listed only at services that have at least one of its models.
- Presets and snippets stand in one row above the Library while everything fits. Otherwise each has its own row as before.
- Large view of a clip: Save stands before the buttons This frame and Last frame, with the frame counter above them.
- Frames can be saved from every clip whose short edge has at least 1080 pixels, for example 1440×1080. Before, only the number of pixels counted.

### Fixed

- Large view: Generate again in 1080p is no longer offered for a clip that was ordered in 1080p already.
- Settings: after Back the page shows the stored state again.
- README: the Veo 3.1 models on reAPI deliver without sound, according to its documentation. The FLUX models take 5,000 prompt characters on kie.ai.

### Updating from 0.17.0

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.18.0`, then download the image and start:

```bash
docker compose up -d
```

## [0.17.0] - 2026-12-22

A prompt begun on the PC goes on at the phone, the browser tells when a job ends, and the Inbox has the file name above each image. The database changes by itself at the first start; `.env` stays as it is.

### Added

- Prompt, references, roles, texts and settings of Generate are kept on the server, per project and for images and clips apart. Another device goes on where the last one stopped. If both have changed something, a line above the prompt lets you choose; nothing is overwritten before. Tabs of one browser each keep their own text.
- Message when a job ends, also for failed jobs. While the Atelier is in front, the app shows it with a link to the job; otherwise the browser shows it as a message of the operating system. It is switched on in Settings for each browser and needs https or localhost and an open tab. Without it, the title of the tab carries `●`.
- Library: the tab Selected shows only the references of the prompt, in their order and from every folder.
- Daily check of the services, started by the first page opened on a day. The app looks for new and missing models and changed fields at reAPI and compares its prices for kie.ai with the public price list. It creates no job and costs nothing. The result stands in the card of the service in Settings; a yellow dot on Settings marks what nobody has read. Models still change only with an update.
- Changed prices of kie.ai are taken over by the daily check and count for the next estimate. The prices of GPT Image 2.6 and a price that is more than three times the one in use or less than a third of it are only reported.
- Generate warns if reAPI no longer offers the chosen model or has changed its fields. The job can still be sent.
- Gallery: Upload also takes clips (MP4, MOV), together with images. The content decides, not the extension. A selection above `UPLOAD_MAX_MB` is refused before it is sent.
- The pointer over the balance shows credits and dollars of each service. Settings shows the same in the card of the service.

### Changed

- Inbox: File name and Save stand above each image and Folder stands once in the head row of the job. The button Keep and its panel are gone.
- The suggested file name follows the name saved last in the project, with the next free number in the folder: `boat_night_v2.png` leads to `boat_night_v3.png`. After each Save the other images show the next free name. If a name is taken, the field shows the next free one.
- Large view: fields, buttons and details are smaller, and Discard has no filled background. Folder and File name are the ones of the Inbox page.
- When an image in the trash is deleted for good, its original in `_original/` goes too. This also applies to images already in the trash at the update.
- `atelier.db` and its copies in `DATA_DIR` are readable by `PUID` and root only (mode 600), whatever `UMASK` says. A backup that runs under another account can no longer read them.
- Result files are downloaded only from public https addresses; each redirect is checked, too.
- The Undo after Clear and after Repeat with these settings stays for 10 seconds.

### Fixed

- After saving a key or address with an invisible character in Settings, the app did not start any more. Such a value is refused now, and one already stored only switches its service off.
- Key, addresses and Active of a service are stored together or not at all.
- Two images saved quickly one after the other no longer ask for the same suggested name.
- An image saved in the large view leaves the Inbox page also when another image is shown before the answer arrives.
- Save and Discard for a result that was already saved or discarded, for example in another tab, say so instead of naming a forbidden file name.
- The button in a message no longer wraps when the text is long.
- Changing the language on a page that shows a refused or saved form no longer ends in Method Not Allowed.
- A result can no longer be saved into the Inbox folder, where neither the Inbox page nor the Gallery showed it.
- The number at Inbox in the navigation follows Save and Discard.

### Removed

- The field ID when saving results.

### Updating from 0.16.0

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.17.0`, then download the image and start:

```bash
docker compose up -d
```

To go back to 0.16.0, see Updating in the README: the database needs the copy `atelier.db.v9`.

## [0.16.0] - 2026-12-22

Presets set model, settings and texts with one click, snippets put stored text into the prompt, and each reference has a role that is sent to the model. The database changes by itself at the first start; `.env` stays as it is.

### Added

- Presets: model, channel, service, settings, format and size, for clips also inputs, resolution and length, plus a text before and after the prompt. They stand as tags above the Library. A preset never changes the prompt, the references or the roles.
- The chosen preset is yellow. If a value differs from it, its border is dashed and the chip is yellow. Its menu names the difference and offers Update preset, Save as new preset and Reset.
- Snippets: a click puts the text at the caret, a second click takes it out.
- Presets and snippets hold for all projects or for one. Their order is changed by dragging.
- A role under each reference, for example "red boat". It is sent under the name that the model uses for the image, such as `Image 1: red boat`. The app remembers the role last sent with an image, also after Rename, Move, Keep and Restore. Send roles switches the roles off.
- The counter below the prompt counts the whole text that is sent; a click shows it in parts.
- Job page: the texts before and after the prompt, the role of each reference and Copy text sent. Repeat with these settings restores them.

### Changed

- The references are larger, up to 144 px, show the whole image and carry the name that the model uses for them.
- Library: Per page stands at the bottom next to the pages.
- Video: if the browser does not play H.265, a line below the prompt says so. The dialog is gone.
- Phone: `i` for the limits of the model stands at the right of the first line.

### Fixed

- Large view: for an image moved to another project, Repeat with these settings and Generate again in 1080p led to a page not found. They are no longer offered there.
- A prompt that starts with a line break lost it after a refusal and after Repeat with these settings.
- Right after a change of model, the price of the previous model could stand next to a service.
- If the server did not answer while the Generate page was loading, the draft was overwritten with the default model and its settings.
- A job sent right after a click on model, service or size could store the price of the values before. Generate now waits for the new values.
- Text typed while a job was being sent was lost if the server refused the job.

### Updating from 0.15.2

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.16.0`, then download the image and start:

```bash
docker compose up -d
```

To go back to 0.15.2, see Updating in the README: the database needs the copy `atelier.db.v8`.

## [0.15.2] - 2026-12-22

The length of a clip follows the times in the prompt, and the pages read the project folders less often. The database and `.env` stay as they are.

### Added

- Video: times in the prompt set the length, for example `0–2 s … 2–5 s … 5–8 s`, `Duration: 8 s` or `8-second shot`, also in German and Turkish. The price follows. If the prompt is longer than the model allows, a note names both lengths. A length set by hand stays until the times in the prompt change.
- `scripts/measure_share.py` times the folder listings on the share.
- Browser tests with Playwright, also on GitHub.

### Changed

- Fewer accesses to `BASE_DIR`: messages, the line Last job, the job list and the model fields no longer read all project folders, the gallery reads each folder once instead of three to four times, and lists ask once per image instead of three times.
- Video: the length slider gives way, so ratio, resolution, length, price and Generate stand in one line.

### Fixed

- Settings: with two quick clicks in Service per model group, the second one was lost when the page was left at once.
- While a new price is on its way, Generate and the question before sending no longer show the old one, and it is no longer stored with the job.
- Library and Gallery showed an error when a file was deleted while the folder was being read.

### Updating from 0.15.1

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.15.2`, then download the image and start:

```bash
docker compose up -d
```

## [0.15.1] - 2026-12-22

Settings assign the model groups to the services as tags, and every job shows its service and its processing time. The database and `.env` stay as they are.

### Added

- Processing time of a job, from sending until the results are stored on the server or the job ends with an error: on the job page, in the job list and in the Large view. Existing jobs have it too.
- The service of a job in the message after sending, in the line Last job, in the inbox and with the channel in the job list. The line Last job also names the model.
- Job list: the status chip of a failed job shows the message on hover.
- Before a database migration the app copies the database to `atelier.db.v<number>` in `DATA_DIR`.
- `python -m visuai_atelier.kie.price_check` compares the price list in the app with the prices of kie.ai.

### Changed

- Settings: Service per model group shows the model groups as tags below reAPI and kie.ai. A click moves a group to the other service and saves at once. The default service is gone; groups that used it keep their service.
- Large view: a clip starts with a sharper preview image, up to 1280 px instead of 384 px.
- Generate: the chips for model, service and settings are smaller and stand in one line. On a narrow card the provider and the label Service are left out. Phones keep the larger chips.
- The image is built with fixed package versions from `constraints.txt`.

### Fixed

- The kie.ai prices of Kling 4.5 in 480p and 1080p were too low.
- Keep: if a step fails, the image, its JSON and the database go back to their state before. A file that appears under the same name meanwhile is not overwritten. A damaged JSON no longer blocks Keep.
- Move to, Rename, Delete and Restore: if the share reports an error for a rename it did, the file is no longer lost.
- Generate asked for the price of every image of a job, although equal images cost the same.

### Removed

- The unused routes `POST /projects/select` and `POST /projects/{name}/folders`.

### Updating from 0.15.0

In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.15.1`, then download the image and start:

```bash
docker compose up -d
```

## [0.15.0] - 2026-12-21

Video generation, and FLUX for images and video. The database is migrated from version 7 to 8 at the first start. **Back up `atelier.db` before the update**: going back to 0.14.0 needs that copy. `.env` stays as it is.

### Added

- Generate: the switch Image | Video. A clip is made from the prompt, from a start and end frame, or from reference images. Length by number or slider, at most 45 s.
- Video models: Kling 4.5 Preview, PixVerse V7 and V6, HappyWan and HappyWan Prime, Seedance 2.6 and 2.5, Veo 3.1 and FLUX 3 Video. The table is in the README under Video models.
- A dialog with the price before each video job, and a note for resolutions delivered as H.265.
- Clips in the inbox, gallery, trash, on job pages and in the Large view, with preview image and length.
- Large view: step through the frames of a clip, save the current or the last frame as PNG and use it as the next start frame. From 1080p on.
- Image models: FLUX 3 Image (reAPI), FLUX 3 Klein (kie.ai) and FLUX.2 Pro (both).

### Changed

- Keep suggests the references folder for images instead of `Images`, and `Shots` for clips.
- The numbers on the project cards count images and clips as files.

### Updating from 0.14.0

In the app's folder (`HOST_DATA_DIR` is `./data` here; as root, leave out `sudo`):

1. Stop the app and copy the data folder:

   ```bash
   docker compose stop
   ```

   ```bash
   sudo cp -a data data-0.14.0
   ```

2. In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.15.0`, then download the image and start:

   ```bash
   docker compose up -d
   ```

## [0.14.0] - 2026-12-21

kie.ai is a second service next to reAPI. The database is migrated from version 6 to 7 at the first start. **Back up `atelier.db` before the update**: going back to 0.13.1 needs that copy. `.env` stays as it is.

### Added

- kie.ai with 21 of the 23 models. MiniMax H3 Highspeed and Z-Image Pro stay on reAPI only.
- Settings: a card per service with key, address, connection test and the switch Active. One key is enough.
- Settings: Service per model group sets the service preselected on Generate, with a default service for the other groups. GPT Image starts on reAPI, the default service is reAPI.
- Generate: the Service chip switches the service and shows the price at each.
- Folder order: the dragged order of the folders applies in the gallery, on Generate, in Move to and in Keep.
- Folder template: the name of the references folder for new projects.

### Changed

- Prices, costs and balances are in US dollars instead of credits. The top bar and the Costs page show the balance of each service; jobs, costs and image details name the service.
- New projects get the folders `Referenzen`, `Shots`, `Assets` and `Images`, unless a folder template is saved. Existing projects keep their folders, and a project with `References` keeps using it.
- The card Library on Generate is now Folder order. Its ticks still choose the folders of the Library.
- If a service refuses a job after some of its images were sent, the job keeps the images already sent and reports the rest as failed.
- The JSON in `_meta/` also holds `service`, `cost_usd` and `estimated_cost_usd`. Existing files are not changed.

### Updating from 0.13.1

In the app's folder (`HOST_DATA_DIR` is `./data` here; as root, leave out `sudo`):

1. Stop the app and copy the data folder:

   ```bash
   docker compose stop
   ```

   ```bash
   sudo cp -a data data-0.13.1
   ```

2. In `docker-compose.yml`, set `image: fardem/visuai-atelier:0.14.0`, then download the image and start:

   ```bash
   docker compose up -d
   ```

3. Enter the kie.ai key under Settings → kie.ai and click Test connection.

## [0.13.1] - 2026-12-21

The Atelier is on Docker Hub as `fardem/visuai-atelier`, for amd64 and arm64. The app itself is the same as in 0.13.0; the database is not migrated. **`docker-compose.yml` needs one change** (below); `.env` stays as it is.

### Added

- Docker image `fardem/visuai-atelier` on Docker Hub with the tags `0.13.1`, `0.13` and `latest`, for `linux/amd64` and `linux/arm64`. Installing and updating no longer need git or a local build.
- A tag `v<version>` on GitHub runs the tests, pushes the image and creates the GitHub release.
- MIT license.

### Changed

- `docker-compose.example.yml` runs the image from Docker Hub instead of building it from the repository.
- Installation downloads `.env.example` and `docker-compose.example.yml` instead of cloning the repository.
- Updating sets the new version in `docker-compose.yml` and runs `docker compose up -d`.

### Fixed

- The image no longer keeps a second copy of the app in `/app/build`.

### Updating from an earlier version

In the app's folder:

1. In `docker-compose.yml`, replace the two lines `build: .` and `image: visuai-atelier` with this line, indented like `container_name:`:

   ```yaml
   image: fardem/visuai-atelier:0.13.1
   ```

2. Download the image and restart:

   ```bash
   docker compose up -d
   ```

3. Check the version:

   ```bash
   curl -fsS http://127.0.0.1:3060/healthz
   ```

   The answer contains `"version":"0.13.1"`.

The git clone is no longer needed. Keep its folder: it holds `.env`, `docker-compose.yml` and, with `HOST_DATA_DIR=./data`, the database.

## [0.13.0] - 2026-12-20

Optional two-factor sign-in and a harder login. No changes to `.env` or `docker-compose.yml` are needed. `docker compose up -d --build` installs the new dependency `segno`. At the first start the database is migrated to version 6.

### Added

- Two-factor sign-in (TOTP), switched on per user under Settings → Two-factor sign-in. Set up shows a QR code and the key for an authenticator app. Switch on asks for a code from the app and the current password, shows 10 recovery codes once and signs out other devices. New recovery codes and Switch off ask for the current password.
- Sign-in with two-factor on: after the password, one box per digit. A digit moves to the next box, Backspace in an empty box goes back, pasting or autofill fills all boxes, and the last digit signs in without Enter. A code works once. After 5 wrong codes or 5 minutes the password is asked again; after 10 wrong codes for one user within 15 minutes the code step refuses that user. Use a recovery code accepts a recovery code instead.
- `python -m visuai_atelier.users disable-2fa <name>` switches two-factor sign-in off.

### Changed

- The login throttle counts an IPv6 client per /64 network instead of per address. Wrong codes from the app count too.
- Passwords are hashed with scrypt N=2^16 (64 MiB) instead of 2^14 (16 MiB). An older hash is replaced at the next successful sign-in; that sign-in takes a moment longer. At most two hashes are computed at once.

## [0.12.4] - 2026-12-19

A tidier Settings page. No changes to `.env` or `docker-compose.yml` are needed.

### Changed

- Settings: the cards stand in three groups with a heading each: Connection and account (reAPI, Account), Folders (Folder template, Library on Generate), Public links and server. Two cards in a row have the same height.
- Settings: the Server values stand in two columns.
- Settings: Recent public access shows the newest 10 requests; Show all lists the last 50.

### Fixed

- Settings: a long file name in Test public link made the Image field wider than the card, and on a phone the whole page scrolled sideways. The closed field now ends with "…"; the open list shows the full names.

## [0.12.3] - 2026-12-19

The Library shows every folder of the project, or the folders chosen on the Settings page. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- Settings: Library on Generate lists the folders of all projects. The ticked folders appear in the Library, in the order of the list; a folder moves by dragging or with ↑ and ↓. None ticked: all folders.

### Changed

- Generate: with no folder ticked there, the Library lists the images of every folder that the gallery shows, also folders made outside the Atelier, for example on the share. `References/` comes first, then `Images/`, then the other folders by name. `Inbox/` stays under Recent only. Before, the Library read only `References/` and `Images/`.
- The Folder template accepts paths in any folder of the project, for example `Assets/Characters`; only `Inbox/` is refused.
- The image count of a project on the Projects page counts every folder but `Inbox/`, whatever the Library shows.

### Fixed

- A folder name with a superscript digit after a number, for example "Take 2²", gave error 500 in the gallery.

## [0.12.2] - 2026-12-19

Smaller tiles, an adjustable width on Generate and fixes. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- Generate: from 1100 px window width the line between the job card and the Library can be dragged. The card stays at least 600 px wide, the Library at least two columns. The browser keeps the width. A double click restores the default; ← and → move the line by 2 %, with Shift by 10 %.

### Changed

- Library and Gallery tiles show the image in a 16:9 frame instead of 4:3. The name stands in 11 px without its extension; the extension stands next to the folder (Library) or at the end of the line (Gallery). In a 1920 px window the Library shows five tiles per row instead of four.
- A delete or rename in the Large view loads the shown Gallery page again: images of the next page move up, counts and pages follow.
- After an upload the Library shows page 1.
- Rename names the limit for a long name, for example "at most 60 characters" for a PNG, and in the Large view an image that is gone. The rename field of the Gallery stops at this limit. Renaming to the same name reports nothing.
- A refused Rename, Delete, Move or Upload in the Gallery keeps the shown folder, the filter and the page.
- Keep: the Folder field is announced as a list with its active entry; its label no longer contains the list.
- Pager buttons are 40 px high on touch screens.
- The Library reads each folder once per request and stores Sort and Per page only when they change.

### Fixed

- Numbers of more than 4300 digits in the address or a form gave error 500, as did a credit estimate such as "²".
- Undo in the Large view after a refused action in the Gallery gave error 405.
- After the Library loaded again, the counter and arrows of an open Large view pointed to the old tiles.
- Two quick Enters in the rename field of the Large view sent two requests.

## [0.12.1] - 2026-12-19

Wide screens, pages and sorting in the Library and the Gallery. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- Library: **Sort** (Newest first, Oldest first, Name A–Z, Name Z–A) and **Per page** (25, 50, 100). Pages below the tiles with "1–50 of 120". Sort is kept as `ui.library_sort`. Recent stays newest first and hides Sort.
- Gallery: **Per page** next to View, and pages below the images. A section names its total on every page; Select all ticks the images of the page.
- **Per page** is one setting for the Library and the Gallery (`ui.page_size`, default 50).
- Route `GET /projects/{name}/library` with `view`, `folder`, `q`, `sort`, `page`, `size`.
- Large view: Rename (pencil next to the name) for images in the gallery folders, the Library and on a job page. A chosen reference keeps its place in the row under the new name.
- Inbox, Keep: a click into Folder lists all folders; typing narrows the list, ↑ ↓ and Enter choose one.

### Changed

- Pages use up to 2560 px of width instead of 1400 px. Settings stay at 1400 px.
- Generate from 1100 px: the job card takes 45 % of the width (at least 600 px), the prompt at least 40 % of the window height. Chosen references are 96 px instead of 56 px.
- Library tiles are at least 190 px wide instead of 138 px. Names in the Library and the Gallery stand on one line and end in "…"; the full name shows on hover.
- Images in Library and Gallery tiles sit in a 4:3 frame instead of a square one.
- Filter, Folder and the pages of the Library, and the Gallery filter, are answered by the server: only one page of tiles is sent.
- The Gallery filter is part of the address (`q`). Rename, Delete, Move and Undo return to the same filter and page.
- Settings: two columns, each a stack of cards. Left: reAPI, Account, Folder template. Right: Server, Test public link. Recent public access below, full width.

## [0.12.0] - 2026-12-18

Nine models from Alibaba and Kuaishou. No changes to `.env` or `docker-compose.yml` are needed. The steps from 0.8.0 to this version are in `README.md`, [Upgrading from 0.8](README.md#upgrading-from-08).

### Added

- Provider Alibaba: Qwen Image 3.0 Pro, Qwen Image 3.0, Qwen Image 2.1, Qwen Image 2, Wan 2.7 Image Pro, Wan 2.7 Image, Z-Image Pro and Z-Image, one channel each. Limits per model are in `README.md` (Models), values and test jobs in `docs/concept.md` §7.
- Provider Kuaishou: Kling Image 4, one channel. WebP references are handed over as PNG.
- Setting Thinking mode (on, off) for Wan 2.7 Image and Image Pro. Setting Prompt enhancement for Qwen Image 3.0, 3.0 Pro and 2.1 and Z-Image Pro.
- Z-Image and Z-Image Pro take no reference images. The Library and the reference row show "This model takes no reference images."; chosen references block Generate until they are removed.

### Changed

- The note under a setting belongs to the setting: Prompt enhancement on MiniMax keeps "only without reference images", on the other models it reads "“off” keeps your prompt word for word.", and Thinking mode reads "Only without reference images."

## [0.11.0] - 2026-12-18

Projects, gallery and inbox redesigned. No changes to `.env` or `docker-compose.yml` are needed. The database is migrated to version 5 at the first start.

### Added

- **Projects** are cards with a mosaic of the four newest images, "{n} images · {m} in inbox", the last activity and a badge on the current project. A click opens **Generate** of that project. The numbers are cached for 60 seconds.
- **New project** has the option **Create folder template** (checked by default) with the list of folders.
- Settings card **Folder template**: one path per line, checked like folder creation, starting with the References or Images folder (`FOLDER_REFERENCES`, `FOLDER_IMAGES`). Stored in the database (`ui.folder_template`).
- **Gallery**: folder tree with image counts and links to **Inbox** and **Trash**, breadcrumbs, subfolder chips, search by name, **Sort** and **View** (large/small, stored as `ui.gallery_density`), **Upload**, **New folder**.
- A click on a gallery tile opens the lightbox; the checkbox and the tools appear on hover. The selection bar offers **Move to**, **Use as reference** and **Delete**.
- Dragging tiles onto a folder in the tree moves them. A drop on **Inbox** or on the same folder is refused.
- **Undo** in the notice after deleting in the gallery and in the lightbox.
- **Inbox**: results grouped per job; **Keep** opens a small form; **Discard** for one or several selected images; in the lightbox **Keep** and **Discard** sit in the details panel and the next image opens.
- **Jobs**: status chip per row; the list reloads every 3 seconds while a job runs. **Costs**: cards for today, 30 days and all time.
- Job page: settings chips, references, **Copy** for the prompt and **Repeat with these settings**.
- **Trash** tiles show the original folder, the deletion date and the days left, with **Restore** and **Delete for good** (confirmed).
- The lightbox opens from every image tile. Its actions depend on the page; the details show **File** as `W × H · FORMAT · size`. In the trash the details are read-only.
- New routes: `POST /settings/folder-template`, `POST /projects/{name}/trash/restore` (several ids), `POST /projects/{name}/inbox/discard`, `GET /projects/{name}/jobs?part=list`, parameter `from=` on `GET /projects/{name}/details`.
- Migration 5: ids in the trash are never reused.
- A request that fails (no connection, a server error) shows an error message, also on **Generate**.
- Every answer carries `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`.

### Changed

- Choosing another project in the top bar keeps the kind of page. `POST /projects/{name}/select` accepts `next`.
- `POST /results/{id}/discard` moves the image into the trash; its JSON answer carries `undo`.
- `POST /projects/{name}/images/delete` answers with JSON `{"undo": [...]}`.
- **Use as reference** is not offered for trash images.
- A request from a script without a valid session gets `401` with a JSON error instead of a redirect to the login.
- The reAPI address must not point to `100.64.0.0/10` (carrier-grade NAT, Tailscale) either.
- Texts: the cost card reads **Today (UTC)**, the hint in the reference row names the **Library**, and Turkish says "Prompt iyileştirme" like its other prompt labels.
- `README.md` rewritten, with screenshots of the pages in `docs/screenshots/`.

### Fixed

- After the session had ended, **Delete** and **Undo** in the lightbox reported success although nothing was changed.
- JPEG photos with a second embedded picture (MPO, common from phones) are accepted on upload and as references; the details show them as JPEG.
- **Keep** offered a folder named like the Inbox in another letter case (e.g. `inbox`) as target; such folders are now left out.
- Gallery on phones, view **Small**: the tile tools covered the checkbox. They now sit at the bottom right of the image.

## [0.10.0] - 2026-12-18

New Generate page. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- **Generate** is one card: model row (chips for provider · model · channel and the model's settings), prompt, numbered reference row, and an image row with aspect ratio, size, number of images, price and **Generate**. Ctrl/⌘+Enter sends.
- **Library** on the right with the tabs **References** and **Recent**, a filter, a folder chip and **Upload**. A click on an image adds it to the reference row; the row is reordered by dragging.
- Files dragged from the file manager onto the card or the library are uploaded into `References/` and appended to the row. All or nothing: a file that is not an image, or an upload larger than `UPLOAD_MAX_MB` in total, uploads nothing and is reported.
- A reference that was moved or deleted shows "missing" and blocks **Generate** until it is removed. The server answers such a job with `error.reference_missing`.
- Draft per project in the browser: prompt, references, chip values and library folder. **Clear prompt and references** empties prompt and references.
- After sending, the page stays open and shows a line with the last job.
- **Repeat with these settings** on the job page opens **Generate** filled from that job (`?from=<job id>`), with an undo. `?ref=<path>` adds references to the row.
- **Lightbox** (⤢ on library images and the images of a job page): ←/→ step through the images, Esc closes it. It shows size, date, model, channel and prompt, and has **Use as reference**, a download button and a delete button at the top right. Delete moves a project image into the project's trash and discards an inbox result; it is not offered for inbox images under **Recent**.
- New endpoints: `GET /projects/{name}/details` (image details), `POST /projects/{name}/images/delete` (delete into the trash). `POST /projects/{name}/references` answers `Accept: application/json` with JSON.

### Changed

- `POST /results/{id}/discard` answers `204` to `Accept: application/json`.
- Sending from the Generate page answers HTMX with `204` and an `HX-Trigger` instead of redirecting to the job page. Without JavaScript the form still opens the job page.

### Removed

- `GET /projects/{name}/sizes` (unused) and `static/references.js` (replaced by `generate.js`).

## [0.9.0] - 2026-12-18

New look, own login, reAPI settings in the app. `.env` needs attention: `REAPI_API_KEY`, `REAPI_BASE_URL` and `REAPI_MCP_URL` are taken over into the app at the first start. Delete them from `.env` afterwards; the app no longer reads them. `docker-compose.yml`: the comment at the port changed, nothing to carry over.

### Added

- **Sign-in.** The first start logs a setup code (`docker compose logs atelier`); `/setup` takes it and creates the user. Passwords have at least 10 characters. Sessions last 30 days from last use. **Sign out everywhere** is on the settings page. After 10 failed attempts from one IP within 15 minutes, that IP is refused until the oldest failure leaves the window. Each failure logs `login failed ip=… user="…"`.
- `python -m visuai_atelier.users reset-password <name>` sets a new password and ends all sessions.
- **Settings → reAPI**: key, base and MCP address, **Test connection**, **Remove key**. Removing the key is refused while a job runs.
- Logo and favicons.
- Fonts (Bricolage Grotesque, Plus Jakarta Sans, JetBrains Mono) are served by the app; the browser loads nothing from other servers.

### Changed

- New look: colours, hover and short transitions, a top bar with project and language chips, a tab bar on phones, and a **Jobs | Costs** switch.
- `python -m visuai_atelier.reapi.mcp` reads the key and addresses from the database.

## [0.8.0] - 2026-12-18

Start page and gallery. No changes to `.env` or `docker-compose.yml` are needed.

### Changed

- The app opens on the **Generate** page of the last chosen project. Without one, it shows the project list, which is now at `/projects` (menu **Projects**). A new project opens its Generate page.
- The **gallery** shows every image below the open folder, in one foldable section per folder (path and number of images). `Inbox` and hidden folders stay out. Ticking, **Move** and **Delete selected** work across sections; **Select all** works per section.

### Added

- **Sort** in the gallery: newest first, oldest first, name A–Z, name Z–A (`F2` before `F10`). The choice is kept.

## [0.7.2] - 2026-12-18

Fix. No changes to `.env` or `docker-compose.yml` are needed.

### Fixed

- Seedream 5.0 Lite takes references up to 36 megapixels. A larger photo is now handed over as a PNG scaled to fit, instead of being sent unchanged and refused by reAPI.

## [0.7.1] - 2026-12-18

Fixes. No changes to `.env` or `docker-compose.yml` are needed.

### Fixed

- After an update, a caching proxy such as NPMplus could keep serving the old stylesheet, so the icons from 0.6.3 sat under the images instead of over them. The app now puts its version into the addresses of its own files (`/static/app.css?v=0.7.1`), so every update brings new addresses and the proxy fetches the new files. Nothing to do on your side.
- On the job page, "1 of 3 images failed" now appears in the chosen language, followed by reAPI's reason. Older jobs too.

## [0.7.0] - 2026-12-18

Two new providers in the model choice: ByteDance and MiniMax. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- **ByteDance:** Seedream 5.5, 5.0 Pro, 5.0 Flash and 5.0 Lite.
  - 5.5, Pro and Flash are asked for the exact pixel size.
  - Lite works in levels (2K, 3K, 4K); the Atelier picks the smallest that covers the size.
  - Up to 10 references; Lite takes 14, but only 4,000 characters of prompt.
  - Several images are sent as one request each, still as one job.
- **MiniMax:** H3 and H3 Highspeed, at the exact pixel size, up to 16 references, all images in one request.
- **Prompt enhancement** for MiniMax (on or off, default on).
  - With **on**, MiniMax rewrites the prompt into a detailed description first.
  - With **off**, the prompt goes to the model word for word. MiniMax allows this only without reference images. With references, the Atelier shows no price, says why when you click Generate, and sends nothing. A hint under the setting says so too.
- Reference images in WebP are handed over as PNG to a model that does not take WebP (Seedream 5.0 Lite).

### Notes

- Sizes below Seedream's minimum (XGA, 1024×768) are asked for larger (1120×832) and scaled down. Nothing is upscaled.
- 4K UHD is above the limit of Seedream 5.0 Pro and Flash and is marked **upscaled** in the size field.
- Seedream 5.0 Pro charges an image even when its content filter blocks it; the costs count it.
- MiniMax bills by tokens. The price before sending is reAPI's estimate; in the test jobs it was higher than the actual charge. **Costs** shows what was charged.

## [0.6.3] - 2026-12-18

Delete in the gallery, with a trash like Kriterion's, and icons over the images. No changes to `.env` or `docker-compose.yml` are needed; two new settings are optional (below). The database gets a new table at the first start; nothing to do.

### Added

- **Delete** in the gallery: a trash icon over every image and **Delete selected** next to **Move**. A question comes first, in a dialog with the focus on **Cancel**.
- **Trash** page per project, linked in the gallery with the number of images: where each image came from, when it was deleted, the days left; **Restore** puts it back where it was (folder made again if missing, never overwriting), **Delete for good** removes it at once. Deleted images are removed by themselves after 30 days (hourly housekeeping and at start).
- On the NAS the trash is the hidden folder `_trash` in the project, one folder per day (`_trash/2026-12-18/Images/F1.png`). A generated image takes its JSON along and disappears from its job page; restored, it counts as saved again. `_original/` keeps the raw file.
- Optional `.env` settings: `FOLDER_TRASH` (default `_trash`, must start with `_` or `.`) and `TRASH_DAYS` (default `30`).

### Changed

- **Download** is now an icon (↓) over the image, in the gallery, the inbox and on the job page. With a mouse the icons appear when you point at the image; on a phone they are always there.

## [0.6.2] - 2026-12-17

Download button. No changes to `.env` or `docker-compose.yml` are needed.

### Added

- **Download** under every image: on the job page right after generating, in the **Inbox** and in the **Gallery**. It saves the file under its own name (e.g. `F1_v1.png`) instead of opening it in a new tab, also in the installed app on a phone. In the inbox it is the PNG at the exact target size.

## [0.6.1] - 2026-12-17

The compose file is yours now, like `.env`. **One step is needed when you update to this version** (below); `.env` stays as it is.

### Changed

- The repository ships `docker-compose.example.yml` instead of `docker-compose.yml`. Copy it once to `docker-compose.yml` and adjust the copy. Git ignores that copy, so `git pull` never changes it and never stops because of it. When the example changes, the changelog says what to carry over.

### Updating from an earlier version

The update removes the repository's `docker-compose.yml`. Keep yours, in the app's folder:

1. `cp docker-compose.yml /tmp/docker-compose.yml.mine`
2. `git checkout -- docker-compose.yml`
3. `git pull`
4. `mv /tmp/docker-compose.yml.mine docker-compose.yml`

`git status` then shows no change for `docker-compose.yml`; nothing needs restarting.

## [0.6.0] - 2026-12-17

New name: **Visu.AI Atelier** (before: Visu.AI.l Atelier). **Read the steps below before updating**: the container, the image and the marker file are renamed.

### Changed

- The project is called Visu.AI Atelier; technically `visuai-atelier` (repository, Docker image and container) and `visuai_atelier` (Python package).
- The container is now `visuai-atelier`. In NPMplus, set the proxy host's Forward Hostname to `visuai-atelier`.
- The default marker file is `.visuai-atelier` (`BASE_DIR_MARKER`). A `.env` that still names `.visuail-atelier` keeps working; to switch, rename the file on the share and the value in `.env` together.
- Database, jobs, images and settings stay as they are.

### Updating from 0.5

1. In the app's folder, stop it first: `docker compose down`. Compose names the stack after the folder, so renaming the folder first would leave the old container running on port 3060.
2. `git pull`
3. Optional: rename the folder, e.g. `/opt/visuail-atelier` to `/opt/visuai-atelier`. Relative paths in `.env` count from it, so keep it at the same level.
4. Rename the marker file on the share, `.visuail-atelier` to `.visuai-atelier`, and set `BASE_DIR_MARKER=.visuai-atelier` in `.env`.
5. `docker compose up -d --build`, then change the Forward Hostname in NPMplus.
6. Optional: `docker image rm visuail-atelier` removes the old image.
7. Once the GitHub repository is renamed: `git remote set-url origin https://github.com/fardem/visuai-atelier.git`.

## [0.5.1] - 2026-12-17

File permissions like Samba's. No changes to `.env` are needed; add `UMASK=002` if you want them.

### Added

- Optional setting `UMASK` in `.env`: the permission mask for every new file and folder the app writes, octal like the shell's umask. `002` lets the group write too (files 664, folders 775), as Samba usually does. Empty keeps the container's default `022`. An invalid value stops the start with a message.
- `.env.example` and the README show how to read `PUID` and `PGID` from a folder: `stat -c 'PUID=%u PGID=%g' <folder>`.

## [0.5.0] - 2026-12-17

Google models. No changes to `.env` are needed.

### Added

- Provider **Google** with Nano Banana 3 (standard, official), Nano Banana 2.1 (standard, official) and Nano Banana 2 Lite (standard). Nano Banana 3 and 2.1 take up to 14 references and a thinking level (minimal, medium, high; default high); 2 Lite takes up to 10 references and prompts up to 20,000 characters.
- Sizes larger than the chosen model delivers are marked "upscaled" in the size field (German "hochgerechnet"). They stay selectable; the Atelier scales the image up to the exact size. GPT Image models are never marked.

### Changed

- When some images of a job fail and others arrive, the job keeps the delivered images and is marked done, with a note how many failed and why (e.g. "1 of 3 images failed: …").
- The size field is two columns wide, so the mark stays readable.
- The Nano Banana models deliver JPEG: the untouched image in `_original/` keeps `.jpg`, the inbox copy is PNG at the exact size as before.

## [0.4.0] - 2026-12-17

Choosing the model: provider → model → channel. No changes to `.env` are needed.

### Added

- On **Generate**, choose the provider, then its model, then the channel. The channel field appears only when a model has more than one.
- Models: GPT Image 2.5 Sunburst and Flare (standard, adobe, official) and GPT Image 2 (standard, adobe, official, beta), next to GPT Image 2.6.
- A line under the choice shows the model's limits: references, images per job, prompt length.
- More references or a longer prompt than the model takes are marked, with a note; **Generate** stays blocked until they fit. Nothing is removed or shortened.
- GPT Image 2 standard and beta make one image per request: several images are sent as one request each, in one job, with the prices added up.

### Changed

- The fields follow the model: settings it does not have disappear (e.g. complexity on 2.5, quality on GPT Image 2 standard). Values the new model also knows stay; the others take its defaults. The price is asked again after each change.
- The last choice remembers provider, model and channel. A choice saved by 0.3 opens with the default model, GPT Image 2.6 Sunburst.
- **Generate** and the price sit on the right, directly under the prompt.
- The server checks each job against the chosen model before anything is sent; an unknown model, channel or setting is refused.
- Line breaks in the prompt count as one character, as in the browser.

## [0.3.2] - 2026-12-17

Pages fit on phones. No changes to `.env` are needed.

### Fixed

- On phones no page is wider than the screen any more, so the browser no longer zooms out. The header takes three rows there: name and credits, the menu, project and language.
- Medium-width windows: the header wraps instead of making the page wider.
- On phones, wide tables (jobs, costs, settings) scroll sideways on their own, the inbox shows the image above its details, and upload and folder forms wrap.

## [0.3.1] - 2026-12-17

Reordering the references by dragging only. No changes to `.env` are needed.

### Changed

- Reorder by holding a reference and dragging it, with the mouse or on a touch screen: on a phone or tablet, hold it for a moment, then drag; a quick swipe still scrolls the page. A copy of the reference follows the pointer, and its place in the row shows where it will land.
- With the keyboard, a selected reference moves with the left and right arrow keys.
- ✕ sits in the corner of each reference.

### Removed

- The ◀ and ▶ buttons.

## [0.3.0] - 2026-12-17

Order of the references and a larger prompt field. No changes to `.env` are needed.

### Added

- Generate: the chosen references line up under the prompt in the order they were clicked, numbered as image 1, image 2, …, the order in which the model receives them. A hint explains how to refer to them in the prompt.
- Change the order by dragging or by tapping a number (that reference becomes image 1); ✕ removes one. The ◀ and ▶ buttons of this release were removed in 0.3.1.
- The list of available references keeps its order and shows each chosen reference's number.
- At 16 references the others are greyed out with a note until one is removed.
- The prompt field grows with the text up to twice its height. A size set by dragging its corner becomes the new starting size and is kept in the browser.

### Changed

- The order of the references survives a refused submit (e.g. an empty prompt).
- Choosing references needs JavaScript.

## [0.2.1] - 2026-12-17

Follow-ups to the file management. No changes to `.env` are needed.

### Fixed

- Moving or renaming no longer leaves an empty file with the image name behind when the file system refuses the change.
- If the JSON file or the result entry of a generated image cannot be updated, the move or rename is undone: the image goes back, the JSON and the database stay as they were.
- Typing the extension when renaming (`F1.png`) no longer gives `F1.png.png`.
- A refused change (e.g. no write permission on a folder created over SMB) shows a message in the chosen language instead of a bare error page, in the gallery and when saving from the Inbox.
- An upload without size information (HTTP 411) gets its own message instead of "larger than … MB".

### Changed

- A generated image moved back into the project where it was made counts as saved there again and shows up on its job status page.
- The list of target folders reads folder types from the directory listing, without an extra file check per image.

## [0.2.0] - 2026-12-17

File management in the gallery. No changes to `.env` are needed.

### Added

- Gallery: create a folder in the open folder, also on the top level of a project.
- Gallery: upload images into the open folder, several at once, with the file picker or by dropping them anywhere on the page. Same rules as the reference upload: size checked first (`UPLOAD_MAX_MB`), PNG, JPEG or WebP by content, all or nothing, never overwrites (`-2`, `-3`, …).
- Gallery: move selected images into another folder or another project. A name that already exists in the target folder (in any letter case) is skipped and reported; files that disappeared meanwhile are reported as not found.
- Gallery: rename an image; the extension stays. Changing only the letter case works.
- Generated images keep their JSON file: inside a project, `saved_path` and the file name follow the image. Into another project, the JSON is copied there with `moved_from`, the old one gets `moved_to`; costs, history and `_original/` stay with the project where the image was made.
- The `Inbox` folder stays view-only in the gallery; results are saved on the Inbox page.

### Changed

- The job status page no longer shows results that were moved to another project (like discarded ones).

## [0.1.0] - 2026-12-17

First version: build phases 1 and 2 of [docs/concept.md](docs/concept.md).

### Added

- Projects in `BASE_DIR`: create new ones or use existing folders; missing standard subfolders are added.
- Gallery with cached thumbnails.
- User interface in English, German and Turkish.
- Public hand-over folder `webtemp` for reference images: random 256-bit tokens, expiry, automatic cleanup, access log, test link on the settings page.
- Docker image and docker-compose file. Docker chooses the app's network; the access log still shows real client IPs (`FORWARDED_ALLOW_IPS`, default the private ranges). The app listens on port 3060.
- Port `3060:3060` and, ready to enter, the NPMplus network `npm_external-net` are set in `docker-compose.yml`; NPMplus then forwards to `visuail-atelier:3060`.
- `HOST_BASE_DIR` and `HOST_DATA_DIR` may be relative to the folder with `docker-compose.yml` (default `./data`) or absolute.
- Standard project folders `Inbox`, `References`, `Images`, `_original`, `_meta` (names can be changed with `FOLDER_*`).
- Generating with GPT Image 2.6 (Sunburst and Flare; channels standard, adobe and official): up to 16 references, exact output sizes from the size table, quality, complexity and number of images.
- Price estimate before sending and credit balance in the header (both through reAPI's free MCP tools).
- Job status page; one job per form, never sent twice; unclear outcomes are marked "unknown" and never resent.
- Results: exact size in `Inbox/`, the untouched reAPI image in `_original/`, a JSON file per image in `_meta/` with the actual credits.
- Inbox: name results by asset ID (`F1_v1.png`, `F1-K1_v2.png`, …), save them into the project or discard them.
- Costs per month, model and channel; jobs with unknown cost are counted separately.
- Job list per project, and "Check again" for failed or unknown jobs: asks reAPI again and fetches finished images, never resends.
- Result downloads are retried on connection and gateway errors; a rejected key while polling ends the job as "unknown" at once.
- Error messages of the generate and upload pages in all three languages.
- Reference picker includes subfolders of `References/` and `Images/`.
- Housekeeping at start and hourly: access log and unused thumbnails are pruned (`ACCESS_LOG_DAYS`, `THUMB_CACHE_DAYS`); at most `THUMBNAIL_WORKERS` thumbnails render at once.
- Marker file `.visuail-atelier` in `BASE_DIR` (`BASE_DIR_MARKER`): the app does not start without it, so an unmounted NAS share is noticed. **Create it once on the share** (see README).
- `UPLOAD_MAX_MB` limits reference uploads before they are read; uploads never overwrite a file, even when two arrive at once.
- The projects page names folders whose names are invalid on Windows/SMB instead of hiding them.
- `FOLDER_*` names are validated at start.
- Version in the page footer and in `/healthz`.

### Security

- Requests that change something are refused when they come from another site (Origin / Sec-Fetch-Site check).
