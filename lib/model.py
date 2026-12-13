"""Qt item model for a plist tree, with every edit going through an undo stack."""
from __future__ import annotations

from typing import Any, Iterable, Optional

from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from lib import plistnode as pn
from lib.plistnode import PlistNode

KEY_COLUMN, TYPE_COLUMN, VALUE_COLUMN = range(3)
HEADERS = ("Key", "Type", "Value")

NodeRole = Qt.ItemDataRole.UserRole + 1
Path = tuple[int, ...]


class PlistModel(QAbstractItemModel):
    #: User-facing message when an edit is rejected.
    error = Signal(str)
    #: Asks the view to select (and reveal) the node at this path after an edit.
    focus_requested = Signal(tuple)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.undo_stack = QUndoStack(self)
        # An invisible holder whose only child is the plist root, so the root shows as a row.
        self._holder = PlistNode(None, "__holder__")
        self.load({})

    # ------------------------------------------------------------------ data in/out
    @property
    def root(self) -> PlistNode:
        return self._holder.children[0]

    def load(self, value: Any) -> None:
        self.beginResetModel()
        self._holder.children = [PlistNode.from_python(value, None, self._holder)]
        self.endResetModel()
        self.undo_stack.clear()

    def to_python(self) -> Any:
        return self.root.to_python()

    # ------------------------------------------------------------------ navigation
    def node(self, index: QModelIndex) -> PlistNode:
        return index.internalPointer() if index.isValid() else self._holder

    def node_at(self, path: Iterable[int]) -> PlistNode:
        node = self._holder
        for row in path:
            node = node.children[row]
        return node

    def index_for(self, node: PlistNode, column: int = 0) -> QModelIndex:
        if node is self._holder or node.parent is None:
            return QModelIndex()
        return self.createIndex(node.row(), column, node)

    def index_at(self, path: Path, column: int = 0) -> QModelIndex:
        return self.index_for(self.node_at(path), column)

    def is_root(self, index: QModelIndex) -> bool:
        return self.node(index) is self.root

    # ------------------------------------------------------------------ Qt model API
    def index(self, row, column, parent=QModelIndex()):
        node = self.node(parent)
        if 0 <= row < len(node.children) and 0 <= column < len(HEADERS):
            return self.createIndex(row, column, node.children[row])
        return QModelIndex()

    def parent(self, index=QModelIndex()):
        if not index.isValid():
            return QModelIndex()
        node: PlistNode = index.internalPointer()
        return self.index_for(node.parent)

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid() and parent.column() != 0:
            return 0
        return len(self.node(parent).children)

    def columnCount(self, parent=QModelIndex()):
        return len(HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        f = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        node = self.node(index)
        col = index.column()
        if col == KEY_COLUMN and node is not self.root and node.parent.type == pn.DICTIONARY:
            f |= Qt.ItemFlag.ItemIsEditable
        elif col == TYPE_COLUMN:
            f |= Qt.ItemFlag.ItemIsEditable
        elif col == VALUE_COLUMN and not node.is_container:
            f |= Qt.ItemFlag.ItemIsEditable
        return f

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        node = self.node(index)
        col = index.column()
        if role == NodeRole:
            return node
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if col == KEY_COLUMN:
                return "Root" if node is self.root else node.display_key()
            if col == TYPE_COLUMN:
                return node.type
            if role == Qt.ItemDataRole.EditRole and not node.is_container:
                return pn.format_value(node.value, preview=False)
            text = node.summary()
            return text.replace("\n", "\\n") if node.type == pn.STRING else text
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == VALUE_COLUMN and node.type == pn.DATA:
                return f"{len(node.value):,} bytes"
            if col == VALUE_COLUMN and node.type == pn.STRING and len(node.value) > 60:
                return node.value[:2000]
            if col == KEY_COLUMN and node is not self.root:
                return self.key_path(node)
        return None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if not index.isValid() or role != Qt.ItemDataRole.EditRole:
            return False
        node = self.node(index)
        col = index.column()
        if col == KEY_COLUMN:
            return self.rename(node, str(value))
        if col == TYPE_COLUMN:
            return self.change_type(node, str(value))
        if col == VALUE_COLUMN:
            return self.set_value(node, value)
        return False

    # ------------------------------------------------------------------ helpers
    def key_path(self, node: PlistNode) -> str:
        parts = []
        while node is not self.root and node.parent is not None:
            parts.append(f"[{node.row()}]" if node.parent.type == pn.ARRAY else node.key)
            node = node.parent
        return " -> ".join(reversed(parts)) or "Root"

    def _report(self, message: str) -> bool:
        self.error.emit(message)
        return False

    # ------------------------------------------------------------------ edit API (undoable)
    def rename(self, node: PlistNode, new_key: str) -> bool:
        if node.parent is None or node.parent.type != pn.DICTIONARY or new_key == node.key:
            return False
        if not new_key:
            return self._report("Keys can't be empty")
        if any(c.key == new_key for c in node.parent.children if c is not node):
            return self._report(f"A key named “{new_key}” already exists here")
        self.undo_stack.push(_RenameCommand(self, node.path(), node.key, new_key))
        return True

    def change_type(self, node: PlistNode, new_type: str) -> bool:
        if new_type == node.type:
            return False
        if new_type not in pn.ALL_TYPES:
            return self._report(f"Unknown type {new_type}")
        if node is self.root and new_type not in pn.CONTAINER_TYPES:
            return self._report("The root must be a Dictionary or an Array")
        old = node.to_python()
        new = pn.convert_value(old, new_type)
        self.undo_stack.push(_ReplaceCommand(self, node.path(), old, new, f"Change Type to {new_type}"))
        return True

    def set_value(self, node: PlistNode, value: Any) -> bool:
        if node.is_container:
            return False
        try:
            new = value if (not isinstance(value, str) or node.type == pn.STRING) \
                else pn.parse_value(node.type, value)
            if pn.type_of(new) != node.type:
                new = pn.parse_value(node.type, str(value))
        except ValueError as exc:
            return self._report(str(exc))
        old = node.value
        if new == old and type(new) is type(old):
            return False
        self.undo_stack.push(_ReplaceCommand(self, node.path(), old, new, "Edit Value"))
        return True

    def insert(self, parent: PlistNode, row: int, value: Any, key: Optional[str] = None,
               text: str = "Add Item") -> Optional[Path]:
        if not parent.is_container:
            return None
        if parent.type == pn.DICTIONARY:
            key = parent.unique_key(key or "New item")
        else:
            key = None
        row = max(0, min(row, len(parent.children)))
        self.undo_stack.push(_InsertCommand(self, parent.path(), row, key, value, text))
        return parent.path() + (row,)

    def add_sibling(self, node: PlistNode, value: Any = "", key: Optional[str] = None) -> Optional[Path]:
        if node is self.root or node.parent is None:
            return self.insert(self.root, len(self.root.children), value, key)
        return self.insert(node.parent, node.row() + 1, value, key)

    def add_child(self, node: PlistNode, value: Any = "", key: Optional[str] = None) -> Optional[Path]:
        if not node.is_container:
            return self.add_sibling(node, value, key)
        return self.insert(node, len(node.children), value, key, "Add Child")

    def remove(self, nodes: list[PlistNode]) -> bool:
        nodes = [n for n in nodes if n is not self.root and n.parent is not None]
        # Drop nodes whose ancestor is also being removed.
        chosen = set(map(id, nodes))

        def has_chosen_ancestor(n):
            p = n.parent
            while p is not None:
                if id(p) in chosen:
                    return True
                p = p.parent
            return False

        nodes = [n for n in nodes if not has_chosen_ancestor(n)]
        if not nodes:
            return False
        # Remove from the bottom up so earlier paths stay valid.
        paths = sorted((n.path() for n in nodes), reverse=True)
        self.undo_stack.beginMacro("Delete" if len(paths) == 1 else f"Delete {len(paths)} Items")
        for p in paths:
            self.undo_stack.push(_RemoveCommand(self, p))
        self.undo_stack.endMacro()
        return True

    def move(self, node: PlistNode, delta: int) -> bool:
        if node is self.root or node.parent is None:
            return False
        src = node.row()
        dst = src + delta
        if not 0 <= dst < len(node.parent.children):
            return False
        self.undo_stack.push(_MoveCommand(self, node.parent.path(), src, dst))
        return True

    def sort_keys(self, node: PlistNode) -> bool:
        if node.type != pn.DICTIONARY or len(node.children) < 2:
            return False
        old = node.to_python()
        new = dict(sorted(old.items(), key=lambda kv: kv[0].lower()))
        if list(new) == list(old):
            return False
        self.undo_stack.push(_ReplaceCommand(self, node.path(), old, new, "Sort Keys"))
        return True

    # ------------------------------------------------------------------ primitives (no undo)
    def _replace(self, path: Path, value: Any) -> None:
        node = self.node_at(path)
        idx = self.index_for(node)
        if node.children:
            self.beginRemoveRows(idx, 0, len(node.children) - 1)
            node.children = []
            self.endRemoveRows()
        fresh = PlistNode.from_python(value, node.key, node.parent)
        node.type, node.value = fresh.type, fresh.value
        if fresh.children:
            self.beginInsertRows(idx, 0, len(fresh.children) - 1)
            node.children = fresh.children
            for c in node.children:
                c.parent = node
            self.endInsertRows()
        self.dataChanged.emit(idx, self.index_for(node, VALUE_COLUMN))
        self.focus_requested.emit(path)

    def _set_key(self, path: Path, key: str) -> None:
        node = self.node_at(path)
        node.key = key
        idx = self.index_for(node)
        self.dataChanged.emit(idx, idx)
        self.focus_requested.emit(path)

    def _refresh_container(self, parent: PlistNode, from_row: int = 0) -> None:
        """Update the parent's summary and, for arrays, the "Item N" labels after ``from_row``."""
        if parent is not self._holder:
            pidx = self.index_for(parent, VALUE_COLUMN)
            self.dataChanged.emit(pidx, pidx)
        if parent.type == pn.ARRAY and from_row < len(parent.children):
            pidx = self.index_for(parent)
            self.dataChanged.emit(self.index(from_row, 0, pidx),
                                  self.index(len(parent.children) - 1, 0, pidx))

    def _insert(self, parent_path: Path, row: int, key: Optional[str], value: Any) -> None:
        parent = self.node_at(parent_path)
        node = PlistNode.from_python(value, key, parent)
        self.beginInsertRows(self.index_for(parent), row, row)
        parent.children.insert(row, node)
        self.endInsertRows()
        self._refresh_container(parent, row)
        self.focus_requested.emit(parent_path + (row,))

    def _remove(self, parent_path: Path, row: int) -> tuple[Optional[str], Any]:
        parent = self.node_at(parent_path)
        node = parent.children[row]
        snapshot = (node.key, node.to_python())
        self.beginRemoveRows(self.index_for(parent), row, row)
        del parent.children[row]
        self.endRemoveRows()
        self._refresh_container(parent, row)
        if parent.children:
            self.focus_requested.emit(parent_path + (min(row, len(parent.children) - 1),))
        else:
            self.focus_requested.emit(parent_path)
        return snapshot

    def _move(self, parent_path: Path, src: int, dst: int) -> None:
        parent = self.node_at(parent_path)
        pidx = self.index_for(parent)
        qt_dst = dst + 1 if dst > src else dst
        self.beginMoveRows(pidx, src, src, pidx, qt_dst)
        parent.children.insert(dst, parent.children.pop(src))
        self.endMoveRows()
        self._refresh_container(parent, min(src, dst))
        self.focus_requested.emit(parent_path + (dst,))


# ---------------------------------------------------------------------- undo commands

class _ReplaceCommand(QUndoCommand):
    def __init__(self, model, path, old, new, text):
        super().__init__(text)
        self.model, self.path, self.old, self.new = model, path, old, new

    def redo(self):
        self.model._replace(self.path, self.new)

    def undo(self):
        self.model._replace(self.path, self.old)


class _RenameCommand(QUndoCommand):
    def __init__(self, model, path, old, new):
        super().__init__("Rename Key")
        self.model, self.path, self.old, self.new = model, path, old, new

    def redo(self):
        self.model._set_key(self.path, self.new)

    def undo(self):
        self.model._set_key(self.path, self.old)


class _InsertCommand(QUndoCommand):
    def __init__(self, model, parent_path, row, key, value, text):
        super().__init__(text)
        self.model, self.parent_path, self.row, self.key, self.value = model, parent_path, row, key, value

    def redo(self):
        self.model._insert(self.parent_path, self.row, self.key, self.value)

    def undo(self):
        self.model._remove(self.parent_path, self.row)


class _RemoveCommand(QUndoCommand):
    def __init__(self, model, path):
        super().__init__("Delete")
        self.model, self.parent_path, self.row = model, path[:-1], path[-1]
        self.snapshot = None

    def redo(self):
        self.snapshot = self.model._remove(self.parent_path, self.row)

    def undo(self):
        key, value = self.snapshot
        self.model._insert(self.parent_path, self.row, key, value)


class _MoveCommand(QUndoCommand):
    def __init__(self, model, parent_path, src, dst):
        super().__init__("Move")
        self.model, self.parent_path, self.src, self.dst = model, parent_path, src, dst

    def redo(self):
        self.model._move(self.parent_path, self.src, self.dst)

    def undo(self):
        self.model._move(self.parent_path, self.dst, self.src)
