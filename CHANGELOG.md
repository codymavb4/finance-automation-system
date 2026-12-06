# Changelog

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
