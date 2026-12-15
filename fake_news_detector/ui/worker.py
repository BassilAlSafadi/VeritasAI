"""Runs a fact check on a background thread so the window stays responsive."""

from __future__ import annotations

import asyncio
import logging

from PySide6.QtCore import QThread, Signal

from fake_news_detector.agent import open_checker
from fake_news_detector.config import Settings

log = logging.getLogger("fake_news_detector.ui")


class CheckWorker(QThread):
    status = Signal(str)  # one plain line for the loading screen
    done = Signal(object)  # FactCheck
    error = Signal(str)
    cancelled = Signal()

    def __init__(self, settings: Settings, text: str = "", url: str = "", parent=None):
        super().__init__(parent)
        self._settings, self._text, self._url = settings, text, url
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._cancel_requested = False

    def cancel(self) -> None:
        self._cancel_requested = True
        loop, task = self._loop, self._task
        if loop and task:
            loop.call_soon_threadsafe(task.cancel)

    def run(self) -> None:
        try:
            asyncio.run(self._main())
        except asyncio.CancelledError:
            self.cancelled.emit()
        except Exception as exc:  # shown in the window, never swallowed silently
            log.exception("fact check crashed")
            self.error.emit(str(exc) or exc.__class__.__name__)

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        async with open_checker(self._settings) as checker:
            self._task = asyncio.create_task(checker.check(self._text, self._url, self.status.emit))
            if self._cancel_requested:
                self._task.cancel()
            result = await self._task
        self.done.emit(result)
