from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
from datetime import datetime


class DownloadStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ChunkInfo:
    index: int
    start: int
    end: int  # inclusive, -1 means end of file
    downloaded: int = 0
    completed: bool = False

    def length(self) -> int:
        return (self.end - self.start + 1) if self.end != -1 else 0


@dataclass
class DownloadEntry:
    id: int = 0
    url: str = ""
    dest_folder: str = ""
    filename: str = ""
    total_size: int = 0
    downloaded_bytes: int = 0
    status: DownloadStatus = DownloadStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    chunks: List[ChunkInfo] = field(default_factory=list)
    error_message: Optional[str] = None
    log_entries: List[str] = field(default_factory=list)
