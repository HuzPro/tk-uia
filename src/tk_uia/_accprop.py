"""The `oleacc` calls an annotation is actually made of.

Two silent-`S_OK` traps: every `PROPID_ACC_*` GUID is transcribed from
`oleacc.h`, never recalled, and `MSAAPROPID` is passed **by value**; a pointer
compiles, returns `S_OK`, and annotates nothing. Prototypes are built on first
use because `ctypes.HRESULT` and `ctypes.WINFUNCTYPE` do not exist off Windows.
"""

from __future__ import annotations

import ctypes
import sys
from typing import TYPE_CHECKING, Any

from tk_uia.annotate import PropId

if TYPE_CHECKING:
    from collections.abc import Callable

_S_OK = 0
_S_FALSE = 1
_RPC_E_CHANGED_MODE = 0x80010106
_COINIT_APARTMENTTHREADED = 0x2
_CLSCTX_INPROC_SERVER = 1

_OBJID_CLIENT = 0xFFFFFFFC
_CHILDID_SELF = 0

# IAccPropServices vtable, after IUnknown's three: SetPropValue 3,
# SetPropServer 4, ClearProps 5, then these. A wrong slot is an access violation.
_SLOT_SET_HWND_PROP = 6
_SLOT_SET_HWND_PROP_STR = 7
_SLOT_CLEAR_HWND_PROPS = 9

_VT_I4 = 3

# GWLP_ID: the control id Win32 puts in WM_COMMAND.wParam and WM_DRAWITEM.idCtl.
_GWLP_ID = -12

_SPI_GETSCREENREADER = 0x0046

_WINDOWS = "win32"

# A plain number, not `ctypes.HRESULT`: ctypes raises its own bare OSError on
# a negative HRESULT before `_checked` can name the refusing call, and lets
# positive non-`S_OK` answers through.
_HOWEVER_COM_ANSWERED = ctypes.c_long


class _Guid(ctypes.Structure):
    _fields_ = (
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    )


class _VariantPayload(ctypes.Union):
    """VARIANT's payload union: 8 bytes on 32-bit, 16 on 64-bit, 8-byte aligned."""

    _fields_ = (
        ("value", ctypes.c_long),
        ("aligned", ctypes.c_longlong),
        ("whole", ctypes.c_void_p * 2),
    )


class _Variant(ctypes.Structure):
    """VARIANT, in the shape used here: 16 bytes on 32-bit, 24 on 64-bit."""

    _anonymous_ = ("payload",)
    _fields_ = (
        ("vt", ctypes.c_ushort),
        ("reserved1", ctypes.c_ushort),
        ("reserved2", ctypes.c_ushort),
        ("reserved3", ctypes.c_ushort),
        ("payload", _VariantPayload),
    )


def _guid(first: int, second: int, third: int, *rest: int) -> _Guid:
    return _Guid(first, second, third, (ctypes.c_ubyte * 8)(*rest))


# Transcribed from oleacc.h, 10.0.22621.0.
_CLSID_ACC_PROP_SERVICES = _guid(
    0xB5F8350B, 0x0548, 0x48B1, 0xA6, 0xEE, 0x88, 0xBD, 0x00, 0xB4, 0xA5, 0xE7
)
_IID_IACC_PROP_SERVICES = _guid(
    0x6E26E776, 0x04F0, 0x495D, 0x80, 0xE4, 0x33, 0x30, 0x35, 0x2E, 0x31, 0x69
)

_GUID_FOR_PROP = {
    PropId.NAME: _guid(
        0x608D3DF8, 0x8128, 0x4AA7, 0xA4, 0x28, 0xF5, 0x5E, 0x49, 0x26, 0x72, 0x91
    ),
    PropId.VALUE: _guid(
        0x123FE443, 0x211A, 0x4615, 0x95, 0x27, 0xC4, 0x5A, 0x7E, 0x93, 0x71, 0x7A
    ),
    PropId.DESCRIPTION: _guid(
        0x4D48DFE4, 0xBD3F, 0x491F, 0xA6, 0x48, 0x49, 0x2D, 0x6F, 0x20, 0xC5, 0x88
    ),
    PropId.ROLE: _guid(
        0xCB905FF2, 0x7BD1, 0x4C05, 0xB3, 0xC8, 0xE6, 0xC2, 0x41, 0x36, 0x4D, 0x70
    ),
    PropId.STATE: _guid(
        0xA8D4D5B0, 0x0A21, 0x42D0, 0xA5, 0xC0, 0x51, 0x4E, 0x98, 0x4F, 0x45, 0x7B
    ),
    PropId.HELP: _guid(
        0xC831E11F, 0x44DB, 0x4A99, 0x97, 0x68, 0xCB, 0x8F, 0x97, 0x8B, 0x72, 0x31
    ),
    PropId.DEFAULT_ACTION: _guid(
        0x180C072B, 0xC27F, 0x43C7, 0x99, 0x22, 0xF6, 0x35, 0x62, 0xA4, 0x63, 0x2B
    ),
}

_EVERY_PROP_GUID = (_Guid * len(_GUID_FOR_PROP))(*_GUID_FOR_PROP.values())


class AccPropServicesStore:
    """Annotations, written where the MSAA-to-UIA bridge reads them."""

    def __init__(self) -> None:
        # Nothing is reached for here: `enable()` builds one of these before the
        # version gate has run, and on a machine with no MSAA it is never used.
        self._services: ctypes.c_void_p | None = None
        self._calls: dict[int, Any] = {}

    def set_string(self, hwnd: int, prop: PropId, value: str) -> None:
        services = self._reached()
        call = self._the_call_in(services, _SLOT_SET_HWND_PROP_STR, _set_hwnd_prop_str)
        _checked(
            call(
                services,
                ctypes.c_void_p(hwnd),
                _OBJID_CLIENT,
                _CHILDID_SELF,
                _GUID_FOR_PROP[prop],
                value,
            ),
            f"SetHwndPropStr({prop.name})",
        )

    def set_number(self, hwnd: int, prop: PropId, value: int) -> None:
        holder = _Variant()
        holder.vt = _VT_I4
        holder.value = value
        services = self._reached()
        call = self._the_call_in(services, _SLOT_SET_HWND_PROP, _set_hwnd_prop)
        _checked(
            call(
                services,
                ctypes.c_void_p(hwnd),
                _OBJID_CLIENT,
                _CHILDID_SELF,
                _GUID_FOR_PROP[prop],
                holder,
            ),
            f"SetHwndProp({prop.name})",
        )

    def control_id(self, hwnd: int) -> int:
        return int(_window_long()(ctypes.c_void_p(hwnd), _GWLP_ID))

    def set_control_id(self, hwnd: int, control_id: int) -> None:
        _set_window_long()(ctypes.c_void_p(hwnd), _GWLP_ID, control_id)

    def clear(self, hwnd: int) -> None:
        services = self._reached()
        call = self._the_call_in(services, _SLOT_CLEAR_HWND_PROPS, _clear_hwnd_props)
        _checked(
            call(
                services,
                ctypes.c_void_p(hwnd),
                _OBJID_CLIENT,
                _CHILDID_SELF,
                _EVERY_PROP_GUID,
                len(_EVERY_PROP_GUID),
            ),
            "ClearHwndProps",
        )

    def _reached(self) -> ctypes.c_void_p:
        if self._services is None:
            self._services = _acc_prop_services()
        return self._services

    def _the_call_in(
        self, services: ctypes.c_void_p, slot: int, prototype: Callable[[], Any]
    ) -> Any:
        call = self._calls.get(slot)
        if call is None:
            call = _method(services, slot, prototype())
            self._calls[slot] = call
        return call


def screen_reader_running() -> bool:
    """Whether Windows believes something is reading the screen aloud."""
    if sys.platform != _WINDOWS:
        return False
    listening = ctypes.c_int(0)
    _user32().SystemParametersInfoW(_SPI_GETSCREENREADER, 0, ctypes.byref(listening), 0)
    return bool(listening.value)


def _acc_prop_services() -> ctypes.c_void_p:
    ole32 = _ole32()
    started = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    # S_FALSE/RPC_E_CHANGED_MODE: already in an apartment, somebody else's to
    # close, so CoUninitialize is never called.
    if started not in (_S_OK, _S_FALSE) and (started & 0xFFFFFFFF) != (
        _RPC_E_CHANGED_MODE
    ):
        raise OSError(f"CoInitializeEx failed 0x{started & 0xFFFFFFFF:08X}")
    services = ctypes.c_void_p()
    _checked(
        ole32.CoCreateInstance(
            ctypes.byref(_CLSID_ACC_PROP_SERVICES),
            None,
            _CLSCTX_INPROC_SERVER,
            ctypes.byref(_IID_IACC_PROP_SERVICES),
            ctypes.byref(services),
        ),
        "CoCreateInstance(AccPropServices)",
    )
    return services


def _method(services: ctypes.c_void_p, slot: int, prototype: Any) -> Any:
    vtable = ctypes.cast(services, ctypes.POINTER(ctypes.c_void_p))[0]
    return prototype(ctypes.cast(vtable, ctypes.POINTER(ctypes.c_void_p))[slot])


def _checked(result: int, what: str) -> None:
    if result != _S_OK:
        raise OSError(f"{what} failed 0x{result & 0xFFFFFFFF:08X}")


def _set_hwnd_prop() -> Any:
    if sys.platform != "win32":
        raise RuntimeError("MSAA annotations require Windows")
    return ctypes.WINFUNCTYPE(
        _HOWEVER_COM_ANSWERED,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        _Guid,
        _Variant,
    )


def _set_hwnd_prop_str() -> Any:
    if sys.platform != "win32":
        raise RuntimeError("MSAA annotations require Windows")
    return ctypes.WINFUNCTYPE(
        _HOWEVER_COM_ANSWERED,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        _Guid,
        ctypes.c_wchar_p,
    )


def _clear_hwnd_props() -> Any:
    if sys.platform != "win32":
        raise RuntimeError("MSAA annotations require Windows")
    return ctypes.WINFUNCTYPE(
        _HOWEVER_COM_ANSWERED,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.POINTER(_Guid),
        ctypes.c_int,
    )


_USER32: Any = None
_OLE32: Any = None
_GET_WINDOW_LONG: Any = None
_SET_WINDOW_LONG: Any = None


def _ole32() -> Any:
    global _OLE32
    if _OLE32 is None:
        if sys.platform != "win32":
            raise RuntimeError("MSAA annotations require Windows")
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx.restype = _HOWEVER_COM_ANSWERED
        ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        ole32.CoCreateInstance.restype = _HOWEVER_COM_ANSWERED
        ole32.CoCreateInstance.argtypes = (
            ctypes.POINTER(_Guid),
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(_Guid),
            ctypes.POINTER(ctypes.c_void_p),
        )
        _OLE32 = ole32
    return _OLE32


def _window_long() -> Any:
    _user32()
    return _GET_WINDOW_LONG


def _set_window_long() -> Any:
    _user32()
    return _SET_WINDOW_LONG


def _user32() -> Any:
    # Built on first use rather than at import: `ctypes.WinDLL` does not exist
    # off Windows, and a private instance avoids mutating `ctypes.windll`.
    global _USER32, _GET_WINDOW_LONG, _SET_WINDOW_LONG
    if _USER32 is None:
        if sys.platform != "win32":
            raise RuntimeError("MSAA annotations require Windows")
        user32 = ctypes.WinDLL("user32")
        user32.SystemParametersInfoW.restype = ctypes.c_int
        user32.SystemParametersInfoW.argtypes = (
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        )
        # GetWindowLongPtrW exists only in the 64-bit user32; on 32-bit Python
        # the non-Ptr name is the whole of the API and is already pointer-sized.
        read = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
        read.restype = ctypes.c_ssize_t
        read.argtypes = (ctypes.c_void_p, ctypes.c_int)
        write = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
        write.restype = ctypes.c_ssize_t
        write.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t)
        _GET_WINDOW_LONG = read
        _SET_WINDOW_LONG = write
        _USER32 = user32
    return _USER32
