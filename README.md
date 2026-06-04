# OpenFetch

An interactive, local-first terminal user interface (TUI) and CLI tool to search, preview, and download numerical weather prediction (NWP) model datasets without memorizing URLs, storage bucket paths, or source documentation.

> **Less typing. Less path memorization. More interactive navigation.**

OpenFetch is built with a developer-first philosophy, feeling like `k9s` or `lazygit`, but focused on NOAA and global weather model data.

---

## Features

- **Interactive Terminal UI (TUI)**: A responsive, three-panel dashboard built with **Textual** to select connectors, dynamically build parameters, select plot products, preview requests, and trigger async downloads.
- **Direct CLI Mode**: Fully featured command-line interface utilizing **Typer** for scripting and quick fetches.
- **Region-Aware Model Domains**: Weather models expose valid region/domain presets, letting users fetch full native grids or focused plot regions such as CONUS, Europe, Western Pacific, and the Philippines.
- **Dynamic NPM Wrapper**: Support for Node environments, enabling installation and execution globally or locally via `npm`.
- **Local-First Caching**: Standard SQLite database metadata index and directory tracker under `~/.openfetch/` supporting TTL (Time-to-Live) expiration checks.
- **Local HTTP API Server**: A FastAPI daemon that programmatically exposes the connector engine for integrations.
- **Intelligent Connectors**: Weather model connectors for 11 regional and global models (including HRRR, GFS, GEFS, RAP, NAM, NBM, GDPS, HREF, ICON, RRFS, and ECMWF).
- **GRIB Slice Filtering**: Leverages NOAA NOMADS GRIB subset filters to download targeted parameter slices (e.g. CAPE, wind components, temperature layers) instead of massive whole files.

---

## Installation

Ensure you have Python 3.9+ installed on your machine.

### Option A: Via Python / Poetry (Recommended for development)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/ShianMike/OpenFetch.git
   cd OpenFetch
   ```

2. **Install dependencies:**
   ```bash
   # Using Poetry
   poetry install

   # Using pip (in a virtualenv)
   pip install -e .
   ```

### Option B: Via NodeJS / NPM (Recommended for global CLI usage)

If you prefer using npm, install the CLI package globally:
```bash
npm install -g openfetch-cli
```
This automatically registers the `openfetch` command on your terminal PATH.

For local development from a cloned checkout, you can link the binary globally:
```bash
npm link
```

---

## Quick Start

### Running the TUI App

To launch the interactive terminal UI, simply run:
```bash
openfetch
```

### Running CLI Fetch Commands

To run a direct CLI fetch command from any directory:
```bash
# Fetch latest NOAA HRRR Surface CAPE model slice
openfetch fetch hrrr sbcape

# Fetch NOAA GFS 10m wind model slice
openfetch fetch gfs sfc_mslp_wind --date 20260601 --cycle 12 --fhr 6

# Fetch a GFS plot ingredient subset for the Philippines region
openfetch fetch gfs sfc_tmp_2m --date 20260601 --cycle 12 --fhr 6 --region philippines

# Fetch ECMWF temperature fields
openfetch fetch ecmwf sfc_tmp_2m --date 20260601 --cycle 12 --fhr 3
```

### Running the API Server

To run the local FastAPI API daemon:
```bash
openfetch serve
```
Open your browser at `http://127.0.0.1:8000/docs` to see the interactive Swagger API documentation.

### Managing local Cache

```bash
# List cached items and sizes
openfetch cache list

# Clear all cached files
openfetch cache clear
```

---

## Supported Weather Model Connectors

OpenFetch supports 11 weather prediction models:

| Category | Connector Name | Aliases | Status | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Weather / Models** | NOAA HRRR | `hrrr`, `noaa-hrrr` | **Working** | High-Resolution Rapid Refresh (goes up to 48h for 00/06/12/18z, 18h otherwise) |
| **Weather / Models** | NOAA GFS | `gfs`, `noaa-gfs` | **Working** | Global Forecast System model grid extracts |
| **Weather / Models** | NOAA GEFS | `gefs`, `noaa-gefs` | Stub | Global Ensemble Forecast System probabilistic runs |
| **Weather / Models** | NOAA RAP | `rap`, `noaa-rap` | Stub | Rapid Refresh regional model grids |
| **Weather / Models** | NOAA NAM | `nam`, `noaa-nam` | Stub | North American Mesoscale regional weather grids |
| **Weather / Models** | NOAA NBM | `nbm`, `noaa-nbm` | Stub | National Blend of Models multi-model blends |
| **Weather / Models** | GDPS (CMC) | `gdps`, `cmc-gdps` | Stub | Canadian Global Deterministic Prediction System |
| **Weather / Models** | NOAA HREF | `href`, `noaa-href` | Stub | High-Resolution Ensemble Forecast severe hazard grids |
| **Weather / Models** | DWD ICON | `icon`, `dwd-icon` | Stub | German Weather Service ICON global grids |
| **Weather / Models** | NOAA RRFS | `rrfs`, `noaa-rrfs` | Stub | Next-generation Rapid Refresh Forecast System |
| **Weather / Models** | ECMWF | `ecmwf`, `euro` | Stub | European Centre Open Data Oper subset grids |

---

## Keyboard Shortcuts in TUI

- `/` : Focus search input to filter connectors.
- `f` : Download/fetch active connector dataset.
- `c` : Switch to Cache Explorer tab.
- `s` : Switch to Settings tab.
- `h` : Switch to Help guide.
- `q` : Quit OpenFetch.
- `Tab` / `Shift+Tab` : Navigate focus between widgets.
- `Enter` : Select list item or click buttons.
- `Esc` : Unfocus input or go back.

---

## Caching System

OpenFetch runs completely locally. Download metadata is stored in a SQLite database at `~/.openfetch/openfetch.db`, and raw downloaded files are cached inside `~/.openfetch/cache/`.
- Dynamic cache checks occur before executing downloads.
- Expiration is managed programmatically via Time-To-Live (TTL) timestamps inside the metadata records (default 1 hour for standard weather model runs).

---

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
