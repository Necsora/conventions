#!/usr/bin/env python3
"""Validate Necsora manifests and events. Thin wrapper around the necsora_conventions package,
usable from a source checkout without installing it:

    python tools/validate.py <file> [<file> ...] [--components DIR] [--check-files]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from necsora_conventions.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
