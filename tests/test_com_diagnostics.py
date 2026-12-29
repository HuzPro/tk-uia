"""Behavioral spec for what an application is told when a COM call refuses."""

from __future__ import annotations

import sys

import pytest

from tk_uia._accprop import (
    _GUID_FOR_PROP,
    _checked,
    _ole32,
    _set_hwnd_prop_str,
    _user32,
)
from tk_uia._uiacore import (
    _E_FAIL,
    _S_OK,
    _UIA_E_INVALIDOPERATION,
    _never_raising,
)
from tk_uia.annotate import PropId
from tk_uia.provide import Trouble

# E_ACCESSDENIED: negative, which is the half that matters to ctypes.
_AN_ACCESS_DENIED = 0x80070005

_NO_INTERFACE = None
_NO_WINDOW = None
_OBJID_CLIENT = 0xFFFFFFFC
_CHILDID_SELF = 0

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="ctypes.WINFUNCTYPE and ctypes.HRESULT exist only on Windows",
)


def test_a_com_call_that_refuses_is_reported_with_the_name_of_the_call_that_refused() -> (
    None
):
    # Given the real prototype standing in for an `oleacc` that refuses the annotation
    an_oleacc_that_refuses = _set_hwnd_prop_str()(lambda *_: _AN_ACCESS_DENIED)

    # When the store makes that call and checks what came back, as it does
    with pytest.raises(OSError) as failure:
        _checked(
            an_oleacc_that_refuses(
                _NO_INTERFACE,
                _NO_WINDOW,
                _OBJID_CLIENT,
                _CHILDID_SELF,
                _GUID_FOR_PROP[PropId.NAME],
                "New Task",
            ),
            f"SetHwndPropStr({PropId.NAME.name})",
        )

    # Then it is told which call failed. A `ctypes.HRESULT` prototype never gets here
    assert "SetHwndPropStr(NAME)" in str(failure.value), (
        f"the message names no call, so nothing says which annotation was "
        f"refused: {failure.value}"
    )
    assert "0x80070005" in str(failure.value), (
        f"the message drops the code oleacc answered with: {failure.value}"
    )


def test_a_provider_slot_that_raises_answers_e_fail() -> None:
    # Given a slot implementation that blows up the way a mid-teardown widget can
    def raises_the_way_a_widget_mid_teardown_does(_this: int) -> int:
        raise RuntimeError("the widget went while UIA was asking")

    # When UIA calls it through the guard every HRESULT slot is bound behind
    answered = _never_raising(raises_the_way_a_widget_mid_teardown_does)(0)

    # Then UIA is told the call failed, and nothing propagates into the message loop
    assert answered == _E_FAIL, (
        f"a raising slot answered {answered:#x} rather than E_FAIL, so the "
        f"exception crosses back into COM"
    )


def test_a_provider_slot_that_answers_is_left_to_answer() -> None:
    # Given a slot implementation that refuses in the documented way, without raising
    # When it is called through the same guard
    refused = _never_raising(lambda _this: _UIA_E_INVALIDOPERATION)(0)
    succeeded = _never_raising(lambda _this: _S_OK)(0)

    # Then the guard hands back what the slot said, unchanged
    assert (refused, succeeded) == (_UIA_E_INVALIDOPERATION, _S_OK), (
        "the guard rewrote an HRESULT the slot chose deliberately"
    )


def test_never_raising_records_the_failure_when_given_a_trouble_sink() -> None:
    # Given a trouble sink wired into the COM callback guard
    trouble = Trouble()

    def broken_slot(_this: int) -> int:
        raise RuntimeError("broken slot")

    # When the slot fails
    answered = _never_raising(broken_slot, trouble.note)(0)

    # Then COM gets E_FAIL and the trouble sink records the slot name and error
    assert answered == _E_FAIL
    assert len(trouble.so_far()) == 1
    assert "broken_slot" in trouble.so_far()[0]
    assert "broken slot" in trouble.so_far()[0]


def test_accprop_uses_private_windlls_rather_than_mutating_process_global_windll() -> (
    None
):
    # Given ctypes' process-global windll cache
    import ctypes

    # When _accprop resolves user32 and ole32
    private_user32 = _user32()
    private_ole32 = _ole32()

    # Then both are cached private WinDLL instances, never ctypes.windll.*
    assert private_user32 is _user32()
    assert private_ole32 is _ole32()
    assert private_user32 is not ctypes.windll.user32
    assert private_ole32 is not ctypes.windll.ole32
