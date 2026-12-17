# Changelog

All notable changes to Visu.AI.l Atelier are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).
Before 1.0.0, any release may change behaviour or configuration; the notes say when `.env` needs attention.

## [0.0.1] - 2026-12-17

First version: build phases 1 and 2 of [docs/concept.md](docs/concept.md).

### Added

- Projects in `BASE_DIR`: create new ones or use existing folders; missing standard subfolders are added.
- Gallery with cached thumbnails.
- User interface in English, German and Turkish.
- Public hand-over folder `webtemp` for reference images: random 256-bit tokens, expiry, automatic cleanup, access log, test link on the settings page.
- Docker image and docker-compose file with a fixed network subnet so the access log shows real client IPs.
- Generating with GPT Image 2.6 (Sunburst and Flare; channels standard, adobe and official): up to 16 references, exact output sizes from the size table, quality, complexity and number of images.
- Price estimate before sending and credit balance in the header (both through reAPI's free MCP tools).
- Job status page; one job per form, never sent twice; unclear outcomes are marked "unknown" and never resent.
- Results: exact size in `Eingang/`, the untouched reAPI image in `_original/`, a JSON file per image in `_meta/` with the actual credits.
- Inbox: name results by asset ID (`F1_v1.png`, `F1-K1_v2.png`, …), save them into the project or discard them.
- Costs per month, model and channel.
- Version in the page footer and in `/healthz`.

### Security

- Requests that change something are refused when they come from another site (Origin / Sec-Fetch-Site check).
