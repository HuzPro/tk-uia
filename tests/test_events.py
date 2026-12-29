"""Behavioral spec for saying that a written property changed, exactly once."""

from __future__ import annotations

import subprocess
import sys

from tests.doubles import (
    FakeTclError,
    FakeVariable,
    FakeWidget,
    RecordingNotifier,
    RecordingStore,
    VariablesByName,
)
from tk_uia import _AnnouncesThroughTheProvider
from tk_uia.annotate import Annotator, PropId

_AN_ENTRY_HANDLE = 0x000907E2
_A_LABEL_HANDLE = 0x000907E3
_A_BUTTON_HANDLE = 0x000907E4

_A_DECLARED_VARIABLE = "PY_VAR0"


def test_a_followed_variable_write_reaches_the_notifier_with_the_new_value() -> None:
    # Given an entry whose declared variable the annotator follows
    variable = FakeVariable("first draft")
    notifier = RecordingNotifier()
    annotator = Annotator(
        RecordingStore(),
        variables=VariablesByName({_A_DECLARED_VARIABLE: variable}),
        notifier=notifier,
    )
    entry = FakeWidget("Entry", _AN_ENTRY_HANDLE, textvariable=_A_DECLARED_VARIABLE)
    annotator.add(entry)
    heard_before = len(notifier.heard)

    # When the application writes the variable
    variable.set("second draft")

    # Then whoever listens hears the new value against the widget's handle
    assert notifier.heard[heard_before:] == [
        (_AN_ENTRY_HANDLE, PropId.VALUE, "second draft")
    ], f"the notifier heard {notifier.heard[heard_before:]}"


def test_writing_the_value_already_said_reaches_no_notifier_at_all() -> None:
    # Given a label already announced once
    notifier = RecordingNotifier()
    annotator = Annotator(RecordingStore(), notifier=notifier)
    label = FakeWidget("Label", _A_LABEL_HANDLE, text="Task list")
    annotator.add(label)
    heard_before = len(notifier.heard)

    # When the same words are said again, as every `<Map>` does
    annotator.add(label)

    # Then nobody is told anything changed, because nothing did
    assert notifier.heard[heard_before:] == [], (
        "an unchanged value was announced as a change; a screen reader would "
        "repeat the widget on every geometry shuffle"
    )


def test_a_name_the_application_sets_by_hand_is_announced_as_changed() -> None:
    # Given a button
    notifier = RecordingNotifier()
    annotator = Annotator(RecordingStore(), notifier=notifier)
    button = FakeWidget("Button", _A_BUTTON_HANDLE, text="New Task")
    annotator.add(button)

    # When the application renames it
    annotator.set_name(button, "Create a task")

    # Then the change is heard
    assert (_A_BUTTON_HANDLE, PropId.NAME, "Create a task") in notifier.heard, (
        f"set_acc_name went unannounced; the notifier heard {notifier.heard}"
    )


def test_only_a_property_uia_has_an_event_for_is_carried_to_the_tk_thread() -> None:
    # Given the notifier `enable()` installs, over a platform and a root that
    # record what each was asked
    posted: list[object] = []
    asked: list[PropId] = []

    class ThePlatformTheProviderLayerGives:
        def announces(self, prop: PropId) -> bool:
            asked.append(prop)
            return prop in (PropId.NAME, PropId.VALUE)

        def announce_change(self, hwnd: int, prop: PropId, now: object) -> None: ...

    class ARootThatRecordsWhatWasPosted:
        def after_idle(self, action: object) -> None:
            posted.append(action)

    notifier = _AnnouncesThroughTheProvider(
        ARootThatRecordsWhatWasPosted(), ThePlatformTheProviderLayerGives()
    )

    # When a role and a name both change, as they do for every widget at <Map>
    notifier.changed(_A_BUTTON_HANDLE, PropId.ROLE, 43)
    notifier.changed(_A_BUTTON_HANDLE, PropId.NAME, "New Task")

    # Then only the name reached the Tk thread: a role has no property-changed
    # event, so posting one would cost every widget an idle callback for nothing
    assert asked == [PropId.ROLE, PropId.NAME], f"the platform was asked {asked}"
    assert len(posted) == 1, (
        f"posted {len(posted)} actions for two changes, one of which UIA has no "
        "event for"
    )


def test_the_notifier_swallows_teardown_errors_without_reaching_for_tkinter() -> None:
    # Given a root whose interpreter is already tearing down
    class ADyingRoot:
        def after_idle(self, action: object) -> None:
            raise FakeTclError("application has been destroyed")

    class AlwaysAnnounces:
        def announces(self, prop: PropId) -> bool:
            return True

        def announce_change(self, hwnd: int, prop: PropId, now: object) -> None: ...

    notifier = _AnnouncesThroughTheProvider(
        ADyingRoot(), AlwaysAnnounces(), gone=FakeTclError
    )

    # When a property change arrives mid-teardown
    # Then it returns cleanly rather than propagating out of a variable trace
    notifier.changed(_A_BUTTON_HANDLE, PropId.NAME, "New Task")


def test_the_notifier_and_enable_work_when_tkinter_cannot_be_imported() -> None:
    # Given a Python with both `tkinter` and `_tkinter` blocked
    attempt = subprocess.run(
        [sys.executable, "-c", _AN_ANNOUNCEMENT_WITHOUT_TKINTER],
        capture_output=True,
        text=True,
        check=False,
    )

    # Then announcing a property change and enabling against doubles both run
    assert attempt.returncode == 0, (
        f"the notifier or enable() reached for tkinter:\n{attempt.stderr}"
    )


_AN_ANNOUNCEMENT_WITHOUT_TKINTER = """
import sys

sys.modules["tkinter"] = None
sys.modules["_tkinter"] = None

import tk_uia
from tests.doubles import FakeInterpreter, FakeRoot
from tk_uia import _AnnouncesThroughTheProvider
from tk_uia.annotate import PropId

posted = []


class Platform:
    def announces(self, prop):
        return prop is PropId.NAME

    def announce_change(self, hwnd, prop, now):
        pass


class Root:
    def after_idle(self, action):
        posted.append(action)


notifier = _AnnouncesThroughTheProvider(Root(), Platform())
notifier.changed(0x100, PropId.NAME, "Save")
assert len(posted) == 1

root = FakeRoot(FakeInterpreter("8.6.15", "x11", native=False))
assert tk_uia.enable(root) is tk_uia.Strategy.UNSUPPORTED
"""
