"""
tui/theme.py — Colour tokens and Textual CSS variables for Mappa.

All colour constants are defined here. Widget code imports from this module.
Never hardcode hex values in widget code.
"""

# ── Palette ──────────────────────────────────────────────────────────────────

BG_BASE = "#0A0C0F"
BG_PANEL = "#0F1217"
BG_RAISED = "#141920"
BG_OVERLAY = "#1A1F29"

BORDER_DIM = "#1E2530"
BORDER_MID = "#2D3748"
BORDER_HI = "#3D4A5C"

ACCENT_CYAN = "#00D4FF"
ACCENT_GREEN = "#00FF88"
ACCENT_AMBER = "#FFB020"
ACCENT_RED = "#FF4560"
ACCENT_VIOLET = "#8B5CF6"

TEXT_PRIMARY = "#E2E8F0"
TEXT_SECONDARY = "#8899AA"
TEXT_DIM = "#4A5568"
TEXT_INVERSE = "#0A0C0F"

SYNTAX_CMD = "#79C0FF"
SYNTAX_PATH = "#A5D6A7"
SYNTAX_PID = "#FFD54F"
SYNTAX_USER = "#CE93D8"
SYNTAX_TIME = "#80DEEA"


# ── Textual CSS ───────────────────────────────────────────────────────────────

MAPPA_CSS = f"""
Screen {{
    background: {BG_BASE};
    color: {TEXT_PRIMARY};
    padding: 0 !important;
    margin: 0 !important;
    border: none !important;
    outline: none !important;
    overflow: hidden;
    width: 100% !important;
    height: 100% !important;
    layout: vertical;
}}

App {{
    background: {BG_BASE};
    color: {TEXT_PRIMARY};
    padding: 0 !important;
    margin: 0 !important;
    border: none !important;
    outline: none !important;
    width: 100% !important;
    height: 100% !important;
}}

Container, Vertical, Horizontal {{
    background: {BG_PANEL};
    border: none;
    outline: none;
    padding: 0;
    margin: 0;
}}

Screen > * {{
    width: 100% !important;
    border: none !important;
    outline: none !important;
    padding: 0 !important;
    margin: 0 !important;
}}

/* ── Header ── */
#header-bar {{
    width: 100%;
    height: 1;
    background: {BG_PANEL};
    color: {TEXT_SECONDARY};
    border-bottom: solid {BORDER_DIM};
    padding: 0 1;
    layout: horizontal;
}}

/* ── Alert Notification ── */
#alert-notification {{
    width: 100%;
    height: 1;
    background: {BG_PANEL};
    color: {ACCENT_RED};
    border-bottom: solid {ACCENT_RED};
    padding: 0 1;
    display: none;
}}

/* ── Layout ── */
#main-content {{
    width: 100%;
    height: 1fr;
    layout: horizontal;
    background: {BG_PANEL};
    padding: 0;
    margin: 0;
}}

/* ── Sidebar ── */
#sidebar {{
    width: 18;
    height: 100%;
    background: {BG_PANEL};
    border-right: solid {BORDER_DIM};
    padding: 1 1;
}}

/* ── Primary pane ── */
#primary-pane {{
    width: 1fr;
    height: 100%;
    background: {BG_PANEL};
    overflow: hidden auto;
    padding: 0;
    margin: 0;
}}

/* ── Context pane ── */
#context-pane-container {{
    width: 30;
    height: 100%;
    background: {BG_PANEL};
    border-left: solid {BORDER_DIM};
    padding: 0 1;
    overflow: hidden auto;
}}

/* ── Status bar ── */
#status-bar {{
    width: 100%;
    height: 1;
    background: {BG_PANEL};
    color: {TEXT_DIM};
    border-top: solid {BORDER_DIM};
    padding: 0 1;
}}

/* ── Splash ── */
#splash {{
    background: {BG_BASE};
    align: center middle;
    height: 100%;
    width: 100%;
}}

#splash > Static {{
    text-align: center;
    width: 100%;
}}

#splash-logo {{
    color: {ACCENT_CYAN};
}}

#splash-tagline {{
    color: {TEXT_DIM};
}}

#splash-bar {{
    width: 50%;
    color: {ACCENT_CYAN};
    margin: 1 0;
}}

#splash-label {{
    color: {TEXT_DIM};
}}
"""


# ── Sparkline helper ──────────────────────────────────────────────────────────

SPARK_CHARS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float], width: int = 20) -> str:
    """Render a sparkline string from a list of 0–100 values."""
    if not values:
        return "─" * width
    # Pad / truncate to width
    vals = list(values)[-width:]
    while len(vals) < width:
        vals.insert(0, 0.0)
    result = []
    for v in vals:
        idx = min(int(v / 100 * len(SPARK_CHARS)), len(SPARK_CHARS) - 1)
        result.append(SPARK_CHARS[idx])
    return "".join(result)


def bar_blocks(percent: float, width: int = 6) -> str:
    """Render a block bar e.g. ████░░ for 66%."""
    filled = int(percent / 100 * width)
    return "█" * filled + "░" * (width - filled)


def color_for_cpu(pct: float) -> str:
    if pct >= 90:
        return ACCENT_RED
    if pct >= 70:
        return ACCENT_AMBER
    return ACCENT_GREEN


def color_for_tokens(tokens: int) -> str:
    if tokens > 800:
        return ACCENT_RED
    if tokens > 500:
        return ACCENT_AMBER
    return ACCENT_GREEN
