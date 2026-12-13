"""PSlice main window."""
from __future__ import annotations

import os
import plistlib
from typing import Optional

from PySide6.QtCore import (QByteArray, QMimeData, QModelIndex, QSettings, QSortFilterProxyModel, Qt,
                            QSaveFile, QIODevice)
from PySide6.QtGui import QAction, QActionGroup, QDragEnterEvent, QDropEvent, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy,
                               QStackedWidget, QToolBar, QTreeView, QVBoxLayout, QWidget)

from lib import icons, plistnode as pn, theme as th
from lib.delegates import PlistDelegate
from lib.model import KEY_COLUMN, TYPE_COLUMN, VALUE_COLUMN, PlistModel

APP_NAME = "PSlice"
MIME_ITEM = "application/x-pslice-item"
FILE_FILTER = ("Property lists (*.plist *.entitlements *.mobileconfig *.mobileprovision *.xcprivacy);;"
               "All files (*)")
MAX_RECENT = 8


class FilterProxy(QSortFilterProxyModel):
    """Shows rows whose key or value matches, plus their ancestors."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRecursiveFilteringEnabled(True)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def filterAcceptsRow(self, row, parent):
        needle = self.filterRegularExpression().pattern()
        if not needle:
            return True
        src = self.sourceModel()
        needle = needle.lower()
        for col in (KEY_COLUMN, VALUE_COLUMN):
            text = src.index(row, col, parent).data(Qt.ItemDataRole.DisplayRole)
            if text and needle in str(text).lower():
                return True
        return False


class WelcomePage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.setObjectName("welcome")
        self.window_ = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 48, 48, 48)

        self.drop = QFrame(objectName="dropHint")
        col = QVBoxLayout(self.drop)
        col.setContentsMargins(40, 40, 40, 40)
        col.setSpacing(10)
        col.addStretch(1)

        title = QLabel("PSlice", objectName="welcomeTitle", alignment=Qt.AlignmentFlag.AlignCenter)
        subtitle = QLabel("A friendly property list editor.\nOpen a .plist, or drop one anywhere in this window.",
                          objectName="welcomeSubtitle", alignment=Qt.AlignmentFlag.AlignCenter)
        col.addWidget(title)
        col.addWidget(subtitle)
        col.addSpacing(16)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.open_btn = QPushButton("Open…", objectName="primary")
        self.new_btn = QPushButton("New property list")
        for b in (self.open_btn, self.new_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(b)
        buttons.addStretch(1)
        col.addLayout(buttons)
        self.open_btn.clicked.connect(window.open_dialog)
        self.new_btn.clicked.connect(window.new_document)

        col.addSpacing(24)
        self.recent_label = QLabel("RECENT", objectName="sectionLabel", alignment=Qt.AlignmentFlag.AlignCenter)
        col.addWidget(self.recent_label)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(2)
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addLayout(self.recent_box)
        holder.addStretch(1)
        col.addLayout(holder)
        col.addStretch(1)
        outer.addWidget(self.drop)

    def set_drop_active(self, active: bool):
        self.drop.setProperty("active", active)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)

    def refresh(self, recent: list[str], file_icon):
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.recent_label.setVisible(bool(recent))
        for path in recent:
            name = os.path.basename(path)
            folder = os.path.dirname(path)
            btn = QPushButton(f"{name}    —    {_shorten(folder)}", objectName="recentItem")
            btn.setIcon(file_icon)
            btn.setToolTip(path)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(420)
            btn.clicked.connect(lambda _=False, p=path: self.window_.open_path(p))
            self.recent_box.addWidget(btn)


def _shorten(path: str, limit: int = 48) -> str:
    home = os.path.expanduser("~")
    if path.startswith(home):
        path = "~" + path[len(home):]
    return path if len(path) <= limit else "…" + path[-(limit - 1):]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.path: Optional[str] = None
        self.fmt = plistlib.FMT_XML
        self.format_changed = False
        self.theme_mode = self.settings.value("theme", th.SYSTEM)
        self.theme = th.resolve(self.theme_mode)

        self.model = PlistModel(self)
        self.proxy = FilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self.undo = self.model.undo_stack

        self._build_tree()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        self.welcome = WelcomePage(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.editor_page)
        self.setCentralWidget(self.stack)

        self.model.error.connect(lambda msg: self.statusBar().showMessage(f"⚠  {msg}", 5000))
        self.model.focus_requested.connect(self._focus_path)
        self.undo.cleanChanged.connect(self._update_title)
        self.undo.indexChanged.connect(self._update_status)
        self.tree.selectionModel().selectionChanged.connect(self._update_actions)
        self.undo.indexChanged.connect(self._update_actions)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):  # Qt 6.5+
            hints.colorSchemeChanged.connect(self._system_scheme_changed)

        self.setAcceptDrops(True)
        self.resize(1100, 720)
        geo = self.settings.value("geometry")
        if isinstance(geo, QByteArray):
            self.restoreGeometry(geo)
        self.apply_theme(self.theme_mode)
        self._show_editor(False)
        self._update_title()

    # ================================================================== construction
    def _build_tree(self):
        self.tree = QTreeView()
        self.tree.setModel(self.proxy)
        self.delegate = PlistDelegate(self.theme, self.tree)
        self.tree.setItemDelegate(self.delegate)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(True)
        self.tree.setIndentation(18)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                  | QAbstractItemView.EditTrigger.EditKeyPressed
                                  | QAbstractItemView.EditTrigger.SelectedClicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        header = self.tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(KEY_COLUMN, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(TYPE_COLUMN, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(KEY_COLUMN, 300)
        header.resizeSection(TYPE_COLUMN, 120)
        header.setHighlightSections(False)

        card = QFrame(objectName="treeCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.addWidget(self.tree)
        self.editor_page = QWidget()
        outer = QVBoxLayout(self.editor_page)
        outer.setContentsMargins(12, 12, 12, 8)
        outer.addWidget(card)

    def _act(self, text, slot, shortcut=None, icon_name=None, tip=None) -> QAction:
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcut is not None:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        a.setData(icon_name)
        a.setToolTip(f"{tip or text.replace('…', '')}"
                     + (f"  ({a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
                        if not a.shortcut().isEmpty() else ""))
        return a

    def _build_actions(self):
        S = QKeySequence.StandardKey
        self.a_new = self._act("&New", self.new_document, S.New, "new", "New property list")
        self.a_open = self._act("&Open…", self.open_dialog, S.Open, "open")
        self.a_save = self._act("&Save", self.save, S.Save, "save")
        self.a_save_as = self._act("Save &As…", self.save_as, S.SaveAs)
        self.a_close = self._act("&Close", self.close_document, S.Close)
        self.a_quit = self._act("&Quit", self.close, S.Quit)

        self.a_undo = self.undo.createUndoAction(self, "&Undo")
        self.a_undo.setShortcut(S.Undo)
        self.a_undo.setData("undo")
        self.a_redo = self.undo.createRedoAction(self, "&Redo")
        self.a_redo.setShortcuts([QKeySequence(S.Redo), QKeySequence("Ctrl+Y")])
        self.a_redo.setData("redo")

        self.a_add = self._act("Add &Item", self.add_item, ["Ctrl+Return", "Ctrl+Enter"], "add")
        self.a_add_child = self._act("Add C&hild", self.add_child, ["Ctrl+Shift+Return", "Ctrl+Shift+Enter"],
                                     "add_child")
        self.a_dup = self._act("D&uplicate", self.duplicate, "Ctrl+D", "duplicate")
        self.a_delete = self._act("&Delete", self.delete, [QKeySequence(S.Delete), "Backspace"], "delete")
        self.a_cut = self._act("Cu&t", self.cut, S.Cut)
        self.a_copy = self._act("&Copy", self.copy, S.Copy)
        self.a_paste = self._act("&Paste", self.paste, S.Paste)
        self.a_up = self._act("Move &Up", lambda: self.move(-1), "Alt+Up", "up")
        self.a_down = self._act("Move Dow&n", lambda: self.move(1), "Alt+Down", "down")
        self.a_sort = self._act("&Sort Keys", self.sort_keys, None, "sort", "Sort dictionary keys A->Z")
        self.a_find = self._act("&Find…", self.focus_search, S.Find, "search")

        self.a_expand = self._act("&Expand All", self.tree.expandAll, "Ctrl+Shift+Right", "expand")
        self.a_collapse = self._act("&Collapse All", self.collapse_all, "Ctrl+Shift+Left", "collapse")

        # Only while the tree itself has focus, so Backspace, Ctrl+C etc. still work inside cell editors.
        for a in (self.a_delete, self.a_cut, self.a_copy, self.a_paste, self.a_up, self.a_down):
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            self.tree.addAction(a)

        self.fmt_group = QActionGroup(self)
        self.a_fmt_xml = QAction("XML", self, checkable=True, checked=True)
        self.a_fmt_bin = QAction("Binary", self, checkable=True)
        for a, fmt in ((self.a_fmt_xml, plistlib.FMT_XML), (self.a_fmt_bin, plistlib.FMT_BINARY)):
            self.fmt_group.addAction(a)
            a.triggered.connect(lambda _=False, f=fmt: self.set_format(f))

        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for mode, label in ((th.SYSTEM, "Match System"), (th.LIGHT, "Light"), (th.DARK, "Dark")):
            a = QAction(label, self, checkable=True)
            a.setChecked(mode == self.theme_mode)
            a.triggered.connect(lambda _=False, m=mode: self.apply_theme(m))
            self.theme_group.addAction(a)
            self.theme_actions[mode] = a

        self.a_about = self._act("&About PSlice", self.about)

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([self.a_new, self.a_open])
        self.recent_menu = m.addMenu("Open &Recent")
        m.addSeparator()
        m.addActions([self.a_save, self.a_save_as])
        fm = m.addMenu("Save &Format")
        fm.addActions([self.a_fmt_xml, self.a_fmt_bin])
        m.addSeparator()
        m.addActions([self.a_close, self.a_quit])

        m = mb.addMenu("&Edit")
        m.addActions([self.a_undo, self.a_redo])
        m.addSeparator()
        m.addActions([self.a_cut, self.a_copy, self.a_paste, self.a_dup, self.a_delete])
        m.addSeparator()
        m.addActions([self.a_add, self.a_add_child, self.a_up, self.a_down, self.a_sort])
        m.addSeparator()
        m.addAction(self.a_find)

        m = mb.addMenu("&View")
        m.addActions([self.a_expand, self.a_collapse])
        m.addSeparator()
        am = m.addMenu("&Appearance")
        am.addActions(list(self.theme_actions.values()))

        m = mb.addMenu("&Help")
        m.addAction(self.a_about)

    def _build_toolbar(self):
        tb = QToolBar("Main toolbar", objectName="mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(tb)
        for group in ((self.a_new, self.a_open, self.a_save),
                      (self.a_undo, self.a_redo),
                      (self.a_add, self.a_add_child, self.a_delete, self.a_up, self.a_down),
                      (self.a_expand, self.a_collapse)):
            tb.addActions(list(group))
            tb.addSeparator()
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.search = QLineEdit(objectName="searchField")
        self.search.setPlaceholderText("Filter keys and values")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_changed)
        self.search.installEventFilter(self)
        tb.addWidget(self.search)
        self.toolbar = tb

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.lbl_path = QLabel()
        self.lbl_count = QLabel()
        self.lbl_format = QLabel()
        sb.addWidget(self.lbl_path, 1)
        sb.addPermanentWidget(self.lbl_count)
        sb.addPermanentWidget(self.lbl_format)

    # ================================================================== theme
    def apply_theme(self, mode: str):
        self.theme_mode = mode
        self.settings.setValue("theme", mode)
        self.theme_actions[mode].setChecked(True)
        self.theme = th.resolve(mode)
        th.apply(QApplication.instance(), self.theme)
        self.delegate.theme = self.theme
        fg, dis = self.theme.color("text"), self.theme.color("border")
        for a in self.findChildren(QAction):
            name = a.data()
            if isinstance(name, str) and name:
                a.setIcon(icons.icon(name, fg, dis))
        search_icon = icons.icon("search", self.theme.color("muted"))
        if not hasattr(self, "_search_icon_action"):
            self._search_icon_action = self.search.addAction(search_icon, QLineEdit.ActionPosition.LeadingPosition)
        else:
            self._search_icon_action.setIcon(search_icon)
        self.setWindowIcon(icons.icon("file", self.theme.color("accent")))
        self._refresh_recent()
        self.tree.viewport().update()

    def _system_scheme_changed(self, *_):
        if self.theme_mode == th.SYSTEM:
            self.apply_theme(th.SYSTEM)

    # ================================================================== documents
    def _show_editor(self, show: bool):
        self.stack.setCurrentWidget(self.editor_page if show else self.welcome)
        for a in (self.a_save, self.a_save_as, self.a_close, self.a_expand, self.a_collapse, self.a_find,
                  self.a_fmt_xml, self.a_fmt_bin):
            a.setEnabled(show)
        self.search.setEnabled(show)
        self.toolbar.setVisible(True)
        self._update_actions()
        self._update_status()
        if show:
            self.tree.setFocus()

    def has_document(self) -> bool:
        return self.stack.currentWidget() is self.editor_page

    def is_modified(self) -> bool:
        return self.has_document() and (not self.undo.isClean() or self.format_changed)

    def maybe_save(self) -> bool:
        """Returns False if the user cancelled."""
        if not self.is_modified():
            return True
        name = os.path.basename(self.path) if self.path else "Untitled"
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME,
                          f"Do you want to save the changes to “{name}”?",
                          QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                          | QMessageBox.StandardButton.Cancel, self)
        box.setInformativeText("Your changes will be lost if you don't save them.")
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        res = box.exec()
        if res == QMessageBox.StandardButton.Save:
            return self.save()
        return res == QMessageBox.StandardButton.Discard

    def _load(self, value, path: Optional[str], fmt):
        self.search.clear()
        self.model.load(value)
        self.path = path
        self.fmt = fmt
        self.format_changed = False
        (self.a_fmt_bin if fmt == plistlib.FMT_BINARY else self.a_fmt_xml).setChecked(True)
        self._show_editor(True)
        root = self.proxy.index(0, 0)
        self.tree.expand(root)
        self.tree.setCurrentIndex(root)
        self._update_title()

    def new_document(self):
        if self.maybe_save():
            self._load({}, None, plistlib.FMT_XML)

    def close_document(self):
        if self.maybe_save():
            self.model.load({})
            self.path = None
            self.format_changed = False
            self._show_editor(False)
            self._update_title()

    def open_dialog(self):
        if not self.maybe_save():
            return
        start = os.path.dirname(self.path) if self.path else self.settings.value("lastDir", os.path.expanduser("~"))
        path, _ = QFileDialog.getOpenFileName(self, "Open Property List", start, FILE_FILTER)
        if path:
            self.open_path(path, ask=False)

    def open_path(self, path: str, ask: bool = True) -> bool:
        if ask and not self.maybe_save():
            return False
        try:
            with open(path, "rb") as f:
                value, fmt = pn.loads(f.read())
        except FileNotFoundError:
            self._remove_recent(path)
            QMessageBox.warning(self, APP_NAME, f"“{path}” no longer exists.")
            return False
        except Exception as exc:  # plistlib raises several types for malformed input
            QMessageBox.critical(self, APP_NAME, f"Couldn't read “{os.path.basename(path)}”.\n\n"
                                                 f"It doesn't look like a valid XML or binary property list.\n"
                                                 f"({type(exc).__name__}: {exc})")
            return False
        path = os.path.abspath(path)
        self._load(value, path, fmt)
        self._add_recent(path)
        self.settings.setValue("lastDir", os.path.dirname(path))
        self.statusBar().showMessage(f"Opened {os.path.basename(path)}", 3000)
        return True

    def save(self) -> bool:
        if not self.has_document():
            return False
        if not self.path:
            return self.save_as()
        return self._write(self.path)

    def save_as(self) -> bool:
        if not self.has_document():
            return False
        start = self.path or os.path.join(self.settings.value("lastDir", os.path.expanduser("~")), "Untitled.plist")
        path, _ = QFileDialog.getSaveFileName(self, "Save Property List", start, FILE_FILTER)
        if not path:
            return False
        if not os.path.splitext(path)[1]:
            path += ".plist"
        if self._write(path):
            self.path = os.path.abspath(path)
            self._add_recent(self.path)
            self.settings.setValue("lastDir", os.path.dirname(self.path))
            self._update_title()
            return True
        return False

    def _write(self, path: str) -> bool:
        try:
            data = pn.dumps(self.model.to_python(), self.fmt)
        except (TypeError, OverflowError, ValueError) as exc:
            hint = ""
            if "UID" in str(exc):
                hint = "\n\nUID values can only be saved in the Binary format."
            QMessageBox.critical(self, APP_NAME, f"This property list can't be saved as "
                                                 f"{'binary' if self.fmt == plistlib.FMT_BINARY else 'XML'}."
                                                 f"\n\n{exc}{hint}")
            return False
        f = QSaveFile(path)  # writes to a temp file and swaps it in, so a failed save can't corrupt the file
        if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(data) < 0 or not f.commit():
            QMessageBox.critical(self, APP_NAME, f"Couldn't save “{path}”.\n\n{f.errorString()}")
            return False
        self.undo.setClean()
        self.format_changed = False
        self._update_title()
        self.statusBar().showMessage(f"Saved {os.path.basename(path)}", 3000)
        return True

    def set_format(self, fmt):
        if fmt != self.fmt:
            self.fmt = fmt
            self.format_changed = True
            self._update_title()
            self._update_status()

    # ================================================================== recent files
    def _recent(self) -> list[str]:
        val = self.settings.value("recent", [])
        if isinstance(val, str):
            val = [val]
        return [p for p in (val or []) if isinstance(p, str)]

    def _add_recent(self, path: str):
        files = [p for p in self._recent() if os.path.normcase(p) != os.path.normcase(path)]
        self.settings.setValue("recent", [path] + files[:MAX_RECENT - 1])
        self._refresh_recent()

    def _remove_recent(self, path: str):
        self.settings.setValue("recent", [p for p in self._recent() if p != path])
        self._refresh_recent()

    def _refresh_recent(self):
        recent = self._recent()
        self.recent_menu.clear()
        for p in recent:
            a = self.recent_menu.addAction(os.path.basename(p))
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, path=p: self.open_path(path))
        if recent:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("Clear Menu", lambda: (self.settings.setValue("recent", []),
                                                              self._refresh_recent()))
        self.recent_menu.setEnabled(bool(recent))
        if hasattr(self, "welcome"):
            self.welcome.refresh(recent[:6], icons.icon("file", self.theme.color("muted")))

    # ================================================================== selection helpers
    def _src(self, proxy_index: QModelIndex) -> QModelIndex:
        return self.proxy.mapToSource(proxy_index)

    def current_node(self) -> Optional[pn.PlistNode]:
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return self.model.root if self.has_document() else None
        return self.model.node(self._src(idx))

    def selected_nodes(self) -> list[pn.PlistNode]:
        rows = self.tree.selectionModel().selectedRows(0)
        return [self.model.node(self._src(i)) for i in rows]

    def _focus_path(self, path: tuple):
        try:
            src = self.model.index_at(path)
        except IndexError:
            return
        idx = self.proxy.mapFromSource(src)
        if not idx.isValid():
            return
        p = idx.parent()
        while p.isValid():
            self.tree.expand(p)
            p = p.parent()
        self.tree.setCurrentIndex(idx)
        self.tree.scrollTo(idx)

    def _edit_path(self, path):
        if path is None:
            return
        node = self.model.node_at(path)
        col = KEY_COLUMN if node.parent.type == pn.DICTIONARY else VALUE_COLUMN
        idx = self.proxy.mapFromSource(self.model.index_at(path, col))
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx)
            self.tree.edit(idx)

    # ================================================================== edit actions
    def add_item(self):
        node = self.current_node()
        if node is None:
            return
        # Adding "after" an expanded container is more naturally adding into it.
        idx = self.tree.currentIndex()
        if node is self.model.root or (node.is_container and idx.isValid() and self.tree.isExpanded(idx)
                                       and not node.children):
            self._edit_path(self.model.add_child(node))
        else:
            self._edit_path(self.model.add_sibling(node))

    def add_child(self):
        node = self.current_node()
        if node is None:
            return
        if not node.is_container:
            self.statusBar().showMessage("Only dictionaries and arrays can have children", 3000)
            return
        self._edit_path(self.model.add_child(node))

    def delete(self):
        nodes = self.selected_nodes()
        if nodes:
            self.model.remove(nodes)

    def duplicate(self):
        node = self.current_node()
        if node is None or node is self.model.root:
            return
        key = f"{node.key} copy" if node.key else None
        self.model.insert(node.parent, node.row() + 1, node.to_python(), key, "Duplicate")

    def move(self, delta: int):
        node = self.current_node()
        if node is not None:
            self.model.move(node, delta)

    def sort_keys(self):
        node = self.current_node()
        if node is not None and node.type != pn.DICTIONARY:
            node = node.parent
        if node is not None and not self.model.sort_keys(node):
            self.statusBar().showMessage("Keys are already sorted", 2000)

    def collapse_all(self):
        self.tree.collapseAll()
        self.tree.expand(self.proxy.index(0, 0))

    def copy(self):
        node = self.current_node()
        if node is None:
            return
        value = node.to_python()
        mime = QMimeData()
        try:
            mime.setData(MIME_ITEM, pn.dumps({"key": node.key or "", "value": value}, plistlib.FMT_BINARY))
            text = pn.format_value(value, preview=False) if not node.is_container else \
                pn.dumps(value).decode("utf-8")
        except (TypeError, OverflowError):
            text = node.summary()
        mime.setText(text)
        QGuiApplication.clipboard().setMimeData(mime)
        self.statusBar().showMessage(f"Copied {self.model.key_path(node)}", 2000)

    def cut(self):
        node = self.current_node()
        if node is not None and node is not self.model.root:
            self.copy()
            self.model.remove([node])

    def paste(self):
        node = self.current_node()
        if node is None:
            return
        mime = QGuiApplication.clipboard().mimeData()
        key, value = None, None
        if mime.hasFormat(MIME_ITEM):
            try:
                item = plistlib.loads(bytes(mime.data(MIME_ITEM)))
                key, value = item["key"] or None, item["value"]
            except Exception:
                pass
        if value is None and mime.hasText():
            text = mime.text()
            try:
                value = plistlib.loads(text.encode("utf-8"))
            except Exception:
                value = text
        if value is None:
            return
        idx = self.tree.currentIndex()
        if node is self.model.root or (node.is_container and idx.isValid() and self.tree.isExpanded(idx)):
            path = self.model.add_child(node, value, key)
        else:
            path = self.model.add_sibling(node, value, key)
        if path:
            self.statusBar().showMessage("Pasted", 2000)

    # ================================================================== filter
    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _filter_changed(self, text: str):
        self.proxy.setFilterFixedString(text)
        if text:
            self.tree.expandAll()
        else:
            cur = self.tree.currentIndex()
            if cur.isValid():
                self.tree.scrollTo(cur)
        self._update_status()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.search.clear()
                self.tree.setFocus()
                return True
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.tree.setFocus()
                return True
        return super().eventFilter(obj, event)

    # ================================================================== context menu
    def _context_menu(self, pos):
        if not self.has_document():
            return
        menu = QMenu(self)
        menu.addActions([self.a_add, self.a_add_child, self.a_dup])
        menu.addSeparator()
        menu.addActions([self.a_cut, self.a_copy, self.a_paste])
        menu.addSeparator()
        menu.addActions([self.a_up, self.a_down, self.a_sort])
        menu.addSeparator()
        menu.addAction(self.a_delete)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # ================================================================== status / title
    def _update_actions(self, *_):
        doc = self.has_document()
        node = self.current_node() if doc else None
        is_root = node is self.model.root
        in_parent = node is not None and not is_root and node.parent is not None
        self.a_add.setEnabled(doc)
        self.a_add_child.setEnabled(doc and node is not None and node.is_container)
        self.a_delete.setEnabled(doc and any(n is not self.model.root for n in self.selected_nodes()))
        self.a_dup.setEnabled(in_parent)
        self.a_cut.setEnabled(in_parent)
        self.a_copy.setEnabled(node is not None)
        self.a_paste.setEnabled(doc)
        self.a_up.setEnabled(in_parent and node.row() > 0)
        self.a_down.setEnabled(in_parent and node.row() < len(node.parent.children) - 1)
        target = node if node is not None and node.type == pn.DICTIONARY else (node.parent if in_parent else None)
        self.a_sort.setEnabled(target is not None and target.type == pn.DICTIONARY)

    def _update_status(self, *_):
        if not self.has_document():
            self.lbl_path.setText("")
            self.lbl_count.setText("")
            self.lbl_format.setText("")
            return
        self.lbl_path.setText(_shorten(self.path, 90) if self.path else "Not saved yet")
        total = self.model.root.count() - 1
        text = f"{total:,} item" + ("" if total == 1 else "s")
        if self.search.text():
            text = f"Filtered · {text}"
        self.lbl_count.setText(text)
        self.lbl_format.setText("Binary plist" if self.fmt == plistlib.FMT_BINARY else "XML plist")

    def _update_title(self, *_):
        if self.has_document():
            name = os.path.basename(self.path) if self.path else "Untitled"
            self.setWindowTitle(f"{name}[*] — {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)
        self.setWindowModified(self.is_modified())

    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME}</h3><p>A property list editor written in Python and Qt 6.</p>"
                          f"<p><a href='https://github.com/bluesudo/pslice'>github.com/bluesudo/pslice</a></p>")

    # ================================================================== window events
    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self.welcome.set_drop_active(True)

    def dragLeaveEvent(self, e):
        self.welcome.set_drop_active(False)

    def dropEvent(self, e: QDropEvent):
        self.welcome.set_drop_active(False)
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            e.acceptProposedAction()
            self.open_path(files[0])

    def closeEvent(self, e):
        if self.maybe_save():
            self.settings.setValue("geometry", self.saveGeometry())
            e.accept()
        else:
            e.ignore()
