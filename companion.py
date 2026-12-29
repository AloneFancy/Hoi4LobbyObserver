"""Compatibility launcher for the local companion."""

import sys
from src.hoi4lobby import companion as _module

sys.modules[__name__] = _module

if __name__ == "__main__":
    raise SystemExit(_module.run())
