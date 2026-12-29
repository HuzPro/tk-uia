"""Behavioral spec for the module an application actually imports."""

from __future__ import annotations

import subprocess
import sys

import pytest

import tk_uia
from tests.doubles import FakeInterpreter, FakeRoot, FakeVariable, FakeWidget
from tk_uia import Strategy
from tk_uia.annotate import AnnotationRefused

_A_LABEL_HANDLE = 0x000407A5
_AN_ID_THE_APPLICATION_CHOSE = 4207

_A_WIDGET_APPEARED = "<Map>"
_A_WIDGET_DIED = "<Destroy>"
_ALONGSIDE = "+"
_THE_TABS_CHANGED = "<<NotebookTabChanged>>"


def test_switching_accessibility_on_where_there_is_none_says_so_and_stays_callable() -> (
    None
):
    # Given the same application, running somewhere MSAA does not exist
    root = FakeRoot(FakeInterpreter("8.6.15", "x11", native=False))
    label = FakeWidget("Label", _A_LABEL_HANDLE, text="ready")
    status = FakeVariable("ready")

    # When it switches accessibility on and then says everything it would say
    strategy = tk_uia.enable(root)
    tk_uia.add_acc_object(label)
    tk_uia.set_acc_name(label, "status")
    tk_uia.set_acc_value(label, "ready")
    tk_uia.bind_text_variable(label, status)
    tk_uia.bind_value_variable(label, status)
    tk_uia.set_automation_id(label, _AN_ID_THE_APPLICATION_CHOSE)
    tk_uia.forget(label)

    # Then it is told plainly that nothing was annotated, and not one call raised
    assert strategy is Strategy.UNSUPPORTED, (
        f"claimed {strategy} on a machine with no MSAA to annotate through"
    )


def test_switching_accessibility_on_a_second_time_hands_back_the_installation_already_there() -> (
    None
):
    # Given an application that has already switched accessibility on
    root = FakeRoot(FakeInterpreter("8.6.15", "win32", native=False))
    the_first_time = tk_uia.enable(root)

    # When something switches it on again
    the_second_time = tk_uia.enable(root)

    # Then Tk was told once: a second pair of bindings leaks an `IAccPropServices`
    assert root.class_bindings == [
        (_A_WIDGET_APPEARED, _ALONGSIDE),
        (_A_WIDGET_DIED, _ALONGSIDE),
        (_THE_TABS_CHANGED, _ALONGSIDE),
    ], (
        f"bound {root.class_bindings}; a repeat enable() stacked a second set "
        "of bindings over the first"
    )
    assert the_second_time is the_first_time, (
        f"the second call reported {the_second_time}, the first {the_first_time}"
    )


def test_saying_something_before_accessibility_is_switched_on_is_refused() -> None:
    # Given an application that has not called `enable()` yet
    label = FakeWidget("Label", _A_LABEL_HANDLE, text="ready")

    # When it tries to name a widget anyway
    with pytest.raises(AnnotationRefused) as refusal:
        tk_uia.set_acc_name(label, "status")

    # Then it is told
    assert "enable" in str(refusal.value), (
        f"the refusal has to say what was skipped: {refusal.value}"
    )


def test_describing_an_application_that_has_not_switched_accessibility_on_is_refused() -> (
    None
):
    # Given an application that has not called `enable()` yet
    root = FakeRoot(FakeInterpreter("8.6.15", "win32", native=False))

    # When it asks what it has told Windows about its widgets
    with pytest.raises(AnnotationRefused) as refusal:
        tk_uia.describe(root)

    # Then it is told, in the same words every other call uses
    assert "enable" in str(refusal.value), (
        f"the refusal has to say what was skipped: {refusal.value}"
    )


def test_every_call_an_application_makes_says_what_it_does_when_asked() -> None:
    # Given the names the package publishes as its whole public surface
    published = [getattr(tk_uia, name) for name in tk_uia.__all__]

    # When an editor's hover, or `help()`, asks each callable what it is for
    silent = [
        call.__name__ for call in published if callable(call) and not call.__doc__
    ]

    # Then every one of them answers
    assert silent == [], f"no docstring on {silent}, so hover and help() show nothing"


def test_importing_the_package_reaches_for_neither_tkinter_nor_windows() -> None:
    # Given a Python with every Tk and every Windows-only name taken away
    # When the package, and the module that talks to COM, are imported anyway
    attempt = subprocess.run(
        [sys.executable, "-c", _A_PYTHON_WITH_NEITHER_TK_NOR_WINDOWS],
        capture_output=True,
        text=True,
        check=False,
    )

    # Then both import, and a store can be built without reaching for any of it
    assert attempt.returncode == 0, (
        f"the package cannot be imported without Tk or Windows:\n{attempt.stderr}"
    )


_A_PYTHON_WITH_NEITHER_TK_NOR_WINDOWS = """
import ctypes
import sys

sys.modules["tkinter"] = None
sys.modules["_tkinter"] = None
for windows_only in ("windll", "oledll", "WinDLL", "OleDLL", "WINFUNCTYPE", "HRESULT"):
    if hasattr(ctypes, windows_only):
        delattr(ctypes, windows_only)

try:
    import tkinter
except ImportError:
    pass
else:
    raise SystemExit("tkinter still imported, so this proves nothing")

import tk_uia
import tk_uia._accprop

tk_uia._accprop.AccPropServicesStore()
"""


def test_completion_offers_the_public_surface_and_nothing_else() -> None:
    # Given the package as an IDE or a curious REPL sees it
    import tk_uia

    # When completion asks what is here
    offered = dir(tk_uia)

    # Then it is the public surface alone: no typing imports, no submodules
    assert offered == sorted(tk_uia.__all__), (
        f"dir() leaks names beyond __all__: "
        f"{sorted(set(offered) - set(tk_uia.__all__))}"
    )


def test_enable_only_retains_providers_when_strategy_is_provided() -> None:
    # Given a platform where enable() stands down to UNSUPPORTED
    root = FakeRoot(FakeInterpreter("8.6.15", "x11", native=False))

    # When accessibility is enabled
    strategy = tk_uia.enable(root)

    # Then _providers is None rather than holding an inactive Providers instance
    assert strategy is Strategy.UNSUPPORTED
    assert tk_uia._providers is None


def test_public_forget_also_clears_a_notebooks_tab_overlays() -> None:
    # Given an installed package whose tabs tracker records forget() calls
    from tests.doubles import RecordingStore
    from tk_uia.annotate import Annotator, Installation

    forgotten_tabs: list[str] = []

    class RecordingTabs:
        def refresh(self, widget: object) -> None: ...

        def forget(self, path: str) -> None:
            forgotten_tabs.append(path)

        def on(self, path: str) -> tuple[object, ...]:
            return ()

    tk_uia._installed = Installation(
        Strategy.ANNOTATED, Annotator(RecordingStore()), tabs=RecordingTabs()
    )
    notebook = FakeWidget("TNotebook", _A_LABEL_HANDLE, path=".!notebook")

    # When public forget() is called on the notebook
    tk_uia.forget(notebook)

    # Then the tab overlays for that path are forgotten too
    assert forgotten_tabs == [".!notebook"]


def test_tkvars_trace_remove_swallows_tcl_errors_during_teardown() -> None:
    # Given a variable wrapper whose interpreter and toplevel raise during teardown
    from tests.doubles import FakeTclError
    from tk_uia._tkvars import _AVariableTheApplicationOwns

    deleted: list[str] = []

    class DyingInterpreter:
        def call(self, *args: object) -> object:
            raise FakeTclError("interpreter tearing down")

    class DyingToplevel:
        def deletecommand(self, name: str) -> None:
            deleted.append(name)
            raise FakeTclError("command already gone")

    class DyingWidget:
        tk = DyingInterpreter()

        def winfo_toplevel(self) -> DyingToplevel:
            return DyingToplevel()

    variable = _AVariableTheApplicationOwns(
        DyingWidget(), "PY_VAR0", gone=FakeTclError
    )

    # When trace_remove runs mid-teardown
    variable.trace_remove("write", "cb_1")

    # Then deletecommand was still attempted and neither TclError escaped
    assert deleted == ["cb_1"]
