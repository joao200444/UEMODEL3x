<div align="center">

# UEModel3x

**A desktop explorer for Unreal Engine and Unity game files: browse, preview and export models, textures and animations.**

![License](https://img.shields.io/badge/license-AGPL--3.0-16b195?style=for-the-badge)
![Python](https://img.shields.io/badge/python-3.10%2B-121212?style=for-the-badge&logo=python&logoColor=16b195)
![Platform](https://img.shields.io/badge/platform-Windows-121212?style=for-the-badge&logo=windows&logoColor=16b195)
![Engines](https://img.shields.io/badge/engines-Unreal%20%7C%20Unity-121212?style=for-the-badge)

</div>

---

## What it is

UEModel3x opens the packaged data of a game, lets you browse it like a file explorer, preview assets in a built-in 3D viewer and export them to common formats. The interface runs in a native window (pywebview) with a dark UI.

## Features

| Area | What you get |
| --- | --- |
| Unreal containers | Reads `.pak` and IoStore (`.utoc` / `.ucas`) archives |
| Encryption and compression | AES keys per container, Oodle and Zstd support |
| Unity | Reads asset bundles and serialized files through UnityPy |
| Explorer | Folder tree, file search by extension, quick preview |
| Assets | Static and skeletal meshes, textures, materials, animations, blueprints |
| 3D viewer | Orbit view of meshes with screenshot capture |
| Export | FBX (binary), images and raw files, single files or whole folders |
| Jobs | Mounting and exporting run in the background with progress and a log |

## Installation

**Requirements**

- Windows
- Python 3.10 or newer

**Steps**

```powershell
git clone https://github.com/joao200444/UEMODEL3x.git
cd UEMODEL3x
pip install -r requirements.txt
python main.py
```

You can also double-click `iniciar.cmd`.

## Usage

1. Open **Settings** and choose the game folder, or use the scan option on the dashboard.
2. Add the AES key in **Keys** if the game is encrypted.
3. Mount the detected containers.
4. Browse in **Explorer** or find files in **Search**.
5. Select an asset to preview it, then export it.

Exports are saved to the `data/exports` folder unless you change the export path in Settings.

## Command line

| Option | Purpose |
| --- | --- |
| `--debug` | Opens the window with developer tools enabled |
| `--selftest` | Checks that the core loads and exits |

## Project structure

| Path | Purpose |
| --- | --- |
| `main.py` | Entry point and window setup |
| `uemodel/app` | API exposed to the interface and the core container |
| `uemodel/core` | Settings, background jobs and events |
| `uemodel/ue` | Unreal readers: pak, IoStore, packages, meshes, textures, animation, FBX |
| `uemodel/unity` | Unity bundle loading, scenes, textures and views |
| `uemodel/ui` | HTML, CSS and JavaScript of the interface |

## Dependencies

| Package | Use |
| --- | --- |
| `pywebview` | Native window for the interface |
| `cryptography` | AES decryption of containers |
| `pillow` | Image conversion |
| `pyzstd` | Zstd decompression |

## Legal notice

Use this tool only on game files you own or have permission to access. Game content belongs to its respective owners. This project is not affiliated with Epic Games or Unity Technologies, and does not include any game data or encryption keys.

## License

Distributed under the **AGPL-3.0** license. See the `LICENSE` file.
