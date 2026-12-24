"""Windows master-volume control through Core Audio, using only ctypes.

The functions mirror the small surface used by ``system.py``: read the default
output volume, set it, nudge it, and toggle mute.  They are synchronous and are
called from a worker thread by the async wrappers in ``system.py``.  On any
other platform (or if Core Audio refuses the request) a clear ActionError is
raised instead of touching unrelated audio APIs.
"""
from __future__ import annotations

import ctypes
import os

from .errors import ActionError

_CLSID_MMDEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_IMMDEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_IID_IAUDIO_ENDPOINT_VOLUME = "{5CDF2C82-841E-4546-9722-0CF74078229A}"
_CLSCTX_ALL = 0x17
_COINIT_APARTMENTTHREADED = 0x2
_RPC_E_CHANGED_MODE = 0x80010106
_HRESULT = ctypes.c_long
_WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(text):
    raw = text.strip("{}").replace("-", "")
    if len(raw) != 32:
        raise ValueError(f"Invalid GUID: {text}")
    try:
        data = bytes.fromhex(raw)
    except ValueError as e:
        raise ValueError(f"Invalid GUID: {text}") from e
    return _GUID(
        int(raw[0:8], 16),
        int(raw[8:12], 16),
        int(raw[12:16], 16),
        (ctypes.c_ubyte * 8)(*data[8:]),
    )


def _method(ptr, index, restype, *argtypes):
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    address = vtable[index]
    return _WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(address)


def _check(hr, what):
    if hr < 0:
        raise OSError(f"{what} failed (0x{hr & 0xffffffff:08x})")


def _release(ptr):
    if ptr:
        try:
            _method(ptr, 2, ctypes.c_ulong)(ptr)
        except Exception:
            pass


class _EndpointVolume:
    """Context manager returning the default playback endpoint's volume interface."""

    def __init__(self):
        self._ole32 = None
        self._uninit = False
        self._enum = ctypes.c_void_p()
        self._device = ctypes.c_void_p()
        self._volume = ctypes.c_void_p()

    def __enter__(self):
        if os.name != "nt":
            raise ActionError("Windows audio control is only available on Windows")
        try:
            self._ole32 = ctypes.WinDLL("ole32")
        except Exception as e:
            raise ActionError(f"Windows audio control is unavailable: {e}"[:120])
        ole32 = self._ole32
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        ole32.CoInitializeEx.restype = _HRESULT
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = _HRESULT

        hr = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        if hr < 0 and (hr & 0xffffffff) != _RPC_E_CHANGED_MODE:
            raise ActionError("Windows audio control could not initialise COM")
        self._uninit = hr >= 0
        try:
            hr = ole32.CoCreateInstance(
                ctypes.byref(_guid(_CLSID_MMDEVICE_ENUMERATOR)), None, _CLSCTX_ALL,
                ctypes.byref(_guid(_IID_IMMDEVICE_ENUMERATOR)), ctypes.byref(self._enum))
            _check(hr, "Creating the audio device enumerator")
            hr = _method(self._enum, 4, _HRESULT, ctypes.c_int, ctypes.c_int,
                         ctypes.POINTER(ctypes.c_void_p))(
                self._enum, 0, 0, ctypes.byref(self._device))   # eRender, eConsole
            _check(hr, "Opening the default audio endpoint")
            hr = _method(self._device, 3, _HRESULT, ctypes.POINTER(_GUID), ctypes.c_uint32,
                         ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                self._device, ctypes.byref(_guid(_IID_IAUDIO_ENDPOINT_VOLUME)),
                _CLSCTX_ALL, None, ctypes.byref(self._volume))
            _check(hr, "Opening the output volume control")
        except ActionError:
            self._cleanup()
            raise
        except Exception as e:
            self._cleanup()
            raise ActionError(f"Windows audio control is unavailable: {e}"[:120])
        return self

    def __exit__(self, *_):
        self._cleanup()

    def _cleanup(self):
        _release(self._volume)
        _release(self._device)
        _release(self._enum)
        self._volume = self._device = self._enum = ctypes.c_void_p()
        if self._uninit and self._ole32 is not None:
            try:
                self._ole32.CoUninitialize()
            except Exception:
                pass
        self._uninit = False

    def scalar(self):
        value = ctypes.c_float()
        hr = _method(self._volume, 9, _HRESULT, ctypes.POINTER(ctypes.c_float))(
            self._volume, ctypes.byref(value))
        _check(hr, "Reading the output volume")
        return max(0.0, min(1.0, float(value.value)))

    def set_scalar(self, value):
        value = max(0.0, min(1.0, float(value)))
        hr = _method(self._volume, 7, _HRESULT, ctypes.c_float, ctypes.c_void_p)(
            self._volume, ctypes.c_float(value), None)
        _check(hr, "Setting the output volume")

    def muted(self):
        value = ctypes.c_int()
        hr = _method(self._volume, 15, _HRESULT, ctypes.POINTER(ctypes.c_int))(
            self._volume, ctypes.byref(value))
        _check(hr, "Reading the mute state")
        return bool(value.value)

    def set_muted(self, muted):
        hr = _method(self._volume, 14, _HRESULT, ctypes.c_int, ctypes.c_void_p)(
            self._volume, 1 if muted else 0, None)
        _check(hr, "Changing mute")


def _call(fn):
    try:
        with _EndpointVolume() as endpoint:
            return fn(endpoint)
    except ActionError:
        raise
    except Exception as e:
        raise ActionError(f"Windows audio control failed: {e}"[:120])


def get_volume():
    """Return ``{'level': int, 'muted': bool}`` for the default output device."""
    def read(endpoint):
        return {"level": int(round(endpoint.scalar() * 100)), "muted": endpoint.muted()}
    return _call(read)


def set_volume(level):
    pct = max(0, min(100, int(level)))
    _call(lambda endpoint: endpoint.set_scalar(pct / 100.0))


def adjust_volume(delta):
    def change(endpoint):
        endpoint.set_scalar(endpoint.scalar() + (float(delta) / 100.0))
    _call(change)


def toggle_mute():
    def flip(endpoint):
        endpoint.set_muted(not endpoint.muted())
    _call(flip)
