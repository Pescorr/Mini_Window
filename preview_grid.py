"""複数ウィンドウをグリッド表示するコンテナウィンドウ"""

import math
from dataclasses import dataclass, field

import win32gui
import win32con

from PySide6.QtWidgets import QWidget, QMenu
from PySide6.QtCore import Qt, QTimer, QPoint, QRect, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QFont, QCursor, QPixmap

from capture import WindowCapture
from config import (
    DEFAULT_OPACITY,
    MIN_WIDTH,
    MIN_HEIGHT,
    RESIZE_MARGIN,
    HEALTH_CHECK_INTERVAL,
    CAPTURE_INTERVAL,
    GRID_CELL_MIN_WIDTH,
    GRID_CELL_MIN_HEIGHT,
    GRID_TITLE_BAR_HEIGHT,
    GRID_CELL_PADDING,
)

_CURSOR_MAP = {
    "left": Qt.CursorShape.SizeHorCursor,
    "right": Qt.CursorShape.SizeHorCursor,
    "top": Qt.CursorShape.SizeVerCursor,
    "bottom": Qt.CursorShape.SizeVerCursor,
    "top-left": Qt.CursorShape.SizeFDiagCursor,
    "bottom-right": Qt.CursorShape.SizeFDiagCursor,
    "top-right": Qt.CursorShape.SizeBDiagCursor,
    "bottom-left": Qt.CursorShape.SizeBDiagCursor,
}


@dataclass
class _CellInfo:
    hwnd: int
    title: str
    capture: WindowCapture
    pixmap: QPixmap | None = None
    alive: bool = True
    rect: QRect = field(default_factory=QRect)


class PreviewGridWindow(QWidget):
    """フレームレス・常時最前面のグリッドプレビューウィンドウ。

    複数ウィンドウのキャプチャをグリッド状に配置して表示する。
    """

    closed = Signal()

    def __init__(self, windows: list[tuple[int, str]], parent=None):
        super().__init__(parent)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)

        # Build cells
        self._cells: list[_CellInfo] = []
        for hwnd, title in windows:
            self._cells.append(
                _CellInfo(hwnd=hwnd, title=title, capture=WindowCapture(hwnd))
            )

        self._click_through = False

        # Poll timer
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)

        # Health check
        self._health_timer = QTimer(self)
        self._health_timer.timeout.connect(self._check_sources)
        self._health_timer.start(HEALTH_CHECK_INTERVAL)

        # Drag state
        self._dragging = False
        self._drag_start = QPoint()
        self._drag_origin = QPoint()

        # Resize state
        self._resizing = False
        self._resize_edge = None
        self._resize_start = QPoint()
        self._resize_geom = QRect()

        # Hover state
        self._hover = False
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._hide_hover)

        # Size the container
        cols, rows = self._compute_grid_dimensions(len(self._cells))
        pad = GRID_CELL_PADDING
        w = cols * GRID_CELL_MIN_WIDTH + pad * (cols + 1)
        h = rows * (GRID_CELL_MIN_HEIGHT + GRID_TITLE_BAR_HEIGHT) + pad * (rows + 1)
        self.resize(w, h)
        self.setMinimumSize(
            GRID_CELL_MIN_WIDTH + pad * 2,
            GRID_CELL_MIN_HEIGHT + GRID_TITLE_BAR_HEIGHT + pad * 2,
        )
        self.setWindowOpacity(DEFAULT_OPACITY / 255.0)
        self.setWindowTitle("Mini Window - Grid Preview")

    # ── Grid layout ───────────────────────────────────

    @staticmethod
    def _compute_grid_dimensions(count: int) -> tuple[int, int]:
        if count <= 0:
            return (1, 1)
        if count <= 3:
            return (count, 1)
        cols = math.ceil(math.sqrt(count))
        rows = math.ceil(count / cols)
        return (cols, rows)

    def _compute_cell_rects(self):
        count = len(self._cells)
        if count == 0:
            return
        cols, rows = self._compute_grid_dimensions(count)
        pad = GRID_CELL_PADDING
        avail_w = self.width() - pad * (cols + 1)
        avail_h = self.height() - pad * (rows + 1)
        cell_w = max(1, avail_w // cols)
        cell_h = max(1, avail_h // rows)
        for i, cell in enumerate(self._cells):
            col = i % cols
            row = i // cols
            x = pad + col * (cell_w + pad)
            y = pad + row * (cell_h + pad)
            cell.rect = QRect(x, y, cell_w, cell_h)

    # ── Lifecycle ─────────────────────────────────────

    def showEvent(self, event):
        super().showEvent(event)
        for cell in self._cells:
            cell.capture.start()
        self._poll_timer.start(CAPTURE_INTERVAL)
        self._compute_cell_rects()

    def closeEvent(self, event):
        self._poll_timer.stop()
        self._health_timer.stop()
        for cell in self._cells:
            cell.capture.stop()
        self.closed.emit()
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._compute_cell_rects()

    # ── Capture polling ───────────────────────────────

    def _on_poll_tick(self):
        any_updated = False
        for cell in self._cells:
            if not cell.alive:
                continue
            pixmap = cell.capture.get_pixmap()
            if pixmap is not None:
                cell.pixmap = pixmap
                any_updated = True
        if any_updated:
            self.update()

    # ── Health check ──────────────────────────────────

    def _check_sources(self):
        for cell in self._cells:
            alive = win32gui.IsWindow(cell.hwnd)
            if alive != cell.alive:
                cell.alive = alive
                if not alive:
                    cell.capture.stop()
                self.update()

    # ── Paint ─────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(30, 30, 30))

        title_h = GRID_TITLE_BAR_HEIGHT

        for cell in self._cells:
            r = cell.rect
            if r.isEmpty():
                continue

            # Title bar
            title_rect = QRect(r.x(), r.y(), r.width(), title_h)
            p.fillRect(title_rect, QColor(50, 50, 55))
            p.setPen(QColor(200, 200, 200))
            p.setFont(QFont("Segoe UI", 8))
            text_rect = QRect(r.x() + 4, r.y(), r.width() - 8, title_h)
            elided = p.fontMetrics().elidedText(
                cell.title, Qt.TextElideMode.ElideRight, text_rect.width()
            )
            p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, elided)

            # Preview area
            preview_rect = QRect(r.x(), r.y() + title_h, r.width(), r.height() - title_h)
            p.fillRect(preview_rect, QColor(0, 0, 0))

            if not cell.alive:
                p.setPen(QColor(150, 150, 150))
                p.setFont(QFont("Segoe UI", 9))
                p.drawText(preview_rect, Qt.AlignmentFlag.AlignCenter, "Window closed")
            elif cell.pixmap is not None:
                pw = cell.pixmap.width()
                ph = cell.pixmap.height()
                if pw > 0 and ph > 0:
                    pr = preview_rect
                    scale = min(pr.width() / pw, pr.height() / ph)
                    tw = pw * scale
                    th = ph * scale
                    ox = pr.x() + (pr.width() - tw) / 2
                    oy = pr.y() + (pr.height() - th) / 2
                    p.drawPixmap(
                        QRectF(ox, oy, tw, th),
                        cell.pixmap,
                        QRectF(0, 0, pw, ph),
                    )

            # Cell border
            p.setPen(QColor(80, 80, 80))
            p.drawRect(r.adjusted(0, 0, -1, -1))

        # Outer border
        p.setPen(QColor(100, 100, 100))
        p.drawRect(0, 0, self.width() - 1, self.height() - 1)
        p.end()

    # ── Mouse: drag & resize ──────────────────────────

    def _edge_at(self, pos: QPoint) -> str | None:
        m = RESIZE_MARGIN
        r = self.rect()
        l = pos.x() < m
        ri = pos.x() > r.width() - m
        t = pos.y() < m
        b = pos.y() > r.height() - m
        if t and l:
            return "top-left"
        if t and ri:
            return "top-right"
        if b and l:
            return "bottom-left"
        if b and ri:
            return "bottom-right"
        if l:
            return "left"
        if ri:
            return "right"
        if t:
            return "top"
        if b:
            return "bottom"
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            edge = self._edge_at(event.pos())
            if edge:
                self._resizing = True
                self._resize_edge = edge
                self._resize_start = event.globalPosition().toPoint()
                self._resize_geom = self.geometry()
            else:
                self._dragging = True
                self._drag_start = event.globalPosition().toPoint()
                self._drag_origin = self.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            delta = event.globalPosition().toPoint() - self._drag_start
            self.move(self._drag_origin + delta)
        elif self._resizing:
            self._do_resize(event.globalPosition().toPoint())
        else:
            edge = self._edge_at(event.pos())
            if edge:
                self.setCursor(QCursor(_CURSOR_MAP[edge]))
            else:
                self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._dragging = False
        self._resizing = False
        self._resize_edge = None
        super().mouseReleaseEvent(event)

    def _do_resize(self, global_pos: QPoint):
        dx = global_pos.x() - self._resize_start.x()
        dy = global_pos.y() - self._resize_start.y()
        g = QRect(self._resize_geom)
        edge = self._resize_edge

        if "left" in edge:
            g.setLeft(g.left() + dx)
        if "right" in edge:
            g.setRight(g.right() + dx)
        if "top" in edge:
            g.setTop(g.top() + dy)
        if "bottom" in edge:
            g.setBottom(g.bottom() + dy)

        if g.width() < MIN_WIDTH:
            if "left" in edge:
                g.setLeft(g.right() - MIN_WIDTH)
            else:
                g.setRight(g.left() + MIN_WIDTH)
        if g.height() < MIN_HEIGHT:
            if "top" in edge:
                g.setTop(g.bottom() - MIN_HEIGHT)
            else:
                g.setBottom(g.top() + MIN_HEIGHT)

        self.setGeometry(g)

    # ── Hover ─────────────────────────────────────────

    def enterEvent(self, event):
        self._hover = True
        self._hover_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_timer.start(800)
        super().leaveEvent(event)

    def _hide_hover(self):
        self._hover = False

    # ── Keyboard ──────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        super().keyPressEvent(event)

    # ── Cell helpers ──────────────────────────────────

    def _cell_at_pos(self, pos: QPoint) -> int:
        for i, cell in enumerate(self._cells):
            if cell.rect.contains(pos):
                return i
        return -1

    def _remove_cell(self, index: int):
        if 0 <= index < len(self._cells):
            cell = self._cells.pop(index)
            cell.capture.stop()
            if not self._cells:
                self.close()
                return
            self._compute_cell_rects()
            self.update()

    # ── Context menu ──────────────────────────────────

    def contextMenuEvent(self, event):
        menu = QMenu(self)

        # Opacity submenu
        opacity_menu = menu.addMenu("Opacity")
        for pct in (100, 75, 50, 25):
            act = opacity_menu.addAction(f"{pct}%")
            act.setCheckable(True)
            act.setChecked(int(self.windowOpacity() * 100 + 0.5) == pct)
            act.triggered.connect(lambda checked, p=pct: self._set_opacity(p))

        # Click-through
        ct = menu.addAction("Click-through")
        ct.setCheckable(True)
        ct.setChecked(self._click_through)
        ct.triggered.connect(self._toggle_click_through)

        menu.addSeparator()

        # Remove individual cells
        cell_idx = self._cell_at_pos(event.pos())
        if cell_idx >= 0:
            cell = self._cells[cell_idx]
            remove_act = menu.addAction(f"Remove: {cell.title}")
            remove_act.triggered.connect(lambda checked, i=cell_idx: self._remove_cell(i))
            menu.addSeparator()

        menu.addAction("Close", self.close)
        menu.exec(event.globalPos())

    def _set_opacity(self, pct: int):
        self.setWindowOpacity(pct / 100.0)

    def _toggle_click_through(self):
        self._click_through = not self._click_through
        hwnd = int(self.winId())
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        if self._click_through:
            style |= win32con.WS_EX_TRANSPARENT
        else:
            style &= ~win32con.WS_EX_TRANSPARENT
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, style)
