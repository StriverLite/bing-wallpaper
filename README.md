# Bing Wallpaper for Deepin

<p align="center">
  <img src="assets/bing-wallpaper.svg" width="112" height="112" alt="Bing Wallpaper icon">
</p>

<p align="center">
  Daily Bing wallpaper for Deepin 25 with per-monitor native-resolution cropping,
  a locally generated night variant and a multilingual tray UI.
</p>

<p align="center">
  <a href="https://github.com/StriverLite/bing-wallpaper/releases/latest">
    <img alt="Latest release" src="https://img.shields.io/github/v/release/StriverLite/bing-wallpaper?sort=semver">
  </a>
  <a href="#license">
    <img alt="License" src="https://img.shields.io/badge/license-source--available-orange">
  </a>
  <img alt="Platform" src="https://img.shields.io/badge/platform-Deepin%2025%20%7C%20Linux-2f6f9f">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776ab">
  <img alt="UI languages" src="https://img.shields.io/badge/UI%20languages-6-6a5acd">
</p>

---

## Table of contents

- [Features](#features)
- [Supported languages](#supported-languages)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [Configuration](#configuration)
- [How it works](#how-it-works)
- [Build from source](#build-from-source)
- [Project layout](#project-layout)
- [Adding a translation](#adding-a-translation)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)
- [Acknowledgements](#acknowledgements)

## Features

- Downloads the daily Bing image from nine markets: China, United States,
  Japan, United Kingdom, Germany, France, Australia, Canada and India.
- Crops the image to each monitor's native resolution instead of stretching one
  shared file.
- Detects monitors that appear after login or are hot-plugged later, then
  rebuilds and applies the current wallpaper to every screen.
- Generates a night variant locally for Deepin dark mode, with no extra
  download.
- Switches automatically once per day at 00:05, keeps retrying while the
  official image has not advanced, and refreshes promptly after the network
  comes back.
- Previous/Next walks one calendar day at a time. Missing days still inside the
  Bing archive are downloaded on demand.
- Gallery to apply, delete or open any downloaded wallpaper.
- Restore the wallpaper that was active before Bing Wallpaper was enabled.
- Optional autostart, notifications and keep-days cleanup.
- Six interface languages, following the system by default and selectable in
  Settings.
- Native Deepin StatusNotifierItem tray plus normal taskbar entries for the
  Settings and Gallery windows.
- Ships as a Deepin-compliant deb under `/opt/apps/com.striverlite.bingwallpaper`.

## Supported languages

| Language | Code |
|---|---|
| Simplified Chinese | `zh_CN` |
| English | `en_US` |
| Japanese | `ja_JP` |
| German | `de_DE` |
| French | `fr_FR` |
| Spanish | `es_ES` |

`auto` follows the system language. Missing keys fall back from the selected
language to English, then Chinese, then the key name.

## Requirements

- Deepin 25 with DDE for the full tray and wallpaper integration.
- Python 3.12 or newer when running from source.
- PySide6 6.8 or newer and `dbus-next` for source runs.
- Network access to `bing.com`.
- For building the deb: gcc, Nuitka 4.4 and patchelf 0.19 or newer.

Other Linux desktops may start the app, but applying the wallpaper relies on
Deepin's `org.deepin.dde.Appearance1` D-Bus service.

## Installation

### Debian package (recommended)

Download the latest deb from
[Releases](https://github.com/StriverLite/bing-wallpaper/releases/latest), then
install or upgrade with the same command:

```bash
sudo dpkg -i com.striverlite.bingwallpaper_*_amd64.deb
```

Launch it from the launcher or run:

```bash
/usr/bin/bingwallpaper
```

Uninstall the application:

```bash
sudo dpkg -r com.striverlite.bingwallpaper
```

Configuration, history and downloaded wallpapers are kept in:

- `~/.config/com.striverlite.bingwallpaper/`
- `~/.local/share/com.striverlite.bingwallpaper/`
- `~/Pictures/BingWallpaper/`

They are left in place on upgrade and on uninstall.

### Run from source

```bash
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install PySide6 dbus-next
.venv/bin/python main.py
```

## Usage

The tray menu provides:

- **Change wallpaper now** – fetch and apply the latest Bing image.
- **Previous wallpaper / Next wallpaper** – move one calendar day at a time.
  Missing days inside the archive are downloaded automatically; older days are
  reported and skipped with a notification.
- **Open gallery** – browse, apply, delete or open downloaded wallpapers.
- **Restore original wallpaper** – put back the wallpaper captured before the
  first switch.
- **Start automatically at login** – toggles the XDG autostart entry.
- **Settings** – market, save location, keep days, notifications, monitor mode,
  night variant, daily update and interface language.
- **Quit**.

Settings changes apply immediately. Switching the interface language
retranslates the tray, Settings and Gallery without a restart.

## Configuration

Everything is stored in
`~/.config/com.striverlite.bingwallpaper/config.json` and can be edited from
Settings. The settings that matter for day-to-day use:

| Key | Default | Meaning |
|---|---|---|
| `market` | `zh-CN` | Bing market used for the daily image |
| `language` | `auto` | UI language, `auto` follows the system |
| `auto_daily` | `true` | Switch to the new image once per day |
| `all_monitors` | `true` | Apply to every monitor, not only the primary one |
| `night_mode` | `true` | Use the night variant while DDE is in dark mode |
| `save_dir` | `~/Pictures/BingWallpaper` | Where downloads and crops are written |
| `keep_days` | `30` | Days of history kept on disk |
| `notify` | `true` | Desktop notifications for manual actions |

The remaining keys are runtime state (`active`, `last_applied_date`,
`archive_dates` and similar) maintained by the app.

## How it works

- Bing's `startdate` is one day behind the local date. The app maps archive
  positions to local dates so today's folder, history entry and UI title always
  use today's date.
- The daily scheduler checks at 00:05. If Bing has not published the new image
  yet, it keeps polling at a low frequency. Failed requests retry after 1, 2, 4,
  8, 16 and 30 minutes, and a network reachability watcher triggers an immediate
  check when connectivity returns.
- The official archive is read through two overlapping windows (`idx=0` and
  `idx=7`), covering about 15 days. Older days cannot be fetched from Bing and
  are reported instead of silently skipped.
- The monitor list is polled every 10 seconds and re-checked 3 seconds after
  startup. When the set of monitors or a resolution changes, or when the current
  wallpaper has no crop for a connected screen, the image is rebuilt and applied
  to every monitor.
- A wallpaper change is verified per monitor by reading the applied background
  back from DDE. If a screen did not take the new image, the apply is retried
  every 5 seconds up to 6 times.
- The night variant is produced locally with `QImage`/`QPainter`, so no second
  image is downloaded.
- Wallpapers are applied through
  `org.deepin.dde.Appearance1.SetMonitorBackground` using each monitor's
  physical connector name.

## Build from source

```bash
python3 -m venv .build/venv
.build/venv/bin/pip install -U pip
.build/venv/bin/pip install PySide6 dbus-next nuitka patchelf
```

Build the standalone tree:

```bash
PATH="$PWD/.build/venv/bin:$PATH" .build/venv/bin/python -m nuitka \
  --standalone \
  --enable-plugins=pyside6 \
  --include-qt-plugins=networkinformation \
  --include-package=bingwallpaper \
  --include-package=dbus_next \
  --include-data-dir=bingwallpaper/locale=locale \
  --nofollow-import-to=tkinter,PyQt5,PySide2 \
  --output-dir=.build/nuitka \
  --output-filename=bingwallpaper \
  main.py
```

Package it:

```bash
bash packaging/build-deb.sh
```

The deb is written to `dist/`. Two build details matter:

- The venv's patchelf must come first in `PATH`; Nuitka rejects the 0.18 release
  commonly shipped by distributions.
- Locale JSON files are placed in `locale/` next to the executable because
  Nuitka refuses data directories whose name equals the entry point. The loader
  checks the package directory, its parent and the executable directory.

The `networkinformation` Qt plugin is required: without it the packaged build
loses reachability monitoring and falls back to timer-only retries.

## Project layout

```text
main.py                     Entry point for source and Nuitka builds
bingwallpaper/
├── app.py                  Application wiring, single instance, i18n startup
├── config.py               JSON configuration
├── constants.py            App ID, version, paths, market list
├── controller.py           Fetching, scheduling, navigation and wallpaper apply
├── i18n.py                 Language pack loading, resolution and fallback
├── locale/                 Flat JSON language packs
├── models.py               Monitor and wallpaper models
├── tasks.py                Background task thread
├── core/                   Bing API, download, imaging, monitors, history, autostart
└── ui/                     Tray/SNI, Settings, Gallery, theme and widgets
packaging/
├── bingwallpaper.desktop   Desktop entry
└── build-deb.sh            Nuitka output to Deepin deb
assets/                     Application icon
```

## Adding a translation

1. Copy `bingwallpaper/locale/en_US.json` to `bingwallpaper/locale/<code>.json`,
   for example `pt_BR.json`.
2. Translate the values and keep every key unchanged.
3. Add `("<code>", "<native name>")` to `LANGUAGE_OPTIONS` in
   `bingwallpaper/i18n.py` so the language appears in Settings.
4. Run the app, switch to the new language and check the tray, Settings and
   Gallery. Missing keys fall back automatically.
5. Open a pull request with the JSON file and the `i18n.py` change.

All locale files must contain the same 81 keys.

## Troubleshooting

**Only the primary monitor changed.** Fixed in 2.2.2. The app now rebuilds and
reapplies the current image for every monitor within about 10 seconds of a
screen appearing or changing resolution.

**The wallpaper did not change today.** Bing publishes the new image late in the
day. The app keeps checking at a low frequency and also refreshes as soon as the
network comes back, so no manual action is needed.

**Previous wallpaper stops at an old date.** Bing only serves roughly the last
15 days. Days outside that window cannot be downloaded again, and the app tells
you instead of skipping silently.

**No tray icon.** The tray uses Deepin's StatusNotifierItem host. On desktops
without DDE the icon will not appear, even though the app keeps running.

**Chinese input does not work in the settings window.** Install the Qt6 fcitx5
frontend: `sudo apt install fcitx5-frontend-qt6`.

Logs are written to `/tmp/com.striverlite.bingwallpaper.log`:

```bash
tail -f /tmp/com.striverlite.bingwallpaper.log
```

## Known limitations

- The app is designed for Deepin 25/DDE. Other desktop environments do not
  expose the wallpaper and tray services it expects.
- Bing only keeps a limited archive. Days older than the two archive windows
  cannot be downloaded again, even though the gallery still lists locally kept
  history.
- Qt's own file dialog strings depend on the Qt translations available on the
  system; the application UI itself is fully localized.

## Contributing

- Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`,
  `fix:`, `docs:`, `chore:`).
- Keep user-visible text in `bingwallpaper/locale/*.json`; do not hard-code
  strings in the UI.
- Test both source mode and the packaged binary when changing scheduling,
  navigation, monitor handling or i18n behaviour.
- Open an issue before large behavioural changes, and describe the Deepin
  version, monitor setup and what you expected to happen.

Bug reports and pull requests are welcome at
[issues](https://github.com/StriverLite/bing-wallpaper/issues).

## Security

Please do not open a public issue for security problems. Report them privately
to [striverlite@foxmail.com](mailto:striverlite@foxmail.com) with the affected
version and reproduction steps.

## License

This project is published as **source-available**. You may use and modify it for
personal and non-commercial purposes. Commercial use requires prior written
permission from the author; contact
[striverlite@foxmail.com](mailto:striverlite@foxmail.com).

A formal `LICENSE` file has not been added to this repository yet. The eventual
license text will be published once the terms are confirmed.

## Acknowledgements

Bing wallpapers are provided by Microsoft Bing and remain the property of their
respective owners. This project only downloads and applies them locally for
personal wallpaper use. Deepin and DDE are trademarks of their respective
owners.

<p align="center">
  If this project is useful to you, consider giving it a star.
</p>
