"""Dependency-free browser shell assets for the local UI transport (Phase 11).

The dashboard is composed from dedicated asset modules so the HTML, CSS, and
application script stay reviewable independently; this module preserves the
historical import surface (``BROWSER_HTML`` / ``BROWSER_CSS`` / ``BROWSER_JS``).
"""

from __future__ import annotations

from .browser_css import BROWSER_CSS
from .browser_html import BROWSER_HTML
from .browser_js import BROWSER_JS

__all__ = ["BROWSER_CSS", "BROWSER_HTML", "BROWSER_JS"]
