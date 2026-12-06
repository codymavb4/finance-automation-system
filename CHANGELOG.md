# Changelog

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
