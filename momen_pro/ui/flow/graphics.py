"""Custom GTK4 Cairo vector widgets for Momen Pro's Islamic aesthetic.

Ports:
- ArchWatermark (src/components/ArchWatermark.tsx)
- CelestialSkyline (src/components/CelestialSkyline.tsx)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.models import PrayerName


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def _rounded_arch_path(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    top_r: float,
    bottom_r: float,
) -> None:
    """Draw a rounded arch rectangle matching React Native borderTop*Radius/Bottom*Radius."""
    if w <= 0 or h <= 0:
        return
    tr = min(top_r, w / 2.0, h / 2.0)
    br = min(bottom_r, w / 2.0, h / 2.0)

    cr.new_sub_path()
    cr.arc(x + w - tr, y + tr, tr, -math.pi / 2.0, 0.0)
    cr.arc(x + w - br, y + h - br, br, 0.0, math.pi / 2.0)
    cr.arc(x + br, y + h - br, br, math.pi / 2.0, math.pi)
    cr.arc(x + tr, y + tr, tr, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


class ArchWatermark(Gtk.DrawingArea):
    """Ambient golden glow + architectural Islamic arch hairline watermark."""

    def __init__(self, *, has_inner_dashed: bool = False) -> None:
        super().__init__()
        self.has_inner_dashed = has_inner_dashed
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_can_target(False)
        self.set_focusable(False)
        self.set_draw_func(self._on_draw)

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if width <= 4 or height <= 4:
            return

        # Top ambient heavenly glow
        glow_r = max(110.0, min(190.0, width * 0.35))
        glow = cairo.RadialGradient(width / 2.0, 36.0, 0.0, width / 2.0, 36.0, glow_r)
        glow.add_color_stop_rgba(0.0, 229 / 255.0, 200 / 255.0, 142 / 255.0, 0.24)
        glow.add_color_stop_rgba(0.55, 229 / 255.0, 200 / 255.0, 142 / 255.0, 0.08)
        glow.add_color_stop_rgba(1.0, 229 / 255.0, 200 / 255.0, 142 / 255.0, 0.0)
        cr.set_source(glow)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        # Outer arch hairline
        pad_x = 14.0
        pad_y = 18.0
        arch_w = width - 2.0 * pad_x
        arch_h = height - 2.0 * pad_y
        if arch_w > 20 and arch_h > 20:
            _rounded_arch_path(cr, pad_x, pad_y, arch_w, arch_h, 170.0, 38.0)
            cr.set_source_rgba(200 / 255.0, 168 / 255.0, 107 / 255.0, 0.20)
            cr.set_line_width(1.0)
            cr.stroke()

        # Optional inner dashed arch
        if self.has_inner_dashed:
            in_x = 24.0
            in_y = 28.0
            in_w = width - 2.0 * in_x
            in_h = height - 2.0 * in_y
            if in_w > 20 and in_h > 20:
                cr.save()
                _rounded_arch_path(cr, in_x, in_y, in_w, in_h, 158.0, 30.0)
                cr.set_source_rgba(200 / 255.0, 168 / 255.0, 107 / 255.0, 0.14)
                cr.set_line_width(1.0)
                cr.set_dash([5.0, 5.0])
                cr.stroke()
                cr.restore()


@dataclass(frozen=True)
class _ArcNode:
    name: PrayerName
    label: str
    x: float
    y: float
    label_y: float
    is_sun: bool


_ARC_NODES: tuple[_ArcNode, ...] = (
    _ArcNode(PrayerName.FAJR, "Fajr", 60.0, 104.0, 84.0, False),
    _ArcNode(PrayerName.ZUHR, "Dhuhr", 180.0, 54.0, 28.0, True),
    _ArcNode(PrayerName.ASR, "Asr", 240.0, 66.0, 44.0, True),
    _ArcNode(PrayerName.MAGHRIB, "Maghrib", 285.0, 92.0, 70.0, True),
    _ArcNode(PrayerName.ISHA, "Isha", 318.0, 120.0, 98.0, False),
)

_PRAYER_THEMES: dict[PrayerName, tuple[str, str, str]] = {
    PrayerName.FAJR: ("#7DD3FC", "#38BDF8", "#E0F2FE"),
    PrayerName.ZUHR: ("#FBBF24", "#D4AF37", "#FFF9E6"),
    PrayerName.ASR: ("#F59E0B", "#D4AF37", "#FFFBEB"),
    PrayerName.MAGHRIB: ("#FB923C", "#EA580C", "#FFF7ED"),
    PrayerName.ISHA: ("#93C5FD", "#60A5FA", "#FFFFFF"),
}


def _normalize_prayer(prayer: PrayerName | str | None) -> PrayerName:
    if isinstance(prayer, PrayerName):
        return prayer
    raw = (prayer or "zuhr").strip().lower()
    if raw == "dhuhr":
        return PrayerName.ZUHR
    try:
        return PrayerName(raw)
    except ValueError:
        return PrayerName.ZUHR


def _draw_dome(
    cr: cairo.Context, cx: float, base_y: float, width: float, height: float
) -> None:
    """Draw a pointed Ottoman/Mughal ogee dome matching makeDomePath()."""
    hw = width / 2.0
    top_y = base_y - height
    cr.new_sub_path()
    cr.move_to(cx - hw, base_y)
    cr.curve_to(
        cx - hw * 1.08,
        base_y - height * 0.4,
        cx - hw * 0.15,
        top_y + height * 0.12,
        cx,
        top_y,
    )
    cr.curve_to(
        cx + hw * 0.15,
        top_y + height * 0.12,
        cx + hw * 1.08,
        base_y - height * 0.4,
        cx + hw,
        base_y,
    )
    cr.close_path()


def _draw_minaret(
    cr: cairo.Context,
    cx: float,
    base_y: float,
    shaft_w: float,
    balcony_y: float,
    spire_top_y: float,
) -> None:
    """Draw a slender minaret with balcony and conical spire."""
    hw = shaft_w / 2.0
    bal_hw = hw + 2.5
    bal_h = 3.0
    cr.new_sub_path()
    cr.move_to(cx - hw, base_y)
    cr.line_to(cx - hw * 0.9, balcony_y + bal_h)
    cr.line_to(cx - bal_hw, balcony_y + bal_h)
    cr.line_to(cx - bal_hw, balcony_y)
    cr.line_to(cx - hw * 0.75, balcony_y)
    cr.line_to(cx - hw * 0.75, balcony_y - 5.0)
    cr.line_to(cx, spire_top_y)
    cr.line_to(cx + hw * 0.75, balcony_y - 5.0)
    cr.line_to(cx + hw * 0.75, balcony_y)
    cr.line_to(cx + bal_hw, balcony_y)
    cr.line_to(cx + bal_hw, balcony_y + bal_h)
    cr.line_to(cx + hw * 0.9, balcony_y + bal_h)
    cr.line_to(cx + hw, base_y)
    cr.close_path()


def _draw_quad_curve(
    cr: cairo.Context,
    x0: float,
    y0: float,
    cx: float,
    cy: float,
    x1: float,
    y1: float,
) -> None:
    """Convert quadratic Bezier to cubic Bezier in Cairo."""
    cr.move_to(x0, y0)
    cr.curve_to(
        x0 + (2.0 / 3.0) * (cx - x0),
        y0 + (2.0 / 3.0) * (cy - y0),
        x1 + (2.0 / 3.0) * (cx - x1),
        y1 + (2.0 / 3.0) * (cy - y1),
        x1,
        y1,
    )


class CelestialSkyline(Gtk.DrawingArea):
    """Cairo vector widget rendering the twilight mosque skyline and prayer arc."""

    VIEW_W = 360.0
    VIEW_H = 175.0

    def __init__(
        self,
        active_prayer: PrayerName | str = PrayerName.ZUHR,
        *,
        height: int = 175,
        on_select_prayer: Callable[[PrayerName], None] | None = None,
    ) -> None:
        super().__init__()
        self._active_prayer: PrayerName = _normalize_prayer(active_prayer)
        self._on_select_prayer = on_select_prayer

        self.set_hexpand(True)
        self.set_size_request(280, height)
        self.set_draw_func(self._on_draw)

        if on_select_prayer is not None:
            click = Gtk.GestureClick.new()
            click.connect("released", self._on_click)
            self.add_controller(click)

    @property
    def active_prayer(self) -> PrayerName:
        return self._active_prayer

    def set_active_prayer(self, prayer: PrayerName | str) -> None:
        normalized = _normalize_prayer(prayer)
        if normalized != self._active_prayer:
            self._active_prayer = normalized
            self.queue_draw()

    def _transform_metrics(self, width: int, height: int) -> tuple[float, float, float]:
        scale = min(width / self.VIEW_W, height / self.VIEW_H)
        offset_x = (width - self.VIEW_W * scale) / 2.0
        offset_y = (height - self.VIEW_H * scale) / 2.0
        return scale, offset_x, offset_y

    def _on_click(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
    ) -> None:
        if self._on_select_prayer is None:
            return
        w = self.get_width()
        h = self.get_height()
        if w <= 0 or h <= 0:
            return
        scale, off_x, off_y = self._transform_metrics(w, h)
        if scale <= 0:
            return
        vx = (x - off_x) / scale
        vy = (y - off_y) / scale
        best_node: _ArcNode | None = None
        best_dist = 24.0
        for node in _ARC_NODES:
            dist = math.hypot(vx - node.x, vy - node.y)
            if dist <= best_dist:
                best_dist = dist
                best_node = node
        if best_node is not None:
            self._on_select_prayer(best_node.name)

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if width <= 2 or height <= 2:
            return

        # Fill full widget with dark background
        bg_r, bg_g, bg_b = _hex_to_rgb("#051410")
        cr.set_source_rgb(bg_r, bg_g, bg_b)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        scale, off_x, off_y = self._transform_metrics(width, height)
        cr.save()
        cr.translate(off_x, off_y)
        cr.scale(scale, scale)

        # Clip to virtual viewBox
        cr.rectangle(0, 0, self.VIEW_W, self.VIEW_H)
        cr.clip()

        # 1. Atmospheric sky gradient
        sky = cairo.LinearGradient(0, 0, 0, self.VIEW_H)
        for offset, hex_col in (
            (0.0, "#0B3026"),
            (0.30, "#08261E"),
            (0.65, "#061B15"),
            (1.0, "#051410"),
        ):
            r, g, b = _hex_to_rgb(hex_col)
            sky.add_color_stop_rgba(offset, r, g, b, 1.0)
        cr.set_source(sky)
        cr.rectangle(0, 0, self.VIEW_W, self.VIEW_H)
        cr.fill()

        active_node = next(
            (n for n in _ARC_NODES if n.name == self._active_prayer),
            _ARC_NODES[1],
        )
        glow_hex, outer_hex, core_hex = _PRAYER_THEMES[self._active_prayer]
        gr, gg, gb = _hex_to_rgb(glow_hex)
        otr, otg, otb = _hex_to_rgb(outer_hex)
        cr_r, cr_g, cr_b = _hex_to_rgb(core_hex)

        # Dynamic celestial sky aura
        aura = cairo.RadialGradient(
            active_node.x, active_node.y, 0.0, active_node.x, active_node.y, 120.0
        )
        aura.add_color_stop_rgba(0.0, gr, gg, gb, 0.32)
        aura.add_color_stop_rgba(0.45, gr, gg, gb, 0.10)
        aura.add_color_stop_rgba(1.0, bg_r, bg_g, bg_b, 0.0)
        cr.set_source(aura)
        cr.rectangle(0, 0, self.VIEW_W, self.VIEW_H)
        cr.fill()

        # Subtle stars
        stars = (
            (22, 28, 0.8, "#E5C88E"),
            (48, 52, 0.6, "#F4EDDF"),
            (96, 22, 0.7, "#E5C88E"),
            (136, 18, 0.9, "#FFFDF9"),
            (224, 20, 0.8, "#FFFDF9"),
            (266, 28, 0.6, "#E5C88E"),
            (312, 38, 0.8, "#F4EDDF"),
            (342, 24, 0.7, "#E5C88E"),
        )
        for sx, sy, sr, scol in stars:
            r, g, b = _hex_to_rgb(scol)
            cr.set_source_rgba(r, g, b, 0.6)
            cr.arc(sx, sy, sr, 0, 2.0 * math.pi)
            cr.fill()

        # 4-point sparkle stars
        for spx, spy, srad, scol, salpha in (
            (152.0, 18.0, 4.0, "#FFF9E6", 0.75),
            (295.0, 25.5, 3.5, "#FFE299", 0.65),
        ):
            r, g, b = _hex_to_rgb(scol)
            cr.set_source_rgba(r, g, b, salpha)
            cr.move_to(spx, spy - srad)
            cr.line_to(spx + srad * 0.25, spy - srad * 0.25)
            cr.line_to(spx + srad, spy)
            cr.line_to(spx + srad * 0.25, spy + srad * 0.25)
            cr.line_to(spx, spy + srad)
            cr.line_to(spx - srad * 0.25, spy + srad * 0.25)
            cr.line_to(spx - srad, spy)
            cr.line_to(spx - srad * 0.25, spy - srad * 0.25)
            cr.close_path()
            cr.fill()

        # 2. Celestial arc trajectory
        cr.save()
        _draw_quad_curve(cr, 30.0, 132.0, 180.0, -24.0, 330.0, 132.0)
        cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.14)
        cr.set_line_width(4.0)
        cr.stroke()

        _draw_quad_curve(cr, 30.0, 132.0, 180.0, -24.0, 330.0, 132.0)
        cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.42)
        cr.set_line_width(1.5)
        cr.set_dash([4.0, 6.0])
        cr.stroke()
        cr.restore()

        # 3. Distant mosque layer
        dr, dg, db = _hex_to_rgb("#07281F")
        cr.set_source_rgba(dr, dg, db, 0.48)
        cr.move_to(0, 165)
        cr.curve_to(45, 152, 135, 160, 180, 154)
        cr.curve_to(225, 148, 315, 158, 360, 155)
        cr.line_to(360, 175)
        cr.line_to(0, 175)
        cr.close_path()
        cr.fill()

        for cx, by, dw, dh in ((138, 158, 32, 22), (222, 158, 32, 22)):
            _draw_dome(cr, cx, by, dw, dh)
            cr.fill()
        for cx, by, sw, baly, top_y in ((28, 160, 6, 126, 112), (332, 160, 6, 126, 112)):
            _draw_minaret(cr, cx, by, sw, baly, top_y)
            cr.fill()

        # Foreground mosque complex
        cr.set_source_rgb(bg_r, bg_g, bg_b)
        for cx, by, dw, dh in (
            (42, 158, 28, 18),
            (318, 158, 28, 18),
            (112, 156, 36, 24),
            (248, 156, 36, 24),
            (180, 154, 58, 38),
        ):
            _draw_dome(cr, cx, by, dw, dh)
            cr.fill()

        for cx, by, sw, baly, top_y in (
            (78, 158, 7.0, 126, 108),
            (282, 158, 7.0, 126, 108),
            (145, 155, 7.5, 122, 104),
            (215, 155, 7.5, 122, 104),
        ):
            _draw_minaret(cr, cx, by, sw, baly, top_y)
            cr.fill()

        cr.rectangle(0, 154, self.VIEW_W, 21)
        cr.fill()

        # Delicate golden finials & spires
        finials = (
            (180.0, 116.0, 108.0, 1.3),
            (145.0, 104.0, 98.0, 1.1),
            (215.0, 104.0, 98.0, 1.1),
            (112.0, 132.0, 126.0, 1.0),
            (248.0, 132.0, 126.0, 1.0),
            (78.0, 108.0, 103.0, 1.0),
            (282.0, 108.0, 103.0, 1.0),
        )
        for fx, fy0, fy1, fr in finials:
            cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.75)
            cr.set_line_width(0.9)
            cr.move_to(fx, fy0)
            cr.line_to(fx, fy1)
            cr.stroke()
            cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.85)
            cr.arc(fx, fy1 - 1.0, fr, 0, 2.0 * math.pi)
            cr.fill()

        # Warm backlit arched prayer windows
        win_grad = cairo.LinearGradient(0, 160, 0, 166)
        win_grad.add_color_stop_rgba(0.0, 1.0, 224 / 255.0, 130 / 255.0, 0.8)
        win_grad.add_color_stop_rgba(1.0, 212 / 255.0, 175 / 255.0, 55 / 255.0, 0.35)
        cr.set_source(win_grad)
        for wx, wy_top, wr, wy_bot in (
            (174.0, 162.5, 1.5, 165.5),
            (180.0, 161.0, 1.5, 165.5),
            (186.0, 162.5, 1.5, 165.5),
            (112.0, 163.0, 1.3, 165.5),
            (248.0, 163.0, 1.3, 165.5),
        ):
            cr.new_sub_path()
            cr.move_to(wx - wr, wy_bot)
            cr.line_to(wx - wr, wy_top)
            cr.arc(wx, wy_top, wr, math.pi, 0.0)
            cr.line_to(wx + wr, wy_bot)
            cr.close_path()
            cr.fill()

        # 4. Prayer marker nodes & active sun/moon
        gold_r, gold_g, gold_b = _hex_to_rgb("#D4AF37")
        for node in _ARC_NODES:
            is_active = node.name == self._active_prayer
            if is_active:
                # Active label
                cr.select_font_face(
                    "Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD
                )
                cr.set_font_size(11.0)
                ext = cr.text_extents(node.label)
                cr.set_source_rgb(gold_r, gold_g, gold_b)
                cr.move_to(node.x - ext.width / 2.0, node.label_y)
                cr.show_text(node.label)

                cr.arc(node.x, node.label_y + 5.0, 1.4, 0, 2.0 * math.pi)
                cr.fill()

                if node.is_sun:
                    sun_out = cairo.RadialGradient(
                        node.x, node.y, 0.0, node.x, node.y, 22.0
                    )
                    sun_out.add_color_stop_rgba(0.0, gr, gg, gb, 0.6)
                    sun_out.add_color_stop_rgba(0.45, otr, otg, otb, 0.25)
                    sun_out.add_color_stop_rgba(1.0, otr, otg, otb, 0.0)
                    cr.set_source(sun_out)
                    cr.arc(node.x, node.y, 22.0, 0, 2.0 * math.pi)
                    cr.fill()

                    sun_mid = cairo.RadialGradient(
                        node.x, node.y, 0.0, node.x, node.y, 13.0
                    )
                    sun_mid.add_color_stop_rgba(0.0, 1.0, 249 / 255.0, 230 / 255.0, 0.9)
                    sun_mid.add_color_stop_rgba(0.5, gr, gg, gb, 0.5)
                    sun_mid.add_color_stop_rgba(1.0, otr, otg, otb, 0.0)
                    cr.set_source(sun_mid)
                    cr.arc(node.x, node.y, 13.0, 0, 2.0 * math.pi)
                    cr.fill()

                    cr.save()
                    cr.set_source_rgba(otr, otg, otb, 0.8)
                    cr.set_line_width(1.0)
                    cr.set_dash([2.0, 2.0])
                    cr.arc(node.x, node.y, 8.5, 0, 2.0 * math.pi)
                    cr.stroke()
                    cr.restore()

                    # Sun rays
                    cr.save()
                    cr.set_source_rgba(gr, gg, gb, 0.85)
                    cr.set_line_width(1.2)
                    cr.set_line_cap(cairo.LINE_CAP_ROUND)
                    for angle_deg in range(0, 360, 45):
                        rad = math.radians(angle_deg)
                        cr.move_to(
                            node.x + 7.5 * math.cos(rad),
                            node.y + 7.5 * math.sin(rad),
                        )
                        cr.line_to(
                            node.x + 10.5 * math.cos(rad),
                            node.y + 10.5 * math.sin(rad),
                        )
                    cr.stroke()
                    cr.restore()

                    # Core sun disc
                    cr.set_source_rgb(cr_r, cr_g, cr_b)
                    cr.arc(node.x, node.y, 5.2, 0, 2.0 * math.pi)
                    cr.fill()
                else:
                    moon_out = cairo.RadialGradient(
                        node.x, node.y, 0.0, node.x, node.y, 19.0
                    )
                    moon_out.add_color_stop_rgba(0.0, gr, gg, gb, 0.5)
                    moon_out.add_color_stop_rgba(0.5, otr, otg, otb, 0.2)
                    moon_out.add_color_stop_rgba(1.0, bg_r, bg_g, bg_b, 0.0)
                    cr.set_source(moon_out)
                    cr.arc(node.x, node.y, 19.0, 0, 2.0 * math.pi)
                    cr.fill()

                    cr.save()
                    cr.set_source_rgba(otr, otg, otb, 0.7)
                    cr.set_line_width(1.0)
                    cr.set_dash([2.0, 2.0])
                    cr.arc(node.x, node.y, 9.0, 0, 2.0 * math.pi)
                    cr.stroke()
                    cr.restore()

                    # Crescent moon via even-odd circle subtraction
                    cr.save()
                    cr.set_source_rgb(cr_r, cr_g, cr_b)
                    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
                    cr.arc(node.x - 0.5, node.y, 5.0, 0, 2.0 * math.pi)
                    cr.new_sub_path()
                    cr.arc(node.x + 2.2, node.y - 1.5, 4.2, 0, 2.0 * math.pi)
                    cr.fill()
                    cr.restore()

                    # Companion star
                    sx, sy = node.x + 5.2, node.y - 4.2
                    cr.set_source_rgb(cr_r, cr_g, cr_b)
                    cr.move_to(sx, sy - 2.6)
                    cr.line_to(sx + 0.7, sy - 0.7)
                    cr.line_to(sx + 2.6, sy)
                    cr.line_to(sx + 0.7, sy + 0.7)
                    cr.line_to(sx, sy + 2.6)
                    cr.line_to(sx - 0.7, sy + 0.7)
                    cr.line_to(sx - 2.6, sy)
                    cr.line_to(sx - 0.7, sy - 0.7)
                    cr.close_path()
                    cr.fill()
            else:
                cr.select_font_face(
                    "Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL
                )
                cr.set_font_size(10.0)
                ext = cr.text_extents(node.label)
                cr.set_source_rgba(148 / 255.0, 168 / 255.0, 160 / 255.0, 0.78)
                cr.move_to(node.x - ext.width / 2.0, node.label_y)
                cr.show_text(node.label)

                nr, ng, nb = _hex_to_rgb("#07221A")
                cr.set_source_rgb(nr, ng, nb)
                cr.arc(node.x, node.y, 4.2, 0, 2.0 * math.pi)
                cr.fill()
                cr.set_source_rgba(gold_r, gold_g, gold_b, 0.45)
                cr.set_line_width(1.1)
                cr.arc(node.x, node.y, 4.2, 0, 2.0 * math.pi)
                cr.stroke()

                cr.set_source_rgba(gold_r, gold_g, gold_b, 0.75)
                cr.arc(node.x, node.y, 1.8, 0, 2.0 * math.pi)
                cr.fill()

        cr.restore()
