"""
main.py — Entry point for Mappa.

Boots the Textual app and the context kernel.
"""

from __future__ import annotations

import os
import sys


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    return value in {"1", "true", "yes", "on"}


def run() -> None:
    """Main entry point."""
    # Ensure we're on Linux (or WSL / macOS for dev)
    if sys.platform.startswith("win") and "WSL_DISTRO_NAME" not in os.environ:
        print("Mappa requires Linux or WSL2.")
        sys.exit(1)

    from mappa.tui.app import MappaApp
    app = MappaApp(ansi_color=True)
    # Some terminals paint an opaque black alternate screen even when widget
    # backgrounds are transparent. Inline mode preserves terminal background.
    app.run(inline=_env_bool("MAPPA_INLINE", True))


if __name__ == "__main__":
    run()
