%global debug_package %{nil}

Name:           cat-cursor
Version:        1.3.0
Release:        6%{?dist}
Summary:        Animated 3D character that chases your mouse pointer

License:        MIT
URL:            https://github.com/Avalonwavesoftware/cat-cursor
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  python3
BuildRequires:  python3-pyside6
BuildRequires:  desktop-file-utils

Requires:       python3 >= 3.10
Requires:       python3-pyside6
Requires:       python3-evdev
Requires:       qt6-qtwayland
Requires:       qt6-qtmultimedia
Requires:       layer-shell-qt
Recommends:     pulseaudio-utils
Recommends:     wireplumber

%description
Cat Cursor puts a lively 3D-rigged animated character (cat, fox, bunny, bear,
puppy, emoji/picture, or one of 6 superheroes with elemental powers) on your
Fedora desktop to follow and react to your mouse pointer.

Supports KDE Plasma Wayland (via LayerShellQt overlay + KWin pointer bridge),
Hyprland Wayland, optional evdev pointer events, and X11, along with sound
effects, a throwable ball of yarn, and a full Customize Studio window.

%prep
%autosetup

%build
# Compile native C99 SDF character/spark shader + Wayland ext_idle_notifier_v1 library
gcc %{optflags} -O3 -fopenmp -shared -fPIC linux/catcursor/_shader.c linux/catcursor/_wlidle.c -lm -ldl -lpthread -o linux/catcursor/_catshader.so

# Generate crisp hicolor PNG icons directly from Cat Cursor's renderer
mkdir -p build-icons
for sz in 48 128 256 512; do
    QT_QPA_PLATFORM=offscreen PYTHONPATH=linux /usr/bin/python3 -m catcursor.app --icon ${sz} build-icons/cat-cursor-${sz}.png
done

%install
# Python application package & native shader library
install -d %{buildroot}%{_datadir}/%{name}/catcursor
install -p -m 0644 linux/catcursor/*.py %{buildroot}%{_datadir}/%{name}/catcursor/
install -d %{buildroot}%{_libdir}/%{name}
install -p -m 0755 linux/catcursor/_catshader.so %{buildroot}%{_libdir}/%{name}/_catshader.so

# Sound assets
install -d %{buildroot}%{_datadir}/%{name}/Sounds
install -p -m 0644 Sounds/*.wav %{buildroot}%{_datadir}/%{name}/Sounds/

# Executable launcher
install -d %{buildroot}%{_bindir}
install -p -m 0755 linux/cat-cursor %{buildroot}%{_bindir}/%{name}

# Desktop entry & AppStream metainfo
install -d %{buildroot}%{_datadir}/applications
desktop-file-install --dir=%{buildroot}%{_datadir}/applications packaging/fedora/cat-cursor.desktop

install -d %{buildroot}%{_datadir}/metainfo
install -p -m 0644 packaging/fedora/cat-cursor.metainfo.xml %{buildroot}%{_datadir}/metainfo/cat-cursor.metainfo.xml

# Pointer-only udev rule (enables clicks, right-clicks, drag & scroll on Wayland without keyboard access)
install -d %{buildroot}%{_udevrulesdir}
install -p -m 0644 packaging/fedora/72-cat-cursor-pointer.rules %{buildroot}%{_udevrulesdir}/72-cat-cursor-pointer.rules

# Application icons
for sz in 48 128 256 512; do
    install -d %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps
    install -p -m 0644 build-icons/cat-cursor-${sz}.png %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps/cat-cursor.png
done

%post
udevadm control --reload-rules >/dev/null 2>&1 || true
udevadm trigger --subsystem-match=input --action=change >/dev/null 2>&1 || true

%postun
udevadm control --reload-rules >/dev/null 2>&1 || true
udevadm trigger --subsystem-match=input --action=change >/dev/null 2>&1 || true

%check
QT_QPA_PLATFORM=offscreen PYTHONPATH=linux /usr/bin/python3 -m catcursor.app --logictest
desktop-file-validate %{buildroot}%{_datadir}/applications/cat-cursor.desktop

%files
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_libdir}/%{name}/
%{_datadir}/applications/cat-cursor.desktop
%{_datadir}/metainfo/cat-cursor.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/cat-cursor.png
%{_udevrulesdir}/72-cat-cursor-pointer.rules

%changelog
* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-6
- Install generated cursor themes into ~/.icons as well as ~/.local/share/icons so plasma-apply-cursortheme and libXcursor discover and apply them immediately on Fedora 44
- Also emit org.kde.KGlobalSettings notifyChange(CursorChanged) so KWin reloads updated SVG cursors immediately
- Implement native Wayland ext_idle_notifier_v1 typing detection ("Step aside while I type") with zero keyboard device access

* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-5
- Generate KDE Plasma 6 native SVG cursors (cursors_scalable/) alongside XCursor binaries so "Hide the normal arrow" overrides Breeze's scalable arrow cleanly
- Run cursor theme changes asynchronously off the 60fps animation loop (zero FPS drop when toggling)

* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-4
- Multi-monitor Wayland (LayerShellQt per-QScreen) and X11 support with continuous cross-monitor tracking
- 4-5x faster C99 SDF shader via per-frame cone precomputation + dirty-rect overlay updates (fixes low FPS while Studio is open)
- Fix Studio scrollbars (no-wheel sliders/combos, preserve scroll position, in-place edits without widget teardown, horizontal wheel on Styles gallery)
- Implement "Step aside while I type", built-in Emoji picker dialog, live text editing, and KDE global toggle shortcut (Ctrl+Alt+Shift+C)

* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-3
- Add native Wayland "Hide the normal arrow" and "Show a dot where you click" via inherited XCursor themes (cat-cursor-dot / cat-cursor-blank)
- Add crash-safe --guard watchdog and --restore-cursor recovery command

* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-2
- Ship pointer-only udev rule (72-cat-cursor-pointer.rules) for out-of-the-box Wayland click, right-click, drag, and scroll reactions (excluding keyboards)
- Add REL_WHEEL_HI_RES / free-spin wheel support and mouse hotplug rescanning
- Add app-launch ("Loading" spinner) detection via systemd user DBus + KWin windowAdded
- Add popup menu shrink detection via KWin popupWindow signals

* Fri Dec 25 2026 Sean Muilenburg <InsanityGamer@users.noreply.github.com> - 1.3.0-1
- Initial Fedora Linux port and RPM package for Cat Cursor 1.3.0
- Native C99 SDF character and superhero spark renderer
- KDE Plasma Wayland (LayerShellQt + KWin DBus bridge), evdev, and X11 support
- Full Customize Studio, 18 built-in characters (including 6 superheroes), and sound effects
