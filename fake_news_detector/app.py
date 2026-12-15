"""Start the desktop app.

    uv run veritas
    uv run python -m fake_news_detector

Needs GEMINI_API_KEY in .env (next to pyproject.toml) or in the shell.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from fake_news_detector.config import Settings, load_env_file
from fake_news_detector.ui.theme import STYLESHEET
from fake_news_detector.ui.window import MainWindow


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    load_env_file()
    app = QApplication(sys.argv)
    app.setApplicationName("Veritas")
    font = QFont("Segoe UI")
    font.setPixelSize(14)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)
    window = MainWindow(Settings.from_env())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
