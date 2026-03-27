"""PrintWindow によるウィンドウキャプチャ。

隠れたウィンドウでもキャプチャ可能（ただしHWアクセラレーション動画は黒くなる場合あり）。
"""

import ctypes

import win32gui
import win32ui
from PySide6.QtGui import QImage, QPixmap


# PrintWindow flags
PW_RENDERFULLCONTENT = 2


class WindowCapture:
    """PrintWindow ベースのウィンドウキャプチャ。"""

    def __init__(self, hwnd: int):
        self._hwnd = hwnd
        self._running = False

    def start(self):
        self._running = True

    def stop(self):
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def get_pixmap(self) -> QPixmap | None:
        """現在のウィンドウ内容を PrintWindow でキャプチャして QPixmap を返す。"""
        if not self._running:
            return None
        try:
            return self._capture()
        except Exception:
            return None

    def _capture(self) -> QPixmap | None:
        hwnd = self._hwnd
        if not win32gui.IsWindow(hwnd):
            return None

        # ウィンドウのクライアント領域サイズを取得
        left, top, right, bottom = win32gui.GetClientRect(hwnd)
        w = right - left
        h = bottom - top
        if w <= 0 or h <= 0:
            return None

        # デバイスコンテキスト作成
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        mem_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
        mem_dc.SelectObject(bitmap)

        # PrintWindow でキャプチャ (PW_RENDERFULLCONTENT | PW_CLIENTONLY)
        ctypes.windll.user32.PrintWindow(
            hwnd, mem_dc.GetSafeHdc(), PW_RENDERFULLCONTENT | 1
        )

        # ビットマップからピクセルデータ取得
        bmp_info = bitmap.GetInfo()
        bmp_bits = bitmap.GetBitmapBits(True)

        # BGRA → QImage → QPixmap
        img = QImage(
            bmp_bits, bmp_info["bmWidth"], bmp_info["bmHeight"],
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        pixmap = QPixmap.fromImage(img.copy())

        # クリーンアップ
        mem_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)
        win32gui.DeleteObject(bitmap.GetHandle())

        return pixmap
