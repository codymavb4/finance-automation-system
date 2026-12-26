# Changelog

## [Unreleased] - Phase 2: FastAPI, loads and edits
### Added
- `POST /cargas`: free text, processed like the app's load box. Each request carries a `clave_envio` (UUID): sending it again answers "repetida" and saves nothing twice (the load is recorded in `cargas_pendientes` as processed, in the same transaction as its movements). 201 saved, 202 pending (the AI did not answer), 422 something missing, 429 too many pending loads.
- `GET /cargas/pendientes`, `POST /cargas/{id}/reintentar` and `DELETE /cargas/{id}`.
- `PATCH /movimientos/{id}` and `DELETE /movimientos/{id}`, only for the user's own rows (row level security). Rules in `src/logic/edicion.py`, shared with the app: an asset keeps its operation and its category, a changed amount or quantity recalculates the asset's quote, dates between 2000 and tomorrow.
- Type and category must match: an income goes in an income category ("Ingresos") and an expense in an expense one. The API answers 422 and the Historial form only offers the categories of the chosen type (the type picker sits above the form so the list follows it).
- Correcting the category or the type (expense or income) blocks the word of the original text in that user's dictionary (`jerga`, estado `bloqueada`): it is no longer learned.
- `PUT /metas/actual`: the new goal becomes active and the previous one stays as history.
- A purchase or sale without an amount ("compré 0.01 BTC") is completed with the price of the moment (`src/logic/precio_momento.py`): crypto, and CEDEARs while the market is open, with a price at most 30 minutes old; CEDEARs with the market closed, with the last real session's close. Sessions skip Argentine holidays and tourist bridge days (`src/services/feriados.py`, ArgentinaDatos, once per year per process); if the holidays cannot be read, a CEDEAR without an amount is not calculated. The confirmation says so ("monto calculado con el precio de data912, cierre del jueves 24/12; si pagaste otro, editalo") and the movement stores `precio_fuente` and `precio_cotizado_en`. Without a price, the amount is missing. The nightly bot does not use it: a load processed hours later has no price of the moment.
- Streamlit Historial: Editar and Borrar on every row, with the original text when it differs from the description. Delete asks to confirm. The dashboard updates right after saving.
- `scripts/probar_api.py --cargar "texto" [--borrar]`: tries the load, the repeated key and an edit.

### Fixed
- Each request appeared twice in the uvicorn terminal (Streamlit adds its own handler to the uvicorn loggers); the API removes it.
- `scripts/probar_api.py` no longer shows `SyntaxWarning: invalid escape sequence`.

## [Unreleased] - Phase 2: FastAPI, read endpoints (renumbered: was Phase 3)
### Added
- `src/api/`: FastAPI app with `GET /salud`, `/yo`, `/movimientos` (date, category and type filters, keyset pages), `/movimientos/{id}`, `/metas/actual` and `/patrimonio` (holdings at real prices, reusing `patrimonio.py`). Run with `uvicorn src.api.main:app`; docs at `/docs`.
- Firebase ID token verification (`src/api/auth.py`): Google's public keys (cached as Google says), RS256 signature, project audience and issuer, expiry and verified email. The token is never printed.
- `usuarios.firebase_uid`: linked by verified email on the first API call, then used to identify the user. An email already linked to another uid, an unknown account or a paused one gets 403.
- `RepositorioPostgres.como_usuario(id)`: every transaction runs as the limited role `econo_app` with `app.usuario_id`, so row level security only lets the API see that user's rows. System tables (prices, AI calls, model chain) stay on the normal connection. Optional connection pool (`psycopg_pool`) for the API.
- `db/migraciones/12_api.sql`: `movimientos.precio_fuente`, `precio_cotizado_en` and `editado_en`; `jerga` policies for the API (read own and shared, write own only).
- `requirements-api.txt` (FastAPI, uvicorn, psycopg-pool, PyJWT) and `scripts/probar_api.py` to try the local API with a real login.

## [Unreleased] - Phase 3: model chain panel (self-healing AI, part 3)
### Added
- Admin panel, AI health tab: the bot and app chains (place, state, who each substitute replaces, last check, pin), candidates and removed models, the change history with "Volver atrás", manual changes (move up or down, remove, put back in its place, add to the chain, add a free candidate) and the last 7 days of check results.
- Every change shows before/after and needs Confirmar; removing and reverting also ask to type the mode. "Volver atrás" leaves the chain as it was before that change and also undoes the later ones in that mode (`revertido_en`, `revertido_por`).
- `db/migraciones/11_panel_modelos_ia.sql`: `modelos_ia.fijo_hasta`, and `autor`, `cadena_antes` and `cadena_despues` in `cambios_modelos_ia`. A deferred trigger rejects leaving a mode without an active model.

### Changed
- A manual change or a revert pins the models it touched for 7 days: one failed check does not move them, two in a row do.
- The check recomputes the chain with the table locked when it saves, so a change made from the panel while it runs is not overwritten. Every change it makes now stores the full chain before and after.
- Confirming a change in the panel clears the 10-minute chain cache: on Streamlit Cloud the next load of any user already uses the new chain.

### Fixed
- Saving the chain no longer collides with the unique place index when a substitute changes places in the same night.

## [Unreleased] - Phase 3: self-healing model chain (self-healing AI, part 2)
### Added
- The model chain lives in the database (`db/migraciones/10_modelos_ia.sql`: `modelos_ia`, `chequeos_ia`, `cambios_modelos_ia`), one for the bot and one for the app. The daily check maintains it: a model that fails (wrong answer, or no answer after the retry) moves to the end of the chain without being deleted, and gets its place back when it passes again.
- Free replacement candidates (Groq, and OpenRouter `:free` with a confirmed price of 0): when a model is failing, up to 2 per mode per night are tested and the first one that passes takes its place until it recovers. A model the provider reports as nonexistent two days in a row leaves the chain.
- `scripts/modelos_gratis.py` lists the free models available today in Groq and OpenRouter.
- Every check result and every chain change (with reason, list before and after, and the GitHub run id) is recorded for the admin panel (part 3).

### Changed
- The app and the bot read their chain from the database (cached for 10 minutes in the app). If the database does not answer, the app uses `MODELOS_IA_APP` (or `MODELOS_IA` if it is empty) and the bot uses `MODELOS_IA`.
- The nightly bot starts when the check finishes (`workflow_run`) instead of at a fixed time, with a fallback schedule at 06:43 (Argentina). In both automatic triggers it does not run if it already ran automatically in the last 12 hours, and the chained bot only runs when the check was started by its schedule (a check run by hand does not start the bot). The check runs at 00:17 (Argentina). The bot no longer runs on pushes to `develop`.

## [Unreleased] - Phase 3: pending loads, retries and failures (self-healing AI, part 4b)
### Added
- The app retries a user's pending loads 5 min, 30 min and 2 h after they were saved, at most 3 per visit, once per session and only after the dashboard is shown.
- The nightly bot tries every pending load once per night (new `noches` column, `db/migraciones/9_cargas_pendientes_noches.sql`). After 3 nights a load becomes **failed**; the user sees it in the box with **Reintentar** (tried again right away) and **Descartar**.
- At most 20 open loads per user (pending, in progress or failed), with a clear message when the limit is reached.
- Admin panel, AI health tab: count of pending, in progress, failed and processed (last 7 days) loads. The bot adds a GitHub warning, with counts only, when loads become failed.
- Processed and discarded loads older than 30 days are deleted by the bot.

### Changed
- Content problems (missing amount, or a valid AI answer with no movements) make a pending load fail right away, because retrying will not fix them. Model problems (broken JSON, an empty or invalid answer, missing items or unknown ids) are treated like an AI that did not answer and follow the normal retries.

## [Unreleased] - Phase 3: pending loads (self-healing AI, part 4a)
### Added
- **Pending loads** (`db/migraciones/8_cargas_pendientes.sql`, `src/logic/pendientes.py`): when no AI model answers or there is no exchange rate, a load from the app is no longer lost. The text is stored in the new `cargas_pendientes` table with its original time and an `origen` column, so it can later replace the Google Sheets draft. The nightly bot processes them oldest first, with the original date and that day's exchange rate.
- The app shows a yellow notice instead of the error, a "Pendientes" box with a Discard button, and a one-time green notice once a pending load was processed. A text equal to one of the user's pending loads asks "¿Es otra?" before saving. If nothing could be saved, the text goes back into the box.
- Duplicates: one `clave_envio` (uuid) per form submission stops double clicks and retries; two identical loads on purpose (two coffees) are both kept.
- Only one process can claim a pending load, and movements, goal and status are saved in one transaction. Logs show only the load id, counts and a reason built from fixed words, never the text or amounts.

### Fixed
- A movement with amount 0 or without an amount is never saved, from the app, the bot or a pending load ("asdf" was saved as "$ 0"). The app says the amount is missing and puts the text back in the box; the bot leaves the draft untouched. The database layer also rejects it.

### Changed
- `processor`: `ServicioNoDisponible` (AI or exchange rate unavailable, worth retrying) is now separate from `ErrorProcesamiento` (the AI answered but did not understand).

## [Unreleased] - Phase 3: daily AI check (self-healing AI, part 1)
### Added
- **Daily AI model check** (`.github/workflows/chequeo_ia.yml`, `scripts/chequeo_ia.py`, `src/logic/chequeo_ia.py`): every day at 00:00 UTC (21:00 in Argentina, 3 hours before the nightly bot) each model of the bot list (`MODELOS_IA`) and the app list (`MODELOS_IA_APP`) gets 8 generic phrases with a known answer in one call. Category, type, exact amount and, for investments, the asset must match; phrases with "lucas" and "k" catch ×1000 errors. It only reports for now: no list is changed.
- A model that did not answer because of a temporary error (429, 5xx or a timeout) is tried once more at the end of the run, after a 2-minute wait (`CHEQUEO_ESPERA_REINTENTO`).
- The job summary shows a per-model table, and a warning when the app list arrives empty. The job fails (and GitHub emails) only when no model of a list passed.
- The public log never shows the prompt or private content: everything printed during a check goes through a filter that hides any private fragment and truncates long values.

## [Unreleased] - Phase 3: admin panel in tabs
### Added
- The admin panel is split into tabs: client onboarding, **Clients**, AI health and slang dictionary.
- **Clients** tab: every client with status, sign-up date, number of movements and last movement; rename a client and pause or activate it (admin accounts cannot be paused from there).

### Changed
- Slang dictionary: an entry becomes active after the AI gives the same category on **3 different days** (was 2 loads, even on the same day). A personal entry with no activity for 60 days expires: it is not used and starts over. Shared entries and admin decisions do not expire; resolving a conflict counts as activity.
- The dictionary table no longer shows user names: "Scope" says Personal or Shared, plus how many users have that word.

## [Unreleased] - Phase 3: removing what is no longer used
### Removed
- Template-based onboarding: copying the master template (Apps Script web app `apps_script/alta_clientes.gs` or the Service Account), the clean-template check and the template field in the admin panel. Onboarding only adds the client to Supabase; with `DATA_BACKEND=sheets` it now shows a clear error.
- The admin panel's "Mantenimiento" section (Service Account Drive quota and trash).
- `TEMPLATE_ID`, `ALTA_WEBAPP_URL` and `ALTA_TOKEN` settings, and the bot's `TEMPLATE_ID` skip (no template is registered as a client in Supabase).

## [Unreleased] - Phase 3, Step 4b (AI reliability)
### Added
- **Model chain with fallback** (`src/logic/modelos_ia.py`): the `MODELOS_IA` secret lists `provider/model` in order (Gemini, Groq, Cerebras, OpenRouter). Each call has a timeout (12 s in the app, 300 s in the nightly bot) and one retry on transient errors (5xx, 429, timeout, broken JSON); permanent errors (bad key, unknown model) go straight to the next model. In the app the whole chain is capped at 40 s. Models without their API key are skipped. Without `MODELOS_IA`, only Gemini is used, as before.
- **Call metrics** in the new `llamadas_ia` table (`db/migraciones/4b_llamadas_ia.sql`): provider, model, mode, task, attempt, duration, success and JSON validity. No user text is stored. A metrics failure never blocks an entry.
- Default chain tested on 2026-12-18: `gemini/gemini-3.8-flash, groq/openai/gpt-oss-120b, openrouter/z-ai/glm-5.3:free`. Discarded: `gpt-oss-20b` (empty answers), `qwen3.8-27b` (amounts ×1000), Gemma 4 `:free` (rate-limited upstream), Nemotron `:free` (over 60 s).
- The timeout is now total: OpenRouter keeps the connection alive with whitespace, so a 60 s read timeout let one call run for 278 s. Responses cut by length or empty count as failures; `max_tokens` raised to 8192 for reasoning models.
- In the app a timed-out model is not retried: the next model is tried right away.
- **"Salud de la IA"** in the admin panel: per-model table (last 24 h vs. previous 7 days) and a warning when a model fails, returns broken JSON or slows down noticeably.

## [Unreleased] - Phase 3, Step 4 (cut-over to Supabase)
### Added
- **Instant entry:** a "Cargar movimiento" box at the top of the dashboard. Each line goes through the same `TransactionProcessor` as the nightly bot and is saved right away through `src/data` with `origen = 'app'`; the dashboard cache is cleared so it shows up at once. Lines starting with `META` update the goal. If the AI cannot process everything, nothing is saved.
- Fast AI mode for that box (`thinking_budget=0`): ~5 s instead of 1–3 minutes on 2026-12-18. The nightly bot keeps the normal mode.

### Changed
- The nightly bot runs with `DATA_BACKEND=postgres` and `DATABASE_URL`; it refuses to start without `DATABASE_URL` instead of falling back to Sheets. From Google it only reads and clears each client's draft (`Borrador_Finanzas`) until Step 5. `CLIENTS_REGISTRY_ID` and `TEMPLATE_ID` are no longer passed.
- With `DATA_BACKEND=postgres`, onboarding in the admin panel only adds the client to Supabase (active, no sheet): no Apps Script, no template copy.
- `Settings` no longer requires Google credentials to start; they are only needed when the draft sheet is opened.
- `guardar_movimientos` takes `origen` in both backends (Sheets ignores it).

## [Unreleased] - Phase 3, Step 3
### Added
- `scripts/migrar_a_supabase.py`: copies clients, movements and goals from Google Sheets to Supabase, one transaction per client. Dry run by default (copies, compares and rolls back); `--aplicar` commits. Compares count, amount totals, asset quantities and the goal between sheet and database; a mismatch rolls that client back. Re-runnable until the cut-over (Step 4): it replaces the client's `migracion` rows and never touches rows loaded directly on the database.
- Old rows stored as `USD` get their real dollar name only when the description says it ("Compra Dolares Oficial" → `Dolar Oficial`).
- Applied on 2026-12-14: 4 clients, 20 movements, totals match.

### Fixed
- The nightly bot failed because Google retired the `gemini-flash-latest` alias. The model is now pinned (`gemini-3.8-flash`), can be changed with the repository variable `GEMINI_MODEL`, and Gemini errors show their real cause in the log.

## Phase 3, Step 2c
### Added
- **Asset symbol:** CEDEARs and crypto are stored with their symbol (`AAPL`, `BTC`) in a new `Simbolo` column (column J of `Base_Datos_Historica`, `simbolo` in the database). Old sheets get the J1 header automatically; an existing header in J is never overwritten.
- **Sales:** "vendí 50 dólares" is stored with a negative quantity and a positive amount, using the dealer's buy price. Holdings subtract sales at average cost.
- `src/logic/patrimonio.py`: holdings and valuation as plain logic (reused by the Step 5 API). Each dollar valuation shows its source and update time.
- `db/migraciones/2c_simbolo.sql` for the existing Supabase project.

### Fixed
- CEDEAR and crypto quantities were computed as `amount / dollar rate` (dollars, not units). They now hold the real number of units, or stay empty if the user did not say it.
- CEDEARs and crypto were valued at the blue dollar. Until per-symbol prices arrive (Step 5) they are shown at cost with a note; old rows without a symbol appear as "(sin especificar)".
- Investment movements always use the "Ahorro e Inversion" category.
- Dashboard: selling assets no longer counts as income; savings are net (purchases − sales).

## [3.9.1] - Unreleased (rama `privado-prompt`)
### Changed
- The parser's Argentine-specific rules and the keyword list moved out of the public code. They load from `PARSER_RULES` / `KEYWORDS_JSON` (env) or `private/` (gitignored), falling back to generic examples in `prompts/`. The JSON output contract stays in the public code.

## [3.9.0] - 2026-12-06
### Added
- **Client Registry:** a single Google Sheet (`CLIENTS_REGISTRY_ID`) lists all clients. The web app reads it at login and the nightly bot processes every active client. Replaces both `[clients]` in secrets and the hardcoded list in `main.py`. New `scripts/migrar_registro_clientes.py`.
- **Automatic onboarding:** `apps_script/alta_clientes.gs` (Apps Script web app running as the admin) copies the template, shares it and adds the client to the registry. Works around service accounts having no Drive quota.
- **Email verification:** new accounts get a verification email; unverified accounts cannot log in (emergency switch: `REQUIRE_EMAIL_VERIFICATION = "false"`).

### Changed
- Migrated from the discontinued `google-generativeai` to `google-genai`. Model configurable with `GEMINI_MODEL`.
- The nightly job exits with code 1 when any client fails, so GitHub flags the run.

## [3.8.0] - 2026-12-06
### Fixed
- **Movement dates:** movements were stamped with the processing time (00:00), so they landed on the next day (and on the next month on the last day of the month). Each row now uses the timestamp written in column B of `Borrador_Finanzas` by `apps_script/registro_hora.gs`. Rows without a timestamp processed before 06:00 are dated the previous day.
- **Dollar rate by date:** purchases without an explicit rate now use the rate of the movement's date (ArgentinaDatos historical API, falling back to the last business day or to the current DolarApi rate).
- **Wrong rate type:** `get_rate("oficial")` and `get_rate("bolsa")` returned the blue rate because those keys were missing from the alias map. Official and MEP purchases (and the "Dólar Oficial" dashboard card) now use the right rate.
- **Goals:** a row is a goal only if it starts with "META" (before, words like "metalúrgica" were treated as goals).
- **Master template:** cloning now refuses a template that already contains movements, and the nightly bot skips `TEMPLATE_ID`. New `scripts/crear_plantilla_limpia.py` creates an empty template from an existing sheet.

### Changed
- The LLM prompt now receives `{id, texto}` items and returns the `id` of each movement, so every result maps back to its row.
- Added `tests/test_fase1.py` (offline, no credentials needed).

## [3.7.2] - 2026-12-06
### Security
- Removed the hardcoded super-admin email from `web_app.py`. Admin access now comes only from `ADMIN_EMAILS` / `ADMIN_EMAIL` in secrets.
- Removed the hardcoded `TEMPLATE_ID` fallback from `admin_panel.py`.
- Admin panel now re-checks admin rights before rendering (defense in depth).

### Changed
- New `src/services/secrets_helper.py` centralizes secrets loading (Streamlit secrets first, then environment variables), so the admin panel also works locally with `.env`.
- Added `.streamlit/secrets.toml.example` documenting the expected structure.
- README rewritten: the project is active again, with a public roadmap.

### Fixed
- Removed duplicated imports and a dead, partial `login_screen()` definition in `web_app.py`.
- Fixed `.gitignore` line that had an inline comment (git does not support inline comments).
- Removed a duplicated entry in this changelog.

## [3.7.1] - 2026-01-24
### Fixed

- Fixed admin panel button visibility by refreshing `secrets.toml` with `[admin]` section.
- Added hardcoded fallback for super-admin email to ensure access.
- Updated `web_app.py` and `admin_panel.py` to support structured secrets with mixed-case fallback keys.
- Reverted `secrets.toml` to use top-level keys for Admin config to resolve loading consistency issues.
- Added hardcoded fallback for `TEMPLATE_ID` in `admin_panel.py` to bypass secrets loading failures.
- Added **Maintenance Section** in Admin Panel to list and delete files owned by the Bot Service Account (Fixes Drive Quota Exceeded error).
- Resolved `ImportError` by strictly enforcing module reload via `importlib` in `admin_panel.py`.
- Fixed `SyntaxWarning` in `web_app.py` by using raw strings for escaped characters.
- Implemented **Advanced Storage Manager** (Drive API v3) with storage quota visualization and "Empty Trash" capability to resolve 403 errors.
- Fixed `NameError: name 'gspread' is not defined` by restoring the import in `admin_service.py`.
- Fixed `NameError` crash by restoring missing `user_email` variable definition.
