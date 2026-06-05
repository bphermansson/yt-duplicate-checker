# YouTube Playlist Duplicate Checker

A GNOME GTK4/Libadwaita desktop application to detect duplicate (exact and fuzzy-matched) entries in YouTube playlists.

## Requirements

The app requires standard GNOME system packages and Python 3.

On Fedora:
```bash
sudo dnf install python3-gobject gtk4 libadwaita
```

## Installation & Running

1. **Set up a Python virtual environment (optional but recommended)**:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies**:
   ```bash
   pip install -e .
   # Or install dev dependencies:
   pip install -e ".[dev]"
   ```

3. **Run the application**:
   ```bash
   yt-duplicate-checker
   ```
