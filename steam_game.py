"""Compatibility import for game lifecycle helpers."""

import sys
from src.hoi4lobby import steam_game as _module

sys.modules[__name__] = _module
