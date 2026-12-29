"""Reach a variable the application owns, by the name its widget declared.

Raw Tcl calls, never a `tkinter.Variable` wrapper: `Variable.__del__` unsets
the Tcl variable it names, silently destroying the application's data.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from tk_uia.annotate import TkVariable

if TYPE_CHECKING:
    import tkinter


def _tcl_error() -> type[BaseException] | tuple[type[BaseException], ...]:
    try:
        from tkinter import TclError
    except ImportError:
        return ()
    return TclError


class _AVariableTheApplicationOwns:
    """One Tcl variable, read and traced by name and never taken over."""

    def __init__(
        self,
        widget: tkinter.Misc,
        name: str,
        gone: type[BaseException] | tuple[type[BaseException], ...] | None = None,
    ) -> None:
        self._interpreter = widget.tk
        # Against the window, not the widget: Tk deletes a widget's Tcl
        # commands with it, leaving any trace firing at a command that is gone.
        self._where_a_callback_becomes_a_command = widget.winfo_toplevel()
        self._name = name
        self._gone = gone

    def _error_type(self) -> type[BaseException] | tuple[type[BaseException], ...]:
        return _tcl_error() if self._gone is None else self._gone

    def get(self) -> object:
        try:
            return self._interpreter.call("set", self._name)
        except self._error_type():
            # Tcl refuses to read a variable that is not there, and to a client
            # "not there" and "empty" are the same answer.
            return ""

    def trace_add(self, mode: str, callback: Callable[..., object]) -> str:
        command = self._where_a_callback_becomes_a_command.register(callback)
        self._interpreter.call("trace", "add", "variable", self._name, mode, command)
        return command

    def trace_remove(self, mode: str, callback_name: str) -> None:
        # The trace comes off first and the command second. The other order
        # leaves a window in which a write reaches a command that has gone.
        gone = self._error_type()
        try:
            self._interpreter.call(
                "trace", "remove", "variable", self._name, mode, callback_name
            )
        except gone:
            pass
        try:
            self._where_a_callback_becomes_a_command.deletecommand(callback_name)
        except gone:
            pass


def a_variable_the_application_owns(widget: tkinter.Misc, name: str) -> TkVariable:
    """The variable this widget declared, reachable and still the application's."""
    return _AVariableTheApplicationOwns(widget, name)
