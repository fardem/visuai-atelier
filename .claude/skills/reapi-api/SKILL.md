---
name: reapi-api
description: Use reAPI to generate images, video, audio and text — pick a model, estimate cost, submit async tasks with a Bearer API key, and poll results safely (HTTP API or MCP server).
---

# reAPI API Skill

Use this skill when a user asks an agent to integrate with reAPI, generate
media through reAPI, poll reAPI tasks, inspect reAPI authentication, or choose
the right reAPI endpoint for an image, video, audio, or text workflow.

## API Rules

- Use the API base URL `https://api.reapi.ai/v1`.
- Authenticate with `Authorization: Bearer <REAPI_API_KEY>`.
- Never invent or expose API keys. Ask the user to provide one through their
  secret manager or environment, commonly `REAPI_API_KEY`.
- Treat generation endpoints as asynchronous. A successful submit returns a
  task id; poll `GET /v1/tasks/{id}` every 1-2 seconds until the task is
  `completed` or `failed`. A Midjourney task can stop at `modal`: continue
  it with the same model and `action: "modal"` plus its `task_id`.
- Do not rely on `Idempotency-Key` to deduplicate submissions. Every
  successful POST that creates a task charges credits for it; a Midjourney
  `modal` continuation continues the existing task instead. Never blindly
  retry a submit whose response was lost — check the task or balance first.
- Failed tasks are refunded automatically, except where a model documents that
  a blocked output is still charged; `usage.credits` is the settled charge.
- Surface the `request_id` from error responses in support/debug output.

## Choosing a Model

- `https://reapi.ai/llms.txt` lists every model with a one-line summary.
- `https://reapi.ai/models/<slug>/llms.txt` has one model's wire id,
  endpoint, parameters, prices and request examples — read it before building
  a request.
- Pass parameters exactly as that model's llms.txt or docs page documents them.

## Media Inputs

Generation endpoints accept media only as public http(s) URLs — base64 and
`data:` URIs are rejected. Host local files somewhere reachable first.

## Cost

1 credit = $0.001. Prices are on each model's llms.txt; over MCP,
`estimate_cost` estimates the credits for a given input (token-billed models
settle on actual usage). The settled
charge is `usage.credits` on the task.

## Limits and Common Errors

- 50 requests/second per user across all `/v1` calls, polling included →
  HTTP 429 (code `50001` on task endpoints).
- 100 image/video/audio/text tasks processing at once per user → HTTP 429
  code `50002`; 20 chat requests in flight → HTTP 429. Queue batch jobs
  instead of submitting everything at once.
- On HTTP 429, wait for `Retry-After` when present, otherwise back off
  exponentially with jitter and a cap; chat endpoints return
  OpenAI- or Anthropic-style error bodies, so do not rely on a numeric code
  there.
- `20003` invalid parameter value, `20004` model not supported,
  `30001` insufficient credits, `40001` task not found.

## Common Endpoints

- `POST /v1/images/generations` for image generation and editing models.
- `POST /v1/videos/generations` for video generation and enhancement models.
- `POST /v1/audio/generations` for audio generation and audio processing models.
- `POST /v1/humanize` for AI text humanization.
- `POST /v1/detect` for AI text detection.
- `POST /v1/essay` for essay generation.
- `POST /v1/moderations` for text and image content moderation.
- `GET /v1/tasks/{id}` for task status and output.

## MCP Server

Agents that speak the Model Context Protocol can use the remote MCP server at
`https://api.reapi.ai/api/mcp` (Streamable HTTP) instead of raw HTTP calls. Send
the same `Authorization: Bearer <REAPI_API_KEY>` header. Tools:
`list_models`, `get_model_schema`, `estimate_cost`, `submit_task` (every call that creates a task is billed),
`get_task` (optional `wait_seconds` up to 50), `get_balance`. The same
`modal` rule applies: continue a Midjourney task with `submit_task` and
`action: "modal"`.

## Coding Agents on reAPI Models

To run a coding agent itself on reAPI's chat models (billed to reAPI
credits), follow https://reapi.ai/docs/api/coding-agents.

## Minimal Image Example

```bash
curl https://api.reapi.ai/v1/images/generations \
  -H "Authorization: Bearer $REAPI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-image-2",
    "prompt": "a studio product photo of a matte black coffee mug",
    "size": "1:1"
  }'
```

Then poll:

```bash
curl https://api.reapi.ai/v1/tasks/{task_id} \
  -H "Authorization: Bearer $REAPI_API_KEY"
```

## References

- API overview: https://reapi.ai/docs/api
- Quickstart: https://reapi.ai/docs/api/quickstart
- Authentication: https://reapi.ai/docs/api/authentication
- Tasks: https://reapi.ai/docs/api/tasks
- Error codes: https://reapi.ai/docs/api/errors
- MCP server: https://reapi.ai/docs/api/mcp
- Using reAPI from agents: https://reapi.ai/docs/api/agents
