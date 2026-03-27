"""BitBlt によるモニター全体キャプチャ。

デスクトップ DC から指定モニター矩形を BitBlt で取得し QPixmap に変換する。
"""

import win32gui
import win32ui
import win32con
from PySide6.QtGui import QImage, QPixmap


class ScreenCapture:
    """BitBlt ベースのモニターキャプチャ。"""

    def __init__(self, monitor_rect: tuple[int, int, int, int]):
        self._left, self._top, self._right, self._bottom = monitor_rect
        self._w = self._right - self._left
        self._h = self._bottom - self._top
        self._running = False

    def start(self):
        self._running = True

    def stop(self):
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def get_pixmap(self) -> QPixmap | None:
        """モニター全体をキャプチャして QPixmap を返す。"""
        if not self._running:
            return None
        try:
            return self._capture()
        except Exception:
            return None

    def _capture(self) -> QPixmap | None:
        w, h = self._w, self._h
        if w <= 0 or h <= 0:
            return None

        # デスクトップ全体の DC を取得
        desktop_dc = win32gui.GetDC(None)
        mfc_dc = win32ui.CreateDCFromHandle(desktop_dc)
        mem_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
        mem_dc.SelectObject(bitmap)

        # 対象モニター領域を BitBlt
        mem_dc.BitBlt(
            (0, 0), (w, h),
            mfc_dc,
            (self._left, self._top),
            win32con.SRCCOPY,
        )

        # ビットマップからピクセルデータ取得
        bmp_info = bitmap.GetInfo()
        bmp_bits = bitmap.GetBitmapBits(True)

        # BGRA → QImage → QPixmap
        img = QImage(
            bmp_bits, bmp_info["bmWidth"], bmp_info["bmHeight"],
            QImage.Format.Format_RGB32,
        )
        pixmap = QPixmap.fromImage(img.copy())

        # クリーンアップ
        mem_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(None, desktop_dc)
        win32gui.DeleteObject(bitmap.GetHandle())

        return pixmap
