"""Shared PDF export font registration, palette tokens, and Persian text shaping."""

from __future__ import annotations

import threading
from typing import Any

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from .config import settings

FONT_REGULAR = "DidbanIRANYekanX"
FONT_MEDIUM = "DidbanIRANYekanXMedium"
FONT_BOLD = "DidbanIRANYekanXBold"
FONT_EXTRA_BOLD = "DidbanIRANYekanXExtraBold"
FONT_LOCK = threading.Lock()
BRAND = colors.HexColor("#5556DE")
INK = colors.HexColor("#20243F")
MUTED = colors.HexColor("#68718A")
LINE = colors.HexColor("#E9ECF5")
SOFT = colors.HexColor("#EEEDFF")


def register_fonts() -> None:
    """Fail explicitly rather than silently substituting a Persian font."""
    with FONT_LOCK:
        registered = set(pdfmetrics.getRegisteredFontNames())
        for name, filename in (
            (FONT_REGULAR, "IRANYekanX-Regular.ttf"),
            (FONT_MEDIUM, "IRANYekanX-Medium.ttf"),
            (FONT_BOLD, "IRANYekanX-Bold.ttf"),
            (FONT_EXTRA_BOLD, "IRANYekanX-ExtraBold.ttf"),
        ):
            if name not in registered:
                path = settings.fonts / filename
                if not path.is_file():
                    raise FileNotFoundError(f"Required PDF font is missing: {filename}")
                pdfmetrics.registerFont(TTFont(name, str(path)))


def shaped(value: Any) -> str:
    return get_display(arabic_reshaper.reshape(str(value)))
