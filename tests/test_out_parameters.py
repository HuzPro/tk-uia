"""Behavioral spec for what a provider slot writes into the out parameter UIA hands it.

Drives the COM slot bodies directly against real buffers, with no window and no
client, because a wrong store there answers `S_OK` and writes nothing a client
can read.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Iterator
from typing import Any

import pytest

from tk_uia._accprop import _Variant as _AccpropVariant
from tk_uia._uiacore import (
    _BY_ADDRESS,
    _E_FAIL,
    _E_POINTER,
    _S_OK,
    _UIA_E_INVALIDOPERATION,
    _VT_BSTR,
    _VT_EMPTY,
    _VT_I4,
    _ComLayer,
    _Hosted,
    _never_raising,
    _oleaut32,
    _Shell,
    _UIA_ControlTypePropertyId,
    _UIA_NamePropertyId,
    _UiaRect,
    _Variant,
)
from tk_uia.patterns import Pattern
from tk_uia.provide import (
    Blueprint,
    RangeAnswers,
    ToggleAnswers,
    Trouble,
    ValueAnswers,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="SysAllocString and the ctypes call machinery exist only on Windows",
)

_A_CHECK_BUTTON_CONTROL = 50002
_WHATEVER_WAS_IN_THE_BUFFER_BEFORE = 999


@pytest.fixture
def slots() -> Iterator[Any]:
    """The slot bodies, with no COM layer loaded: none of these touch the vtables."""
    standing = dict(_BY_ADDRESS)
    yield object.__new__(_ComLayer)
    _BY_ADDRESS.clear()
    _BY_ADDRESS.update(standing)


def _a_widget_answering_with(
    *, note: Any = None, **patterns: object
) -> int:
    """One hosted widget, and the `this` pointer UIA would call its slots with."""
    blueprint = Blueprint(
        control_type=lambda: _A_CHECK_BUTTON_CONTROL,
        name=lambda: "Bold",
        help_text=lambda: None,
        description=lambda: None,
        is_enabled=lambda: True,
        **patterns,
    )
    hosted = _Hosted(0xABC, blueprint, note)
    shell = _Shell(ctypes.c_void_p(0))
    hosted.shells["simple"] = shell
    this = ctypes.addressof(shell)
    _BY_ADDRESS[this] = hosted
    return this


def test_a_toggle_state_is_written_as_the_four_byte_truth_a_client_reads(
    slots: Any,
) -> None:
    # Given a checkbutton whose variable is on
    on = [True]
    this = _a_widget_answering_with(
        patterns={Pattern.TOGGLE: ToggleAnswers(flip=lambda: None, is_on=lambda: on[0])}
    )
    answered = ctypes.c_int(_WHATEVER_WAS_IN_THE_BUFFER_BEFORE)

    # When a client asks for the toggle state, and again after the variable flips
    first = slots._toggle_state(this, ctypes.addressof(answered))
    was_on = answered.value
    on[0] = False
    slots._toggle_state(this, ctypes.addressof(answered))

    # Then the buffer carries the state at the moment of each ask
    assert (first, was_on, answered.value) == (_S_OK, 1, 0), (
        f"answered {first:#x} then {was_on} and {answered.value}; a client reads "
        "this buffer and nothing else"
    )


def test_a_name_reaches_the_variant_as_a_bstr_and_a_control_type_as_a_number(
    slots: Any,
) -> None:
    # Given a widget with a name and a control type to answer
    this = _a_widget_answering_with(patterns={})
    named = _Variant()
    typed = _Variant()

    # When a client asks for each property
    try:
        slots._property_value(this, _UIA_NamePropertyId, ctypes.addressof(named))
        slots._property_value(this, _UIA_ControlTypePropertyId, ctypes.addressof(typed))

        # Then each landed in the caller's VARIANT, tagged the way COM requires
        assert named.vt == _VT_BSTR, f"a name tagged {named.vt} is not a string to COM"
        assert named.pointer, (
            "the BSTR pointer is null, so the name marshalled nowhere"
        )
        assert ctypes.wstring_at(named.pointer) == "Bold", (
            f"the BSTR carried {ctypes.wstring_at(named.pointer)!r} instead of 'Bold'"
        )
        assert typed.vt == _VT_I4, f"a control type tagged {typed.vt} is not a number"
        assert typed.number == _A_CHECK_BUTTON_CONTROL, (
            f"a client reads control type {typed.number}"
        )
    finally:
        _oleaut32().VariantClear(ctypes.byref(named))


def test_a_range_value_is_written_as_the_double_the_pattern_promises(
    slots: Any,
) -> None:
    # Given a scale sitting at a fractional value
    this = _a_widget_answering_with(
        patterns={
            Pattern.RANGE_VALUE: RangeAnswers(
                write=None,
                now=lambda: 40.5,
                low=lambda: 0.0,
                high=lambda: 100.0,
                step=lambda: None,
                is_read_only=lambda: True,
            )
        }
    )
    answered = ctypes.c_double(-1.0)

    # When a client asks what it holds
    result = slots._range_value(this, ctypes.addressof(answered))

    # Then the full double is there, not a truncated or reinterpreted one
    assert (result, answered.value) == (_S_OK, 40.5), (
        f"answered {result:#x} and {answered.value}, so the double did not land"
    )


def test_a_pattern_the_widget_does_not_carry_is_refused_and_the_buffer_left_alone(
    slots: Any,
) -> None:
    # Given a widget with no RangeValue at all
    this = _a_widget_answering_with(patterns={})
    answered = ctypes.c_double(-1.0)

    # When a client asks for one anyway
    result = slots._range_value(this, ctypes.addressof(answered))

    # Then it is the documented refusal, and nothing was written over
    assert result == _UIA_E_INVALIDOPERATION, (
        f"answered {result:#x}; a pattern that is not there must refuse rather "
        "than write a confident zero"
    )
    assert answered.value == -1.0, "the buffer was written to despite the refusal"


def test_a_rectangle_nobody_can_measure_is_written_as_four_zeroes(slots: Any) -> None:
    # Given a widget whose bounds are its window's to answer
    this = _a_widget_answering_with(patterns={})
    answered = _UiaRect(9.0, 9.0, 9.0, 9.0)

    # When a client asks the fragment for its rectangle
    slots._bounding_rectangle(this, ctypes.addressof(answered))

    # Then every field is cleared, not just the first
    assert (
        answered.left,
        answered.top,
        answered.width,
        answered.height,
    ) == (0.0, 0.0, 0.0, 0.0), "a partly-written rectangle is a garbage rectangle"


def test_a_null_out_parameter_returns_e_pointer_without_dereferencing_zero(
    slots: Any,
) -> None:
    # Given a hosted widget carrying patterns
    this = _a_widget_answering_with(
        patterns={
            Pattern.TOGGLE: ToggleAnswers(flip=lambda: None, is_on=lambda: True),
            Pattern.VALUE: ValueAnswers(
                write=lambda _t: None, read=lambda: "hi", is_read_only=lambda: False
            ),
            Pattern.RANGE_VALUE: RangeAnswers(
                write=None,
                now=lambda: 1.0,
                low=lambda: 0.0,
                high=lambda: 10.0,
                step=lambda: 1.0,
                is_read_only=lambda: True,
            ),
        }
    )

    # When a caller passes a null out pointer (0) to each slot
    results = (
        slots._provider_options(this, 0),
        slots._pattern_provider(this, Pattern.TOGGLE.value, 0),
        slots._property_value(this, _UIA_NamePropertyId, 0),
        slots._toggle_state(this, 0),
        slots._value(this, 0),
        slots._value_read_only(this, 0),
        slots._range_value(this, 0),
        slots._bounding_rectangle(this, 0),
        slots._query_interface(this, 0, 0),
    )

    # Then every slot returns E_POINTER rather than dereferencing address 0
    assert all(result == _E_POINTER for result in results), (
        f"expected E_POINTER ({_E_POINTER:#x}) for every null out-param, got {results}"
    )


def test_property_value_clears_a_dirty_variant_to_vt_empty_for_unhandled_properties(
    slots: Any,
) -> None:
    # Given a caller-owned VARIANT carrying leftover vt bits
    this = _a_widget_answering_with(patterns={})
    dirty = _Variant()
    dirty.vt = 99

    # When UIA asks for a property this provider leaves to the host
    result = slots._property_value(this, 39999, ctypes.addressof(dirty))

    # Then the variant is explicitly VT_EMPTY
    assert (result, dirty.vt) == (_S_OK, _VT_EMPTY), (
        f"leftover vt={dirty.vt} survived into an unhandled property reply"
    )


def test_a_combobox_value_error_returns_invalid_operation_without_polluting_trouble(
    slots: Any,
) -> None:
    # Given a readonly combobox whose write refuses an unoffered choice with ValueError
    trouble = Trouble()

    def reject(choice: str) -> None:
        raise ValueError(f"{choice!r} is not offered")

    this = _a_widget_answering_with(
        note=trouble.note,
        patterns={
            Pattern.VALUE: ValueAnswers(
                write=reject, read=lambda: "Red", is_read_only=lambda: False
            )
        },
    )

    # When UIA calls SetValue through the never-raising wrapper
    answered = _never_raising(slots._set_value)(this, "Mauve")

    # Then it is the documented invalid-operation refusal and never hits Trouble
    assert answered == _UIA_E_INVALIDOPERATION, (
        f"a ValueError answered {answered:#x} instead of UIA_E_INVALIDOPERATION"
    )
    assert trouble.so_far() == (), (
        f"a normal invalid-choice refusal polluted Trouble: {trouble.so_far()}"
    )


def test_an_unexpected_com_callback_failure_returns_e_fail_and_records_trouble(
    slots: Any,
) -> None:
    # Given a widget whose name puller raises an unexpected error
    trouble = Trouble()
    blueprint = Blueprint(
        control_type=lambda: _A_CHECK_BUTTON_CONTROL,
        name=lambda: (_ for _ in ()).throw(RuntimeError("boom in name puller")),
        help_text=lambda: None,
        description=lambda: None,
        is_enabled=lambda: True,
        patterns={},
    )
    hosted = _Hosted(0xABD, blueprint, trouble.note)
    shell = _Shell(ctypes.c_void_p(0))
    hosted.shells["simple"] = shell
    this = ctypes.addressof(shell)
    _BY_ADDRESS[this] = hosted
    variant = _Variant()

    # When the slot runs behind the never-raising wrapper
    answered = _never_raising(slots._property_value)(
        this, _UIA_NamePropertyId, ctypes.addressof(variant)
    )

    # Then COM hears E_FAIL and the trouble record captures what happened
    assert answered == _E_FAIL
    assert any("boom in name puller" in entry for entry in trouble.so_far()), (
        f"COM callback failure was not recorded in Trouble: {trouble.so_far()}"
    )


def test_variant_layout_matches_the_platform_pointer_size_and_eight_byte_alignment() -> (
    None
):
    # Given both ctypes VARIANT definitions used for COM interop
    expected_size = 8 + 2 * ctypes.sizeof(ctypes.c_void_p)
    expected_alignment = ctypes.alignment(ctypes.c_longlong)

    # Then each matches the Windows VARIANT ABI (16 bytes on 32-bit, 24 on 64-bit)
    for variant_type in (_Variant, _AccpropVariant):
        assert ctypes.sizeof(variant_type) == expected_size, (
            f"{variant_type} is {ctypes.sizeof(variant_type)} bytes, expected {expected_size}"
        )
        assert ctypes.alignment(variant_type) == expected_alignment, (
            f"{variant_type} alignment is {ctypes.alignment(variant_type)}, "
            f"expected {expected_alignment}"
        )
