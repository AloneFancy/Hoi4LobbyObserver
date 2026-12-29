"""Compatibility import for the lobby parser."""

import sys
from src.hoi4lobby import parser as _module

sys.modules[__name__] = _module
