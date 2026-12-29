"""A Tk application whose widgets answer UIA for themselves, for the pattern specs."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import tk_uia
from tk_uia import Strategy

NEW_TASK = "New Task"
OPEN_DIALOG = "Open Dialog"
SAVE = "Save"
PROXY_BUTTON = "Proxy Button"
NOTIFY = "Notify"
HIGH = "High"
TITLE_ENTRY = "Title"
LOCKED_TITLE = "Reference number"
LOCKED_DRAFT = "TK-0042"
VOLUME = "Volume"
CONFIRMATION = "Confirmation"
PRESSES = "plain tally"
TTK_PRESSES = "themed tally"
PROXY_PRESSES = "proxy tally"
THE_HELP = "the help the application chose"
THE_DESCRIPTION = "the description the application chose"
GENERAL_TAB = "General"
ADVANCED_TAB = "Advanced"
ON_THE_FIRST_PAGE = "the first page"
ON_THE_SECOND_PAGE = "the second page"
RED = "Red"
GREEN = "Green"
BLUE = "Blue"
SEARCH_RESULTS = "Search results"
RESULT_ROWS = (
    "Rust in production",
    "Go in anger",
    "Zig in doubt",
    "C in charge",
    "Lisp in waiting",
)
THE_SELECTED_ROW = "Rust in production"
A_COLOUR_NOBODY_OFFERED = "Mauve"
NOTHING_YET = "-"

REFRESH_THE_RESULTS = "refresh-the-results"
THE_ROW_A_REFRESH_BRINGS = "Hare in front"

TASK_TREE = "Task tree"
TREE_BRANCH = "Chores"
TREE_SECOND_BRANCH = "Errands"
TREE_LEAVES = ("Sweep the floor", "Dust the shelves")

_HOW_OFTEN_TO_CHECK_FOR_A_COMMAND_MS = 200


def chose(colour: str) -> str:
    """How the app reports the selection event it saw, where a spec can read it."""
    return f"the app heard {colour}"


def picked(*rows: str) -> str:
    """How the app reports the `<<ListboxSelect>>` it saw, where a spec can read it."""
    return f"the list heard {' + '.join(rows)}"


def picked_in_tree(*rows: str) -> str:
    """How the app reports the `<<TreeviewSelect>>` it saw, where a spec can read it."""
    return f"the tree heard {' + '.join(rows)}"


_NEVER = 0


def presses(kind: str, count: int) -> str:
    return f"{kind} {count}"


def main(title: str, commands: Path) -> None:
    root = tk.Tk()
    # Two columns keep the window short enough to fit on 1024x768 CI desktops.
    root.geometry("760x560")

    left = tk.Frame(root)
    left.pack(side="left", fill="both", expand=True, padx=8, pady=4)
    right = tk.Frame(root)
    right.pack(side="left", fill="both", expand=True, padx=8, pady=4)

    tk.Label(left, text="Task list").pack(pady=4)

    pressed = tk.StringVar(value=presses(PRESSES, _NEVER))
    new_task = tk.Button(left, text=NEW_TASK, command=lambda: _count(pressed, PRESSES))
    new_task.pack(pady=3)
    tk.Label(left, textvariable=pressed).pack()

    tk.Button(
        left,
        text=OPEN_DIALOG,
        command=lambda: messagebox.showinfo(CONFIRMATION, "created"),
    ).pack(pady=3)

    ttk_pressed = tk.StringVar(value=presses(TTK_PRESSES, _NEVER))
    ttk.Button(left, text=SAVE, command=lambda: _count(ttk_pressed, TTK_PRESSES)).pack(
        pady=3
    )
    tk.Label(left, textvariable=ttk_pressed).pack()

    proxy_pressed = tk.StringVar(value=presses(PROXY_PRESSES, _NEVER))
    proxy_button = tk.Button(
        left, text=PROXY_BUTTON, command=lambda: _count(proxy_pressed, PROXY_PRESSES)
    )
    proxy_button.pack(pady=3)
    tk.Label(left, textvariable=proxy_pressed).pack()

    draft = tk.StringVar(value="")
    title_entry = tk.Entry(left, width=30, textvariable=draft)
    title_entry.pack(pady=3)

    locked_entry = tk.Entry(left, width=30)
    locked_entry.insert(0, LOCKED_DRAFT)
    locked_entry.config(state="readonly")
    locked_entry.pack(pady=3)

    notify = tk.IntVar(master=root, value=0)
    tk.Checkbutton(left, text=NOTIFY, variable=notify).pack(pady=3)

    priority = tk.IntVar(master=root, value=0)
    tk.Radiobutton(left, text=HIGH, value=1, variable=priority).pack(pady=3)

    scale = tk.Scale(right, from_=0, to=10, orient="horizontal", label=VOLUME)
    scale.pack(pady=3)

    ttk.Progressbar(right, value=40, maximum=100).pack(pady=3)

    colour = tk.StringVar(value=RED)
    combobox = ttk.Combobox(
        right, state="readonly", values=(RED, GREEN, BLUE), textvariable=colour
    )
    combobox.pack(pady=3)
    chosen = tk.StringVar(value=chose(NOTHING_YET))
    combobox.bind(
        "<<ComboboxSelected>>", lambda _event: chosen.set(chose(colour.get()))
    )
    tk.Label(right, textvariable=chosen).pack()

    notebook = ttk.Notebook(right)
    unshown_pages: list[tk.Misc] = []
    for index, (page_name, page_words) in enumerate(
        (
            (GENERAL_TAB, ON_THE_FIRST_PAGE),
            (ADVANCED_TAB, ON_THE_SECOND_PAGE),
        )
    ):
        page = ttk.Frame(notebook)
        ttk.Label(page, text=page_words).pack(padx=8, pady=8)
        notebook.add(page, text=page_name)
        if index > 0:
            unshown_pages.append(page)
    notebook.pack(pady=3)

    results = tk.Listbox(right, height=3, selectmode="extended")
    for row in RESULT_ROWS:
        results.insert("end", row)
    results.pack(pady=3)
    row_heard = tk.StringVar(value=picked(NOTHING_YET))
    results.bind(
        "<<ListboxSelect>>",
        lambda _event: row_heard.set(
            picked(*(results.get(chosen) for chosen in results.curselection()))
        ),
    )
    tk.Label(right, textvariable=row_heard).pack()

    tree = ttk.Treeview(right, height=4, show="tree")
    chores = tree.insert("", "end", text=TREE_BRANCH)
    for leaf in TREE_LEAVES:
        tree.insert(chores, "end", text=leaf)
    tree.insert("", "end", text=TREE_SECOND_BRANCH)
    tree.pack(pady=3)
    branch_heard = tk.StringVar(value=picked_in_tree(NOTHING_YET))
    tree.bind(
        "<<TreeviewSelect>>",
        lambda _event: branch_heard.set(
            picked_in_tree(*(tree.item(chosen, "text") for chosen in tree.selection()))
        ),
    )
    tk.Label(right, textvariable=branch_heard).pack()

    root.update()
    _every_widget_is_on_screen(root, unshown_pages)

    strategy = tk_uia.enable(root)
    if strategy is not Strategy.PROVIDED:
        raise SystemExit(
            f"tk_uia.enable reported {strategy}, not {Strategy.PROVIDED}: "
            "these widgets would not be answering for themselves, so the "
            "pattern specs would be measuring the proxy"
        )

    _watching_for_commands(root, results, commands)

    tk_uia.set_acc_name(title_entry, TITLE_ENTRY)
    tk_uia.set_acc_name(locked_entry, LOCKED_TITLE)
    tk_uia.set_acc_name(results, SEARCH_RESULTS)
    tk_uia.set_acc_name(tree, TASK_TREE)
    tk_uia.set_acc_value(results, THE_SELECTED_ROW)
    tk_uia.set_acc_help(new_task, THE_HELP)
    tk_uia.set_acc_description(new_task, THE_DESCRIPTION)
    tk_uia.leave_to_the_proxy(proxy_button)
    root.title(title)
    root.update_idletasks()

    root.mainloop()


def _count(tally: tk.StringVar, kind: str) -> None:
    already = int(tally.get().split()[-1])
    tally.set(presses(kind, already + 1))


def _every_widget_is_on_screen(root: tk.Tk, unshown_pages: list[tk.Misc]) -> None:
    """Refuse to start if the geometry manager silently dropped any widget."""
    hidden_prefixes = tuple(str(page) for page in unshown_pages)
    missing: list[str] = []

    def walk(parent: tk.Misc) -> None:
        for child in parent.winfo_children():
            path = str(child)
            if any(
                path == prefix or path.startswith(f"{prefix}.")
                for prefix in hidden_prefixes
            ):
                continue
            if not (
                child.winfo_ismapped()
                and child.winfo_width() > 0
                and child.winfo_height() > 0
            ):
                missing.append(f"{path} ({child.winfo_class()})")
            walk(child)

    walk(root)
    if missing:
        raise SystemExit(
            f"Tk never put {missing} on screen; give the fixture window more "
            "room so the pattern specs do not fail on a dropped widget."
        )


def _watching_for_commands(root: tk.Tk, results: tk.Listbox, commands: Path) -> None:
    """Do what a spec asks, on Tk's own thread."""

    def look() -> None:
        request = commands / REFRESH_THE_RESULTS
        if request.exists():
            # Removed before acting, so the command runs exactly once.
            request.unlink()
            results.delete(0)
            results.insert("end", THE_ROW_A_REFRESH_BRINGS)
        root.after(_HOW_OFTEN_TO_CHECK_FOR_A_COMMAND_MS, look)

    root.after(_HOW_OFTEN_TO_CHECK_FOR_A_COMMAND_MS, look)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
