# Changelog

## [3.7.1] - 2026-01-24
### Fixed

- Fixed admin panel button visibility by refreshing `secrets.toml` with `[admin]` section.
- Fixed admin panel button visibility by refreshing `secrets.toml` with `[admin]` section.
- Added hardcoded fallback for super-admin email to ensure access.
- Updated `web_app.py` and `admin_panel.py` to support structured secrets with mixed-case fallback keys.
- Fixed `NameError` crash by restoring missing `user_email` variable definition.
