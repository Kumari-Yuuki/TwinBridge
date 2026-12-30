"""Memoized QSS stylesheet builder for Steam Classic and Liquid Glass themes."""

from __future__ import annotations

from .tokens import ThemeTokens, get_theme_tokens

_QSS_CACHE: dict[tuple[str, bool, str], str] = {}


def build_theme_stylesheet(tokens: ThemeTokens) -> str:
    """Single consolidated top-level QSS avoiding dozens of per-widget stylesheet cascades."""
    qss_key = (tokens.ui_theme, tokens.is_dark, tokens.glass_variant)
    cached_qss = _QSS_CACHE.get(qss_key)
    if cached_qss is not None:
        return cached_qss
    font_stack = (
        '"SF Pro Display", "SF Pro Text", "Microsoft YaHei UI", "Segoe UI", sans-serif'
        if tokens.is_glass
        else '"Microsoft YaHei UI", "Segoe UI", sans-serif'
    )
    nav_radius = 10 if tokens.is_glass else 0
    btn_radius = 8 if tokens.is_glass else 2
    card_radius = 14 if tokens.is_glass else 0
    sb_handle = (
        "rgba(0,0,0,0.22)"
        if (tokens.is_glass and not tokens.is_dark)
        else ("rgba(255,255,255,0.24)" if tokens.is_dark else "#94A3B8")
    )
    sb_handle_hover = (
        "rgba(0,0,0,0.36)"
        if (tokens.is_glass and not tokens.is_dark)
        else ("rgba(255,255,255,0.40)" if tokens.is_dark else "#64748B")
    )
    sec_bg = (
        ("rgba(255,255,255,0.42)" if (not tokens.is_dark and tokens.glass_variant == "clear") else "rgba(0,0,0,0.055)")
        if (tokens.is_glass and not tokens.is_dark)
        else (("rgba(255,255,255,0.11)" if tokens.is_glass else ("#E2E8F0" if not tokens.is_dark else "#26303E")))
    )
    sec_hover = (
        ("rgba(255,255,255,0.68)" if (not tokens.is_dark and tokens.glass_variant == "clear") else "rgba(0,0,0,0.095)")
        if (tokens.is_glass and not tokens.is_dark)
        else (("rgba(255,255,255,0.18)" if tokens.is_glass else ("#CBD5E1" if not tokens.is_dark else "#2F3B4D")))
    )
    sec_border = (
        ("rgba(0,0,0,0.12)" if not tokens.is_dark else "rgba(255,255,255,0.16)")
        if tokens.is_glass
        else tokens.card_border
    )
    combo_bg = (
        ("rgba(255,255,255,0.52)" if (not tokens.is_dark and tokens.glass_variant == "clear") else tokens.bg_inset)
        if tokens.is_glass
        else (tokens.bg_group if not tokens.is_dark else "#151B24")
    )
    popup_bg = ("#FFFFFF" if not tokens.is_dark else "#1E2028") if tokens.is_glass else tokens.bg_group
    disabled_bg = "rgba(120,120,128,0.16)" if tokens.is_glass else ("#CBD5E1" if not tokens.is_dark else "#294158")
    disabled_fg = tokens.text_tertiary if tokens.is_glass else ("#64748B" if not tokens.is_dark else "#7D95AB")
    root_bg = "transparent" if tokens.is_glass else tokens.bg_window

    header_qss = (
        "QFrame#HeaderBar { background: transparent; border: none; }"
        if tokens.is_glass
        else f"QFrame#HeaderBar {{ background-color: {tokens.bg_header}; border-bottom: 1px solid {tokens.separator}; }}"
    )
    rail_qss = (
        "QFrame#NavRail { background: transparent; border: none; }"
        if tokens.is_glass
        else f"QFrame#NavRail {{ background-color: {tokens.bg_rail}; border-right: 1px solid {tokens.separator}; }}"
    )
    card_qss = (
        "QFrame#SteamCard, QFrame#SideStatusCard { background: transparent; border: none; }"
        if tokens.is_glass
        else (
            f"QFrame#SteamCard, QFrame#SideStatusCard {{ background-color: {tokens.bg_group}; "
            f"border: 1px solid {tokens.card_border}; border-radius: {card_radius}px; }}"
        )
    )
    mode_qss = (
        "QFrame#ModeCard { background: transparent; border: none; }"
        if tokens.is_glass
        else (
            f"QFrame#ModeCard {{ background-color: {tokens.bg_group}; border: 2px solid {tokens.card_border}; border-radius: 0px; }}"
            f"\nQFrame#ModeCard[active=\"true\"] {{ background-color: {tokens.accent_soft}; border: 2px solid {tokens.accent}; }}"
        )
    )
    nav_item_box_qss = (
        f"padding: 8px 12px;\n    border-radius: {nav_radius}px;\n    border: 1px solid transparent;"
        if tokens.is_glass
        else f"padding: 9px 14px;\n    border-radius: {nav_radius}px;\n    border: none;\n    border-left: 3px solid transparent;"
    )
    nav_checked_qss = (
        f"background-color: transparent; border: 1px solid transparent; color: {tokens.nav_active_text}; font-weight: 600;"
        if tokens.is_glass
        else (
            f"background-color: transparent; "
            f"border: none; border-left: 3px solid transparent; "
            f"color: {tokens.nav_active_text}; font-weight: 600;"
        )
    )
    log_border = "1px solid rgba(0,0,0,0.10)" if (tokens.is_glass and not tokens.is_dark) else f"1px solid {tokens.separator}"

    thumb_border = "rgba(0,0,0,0.18)" if not tokens.is_dark else "rgba(255,255,255,0.28)"
    if tokens.is_glass:
        slider_qss = f"""
QSlider#SteamRange::groove:horizontal {{
    height: 4px;
    background: {tokens.slider_track};
    border: none;
    border-radius: 2px;
}}
QSlider#SteamRange::sub-page:horizontal {{
    background: {tokens.accent};
    border-radius: 2px;
}}
QSlider#SteamRange::handle:horizontal {{
    background: #FFFFFF;
    border: 1px solid {thumb_border};
    width: 16px;
    height: 16px;
    margin: -7px 0;
    border-radius: 9px;
}}
QLabel#SliderVal {{
    background-color: {tokens.bg_inset};
    border: none;
    border-radius: 7px;
    padding: 3px 6px;
    color: {tokens.text_primary};
    font-weight: 600;
    font-family: "Cascadia Mono", Consolas, monospace;
    font-size: 11px;
}}
"""
        row_qss = f"""
QWidget#SettingRow {{ background: transparent; border: none; }}
QLabel#RowTitle {{ font-size: 13px; font-weight: 500; color: {tokens.text_primary}; }}
QLabel#RowSub {{ font-size: 11px; color: {tokens.text_secondary}; }}
"""
        card_lbl_qss = f"""
QLabel#CardTitle {{ font-size: 14px; font-weight: 700; color: {tokens.text_primary}; padding-bottom: 1px; }}
QLabel#CardSubtitle {{ font-size: 12px; color: {tokens.text_secondary}; padding-bottom: 6px; }}
QLabel#ModeBadge {{ background-color: {tokens.accent_soft}; color: {tokens.accent_text}; border: none; border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QLabel#ModeTitle {{ font-size: 15px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#ModeBullet {{ color: {tokens.text_secondary}; font-size: 12px; }}
QLabel#SideTitleL, QLabel#SideTitleR {{ font-size: 15px; font-weight: 700; color: {tokens.text_primary}; }}
"""
    else:
        slider_qss = f"""
QSlider#SteamRange::groove:horizontal {{
    height: 6px;
    background: {tokens.bg_inset};
    border: 1px solid {tokens.slider_track};
    border-radius: 0px;
}}
QSlider#SteamRange::sub-page:horizontal {{
    background: {tokens.accent};
    border-radius: 0px;
}}
QSlider#SteamRange::handle:horizontal {{
    background: #FFFFFF;
    border: 2px solid {tokens.accent};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}}
QLabel#SliderVal {{
    background-color: {tokens.bg_inset};
    border: 1px solid {tokens.card_border};
    border-radius: 2px;
    padding: 3px 6px;
    color: {tokens.accent_text};
    font-weight: 600;
}}
"""
        row_qss = f"""
QWidget#SettingRow {{ background-color: {tokens.bg_inset}; border: 1px solid {tokens.separator}; border-radius: 0px; }}
QLabel#RowTitle {{ font-size: 13px; font-weight: 600; color: {tokens.text_primary}; }}
QLabel#RowSub {{ font-size: 11px; color: {tokens.text_secondary}; }}
"""
        card_lbl_qss = f"""
QLabel#CardTitle {{ font-size: 15px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#CardSubtitle {{ font-size: 12px; color: {tokens.text_secondary}; }}
QLabel#ModeBadge {{ background-color: {tokens.accent_soft}; color: {tokens.accent_text}; border: 1px solid {tokens.card_border}; border-radius: 2px; padding: 2px 8px; font-size: 11px; font-weight: 700; }}
QLabel#ModeTitle {{ font-size: 15px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#ModeBullet {{ color: {tokens.text_secondary}; font-size: 12px; }}
QLabel#SideTitleL {{ font-size: 15px; font-weight: 700; color: {tokens.cyan_l}; }}
QLabel#SideTitleR {{ font-size: 15px; font-weight: 700; color: {tokens.coral_r}; }}
"""

    qss = f"""
QMainWindow, QWidget#RootWindow {{
    background: {root_bg};
    color: {tokens.text_primary};
    font-family: {font_stack};
    font-size: 13px;
}}
QFrame#HeaderBar, QFrame#NavRail, QWidget#MacToolbar, QScrollArea, QMenu {{
    color: {tokens.text_primary};
    font-family: {font_stack};
    font-size: 13px;
}}
QWidget#ContentCol, QWidget#MacToolbar {{
    background: transparent;
}}
QLabel {{
    color: {tokens.text_primary};
    background: transparent;
}}
{header_qss}
{rail_qss}
QPushButton#NavItem {{
    text-align: left;
    {nav_item_box_qss}
    color: {tokens.text_secondary};
    background-color: transparent;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#NavItem:hover {{
    background-color: {tokens.bg_hover};
    color: {tokens.text_primary};
}}
QPushButton#NavItem:checked {{
    {nav_checked_qss}
}}
QPushButton#NavItem:checked:hover {{
    background-color: transparent;
}}
{card_qss}
{mode_qss}
{card_lbl_qss}
{row_qss}
{slider_qss}
QLabel#SideDotL {{ font-size: 10px; color: {tokens.cyan_l}; padding-right: 2px; }}
QLabel#SideDotR {{ font-size: 10px; color: {tokens.coral_r}; padding-right: 2px; }}
QLabel#SideMeta {{ color: {tokens.text_primary}; font-size: 12px; }}
QLabel#SidePkt {{ color: {tokens.text_secondary}; font-size: 11px; font-family: "Cascadia Mono", Consolas, monospace; }}
QLabel#PreviewTitle {{ font-size: 13px; font-weight: 600; color: {tokens.text_primary}; }}
QLabel#PreviewSub {{ font-size: 11px; color: {tokens.text_secondary}; }}
QLabel#HdrTitle {{ font-size: 15px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#HdrSub {{ font-size: 11px; color: {tokens.text_secondary}; }}
QLabel#MacTitle {{ font-size: 22px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#SbBrandTitle {{ font-size: 13px; font-weight: 700; color: {tokens.text_primary}; }}
QLabel#SbBrandSub {{ font-size: 10.5px; color: {tokens.text_secondary}; }}
QLabel#NavSecLbl {{ color: {tokens.text_tertiary}; font-size: 11px; font-weight: 700; padding: {("2px 10px 4px 10px" if tokens.is_glass else "2px 16px 6px 16px")}; }}
QLabel#GuideTip {{ color: {tokens.text_secondary}; font-size: 12px; line-height: 1.55; }}
QFrame#GuideSep {{ background-color: {tokens.separator}; border: none; }}
QLabel#BackendErrBanner {{ background-color: {tokens.danger_bg}; color: {tokens.danger_text}; border: 1px solid {tokens.danger_border}; border-radius: {8 if tokens.is_glass else 0}px; padding: 10px; }}
QLabel#HdrModePill {{ background-color: {tokens.accent_soft}; color: {tokens.accent_text}; border: 1px solid {tokens.card_border}; border-radius: 2px; padding: 4px 11px; font-size: 12px; font-weight: 600; }}
QLabel#MacModePill {{ background-color: {tokens.accent_soft}; color: {tokens.accent_text}; border: none; border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600; }}
QPushButton#LangSwitchBtn {{ background-color: {("rgba(120,120,128,0.16)" if tokens.is_glass else tokens.bg_inset)}; color: {tokens.text_primary}; border: {("none" if tokens.is_glass else f"1px solid {tokens.card_border}")}; border-radius: {11 if tokens.is_glass else 2}px; padding: 4px 10px; font-size: 11.5px; font-weight: 600; }}
QPushButton#LangSwitchBtn:hover {{ background-color: {tokens.bg_hover}; }}
QLabel#AdminOkPill {{ background-color: {"rgba(48,209,88,0.16)" if tokens.is_dark else "rgba(22,163,74,0.14)"}; color: {tokens.success if tokens.is_dark else "#15803D"}; border: none; border-radius: {11 if tokens.is_glass else 2}px; padding: 4px 10px; font-size: {11.5 if tokens.is_glass else 12}px; font-weight: 600; }}
QPushButton#AdminWarnPill {{ background-color: {"rgba(255,159,10,0.16)" if tokens.is_dark else ("rgba(217,119,6,0.18)" if (tokens.is_glass and tokens.glass_variant == "clear") else "rgba(217,119,6,0.13)")}; color: {tokens.warning if tokens.is_dark else "#92400E"}; border: 1px solid {"rgba(255,159,10,0.35)" if tokens.is_dark else ("rgba(180,83,9,0.40)" if (tokens.is_glass and tokens.glass_variant == "clear") else "rgba(180,83,9,0.28)")}; border-radius: {11 if tokens.is_glass else 2}px; padding: 4px 10px; font-size: {11.5 if tokens.is_glass else 12}px; font-weight: 600; }}
QLabel#AppearanceSummary {{ color: {tokens.accent_text}; font-weight: 600; font-size: 12px; }}
QPushButton#SegBtn {{
    border: 1px solid transparent;
    border-radius: {6 if tokens.is_glass else 1}px;
    padding: 5px 12px;
    color: {"#303034" if (tokens.is_glass and not tokens.is_dark) else tokens.text_secondary};
    background: transparent;
    font-weight: 500;
    font-size: 12px;
}}
QPushButton#SegBtn:hover {{
    color: {tokens.text_primary};
}}
QPushButton#SegBtn:checked {{
    color: {tokens.seg_active_text};
    background: transparent;
    border: 1px solid transparent;
    font-weight: 600;
}}
QPushButton[class="SteamPrimary"] {{
    background-color: {tokens.accent};
    color: #FFFFFF;
    border: none;
    border-radius: {btn_radius}px;
    padding: 7px 16px;
    font-weight: 600;
}}
QPushButton[class="SteamPrimary"]:hover {{
    background-color: {tokens.accent_hover};
}}
QPushButton[class="SteamPrimary"]:disabled {{
    background-color: {tokens.accent_soft if tokens.is_glass else disabled_bg};
    color: {tokens.accent_text if tokens.is_glass else disabled_fg};
    border: none;
}}
QPushButton[class="SteamSecondary"] {{
    background-color: {sec_bg};
    color: {tokens.text_primary};
    border: 1px solid {sec_border};
    border-radius: {btn_radius}px;
    padding: 6px 14px;
    font-weight: 500;
}}
QPushButton[class="SteamSecondary"]:hover {{
    background-color: {sec_hover};
}}
QPushButton[class="SteamDanger"] {{
    background-color: {tokens.danger_bg};
    color: {tokens.danger_text};
    border: 1px solid {tokens.danger_border};
    border-radius: {btn_radius}px;
    padding: 6px 14px;
    font-weight: 600;
}}
QPushButton[class="SteamDanger"]:hover {{
    background-color: {tokens.danger};
    color: #FFFFFF;
    border-color: {tokens.danger};
}}
QComboBox {{
    background-color: {combo_bg};
    color: {tokens.text_primary};
    border: 1px solid {tokens.separator};
    border-radius: {btn_radius}px;
    padding: 5px 12px;
    min-width: 150px;
}}
QComboBox:hover {{
    border-color: {tokens.accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {popup_bg};
    color: {tokens.text_primary};
    border: 1px solid {tokens.separator};
    border-radius: {8 if tokens.is_glass else 0}px;
    selection-background-color: {tokens.accent};
    selection-color: #FFFFFF;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {sb_handle};
    border-radius: 4px;
    min-height: 26px;
}}
QScrollBar::handle:vertical:hover {{
    background: {sb_handle_hover};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QPlainTextEdit#LogConsole {{
    background-color: {tokens.log_bg};
    color: {tokens.text_primary};
    border: {log_border};
    border-radius: {10 if tokens.is_glass else 0}px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 10px;
}}
QMenu {{
    background-color: {popup_bg};
    color: {tokens.text_primary};
    border: 1px solid {tokens.separator};
    border-radius: {10 if tokens.is_glass else 0}px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 18px;
    border-radius: {6 if tokens.is_glass else 0}px;
}}
QMenu::item:selected {{
    background-color: {tokens.accent};
    color: #FFFFFF;
}}
QMenu::separator {{
    height: 1px;
    background: {tokens.separator};
    margin: {("5px 10px" if tokens.is_glass else "4px 8px")};
}}
QMenu#TrayMenu {{
    background: transparent;
    border: none;
    padding: {("6px" if tokens.is_glass else "5px 1px")};
}}
QMenu#TrayMenu::item {{
    padding: {("6px 24px 6px 10px" if tokens.is_glass else "7px 26px 7px 12px")};
    margin: {("1px 0px" if tokens.is_glass else "0px")};
    border-radius: {6 if tokens.is_glass else 0}px;
    border-left: {("none" if tokens.is_glass else "3px solid transparent")};
}}
QMenu#TrayMenu::item:selected {{
    background-color: {tokens.accent};
    color: #FFFFFF;
    border-left: {("none" if tokens.is_glass else f"3px solid {'#7DD3FC' if tokens.is_dark else '#0369A1'}")};
}}
QMenu#TrayMenu::icon {{
    padding-left: {("6px" if tokens.is_glass else "8px")};
}}
QMenu#TrayMenu::separator {{
    height: 1px;
    background: {tokens.separator};
    margin: {("5px 10px" if tokens.is_glass else "4px 10px")};
}}
"""
    _QSS_CACHE[qss_key] = qss
    return qss


STEAM_STYLESHEET = build_theme_stylesheet(get_theme_tokens("steam", "dark", "clear"))


def get_theme_stylesheet(theme: str, color_mode: str = "dark", glass_variant: str = "clear") -> str:
    return build_theme_stylesheet(get_theme_tokens(theme, color_mode, glass_variant))
