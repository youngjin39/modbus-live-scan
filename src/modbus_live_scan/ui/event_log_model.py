"""Capped Qt table model for immutable evidence rows."""

from PySide6 import QtCore

from modbus_live_scan.capture.event_rows import EVENT_ROW_LIMIT, EventLogRow

_COMMON_COLUMNS = (
    ("Timestamp", "timestamp"),
    ("Slave", "slave"),
    ("Function", "function"),
    ("Status", "status"),
    ("Confidence", "confidence"),
    ("Summary", "summary"),
    ("Frame / Transaction ID", "evidence_id"),
)


class EventLogTableModel(QtCore.QAbstractTableModel):
    def __init__(self, kind, parent=None, *, max_rows=EVENT_ROW_LIMIT):
        super().__init__(parent)
        self.max_rows = max_rows
        self.rows: list[EventLogRow] = []
        self.columns = _COMMON_COLUMNS
        if kind == "raw":
            self.columns += (("Hex", "raw_hex"), ("CRC", "crc"), ("Timing", "timing"))
        elif kind == "decoded":
            self.columns += (("Direction", "direction"),)

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.columns)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            value = getattr(self.rows[index.row()], self.columns[index.column()][1])
            return "" if value is None else str(value)
        if role == QtCore.Qt.ItemDataRole.UserRole:
            return self.rows[index.row()]
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if (
            orientation == QtCore.Qt.Orientation.Horizontal
            and role == QtCore.Qt.ItemDataRole.DisplayRole
        ):
            return self.columns[section][0]
        return None

    def append_rows(self, rows):
        if not rows:
            return
        # Retain only the latest bounded window even when a worker batch exceeds the cap.
        self.beginResetModel()
        self.rows = (self.rows + list(rows))[-self.max_rows :]
        self.endResetModel()

    def clear(self):
        self.beginResetModel()
        self.rows.clear()
        self.endResetModel()
