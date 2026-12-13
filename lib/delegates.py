"""Item delegate: type-aware editors and the coloured type badges."""
from __future__ import annotations

from PySide6.QtCore import QDateTime, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPalette
from PySide6.QtWidgets import (QComboBox, QDateTimeEdit, QLineEdit, QPlainTextEdit, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem)

from lib import plistnode as pn
from lib.model import KEY_COLUMN, TYPE_COLUMN, VALUE_COLUMN, NodeRole

ROW_HEIGHT = 30


class PlistDelegate(QStyledItemDelegate):
    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme

    # ------------------------------------------------------------------ painting
    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width() + (24 if index.column() == TYPE_COLUMN else 8), max(s.height(), ROW_HEIGHT))

    def initStyleOption(self, option: QStyleOptionViewItem, index):
        super().initStyleOption(option, index)
        node = index.data(NodeRole)
        if node is None:
            return
        col = index.column()
        muted = (col == VALUE_COLUMN and node.is_container) or \
                (col == KEY_COLUMN and node.parent is not None and node.parent.type == pn.ARRAY)
        if muted:
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                option.palette.setColor(group, QPalette.ColorRole.Text, self.theme.color("muted"))
                option.palette.setColor(group, QPalette.ColorRole.HighlightedText, self.theme.color("muted"))
        if col == KEY_COLUMN and node.parent is not None and node.parent.parent is None:
            option.font.setWeight(QFont.Weight.DemiBold)  # the Root row
        if col == VALUE_COLUMN and node.type in (pn.DATA, pn.INTEGER, pn.REAL, pn.UID, pn.DATE):
            option.font.setFamilies(["Cascadia Mono", "SF Mono", "Menlo", "Consolas", "monospace"])

    def paint(self, painter: QPainter, option, index):
        if index.column() != TYPE_COLUMN:
            return super().paint(painter, option, index)
        node = index.data(NodeRole)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        color = self.theme.type_color(node.type)
        font = QFont(opt.font)
        font.setPointSizeF(max(7.5, font.pointSizeF() - 1))
        font.setWeight(QFont.Weight.DemiBold)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 16
        h = fm.height() + 6
        r = QRectF(opt.rect.left() + 6, opt.rect.center().y() - h / 2 + 0.5, w, h)
        bg = QColor(color)
        bg.setAlphaF(0.22 if self.theme.dark else 0.12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(r, h / 2, h / 2)
        painter.setPen(color)
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    # ------------------------------------------------------------------ editing
    def createEditor(self, parent, option, index):
        node = index.data(NodeRole)
        col = index.column()
        if col == TYPE_COLUMN:
            box = QComboBox(parent)
            is_root = node.parent is not None and node.parent.parent is None
            types = list(pn.CONTAINER_TYPES) if is_root else list(pn.EDITABLE_TYPES)
            if node.type == pn.UID:
                types.append(pn.UID)
            box.addItems(types)
            box.activated.connect(lambda _=0, b=box: self._commit_and_close(b))
            return box
        if col == VALUE_COLUMN:
            if node.type == pn.BOOLEAN:
                box = QComboBox(parent)
                box.addItems(["true", "false"])
                box.activated.connect(lambda _=0, b=box: self._commit_and_close(b))
                return box
            if node.type == pn.DATE:
                edit = QDateTimeEdit(parent)
                edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                edit.setCalendarPopup(True)
                return edit
            if node.type == pn.STRING and "\n" in node.value:
                edit = QPlainTextEdit(parent)
                edit.setTabChangesFocus(True)
                return edit
        edit = QLineEdit(parent)
        edit.setFrame(False)
        if col == VALUE_COLUMN and node.type == pn.DATA:
            edit.setPlaceholderText("<hex bytes>")
        return edit

    def _commit_and_close(self, editor):
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.NoHint)

    def setEditorData(self, editor, index):
        node = index.data(NodeRole)
        if isinstance(editor, QComboBox):
            current = node.type if index.column() == TYPE_COLUMN else ("true" if node.value else "false")
            editor.setCurrentText(current)
            if not editor.property("popupShown"):  # only on open, not on later refreshes
                editor.setProperty("popupShown", True)
                editor.showPopup()
        elif isinstance(editor, QDateTimeEdit):
            editor.setDateTime(QDateTime(node.value))
        elif isinstance(editor, QPlainTextEdit):
            editor.setPlainText(node.value)
        else:
            editor.setText(index.data(Qt.ItemDataRole.EditRole))
            editor.selectAll()

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            value = editor.currentText()
            if index.column() == VALUE_COLUMN:
                value = value == "true"
        elif isinstance(editor, QDateTimeEdit):
            value = editor.dateTime().toPython().replace(microsecond=0)
        elif isinstance(editor, QPlainTextEdit):
            value = editor.toPlainText()
        else:
            value = editor.text()
        model.setData(index, value, Qt.ItemDataRole.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        rect = option.rect.adjusted(2, 2, -2, -2)
        if isinstance(editor, QPlainTextEdit):
            rect.setHeight(ROW_HEIGHT * 4)
        editor.setGeometry(rect)
