# 67 Toolbox v1.0

A single-file little toolbox for old Windows 7 machines. One exe, no installer, double-click and go.

Free and open source, no paid edition. The whole program is one Python file (3.8 + tkinter), so you can just edit it.

## What is inside

| Page | Contents |
| --- | --- |
| Computer Tools | Memory cleanup, junk cleanup; one-click launch of the Win7 patch pack, common runtimes, game restore pack, .NET Framework 4.8 and DirectX 9.0c (installers go into `Packs` yourself) |
| PC Software | Command Prompt, PowerShell, On-Screen Keyboard, Remote Desktop, System Properties, Control Panel, Event Viewer, DxDiag, Registry Editor |
| Cool Effects | 11 of them: Matrix Rain, Disk Scan, 3D ASCII Globe, Star Field, Plasma Cloud, Kaleidoscope, Rotating Cube, Text Particles, Time Tunnel, Static Snow, Game of Life |
| Pranks | 10 of them: Drive Split, Screen Flash, User Split, Fake Windows Update, Fake Disk Check, Fake Antivirus Scan, Fake Lock Screen, Screen Crack, Fake Recycle Bin Wipe, Fake Out of Memory |
| Games | Reads the `Games` folder, add and remove entries in the UI, scrollbar appears when the list grows |
| Web Links | 17 common sites, a confirm box before opening, all site warnings can be muted at once |
| Settings | Credits, appearance (3 themes plus UI/text colour), restore split users, clean fake drives, EULA, About, restore muted warnings; developer options and a hidden mode unlock from here |

Every prank is only an illusion on screen: no file is deleted, no setting is changed, no program is touched. Each one shows a note before it starts, and that note cannot be muted by "do not show again". Press ESC or Enter to leave at any time.

## Requirements

- **Windows 7** (any edition, SP1, 32 or 64 bit). The system version is checked at startup and anything else is refused, because the patches, runtimes and system tools do not apply there.
- Administrator rights: memory cleanup and killing processes need them.
- The exe installs nothing. Running from source needs Python 3.8 with tkinter, no third-party packages.

## How to use

1. Download the archive from Releases, extract it anywhere, keep the exe next to `Packs\` and `Games\`.
2. Double-click the exe, read and accept the EULA to reach the main window.
3. Before using the Computer Tools page, put the patch and runtime installers into `Packs`; buttons look for fixed file names.
4. To add a game, drop the whole game folder into `Games`, then click Add Game on the Games page and pick its exe.

## Folder layout

```
67Toolbox.exe
Packs\        patches and runtimes: patch.exe  runtime.exe  restore.exe  dotnet48.exe  dx9.exe
Games\        your games, one folder each
config.ini    created on first run, stores the theme, game list and muted warnings
```

The installers in `Packs` are large and licensed separately, so the repository does not ship them.

## Build it yourself

```
py -3.8 -m pip install pyinstaller==5.13.2
py -3.8 -m PyInstaller -F -w --uac-admin --name 67Toolbox --clean --noconfirm 67Toolbox-1.0-en.py
```

`--uac-admin` is required: without it the exe cannot get administrator rights and quits with a message at startup.

## Language editions

`67Toolbox-1.0-en.py` is the English edition, line for line the same as the Chinese source, translation only. The Chinese source is `67工具箱-1.0.py`; build it with `--name 67工具箱`.

## Known limits

- Windows 7 only. On an unactivated system without patches, install SP1 and UCRT first or the program will not start.
- A one-file exe unpacks to the temp folder on first launch, so a few seconds of cold start is normal.
- The Fake Windows Update prank plays the prompts and the fake reboot screen for real, but it never touches your update settings.

## Disclaimer

For your own computer only. The pranks are screen illusions, but please do not use them on people who are not comfortable with computers. You are responsible for anything that happens while using this tool.

## License

MIT License
