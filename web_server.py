"""Compatibility import for the lobby HTTP and service layer."""

import sys
from src.hoi4lobby import web_server as _module

sys.modules[__name__] = _module
