import shutil
import time
from pathlib import Path

import psutil


class RunTelemetry:
    def __init__(self, directory: Path, callback=None):
        self.directory = directory
        self.callback = callback
        self.process = psutil.Process()
        self.started = time.monotonic()
        self.peak_rss = 0
        self.peak_disk = 0
        self.minimum_free = None
        self.last_report = 0.0

    def sample(self, stage: str, completed: int, total: int, *, force=False) -> None:
        now = time.monotonic()
        if not force and now - self.last_report < 1:
            return
        self.last_report = now
        rss = self.process.memory_info().rss
        disk = sum(file.stat().st_size for file in self.directory.iterdir() if file.is_file())
        free = shutil.disk_usage(self.directory).free
        self.peak_rss = max(self.peak_rss, rss)
        self.peak_disk = max(self.peak_disk, disk)
        self.minimum_free = free if self.minimum_free is None else min(self.minimum_free, free)
        if self.callback:
            self.callback(stage, completed, total, now - self.started, rss, disk, free)

    def metrics(self) -> dict:
        return {"peak_ram_bytes": self.peak_rss, "peak_run_disk_bytes": self.peak_disk,
                "minimum_free_disk_bytes": self.minimum_free,
                "sampling_note": "Sampled at stage boundaries and at most once per second during batch work; process RSS and run-directory files including SQLite WAL, not system-wide peaks."}
