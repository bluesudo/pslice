"""Qt-independent plist tree: nodes, type conversion, and text formatting/parsing."""
from __future__ import annotations

import datetime as _dt
import math
import plistlib
import re
from typing import Any, Optional

DICTIONARY = "Dictionary"
ARRAY = "Array"
BOOLEAN = "Boolean"
DATE = "Date"
DATA = "Data"
INTEGER = "Integer"
REAL = "Real"
STRING = "String"
UID = "UID"

#: Types offered in the type picker (UID only appears when loaded from a file).
EDITABLE_TYPES = [DICTIONARY, ARRAY, BOOLEAN, DATA, DATE, INTEGER, REAL, STRING]
ALL_TYPES = EDITABLE_TYPES + [UID]
CONTAINER_TYPES = (DICTIONARY, ARRAY)

INT_MIN = -(2 ** 63)
INT_MAX = 2 ** 64 - 1  # plist binary format allows unsigned 64-bit as the upper bound

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
DATA_PREVIEW_BYTES = 48


class PlistValueError(ValueError):
    """Raised when text cannot be converted to a plist value; message is user-facing."""


def type_of(value: Any) -> str:
    # bool must be checked before int: bool is a subclass of int.
    if isinstance(value, bool):
        return BOOLEAN
    if isinstance(value, plistlib.UID):
        return UID
    if isinstance(value, int):
        return INTEGER
    if isinstance(value, float):
        return REAL
    if isinstance(value, str):
        return STRING
    if isinstance(value, (bytes, bytearray)):
        return DATA
    if isinstance(value, _dt.datetime):
        return DATE
    if isinstance(value, dict):
        return DICTIONARY
    if isinstance(value, (list, tuple)):
        return ARRAY
    raise TypeError(f"Unsupported plist value type: {type(value).__name__}")


def default_value(type_name: str) -> Any:
    return {
        DICTIONARY: {},
        ARRAY: [],
        BOOLEAN: False,
        DATE: _dt.datetime.now().replace(microsecond=0),
        DATA: b"",
        INTEGER: 0,
        REAL: 0.0,
        STRING: "",
        UID: plistlib.UID(0),
    }[type_name]


# --------------------------------------------------------------------------- text

def format_value(value: Any, preview: bool = True) -> str:
    """Human-readable text for a scalar value (containers are summarised)."""
    t = type_of(value)
    if t == BOOLEAN:
        return "true" if value else "false"
    if t == INTEGER:
        return str(value)
    if t == UID:
        return str(value.data)
    if t == REAL:
        return repr(float(value))
    if t == STRING:
        return value
    if t == DATE:
        return value.strftime(DATE_FORMAT)
    if t == DATA:
        data = bytes(value)
        shown = data[:DATA_PREVIEW_BYTES] if preview else data
        groups = [shown[i:i + 4].hex() for i in range(0, len(shown), 4)]
        text = " ".join(groups)
        if preview and len(data) > DATA_PREVIEW_BYTES:
            text += " …"
        return f"<{text}>"
    if t == DICTIONARY:
        n = len(value)
        return f"{n} key/value pair" + ("" if n == 1 else "s")
    if t == ARRAY:
        n = len(value)
        return f"{n} item" + ("" if n == 1 else "s")
    return str(value)


_INT_RE = re.compile(r"^[+-]?(0x[0-9a-f]+|\d+)$", re.IGNORECASE)


def parse_value(type_name: str, text: str) -> Any:
    """Parse user-entered text into a value of ``type_name``. Raises PlistValueError."""
    s = text.strip()
    if type_name == STRING:
        return text
    if type_name == BOOLEAN:
        low = s.lower()
        if low in ("true", "yes", "1", "y", "on"):
            return True
        if low in ("false", "no", "0", "n", "off"):
            return False
        raise PlistValueError("Boolean must be true or false")
    if type_name in (INTEGER, UID):
        if not _INT_RE.match(s):
            raise PlistValueError(f"'{s}' is not a whole number")
        n = int(s, 0) if s.lower().lstrip("+-").startswith("0x") else int(s)
        if type_name == UID:
            if not 0 <= n < 2 ** 64:
                raise PlistValueError("UID must be between 0 and 2^64-1")
            return plistlib.UID(n)
        if not INT_MIN <= n <= INT_MAX:
            raise PlistValueError("Integer is out of the 64-bit range plists support")
        return n
    if type_name == REAL:
        try:
            f = float(s)
        except ValueError:
            raise PlistValueError(f"'{s}' is not a number") from None
        return f
    if type_name == DATE:
        for fmt in (DATE_FORMAT, "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return _dt.datetime.strptime(s, fmt)
            except ValueError:
                pass
        try:
            d = _dt.datetime.fromisoformat(s)
        except ValueError:
            raise PlistValueError("Date must look like YYYY-MM-DD HH:MM:SS") from None
        if d.tzinfo is not None:  # plists store UTC
            d = d.astimezone(_dt.timezone.utc).replace(tzinfo=None)
        return d
    if type_name == DATA:
        hexpart = re.sub(r"[\s<>]", "", s)
        if hexpart.endswith("…"):
            raise PlistValueError("Data preview is truncated; enter the full hex value")
        try:
            return bytes.fromhex(hexpart)
        except ValueError:
            raise PlistValueError("Data must be hexadecimal, e.g. <0a1b2c3d>") from None
    raise PlistValueError(f"{type_name} values can't be typed in directly")


def convert_value(value: Any, new_type: str) -> Any:
    """Best-effort conversion of an existing value to another type."""
    old_type = type_of(value)
    if old_type == new_type:
        return value
    if new_type == ARRAY and old_type == DICTIONARY:
        return list(value.values())
    if new_type == DICTIONARY and old_type == ARRAY:
        return {f"Item {i}": v for i, v in enumerate(value)}
    if new_type in CONTAINER_TYPES or old_type in CONTAINER_TYPES:
        return default_value(new_type)
    if new_type == STRING:
        return format_value(value, preview=False)
    if new_type == BOOLEAN and old_type in (INTEGER, REAL):
        return bool(value)
    if new_type == INTEGER and old_type == BOOLEAN:
        return int(value)
    if new_type == INTEGER and old_type == REAL and math.isfinite(value):
        return int(value)
    if new_type == INTEGER and old_type == UID:
        return value.data
    if new_type == REAL and old_type in (INTEGER, BOOLEAN):
        return float(value)
    if new_type == DATA and old_type == STRING:
        return value.encode("utf-8")
    if old_type == STRING:
        try:
            return parse_value(new_type, value)
        except ValueError:
            pass
    return default_value(new_type)


# --------------------------------------------------------------------------- tree

class PlistNode:
    __slots__ = ("key", "type", "value", "children", "parent")

    def __init__(self, key: Optional[str], type_name: str, value: Any = None,
                 parent: Optional["PlistNode"] = None):
        self.key = key
        self.type = type_name
        self.value = value  # scalars only; containers keep their data in children
        self.children: list[PlistNode] = []
        self.parent = parent

    # -- construction ------------------------------------------------------
    @classmethod
    def from_python(cls, value: Any, key: Optional[str] = None,
                    parent: Optional["PlistNode"] = None) -> "PlistNode":
        t = type_of(value)
        node = cls(key, t, None if t in CONTAINER_TYPES else value, parent)
        if t == DICTIONARY:
            node.children = [cls.from_python(v, str(k), node) for k, v in value.items()]
        elif t == ARRAY:
            node.children = [cls.from_python(v, None, node) for v in value]
        elif t == DATA:
            node.value = bytes(value)
        return node

    def to_python(self) -> Any:
        if self.type == DICTIONARY:
            return {c.key: c.to_python() for c in self.children}
        if self.type == ARRAY:
            return [c.to_python() for c in self.children]
        return self.value

    # -- helpers -----------------------------------------------------------
    @property
    def is_container(self) -> bool:
        return self.type in CONTAINER_TYPES

    def row(self) -> int:
        return self.parent.children.index(self) if self.parent else 0

    def path(self) -> tuple[int, ...]:
        rows = []
        node = self
        while node.parent is not None:
            rows.append(node.row())
            node = node.parent
        return tuple(reversed(rows))

    def display_key(self) -> str:
        if self.parent is None:
            return "Root"
        if self.parent.type == ARRAY:
            return f"Item {self.row()}"
        return self.key or ""

    def summary(self) -> str:
        if self.is_container:
            n = len(self.children)
            noun = "key/value pair" if self.type == DICTIONARY else "item"
            return f"{n} {noun}" + ("" if n == 1 else "s")
        return format_value(self.value)

    def count(self) -> int:
        return 1 + sum(c.count() for c in self.children)

    def unique_key(self, base: str = "New item") -> str:
        existing = {c.key for c in self.children}
        if base not in existing:
            return base
        i = 2
        while f"{base} {i}" in existing:
            i += 1
        return f"{base} {i}"


# --------------------------------------------------------------------------- files

def detect_format(raw: bytes) -> plistlib.PlistFormat:
    return plistlib.FMT_BINARY if raw[:8] == b"bplist00" else plistlib.FMT_XML


def loads(raw: bytes) -> tuple[Any, plistlib.PlistFormat]:
    fmt = detect_format(raw)
    return plistlib.loads(raw, fmt=fmt), fmt


def dumps(value: Any, fmt: plistlib.PlistFormat = plistlib.FMT_XML) -> bytes:
    # sort_keys=False keeps the user's key order instead of alphabetising on save.
    return plistlib.dumps(value, fmt=fmt, sort_keys=False)
