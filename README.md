# Momen Pro (Linux GTK4)

A native Linux desktop rewrite of **Momen Pro** built with Python, **GTK 4**, and **libadwaita** — helping Muslims set daily worship intentions, track today's prayers and adhkar, and stay focused during prayer windows with a Linux app/website blocker and Guardian accountability mode.

> See [GLOSSARY.md](GLOSSARY.md) for the domain language (*Flow*, *Step*, *Chrome*, *Shell*, *Stage*, *Splash*, *Arrival*, *Home*, *Intention*, *Target*, *Check-in*, *Day*).

## Features

- **Onboarding Flow**: Reversible step-by-step intention setting for daily Prayer, Darood o Salam, Dhikr routines, Qur'an recitation, Qadha, Fiqh/madhab, and location.
- **Home (Today's Day)**: Live offline astronomical prayer schedule (Fajr, Zuhr, Asr, Maghrib, Isha), daily check-ins, and intention progress that resets cleanly at local midnight.
- **Linux Prayer Blocker**:
  - Configurable prayer-time focus windows and missed-prayer lock rules.
  - User-space Linux app blocking (`/proc` scanning + XDG `.desktop` app discovery — no root required).
  - Website blocking via labeled `# BEGIN MOMEN-PRO` / `# END MOMEN-PRO` blocks in `/etc/hosts` (with optional `pkexec` helper).
  - Full-screen prayer reminder overlay and optional systemd `--user` background guard service.
- **Guardian Accountability**: Optional friend/guardian PIN lock and web approval server (`server.js` + `guardian-web/`).

## System Requirements

- Python **3.10+**
- GTK 4 (`gir1.2-gtk-4.0`) & libadwaita (`gir1.2-adw-1`)
- PyGObject (`python3-gi`)
- Optional: `gir1.2-notify-0.7` (desktop notifications), GeoClue2 (automatic location)

### Installing System Dependencies

**Ubuntu / Debian:**
```bash
sudo apt install python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-notify-0.7
```

**Fedora:**
```bash
sudo dnf install python3 python3-gobject gtk4 libadwaita libnotify
```

**Arch Linux:**
```bash
sudo pacman -S python python-gobject gtk4 libadwaita libnotify
```

## Running

Run directly from the repository:
```bash
python3 -m momen_pro.main
```

Or install in editable mode (inheriting system site packages for `gi`):
```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e ".[dev]"
momen-pro
```

## Testing

Using `pytest`:
```bash
pytest
```

Or with the standard library `unittest` runner (no extra dependencies required):
```bash
python3 -m unittest discover -s tests
```

## Desktop Integration

Install the desktop entry and icon for your user session:
```bash
mkdir -p ~/.local/share/applications ~/.local/share/icons/hicolor/512x512/apps
cp assets/icon.png ~/.local/share/icons/hicolor/512x512/apps/momen-pro.png
cp momen-pro.desktop ~/.local/share/applications/
```

(If running from a non-standard path, update `Exec=` and `Icon=` in `~/.local/share/applications/momen-pro.desktop`.)

## Guardian Web Server

The Guardian Accountability Portal is hosted at **https://momen-pro-guardian.vercel.app** (used by default in the app).

You can also self-host the Guardian approval web server locally from `server.js` and `guardian-web/`:
```bash
npm install
node server.js
```

## License

MIT — see [LICENSE](LICENSE).
