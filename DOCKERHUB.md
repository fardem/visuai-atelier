# Visu.AI Atelier

Self-hosted web studio for AI image generation via [reAPI](https://reapi.ai) and [kie.ai](https://kie.ai). It keeps reference images and results per project on a NAS share, sends up to 16 references to the model in a fixed order and stores every result at the exact target size.

![Generate page](https://raw.githubusercontent.com/fardem/visuai-atelier/main/docs/screenshots/generate.webp)

Source, documentation and changelog: <https://github.com/fardem/visuai-atelier>

## Tags

| Tag | Content |
|---|---|
| `MAJOR.MINOR.PATCH` | One release. Use this kind of tag in `docker-compose.yml`. |
| `MAJOR.MINOR` | The newest patch release of that version. |
| `latest` | The newest release. |

Images for `linux/amd64` and `linux/arm64`.

Read the [changelog](https://github.com/fardem/visuai-atelier/blob/main/CHANGELOG.md) before an update: some versions need changes to `.env` or `docker-compose.yml`, and database migrations only go forward.

## Start

Download the example configuration and the example compose file into an empty folder:

```bash
curl -fsSL -o .env https://raw.githubusercontent.com/fardem/visuai-atelier/main/.env.example
```

```bash
curl -fsSL -o docker-compose.yml https://raw.githubusercontent.com/fardem/visuai-atelier/main/docker-compose.example.yml
```

Then follow [Running with Docker](https://github.com/fardem/visuai-atelier#running-with-docker): fill in `.env`, create the data folder, mark the share, start with `docker compose up -d`.

## Container

| Path or port | Content |
|---|---|
| `/atelier/base` | NAS share with the projects (`BASE_DIR`) |
| `/atelier/data` | SQLite database and thumbnails (`DATA_DIR`). On a local disk: SQLite locking over SMB/NFS is unreliable. |
| `3060` | Web interface; `/healthz` shows the running version |

- The container runs as `PUID:PGID` from `.env`, set by `user:` in `docker-compose.yml`. Without `user:` it runs as `10001:10001`.
- The services fetch reference images from `PUBLIC_BASE_URL/webtemp/`. That path must be reachable from the internet over HTTPS; everything else needs the app's own login.
- `atelier.db` in `/atelier/data` holds the keys of the services in plain text. Protect backups of this folder like a password.

## License

[MIT](https://github.com/fardem/visuai-atelier/blob/main/LICENSE)
