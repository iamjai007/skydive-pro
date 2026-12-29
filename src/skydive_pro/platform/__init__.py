"""Platform adapter factory for Skydive Pro."""

from __future__ import annotations

import sys

from .base import DesktopAdapter
from .fake_adapter import FakeDesktopAdapter


def create_desktop_adapter(use_fake: bool = False) -> DesktopAdapter:
    """Create the appropriate native adapter for the current host OS."""
    if use_fake:
        return FakeDesktopAdapter()
    if sys.platform == "win32":
        from .win32_adapter import Win32DesktopAdapter

        return Win32DesktopAdapter()
    if sys.platform == "darwin":
        from .darwin_adapter import DarwinDesktopAdapter

        return DarwinDesktopAdapter()
    raise RuntimeError(
        f"Unsupported desktop platform '{sys.platform}'. Use Preview/Demo mode with the offline fixture adapter."
    )


__all__ = ["DesktopAdapter", "FakeDesktopAdapter", "create_desktop_adapter"]
