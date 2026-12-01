# Windows IT Support & Diagnostics Desktop Application

A PySide6 desktop application that helps IT helpdesk staff inspect, monitor, diagnose, and maintain Windows 10/11 computers through a graphical interface, without requiring manual PowerShell terminal use.

## Demo

![Windows IT Support & Diagnostics user interface](ui_demo.png)

## Tech Stack

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/PySide6-Qt%20for%20Python-41CD52?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![PowerShell](https://img.shields.io/badge/PowerShell-Windows-5391FE?logo=powershell&logoColor=white)](https://learn.microsoft.com/powershell/)
[![WMI%2FCIM](https://img.shields.io/badge/WMI%2FCIM-Windows%20Management-0078D4?logo=windows&logoColor=white)](https://learn.microsoft.com/windows/win32/wmisdk/)
[![psutil](https://img.shields.io/badge/psutil-System%20Monitoring-4B8BBE)](https://psutil.readthedocs.io/)
[![pywin32](https://img.shields.io/badge/pywin32-Windows%20API-0078D4?logo=windows&logoColor=white)](https://github.com/mhammond/pywin32)
[![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![pyqtgraph](https://img.shields.io/badge/pyqtgraph-Data%20Visualization-6A5ACD)](https://www.pyqtgraph.org/)
[![PyInstaller](https://img.shields.io/badge/PyInstaller-Packaging-FFD43B?logo=python&logoColor=black)](https://pyinstaller.org/)

## Resume Description

**Windows IT Support & Diagnostics Desktop Application** — Developed a Windows desktop application for IT support and system diagnostics, featuring hardware/software inventory, real-time performance monitoring, network troubleshooting, Windows security inspection, event log analysis, guided maintenance tools, and automated diagnostic reporting.

*Tech: Python, PySide6, PowerShell, WMI/CIM, psutil, pywin32, SQLite, pyqtgraph, PyInstaller.*

## Project Structure

```text
.
├── app/
│   ├── core/             # Settings, models, permissions, logging, metrics, and task management
│   ├── database/         # SQLite storage for diagnostic history and snapshots
│   ├── diagnostics/      # Data collection and diagnostic logic for each module
│   ├── reports/          # HTML, JSON, and CSV report generation
│   ├── ui/               # PySide6 main window, themes, widgets, and dialogs
│   │   └── pages/        # Dashboard, Network, Security, Reports, and other pages
│   ├── windows/          # Windows integrations: WMI, PowerShell, Registry, Event Log, and Services
│   └── main.py           # Application entry point
├── data/
│   ├── theme/            # SVG theme assets
│   ├── settings.json     # Default/sample settings
│   ├── diagnostics.db    # SQLite database created at runtime
│   └── logs/             # Application logs
├── reports/              # Reports generated when running from source
├── tests/                # Unit tests
├── ui_demo.png           # Application screenshot
├── requirements.txt      # Runtime dependencies
├── requirements-dev.txt  # Development and packaging dependencies
├── run.bat               # Creates a virtual environment if needed and runs the app
├── build.bat             # Packages the application with PyInstaller
└── README.md             # Project documentation
```

UI pages are located in `app/ui/pages/`, with corresponding data collection and processing logic in `app/diagnostics/`. Windows-specific APIs and tools are accessed through `app/windows/`.

## Features (12 Modules)

| # | Module | Key Features |
|---|--------|--------------|
| 1 | Overview Dashboard | Computer and Windows details, uptime, real-time CPU/RAM/disk metrics and charts, network status, errors in the last 24 hours, latest diagnostic results, and quick actions |
| 2 | System Information | Computer/user, Windows edition/version/build, CPU, per-slot RAM, motherboard, BIOS, GPU, disks, serial number, and boot time |
| 3 | Performance Monitoring | CPU/RAM/disk I/O/network charts, GPU 3D engine, searchable and sortable process list, unusual process detection, configurable thresholds, and process termination |
| 4 | Network Diagnostics | Adapter, MAC, IPv4/IPv6, subnet, gateway, DNS, DHCP, Wi-Fi, proxy, and routing table; ping, DNS lookup, TCP port, traceroute, gateway/internet tests, and a six-step Pass/Warning/Failed diagnostic workflow |
| 5 | Storage & Disk Health | Logical/physical disks, capacity, volume health, SMART reliability counters, large file/folder analysis, and temporary file cleanup |
| 6 | Security Status | Defender and third-party antivirus via Security Center, Firewall, Secure Boot, TPM, BitLocker, UAC, and Remote Desktop |
| 7 | Windows Health | Windows version and support lifecycle, Windows Update, pending restart, application crashes/hangs, BSOD/BugCheck, Kernel-Power, crash dumps, and available updates |
| 8 | Services & Startup | Filterable service list, dependencies, start/stop/restart with administrator privileges and confirmation, stopped critical services, startup apps, scheduled tasks, and publishers |
| 9 | Event Log Explorer | Filter by log, severity, time, Event ID, source, and content; group similar events, show remediation suggestions, and pin events to reports |
| 10 | Hardware & Software Inventory | Hardware and installed software (64/32-bit and per-user Registry entries), CSV/JSON export, historical snapshots, and change comparison |
| 11 | Maintenance Toolbox | Flush DNS, open Windows tools, SFC `/verifyonly` and `/scannow`, DISM Check/Scan/RestoreHealth, temporary file cleanup, and rechecks; each action shows its **description, required permissions, impact**, and a confirmation dialog |
| 12 | Reports & History | Quick System Check, Full System Diagnostics, SQLite history, Pass/Warning/Failed/Unknown results with evidence and recommendations, HTML/JSON/CSV export, scan comparison, and search |

The interface includes a sidebar, a top bar with administrator status/background tasks/notifications/theme controls, a notification area, a status bar, and **Light/Dark Mode**. Background tasks use `QThreadPool` to keep the UI responsive and provide progress indicators and a **Cancel** button.

## Installation & Run

Requirements: Windows 10/11 and Python 3.10+ (64-bit recommended).

```bat
cd windows-it-support
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

Alternatively, double-click `run.bat`. It creates a virtual environment on the first run.

**Administrator privileges:** The application can run without elevation. Some features require administrator privileges, including SMART, detailed TPM/BitLocker information, SFC/DISM, service control, and Security log access. Click **Run as Administrator** in the title bar to restart through UAC.

## Build the Executable

```bat
build.bat
```

The output is `dist\WinITSupport\WinITSupport.exe`. Packaged builds store SQLite data, logs, settings, and reports under `%LOCALAPPDATA%\WinITSupport`. When running from source, data is stored in `data/` and `reports/`.

## Tests

```bat
pip install -r requirements-dev.txt
python -m pytest -q
```

Unit tests (ping parsing, status logic, SQLite, report export, comparisons, software diffs, and storage analysis) can also run outside Windows. Windows integrations (PowerShell/WMI/Registry) require manual testing on Windows 10/11.

## Configuration

`data/settings.json` is created automatically. Settings include CPU/RAM/disk and process thresholds, uptime/update warning periods, ping targets, DNS test hosts, internal server/port, theme, and refresh interval.
