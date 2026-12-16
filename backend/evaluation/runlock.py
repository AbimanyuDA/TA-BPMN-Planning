"""One evaluation run per process at a time.

The E3-S runs save each scenario's draft on the shared evaluation process and the planner reads it
again when a plan starts. A second run on the same process would swap the draft under the first
one, so its plans would describe another scenario. The lock is an flock on a file, which the
operating system releases when the process ends, even when it is killed.
"""

import fcntl
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class RunBusy(RuntimeError):
    """Another evaluation run is using the process."""


@contextmanager
def exclusive(process_id: str, folder: Path | None = None) -> Iterator[None]:
    where = folder or Path(tempfile.gettempdir())
    path = where / f"bpmn-eval-{process_id}.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as busy:
            raise RunBusy(
                f"Another evaluation run is using process {process_id}; wait for it to finish."
            ) from busy
        yield
    finally:
        os.close(fd)
