# OMR v2 for Hermes

A large tool result enters the chat as a short summary. The full text stays in a local SQLite file, and the model reads more of it with `omr_buffer_query` when it needs to. Design, measurements and limits: `docs/omr-v2-hermes.md`.

## Install

From the repository root:

```sh
cp -r integrations/hermes-omr-v2 ~/.hermes/plugins/omr-v2
cp -r omr_v2 ~/.hermes/plugins/omr-v2/
```

Add `omr-v2` to the profile's `plugins.enabled` and restart Hermes. In Desktop, also enable the desktop half under Capabilities → Plugins; with a remote gateway, copy `desktop/` to `~/.hermes/desktop-plugins/omr-v2` on the Desktop machine first.

This installs the buffer only. Delegation stays off unless `delegation_enabled: true` and `delegation.backend: omr_v2` are set.

## What is buffered

Results of `terminal`, `execute_code` and `search_files` from 2,500 characters (`threshold_chars`), and of `read_file` from 8,000, in chats. Every other tool result arrives whole, and so do calls made by an `execute_code` script, Kanban cards, scheduled tasks and delegated agents. A conversation that does not offer `omr_buffer_query`, for example one opened before the plugin was enabled, keeps whole results.

## OMR tab (`/omr-v2`)

A switch and, over 24 hours and 7 days: buffered results, tokens avoided, estimated cost avoided, and how often the model read more. The switch writes `plugins.entries.omr-v2.settings.buffer_enabled`, which is read at every tool call: no restart. Off, tool results are unchanged, and earlier buffers stay readable. This tab is separate from the one of `hermes-omr-decide` (`/omr`); neither plugin needs the other.

API, mounted at `/api/plugins/omr-v2/`: `GET /buffer` and `POST /buffer` with `{"enabled": bool}`, both answering

```json
{"enabled": true, "since": "ISO|null", "periods": {"day": {"buffered": 12, "queries": 3, "tokens_avoided": 81234, "cost_avoided_usd": 0.41, "unpriced": 0}, "week": {}}}
```

A period without any row has only `null` figures, shown as « non mesuré ». Tokens avoided = (size before − size after − text read again) / 4. Cost = those tokens written once to the cache at the API price of the session's model; later cache reads and the extra calls are not counted.

## Data

`<HERMES_HOME>/plugin-data/omr-v2/buffers.sqlite3`, mode 0600, never sent anywhere. It holds the buffered texts for 30 days, and a `journal` table with counters only: time, session id, tool, sizes. The price lookup is Hermes' own.

## Interface

`src/` holds the page; `python3 ../hermes-omr-decide/scripts/build.py` generates `dashboard/dist/` and `desktop/plugin.js` with the helpers and styles of `hermes-omr-decide`. Browser test: `node tests-ui/page.mjs`, with the variables named in `../hermes-omr-decide/tests-ui/lib.mjs`.
