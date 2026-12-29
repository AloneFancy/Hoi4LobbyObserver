"""Compatibility launcher for source checkouts."""

import sys
from src.hoi4lobby import app as _module

sys.modules[__name__] = _module

if __name__ == "__main__":
    raise SystemExit(_module.main())
