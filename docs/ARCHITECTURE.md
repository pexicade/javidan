# Architecture

Javidan is a terminal application built with [Textual](https://textual.textualize.io/). It uses an asynchronous download engine backed by [httpx](https://www.python-httpx.org/), with download state and chunk progress persisted in SQLite.

## Module layout

| Module | Responsibility |
| --- | --- |
| `main.py` | Entry point; configures logging and starts the app. |
| `app.py` | Builds shared services, registers screens, and checks the Windows system proxy on startup. |
| `manager.py` | Orchestrates downloads, chunk scheduling, pause/resume, and the sequential bulk queue. |
| `downloader.py` | Downloads a single byte range with retries and streams progress back to the manager. |
| `storage.py` | SQLite repository for downloads/chunks and the JSON-backed settings store. |
| `models.py` | `DownloadEntry`, `ChunkInfo`, and `DownloadStatus` definitions. |
| `download_helpers.py` | URL validation, filename derivation, extension handling, and bulk URL parsing. |
| `proxy_utils.py` | Reads the Windows system proxy and normalizes proxy URLs. |
| `screens/` | Textual screens, modal dialogs, and the shared download preparation flow. |
| `logger_config.py` | Rotating file logging under the user's data directory. |

## Download lifecycle

1. **Prepare the entry.** The add or bulk screen derives a filename from the URL, checks for a previous completed download, resolves filename collisions, and saves a `PENDING` entry.
2. **Resolve the size.** If the size is unknown, the manager sends a `HEAD` request and requires a `Content-Length` response.
3. **Create chunks.** The file is divided into `max_connections` roughly equal byte ranges. Each range is stored as a `ChunkInfo` record with an inclusive start and end offset.
4. **Download concurrently.** The manager starts one coroutine per chunk and limits active transfers with an `asyncio.Semaphore`. Each chunk is written to `<destination>/.dm_<id>/chunk_<n>.part`.
5. **Stream progress.** The downloader reads the response in 8 KB blocks, checks the pause gate between reads, and emits throttled progress callbacks. The manager updates the UI and writes in-flight progress to SQLite at most once per second.
6. **Retry failures.** Failed range requests are retried with exponential backoff. A chunk that exhausts its retries fails the whole download.
7. **Finalize.** When every chunk succeeds, parts are concatenated in index order into the final file, the temporary directory is removed, and the entry is marked `COMPLETED`.
8. **Record the outcome.** Status changes, errors, and per-download log lines are persisted. Optional Windows toast notifications report completion or failure.

## Pause and resume

- Each active download owns an `asyncio.Event` used as a pause gate. Pausing clears the event; resuming sets it.
- Pausing persists current chunk progress, then marks the entry `PAUSED`.
- Resuming a paused entry sets the gate again and re-registers the progress callback.
- Resuming a failed or pending entry validates each `.part` file against the stored chunk size. Missing or mismatched parts are removed and downloaded again.
- Chunk ranges are retained in SQLite, so a resume does not recalculate the original split.

## Persistence

The application stores its data under `%USERPROFILE%\.download_manager\`:

| File | Contents |
| --- | --- |
| `history.db` | `downloads` and `chunks` tables. |
| `settings.json` | Download, proxy, and notification preferences. |
| `logs/download_manager.log` | Rotating application log. |

The `downloads` table holds URL, destination, filename, total size, downloaded bytes, status, timestamps, error traceback, and log text. The `chunks` table holds the byte range, downloaded bytes, and completion flag for each chunk.

## UI flow

- `MainScreen` displays downloads in a `DataTable` and handles keyboard actions for add, bulk add, pause, resume, details, delete, settings, and quit.
- `AddDownloadScreen` collects a URL, destination, optional filename, and optional proxy. It delegates duplicate and collision handling to `DownloadEntryFlow`.
- `BulkDownloadScreen` accepts one URL per line, filters duplicates and invalid lines, prepares each entry, and then runs them sequentially through `run_sequential_queue()`.
- `SettingsScreen` edits connection count, retry count, destination folder, default proxy, and notification preferences.
- `DetailScreen` shows metadata, errors, and stored logs for a download.

## Concurrency model

The Textual event loop runs the UI and download tasks in the same asyncio process. Per-download chunk concurrency is bounded by `max_connections`; bulk downloads are intentionally sequential (one download at a time) to keep bandwidth use predictable. Database operations are dispatched with `asyncio.to_thread()` to avoid blocking the UI.

## Design constraints

- HTTP and HTTPS only.
- Servers must provide `Content-Length` and support HTTP range requests.
- Pausing is cooperative: an active chunk stops at the next read rather than aborting the HTTP connection immediately.
- System proxy discovery and toast notifications are Windows-specific.
- There is no checksum verification; integrity is currently limited to expected file size and chunk bookkeeping.
