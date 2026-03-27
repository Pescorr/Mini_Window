"""フローティングプレビューウィンドウ"""

import win32gui
import win32con

from PySide6.QtWidgets import QWidget, QMenu
from PySide6.QtCore import Qt, QTimer, QPoint, QRect, QRectF, Signal
from PySide6.QtGui import QPainter, QColor, QFont, QCursor, QPixmap

from dwm_api import DwmThumbnail
from capture import WindowCapture
from config import (
    DEFAULT_WIDTH,
    DEFAULT_HEIGHT,
    DEFAULT_OPACITY,
    DEFAULT_CLIENT_AREA_ONLY,
    MIN_WIDTH,
    MIN_HEIGHT,
    RESIZE_MARGIN,
    HEALTH_CHECK_INTERVAL,
    CAPTURE_INTERVAL,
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


class ThumbnailWindow(QWidget):
    """フレームレス・常時最前面のプレビューウィンドウ。

    Capture モード (デフォルト): Windows Graphics Capture API。
        隠れたウィンドウでもHWアクセラレーション動画でもキャプチャ可能。
    DWM モード: DWM Thumbnail API。GPU合成で高速だが隠れたウィンドウでは表示不可。
    """

    closed = Signal()

    def __init__(self, source_hwnd: int, source_title: str, parent=None):
        super().__init__(parent)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

        self._source_hwnd = source_hwnd
        self._source_title = source_title
        self._client_area_only = DEFAULT_CLIENT_AREA_ONLY
        self._click_through = False
        self._source_alive = True

        # Capture mode (default) vs DWM mode
        self._use_dwm = False
        self._dwm = DwmThumbnail()
        self._wgc = WindowCapture(source_hwnd)
        self._capture_pixmap: QPixmap | None = None

        # Poll timer: check WGC for new frames (~15fps)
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
        self._health_timer.timeout.connect(self._check_source)
        self._health_timer.start(HEALTH_CHECK_INTERVAL)

        self.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)
        self.setWindowOpacity(DEFAULT_OPACITY / 255.0)
        self.setWindowTitle(f"Mini Window - {source_title}")

    # ── Mode switching ────────────────────────────────

    def _start_capture_mode(self):
        """WGC Capture モードを開始する。"""
        self._dwm.unregister()
        self._wgc.start()
        self._poll_timer.start(CAPTURE_INTERVAL)

    def _start_dwm_mode(self):
        """DWM モードを開始する。"""
        self._poll_timer.stop()
        self._wgc.stop()
        self._capture_pixmap = None
        hwnd = int(self.winId())
        if self._dwm.register(hwnd, self._source_hwnd):
            self._update_dwm_thumbnail()
        self.update()

    def _switch_mode(self):
        """Capture ↔ DWM モードを切り替える。"""
        self._use_dwm = not self._use_dwm
        if self._use_dwm:
            self._start_dwm_mode()
        else:
            self._start_capture_mode()

    # ── Lifecycle ─────────────────────────────────────

    def showEvent(self, event):
        super().showEvent(event)
        if self._use_dwm:
            self._start_dwm_mode()
        else:
            self._start_capture_mode()

    def closeEvent(self, event):
        self._poll_timer.stop()
        self._health_timer.stop()
        self._wgc.stop()
        self._dwm.unregister()
        self.closed.emit()
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._use_dwm:
            self._update_dwm_thumbnail()

    # ── Capture mode (WGC) ────────────────────────────

    def _on_poll_tick(self):
        """WGC から最新フレームを取得して再描画。"""
        if not self._source_alive:
            return
        pixmap = self._wgc.get_pixmap()
        if pixmap is not None:
            self._capture_pixmap = pixmap
            self.update()

    # ── DWM mode ──────────────────────────────────────

    def _update_dwm_thumbnail(self):
        if not self._dwm.is_registered:
            return
        src_w, src_h = self._dwm.query_source_size()
        if src_w <= 0 or src_h <= 0:
            return
        w, h = self.width(), self.height()
        scale = min(w / src_w, h / src_h)
        tw = int(src_w * scale)
        th = int(src_h * scale)
        ox = (w - tw) // 2
        oy = (h - th) // 2
        self._dwm.update(
            dest_rect=(ox, oy, ox + tw, oy + th),
            opacity=int(self.windowOpacity() * 255),
            visible=True,
            client_area_only=self._client_area_only,
        )

    # ── Health check ──────────────────────────────────

    def _check_source(self):
        alive = win32gui.IsWindow(self._source_hwnd)
        if alive != self._source_alive:
            self._source_alive = alive
            if not alive:
                self._poll_timer.stop()
                self._wgc.stop()
            self.update()

    # ── Paint ─────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))

        if not self._source_alive:
            p.setPen(QColor(200, 200, 200))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Window closed")
        elif not self._use_dwm and self._capture_pixmap is not None:
            # Capture モード: キャプチャ画像をアスペクト比維持で描画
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
                p.drawPixmap(QRectF(ox, oy, tw, th), self._capture_pixmap, QRectF(0, 0, pw, ph))

        # Hover title bar overlay
        if self._hover and self._source_alive:
            bar = QRect(0, 0, self.width(), 28)
            p.fillRect(bar, QColor(0, 0, 0, 160))
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Segoe UI", 9))
            title_rect = QRect(8, 0, self.width() - 36, 28)
            elided = p.fontMetrics().elidedText(
                self._source_title,
                Qt.TextElideMode.ElideRight,
                title_rect.width(),
            )
            p.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter, elided)
            close_rect = QRect(self.width() - 28, 0, 28, 28)
            p.drawText(close_rect, Qt.AlignmentFlag.AlignCenter, "\u2715")

        # Thin border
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
            if self._hover and event.pos().x() > self.width() - 28 and event.pos().y() < 28:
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

        # Mode toggle
        mode_label = "Mode: DWM (fast)" if not self._use_dwm else "Mode: Capture"
        mode_act = menu.addAction(mode_label)
        mode_act.triggered.connect(self._switch_mode)

        menu.addSeparator()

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
        if self._use_dwm:
            self._update_dwm_thumbnail()

    def _toggle_click_through(self):
        self._click_through = not self._click_through
        hwnd = int(self.winId())
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        if self._click_through:
            style |= win32con.WS_EX_TRANSPARENT
        else:
            style &= ~win32con.WS_EX_TRANSPARENT
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, style)
