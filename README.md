<div align="center">

# Javidan

**A fast, resumable, multi-connection download manager for your terminal.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Textual](https://img.shields.io/badge/TUI-Textual-6C5CE7)](https://textual.textualize.io/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?logo=windows&logoColor=white)](#requirements)

</div>

Javidan is a keyboard-driven download manager that runs entirely in the terminal. It splits files into byte ranges, downloads the ranges in parallel, and tracks every chunk in SQLite so downloads can be paused and resumed without starting over.

Built with [Textual](https://textual.textualize.io/) for the interface and [httpx](https://www.python-httpx.org/) for the transfer engine.

## Features

- **Multi-connection downloads** — Split a file into byte ranges and download several chunks at once (configurable from 1 to 16 connections).
- **Pause and resume** — Chunk progress is persisted to SQLite, so paused downloads can be resumed later, including after restarting the app.
- **Bulk queue** — Paste a list of URLs, validate and de-duplicate them, then download the queue one file at a time.
- **Live progress table** — Watch status, progress, size, and URL for every download in a single view.
- **Proxy support** — Detect the Windows system proxy, configure a default proxy, or set a one-off proxy per download.
- **Safe file handling** — Infer filenames from URLs, resolve name collisions, and prompt when a URL has already been downloaded.
- **Desktop notifications** — Optional Windows toast notifications when a download completes or fails.
- **Persistent history** — Download metadata, chunk state, and per-download logs are stored in a local SQLite database.

## Requirements

- **Windows 10 or 11** — System proxy discovery and toast notifications use Windows APIs.
- **Python 3.10+**
- A server that supports `Content-Length` and HTTP range requests (`Range: bytes=...`).

## Installation

```powershell
git clone https://github.com/pexicade/javidan.git
cd javidan
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Usage

Start the app:

```powershell
.venv\Scripts\python main.py
```

Use the keyboard to manage downloads:

| Key | Action |
| --- | --- |
| `a` | Add a download |
| `b` | Bulk download (one URL per line) |
| `p` | Pause the selected download |
| `r` | Resume the selected download (choose a proxy) |
| `R` | Resume the most recent failed or pending download |
| `l` | Show download details and logs |
| `d` / `Delete` | Delete the selected entry |
| `s` | Open settings |
| `q` | Quit |

### Adding a download

Press `a` and enter a URL. The destination folder defaults to `~/Downloads`; a filename is inferred from the URL when left blank. You can also paste a proxy URL or use **Detect System Proxy**.

If the URL was already downloaded, Javidan offers to open the existing file, replace it, or download it again as a new file. If the target filename already exists, you can rename it, auto-rename it with a number suffix, replace it, or cancel.

### Bulk downloads

Press `b`, paste one URL per line, and choose a destination folder. Invalid URLs are reported before the queue starts, and duplicate URLs are skipped. Bulk downloads run sequentially to keep bandwidth predictable.

## Configuration

Settings are available from the in-app settings screen (`s`) and stored at `%USERPROFILE%\.download_manager\settings.json`.

| Setting | Default | Description |
| --- | --- | --- |
| `max_connections` | `4` | Number of parallel chunks per download (1–16). |
| `default_download_dir` | `~/Downloads` | Default destination folder. |
| `retry_count` | `3` | Attempts per chunk before the download fails (1–10). |
| `proxy_default_enabled` | `false` | Apply a default proxy to every download. |
| `proxy_default_url` | `null` | Default proxy URL. |
| `enable_notifications` | `true` | Show Windows toast notifications. |

Proxy priority is: **per-download proxy → session proxy → default proxy → no proxy**.

### Local files

| Path | Contents |
| --- | --- |
| `%USERPROFILE%\.download_manager\settings.json` | User settings |
| `%USERPROFILE%\.download_manager\history.db` | Download history and chunk state |
| `%USERPROFILE%\.download_manager\logs\download_manager.log` | Application log (rotated at 5 MB) |
| `<destination>\.dm_<id>\chunk_<n>.part` | Temporary chunks for an active download |

Temporary chunk folders are removed after a successful download.

## How it works

1. If the file size is unknown, Javidan sends a `HEAD` request and reads `Content-Length`.
2. The file is divided into equal byte ranges based on `max_connections`.
3. Each range is downloaded with an HTTP `Range` request. Failed chunks are retried with exponential backoff.
4. Progress is streamed to the UI and persisted to SQLite at most once per second.
5. Once every chunk succeeds, the parts are concatenated in order and the temporary folder is deleted.
6. When resuming a failed or pending download, stored chunk sizes are validated against the `.part` files. Mismatched chunks are downloaded again.

## Project structure

| Path | Purpose |
| --- | --- |
| `main.py` | Application entry point |
| `app.py` | Textual app setup and service wiring |
| `manager.py` | Download orchestration, pause/resume, and sequential queue |
| `downloader.py` | HTTP range/chunk downloader with retries |
| `storage.py` | SQLite persistence and JSON settings |
| `models.py` | Download and chunk data models |
| `proxy_utils.py` | Windows proxy discovery and normalization |
| `screens/` | TUI screens, dialogs, and shared download flow |
| `docs/` | Architecture and technical notes |

## Limitations

- HTTP and HTTPS downloads only; there is no FTP or torrent support.
- Servers must expose `Content-Length` and support range requests. Downloads from servers without range support will fail.
- Pause is cooperative: active chunks stop at the next read rather than aborting the connection immediately.
- There is no checksum or post-download integrity verification yet.
- The current UI targets Windows; system proxy detection and native notifications are not portable.

## Roadmap

- [ ] Hard pause and cancel that abort in-flight HTTP reads
- [ ] Queue with configurable concurrent downloads
- [ ] Post-download size checks and optional checksum verification
- [ ] Automated tests for storage, chunk ranges, and resume validation
- [ ] Sorting, filtering, speed, and ETA in the download table

## Contributing

Contributions and bug reports are welcome. For larger changes, open an issue first so the approach can be discussed. Keep pull requests focused, and update the relevant docs when behavior or setup changes.

## Acknowledgements

- [Textual](https://textual.textualize.io/) — terminal user interface
- [httpx](https://www.python-httpx.org/) — async HTTP client
- [aiofiles](https://github.com/Tinche/aiofiles) — asynchronous file I/O
- [winotify](https://github.com/versa-syahptr/winotify) — Windows notifications

## License

No license has been specified for this project yet. Please contact the repository owner before reusing the code.
