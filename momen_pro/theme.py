"""GTK4 theme tokens, font registration, and CSS provider for Momen Pro."""

from __future__ import annotations

import ctypes
import ctypes.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
CSS_PATH = PACKAGE_DIR / "style.css"
ICON_PATH = ASSETS_DIR / "icon.png"
LOGO_PATH = ASSETS_DIR / "momen-pro-logo.png"
SPLASH_ICON_PATH = ASSETS_DIR / "splash-icon.png"


@dataclass(frozen=True)
class ThemeColors:
    """Color palette matching src/theme/colors.ts."""

    # Light theme (Splash, Flow, Arrival)
    bg: str = "#FAF9F6"
    surface: str = "#FFFDF9"
    surface_card: str = "#FFFDF9"
    surface_active: str = "#EAF0EA"
    surface_warm: str = "#F4EDDF"

    primary: str = "#083B32"
    primary_deep: str = "#041A16"
    primary_dark: str = "#073B32"
    primary_light: str = "#125246"

    gold: str = "#C8A86B"
    gold_light: str = "rgba(200, 168, 107, 0.2)"
    gold_medium: str = "rgba(200, 168, 107, 0.4)"
    gold_glow: str = "rgba(229, 200, 142, 0.22)"
    gold_border: str = "rgba(200, 168, 107, 0.45)"

    text_primary: str = "#083B32"
    text_secondary: str = "#78716C"
    text_muted: str = "#57534E"
    text_dark_stone: str = "#57534E"
    text_light: str = "#FAF9F6"
    text_white: str = "#FFFFFF"

    border: str = "#DFDCD2"
    border_light: str = "#EAF0EA"
    indicator: str = "#D6D3D1"

    success: str = "#125246"
    success_light: str = "#EAF0EA"

    # Dark theme (Home & immersive blocker surfaces)
    dark_bg: str = "#051410"
    dark_surface: str = "#0A2019"
    dark_card: str = "#0C271F"
    dark_card_elevated: str = "#11352A"
    dark_border: str = "#163E32"
    dark_border_subtle: str = "#112E25"
    dark_border_gold: str = "rgba(212, 175, 55, 0.35)"
    dark_text_primary: str = "#FBF9F5"
    dark_text_secondary: str = "#94A8A0"
    dark_text_muted: str = "#637A71"
    dark_gold: str = "#D4AF37"
    dark_gold_light: str = "rgba(212, 175, 55, 0.18)"
    dark_gold_glow: str = "rgba(212, 175, 55, 0.45)"
    dark_success: str = "#22C55E"
    dark_success_bg: str = "rgba(34, 197, 94, 0.14)"
    dark_success_border: str = "rgba(34, 197, 94, 0.45)"
    dark_past_dimmed: str = "rgba(12, 39, 31, 0.45)"

    # Convenience aliases
    sand_light: str = "#FAF9F6"
    card_bg: str = "#FFFDF9"
    card_border: str = "#DFDCD2"
    emerald: str = "#083B32"
    stone: str = "#78716C"


COLORS = ThemeColors()


@dataclass(frozen=True)
class FontSpec:
    """Typography token matching src/theme/typography.ts."""

    family: str
    weight: int
    size_px: float
    line_height_px: float | None = None
    letter_spacing_px: float = 0.0
    italic: bool = False


FONT_FAMILIES: dict[str, str] = {
    "sans": '"Plus Jakarta Sans", "Cantarell", "Noto Sans", sans-serif',
    "serif": '"Cormorant Garamond", "Georgia", "Noto Serif", serif',
    "arabic": '"Amiri", "Noto Naskh Arabic", serif',
}

TYPOGRAPHY: dict[str, FontSpec] = {
    "heading_serif": FontSpec(FONT_FAMILIES["serif"], 600, 29, 32, -0.3),
    "heading_serif_large": FontSpec(FONT_FAMILIES["serif"], 600, 32, 36),
    "arabic_header": FontSpec(FONT_FAMILIES["arabic"], 400, 25, 40),
    "arabic_splash": FontSpec(FONT_FAMILIES["arabic"], 700, 30, 50, 0.75),
    "verse_translation": FontSpec(FONT_FAMILIES["serif"], 400, 18, 23, italic=True),
    "verse_translation_splash": FontSpec(
        FONT_FAMILIES["serif"], 400, 16.5, 24, italic=True
    ),
    "verse_reference": FontSpec(FONT_FAMILIES["sans"], 500, 10, 14),
    "subheading": FontSpec(FONT_FAMILIES["sans"], 400, 13, 21),
    "card_option_number": FontSpec(FONT_FAMILIES["serif"], 600, 20, 22),
    "card_option_label": FontSpec(FONT_FAMILIES["sans"], 500, 14, 18),
    "card_option_label_selected": FontSpec(FONT_FAMILIES["sans"], 600, 14, 18),
    "button_cta": FontSpec(FONT_FAMILIES["sans"], 600, 15, 24, 0.3),
    "numeric_display": FontSpec(FONT_FAMILIES["sans"], 600, 22, 28),
    "step_category": FontSpec(FONT_FAMILIES["sans"], 600, 10, None, 0.8),
    "step_count": FontSpec(FONT_FAMILIES["sans"], 400, 10, None),
    "footer_note": FontSpec(FONT_FAMILIES["sans"], 400, 10, 14),
}


def load_custom_fonts(assets_dir: Path | None = None) -> list[Path]:
    """Register any bundled .ttf/.otf font files under assets/ with fontconfig.

    Falls back silently to system fonts when fontconfig or custom font files
    are unavailable.
    """
    root = assets_dir or ASSETS_DIR
    if not root.exists():
        return []

    font_files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in {".ttf", ".otf"}
    )
    if not font_files:
        return []

    lib_name = ctypes.util.find_library("fontconfig")
    if not lib_name:
        return []

    try:
        fc = ctypes.CDLL(lib_name)
        fc.FcConfigGetCurrent.restype = ctypes.c_void_p
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fc.FcConfigAppFontAddFile.restype = ctypes.c_int
        cfg = fc.FcConfigGetCurrent()
        if not cfg:
            return []
        loaded: list[Path] = []
        for font_path in font_files:
            if fc.FcConfigAppFontAddFile(cfg, str(font_path).encode("utf-8")):
                loaded.append(font_path)
        return loaded
    except OSError:
        return []


def load_css(
    display: Any = None,
    css_path: Path | None = None,
) -> Any:
    """Load momen_pro/style.css into GTK4's display style context.

    Returns the Gtk.CssProvider on success, or None if GTK/Display is unavailable
    (for example in headless unit tests).
    """
    target_path = css_path or CSS_PATH
    if not target_path.exists():
        return None

    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gdk, Gtk
    except (ImportError, ValueError):
        return None

    target_display = display or Gdk.Display.get_default()
    if target_display is None:
        return None

    provider = Gtk.CssProvider()
    provider.load_from_path(str(target_path))
    Gtk.StyleContext.add_provider_for_display(
        target_display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    return provider


def apply_theme(widget: Any = None, *, dark: bool = False) -> Any:
    """Register custom fonts, load GTK4 CSS, and configure Adw color scheme."""
    load_custom_fonts()

    try:
        import gi

        gi.require_version("Adw", "1")
        from gi.repository import Adw

        style_manager = Adw.StyleManager.get_default()
        if style_manager is not None:
            scheme = (
                Adw.ColorScheme.FORCE_DARK
                if dark
                else Adw.ColorScheme.PREFER_LIGHT
            )
            style_manager.set_color_scheme(scheme)
    except (ImportError, ValueError):
        pass

    provider = load_css()

    if widget is not None and hasattr(widget, "add_css_class"):
        if dark:
            widget.remove_css_class("light-theme")
            widget.add_css_class("dark-theme")
        else:
            widget.remove_css_class("dark-theme")
            widget.add_css_class("light-theme")

    return provider
