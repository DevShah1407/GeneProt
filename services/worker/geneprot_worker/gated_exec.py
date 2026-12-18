"""Start scientific work only after the owning worker persists process identity."""

from __future__ import annotations

import os
import sys


def main() -> int:
    if len(sys.argv) < 2 or sys.stdin.buffer.read(1) != b"1":
        return 75
    os.execvpe(sys.argv[1], sys.argv[1:], os.environ)
    return 75


if __name__ == "__main__":
    raise SystemExit(main())
