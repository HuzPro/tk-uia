"""Behavioral spec for what a provider slot writes into the out parameter UIA hands it.

Drives the COM slot bodies directly against real buffers, with no window and no
client, because a wrong store there answers `S_OK` and writes nothing a client
can read.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from collections.abc import Iterator
from typing import Any

import pytest

import tk_uia._uiacore as _uiacore
from tests.doubles import (
    FakeVariable,
    FakeWidget,
    HeldPoster,
    RecordingStore,
    VariablesByName,
)
from tests.test_item_answers import ARunOfRows, ATreeOfRows
from tk_uia import _AnnouncesThroughTheProvider
from tk_uia._accprop import _Variant as _AccpropVariant
from tk_uia._uiacore import (
    _BY_ADDRESS,
    _BY_HWND,
    _E_FAIL,
    _E_POINTER,
    _REGISTRY_LOCK,
    _ROW_BY_ADDRESS,
    _S_OK,
    _SWEEP_THRESHOLD,
    _UIA_E_INVALIDOPERATION,
    _VT_BOOL,
    _VT_BSTR,
    _VT_EMPTY,
    _VT_I4,
    ComProviderPlatform,
    _ComLayer,
    _ExpandCollapseState_Collapsed,
    _ExpandCollapseState_Expanded,
    _ExpandCollapseState_LeafNode,
    _Hosted,
    _NavigateDirection_LastChild,
    _NavigateDirection_Parent,
    _NavigateDirection_PreviousSibling,
    _never_raising,
    _oleaut32,
    _Shell,
    _the_row,
    _UIA_ControlTypePropertyId,
    _UIA_IsOffscreenPropertyId,
    _UIA_NamePropertyId,
    _UIA_ValueValuePropertyId,
    _UiaRect,
    _Variant,
)
from tk_uia.annotate import Annotator, PropId
from tk_uia.patterns import Pattern
from tk_uia.provide import (
    Blueprint,
    ItemsAnswers,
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
    standing_by_address = dict(_BY_ADDRESS)
    standing_by_hwnd = dict(_BY_HWND)
    standing_rows = dict(_ROW_BY_ADDRESS)
    standing_com = _uiacore._COM_LAYER
    yield object.__new__(_ComLayer)
    _BY_ADDRESS.clear()
    _BY_ADDRESS.update(standing_by_address)
    _BY_HWND.clear()
    _BY_HWND.update(standing_by_hwnd)
    _ROW_BY_ADDRESS.clear()
    _ROW_BY_ADDRESS.update(standing_rows)
    _uiacore._COM_LAYER = standing_com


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


class _FakeCore:
    """Stand-in for UIAutomationCore.dll recording disconnects and events."""

    def __init__(self, *, listening: bool = True) -> None:
        self.listening = listening
        self.returned: list[tuple[int, int, int, int | None]] = []
        self.disconnected: list[int] = []
        self.events: list[tuple[int, int]] = []
        self.property_events: list[tuple[int, int, int, object]] = []
        self.saw_lock_held = False

    def UiaClientsAreListening(self) -> int:
        return 1 if self.listening else 0

    def UiaReturnRawElementProvider(
        self, hwnd: int, wparam: int, lparam: int, provider: int | None
    ) -> int:
        if _REGISTRY_LOCK.locked():
            self.saw_lock_held = True
        self.returned.append((hwnd, wparam, lparam, provider))
        return 1

    def UiaDisconnectProvider(self, provider: int) -> int:
        if _REGISTRY_LOCK.locked():
            self.saw_lock_held = True
        self.disconnected.append(provider)
        return _S_OK

    def UiaRaiseAutomationEvent(self, provider: int, event_id: int) -> int:
        if _REGISTRY_LOCK.locked():
            self.saw_lock_held = True
        self.events.append((provider, event_id))
        return _S_OK

    def UiaRaiseAutomationPropertyChangedEvent(
        self, provider: int, property_id: int, old: _Variant, new: _Variant
    ) -> int:
        if _REGISTRY_LOCK.locked():
            self.saw_lock_held = True
        value: object = None
        if new.vt == _VT_BSTR and new.pointer:
            value = ctypes.wstring_at(new.pointer)
        elif new.vt == _VT_I4:
            value = new.number
        elif new.vt == 11:
            value = bool(new.truth)
        self.property_events.append((provider, property_id, new.vt, value))
        return _S_OK


def _a_fake_com_layer(*, listening: bool = True) -> tuple[Any, _FakeCore]:
    core = _FakeCore(listening=listening)
    vtable_names = (
        "simple",
        "invoke",
        "toggle",
        "value",
        "range",
        "selection",
        "fragment",
        "fragment_root",
    )
    row_vtable_names = ("simple", "fragment", "selection", "scroll", "expand")
    fake = type(
        "FakeComLayer",
        (),
        {
            "core": core,
            "vtables": {name: ctypes.c_void_p(0) for name in vtable_names},
            "row_vtables": {name: ctypes.c_void_p(0) for name in row_vtable_names},
        },
    )()
    return fake, core


class _FakeSubclasses:
    def __init__(self, *, fail_host: bool = False) -> None:
        self.fail_host = fail_host
        self.installed: list[int] = []
        self.removed: list[int] = []

    def put_in_the_path_of(self, hwnd: int, respond: Any, gone: Any) -> None:
        if self.fail_host:
            raise OSError("SetWindowSubclass failed")
        self.installed.append(hwnd)

    def step_out_of(self, hwnd: int) -> None:
        self.removed.append(hwnd)


def _a_plain_blueprint(*, items: ItemsAnswers | None = None) -> Blueprint:
    return Blueprint(
        control_type=lambda: _A_CHECK_BUTTON_CONTROL,
        name=lambda: "Widget",
        help_text=lambda: None,
        description=lambda: None,
        is_enabled=lambda: True,
        patterns={},
        items=items,
    )


def test_failed_subclass_rolls_back_registry_entries_completely(slots: Any) -> None:
    # Given a subclass layer that fails when attaching to a window handle
    fake_com, _ = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    before_addresses = set(_BY_ADDRESS)
    platform = ComProviderPlatform(_FakeSubclasses(fail_host=True), Trouble().note)

    # When host() fails at SetWindowSubclass
    with pytest.raises(OSError, match="SetWindowSubclass"):
        platform.host(0xBEEF, _a_plain_blueprint())

    # Then neither _BY_HWND nor _BY_ADDRESS retains any leaked registration
    assert 0xBEEF not in _BY_HWND
    assert set(_BY_ADDRESS) == before_addresses


def test_rehosting_an_already_hosted_hwnd_unhosts_the_prior_provider_first(
    slots: Any,
) -> None:
    # Given a handle already hosting a provider with a minted row
    fake_com, core = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    platform.host(0xCAFE, _a_plain_blueprint())
    first = _BY_HWND[0xCAFE]
    first_row = _the_row(first, "0")
    assert first_row is not None
    first_shell_addrs = {ctypes.addressof(s) for s in first.shells.values()}
    first_row_addrs = {ctypes.addressof(s) for s in first_row.shells.values()}

    # When the same hwnd is hosted again
    platform.host(0xCAFE, _a_plain_blueprint())

    # Then the prior provider and its row were disconnected and removed first
    assert first.unhosted is True
    assert _BY_HWND[0xCAFE] is not first
    assert not (first_shell_addrs & set(_BY_ADDRESS))
    assert not (first_row_addrs & set(_ROW_BY_ADDRESS))
    assert ctypes.addressof(first.shells["simple"]) in core.disconnected
    assert ctypes.addressof(first_row.shells["simple"]) in core.disconnected
    assert core.saw_lock_held is False


def test_concurrent_row_minting_returns_stable_identities_and_monotonic_unique_numbers(
    slots: Any,
) -> None:
    # Given a hosted container accessed concurrently from several threads
    fake_com, _ = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    platform.host(0x1111, _a_plain_blueprint())
    container = _BY_HWND[0x1111]

    keys = [f"k-{i}" for i in range(60)]
    results: list[list[Any]] = [[] for _ in range(8)]
    barrier = threading.Barrier(len(results))

    def worker(slot: int) -> None:
        barrier.wait()
        for key in keys:
            results[slot].append(_the_row(container, key))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(len(results))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Then every thread got the exact same _HostedRow for every key, and
    # every distinct key got a unique strictly positive monotonic number
    for index in range(len(keys)):
        identities = {row for thread_rows in results for row in (thread_rows[index],)}
        assert len(identities) == 1
    numbers = [row.number for row in container.rows.values()]
    assert sorted(numbers) == list(range(1, len(keys) + 1))


def test_churning_tree_sweeps_dead_rows_without_reusing_numbers_or_holding_lock(
    slots: Any,
) -> None:
    # Given a container whose items report which keys are still live
    fake_com, core = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    live_keys: set[str] = set()
    saw_lock_in_still_there = False

    class ChurningItems:
        def exists(self, key: str) -> bool:
            nonlocal saw_lock_in_still_there
            if _REGISTRY_LOCK.locked():
                saw_lock_in_still_there = True
            return key in live_keys

        def roots(self) -> tuple[str, ...]:
            return tuple(sorted(live_keys))

        def children(self, key: str) -> tuple[str, ...]:
            return ()

        def parent(self, key: str) -> str | None:
            return None

        def words(self, key: str) -> str | None:
            return key

        def select(self, key: str) -> None: ...
        def is_selected(self, key: str) -> bool:
            return False

        def show(self, key: str) -> None: ...
        def rectangle(self, key: str) -> tuple[int, int, int, int] | None:
            return None

        def is_open(self, key: str) -> bool:
            return False

        def open(self, key: str) -> None: ...
        def close(self, key: str) -> None: ...
        def takes_more_than_one(self) -> bool:
            return False

        def add_to_selection(self, key: str) -> None: ...
        def remove_from_selection(self, key: str) -> None: ...
        def announce_selection_to(self, say: Any) -> None: ...

    items = ItemsAnswers(ChurningItems(), lambda fn: fn(), lambda: True)
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    platform.host(0x2222, _a_plain_blueprint(items=items))
    container = _BY_HWND[0x2222]

    # Mint 2 * _SWEEP_THRESHOLD distinct rows; only the last 20 remain live
    total = _SWEEP_THRESHOLD * 2
    dead_keys = {f"row-{i}" for i in range(total - 20)}
    live_keys.update(f"row-{i}" for i in range(total - 20, total))

    dead_addresses: set[int] = set()
    for i in range(total):
        key = f"row-{i}"
        row = _the_row(container, key)
        assert row is not None
        if key in dead_keys:
            dead_addresses.add(ctypes.addressof(row.shells["simple"]))

    # Then the sweep disconnected and removed dead rows, kept live ones, and
    # never held _REGISTRY_LOCK across still_there() or UiaDisconnectProvider()
    assert saw_lock_in_still_there is False
    assert core.saw_lock_held is False
    assert set(container.rows) == live_keys
    assert dead_addresses.issubset(set(core.disconnected))
    assert not (dead_addresses & set(_ROW_BY_ADDRESS))

    # And re-minting a previously swept key never reuses an old row number
    live_keys.add("row-0")
    reborn = _the_row(container, "row-0")
    assert reborn is not None
    assert reborn.number == total + 1


def test_unhosting_prevents_subsequent_row_minting(slots: Any) -> None:
    # Given a container that has been unhosted
    fake_com, _ = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    platform.host(0x3333, _a_plain_blueprint())
    container = _BY_HWND[0x3333]
    platform.unhost(0x3333)

    # When a late walk tries to mint a row on the unhosted container
    late = _the_row(container, "late")

    # Then nothing is minted or inserted into the registry
    assert late is None
    assert container.rows == {}


def _a_hosted_container(
    rows: Any,
    *,
    hwnd: int = 0x4444,
    poster: HeldPoster | None = None,
    row_control_type: int = 50007,
) -> tuple[ComProviderPlatform, _Hosted, _FakeCore, HeldPoster]:
    fake_com, core = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    held = poster if poster is not None else HeldPoster()
    items = ItemsAnswers(rows, held, lambda: True)
    blueprint = Blueprint(
        control_type=lambda: 50008,
        name=lambda: "Items",
        help_text=lambda: None,
        description=lambda: None,
        is_enabled=lambda: True,
        patterns={},
        items=items,
        row_control_type=lambda: row_control_type,
    )
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    platform.host(hwnd, blueprint)
    return platform, _BY_HWND[hwnd], core, held


def test_row_property_value_writes_name_control_type_and_is_offscreen(
    slots: Any,
) -> None:
    # Given a container with one visible row and one scrolled offscreen
    class RowsWithOffscreen(ARunOfRows):
        def rectangle(self, key: str) -> tuple[int, int, int, int] | None:
            return None if key == "1" else (10, 20, 120, 15)

    _, container, _, _ = _a_hosted_container(
        RowsWithOffscreen("Visible", "Offscreen"), row_control_type=50024
    )
    visible = _the_row(container, "0")
    offscreen = _the_row(container, "1")
    assert visible is not None and offscreen is not None
    visible_this = ctypes.addressof(visible.shells["simple"])
    offscreen_this = ctypes.addressof(offscreen.shells["simple"])

    name_var = _Variant()
    type_var = _Variant()
    vis_var = _Variant()
    off_var = _Variant()
    dirty_var = _Variant()
    dirty_var.vt = 77

    try:
        assert (
            slots._row_property_value(
                visible_this, _UIA_NamePropertyId, ctypes.addressof(name_var)
            )
            == _S_OK
        )
        assert name_var.vt == _VT_BSTR
        assert name_var.pointer
        assert ctypes.wstring_at(name_var.pointer) == "Visible"

        assert (
            slots._row_property_value(
                visible_this, _UIA_ControlTypePropertyId, ctypes.addressof(type_var)
            )
            == _S_OK
        )
        assert (type_var.vt, type_var.number) == (_VT_I4, 50024)

        assert (
            slots._row_property_value(
                visible_this, _UIA_IsOffscreenPropertyId, ctypes.addressof(vis_var)
            )
            == _S_OK
        )
        assert (vis_var.vt, vis_var.truth) == (_VT_BOOL, 0)

        assert (
            slots._row_property_value(
                offscreen_this, _UIA_IsOffscreenPropertyId, ctypes.addressof(off_var)
            )
            == _S_OK
        )
        assert (off_var.vt, off_var.truth) == (_VT_BOOL, -1)

        assert (
            slots._row_property_value(visible_this, 39999, ctypes.addressof(dirty_var))
            == _S_OK
        )
        assert dirty_var.vt == _VT_EMPTY
    finally:
        _oleaut32().VariantClear(ctypes.byref(name_var))


def test_single_select_rows_refuse_add_and_remove_from_selection(slots: Any) -> None:
    # Given a single-select container
    class SingleSelectRows(ARunOfRows):
        def takes_more_than_one(self) -> bool:
            return False

    rows = SingleSelectRows("Alpha", "Beta")
    _, container, _, poster = _a_hosted_container(rows)
    row = _the_row(container, "1")
    assert row is not None
    sel_this = ctypes.addressof(row.shells["selection"])

    # When a client attempts multi-select operations
    added = slots._row_add_to_selection(sel_this)
    removed = slots._row_remove_from_selection(sel_this)

    # Then both refuse with UIA_E_INVALIDOPERATION and post nothing
    assert (added, removed) == (_UIA_E_INVALIDOPERATION, _UIA_E_INVALIDOPERATION)
    assert poster.held == []


def test_expand_collapse_and_expand_state_for_branches_and_leaves(slots: Any) -> None:
    # Given a treeview with a branch ("chores") and a leaf ("sweep")
    tree_rows = ATreeOfRows()
    _, container, _, poster = _a_hosted_container(tree_rows, row_control_type=50024)
    branch = _the_row(container, "chores")
    leaf = _the_row(container, "sweep")
    assert branch is not None and leaf is not None
    branch_this = ctypes.addressof(branch.shells["expand"])
    leaf_this = ctypes.addressof(leaf.shells["expand"])
    state = ctypes.c_int(-1)

    # Leaf reports LeafNode and refuses Expand/Collapse
    assert slots._row_expand_state(leaf_this, ctypes.addressof(state)) == _S_OK
    assert state.value == _ExpandCollapseState_LeafNode
    assert slots._row_expand(leaf_this) == _UIA_E_INVALIDOPERATION
    assert slots._row_collapse(leaf_this) == _UIA_E_INVALIDOPERATION

    # Branch starts Collapsed, becomes Expanded after Expand, then Collapsed after Collapse
    assert slots._row_expand_state(branch_this, ctypes.addressof(state)) == _S_OK
    assert state.value == _ExpandCollapseState_Collapsed

    assert slots._row_expand(branch_this) == _S_OK
    poster.run_everything_posted()
    assert slots._row_expand_state(branch_this, ctypes.addressof(state)) == _S_OK
    assert state.value == _ExpandCollapseState_Expanded

    assert slots._row_collapse(branch_this) == _S_OK
    poster.run_everything_posted()
    assert slots._row_expand_state(branch_this, ctypes.addressof(state)) == _S_OK
    assert state.value == _ExpandCollapseState_Collapsed


def test_backwards_row_navigation_walks_last_child_previous_sibling_and_parent(
    slots: Any,
) -> None:
    # Given a tree container with roots ("chores", "errands") and children ("sweep", "dust")
    _, container, _, _ = _a_hosted_container(ATreeOfRows(), row_control_type=50024)
    container_frag = ctypes.addressof(container.shells["fragment"])
    out = ctypes.c_void_p(0)

    # Container LastChild -> errands
    assert (
        slots._navigate(
            container_frag, _NavigateDirection_LastChild, ctypes.addressof(out)
        )
        == _S_OK
    )
    errands = _ROW_BY_ADDRESS[int(out.value)]
    assert errands.key == "errands"

    # errands PreviousSibling -> chores
    assert (
        slots._row_navigate(
            int(out.value), _NavigateDirection_PreviousSibling, ctypes.addressof(out)
        )
        == _S_OK
    )
    chores = _ROW_BY_ADDRESS[int(out.value)]
    assert chores.key == "chores"

    # chores PreviousSibling -> None (at start)
    assert (
        slots._row_navigate(
            ctypes.addressof(chores.shells["fragment"]),
            _NavigateDirection_PreviousSibling,
            ctypes.addressof(out),
        )
        == _S_OK
    )
    assert out.value is None

    # chores LastChild -> dust
    assert (
        slots._row_navigate(
            ctypes.addressof(chores.shells["fragment"]),
            _NavigateDirection_LastChild,
            ctypes.addressof(out),
        )
        == _S_OK
    )
    dust = _ROW_BY_ADDRESS[int(out.value)]
    assert dust.key == "dust"

    # dust PreviousSibling -> sweep
    assert (
        slots._row_navigate(
            ctypes.addressof(dust.shells["fragment"]),
            _NavigateDirection_PreviousSibling,
            ctypes.addressof(out),
        )
        == _S_OK
    )
    sweep = _ROW_BY_ADDRESS[int(out.value)]
    assert sweep.key == "sweep"

    # dust Parent -> chores; chores Parent -> container fragment
    assert (
        slots._row_navigate(
            ctypes.addressof(dust.shells["fragment"]),
            _NavigateDirection_Parent,
            ctypes.addressof(out),
        )
        == _S_OK
    )
    assert int(out.value) == ctypes.addressof(chores.shells["fragment"])

    assert (
        slots._row_navigate(
            ctypes.addressof(chores.shells["fragment"]),
            _NavigateDirection_Parent,
            ctypes.addressof(out),
        )
        == _S_OK
    )
    assert int(out.value) == container_frag


def test_announce_selection_diffs_baseline_and_raises_the_three_uia_event_ids(
    slots: Any,
) -> None:
    # Given a hosted listbox container with UIA clients listening
    platform, container, core, _ = _a_hosted_container(
        ARunOfRows("Alpha", "Beta", "Gamma"), hwnd=0x5555
    )

    # When selection transitions through single, duplicate, add, remove, and replace
    platform.announce_selection(0x5555, ("0",))
    platform.announce_selection(0x5555, ("0",))
    platform.announce_selection(0x5555, ("0", "2"))
    platform.announce_selection(0x5555, ("2",))
    platform.announce_selection(0x5555, ("1",))

    # Then each real transition raises the right event id on the right row shell
    expected = [
        (ctypes.addressof(container.rows["0"].shells["simple"]), 20012),
        (ctypes.addressof(container.rows["2"].shells["simple"]), 20010),
        (ctypes.addressof(container.rows["0"].shells["simple"]), 20011),
        (ctypes.addressof(container.rows["1"].shells["simple"]), 20012),
    ]
    assert core.events == expected, f"selection events were {core.events}"

    # And when no UIA client is listening, baseline still advances and nothing is raised
    core.listening = False
    core.events.clear()
    platform.announce_selection(0x5555, ("2",))
    assert core.events == []
    assert container.selection_now == ("2",)


def test_announce_change_and_the_property_changed_chain_reach_uia(slots: Any) -> None:
    # Given a hosted widget wired end-to-end from Annotator through
    # _AnnouncesThroughTheProvider to ComProviderPlatform.announce_change
    fake_com, core = _a_fake_com_layer()
    _uiacore._COM_LAYER = fake_com
    platform = ComProviderPlatform(_FakeSubclasses(), Trouble().note)
    hwnd = 0x6666
    platform.host(hwnd, _a_plain_blueprint())
    simple_addr = ctypes.addressof(_BY_HWND[hwnd].shells["simple"])

    poster = HeldPoster()

    class IdleRoot:
        def after_idle(self, action: Any) -> None:
            poster(action)

    draft = FakeVariable("initial")
    notifier = _AnnouncesThroughTheProvider(IdleRoot(), platform)
    annotator = Annotator(
        RecordingStore(),
        variables=VariablesByName({"PY_VAR0": draft}),
        notifier=notifier,
    )
    entry = FakeWidget("Entry", hwnd, textvariable="PY_VAR0")
    annotator.add(entry)
    poster.run_everything_posted()
    core.property_events.clear()

    # When the variable and the name both change
    draft.set("revised")
    annotator.set_name(entry, "Title")
    poster.run_everything_posted()

    # Then UIA received both property-changed events with the exact values
    assert core.property_events == [
        (simple_addr, _UIA_ValueValuePropertyId, _VT_BSTR, "revised"),
        (simple_addr, _UIA_NamePropertyId, _VT_BSTR, "Title"),
    ], f"property-changed events were {core.property_events}"

    # And when no clients listen or the handle is unhosted, nothing is raised
    core.property_events.clear()
    core.listening = False
    platform.announce_change(hwnd, PropId.NAME, "Silent")
    assert core.property_events == []

    core.listening = True
    platform.unhost(hwnd)
    platform.announce_change(hwnd, PropId.NAME, "After unhost")
    assert core.property_events == []
