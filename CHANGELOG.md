# Changelog

All notable changes to PhoneDeck will be documented here.

## [Unreleased]

### Security & Hardening
- Added comprehensive `SECURITY.md` detailing the threat model, execution invariants, and developer/AI guidelines.
- Configured hardened HTTP security headers (`Content-Security-Policy`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`) in `server.py`.
- Mitigated pairing denial-of-service in `auth.py` by separating individual IP throttling (`MAX_BAD_PER_IP = 5`) from the global code burn threshold (`MAX_BAD_PER_CODE = 15`).
- Added automated test coverage in `tests/test_server_glue.py` for security headers.

### Added
- Documentation and development workflow improvements.

## [1.0.0] - 2026-11-02

### Added
- Initial PhoneDeck V1 release.
- Android dashboard.
- Media and volume controls.
- Application launcher.
- Customizable button deck.
- LAN pairing and authentication.
