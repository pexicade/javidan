# downloader.py
import asyncio
import logging
import httpx
import time
import aiofiles

logger = logging.getLogger("download_manager")


class ChunkDownloader:
    def __init__(self, client: httpx.AsyncClient, retries: int = 3):
        self.client = client
        self.retries = retries

    async def download_chunk(
        self,
        url: str,
        start: int,
        end: int,
        dest_path: str,
        chunk_index: int,
        progress_callback=None,
        wait_if_paused=None,
    ) -> bool:
        """Download a byte range, write to a temporary file, return success."""
        headers = {"Range": f"bytes={start}-{end if end != -1 else ''}"}
        temp_path = f"{dest_path}"

        # Throttle progress updates (at most every 0.2 seconds)
        last_update = 0
        # last_downloaded = 0

        for attempt in range(1, self.retries + 1):
            try:
                async with self.client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    async with aiofiles.open(temp_path, "wb") as f:
                        downloaded = 0
                        async for chunk in resp.aiter_bytes(chunk_size=8192):
                            if wait_if_paused is not None:
                                await wait_if_paused()
                            await f.write(chunk)
                            await f.flush()
                            downloaded += len(chunk)
                            if progress_callback is not None:
                                now = time.time()
                                # Only update every 0.4 seconds or every 10MB
                                if (
                                    now - last_update >= 0.4
                                    # or downloaded - last_downloaded >= 1024 * 1024 * 10
                                ):
                                    last_update = now
                                    # last_downloaded = downloaded
                                    await progress_callback(chunk_index, downloaded)
                        if progress_callback is not None:
                            await progress_callback(chunk_index, downloaded)
                return True
            except Exception as e:
                logger.warning(f"Chunk {chunk_index} attempt {attempt} failed: {e}")
                if attempt == self.retries:
                    logger.error(f"Chunk {chunk_index} permanently failed")
                    return False
                await asyncio.sleep(2**attempt)
        return False
