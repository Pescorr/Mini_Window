"""DWM Thumbnail API ラッパー (ctypes)"""

import ctypes
from ctypes import wintypes, Structure, POINTER, byref, c_int, c_byte, c_bool

from config import (
    DWM_TNP_RECTDESTINATION,
    DWM_TNP_OPACITY,
    DWM_TNP_VISIBLE,
    DWM_TNP_SOURCECLIENTAREAONLY,
)

dwmapi = ctypes.windll.dwmapi


class RECT(Structure):
    _fields_ = [
        ("left", c_int),
        ("top", c_int),
        ("right", c_int),
        ("bottom", c_int),
    ]


class SIZE(Structure):
    _fields_ = [
        ("cx", c_int),
        ("cy", c_int),
    ]


class DWM_THUMBNAIL_PROPERTIES(Structure):
    _fields_ = [
        ("dwFlags", wintypes.DWORD),
        ("rcDestination", RECT),
        ("rcSource", RECT),
        ("opacity", c_byte),
        ("fVisible", c_bool),
        ("fSourceClientAreaOnly", c_bool),
    ]


HTHUMBNAIL = ctypes.c_void_p

# Function signatures
dwmapi.DwmRegisterThumbnail.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    POINTER(HTHUMBNAIL),
]
dwmapi.DwmRegisterThumbnail.restype = ctypes.HRESULT

dwmapi.DwmUpdateThumbnailProperties.argtypes = [
    HTHUMBNAIL,
    POINTER(DWM_THUMBNAIL_PROPERTIES),
]
dwmapi.DwmUpdateThumbnailProperties.restype = ctypes.HRESULT

dwmapi.DwmUnregisterThumbnail.argtypes = [HTHUMBNAIL]
dwmapi.DwmUnregisterThumbnail.restype = ctypes.HRESULT

dwmapi.DwmQueryThumbnailSourceSize.argtypes = [HTHUMBNAIL, POINTER(SIZE)]
dwmapi.DwmQueryThumbnailSourceSize.restype = ctypes.HRESULT


class DwmThumbnail:
    """単一の DWM サムネイル関係を管理する。"""

    def __init__(self):
        self._handle = HTHUMBNAIL()
        self._registered = False

    def register(self, hwnd_dest: int, hwnd_source: int) -> bool:
        """サムネイルを登録する。成功時 True。"""
        if self._registered:
            self.unregister()
        hr = dwmapi.DwmRegisterThumbnail(hwnd_dest, hwnd_source, byref(self._handle))
        if hr == 0:  # S_OK
            self._registered = True
            return True
        return False

    def update(
        self,
        dest_rect: tuple[int, int, int, int],
        opacity: int = 255,
        visible: bool = True,
        client_area_only: bool = True,
    ) -> bool:
        """サムネイルプロパティを更新する。dest_rect = (left, top, right, bottom)。"""
        if not self._registered:
            return False
        props = DWM_THUMBNAIL_PROPERTIES()
        props.dwFlags = (
            DWM_TNP_RECTDESTINATION
            | DWM_TNP_OPACITY
            | DWM_TNP_VISIBLE
            | DWM_TNP_SOURCECLIENTAREAONLY
        )
        props.rcDestination = RECT(*dest_rect)
        props.opacity = opacity
        props.fVisible = visible
        props.fSourceClientAreaOnly = client_area_only
        hr = dwmapi.DwmUpdateThumbnailProperties(self._handle, byref(props))
        return hr == 0

    def query_source_size(self) -> tuple[int, int]:
        """ソースウィンドウのサイズ (width, height) を返す。"""
        if not self._registered:
            return (0, 0)
        size = SIZE()
        hr = dwmapi.DwmQueryThumbnailSourceSize(self._handle, byref(size))
        if hr == 0:
            return (size.cx, size.cy)
        return (0, 0)

    def unregister(self):
        """サムネイルを登録解除する。"""
        if self._registered:
            dwmapi.DwmUnregisterThumbnail(self._handle)
            self._handle = HTHUMBNAIL()
            self._registered = False

    @property
    def is_registered(self) -> bool:
        return self._registered
