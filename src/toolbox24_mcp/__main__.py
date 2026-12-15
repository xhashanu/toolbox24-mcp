"""Module entrypoint enabling ``python -m toolbox24_mcp``."""

from __future__ import annotations

import sys

from toolbox24_mcp.cli import main

if __name__ == "__main__":
    sys.exit(main())
