"""Colours, verdict styling and the application stylesheet."""

from __future__ import annotations

from dataclasses import dataclass

from fake_news_detector.schemas import Verdict

# Background gradient and the soft colour blobs painted behind everything.
BG_TOP = "#120c2c"
BG_BOTTOM = "#1b1240"
BLOBS = (
    ("#7c3aed", 0.08, 0.10, 0.45),  # colour, x, y (fractions of the window), radius (fraction of width)
    ("#ec4899", 0.95, 0.20, 0.38),
    ("#06b6d4", 0.15, 0.95, 0.40),
    ("#f59e0b", 0.90, 1.00, 0.30),
)
ACCENT = ("#8b5cf6", "#ec4899", "#f97316")  # the brand gradient: violet, pink, orange
TEXT = "#f4f1ff"
MUTED = "#a9a3c9"
CARD = "rgba(255, 255, 255, 0.06)"
CARD_BORDER = "rgba(255, 255, 255, 0.12)"


@dataclass(frozen=True)
class VerdictStyle:
    label: str
    headline: str  # the overall verdict, said of the whole story
    color: str
    icon: str


VERDICTS: dict[Verdict, VerdictStyle] = {
    Verdict.TRUE: VerdictStyle("True", "This is true", "#22c55e", "✔"),
    Verdict.MOSTLY_TRUE: VerdictStyle("Mostly true", "Mostly true", "#84cc16", "✔"),
    Verdict.MISLEADING: VerdictStyle("Misleading", "Misleading", "#f59e0b", "!"),
    Verdict.PARTLY_FALSE: VerdictStyle("Partly false", "Partly false", "#f97316", "!"),
    Verdict.FALSE: VerdictStyle("False", "This is false", "#ef4444", "✖"),
    Verdict.UNVERIFIED: VerdictStyle("Unverified", "Can't be verified", "#94a3b8", "?"),
}
ERROR_COLOR = "#a78bfa"


STYLESHEET = f"""
* {{
    font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    color: {TEXT};
}}
QToolTip {{
    background: #241a4f; color: {TEXT}; border: 1px solid {CARD_BORDER}; padding: 6px; border-radius: 6px;
}}
QLabel#Title {{ font-size: 34px; font-weight: 800; letter-spacing: 0.5px; }}
QLabel#Subtitle, QLabel#Muted {{ color: {MUTED}; font-size: 14px; }}
QLabel#Section {{ font-size: 13px; font-weight: 700; color: {MUTED}; letter-spacing: 1.5px; }}
QLabel#Hint {{ color: {MUTED}; font-size: 12px; }}
QLabel#Status {{ font-size: 22px; font-weight: 700; }}
QLabel#Warning {{
    background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.5);
    border-radius: 12px; padding: 10px 14px; font-size: 13px;
}}

QFrame#Card {{
    background: {CARD}; border: 1px solid {CARD_BORDER}; border-radius: 20px;
}}

QPlainTextEdit {{
    background: rgba(10, 6, 30, 0.55); border: 2px solid rgba(139, 92, 246, 0.35);
    border-radius: 16px; padding: 14px; font-size: 16px; selection-background-color: #8b5cf6;
}}
QPlainTextEdit:focus {{ border: 2px solid #a78bfa; }}

QPushButton#Primary {{
    border: none; border-radius: 26px; padding: 14px 34px; font-size: 17px; font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT[0]}, stop:0.55 {ACCENT[1]}, stop:1 {ACCENT[2]});
}}
QPushButton#Primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #a78bfa, stop:0.55 #f472b6, stop:1 #fb923c);
}}
QPushButton#Primary:pressed {{ padding-top: 16px; padding-bottom: 12px; }}
QPushButton#Primary:disabled {{ background: rgba(255, 255, 255, 0.12); color: {MUTED}; }}

QPushButton#Ghost {{
    background: rgba(255, 255, 255, 0.07); border: 1px solid {CARD_BORDER}; border-radius: 18px;
    padding: 9px 20px; font-size: 14px; font-weight: 600;
}}
QPushButton#Ghost:hover {{ background: rgba(255, 255, 255, 0.14); }}

QPushButton#Chip {{
    background: rgba(139, 92, 246, 0.16); border: 1px solid rgba(139, 92, 246, 0.45);
    border-radius: 15px; padding: 6px 14px; font-size: 13px; text-align: left;
}}
QPushButton#Chip:hover {{ background: rgba(236, 72, 153, 0.22); border-color: rgba(236, 72, 153, 0.6); }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 0.18); border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(255, 255, 255, 0.3); }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; height: 0;
}}
"""
