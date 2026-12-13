"""Run with:  python -m unittest discover tests"""
import datetime as dt
import os
import plistlib
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QAbstractItemModelTester
from PySide6.QtWidgets import QApplication

from lib import plistnode as pn
from lib.model import KEY_COLUMN, TYPE_COLUMN, VALUE_COLUMN, PlistModel

app = QApplication.instance() or QApplication([])

SAMPLE = {
    "aString": "Doodah",
    "aList": ["A", "B", 12, 32.1, [1, 2, 3]],
    "aFloat": 0.1,
    "anInt": 728,
    "aDict": {"t": True, "f": False, "s": "<hello & hi>"},
    "someData": b"<binary gunk>",
    "aDate": dt.datetime(2024, 5, 6, 7, 8, 9),
}


class PlistNodeTests(unittest.TestCase):
    def test_round_trip_preserves_values_and_order(self):
        node = pn.PlistNode.from_python(SAMPLE)
        self.assertEqual(node.to_python(), SAMPLE)
        self.assertEqual(list(node.to_python()), list(SAMPLE))

    def test_dumps_keeps_key_order(self):
        raw = pn.dumps({"b": 1, "a": 2})
        self.assertEqual(list(plistlib.loads(raw)), ["b", "a"])

    def test_bool_parsing(self):  # old code turned "False" into True
        self.assertIs(pn.parse_value(pn.BOOLEAN, "false"), False)
        self.assertIs(pn.parse_value(pn.BOOLEAN, "True"), True)
        with self.assertRaises(ValueError):
            pn.parse_value(pn.BOOLEAN, "maybe")

    def test_numbers(self):
        self.assertEqual(pn.parse_value(pn.INTEGER, " -42 "), -42)
        self.assertEqual(pn.parse_value(pn.INTEGER, "0x10"), 16)
        self.assertEqual(pn.parse_value(pn.REAL, "1"), 1.0)  # old regex rejected this
        self.assertEqual(pn.parse_value(pn.REAL, "1e3"), 1000.0)
        with self.assertRaises(ValueError):
            pn.parse_value(pn.INTEGER, str(2 ** 64))

    def test_data_and_date(self):
        self.assertEqual(pn.parse_value(pn.DATA, "<0a0b 0c>"), b"\x0a\x0b\x0c")
        self.assertEqual(pn.format_value(b"\x01\x02\x03\x04\x05"), "<01020304 05>")
        d = dt.datetime(2020, 1, 2, 3, 4, 5)
        self.assertEqual(pn.parse_value(pn.DATE, pn.format_value(d)), d)

    def test_conversions(self):
        self.assertEqual(pn.convert_value("12", pn.INTEGER), 12)
        self.assertEqual(pn.convert_value("abc", pn.INTEGER), 0)
        self.assertEqual(pn.convert_value({"a": 1, "b": 2}, pn.ARRAY), [1, 2])
        self.assertEqual(pn.convert_value([5], pn.DICTIONARY), {"Item 0": 5})
        self.assertEqual(pn.convert_value(3, pn.STRING), "3")

    def test_binary_detection(self):
        raw = plistlib.dumps({"x": 1}, fmt=plistlib.FMT_BINARY)
        value, fmt = pn.loads(raw)
        self.assertEqual(fmt, plistlib.FMT_BINARY)
        self.assertEqual(value, {"x": 1})


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.model = PlistModel()
        self.tester = QAbstractItemModelTester(
            self.model, QAbstractItemModelTester.FailureReportingMode.Fatal)
        self.model.load(SAMPLE)
        self.errors = []
        self.model.error.connect(self.errors.append)

    def idx(self, *path, col=0):
        return self.model.index_at((0,) + path, col)

    def test_root_row(self):
        self.assertEqual(self.model.rowCount(), 1)
        self.assertEqual(self.model.data(self.idx()), "Root")
        self.assertEqual(self.model.data(self.idx(col=VALUE_COLUMN)), "7 key/value pairs")
        self.assertEqual(self.model.data(self.idx(1, 0)), "Item 0")

    def test_edit_value_and_undo(self):
        bool_idx = self.idx(4, 1, col=VALUE_COLUMN)
        self.assertTrue(self.model.setData(bool_idx, "true"))
        self.assertIs(self.model.to_python()["aDict"]["f"], True)
        self.model.undo_stack.undo()
        self.assertIs(self.model.to_python()["aDict"]["f"], False)

    def test_invalid_value_rejected(self):
        self.assertFalse(self.model.setData(self.idx(3, col=VALUE_COLUMN), "12abc"))
        self.assertEqual(self.model.to_python()["anInt"], 728)
        self.assertTrue(self.errors)

    def test_rename_and_duplicates(self):
        self.assertTrue(self.model.setData(self.idx(0), "renamed"))
        self.assertEqual(list(self.model.to_python())[0], "renamed")
        self.assertFalse(self.model.setData(self.idx(0), "anInt"))
        self.assertFalse(self.model.flags(self.idx(1, 0)) & Qt.ItemFlag.ItemIsEditable)  # array item

    def test_change_type_keeps_tree_consistent(self):
        self.assertTrue(self.model.setData(self.idx(4, col=TYPE_COLUMN), pn.ARRAY))
        self.assertEqual(self.model.to_python()["aDict"], [True, False, "<hello & hi>"])
        self.model.undo_stack.undo()
        self.assertEqual(self.model.to_python(), SAMPLE)
        self.assertFalse(self.model.setData(self.idx(col=TYPE_COLUMN), pn.STRING))

    def test_add_remove_move(self):
        m = self.model
        m.add_child(m.node_at((0, 1)), 99)
        self.assertEqual(m.to_python()["aList"][-1], 99)
        m.add_sibling(m.node_at((0, 0)), "x")
        self.assertEqual(list(m.to_python())[1], "New item")
        m.move(m.node_at((0, 2, 0)), 1)  # aList is now row 2
        self.assertEqual(m.to_python()["aList"][:2], ["B", "A"])
        m.remove([m.node_at((0, 1)), m.node_at((0, 2, 0)), m.node_at((0, 2))])
        self.assertNotIn("aList", m.to_python())
        self.assertNotIn("New item", m.to_python())
        while m.undo_stack.canUndo():
            m.undo_stack.undo()
        self.assertEqual(m.to_python(), SAMPLE)

    def test_sort_keys(self):
        m = self.model
        self.assertTrue(m.sort_keys(m.root))
        self.assertEqual(list(m.to_python()), sorted(SAMPLE, key=str.lower))


if __name__ == "__main__":
    unittest.main()
