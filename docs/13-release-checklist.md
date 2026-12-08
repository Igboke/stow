# 13 — Release checklist

## Automated gates

- [x] `ruff format --check .`
- [x] `ruff check .`
- [x] `mypy`
- [x] `pytest --cov=stow` (coverage ≥ 85%)
- [x] Playwright UI flows (`pytest -m ui`)
- [x] axe serious/critical scan on idle, video, queue, library, playlist, pairing dialog
- [x] Pairing unit/integration tests: single-use code, expiry, cookie auth,
      loopback-only toggles, desktop rebind/rollback, `STOW_PUBLIC_HOST`
- [x] Generic URL tests: opt-in, video/playlist detection, private-host rejection
- [x] Update-check tests: version comparison, partial failures, no auto-install
- [x] Cookie tests: data-dir auto-detect, `STOW_COOKIES_FILE` override, per-job
      snapshot isolation, `0600` mode, read-only source, missing-path fallback
- [x] Settings tests: runtime `allow_any_url` toggle, persistence and env
      override, loopback-only mutations, cookie import/remove, Netscape
      validation, size cap, explicit-source protection
- [x] `docker compose config`
- [x] Docker image builds (linux/amd64) and runs with `STOW_FAKE=1`
- [x] Docker healthcheck path returns healthy
- [x] Docker app process is non-root (`ps` shows `stow`, not `root`)
- [x] Image size under 400 MB (339 MB)
- [x] Standalone Linux x64 build, smoke test, and bundle size under 250 MB
- [x] Standalone Windows, macOS arm64, and macOS x64 builds from the `v0.4.0` tag
- [ ] Standalone Windows, macOS arm64, and macOS x64 builds from the `v0.5.0` tag
- [x] Runner labels are current (`windows-latest`, `macos-15`,
      `macos-15-intel`, `ubuntu-22.04`)
- [x] GitHub Release `v0.4.0` published with all four artifacts
- [ ] GitHub Release `v0.5.0` published with all four artifacts
- [x] Security review documented in [`10-security-review.md`](10-security-review.md)

## Local performance spot check (fake backend)

Measured on the development machine with Chromium 1440 px:

- page load to network idle: **760 ms**
- resolve a video: **80 ms** (network-bound against real YouTube)
- resolve and render a 75-item playlist: **185 ms**
- expand from 60 to 75 contact cells: **335 ms**
- no horizontal scroll

The browser tests cover the 60+ playlist path; real-network timings depend on
YouTube and the connection.

## Release content

- [x] Version bumped in `pyproject.toml` and `src/stow/__init__.py`
- [x] `CHANGELOG.md` reviewed
- [x] `README.md` install, Docker, and standalone sections
- [x] `THIRD_PARTY_NOTICES.md`
- [x] Privacy and terms note
- [x] Troubleshooting guide
- [x] Docker and standalone GitHub workflows present
- [x] Screenshots refreshed for the release notes

## Manual QA matrix

Sign off on real hardware/browser combinations before tagging. At minimum:

| Platform | Install | First run | Video | Playlist subset | Cancel/retry | Library delete | Notes |
|---|---|---|---|---|---|---|---|
| Windows 11 + Docker Desktop | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | loopback compose, `./downloads` |
| Windows 11 standalone | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | SmartScreen, bundled ffmpeg |
| macOS arm64 standalone | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | Gatekeeper workaround |
| macOS x64 standalone | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | CI artifact |
| Linux x64 Docker | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] | UID/GID override |
| Linux x64 standalone | [x] | [x] | [ ] | [x] | [x] | [x] | fake smoke + bundled ffmpeg; real download checked in Docker |
| Firefox (desktop) | — | [ ] | [ ] | [ ] | [ ] | [ ] | manual pass |
| Safari (desktop) | — | [ ] | [ ] | [ ] | [ ] | [ ] | manual pass |
| iPhone Safari + Windows standalone | — | [ ] | [ ] | [ ] | [ ] | [ ] | QR pair, firewall prompt, download, forget device |
| Android Chrome + Windows standalone | — | [ ] | [ ] | [ ] | [ ] | [ ] | QR pair, download, lock/unlock phone |
| iPhone Safari + Linux/Docker | — | [ ] | [ ] | [ ] | [ ] | [ ] | LAN mapping + `STOW_TOKEN` |

Also verify:

- [ ] 375 px and 1440 px layouts, no horizontal scroll
- [ ] Keyboard-only run: `/`, Tab, Enter, Space, Esc
- [ ] Dark mode persists after reload
- [ ] Reduced-motion mode has no entrance transforms
- [ ] 200% zoom at 1280 px without horizontal scroll
- [ ] Token mode: wrong token rejected, correct token unlocks, direct file link works
- [ ] Phone: scan QR, land in Stow with no typing, download a video, reopen later without re-pairing
- [ ] Phone: **Forget this device** returns to the token gate; a fresh QR works
- [ ] Phone: wrong/expired/reused code shows the friendly 410 page
- [ ] Phone access off: no LAN listener; **Turn off phone access** returns to loopback and old QR fails
- [ ] Phone access persists across a standalone restart; the computer browser opens authenticated
- [ ] Windows firewall: allow on private networks; guest Wi-Fi failure is explained
- [ ] Dialog at 375 px and 1440 px: no horizontal scroll, QR scannable
- [ ] Downloads folder path matches the footer
- [ ] Cookie file: `cookies.txt` in the data folder is logged as enabled at startup; removing it keeps public downloads working
- [ ] Settings gear opens on the computer and is hidden in a paired phone
- [ ] **Other sites** toggle accepts an X/Twitter link immediately and YouTube-only returns after turning it off
- [ ] **Cookies → Choose cookies.txt** imports an export, survives a restart, and downloads a gated post
- [ ] Cookies are not visible in the UI, `stow.log`, or `/api/settings`, and the original export is unchanged
- [ ] **Remove** deletes only the imported copy; with `STOW_COOKIES_FILE` set, the panel shows it as externally managed
- [ ] A non-technical tester can complete the first-run flow unaided, including phone pairing

## Release commands

```bash
# Local gates
make check-all

# Docker smoke
docker compose config
docker compose up -d --build
docker compose ps
docker compose logs --tail=50 stow
docker compose down

# Standalone Linux smoke (other platforms via CI)
make standalone

# Tag after manual sign-off
git tag -a v0.5.0 -m "Stow 0.5.0"
git push origin main --tags
```

The `Standalone` workflow attaches artifacts to `v*` tags. The `Docker`
workflow publishes multi-arch images to GHCR on tags.
