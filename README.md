<p align="center">
	<img src="img/banner.png" alt="AutoKeyPresser 2.0" />
</p>

<p align="center">
	<img alt="Python version" src="https://img.shields.io/badge/python-3.8+-blue" />
	<img alt="Platforms" src="https://img.shields.io/badge/platform-windows%20%7C%20linux%20%7C%20macos-lightgrey" />
	<img alt="License" src="https://img.shields.io/badge/license-MIT-green" />
	<img alt="CI" src="https://github.com/CamjamPNG/autokeypresser/actions/workflows/ci.yml/badge.svg" />
	<img alt="Dependencies" src="https://img.shields.io/badge/dependencies-2-brightgreen" />
</p>

## What is AutoKeyPresser?
AutoKeyPresser is an open-source, easy to use, cross-platform auto presser for
**Windows, Linux and macOS**. It can automatically press any keyboard key or
mouse button from a modern, focused desktop workspace.

![AutoKeyPresser modern desktop interface](img/example.png)
*The v2.0 automation workspace in the Aurora theme.*

[![forthebadge](https://forthebadge.com/images/badges/made-with-python.svg)](https://www.python.org/)

## Main features
 * Modern, responsive interface with a live run-plan summary;
 * Press any keyboard key, with or without modifiers [Ctrl/Shift/Alt/Win];
 * Type a whole line of printable text as one action;
 * Autoclick with a specified amount of time between each press
   [hours/mins/secs/milliseconds];
 * Optional start delay of up to 30 seconds before the first action, with a
   visible countdown you can cancel with Stop or F12;
 * A pause of your own on any sequence step, up to 60 seconds, so a step can wait
   longer than the global interval before the next one runs;
 * Choose mouse button [Left/Right/Middle];
 * Choose press type [Single/Double];
 * Repeat until stopped or repeat a given amount of times;
 * Stop after a set duration, so an until-stopped run ends itself instead of
   pressing all night;
 * Click on the current cursor location or a specified fixed location only;
 * Start / Stop with a custom global hotkey [default F6];
 * Settings are remembered between runs;
 * Checks GitHub Releases for updates and can download the Windows installer;
 * Saves reusable profiles;
 * Runs keyboard and mouse actions as reusable sequences;
 * Gives any saved profile its own global hotkey, so it starts from any app;
 * Hold mode with configurable press duration;
 * Randomized intervals;
 * F12 emergency stop;
 * Global keyboard/mouse macro recording;
 * Shareable proprietary `.akp` macro files.
 * Six built-in themes and shareable proprietary `.akpt` theme files.

### How fast can it press?
With a 1 millisecond interval it can easily reach hundreds of presses per
second, far beyond human speed.\
With a 0 millisecond interval, the focused application may freeze.

## Running

Make sure you have the dependencies installed first:

```
pip install -r requirements.txt
```

Then run the app:

```
python main.py
```

Press **Start** or the global hotkey to begin; press it again to stop.

## Macro Files

Record keyboard and mouse activity from the **Macros (.akp)** panel. Save the
recording as an `.akp` file and share it with other AutoKeyPresser users.
The format includes an AutoKeyPresser signature, version, and checksum, so
foreign or modified files are rejected instead of being treated as macros.

## Theme Files

Choose Aurora, Classic Gray, Midnight, Ocean, Forest, or Sunset from Appearance.
Export a theme as `.akpt` and share it with other AutoKeyPresser users. See
[`THEMING.md`](THEMING.md) for the complete custom-theme format.

## Permissions

| Platform | Notes |
| --- | --- |
| Windows | Works out of the box. |
| Linux | Requires an X11 session (no Wayland input injection). |
| macOS | Grant the app **Accessibility** and **Input Monitoring** permissions in System Settings → Privacy & Security. |

## Downloads

Every release ships both a **portable** and an **installer** version for each
platform:

| Platform | Portable | Installer |
| --- | --- | --- |
| Windows | `AutoKeyPresser-Portable.zip` (extract & run) | `AutoKeyPresser-Setup.exe` (Inno Setup) |
| Linux | `AutoKeyPresser-Portable-linux.tar.gz` | `AutoKeyPresser-Linux.deb` / `AutoKeyPresser-Linux.AppImage` |
| macOS | `AutoKeyPresser-Portable-macos.zip` (.app) | `AutoKeyPresser-macOS.dmg` |

## Building

After cloning the repository, install PyInstaller and run the build script
for your platform. The artifacts will be placed in **./dist/**.

```
pip install pyinstaller
build.bat           # Windows: portable exe + portable zip + Inno Setup installer
./build_linux.sh    # Linux:   portable tarball + .deb + AppImage (if tooling present)
./build_macos.sh    # macOS:   .app + portable zip + .dmg
```

- The **Windows installer** requires [Inno Setup 6](https://jrsoftware.org/isinfo.php)
  (`winget install -e --id JRSoftware.InnoSetup`).
- The **Linux .deb** needs `dpkg-deb`; the **AppImage** needs `appimagetool`.
- The **macOS .dmg** needs `hdiutil` (bundled with macOS).

## Package Managers

Submission-ready manifests are in `packaging/` for winget, Chocolatey, Scoop,
Homebrew, and the AUR. Replace the documented SHA-256 placeholders after a
release build, then submit each manifest to its package repository.


## Safety
A 0 ms interval produces a very fast stream of presses. Use the **Stop**
button or the global hotkey to halt immediately. Use responsibly and only on
content you own or are authorized to automate.

## Contributing
All contributions are welcome.
1. Fork the repository.
2. Create a feature branch.
3. Open a pull request.

## License
This project is licensed under the MIT License.

Dependencies are licensed by their own.
