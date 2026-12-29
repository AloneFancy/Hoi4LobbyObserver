"""Compatibility import for the Steamworks boundary."""

import sys
from src.hoi4lobby import steam_client as _module

sys.modules[__name__] = _module
