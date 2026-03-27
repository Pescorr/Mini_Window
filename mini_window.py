"""Mini Window - ライブウィンドウプレビューアプリ

任意のウィンドウのDWMサムネイルを常時最前面のフローティングウィンドウとして表示する。

Usage:
    python mini_window.py
"""

import sys
import os
import ctypes

from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QDialog
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QAction
from PySide6.QtCore import Qt

from config import APP_NAME
from thumbnail_widget import ThumbnailWindow
from preview_grid import PreviewGridWindow
from window_picker import WindowPickerDialog
from subdisplay_widget import SubDisplayWidget
from monitor_picker import MonitorPickerDialog


class MiniWindowApp:
    """アプリケーションコントローラー。"""

    def __init__(self):
        # DPI awareness
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self._app = QApplication(sys.argv)
        self._app.setQuitOnLastWindowClosed(False)
        self._app.setApplicationName(APP_NAME)

        self._thumbnails: list[ThumbnailWindow] = []
        self._grids: list[PreviewGridWindow] = []
        self._subdisplays: list[SubDisplayWidget] = []
        self._pid = os.getpid()

        # System tray
        self._tray = QSystemTrayIcon()
        self._tray.setIcon(self._make_icon())
        self._tray.setToolTip(APP_NAME)
        self._tray.activated.connect(self._on_tray_activated)

        self._build_tray_menu()
        self._tray.show()

    def _make_icon(self) -> QIcon:
        """Simple app icon drawn programmatically."""
        px = QPixmap(32, 32)
        px.fill(QColor(0, 0, 0, 0))
        p = QPainter(px)
        # Outer window
        p.setPen(QColor(100, 180, 255))
        p.setBrush(QColor(40, 40, 50))
        p.drawRoundedRect(1, 1, 30, 30, 4, 4)
        # Inner mini window
        p.setPen(QColor(100, 220, 160))
        p.setBrush(QColor(30, 60, 50))
        p.drawRoundedRect(14, 14, 15, 15, 2, 2)
        p.end()
        return QIcon(px)

    def _build_tray_menu(self):
        menu = QMenu()

        new_act = menu.addAction("New Preview...")
        new_act.triggered.connect(self.show_window_picker)

        display_act = menu.addAction("New Display Preview...")
        display_act.triggered.connect(self.show_monitor_picker)

        menu.addSeparator()

        self._previews_menu = menu.addMenu("Active Previews")
        self._previews_menu.setEnabled(False)

        close_all = menu.addAction("Close All")
        close_all.triggered.connect(self.close_all)

        menu.addSeparator()

        quit_act = menu.addAction("Quit")
        quit_act.triggered.connect(self.quit_app)

        self._tray.setContextMenu(menu)

    def _update_previews_menu(self):
        self._previews_menu.clear()
        has_items = (bool(self._thumbnails) or bool(self._grids)
                     or bool(self._subdisplays))
        self._previews_menu.setEnabled(has_items)
        if not has_items:
            return
        for thumb in self._thumbnails:
            act = self._previews_menu.addAction(thumb._source_title)
            act.triggered.connect(thumb.activateWindow)
        for grid in self._grids:
            titles = ", ".join(c.title for c in grid._cells[:3])
            if len(grid._cells) > 3:
                titles += f" +{len(grid._cells) - 3}"
            act = self._previews_menu.addAction(f"[Grid] {titles}")
            act.triggered.connect(grid.activateWindow)
        for sd in self._subdisplays:
            act = self._previews_menu.addAction(f"[Display] {sd._monitor_name}")
            act.triggered.connect(sd.activateWindow)

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_window_picker()

    def show_window_picker(self):
        dialog = WindowPickerDialog(exclude_pid=self._pid)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            windows = dialog.selected_windows()
            if not windows:
                return
            if len(windows) == 1:
                hwnd, title = windows[0]
                self._create_thumbnail(hwnd, title)
            else:
                self._create_grid(windows)

    def _create_thumbnail(self, hwnd: int, title: str):
        thumb = ThumbnailWindow(hwnd, title)
        thumb.closed.connect(lambda t=thumb: self._on_closed(t))
        thumb.show()
        self._thumbnails.append(thumb)
        self._update_previews_menu()

    def _create_grid(self, windows: list[tuple[int, str]]):
        grid = PreviewGridWindow(windows)
        grid.closed.connect(lambda g=grid: self._on_grid_closed(g))
        grid.show()
        self._grids.append(grid)
        self._update_previews_menu()

    def _on_closed(self, thumb: ThumbnailWindow):
        if thumb in self._thumbnails:
            self._thumbnails.remove(thumb)
        self._update_previews_menu()

    def _on_grid_closed(self, grid: PreviewGridWindow):
        if grid in self._grids:
            self._grids.remove(grid)
        self._update_previews_menu()

    def show_monitor_picker(self):
        dialog = MonitorPickerDialog()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            monitor = dialog.selected_monitor()
            if monitor:
                self._create_subdisplay(monitor)

    def _create_subdisplay(self, monitor: dict):
        rect = monitor["rect"]
        name = monitor["device"].replace("\\\\.\\", "")
        widget = SubDisplayWidget(rect, name)
        widget.closed.connect(lambda w=widget: self._on_subdisplay_closed(w))
        widget.show()
        self._subdisplays.append(widget)
        self._update_previews_menu()

    def _on_subdisplay_closed(self, widget: SubDisplayWidget):
        if widget in self._subdisplays:
            self._subdisplays.remove(widget)
        self._update_previews_menu()

    def close_all(self):
        for thumb in list(self._thumbnails):
            thumb.close()
        for grid in list(self._grids):
            grid.close()
        for sd in list(self._subdisplays):
            sd.close()

    def quit_app(self):
        self.close_all()
        self._tray.hide()
        self._app.quit()

    def run(self) -> int:
        # Show picker on first launch
        self.show_window_picker()
        return self._app.exec()


def main():
    app = MiniWindowApp()
    sys.exit(app.run())


if __name__ == "__main__":
    main()
