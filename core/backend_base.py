"""Strategy interface for virtual controller output backends."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol, runtime_checkable

from .jc2_packets import ParsedSideFrame


@runtime_checkable
class ControllerBackend(Protocol):
    """Protocol implemented by every TwinBridge virtual output backend (e.g., Joy-Con 1, Xbox 360 Pro)."""

    def on_frame(self, frame: ParsedSideFrame) -> None:
        """Handle a parsed input frame from either the left ('L') or right ('R') controller."""
        ...

    def on_connect(self, side: str, client: Any, loop: asyncio.AbstractEventLoop, addr: str) -> None:
        """Notify the backend that one side connected over BLE."""
        ...

    def on_disconnect(self, side: str, addr: str) -> None:
        """Notify the backend that one side disconnected."""
        ...

    def close(self) -> None:
        """Release all virtual controller devices and background resources."""
        ...


__all__ = ["ControllerBackend"]
