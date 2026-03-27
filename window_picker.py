"""ウィンドウ選択ダイアログ"""

import ctypes
import ctypes.wintypes

import win32gui
import win32con
import win32process

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QDialogButtonBox,
    QHeaderView,
    QPushButton,
)
from PySide6.QtCore import Qt

# DwmGetWindowAttribute for detecting cloaked windows
_dwmapi = ctypes.windll.dwmapi
DWMWA_CLOAKED = 14


def _is_cloaked(hwnd: int) -> bool:
    val = ctypes.wintypes.DWORD()
    hr = _dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val)
    )
    return hr == 0 and val.value != 0


def enumerate_windows(exclude_pid: int = 0) -> list[tuple[int, str]]:
    """可視ウィンドウを列挙して (hwnd, title) のリストを返す。"""
    results: list[tuple[int, str]] = []

    def callback(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return True
        ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        if ex & win32con.WS_EX_TOOLWINDOW:
            return True
        owner = win32gui.GetWindow(hwnd, win32con.GW_OWNER)
        if owner and not (ex & win32con.WS_EX_APPWINDOW):
            return True
        if _is_cloaked(hwnd):
            return True
        # Exclude our own process
        if exclude_pid:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == exclude_pid:
                return True
        results.append((hwnd, title))
        return True

    win32gui.EnumWindows(callback, None)
    return results


class WindowPickerDialog(QDialog):
    """ウィンドウ選択ダイアログ。"""

    def __init__(self, exclude_pid: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Windows")
        self.setMinimumSize(480, 400)
        self._selected: list[tuple[int, str]] = []
        self._exclude_pid = exclude_pid

        layout = QVBoxLayout(self)

        # Search bar
        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter...")
        self._search.textChanged.connect(self._filter)
        layout.addWidget(self._search)

        # Select All / Deselect All
        select_bar = QHBoxLayout()
        select_all_btn = QPushButton("Select All")
        select_all_btn.clicked.connect(self._select_all)
        deselect_all_btn = QPushButton("Deselect All")
        deselect_all_btn.clicked.connect(self._deselect_all)
        select_bar.addWidget(select_all_btn)
        select_bar.addWidget(deselect_all_btn)
        select_bar.addStretch()
        layout.addLayout(select_bar)

        # Window list
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["Window Title", "HWND"])
        self._tree.setRootIsDecorated(False)
        self._tree.setAlternatingRowColors(True)
        self._tree.header().setStretchLastSection(False)
        self._tree.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self._tree.header().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self._tree)

        # Buttons
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._populate()
        self._search.setFocus()

    def _populate(self):
        self._tree.clear()
        windows = enumerate_windows(self._exclude_pid)
        for hwnd, title in windows:
            item = QTreeWidgetItem([title, hex(hwnd)])
            item.setData(0, Qt.ItemDataRole.UserRole, hwnd)
            item.setCheckState(0, Qt.CheckState.Unchecked)
            self._tree.addTopLevelItem(item)

    def _filter(self, text: str):
        text_lower = text.lower()
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            item.setHidden(text_lower not in item.text(0).lower())

    def _on_double_click(self, item: QTreeWidgetItem, column: int):
        if item.checkState(0) == Qt.CheckState.Checked:
            item.setCheckState(0, Qt.CheckState.Unchecked)
        else:
            item.setCheckState(0, Qt.CheckState.Checked)

    def _accept(self):
        self._selected = []
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item and not item.isHidden() and item.checkState(0) == Qt.CheckState.Checked:
                hwnd = item.data(0, Qt.ItemDataRole.UserRole)
                title = item.text(0)
                self._selected.append((hwnd, title))
        if self._selected:
            self.accept()

    def _select_all(self):
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item and not item.isHidden():
                item.setCheckState(0, Qt.CheckState.Checked)

    def _deselect_all(self):
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item:
                item.setCheckState(0, Qt.CheckState.Unchecked)

    def selected_windows(self) -> list[tuple[int, str]]:
        return self._selected

    def selected_window(self) -> tuple[int, str] | None:
        return self._selected[0] if self._selected else None
