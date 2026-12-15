"""The main window: paste a story, watch the loading animation, read the verdict and its sources."""

from __future__ import annotations

import re

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fake_news_detector.config import Settings
from fake_news_detector.schemas import FactCheck, Verdict

from . import theme
from .widgets import Background, ClaimCard, GradientTitle, Spinner, VerdictRing, card, pill, rich_label, sources_html
from .worker import CheckWorker

EXAMPLES = (
    "The Great Wall of China is visible from the Moon with the naked eye.",
    "Water boils at 100 °C at sea level.",
    "Humans only use 10% of their brains.",
)
_URL = re.compile(r"^https?://\S+$")


def _button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def setup_problem(settings: Settings) -> str:
    if not (settings.gemini_api_key or settings.groq_api_key):
        return "GEMINI_API_KEY is missing. Add it to the .env file next to pyproject.toml, then restart the app."
    if not settings.can_search:
        return ("No search key (TAVILY_API_KEY or EXA_API_KEY) is set, so the agent cannot look anything up and "
                "every claim will come back unverified.")
    return ""


# ── pages ────────────────────────────────────────────────────────────────────


class InputPage(QWidget):
    def __init__(self, settings: Settings):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(70, 40, 70, 40)
        layout.setSpacing(14)

        layout.addWidget(GradientTitle("Veritas", 56))
        subtitle = _label("Paste a news story, a claim or a link. An AI fact-checker searches the web and tells "
                          "you whether it holds up, and which sources say so.", "Subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        layout.addSpacing(10)

        problem = setup_problem(settings)
        if problem:
            layout.addWidget(_label(problem, "Warning"))

        box = card()
        inner = QVBoxLayout(box)
        inner.setContentsMargins(22, 22, 22, 18)
        inner.setSpacing(12)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("Paste the news here…\n\nor a link such as https://example.org/story")
        self.editor.setMinimumHeight(220)
        inner.addWidget(self.editor, 1)

        row = QHBoxLayout()
        self.counter = _label("0 characters  ·  Ctrl+Enter to check", "Hint", wrap=False)
        row.addWidget(self.counter)
        row.addStretch(1)
        self.check = _button("Check the facts  ✦", "Primary")
        self.check.setEnabled(False)
        row.addWidget(self.check)
        inner.addLayout(row)
        layout.addWidget(box, 1)

        examples = QHBoxLayout()
        examples.setSpacing(8)
        examples.addWidget(_label("Try:", "Hint", wrap=False))
        for text in EXAMPLES:
            chip = _button(text if len(text) < 48 else text[:45] + "…", "Chip")
            chip.setToolTip(text)
            chip.clicked.connect(lambda _=False, t=text: self.editor.setPlainText(t))
            examples.addWidget(chip)
        examples.addStretch(1)
        layout.addLayout(examples)

        self._can_run = bool(settings.gemini_api_key or settings.groq_api_key)
        self.editor.textChanged.connect(self._changed)

    def _changed(self) -> None:
        text = self.editor.toPlainText().strip()
        kind = "link" if _URL.match(text) else f"{len(text):,} characters"
        self.counter.setText(f"{kind}  ·  Ctrl+Enter to check")
        self.check.setEnabled(self._can_run and bool(text))


class LoadingPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 40, 60, 60)
        layout.setSpacing(18)
        layout.addStretch(2)
        self.spinner = Spinner(250)
        layout.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(16)
        self.status = _label("Getting ready…", "Status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status)
        hint = _label("Searching the web and weighing the evidence. This usually takes under a minute.", "Muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        layout.addSpacing(10)
        self.cancel = _button("Cancel", "Ghost")
        layout.addWidget(self.cancel, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)

        self._effect = QGraphicsOpacityEffect(self.status)
        self.status.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self, duration=450)

    def set_status(self, text: str) -> None:
        self.status.setText(text)
        self._fade.stop()
        self._fade.setStartValue(0.2)
        self._fade.setEndValue(1.0)
        self._fade.start()


class ResultPage(QWidget):
    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 24, 0, 0)
        outer.setSpacing(8)
        top = QHBoxLayout()
        top.setContentsMargins(60, 0, 60, 0)
        self.again = _button("←  Check another story", "Ghost")
        top.addWidget(self.again)
        top.addStretch(1)
        outer.addLayout(top)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self._scroll, 1)

    def show_result(self, result: FactCheck) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(60, 10, 60, 40)
        layout.setSpacing(16)

        # The verdict.
        style = theme.VERDICTS[result.verdict]
        if result.error:
            headline, color, icon, summary = "Couldn't check this", theme.ERROR_COLOR, "!", result.error
        elif not result.claims:
            headline, color, icon = "Nothing to check", style.color, "?"
            summary = result.summary or "No factual claims were found. The text may be opinion rather than news."
        else:
            headline, color, icon, summary = style.headline, style.color, style.icon, result.summary

        hero = card()
        row = QHBoxLayout(hero)
        row.setContentsMargins(28, 24, 32, 24)
        row.setSpacing(28)
        ring = VerdictRing(200)
        row.addWidget(ring, 0, Qt.AlignmentFlag.AlignVCenter)
        side = QVBoxLayout()
        side.setSpacing(10)
        side.addStretch(1)
        side.addWidget(_label("FINAL VERDICT", "Section"))
        title = _label(headline)
        title.setStyleSheet(f"font-size: 38px; font-weight: 800; color: {color};")
        side.addWidget(title)
        text = _label(summary)
        text.setStyleSheet("font-size: 15px;")
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        side.addWidget(text)
        if result.claims:
            counts: dict[Verdict, int] = {}
            for claim in result.claims:
                counts[claim.verdict] = counts.get(claim.verdict, 0) + 1
            chips = QHBoxLayout()
            chips.setSpacing(8)
            for verdict, verdict_style in theme.VERDICTS.items():
                if counts.get(verdict):
                    chips.addWidget(pill(f"{counts[verdict]}  {verdict_style.label}", verdict_style.color))
            sources = len(result.sources)
            chips.addWidget(pill(f"{sources} source{'s' if sources != 1 else ''}", "#c4b5fd"))
            chips.addStretch(1)
            side.addLayout(chips)
        side.addStretch(1)
        row.addLayout(side, 1)
        layout.addWidget(hero)

        # Each claim with the evidence that decided it.
        numbers = {s.url: i for i, s in enumerate(result.sources, 1)}
        if result.claims:
            layout.addSpacing(6)
            layout.addWidget(_label(f"CLAIMS CHECKED  ·  {len(result.claims)}", "Section"))
            for claim in result.claims:
                layout.addWidget(ClaimCard(claim, numbers))

        # Every source the verdict rests on.
        if result.sources:
            layout.addSpacing(6)
            layout.addWidget(_label("SOURCES BEHIND THIS VERDICT", "Section"))
            box = card()
            inner = QVBoxLayout(box)
            inner.setContentsMargins(22, 16, 22, 16)
            label = rich_label(f'<div style="line-height:160%;">{sources_html(result.sources)}</div>', 14)
            inner.addWidget(label)
            layout.addWidget(box)

        layout.addStretch(1)
        self._scroll.setWidget(body)  # replaces (and deletes) the previous result
        self._scroll.verticalScrollBar().setValue(0)
        ring.set_verdict(color, icon)


# ── window ───────────────────────────────────────────────────────────────────


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Veritas · Fake News Detector")
        self.resize(1120, 800)
        self.setMinimumSize(900, 660)

        background = Background()
        self.setCentralWidget(background)
        layout = QVBoxLayout(background)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.input = InputPage(settings)
        self.loading = LoadingPage()
        self.result = ResultPage()
        for page in (self.input, self.loading, self.result):
            self.stack.addWidget(page)

        self.input.check.clicked.connect(self.start)
        QShortcut(QKeySequence("Ctrl+Return"), self.input.editor, activated=self.start)
        self.loading.cancel.clicked.connect(self.cancel)
        self.result.again.clicked.connect(lambda: self.show_page(self.input))
        self._worker: CheckWorker | None = None
        self._fade: QPropertyAnimation | None = None

    def show_page(self, page: QWidget) -> None:
        self.stack.setCurrentWidget(page)
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self, duration=380,
                                        easingCurve=QEasingCurve.Type.OutCubic)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.finished.connect(lambda: page.setGraphicsEffect(None))
        self._fade.start()

    def start(self) -> None:
        if not self.input.check.isEnabled() or self._worker is not None:
            return
        raw = self.input.editor.toPlainText().strip()
        is_url = bool(_URL.match(raw))
        worker = CheckWorker(self.settings, text="" if is_url else raw, url=raw if is_url else "")
        worker.status.connect(lambda text: worker is self._worker and self.loading.set_status(text))
        worker.done.connect(lambda result: self._finished(worker, result))
        worker.error.connect(lambda message: self._finished(
            worker, FactCheck(verdict=Verdict.UNVERIFIED, summary="", error=f"Something went wrong: {message}")))
        worker.cancelled.connect(lambda: self._stopped(worker))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker

        self.loading.cancel.setEnabled(True)
        self.loading.cancel.setText("Cancel")
        self.loading.set_status("Getting ready…")
        self.loading.spinner.start()
        self.show_page(self.loading)
        worker.start()

    def cancel(self) -> None:
        if self._worker:
            self.loading.cancel.setEnabled(False)
            self.loading.cancel.setText("Cancelling…")
            self._worker.cancel()

    def _finished(self, worker: CheckWorker, result: FactCheck) -> None:
        if worker is not self._worker:
            return
        self._worker = None
        self.loading.spinner.stop()
        self.result.show_result(result)
        self.show_page(self.result)

    def _stopped(self, worker: CheckWorker) -> None:
        if worker is self._worker:
            self._worker = None
            self.loading.spinner.stop()
            self.show_page(self.input)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._worker:
            worker, self._worker = self._worker, None
            worker.cancel()
            worker.wait(5000)
        super().closeEvent(event)
