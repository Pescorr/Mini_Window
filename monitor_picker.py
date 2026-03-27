"""モニター選択ダイアログ"""

import win32api

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QTreeWidget,
    QTreeWidgetItem,
    QDialogButtonBox,
    QHeaderView,
)
from PySide6.QtCore import Qt


def enumerate_monitors() -> list[dict]:
    """接続中のモニター情報を列挙する。"""
    monitors = []
    for hmon, _hdc, rect in win32api.EnumDisplayMonitors(None, None):
        info = win32api.GetMonitorInfo(hmon)
        left, top, right, bottom = info["Monitor"]
        monitors.append({
            "handle": hmon,
            "device": info["Device"],
            "rect": (left, top, right, bottom),
            "width": right - left,
            "height": bottom - top,
            "is_primary": bool(info["Flags"] & 1),
        })
    return monitors


class MonitorPickerDialog(QDialog):
    """モニター選択ダイアログ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Display")
        self.setMinimumSize(420, 260)
        self._selected: dict | None = None

        layout = QVBoxLayout(self)

        # モニター一覧
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Display", "Resolution", "Primary"])
        self._tree.setRootIsDecorated(False)
        self._tree.setAlternatingRowColors(True)
        self._tree.header().setStretchLastSection(False)
        self._tree.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self._tree.header().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._tree.header().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self._tree)

        # OK / Cancel
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._populate()

    def _populate(self):
        self._tree.clear()
        monitors = enumerate_monitors()
        for mon in monitors:
            device = mon["device"].replace("\\\\.\\", "")
            res = f"{mon['width']}x{mon['height']}"
            primary = "Yes" if mon["is_primary"] else ""
            item = QTreeWidgetItem([device, res, primary])
            item.setData(0, Qt.ItemDataRole.UserRole, mon)
            self._tree.addTopLevelItem(item)
        # 最初のアイテムを選択
        if self._tree.topLevelItemCount() > 0:
            self._tree.setCurrentItem(self._tree.topLevelItem(0))

    def _on_double_click(self, item: QTreeWidgetItem, _column: int):
        self._selected = item.data(0, Qt.ItemDataRole.UserRole)
        self.accept()

    def _accept(self):
        current = self._tree.currentItem()
        if current:
            self._selected = current.data(0, Qt.ItemDataRole.UserRole)
            self.accept()

    def selected_monitor(self) -> dict | None:
        return self._selected
