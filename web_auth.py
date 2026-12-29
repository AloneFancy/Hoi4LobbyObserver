"""Compatibility import for hosted authentication."""

import sys
from src.hoi4lobby import web_auth as _module

sys.modules[__name__] = _module
