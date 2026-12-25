# Cat Cursor (Fedora Linux)

Your mouse pointer, replaced by a little cat that runs after your mouse. Or a fox. Or a bunny. Or a superhero with elemental powers.

![Characters running and talking](docs/demo.gif)

**[Download for Fedora Linux (RPM)](https://github.com/AvalonWaveSoftware/cat-cursor/releases/latest)** · Fedora Linux (KDE Plasma Wayland, Hyprland, and X11)

## Install on Fedora Linux

1. Download the `.x86_64.rpm` package from [Releases](https://github.com/AvalonWaveSoftware/cat-cursor/releases/latest).
2. Install (or upgrade) with `dnf`:
   ```bash
   sudo dnf install ./cat-cursor-1.3.0-6.fc*.x86_64.rpm
   ```
3. Launch **Cat Cursor** from your application menu or run `cat-cursor` from a terminal.

## How it works on Fedora Linux

- **Multi-monitor Wayland & X11 overlay**: Uses `layer-shell-qt` (`LayerShellQt::Window` per monitor) on Wayland for a transparent, click-through overlay that follows your pointer seamlessly across all screens, plus a native C99/OpenMP SDF renderer (`_catshader.so`) for smooth 60 FPS animation.
- **Full pointer & desktop reactions on Wayland**:
  - Temporary KWin script over session DBus for global cursor coordinates, window-launch detection, popup menu shrink, and the global `Ctrl+Alt+Shift+C` toggle shortcut.
  - Pointer-only `udev` rule (`72-cat-cursor-pointer.rules`, explicitly excluding keyboards) for out-of-the-box global click, right-click, drag, and standard/hi-res scroll wheel reactions.
  - `systemd` user DBus + KWin window monitoring for the app-launch loading spinner, and PipeWire (`wpctl`) / PulseAudio (`pactl`) volume reactions.
- **Hide the normal arrow (Wayland & X11)**:
  - On Wayland (KDE Plasma 6, GNOME, Hyprland), generates inherited XCursor + Plasma 6 scalable SVG themes (`cat-cursor-dot` and `cat-cursor-blank`) that replace only the default arrow while preserving text I-beam, hand, and resize cursors, with a crash-safe `--guard` watchdog (and `cat-cursor --restore-cursor` recovery command).
  - On X11, uses `libXfixes`.
- **Step aside while you type (privacy-safe)**:
  - Uses native Wayland `ext_idle_notifier_v1` (`get_input_idle_notification`) to detect typing activity while the mouse is still — **zero keyboard device access and zero keylogging**.
- **Completely offline**: Never goes online and never reads your keyboard.

## Turning it off

Press `Ctrl+Alt+Shift+C` or use the system tray icon menu (**Turn Off** / **Quit Cat Cursor**). Quitting automatically restores your normal cursor theme.

## What it does

![Every reaction](docs/reactions.png)

Clicks, right-clicks, drags, scrolling, opening apps, purring, and dizzy falls have soft sound effects, and each animal has its own voice. Turn them on or off in the tray menu, or adjust volume and behavior in **Customize → Cursor**.

It also has a ball of yarn you can throw around the screen (in the tray menu).

## 12 characters

![The built-in characters](docs/characters.png)

## 6 superheroes

![Voltpaw, Emberfox, Frostbun, Bouldor, Duskclaw and Novahound](docs/heroes.png)

Move fast or click to see their powers: lightning, fire, ice, earthquakes, shadow smoke, and stars. They're at the end of the **Styles** row. You can also give a cape, a hero suit, or a power to your own characters.

## Make your own

Change the colors, pattern, eyes, ears, tail, and accessories, use any emoji (built-in picker) or your own picture, or press **Surprise me**. The app's icons change to match.

![The customize window](docs/make-your-own.png)

## Build the RPM yourself

```bash
./packaging/fedora/build-rpm.sh
```

Requires `rpm-build`, `gcc`, `python3-pyside6`, and `desktop-file-utils`. Built `.x86_64.rpm` and `.src.rpm` packages are written to `dist/`.

To run the automated test suite without launching the overlay:
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=linux python3 -m catcursor.app --logictest
```

### Project layout

| Path | What's in it |
|---|---|
| `linux/catcursor/_shader.c` | C99 + OpenMP SDF character and superhero spark renderer |
| `linux/catcursor/_wlidle.c` | Native Wayland `ext_idle_notifier_v1` idle/typing detector |
| `linux/catcursor/pose.py`, `rig.py` | 16 animation acts and 3D articulated rig |
| `linux/catcursor/follower.py` | Pointer chasing, click/drag/scroll/shake/nap state machine |
| `linux/catcursor/style.py`, `powers.py` | 18 built-in characters and 6 elemental superhero powers |
| `linux/catcursor/overlay.py`, `platform_linux.py` | Multi-monitor Wayland/X11 overlay and Linux input/DBus bridges |
| `linux/catcursor/cursor_hide.py` | Wayland XCursor + Plasma 6 SVG arrow hider and crash guard |
| `linux/catcursor/studio.py` | Customize Studio UI |
| `packaging/fedora/` | RPM spec, build script, desktop file, AppStream metainfo, pointer-only udev rule |

Your custom styles and settings are saved in `~/.config/cat-cursor/styles.json`.

---

Linux/Fedora port of [brocketdesign/cat-cursor](https://github.com/brocketdesign/cat-cursor), inspired by the "Cat cursor" concept by [bitan paul (@bitan_builds)](https://x.com/bitan_builds/status/2136065279038029899).
