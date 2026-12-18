"""Check that scientific files have contents on the current machine."""

from __future__ import annotations

import stat
from pathlib import Path

# Darwin's sys/stat.h defines SF_DATALESS; Python 3.12 does not expose it.
_DARWIN_SF_DATALESS = 0x40000000


def require_local_file(path: Path) -> None:
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
        raise OSError(f"{path.name} must be a nonempty regular file")
    if getattr(info, "st_flags", 0) & _DARWIN_SF_DATALESS:
        raise OSError(
            f"{path.name} is a cloud placeholder. Keep it downloaded or configure a local copy."
        )
