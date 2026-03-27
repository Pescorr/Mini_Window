"""サブディスプレイ表示専用プレビューウィンドウ

ダミーHDMI等で作成した仮想サブディスプレイの内容を
常時最前面のフローティングウィンドウとしてリアルタイム表示する。
マウスカーソルがサブディスプレイ上にある場合、プレビュー上にカーソル位置を描画する。
"""

import win32api
import win32gui
import win32con

from PySide6.QtWidgets import QWidget, QMenu
from PySide6.QtCore import Qt, QTimer, QPoint, QRect, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QFont, QCursor, QPixmap, QPen

from screen_capture import ScreenCapture
from config import (
    MIN_WIDTH,
    MIN_HEIGHT,
    DEFAULT_OPACITY,
    RESIZE_MARGIN,
    HEALTH_CHECK_INTERVAL,
    SUBDISPLAY_CAPTURE_INTERVAL,
    SUBDISPLAY_DEFAULT_WIDTH,
    SUBDISPLAY_DEFAULT_HEIGHT,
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


class SubDisplayWidget(QWidget):
    """サブディスプレイの表示専用プレビューウィンドウ。"""

    closed = Signal()

    def __init__(self, monitor_rect: tuple[int, int, int, int],
                 monitor_name: str, parent=None):
        super().__init__(parent)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

        self._monitor_rect = monitor_rect
        self._monitor_name = monitor_name
        self._mon_left, self._mon_top, self._mon_right, self._mon_bottom = monitor_rect
        self._mon_w = self._mon_right - self._mon_left
        self._mon_h = self._mon_bottom - self._mon_top
        self._monitor_alive = True
        self._click_through = False

        # Screen capture
        self._capture = ScreenCapture(monitor_rect)
        self._capture_pixmap: QPixmap | None = None

        # カーソル位置（モニター内相対、-1 はモニター外）
        self._cursor_rel_x = -1
        self._cursor_rel_y = -1

        # Poll timer
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)

        # Drag state
        self._dragging = False
        self._drag_start = QPoint()
        self._drag_origin = QPoint()

        # Resize state
        self._resizing = False
        self._resize_edge = None
        self._resize_start = QPoint()
        self._resize_geom = QRect()

        # Hover title bar
        self._hover = False
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._hide_title_bar)

        # Health check
        self._health_timer = QTimer(self)
        self._health_timer.timeout.connect(self._check_monitor)
        self._health_timer.start(HEALTH_CHECK_INTERVAL)

        # Initial size (aspect ratio preserved)
        aspect = self._mon_w / max(self._mon_h, 1)
        init_w = SUBDISPLAY_DEFAULT_WIDTH
        init_h = int(init_w / aspect) if aspect > 0 else SUBDISPLAY_DEFAULT_HEIGHT
        self.resize(init_w, init_h)
        self.setWindowOpacity(DEFAULT_OPACITY / 255.0)
        self.setWindowTitle(f"Mini Window - {monitor_name}")

    # ── Lifecycle ─────────────────────────────────────

    def showEvent(self, event):
        super().showEvent(event)
        self._capture.start()
        self._poll_timer.start(SUBDISPLAY_CAPTURE_INTERVAL)

    def closeEvent(self, event):
        self._poll_timer.stop()
        self._health_timer.stop()
        self._capture.stop()
        self.closed.emit()
        super().closeEvent(event)

    # ── Capture polling ───────────────────────────────

    def _on_poll_tick(self):
        if not self._monitor_alive:
            return
        pixmap = self._capture.get_pixmap()
        if pixmap is not None:
            self._capture_pixmap = pixmap

        # カーソル位置を更新
        try:
            cx, cy = win32gui.GetCursorPos()
        except Exception:
            self._cursor_rel_x = -1
            self._cursor_rel_y = -1
        else:
            if (self._mon_left <= cx < self._mon_right
                    and self._mon_top <= cy < self._mon_bottom):
                self._cursor_rel_x = cx - self._mon_left
                self._cursor_rel_y = cy - self._mon_top
            else:
                self._cursor_rel_x = -1
                self._cursor_rel_y = -1

        self.update()

    # ── Health check ──────────────────────────────────

    def _check_monitor(self):
        """対象モニターがまだ接続されているか確認。"""
        try:
            monitors = win32api.EnumDisplayMonitors(None, None)
        except Exception:
            return
        found = False
        for _hmon, _hdc, rect in monitors:
            if (rect[0], rect[1], rect[2], rect[3]) == self._monitor_rect:
                found = True
                break
        if found != self._monitor_alive:
            self._monitor_alive = found
            if not found:
                self._poll_timer.stop()
                self._capture.stop()
            self.update()

    # ── Paint ─────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))

        if not self._monitor_alive:
            p.setPen(QColor(200, 200, 200))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "Display disconnected")
        elif self._capture_pixmap is not None:
            pw = self._capture_pixmap.width()
            ph = self._capture_pixmap.height()
            if pw > 0 and ph > 0:
                w, h = self.width(), self.height()
                scale = min(w / pw, h / ph)
                tw = pw * scale
                th = ph * scale
                ox = (w - tw) / 2
                oy = (h - th) / 2
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.drawPixmap(QRectF(ox, oy, tw, th),
                             self._capture_pixmap, QRectF(0, 0, pw, ph))

                # カーソル位置マーカーを描画
                if self._cursor_rel_x >= 0 and self._cursor_rel_y >= 0:
                    scale_x = tw / self._mon_w
                    scale_y = th / self._mon_h
                    cx = ox + self._cursor_rel_x * scale_x
                    cy = oy + self._cursor_rel_y * scale_y
                    self._draw_cursor_marker(p, cx, cy)

        # Hover title bar overlay
        if self._hover and self._monitor_alive:
            bar = QRect(0, 0, self.width(), 28)
            p.fillRect(bar, QColor(0, 0, 0, 160))
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Segoe UI", 9))
            title_rect = QRect(8, 0, self.width() - 36, 28)
            elided = p.fontMetrics().elidedText(
                self._monitor_name,
                Qt.TextElideMode.ElideRight,
                title_rect.width(),
            )
            p.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter, elided)
            close_rect = QRect(self.width() - 28, 0, 28, 28)
            p.drawText(close_rect, Qt.AlignmentFlag.AlignCenter, "\u2715")

        # Thin border
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor(100, 100, 100))
        p.drawRect(0, 0, self.width() - 1, self.height() - 1)
        p.end()

    def _draw_cursor_marker(self, p: QPainter, cx: float, cy: float):
        """プレビュー上にカーソル位置マーカーを描画。"""
        # 赤い十字線
        pen = QPen(QColor(255, 50, 50, 200))
        pen.setWidth(2)
        p.setPen(pen)
        size = 10
        p.drawLine(int(cx - size), int(cy), int(cx + size), int(cy))
        p.drawLine(int(cx), int(cy - size), int(cx), int(cy + size))
        # 半透明の赤丸
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 50, 50, 80))
        p.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))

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
            # タイトルバーの閉じるボタン
            if (self._hover and event.pos().x() > self.width() - 28
                    and event.pos().y() < 28):
                self.close()
                return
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

    # ── Hover title bar ───────────────────────────────

    def enterEvent(self, event):
        self._hover = True
        self._hover_timer.stop()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_timer.start(800)
        super().leaveEvent(event)

    def _hide_title_bar(self):
        self._hover = False
        self.update()

    # ── Keyboard ──────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        super().keyPressEvent(event)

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
