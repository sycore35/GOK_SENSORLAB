"""
GÖK SENSORLAB - Asynchronous CSV Stream Writer
Thread-safe, non-blocking disk persistence queue.
Ensures UI and hardware acquisition threads are never blocked by file I/O.
Performs periodic automatic flushes to prevent data loss.
"""

import csv
import time
import queue
import logging
import threading
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("gok_sensorlab.csv_writer")

class AsyncCSVWriter:
    """Thread-safe buffered asynchronous writer for sensor measurement files."""

    def __init__(self, file_path: Path, header_columns: list[str]):
        self.file_path = file_path
        self.header_columns = header_columns
        self._queue = queue.Queue(maxsize=100000)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.samples_written: int = 0
        self.error_count: int = 0

    def start(self):
        """Initializes output file, writes CSV headers and launches worker thread."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        # Write header line
        with open(self.file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(self.header_columns)

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._writer_loop, daemon=True)
        self._thread.start()
        logger.info("Async CSV writer started for %s", self.file_path.name)

    def write_row(self, row: list):
        """Pushes a measurement row into the asynchronous disk queue."""
        try:
            self._queue.put_nowait(row)
        except queue.Full:
            self.error_count += 1
            logger.warning("CSV write queue full, sample dropped for %s", self.file_path.name)

    def get_queue_size(self) -> int:
        """Returns current pending items in write queue."""
        return self._queue.qsize()

    def get_dropped_samples_count(self) -> int:
        """Returns count of dropped samples due to full queue."""
        return self.error_count

    def _writer_loop(self):
        """Worker thread popping rows from queue and appending to disk in batches."""
        last_flush = time.time()
        with open(self.file_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            while not self._stop_event.is_set() or not self._queue.empty():
                try:
                    row = self._queue.get(timeout=0.1)
                    batch = [row]
                    while not self._queue.empty() and len(batch) < 100:
                        try:
                            batch.append(self._queue.get_nowait())
                            self._queue.task_done()
                        except queue.Empty:
                            break
                    writer.writerows(batch)
                    self.samples_written += len(batch)
                    self._queue.task_done()
                except queue.Empty:
                    pass

                now = time.time()
                if now - last_flush > 1.0:
                    f.flush()
                    last_flush = now

            f.flush()

    def stop(self):
        """Signals writer loop to finish remaining items and close file."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        logger.info("Async CSV writer stopped (%d samples written to %s)",
                    self.samples_written, self.file_path.name)

