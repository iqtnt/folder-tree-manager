A simple, zero-dependency Python tool that opens and manages folders and files as an interactive tree with notes and an on-demand text editor.


### The shape of the tree

`CYD_OS/`

`├── platformio.ini                Build and upload config`

`├── include/`

`│   └── config.h                  Display and pin settings`

`└── src/`

`    ├── main.cpp                  Main entry point`

`    └── modules/`

`        └── wifi/`

`            └── scanner.h         Wi-Fi scanner module`

## Installation:
```bash
git clone https://github.com/iqtnt/folder-tree-manager.git
cd folder-tree-manager
```
## Use:
```bash
python3 folder_tree_manager.py "/path/to/folder"
```
Then open http://127.0.0.1:8765 in your browser
