"""Theme tokens, color palettes, polarity detection, and color interpolation helpers."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PyQt6.QtGui import QColor

VALID_UI_THEMES = ("steam", "liquid_glass")
VALID_COLOR_MODES = ("dark", "light", "system")
VALID_GLASS_VARIANTS = ("clear", "tinted")

PALETTE = {
    "bg": "#0E141B",
    "nav": "#171D25",
    "card": "#1E252F",
    "card_hover": "#232B38",
    "border": "#2B3544",
    "blue": "#1A9FFF",
    "blue_hover": "#38B0FF",
    "cyan": "#00C3E3",
    "coral": "#FF5440",
    "green": "#4ADE80",
    "amber": "#F59E0B",
    "text": "#F1F5F9",
    "muted": "#94A3B8",
    "dim": "#64748B",
}


@dataclass(frozen=True)
class ThemeTokens:
    ui_theme: str        # "steam" | "liquid_glass"
    color_mode: str      # "dark" | "light" | "system"
    glass_variant: str   # "clear" | "tinted"
    is_dark: bool
    is_glass: bool

    bg_window: str
    canvas_veil: str
    bg_header: str
    bg_rail: str
    bg_group: str
    bg_inset: str
    bg_hover: str

    sidebar_fill: str
    sidebar_rim_top: str
    sidebar_border: str
    card_border: str
    separator: str
    shadow_alpha: int

    accent: str
    accent_hover: str
    accent_soft: str
    accent_text: str
    cyan_l: str
    coral_r: str
    success: str
    warning: str
    danger: str
    danger_bg: str
    danger_text: str
    danger_border: str

    text_primary: str
    text_secondary: str
    text_tertiary: str

    nav_active_bg: str
    nav_active_border: str
    nav_active_text: str
    seg_track: str
    seg_active_bg: str
    seg_active_border: str
    seg_active_text: str
    slider_track: str
    switch_off: str
    log_bg: str


def detect_windows_dark_mode() -> bool:
    """Detect Windows app light/dark preference from registry (defaults to True)."""
    if sys.platform != "win32":
        return True
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return True


def detect_windows_transparency_enabled() -> bool:
    """Return True when Windows transparency effects are enabled."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "EnableTransparency")
            return int(val) != 0
    except Exception:
        return True


def resolve_is_dark(color_mode: str) -> bool:
    if color_mode == "light":
        return False
    if color_mode == "dark":
        return True
    return detect_windows_dark_mode()


def get_theme_tokens(
    ui_theme: str = "steam",
    color_mode: str = "dark",
    glass_variant: str = "clear",
) -> ThemeTokens:
    theme = ui_theme if ui_theme in VALID_UI_THEMES else "steam"
    cmode = color_mode if color_mode in VALID_COLOR_MODES else "dark"
    gvar = glass_variant if glass_variant in VALID_GLASS_VARIANTS else "clear"
    is_dark = resolve_is_dark(cmode)
    is_glass = theme == "liquid_glass"

    if is_glass and not is_dark:
        if gvar == "clear":
            return ThemeTokens(
                ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=False, is_glass=True,
                bg_window="#EEF3FB",
                canvas_veil="rgba(244,247,253,42)",
                bg_header="transparent",
                bg_rail="rgba(255,255,255,90)",
                bg_group="rgba(255,255,255,138)",
                bg_inset="rgba(0,0,0,0.045)",
                bg_hover="rgba(0,0,0,0.055)",
                sidebar_fill="rgba(255,255,255,90)",
                sidebar_rim_top="rgba(255,255,255,245)",
                sidebar_border="rgba(255,255,255,125)",
                card_border="rgba(255,255,255,150)",
                separator="rgba(60,60,67,28)",
                shadow_alpha=24,
                accent="#007AFF",
                accent_hover="#0066D6",
                accent_soft="rgba(0,122,255,0.14)",
                accent_text="#005CC5",
                cyan_l="#0082A3",
                coral_r="#D9362E",
                success="#34C759",
                warning="#C26A00",
                danger="#FF3B30",
                danger_bg="rgba(255,59,48,0.13)",
                danger_text="#C40014",
                danger_border="rgba(255,59,48,0.32)",
                text_primary="#141416",
                text_secondary="#505056",
                text_tertiary="#5C5C66",
                nav_active_bg="rgba(255,255,255,0.66)",
                nav_active_border="rgba(255,255,255,0.88)",
                nav_active_text="#141416",
                seg_track="rgba(118,118,128,0.15)",
                seg_active_bg="rgba(255,255,255,0.90)",
                seg_active_border="rgba(0,0,0,0.08)",
                seg_active_text="#141416",
                slider_track="rgba(60,60,67,0.24)",
                switch_off="rgba(120,120,128,0.26)",
                log_bg="rgba(255,255,255,0.52)",
            )
        return ThemeTokens(
            ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=False, is_glass=True,
            bg_window="#F2F3F7",
            canvas_veil="rgba(242,243,247,198)",
            bg_header="transparent",
            bg_rail="#FFFFFF",
            bg_group="rgba(255,255,255,234)",
            bg_inset="rgba(0,0,0,0.04)",
            bg_hover="rgba(0,0,0,0.05)",
            sidebar_fill="rgba(255,255,255,214)",
            sidebar_rim_top="rgba(255,255,255,248)",
            sidebar_border="rgba(0,0,0,22)",
            card_border="rgba(0,0,0,20)",
            separator="rgba(60,60,67,26)",
            shadow_alpha=20,
            accent="#007AFF",
            accent_hover="#0066D6",
            accent_soft="rgba(0,122,255,0.12)",
            accent_text="#0066D6",
            cyan_l="#0090B2",
            coral_r="#E03E36",
            success="#34C759",
            warning="#C26A00",
            danger="#FF3B30",
            danger_bg="rgba(255,59,48,0.10)",
            danger_text="#D70015",
            danger_border="rgba(255,59,48,0.28)",
            text_primary="#1D1D1F",
            text_secondary="#6E6E73",
            text_tertiary="#8E8E93",
            nav_active_bg="rgba(0,0,0,0.075)",
            nav_active_border="rgba(0,0,0,0.04)",
            nav_active_text="#1D1D1F",
            seg_track="rgba(118,118,128,0.13)",
            seg_active_bg="#FFFFFF",
            seg_active_border="rgba(0,0,0,0.10)",
            seg_active_text="#1D1D1F",
            slider_track="rgba(120,120,128,0.22)",
            switch_off="rgba(120,120,128,0.22)",
            log_bg="rgba(245,245,248,0.92)",
        )

    if is_glass and is_dark:
        if gvar == "clear":
            return ThemeTokens(
                ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=True, is_glass=True,
                bg_window="#0B0E14",
                canvas_veil="rgba(12,15,22,50)",
                bg_header="transparent",
                bg_rail="rgba(34,39,52,88)",
                bg_group="rgba(24,27,36,130)",
                bg_inset="rgba(255,255,255,0.055)",
                bg_hover="rgba(255,255,255,0.08)",
                sidebar_fill="rgba(34,39,52,88)",
                sidebar_rim_top="rgba(255,255,255,138)",
                sidebar_border="rgba(255,255,255,40)",
                card_border="rgba(255,255,255,28)",
                separator="rgba(255,255,255,22)",
                shadow_alpha=96,
                accent="#0A84FF",
                accent_hover="#339BFF",
                accent_soft="rgba(10,132,255,0.20)",
                accent_text="#64D2FF",
                cyan_l="#40C8E0",
                coral_r="#FF6961",
                success="#30D158",
                warning="#FF9F0A",
                danger="#FF453A",
                danger_bg="rgba(255,69,58,0.18)",
                danger_text="#FF8078",
                danger_border="rgba(255,69,58,0.36)",
                text_primary="#F5F5F7",
                text_secondary="#AEAEB4",
                text_tertiary="#7A7A82",
                nav_active_bg="rgba(255,255,255,0.16)",
                nav_active_border="rgba(255,255,255,0.18)",
                nav_active_text="#FFFFFF",
                seg_track="rgba(118,118,128,0.26)",
                seg_active_bg="rgba(72,78,94,0.82)",
                seg_active_border="rgba(255,255,255,0.16)",
                seg_active_text="#FFFFFF",
                slider_track="rgba(255,255,255,0.18)",
                switch_off="rgba(120,120,128,0.34)",
                log_bg="rgba(12,14,20,0.52)",
            )
        return ThemeTokens(
            ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=True, is_glass=True,
            bg_window="#0F1014",
            canvas_veil="rgba(15,16,20,206)",
            bg_header="transparent",
            bg_rail="#1E2028",
            bg_group="rgba(27,29,36,232)",
            bg_inset="rgba(255,255,255,0.045)",
            bg_hover="rgba(255,255,255,0.07)",
            sidebar_fill="rgba(34,36,44,216)",
            sidebar_rim_top="rgba(255,255,255,72)",
            sidebar_border="rgba(255,255,255,28)",
            card_border="rgba(255,255,255,22)",
            separator="rgba(255,255,255,20)",
            shadow_alpha=92,
            accent="#0A84FF",
            accent_hover="#339BFF",
            accent_soft="rgba(10,132,255,0.18)",
            accent_text="#5AC8FA",
            cyan_l="#40C8E0",
            coral_r="#FF6961",
            success="#30D158",
            warning="#FF9F0A",
            danger="#FF453A",
            danger_bg="rgba(255,69,58,0.16)",
            danger_text="#FF8078",
            danger_border="rgba(255,69,58,0.34)",
            text_primary="#F5F5F7",
            text_secondary="#98989D",
            text_tertiary="#6E6E73",
            nav_active_bg="rgba(255,255,255,0.12)",
            nav_active_border="rgba(255,255,255,0.08)",
            nav_active_text="#FFFFFF",
            seg_track="rgba(118,118,128,0.24)",
            seg_active_bg="#3A3D47",
            seg_active_border="rgba(255,255,255,0.14)",
            seg_active_text="#FFFFFF",
            slider_track="rgba(255,255,255,0.16)",
            switch_off="rgba(120,120,128,0.32)",
            log_bg="rgba(18,19,24,0.92)",
        )

    if not is_glass and not is_dark:
        return ThemeTokens(
            ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=False, is_glass=False,
            bg_window="#E8EDF3",
            canvas_veil="#E8EDF3",
            bg_header="#DFE6EF",
            bg_rail="#D7DFE9",
            bg_group="#FFFFFF",
            bg_inset="#F1F5F9",
            bg_hover="#E2E8F0",
            sidebar_fill="#D7DFE9",
            sidebar_rim_top="transparent",
            sidebar_border="#C2CDDA",
            card_border="#CBD5E1",
            separator="#E2E8F0",
            shadow_alpha=0,
            accent="#0284C7",
            accent_hover="#0369A1",
            accent_soft="rgba(2,132,199,0.12)",
            accent_text="#0369A1",
            cyan_l="#0284C7",
            coral_r="#DC2626",
            success="#16A34A",
            warning="#D97706",
            danger="#DC2626",
            danger_bg="#FEE2E2",
            danger_text="#B91C1C",
            danger_border="#FCA5A5",
            text_primary="#0F172A",
            text_secondary="#475569",
            text_tertiary="#64748B",
            nav_active_bg="rgba(2,132,199,0.16)",
            nav_active_border="rgba(2,132,199,0.45)",
            nav_active_text="#0F172A",
            seg_track="#E2E8F0",
            seg_active_bg="#0284C7",
            seg_active_border="#0284C7",
            seg_active_text="#FFFFFF",
            slider_track="#CBD5E1",
            switch_off="#CBD5E1",
            log_bg="#F8FAFC",
        )

    # Steam Classic Dark (default)
    return ThemeTokens(
        ui_theme=theme, color_mode=cmode, glass_variant=gvar, is_dark=True, is_glass=False,
        bg_window="#0E141B",
        canvas_veil="#0E141B",
        bg_header="#131A23",
        bg_rail="#171D25",
        bg_group="#1E252F",
        bg_inset="#141A22",
        bg_hover="#212936",
        sidebar_fill="#171D25",
        sidebar_rim_top="transparent",
        sidebar_border="#263140",
        card_border="#2B3544",
        separator="#263140",
        shadow_alpha=0,
        accent="#1A9FFF",
        accent_hover="#38B0FF",
        accent_soft="rgba(26,159,255,0.18)",
        accent_text="#7DD3FC",
        cyan_l="#00C3E3",
        coral_r="#FF5440",
        success="#4ADE80",
        warning="#F59E0B",
        danger="#EF4444",
        danger_bg="#3A2024",
        danger_text="#FCA5A5",
        danger_border="#7F1D1D",
        text_primary="#F1F5F9",
        text_secondary="#94A3B8",
        text_tertiary="#64748B",
        nav_active_bg="qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(26,159,255,0.28), stop:1 rgba(26,159,255,0.08))",
        nav_active_border="rgba(26, 159, 255, 0.55)",
        nav_active_text="#FFFFFF",
        seg_track="#131922",
        seg_active_bg="#1A9FFF",
        seg_active_border="#1A9FFF",
        seg_active_text="#FFFFFF",
        slider_track="#334155",
        switch_off="#334155",
        log_bg="#0B1016",
    )



_COLOR_CACHE: dict[str, QColor] = {}


def _parse_color(spec: str) -> QColor:
    cached = _COLOR_CACHE.get(spec)
    if cached is not None:
        return QColor(cached)
    s = spec.strip()
    if s.startswith("rgba(") and s.endswith(")"):
        parts = [p.strip() for p in s[5:-1].split(",")]
        r, g, b = int(float(parts[0])), int(float(parts[1])), int(float(parts[2]))
        a_raw = float(parts[3])
        a = int(round(a_raw * 255)) if a_raw <= 1.0 else int(round(a_raw))
        col = QColor(r, g, b, max(0, min(255, a)))
    else:
        col = QColor(s)
    _COLOR_CACHE[spec] = col
    return QColor(col)


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    u = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(c1.red() + (c2.red() - c1.red()) * u)),
        int(round(c1.green() + (c2.green() - c1.green()) * u)),
        int(round(c1.blue() + (c2.blue() - c1.blue()) * u)),
        int(round(c1.alpha() + (c2.alpha() - c1.alpha()) * u)),
    )
