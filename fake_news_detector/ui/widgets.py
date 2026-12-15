"""Custom-painted widgets: background, gradient title, loading spinner, score gauge and result cards."""

from __future__ import annotations

import html
import math
import time

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from fake_news_detector.schemas import ClaimResult, Evidence, Source

from . import theme


def _font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont("Segoe UI Variable Display")
    font.setFamilies(["Segoe UI Variable Display", "Segoe UI", "Inter", "Helvetica Neue", "Arial"])
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


class Background(QWidget):
    """Deep violet gradient with blurred colour blobs."""

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0, QColor(theme.BG_TOP))
        base.setColorAt(1, QColor(theme.BG_BOTTOM))
        p.fillRect(self.rect(), base)
        for color, fx, fy, fr in theme.BLOBS:
            center, radius = QPointF(fx * w, fy * h), fr * w
            glow = QRadialGradient(center, radius)
            c = QColor(color)
            c.setAlphaF(0.30)
            glow.setColorAt(0, c)
            c.setAlphaF(0.0)
            glow.setColorAt(1, c)
            p.setBrush(glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(center, radius, radius)


class GradientTitle(QWidget):
    """Text filled with the brand gradient."""

    def __init__(self, text: str, size: int = 40, parent: QWidget | None = None):
        super().__init__(parent)
        self._text = text
        self._font = _font(size, QFont.Weight.ExtraBold)
        self.setMinimumHeight(int(size * 1.35))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        p.setFont(self._font)
        width = p.fontMetrics().horizontalAdvance(self._text)
        x = (self.width() - width) / 2
        path.addText(x, self.height() * 0.78, self._font, self._text)
        gradient = QLinearGradient(x, 0, x + width, 0)
        for i, color in enumerate(theme.ACCENT):
            gradient.setColorAt(i / (len(theme.ACCENT) - 1), QColor(color))
        p.fillPath(path, gradient)


class Spinner(QWidget):
    """Three counter-rotating gradient rings around a pulsing core, with the elapsed time inside."""

    def __init__(self, size: int = 220, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._started = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)

    def start(self) -> None:
        self._started = time.monotonic()
        self._timer.start(16)

    def stop(self) -> None:
        self._timer.stop()

    def paintEvent(self, _event) -> None:
        t = time.monotonic() - self._started
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        size = min(self.width(), self.height())

        # Pulsing glow in the middle.
        pulse = 0.5 + 0.5 * math.sin(t * 2.4)
        glow = QRadialGradient(c, size * 0.32)
        glow.setColorAt(0, QColor(236, 72, 153, int(90 + 70 * pulse)))
        glow.setColorAt(1, QColor(139, 92, 246, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, size * 0.32, size * 0.32)

        rings = (  # radius fraction, width, speed (deg/s), arc span, colours
            (0.45, 9, 220, 250, ("#8b5cf6", "#ec4899")),
            (0.36, 7, -300, 200, ("#06b6d4", "#22c55e")),
            (0.27, 5, 420, 140, ("#f97316", "#facc15")),
        )
        for frac, width, speed, span, (a, b) in rings:
            r = size * frac
            rect = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
            track = QPen(QColor(255, 255, 255, 18), width)
            p.setPen(track)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(rect)
            angle = (t * speed) % 360
            gradient = QConicalGradient(c, -angle)
            gradient.setColorAt(0.0, QColor(a))
            gradient.setColorAt(span / 360, QColor(b))
            gradient.setColorAt(min(1.0, span / 360 + 0.001), QColor(0, 0, 0, 0))
            pen = QPen(QBrush(gradient), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, int(-angle * 16), int(-span * 16))

        # Orbiting dots on the outer ring.
        for i in range(3):
            phase = t * 1.6 + i * 2 * math.pi / 3
            r = size * 0.45
            dot = QPointF(c.x() + r * math.cos(phase), c.y() + r * math.sin(phase))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 220))
            p.drawEllipse(dot, 3.5, 3.5)

        elapsed = int(t)
        p.setPen(QColor(theme.TEXT))
        p.setFont(_font(int(size * 0.13), QFont.Weight.Bold))
        p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignCenter,
                   f"{elapsed // 60}:{elapsed % 60:02d}")


class VerdictRing(QWidget):
    """A glowing ring in the verdict's colour that sweeps closed, with the verdict's icon inside."""

    def __init__(self, size: int = 210, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color = QColor(theme.MUTED)
        self._icon = "?"
        self._sweep = 0.0
        self._animation = QVariantAnimation(self, duration=1200, easingCurve=QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_value)

    def _on_value(self, value) -> None:
        self._sweep = float(value)
        self.update()

    def set_verdict(self, color: str, icon: str) -> None:
        self._color, self._icon = QColor(color), icon
        self._animation.stop()
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.start()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height())
        width = size * 0.075
        r = size / 2 - width * 1.2
        c = QPointF(self.width() / 2, self.height() / 2)
        rect = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)

        fill = QRadialGradient(c, r)
        inner = QColor(self._color)
        inner.setAlpha(int(70 * self._sweep))
        fill.setColorAt(0, inner)
        inner.setAlpha(0)
        fill.setColorAt(1, inner)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawEllipse(c, r, r)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 28), width))
        p.drawEllipse(rect)
        span = int(-360 * 16 * self._sweep)
        glow = QColor(self._color)
        glow.setAlpha(70)
        p.setPen(QPen(glow, width * 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90 * 16, span)
        p.setPen(QPen(self._color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90 * 16, span)

        p.setPen(self._color)
        p.setFont(_font(int(size * 0.34), QFont.Weight.Black))
        p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignCenter, self._icon)


def card(parent: QWidget | None = None) -> QFrame:
    frame = QFrame(parent)
    frame.setObjectName("Card")
    return frame


def pill(text: str, color: str, size: int = 13) -> QLabel:
    c = QColor(color)
    label = QLabel(text)
    label.setStyleSheet(
        f"background: rgba({c.red()},{c.green()},{c.blue()},0.18); color: {color};"
        f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},0.55); border-radius: 11px;"
        f"padding: 3px 11px; font-size: {size}px; font-weight: 700;"
    )
    label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return label


def _link(source: Source, number: int) -> str:
    title = html.escape(source.title)
    if source.url.startswith(("http://", "https://")):
        title = (f'<a style="color:#c4b5fd; text-decoration:none;" '
                 f'href="{html.escape(source.url, quote=True)}">{title} ↗</a>')
    meta = " · ".join(html.escape(x) for x in (source.domain, source.published[:10]) if x)
    return (f'<span style="color:{theme.MUTED}; font-weight:700;">[{number}]</span>&nbsp; {title}'
            + (f' <span style="color:{theme.MUTED}">· {meta}</span>' if meta else ""))


def _evidence_html(items: list[Evidence], numbers: dict[str, int], color: str) -> str:
    """Each piece of evidence: the quoted sentence (when there is one) over its numbered, clickable source."""
    blocks = []
    for item in items:
        quote = f'<i>“{html.escape(item.quote)}”</i><br>' if item.quote else ""
        blocks.append(
            '<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:8px;"><tr>'
            f'<td width="4" style="background-color:{color};"></td>'
            f'<td style="padding-left:12px; padding-top:2px; padding-bottom:2px;">'
            f"{quote}{_link(item.source, numbers[item.source.url])}</td>"
            "</tr></table>"
        )
    return "".join(blocks)


def rich_label(markup: str, size: int = 13) -> QLabel:
    label = QLabel(markup)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    label.setOpenExternalLinks(True)
    label.setStyleSheet(f"font-size: {size}px;")
    return label


class ClaimCard(QFrame):
    """A claim with its verdict, explanation and the evidence behind it, edged in the verdict's colour."""

    def __init__(self, claim: ClaimResult, numbers: dict[str, int], parent: QWidget | None = None):
        super().__init__(parent)
        style = theme.VERDICTS[claim.verdict]
        c = QColor(style.color)
        self.setStyleSheet(
            f"ClaimCard {{ background: rgba({c.red()},{c.green()},{c.blue()},0.07);"
            f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},0.35);"
            f"border-left: 6px solid {style.color}; border-radius: 16px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.addWidget(pill(f"{style.icon}  {style.label}", style.color, 14))
        top.addStretch(1)
        layout.addLayout(top)

        text = QLabel(f"“{claim.text}”")
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 16px; font-weight: 700;")
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(text)

        if claim.explanation:
            label = QLabel(claim.explanation)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setStyleSheet("font-size: 14px;")
            layout.addWidget(label)

        for heading, stance, color in (("Supported by", "supports", "#22c55e"), ("Contradicted by", "contradicts", "#ef4444")):
            items = [e for e in claim.evidence if e.stance == stance]
            if items:
                layout.addWidget(rich_label(
                    f'<div style="color:{color}; font-weight:700; letter-spacing:0.5px;">{heading.upper()}</div>'
                    + _evidence_html(items, numbers, color)
                ))
        if not claim.evidence:
            label = QLabel("No source settled this claim.")
            label.setObjectName("Hint")
            layout.addWidget(label)


def sources_html(sources: list[Source]) -> str:
    return "<br>".join(_link(s, i) for i, s in enumerate(sources, 1))
