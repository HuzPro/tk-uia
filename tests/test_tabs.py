"""A notebook's tabs, which have no window handle until this gives them one."""

from __future__ import annotations

from tests.doubles import FakeTclError, RecordingStore
from tk_uia.annotate import PropId
from tk_uia.roles import Role
from tk_uia.tabs import Tab, TabHandles, tabs_on, wiring_over_the_notebook


class FakeStrip:
    """A tab strip, answering the two questions the scan asks of a real one.

    `tab_at` answers None off the strip, where the real one raises.
    """

    def __init__(
        self,
        spans: dict[int, tuple[int, int]],
        texts: dict[int, str],
        *,
        size: tuple[int, int] = (400, 300),
        strip: tuple[int, int] = (0, 24),
        taller: int | None = None,
    ) -> None:
        self._spans = spans
        self._texts = texts
        self._size = size
        self._top, self._bottom = strip
        self.measurements_before_settling = 0
        self._settled = False
        # Which tab, if any, is the selected one.
        self._taller = taller

    def settle(self) -> None:
        self._settled = True

    def tab_at(self, x: int, y: int) -> int | None:
        if not self._settled:
            self.measurements_before_settling += 1
        for index, (left, right) in self._spans.items():
            if (
                left <= x < right
                and self._runs_down(index)[0] <= y < self._runs_down(index)[1]
            ):
                return index
        return None

    def _runs_down(self, index: int) -> tuple[int, int]:
        if self._taller is None or index == self._taller:
            return self._top, self._bottom
        return self._top + _HOW_FAR_A_SELECTED_TAB_STANDS_PROUD, (
            self._bottom - _HOW_FAR_A_SELECTED_TAB_STANDS_PROUD
        )

    def text_of(self, index: int) -> str:
        return self._texts[index]

    def size(self) -> tuple[int, int]:
        return self._size


class RecordingWindows:
    def __init__(self) -> None:
        self.made: list[tuple[int, tuple[int, int, int, int]]] = []
        self.moved: list[tuple[int, tuple[int, int, int, int]]] = []
        self.destroyed: list[int] = []
        self._next = 5000

    def create(self, parent: int, left: int, top: int, width: int, height: int) -> int:
        self._next += 1
        self.made.append((parent, (left, top, width, height)))
        return self._next

    def move(self, hwnd: int, left: int, top: int, width: int, height: int) -> None:
        self.moved.append((hwnd, (left, top, width, height)))

    def destroy(self, hwnd: int) -> None:
        self.destroyed.append(hwnd)

    def alive(self) -> int:
        return len(self.made) - len(self.destroyed)


def a_strip_of(*names: str) -> FakeStrip:
    return FakeStrip(
        spans={index: (index * 40, index * 40 + 40) for index in range(len(names))},
        texts=dict(enumerate(names)),
    )


def a_notebook_of(*names: str) -> tuple[RecordingStore, RecordingWindows, TabHandles]:
    store, windows = RecordingStore(), RecordingWindows()
    handles = TabHandles(store, windows)
    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, tabs_on(a_strip_of(*names)))
    return store, windows, handles


_A_NOTEBOOK = ".!notebook"
_ITS_HANDLE = 99
_HOW_FAR_A_SELECTED_TAB_STANDS_PROUD = 2


def test_a_strip_whose_selected_tab_stands_proud_still_yields_every_tab() -> None:
    # Given the strip ttk really draws: on Tk 8.6.15 tab 0 ran rows 0..23, others 2..21
    strip = FakeStrip(
        spans={index: (index * 40, index * 40 + 40) for index in range(3)},
        texts={0: "Alpha", 1: "Beta", 2: "Gamma"},
        taller=0,
    )

    found = tabs_on(strip)

    # Then all three are found
    assert [tab.text for tab in found] == ["Alpha", "Beta", "Gamma"], (
        f"found {[tab.text for tab in found]}; the scan crossed a row that only "
        "the selected tab reaches"
    )
    # And every tab is given the strip's full extent rather than its own
    assert {(tab.top, tab.height) for tab in found} == {(0, 24)}


def test_the_scan_finds_each_tab_where_the_notebook_says_it_is() -> None:
    found = tabs_on(a_strip_of("Alpha", "Beta"))

    assert found == (
        Tab(text="Alpha", left=0, top=0, width=40, height=24, index=0),
        Tab(text="Beta", left=40, top=0, width=40, height=24, index=1),
    )


def test_the_layout_is_left_to_settle_before_a_single_thing_is_measured() -> None:
    # Given a strip that records anything asked of it before it has settled
    strip = a_strip_of("Alpha", "Beta")

    tabs_on(strip)

    # Then nothing was: Tk lays a strip out on idle, so an immediate scan finds it stale
    assert strip.measurements_before_settling == 0, (
        f"{strip.measurements_before_settling} measurements were taken against a "
        "layout Tk had not finished"
    )


def test_a_notebook_with_no_tabs_on_it_yields_nothing_to_give_a_handle_to() -> None:
    assert tabs_on(FakeStrip(spans={}, texts={})) == ()


def test_a_strip_inset_from_the_notebooks_top_left_is_measured_where_it_really_is() -> (
    None
):
    inset = FakeStrip(spans={0: (2, 60)}, texts={0: "Only"}, strip=(4, 30))

    assert tabs_on(inset) == (Tab(text="Only", left=2, top=4, width=58, height=26),)


def test_every_tab_is_given_a_window_of_its_own_saying_which_tab_it_is() -> None:
    store, windows, handles = a_notebook_of("Alpha", "Beta")

    assert [parent for parent, _ in windows.made] == [_ITS_HANDLE, _ITS_HANDLE]
    assert [rect for _, rect in windows.made] == [(0, 0, 40, 24), (40, 0, 40, 24)]
    assert [store.properties(hwnd) for hwnd in handles.handles(_A_NOTEBOOK)] == [
        {PropId.ROLE: Role.PAGE_TAB.value, PropId.NAME: "Alpha"},
        {PropId.ROLE: Role.PAGE_TAB.value, PropId.NAME: "Beta"},
    ]


def test_a_strip_that_has_not_changed_costs_nothing_to_refresh() -> None:
    _, windows, handles = a_notebook_of("Alpha", "Beta")
    already = list(handles.handles(_A_NOTEBOOK))

    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, tabs_on(a_strip_of("Alpha", "Beta")))

    # `<<NotebookTabChanged>>` fires on every tab *selection*, not only on real changes
    assert list(handles.handles(_A_NOTEBOOK)) == already
    assert len(windows.made) == 2
    assert windows.moved == []
    assert windows.destroyed == []


def test_a_tab_that_shifts_along_moves_the_window_it_already_has() -> None:
    _, windows, handles = a_notebook_of("Alpha", "Beta")
    shifted = (Tab("Alpha", 0, 0, 40, 24, index=0), Tab("Beta", 55, 0, 40, 24, index=1))

    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, shifted)

    assert len(windows.made) == 2
    assert windows.moved == [(handles.handles(_A_NOTEBOOK)[1], (55, 0, 40, 24))]


def test_a_renamed_tab_says_its_new_name_without_being_given_a_new_window() -> None:
    store, windows, handles = a_notebook_of("Alpha")

    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, (Tab("Renamed", 0, 0, 40, 24),))

    only = handles.handles(_A_NOTEBOOK)[0]
    assert store.properties(only)[PropId.NAME] == "Renamed"
    assert len(windows.made) == 1


def test_a_tab_that_has_gone_takes_its_window_with_it() -> None:
    _, windows, handles = a_notebook_of("Alpha", "Beta")
    surplus = handles.handles(_A_NOTEBOOK)[1]

    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, tabs_on(a_strip_of("Alpha")))

    assert windows.destroyed == [surplus]
    assert windows.alive() == 1


def test_a_surrendered_window_is_cleared_before_windows_can_hand_it_out_again() -> None:
    store, _, handles = a_notebook_of("Alpha", "Beta")
    surplus = handles.handles(_A_NOTEBOOK)[1]

    handles.refresh(_A_NOTEBOOK, _ITS_HANDLE, tabs_on(a_strip_of("Alpha")))

    # Cleared, and cleared *first*: Windows hands the same handle out again
    assert store.cleared == [surplus]
    assert store.properties(surplus) == {}


def test_a_notebook_that_goes_away_takes_every_tab_window_with_it() -> None:
    store, windows, handles = a_notebook_of("Alpha", "Beta")
    made = list(handles.handles(_A_NOTEBOOK))

    handles.forget(_A_NOTEBOOK)

    assert windows.destroyed == made
    assert store.cleared == made
    assert handles.handles(_A_NOTEBOOK) == ()


def test_one_notebook_going_away_leaves_another_notebooks_tabs_alone() -> None:
    store, windows = RecordingStore(), RecordingWindows()
    handles = TabHandles(store, windows)
    handles.refresh(".!one", 11, tabs_on(a_strip_of("Alpha")))
    handles.refresh(".!two", 22, tabs_on(a_strip_of("Beta", "Gamma")))

    handles.forget(".!one")

    assert len(handles.handles(".!two")) == 2
    assert windows.alive() == 2


def test_forgetting_a_notebook_that_was_never_reached_is_not_an_error() -> None:
    handles = TabHandles(RecordingStore(), RecordingWindows())

    handles.forget(".!never-seen")

    assert handles.handles(".!never-seen") == ()


def test_the_tabs_a_notebook_has_handles_for_can_be_read_back_for_a_report() -> None:
    _, _, handles = a_notebook_of("Alpha", "Beta")

    assert [tab.text for tab in handles.on(_A_NOTEBOOK)] == ["Alpha", "Beta"]


def test_a_notebook_nothing_reached_reports_no_tabs_rather_than_raising() -> None:
    handles = TabHandles(RecordingStore(), RecordingWindows())

    assert handles.on(_A_NOTEBOOK) == ()


class RecordingActivation:
    """A tab activation layer that keeps what it was handed."""

    def __init__(self) -> None:
        self.attached: dict[int, object] = {}
        self.detached: list[int] = []

    def attach(self, hwnd: int, wiring: object) -> None:
        self.attached[hwnd] = wiring

    def detach(self, hwnd: int) -> None:
        self.detached.append(hwnd)


class FakeNotebookWidget:
    """The notebook, as the tab wiring drives it."""

    def __init__(self, tabs: list[str]) -> None:
        self.tabs_now = tabs
        self.current = 0
        self.selected_with: list[int] = []

    def index(self, what: str) -> int:
        assert what == "current"
        return self.current

    def select(self, index: int) -> None:
        self.selected_with.append(index)
        self.current = index

    def tab(self, index: int, option: str) -> str:
        assert option == "text"
        return self.tabs_now[index]

    def after_idle(self, action) -> None:
        action()

    def winfo_exists(self) -> bool:
        return True


def test_a_handled_tab_is_offered_for_activation_beside_its_annotation() -> None:
    # Given a notebook whose handles carry an activation layer
    from tk_uia.tabs import wiring_over_the_notebook

    store, windows = RecordingStore(), RecordingWindows()
    activation = RecordingActivation()
    handles = TabHandles(store, windows, activation)
    notebook = FakeNotebookWidget(["Alpha", "Beta"])

    # When the strip is scanned
    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(a_strip_of("Alpha", "Beta")),
        wiring_over_the_notebook(notebook),
    )

    # Then each tab's window was offered for activation, wired to the strip
    assert len(activation.attached) == 2, (
        f"{len(activation.attached)} of 2 tabs were offered for activation"
    )
    second = list(activation.attached.values())[1]
    assert second.text() == "Beta", (
        "the second tab's wiring reads someone else's caption"
    )


def test_selecting_through_a_tabs_wiring_selects_where_it_stands_right_now() -> None:
    # Given two tabs sharing a caption, and the wiring of the second
    from tk_uia.tabs import wiring_over_the_notebook

    activation = RecordingActivation()
    handles = TabHandles(RecordingStore(), RecordingWindows(), activation)
    notebook = FakeNotebookWidget(["Untitled", "Untitled"])
    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(a_strip_of("Untitled", "Untitled")),
        wiring_over_the_notebook(notebook),
    )
    survivor = next(iter(activation.attached.values()))

    # When the strip reorders underneath it and the wiring is asked to select
    notebook.tabs_now = ["Untitled"]
    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(a_strip_of("Untitled")),
        wiring_over_the_notebook(notebook),
    )
    survivor.select()

    # Then it selected the position its window stands at now, never a captured one
    assert notebook.selected_with == [0], (
        f"the wiring selected {notebook.selected_with}; a captured index "
        "would press a tab that no longer exists"
    )


def test_a_surrendered_tab_is_detached_before_its_window_is_destroyed() -> None:
    # Given a notebook that loses its second tab
    from tk_uia.tabs import wiring_over_the_notebook

    activation = RecordingActivation()
    windows = RecordingWindows()
    handles = TabHandles(RecordingStore(), windows, activation)
    notebook = FakeNotebookWidget(["Alpha", "Beta"])
    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(a_strip_of("Alpha", "Beta")),
        wiring_over_the_notebook(notebook),
    )
    the_second_handle = handles.handles(_A_NOTEBOOK)[1]

    # When the tab goes
    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(a_strip_of("Alpha")),
        wiring_over_the_notebook(notebook),
    )

    # Then its activation came off, and its window went after
    assert the_second_handle in activation.detached, (
        "a surrendered tab's activation was never detached; the recycled "
        "handle would answer for a dead tab"
    )
    assert the_second_handle in windows.destroyed


def test_a_hidden_tab_does_not_shift_later_tabs_onto_its_index() -> None:
    # Given a three-tab notebook whose middle tab (index 1) is hidden, so the
    # strip only paints indexes 0 and 2
    strip = FakeStrip(
        spans={0: (0, 40), 2: (40, 80)},
        texts={0: "Alpha", 1: "Hidden", 2: "Gamma"},
    )
    activation = RecordingActivation()
    handles = TabHandles(RecordingStore(), RecordingWindows(), activation)
    notebook = FakeNotebookWidget(["Alpha", "Hidden", "Gamma"])

    handles.refresh(
        _A_NOTEBOOK,
        _ITS_HANDLE,
        tabs_on(strip),
        wiring_over_the_notebook(notebook),
    )

    # Then the second overlay resolves to notebook index 2, never list position 1
    first_hwnd, second_hwnd = handles.handles(_A_NOTEBOOK)
    assert handles.position_of(_A_NOTEBOOK, first_hwnd) == 0
    assert handles.position_of(_A_NOTEBOOK, second_hwnd) == 2

    second_wiring = activation.attached[second_hwnd]
    assert second_wiring.text() == "Gamma"
    second_wiring.select()
    assert notebook.selected_with == [2], (
        f"selecting the visible tab after a hidden one hit index {notebook.selected_with}"
    )
    assert second_wiring.is_selected() is True


def test_tab_wiring_returns_safe_defaults_when_the_notebook_raises_tcl_error() -> None:
    # Given a notebook whose Tk commands raise because it is mid-teardown
    class DyingNotebook:
        def winfo_id(self) -> int:
            return _ITS_HANDLE

        def tab(self, tab_id: int, option: str) -> str:
            raise FakeTclError("bad window path name")

        def select(self, tab_id: int) -> None:
            raise FakeTclError("bad window path name")

        def index(self, tab_id: str) -> int:
            raise FakeTclError("bad window path name")

        def after_idle(self, func) -> None:
            func()

        def winfo_exists(self) -> bool:
            raise FakeTclError("bad window path name")

    wiring = wiring_over_the_notebook(DyingNotebook(), gone=FakeTclError)(lambda: 0)

    # When every callback is invoked during teardown
    # Then each returns a safe default without propagating into COM
    assert wiring.text() == ""
    wiring.select()
    assert wiring.is_selected() is False
    assert wiring.still_there() is False
