"""Light and dark themes: Fusion palette, stylesheet, and per-type accent colours."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from lib import plistnode as pn

SYSTEM, LIGHT, DARK = "system", "light", "dark"


@dataclass(frozen=True)
class Theme:
    dark: bool
    window: str
    surface: str
    surface_alt: str
    border: str
    text: str
    muted: str
    accent: str
    accent_text: str
    selection: str
    danger: str
    types: dict

    def color(self, name: str) -> QColor:
        return QColor(getattr(self, name))

    def type_color(self, type_name: str) -> QColor:
        return QColor(self.types.get(type_name, self.muted))


LIGHT_THEME = Theme(
    dark=False,
    window="#f4f5f7", surface="#ffffff", surface_alt="#f8f9fb", border="#e1e4ea",
    text="#1d2330", muted="#6b7385", accent="#4f6bed", accent_text="#ffffff",
    selection="#e3e9ff", danger="#d64545",
    types={
        pn.DICTIONARY: "#7c4dcc", pn.ARRAY: "#2f7fd1", pn.BOOLEAN: "#d9822b",
        pn.DATE: "#c2418b", pn.DATA: "#6b7385", pn.INTEGER: "#1e9c6e",
        pn.REAL: "#14918f", pn.STRING: "#b3541e", pn.UID: "#8a6d1f",
    },
)

DARK_THEME = Theme(
    dark=True,
    window="#16181d", surface="#1d2027", surface_alt="#21252d", border="#2d323c",
    text="#e6e9ef", muted="#8a93a6", accent="#7b93ff", accent_text="#0f1220",
    selection="#2c3552", danger="#ff6b6b",
    types={
        pn.DICTIONARY: "#b79cff", pn.ARRAY: "#6fb3ff", pn.BOOLEAN: "#ffb46b",
        pn.DATE: "#ff8cc6", pn.DATA: "#a4adbf", pn.INTEGER: "#5fd6a5",
        pn.REAL: "#4fd1cf", pn.STRING: "#ffa27a", pn.UID: "#e0c060",
    },
)


def system_prefers_dark() -> bool:
    hints = QGuiApplication.styleHints()
    try:
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return QGuiApplication.palette().window().color().lightness() < 128


def resolve(mode: str) -> Theme:
    if mode == DARK or (mode == SYSTEM and system_prefers_dark()):
        return DARK_THEME
    return LIGHT_THEME


def apply(app: QApplication, t: Theme) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    c = QColor
    role = QPalette.ColorRole
    pal.setColor(role.Window, c(t.window))
    pal.setColor(role.WindowText, c(t.text))
    pal.setColor(role.Base, c(t.surface))
    pal.setColor(role.AlternateBase, c(t.surface_alt))
    pal.setColor(role.Text, c(t.text))
    pal.setColor(role.Button, c(t.surface))
    pal.setColor(role.ButtonText, c(t.text))
    pal.setColor(role.Highlight, c(t.accent))
    pal.setColor(role.HighlightedText, c(t.accent_text))
    pal.setColor(role.ToolTipBase, c(t.surface))
    pal.setColor(role.ToolTipText, c(t.text))
    pal.setColor(role.PlaceholderText, c(t.muted))
    pal.setColor(role.Link, c(t.accent))
    pal.setColor(role.Mid, c(t.border))
    pal.setColor(role.Midlight, c(t.border))
    pal.setColor(role.Light, c(t.surface))
    pal.setColor(role.Dark, c(t.border))
    for r in (role.WindowText, role.Text, role.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, c(t.muted))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(t))


def stylesheet(t: Theme) -> str:
    return f"""
    QMainWindow, QDialog {{ background: {t.window}; }}
    QToolTip {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border};
               padding: 4px 6px; border-radius: 6px; }}

    QMenuBar {{ background: {t.window}; padding: 2px 4px; }}
    QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; }}
    QMenuBar::item:selected {{ background: {t.selection}; }}
    QMenu {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 6px; }}
    QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {t.selection}; color: {t.text}; }}
    QMenu::item:disabled {{ color: {t.muted}; }}
    QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}
    QMenu::icon {{ padding-left: 8px; }}

    QToolBar#mainToolbar {{ background: {t.window}; border: none; border-bottom: 1px solid {t.border};
                            padding: 6px 10px; spacing: 2px; }}
    QToolBar#mainToolbar::separator {{ width: 1px; background: {t.border}; margin: 6px 8px; }}
    QToolButton {{ border: none; border-radius: 7px; padding: 5px; color: {t.text}; }}
    QToolButton:hover {{ background: {t.selection}; }}
    QToolButton:pressed {{ background: {t.border}; }}
    QToolButton:disabled {{ color: {t.muted}; }}

    QLineEdit#searchField {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px;
                             padding: 5px 8px; min-width: 220px; }}
    QLineEdit#searchField:focus {{ border: 1px solid {t.accent}; }}

    QTreeView {{ background: {t.surface}; alternate-background-color: {t.surface_alt};
                 border: none; outline: 0; selection-background-color: {t.selection};
                 selection-color: {t.text}; }}
    QTreeView::item {{ padding: 0 4px; border: none; }}
    QTreeView::item:selected {{ background: {t.selection}; color: {t.text}; }}
    QTreeView::item:hover:!selected {{ background: {t.surface_alt}; }}
    QHeaderView {{ background: {t.surface}; }}
    QHeaderView::section {{ background: {t.surface}; color: {t.muted}; border: none;
                            border-bottom: 1px solid {t.border}; padding: 7px 10px;
                            font-weight: 600; }}
    QHeaderView::section:!last {{ border-right: 1px solid {t.border}; }}

    QTreeView QLineEdit, QTreeView QComboBox, QTreeView QDateTimeEdit, QTreeView QPlainTextEdit {{
        background: {t.surface}; border: 1px solid {t.accent}; border-radius: 4px; padding: 0 4px; }}
    QComboBox QAbstractItemView {{ background: {t.surface}; border: 1px solid {t.border};
                                   selection-background-color: {t.selection}; selection-color: {t.text}; }}

    QFrame#treeCard {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; }}
    QStatusBar {{ background: {t.window}; color: {t.muted}; border-top: 1px solid {t.border}; }}
    QStatusBar QLabel {{ color: {t.muted}; padding: 0 6px; }}
    QStatusBar::item {{ border: none; }}

    QWidget#welcome {{ background: {t.window}; }}
    QLabel#welcomeTitle {{ font-size: 28px; font-weight: 700; color: {t.text}; }}
    QLabel#welcomeSubtitle {{ font-size: 14px; color: {t.muted}; }}
    QLabel#sectionLabel {{ font-size: 11px; font-weight: 700; color: {t.muted};
                           letter-spacing: 1px; }}
    QPushButton {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px;
                   padding: 8px 16px; color: {t.text}; }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton#primary {{ background: {t.accent}; color: {t.accent_text}; border: 1px solid {t.accent};
                           font-weight: 600; }}
    QPushButton#primary:hover {{ background: {QColor(t.accent).lighter(110).name()}; }}
    QPushButton#recentItem {{ text-align: left; padding: 8px 12px; background: transparent;
                              border: 1px solid transparent; }}
    QPushButton#recentItem:hover {{ background: {t.surface}; border-color: {t.border}; }}
    QFrame#dropHint {{ border: 2px dashed {t.border}; border-radius: 14px; }}
    QFrame#dropHint[active="true"] {{ border-color: {t.accent}; background: {t.selection}; }}

    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 4px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """
