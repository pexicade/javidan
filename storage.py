import sys
import json
import sqlite3
import logging
from pathlib import Path
from typing import List, Optional
from datetime import datetime

from models import DownloadEntry, DownloadStatus, ChunkInfo

logger = logging.getLogger("download_manager")


class Storage:
    def save_download(self, entry: DownloadEntry) -> None:
        raise NotImplementedError

    def get_all_downloads(self) -> List[DownloadEntry]:
        raise NotImplementedError

    def update_download(self, entry: DownloadEntry) -> None:
        raise NotImplementedError

    def update_progress(
        self, entry_id: int, downloaded_bytes: int, chunks: List[ChunkInfo]
    ) -> None:
        raise NotImplementedError

    def delete_download(self, entry_id: int) -> None:
        raise NotImplementedError


class SQLiteStorage(Storage):
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    dest_folder TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    total_size INTEGER,
                    downloaded_bytes INTEGER DEFAULT 0,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    error_message TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    download_id INTEGER,
                    idx INTEGER,
                    start INTEGER,
                    end INTEGER,
                    downloaded INTEGER,
                    completed INTEGER,
                    FOREIGN KEY(download_id) REFERENCES downloads(id) ON DELETE CASCADE
                )
            """)
            # Add column if upgrading from older version
            try:
                conn.execute("ALTER TABLE downloads ADD COLUMN logs TEXT")
            except sqlite3.OperationalError:
                pass

    def _row_to_entry(self, row) -> DownloadEntry:
        (
            did,
            url,
            folder,
            fname,
            total,
            down,
            status_str,
            created_str,
            err_msg,
            logs_str,
        ) = row
        entry = DownloadEntry(
            id=did,
            url=url,
            dest_folder=folder,
            filename=fname,
            total_size=total,
            downloaded_bytes=down,
            status=DownloadStatus(status_str),
            created_at=datetime.fromisoformat(created_str),
            error_message=err_msg,
            log_entries=logs_str.split("\n") if logs_str else [],
        )
        # ... load chunks ...
        return entry

    def save_download(self, entry: DownloadEntry) -> None:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO downloads (url, dest_folder, filename, total_size, downloaded_bytes, status, created_at, error_message, logs) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.url,
                    entry.dest_folder,
                    entry.filename,
                    entry.total_size,
                    entry.downloaded_bytes,
                    entry.status.value,
                    entry.created_at.isoformat(),
                    entry.error_message,
                    "\n".join(entry.log_entries),
                ),
            )
            if cur.lastrowid is None:
                logger.error("Unexpected Error: cur.lastrowid is None!!")
                sys.exit(1)
                return
            entry.id = cur.lastrowid
            for ch in entry.chunks:
                conn.execute(
                    "INSERT INTO chunks (download_id, idx, start, end, downloaded, completed) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        entry.id,
                        ch.index,
                        ch.start,
                        ch.end,
                        ch.downloaded,
                        1 if ch.completed else 0,
                    ),
                )

    def get_all_downloads(self) -> List[DownloadEntry]:
        entries = []
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("SELECT * FROM downloads ORDER BY created_at DESC")
            rows = cur.fetchall()
            for row in rows:
                (
                    did,
                    url,
                    folder,
                    fname,
                    total,
                    down,
                    status_str,
                    created_str,
                    err_msg,
                    logs_str,  # this is a single string
                ) = row
                chunks = []
                cur2 = conn.execute(
                    "SELECT idx, start, end, downloaded, completed FROM chunks WHERE download_id = ?",
                    (did,),
                )
                for c in cur2:
                    chunks.append(
                        ChunkInfo(
                            index=c[0],
                            start=c[1],
                            end=c[2],
                            downloaded=c[3],
                            completed=bool(c[4]),
                        )
                    )
                entry = DownloadEntry(
                    id=did,
                    url=url,
                    dest_folder=folder,
                    filename=fname,
                    total_size=total,
                    downloaded_bytes=down,
                    status=DownloadStatus(status_str),
                    created_at=datetime.fromisoformat(created_str),
                    chunks=chunks,
                    error_message=err_msg,
                    # FIX: split the string into a list of lines
                    log_entries=logs_str.split("\n") if logs_str else [],
                )
                entries.append(entry)
        return entries

    def update_download(self, entry: DownloadEntry) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE downloads SET total_size=?, downloaded_bytes=?, status=?, error_message=?, logs=? WHERE id=?",
                (
                    entry.total_size,
                    entry.downloaded_bytes,
                    entry.status.value,
                    entry.error_message,
                    "\n".join(entry.log_entries),  # ensure log_entries is list
                    entry.id,
                ),
            )
            # delete and reinsert chunks
            conn.execute("DELETE FROM chunks WHERE download_id = ?", (entry.id,))
            for ch in entry.chunks:
                conn.execute(
                    "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        entry.id,
                        ch.index,
                        ch.start,
                        ch.end,
                        ch.downloaded,
                        1 if ch.completed else 0,
                    ),
                )

    def update_progress(
        self, entry_id: int, downloaded_bytes: int, chunks: List[ChunkInfo]
    ) -> None:
        """Persist in-flight progress without rewriting the whole download record."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE downloads SET downloaded_bytes=? WHERE id=?",
                (downloaded_bytes, entry_id),
            )
            for chunk in chunks:
                conn.execute(
                    "UPDATE chunks SET downloaded=?, completed=? WHERE download_id=? AND idx=?",
                    (
                        chunk.downloaded,
                        1 if chunk.completed else 0,
                        entry_id,
                        chunk.index,
                    ),
                )

    def delete_download(self, entry_id: int) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM downloads WHERE id = ?", (entry_id,))

    def get_download_by_url(self, url: str) -> Optional[DownloadEntry]:
        """Return the most recent download entry for the given URL (any status)."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT * FROM downloads WHERE url = ? ORDER BY created_at DESC LIMIT 1",
                (url,),
            )
            row = cur.fetchone()
            if row:
                return self._row_to_entry(row)
        return None

    def append_log(self, entry_id: int, log_line: str) -> None:
        """Append a log line to the download's logs."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("SELECT * FROM downloads WHERE id=?", (entry_id,))  #
            row = cur.fetchone()
            if row:
                logs = row[9] or ""  # 9 is the index for the logs column
                new_logs = logs + "\n" + log_line if logs else log_line
                conn.execute(
                    "UPDATE downloads SET logs=? WHERE id=?", (new_logs, entry_id)
                )
                return

    def get_logs(self, entry_id: int) -> list[str]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("SELECT logs FROM downloads WHERE id=?", (entry_id,))
            row = cur.fetchone()
            try:
                if row:
                    logs: str = row[0]
                    return logs.split("\n") if logs else []
                return []
            except AttributeError:
                return []


class Settings:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.data = self._load()

    def _load(self) -> dict:
        if self.config_path.exists():
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        return {
            "max_connections": 4,
            "default_download_dir": str(Path.home() / "Downloads"),
            "retry_count": 3,
            "proxy_default_enabled": False,
            "proxy_default_url": None,
            "enable_notifications": True,
        }

    def save(self):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self.save()
