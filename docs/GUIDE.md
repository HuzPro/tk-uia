# tk-uia guide

The reference. What was measured, what was not, and why the design is shaped
this way.

If you want a working form in ten minutes, read
[COOKBOOK.md](https://github.com/HuzPro/tk-uia/blob/main/COOKBOOK.md) first.
The [README](https://github.com/HuzPro/tk-uia/blob/main/README.md) is the pitch
and the quickstart. This page is everything underneath them.

**Contents**

- [The claim, stated precisely](#the-claim-stated-precisely)
- [Is this for you?](#is-this-for-you)
- [What one call gives you](#what-one-call-gives-you)
- [The API](#the-api)
- [The caption an entry has, and Tk does not record](#the-caption-an-entry-has-and-tk-does-not-record)
- [How it works](#how-it-works)
- [Activation: what presses, and what only advertises](#activation-what-presses-and-what-only-advertises)
- [The two views, and which write reaches which](#the-two-views-and-which-write-reaches-which)
- [The app you cannot modify](#the-app-you-cannot-modify)
- [Caveats worth knowing](#caveats-worth-knowing)
- [What your own application tells Windows](#what-your-own-application-tells-windows)
- [The forward path: this library is deliberately temporary](#the-forward-path-this-library-is-deliberately-temporary)
- [Prior art, honestly](#prior-art-honestly)
- [Measured](#measured)
- [Not yet verified: a real screen reader](#not-yet-verified-a-real-screen-reader)
- [Development](#development)

## The claim, stated precisely

It is often said that "Tk exposes no accessibility tree". That is untrue, and
the sloppy version is worth correcting because someone will check. Probed
against Tk 8.6.15 on Windows 11, across 30 widget types:

- The toplevel **is** in the tree, as a `WindowControl` with the right title.
- Every widget **is** in the tree. Tk creates one real HWND per widget, and
  every `BoundingRectangle` is correct.
- `Name` and `AutomationId` are **empty for all 30**.
- `tk.Button` / `Checkbutton` / `Radiobutton` are `ButtonControl`. `tk.Label` is
  an **`ImageControl`**. `tk.Entry`, `Text`, `Canvas`, `Listbox` and **all 15
  `ttk` widget types** are anonymous `PaneControl`.

So the accurate statement is: **Tk exposes unnamed, mis-roled controls.** There
is structure. There is nothing to announce and nothing to match on. No amount of
cleverness in the client fixes it, because there is no name to search for. The
application has to say who its widgets are, and that is what `enable()` does on
its behalf.

## Is this for you?

| Your situation | What to reach for |
|---|---|
| Tkinter app **you own**, and you want screen-reader users to be able to use it | **tk-uia.** This is the whole reason it exists. |
| Tkinter app you own, and you want GUI acceptance tests that query by name and role rather than by pixel | **tk-uia**, then any UIA-based tool. Making it testable and making it accessible are the same act. |
| Tk **9.1 or later** | **Nothing. Use Tk's own.** TIP 733 puts MSAA in Tk itself, with the same role mapping. `tk_uia.enable()` detects it, stands down and reports `NATIVE`. |
| A Tk app you **cannot modify** | **Not this.** Annotation is in-process only. There is a narrow cross-process rescue, described [below](#the-app-you-cannot-modify), but it sets names only, and misusing it corrupts apps that annotate themselves properly. |
| macOS or Linux | **Not this.** MSAA is a Windows API. `enable()` returns `UNSUPPORTED` and does nothing, so cross-platform code can call it unconditionally. Tk's Linux accessibility is an ATK problem and a different project. |
| You need the assistive technology or test tool to *press* the button | **tk-uia.** Under `enable()` the widget answers UIA itself and `InvokePattern` genuinely presses; see [Activation](#activation-what-presses-and-what-only-advertises) for the working set and the two rules that keep it honest. |
| PyQt, wxPython, WinForms, WPF | **Nothing.** They are accessible already. |

## What one call gives you

`enable()` names every widget that carries its own words, gives every widget
the right control type, keeps both in step with whatever `textvariable` the
widget told Tk it shows, and makes the widget answer UI Automation for itself:
names, values and enabled state are pulled live at the moment a client asks,
and the patterns act. An entry filled by `insert()` rather than driven by a
variable still reads back correctly to a UIA client, because the answer comes
from the widget, not from a copy.

The MSAA view that legacy clients read is the annotation layer, and it is
push-model: there, a widget that never said where it keeps its value reads
`''` until `bind_value_variable` says so, and that is a confidently wrong
answer where bare Tk gave no answer at all.

Here is what a UI Automation client reads before and after annotation alone
(`annotate_only()`, which is also the MSAA view under `enable()`), measured
from a **separate process**, against the fixture app in this repo and
`probes/what_enable_alone_gives_you.py`:

| Widget | Bare Tk 8.6 | After `annotate_only()` | With one more line |
|---|---|---|---|
| `tk.Button(text="New Task")` | `ButtonControl`, `Name=''` | `ButtonControl`, **`Name='New Task'`** | |
| `tk.Label(text="Task list")` | **`ImageControl`**, `Name=''` | **`TextControl`**, **`Name='Task list'`** | |
| `tk.Checkbutton(text="Done")` | `ButtonControl`, `Name=''` | **`CheckBoxControl`**, **`Name='Done'`**, **`ToggleState`** correct and live | |
| `tk.Entry(textvariable=var)` (showing `buy milk`) | `PaneControl`, `Name=''`, no ValuePattern | **`EditControl`**, ValuePattern **`'buy milk'`**, and it **follows the variable** | `label_for(caption, e)` → `Name='Title'` |
| `tk.Entry` driven by no variable | `PaneControl`, `Name=''`, no ValuePattern | **`EditControl`**, `Name=''`, ValuePattern **`''`** | `label_for(caption, e)`; `bind_value_variable(e, var)` → ValuePattern `'buy milk'` |
| `tk.Label(textvariable=status)` | **`ImageControl`**, `Name=''` | **`TextControl`**, **`Name`** = what the variable says, kept in step with it | |
| `tk.Canvas` | `PaneControl`, `Name=''` | **`ImageControl`**, `Name=''`. What it *shows* is paint. | `set_acc_name(c, "Sparkline")` |
| A widget of **your own class** | `PaneControl`, `Name=''` | unchanged, the control group | `enable(root, roles={"SparklineChart": Role.GRAPHIC})` |

Read the two Entry rows carefully. An entry keeps neither its label nor its
contents on the widget. The label is a separate `tk.Label`, and nothing in Tk
records the relationship, so `label_for(label, entry)` is the one line that says
it. The contents live in a Tk variable. Where the entry was built with
`textvariable=`, it *told Tk* which variable, so `enable()` reads that name off
the widget and follows it: the ValuePattern is right from the first moment and
stays right. Where it was not, that pattern reads `''` until an application says
otherwise. That is the one place where annotating alone leaves a client a
confident wrong answer rather than no answer.

## The API

Widgets with a `-text` option are named from it automatically. A widget driven
by a `textvariable` is followed. Everything else takes one line.

| Call | What it does |
|---|---|
| `enable(root, roles=None)` | Annotate this application, make its widgets answer UIA themselves, and **return** which of `PROVIDED` / `ANNOTATED` / `NATIVE` / `UNSUPPORTED` happened. Follows every `textvariable` a widget declares. |
| `annotate_only(root, roles=None)` | Annotate through the MSAA proxy without installing native providers, reporting `ANNOTATED`. |
| `leave_to_the_proxy(widget)` | Take one widget's native provider back off, keeping its annotations. |
| `set_acc_name(widget, name)` | The name a screen reader announces. Needed for anything with no `-text` and no `textvariable`. |
| `label_for(label, widget)` | Say that this label is that widget's caption, Tk's `<label for=…>`. The widget takes the label's words, without the trailing colon, and follows them if the label shows a variable. |
| `infer_names_from_layout(root)` | The retrofit: apply the row-and-caption convention your form already follows, to every row at once, and report what it named. Asked for explicitly. [See below](#the-caption-an-entry-has-and-tk-does-not-record). |
| `set_acc_value(widget, value)` | What a client reads out of an edit control. |
| `bind_text_variable(widget, variable)` | The manual override. Keep the name in step with a `StringVar` the widget does not declare, or with a different one than it does. |
| `bind_value_variable(widget, variable)` | The same override for the value, where an entry holds its contents somewhere this package cannot see. |
| `set_acc_role(widget, Role.…)` | Override the inferred role. |
| `set_acc_description` / `set_acc_help` / `set_acc_action` / `set_acc_state` | The rest of the MSAA properties. |
| `set_automation_id(widget, number)` | An explicit, stable id for a test suite to pin to. |
| `add_acc_object(widget)` | Annotate one widget by hand, re-reading its `-text`. This is how a name is un-staled after `config(text=…)`. |
| `forget(widget)` | Take every annotation back off a widget, and stop following any variable bound to it. |
| `describe(root)` | Say what this application has told Windows about its widgets, and name every widget it did not. |
| `check_screenreader()` | Whether Windows believes something is reading the screen aloud. |

`enable()` returns its strategy rather than logging it, because "provided" and
"the version gate mis-fired and this did nothing at all" are otherwise the same
silence. The fixture apps in this repo assert the strategy they expect and
refuse to start otherwise; a suite of your own should do the same, matching on
`strategy.annotates` if it only cares that annotations were written.

Names are inferred, never invented. A widget with no `-text` gets its **role**
set and no name at all. A listbox announced as `.!listbox` is worse than one
announced as an unnamed list, because it looks like it worked.

## The caption an entry has, and Tk does not record

`enable()` names a widget from its own words. An entry has none. In Tk its
caption is a **sibling label**, and nothing in the toolkit records which widget
that label speaks for, so no library can read the relationship back. This is the
largest gap left in a real window: in a typical form, most entries are nameless
and every one of them is captioned by the label beside it.

```python
caption = tk.Label(row, text="Host:")
entry = tk.Entry(row)
tk_uia.label_for(caption, entry)      # the entry is announced as 'Host'
```

`label_for` is the Tk answer to Qt's `QLabel.setBuddy` and HTML's
`<label for=…>`. The trailing colon comes off, because every caption in a form
has one and none of them is part of a control's name. Where the label declares a
`-textvariable`, the name follows it from then on. Where it does not, the words
are read once and go stale on the next `config(text=…)`, as every other caption
here does. Call it again to re-read them. A label showing nothing at all raises
`AnnotationRefused` rather than naming the entry `''`.

```python
for named in tk_uia.infer_names_from_layout(root):
    print(named.path, "->", named.name)
```

`infer_names_from_layout` is the retrofit for a window that already has fifty of
those rows. It walks the tree and applies the convention the layout is already
following. A **row** is a frame, or a window, since status bars are packed
straight onto toplevels. Its **subject** is the first label in it that is not
showing a variable, or failing that the button that captions it. Every **entry**
in the row is named after that subject.

A frame laid out with `grid` holds several rows, and the inference reads it
that way: children group by the row number Tk records in `grid_info()`, and
each grid row is read across its columns, so the leftmost caption speaks for
its own row however the widgets were created. A Server/Port/Username form
gridded inside one frame names each entry after its own caption. The return
value is still the audit: read what it chose before trusting it. Every **button** whose caption says
nothing on its own (`Browse...`, `Reset to Default`, `?`) is qualified with it,
as `Browse... for Export Folder`. Two buttons called "Browse..." in one window
are indistinguishable to a screen reader user choosing between them and to a
locator trying to pick one, and a busy settings dialog holds more than two.
Applying this took a real one from most of its controls addressable to **all
of them**.

Two of those rules are refusals. A label driven by a variable is showing what
the row *holds* rather than saying what it is, so it is never a subject.
Measured: taking one produced a button announced as `Reset to Default for
C:\Example\draft.txt`, a name that changes whenever the value does. And a name
your application chose is never replaced, whether you said it before this call
or after it.

**Why this is not in `enable()`.** Everything else this package writes is read
off the widget being annotated: its class, its `-text`, the variable it
declared. This is read off the widgets *around* it, and a layout is not a
statement. Two widgets are beside each other because somebody packed them that
way. That makes it a guess, and the library never guesses on its own. Asked for
by name it is something else: a convention you have recognised in your own
window and chosen to apply. What comes back is every widget it named and what it
called it, so the whole of the guess is readable before you ship it.
`describe(root)` is still the full picture.

## How it works

Windows has two accessibility APIs, and the newer one is built on top of the
older one. UI Automation serves any plain HWND through a built-in **MSAA
proxy**, which is why Tk shows up in the tree at all, unnamed. MSAA in turn lets
any process **annotate** the accessible properties of its own windows, through
the `IAccPropServices` COM interface in `oleacc.dll`. UI Automation reads those
annotations back out through an **Annotation Proxy** that takes priority over
the plain one.

So `enable()`:

1. Asks the Tcl interpreter for `tk windowingsystem` and `info patchlevel`, and
   decides between annotating, standing down for a native Tk, and doing nothing
   off Windows.
2. Binds `<Map>` and `<Destroy>` on the `all` bindtag with `add="+"`, so every
   widget Tk maps from then on is annotated as it appears, and every widget Tk
   destroys has its annotations cleared. `add="+"` matters: anything else
   silently replaces whatever Tk and your application already had bound.
3. Sweeps everything already on screen, because `<Map>` fires once, on the way
   up, and will not fire again for a window that was already showing.
4. For each widget, looks `winfo_class()` up in `ROLE_FOR_TK_CLASS` and writes
   `PROPID_ACC_ROLE`, plus `PROPID_ACC_NAME` from `-text` when there is one.
5. Reads the widget's `-textvariable`, and where it names one, keeps the
   annotation in step with that variable through a Tcl `write` trace. That goes
   into `PROPID_ACC_VALUE` for the controls a client asks the contents of, and
   into `PROPID_ACC_NAME` for the rest.

The roles come from `oleacc.h` and deliberately mirror the mapping Tk 9.1 uses,
so migrating later is close to deletion. The `41`/`42` split is load-bearing:
`ROLE_SYSTEM_STATICTEXT` (41) becomes a `TextControl`, and `ROLE_SYSTEM_TEXT`
(42) becomes an `EditControl` **and gains a ValuePattern that did not exist
before**. Annotating a role does more than put a label on an object. It changes
which patterns the bridge offers for it at all.

Two details in `_accprop.py` return `S_OK` and do nothing when they are wrong,
so neither is guessed at. Every `PROPID_ACC_*` GUID is transcribed from
`oleacc.h` rather than recalled (`PROPID_ACC_HELP` is *not* the value intuition
suggests). And `MSAAPROPID` is a `typedef GUID`, so `idProp` is passed **by
value**. Passing a pointer compiles, runs, returns `S_OK` and annotates nothing.

### In-process only

`IAccPropServices` annotates **the calling process's own windows**. Reaching for
another process's HWND does not raise. It silently does nothing, and it can
**corrupt an annotation that process made for itself**. There is no supported
way to annotate somebody else's Tk app, and attempting it can make a
well-behaved one worse.

`enable()` also records the thread it ran on and refuses calls from any other,
raising `AnnotationRefused` rather than corrupting anything. Tk and the COM
apartment both belong to the thread that entered them. Marshal back with
`root.after(0, ...)`.

### `ttk` is strictly worse than classic `tk`

Counter-intuitive, and measured across all 15 themed widget types: **every `ttk`
widget is an anonymous `PaneControl`**, and `ttk.Button` has **no InvokePattern
at all**, where classic `tk.Button` at least arrives as a `ButtonControl`. The
modern-looking toolkit is the less accessible one.

`ROLE_FOR_TK_CLASS` covers both families (`Button` and `TButton`, `Entry` and
`TEntry`, and so on), so `enable()` fixes ttk as well. But if you are choosing:
choose classic `tk`. Annotation raises ttk to the same tree that classic Tk
gives you, and no higher.

The table covers **every widget class both toolkits ship**. It is surveyed end
to end in
[COVERAGE.md](https://github.com/HuzPro/tk-uia/blob/main/COVERAGE.md), which is
regenerated by `probes/coverage_matrix.py` rather than written. Bare ttk gives a
usable control type to **0 of 20** widgets and classic tk to 5 of 18. After
`enable()` that is 20 of 20 and 17 of 18, the one holdout being a `Toplevel`,
which `wm title` already names. What `enable()` cannot do is *name* most of
them. That half is yours, and the same document measures it.

## Activation: what presses, and what only advertises

Under `enable()`, widgets answer UI Automation for themselves, and their
patterns genuinely act. Measured against a real click counter, from another
process, with no synthetic input anywhere:

```python
import uiautomation as auto

window = auto.WindowControl(searchDepth=1, Name="Tasks")
button = auto.ButtonControl(searchFromControl=window, Name="New Task")
button.GetInvokePattern().Invoke()
```

The form's counter reads `presses 1` afterwards. The same holds for the rest
of the working set: `ValuePattern.SetValue` types into an entry, spinbox,
editable combobox or `Text`; `TogglePattern.Toggle` flips a checkbutton;
`SelectionItemPattern.Select` selects a radiobutton or switches a notebook
tab; `RangeValuePattern.SetValue` moves a scale, and a progressbar refuses the
write and says it is read-only. No foregrounding, no clicking, no synthesised
input: the window does not even need to be in front.

A readonly combobox is select-only, not read-only in UIA's sense: `SetValue`
takes exactly the values a user could pick from the dropdown, refuses anything
else, and fires the same `<<ComboboxSelected>>` a dropdown choice would.
Which Tk events a UIA write produces is worth knowing precisely: writing an
entry or a `Text` runs its variable traces and validators exactly as typing
does, a readonly-combobox write fires `<<ComboboxSelected>>`, and a write to
an *editable* combobox is typing, which fires no selection event -- the same
as a user typing over the field. Opening the dropdown itself (ExpandCollapse)
is not wired yet; the
[ROADMAP](https://github.com/HuzPro/tk-uia/blob/main/ROADMAP.md) names the
candidate wirings.

Two rules keep that honest:

- **Actions answer first and run after.** Invoke, Toggle and Select post the
  Tk command to the event loop and return, so a command that opens a modal
  dialog cannot pin the callback that carried it and stall every later
  question a client asks. `SetValue` is the deliberate exception: it writes
  synchronously, so a read straight back sees the new text.
- **A pattern that would do nothing is not offered.** A button whose
  `-command` is empty answers no InvokePattern at all, rather than one that
  returns cleanly and presses nothing.

### The proxy's patterns, and the widgets left to it

The MSAA proxy behind an *annotation-only* widget (`annotate_only()`, or
`leave_to_the_proxy(widget)`) still advertises an `InvokePattern` and a
`DefaultAction` of `"Press"`, and **both lie**: the proxy synthesises Invoke
from a posted `BM_CLICK`, every Tk button is owner-drawn, and the message goes
into the void. There is a spec for this
(`test_an_annotated_button_still_cannot_be_pressed_through_its_invoke_pattern`),
which watches a counter stay at `presses 0` across the call and move to
`presses 1` when the application presses its own button. If Tk or Windows ever
changes the proxy's behaviour, that spec goes red and this section gets
rewritten.

A client driving an annotation-only widget must click its
`BoundingRectangle`, with the window foregrounded first, and synthesised input
is subject to Windows' User Interface Privilege Isolation.
[pytest-uia](https://github.com/HuzPro/pytest-uia) does the foregrounding, the
retrying and the refusal-reporting when clicking really is needed.

## The two views, and which write reaches which

Under `enable()` every widget has two faces. UI Automation clients read the
native provider: name, control type, `IsEnabled`, `HelpText` (30013) and
`FullDescription` (30159) are pulled live, with what the application *chose*
(`set_acc_name`, `set_acc_role`, `set_acc_help`, `set_acc_description`,
`label_for`, the `bind_*` calls) outranking what the widget shows, and what it
shows outranking any echo of map time. MSAA clients read the annotated proxy,
untouched; measured with a raw `AccessibleObjectFromWindow` read beside a live
provider, every annotated property survives.

Two writes are MSAA-view only on a provided widget: `set_acc_action` (the
working Invoke is what UIA clients get) and `set_acc_state` (live `IsEnabled`
is). An `ILegacyIAccessibleProvider` to carry them across is on the
[ROADMAP](https://github.com/HuzPro/tk-uia/blob/main/ROADMAP.md).

`annotate_only(root)` installs the annotation layer and nothing else: the
escape hatch if the provider layer ever misbehaves in your application, one
line, no version pin. `leave_to_the_proxy(widget)` is
the same choice for one widget. On a Tcl built without thread support,
providers stand down on their own, `enable()` reports `ANNOTATED`, and
`describe()` prints the reason.

Pattern callbacks arrive on a background thread that UI Automation owns; the
readers marshal into Tk through its own cross-thread machinery, and actions
are posted to the event loop, so no application code is ever entered from a
foreign thread mid-callback. Two costs worth knowing: a `Text` widget's value
is read in full on every question, which is paid per ask on a large buffer,
and a `TProgressbar` in `indeterminate` mode reports a `-value` that means
nothing, because Tk animates it rather than measuring anything.

## The app you cannot modify

Because annotation is in-process, a Tk application whose source you cannot touch
cannot be annotated. There is one narrow rescue:

```python
ctypes.windll.user32.SetWindowTextW(ctypes.c_void_p(hwnd), "New Task")
```

`SetWindowTextW` works **cross-process**, populates UIA `Name` on every Tk
widget, and survives `config(text=…)`, resize and iconify. It is names only.
It does not change ControlType, so a label stays an `ImageControl` and an
entry stays a pane with no ValuePattern.

Two warnings, and they are not decorative. **Never point this at a process that
annotates itself.** MSAA annotation overrides the window text, so at best it
does nothing, and mixing the two mechanisms across processes is how a working
app ends up worse than it started. And **it stops working at Tk 9.1**: once Tk
answers `WM_GETOBJECT` itself, the oleacc proxy that was reading the window text
is out of the picture entirely.

## Caveats worth knowing

### A plain `config(text=…)`: read live by UIA, stale for MSAA, silent to both

A provided widget's name is pulled from its `-text` at the moment a UIA client
asks, so a plain `config(text=...)` is never *wrong* there. It is, however,
**silent**: no ledger write means no property-changed event, so a client that
re-asks sees the new words and a subscriber hears nothing. Drive the widget
from a `StringVar` if the change should announce itself.

The MSAA view stays push-model, and there the staleness is real. Measured: a
label annotated as `'Task list'` that later does
`label.config(text="in progress")` goes on being read as **`'Task list'`** by
an MSAA client. Call **`add_acc_object(widget)`** after the `config` and the
name is re-read immediately, or drive the widget from a `StringVar`, which is
the durable answer for every view at once.

### A declared `textvariable` is followed automatically

That is the durable answer to staleness. `tk.Label(textvariable=status)` already
told Tk which variable it shows, so `enable()` reads that name off the widget
and keeps the annotation in step with it. No `bind_text_variable` call, and no
way for the name to drift from what is on screen.

The widget's **role** decides which property the variable drives. In an `Entry`,
a `Combobox` or a `Spinbox`, the three the bridge hands a ValuePattern to, it is
the **value**. Everywhere else the widget shows the variable *instead of* a
caption, so it is the **name**. Sixteen widget classes across both toolkits
carry the option. `tk.Text` carries none. A `Listbox`'s `-listvariable` and a
`Scale`'s `-variable` are deliberately not this: one's rows are served to
clients as elements of their own and need no mirror, and the other's number
is already pulled live through its RangeValue pattern.

**Your word always wins, and permanently.** `set_acc_name`, `set_acc_value`,
`label_for`, `bind_text_variable` and `bind_value_variable` each *release* the
automatic binding for that property rather than merely outranking it. Otherwise
the next write would take back the name you had just chosen, from inside a Tcl
callback with no call of yours in the traceback. Re-pointing a widget at another
variable is followed too: `config(textvariable=other)` then
`add_acc_object(widget)`, and the old one is let go of.

One implementation note, because it is a trap worth naming. Nothing here builds
a `tkinter.Variable` around your variable. `Variable.__del__` *unsets* the Tcl
variable it names, so a wrapper would destroy the application's own variable the
moment it was garbage-collected. That is measured, and silent. The binding is
made with raw Tcl `trace add variable` calls instead, and released the same way.

### Two controls with the same name are two controls nobody can choose between

Nothing here refuses a duplicate, because a `Name` is not an identifier. Two
`Browse...` buttons in one dialog are annotated exactly as asked, and are then
indistinguishable: a screen-reader user hears the same announcement for controls
that do different things, and a locator asking for "the Browse... button" gets
whichever one the tree hands back first.

A form with two `Browse...` and two `Reset to Default` buttons has four
controls in that state, every one correctly typed and correctly named.
The fix is to qualify the caption, with
`set_acc_name(button, "Browse... for Export Folder")` or
`infer_names_from_layout(root)`, which does that for a whole window.
`describe(root)` reports whatever is left as `NAME_NOT_UNIQUE`, counted **per
window**, since a dialog's `Confirm` and the main window's `Confirm` are two
answers to two different questions.

### Disabled state: live for UIA clients, a write for MSAA ones

A provided widget answers `IsEnabled` from its own `-state` at the moment a
client asks, so disabling and re-enabling is conveyed with no call to this
package. The MSAA view is still push-model: there, a
`tk.Button(state=DISABLED)` reads back usable until
`set_acc_state(widget, 0x1)` (`STATE_SYSTEM_UNAVAILABLE`) says otherwise, and
that is a write, not a subscription. A `bind_state_variable` sibling is on the
[ROADMAP](https://github.com/HuzPro/tk-uia/blob/main/ROADMAP.md).

**Checked state is the exception, and it works.** An annotated `Checkbutton` is
a `CheckBoxControl` whose `ToggleState` is correct *and follows its variable*
with no call to this package at all. Measured: `1`, then `0` after the
application set the variable to 0. That comes from the MSAA proxy, not from
here.

### Rows, items and tabs are all reachable

A `Listbox`'s rows and a `Treeview`'s items are elements of their own, served
by the container's provider with no window handle behind any of them: named,
typed as list or tree items, and nested under their branches. A client
selects a row through SelectionItem, and the application hears the same
`<<ListboxSelect>>` or `<<TreeviewSelect>>` a user's choice would have fired;
ScrollItem brings an offscreen row into view; ExpandCollapse opens a branch.
Every answer is pulled at the moment a client asks, so inserting, deleting or
renaming needs no call here. Where `selectmode` takes more than one,
`AddToSelection` and `RemoveFromSelection` genuinely join and leave; on a
single-select container they are refused. A selection change is raised as
the UIA event a client expects (`ElementSelected`, or
`ElementAddedToSelection`/`ElementRemovedFromSelection` on a wider
selection), and an unchanged selection is never re-announced. The
announcement rides the widget's own `<<ListboxSelect>>` or
`<<TreeviewSelect>>`: a user's gesture, a client's pattern call, and any
treeview change fire it; a listbox selection the application sets without
generating that event announces nothing, because Tk itself says nothing.
Under
`annotate_only()` none of this is served, and `describe()` reports the
container `ITEMS_NOT_IN_THE_TREE`.

**A `ttk.Notebook`'s tabs work differently.** Each one is given a real child
window of its own, positioned over the tab and annotated `PAGE_TAB`,
so a client sees a `TabControl` with named `TabItemControl`s under it. A click
at a tab's centre selects it, because that window is `WS_EX_TRANSPARENT` and
passes the click straight through to Tk. Without this a test could read
whichever page was open and could never change which one that was. The window
is owner-drawn by a parent that ignores the message, so it paints nothing and
the strip looks exactly as it did.

Tk fires `<<NotebookTabChanged>>` when the *selection* moves and at no other
time, so a tab **added** beside the open one, or **renamed** in place, needs
`add_acc_object(notebook)`. That is the same escape hatch a `config(text=...)`
needs, for the same reason. Selecting a tab, and removing the open one, are
noticed on their own.

### A widget Tk never maps is never annotated

An unshown notebook tab, a window built and withdrawn: `<Map>` never fires, so
nothing happens until it does. This is inherent to the event, and shared with Tk
9.1's own implementation.

### Menus are already accessible, without this package

Tk builds menubars and popup menus out of native Windows menus. Measured
against IDLE and Thonny: the bare window shows a `MenuBarControl` with named
`MenuItemControl`s before `enable()` has run. A `Menu` widget itself is never
mapped and never annotated, and `describe()` files it under "left alone on
purpose" rather than as a gap, because there is nothing to fix.

### Verified against real applications

Three applications that have never imported tk-uia, launched under a generic
injection wrapper and read back from a separate process. Bare, none of them
offered a UIA client a single named widget of their own.

| Application | own widgets named, bare | after `enable()` |
|---|---|---|
| IDLE Settings dialog | 0 | 10 |
| ttkbootstrap widget demo | 0 | 48, plus 3 notebook tabs |
| Thonny IDE | 0 | 15 |

No crash, no hang, and no control rectangle moved, measured per pixel. The
ttkbootstrap run also matched `describe()`'s claims against the external dump
control for control.

### The rest

- **`enable()` is idempotent, and one call covers the whole application.** A
  second call reports what the first did and installs nothing further. The
  bindings go on the `all` bindtag, so every window the application opens is
  already covered.
- **A window cannot be annotated by hand.** `set_acc_name(root, …)` raises
  `AnnotationRefused`. `winfo_id()` on a toplevel answers with the container
  child Tk puts every widget under, so the name would land on an inner pane and
  leave the window itself unnamed. Use `root.title(…)`, which is where a
  window's accessible name comes from anyway.
- **Toplevels are deliberately excluded.** `wm title` already gives a window a
  correct accessible `Name`, and overriding it breaks resolving a window by its
  title, which is where every other query starts.
- **AutomationIds are explicit-only.** `enable()` never assigns one.
  `set_automation_id` writes `GWLP_ID`, the control id Win32 puts in
  `WM_COMMAND.wParam` and `WM_DRAWITEM.idCtl`, and Tk's owner-draw path receives
  `WM_DRAWITEM`. A non-zero existing id is never overwritten; the call raises
  instead. Auto-assigning from a widget path would also make every repack a
  breaking change for whoever locates by it.
- **Windows recycles window handles.** A stale annotation on a recycled handle
  puts a dead widget's name on an unrelated control, and looks exactly like a
  flaky locator. `<Destroy>` clears through the handle cached at map time, since
  `winfo_id()` may already be raising by then.
- **Rewriting the same property is skipped.** `<Map>` fires on every unhide, tab
  change and geometry shuffle. Without a ledger the cost of annotating a window
  would be paid again on every repaint, forever, for no change to what a client
  reads.

## What your own application tells Windows

Every caveat above is general. `describe(root)` is those caveats applied to
*your* window, naming the widgets by their Tk paths.

```python
tk_uia.enable(root)
...
print(tk_uia.describe(root))     # the report
tk_uia.describe(root).widgets    # the same thing, as data
```

It walks the live widget tree and reads tk-uia's own annotation ledger. It does
**not** touch UI Automation, does not import `uiautomation`, and reads nothing
back from Windows. Runtime dependencies stay at zero, which is what lets you
leave this call in a production application, after `enable()`.

That "after" is a requirement and not a nicety: the ledger is the thing
`enable()` installs, so `describe(root)` on an application that never called it
raises `AnnotationRefused`. There would be no honest strategy to head the report
with, and a page of blank rows is exactly what an author reads as a clean bill
of health.

Run `python probes/what_your_app_tells_windows.py` for the whole thing. Abridged
below, against a deliberately mixed window: classic `tk` and `ttk`, a canvas, a
listbox, a notebook, a frame that is never packed, a second toplevel.

```
tk-uia 0.8.1 -- what this application has told Windows it is showing
enable() reported PROVIDED. 18 widgets under .: 13 written to, 5 not.
3 of them answer UIA themselves with working patterns; the rest are typed and named through the proxy.

WIDGET              CLASS      ROLE                NAME         VALUE               ID
------------------  ---------  ------------------  -----------  ------------------  ----
.                   Tk         -                   -            -                   -
.!label             Label      STATIC_TEXT (41)    'Task list'  -                   -
.!button            Button     PUSH_BUTTON (43)    'New Task'   -                   4207
    also written: DESCRIPTION='creates a task and clears the form'
.!entry             Entry      TEXT (42)           -            -                   -
    answers UIA itself, with working: Value
.!entry2            Entry      TEXT (42)           'Title'      'Write the report'  -
    answers UIA itself, with working: Value
    kept in step with a variable: value
.!label2            Label      STATIC_TEXT (41)    'ready'      -                   -
    kept in step with a variable: name
.!canvas            Canvas     GRAPHIC (40)        -            -                   -
.!listbox           Listbox    LIST (33)           -            -                   -
    its rows answer UIA themselves
...
.!notebook          TNotebook  PAGE_TAB_LIST (60)  -            -                   -
    tabs a client can reach: Open, Done
...

WHAT A CLIENT WILL NOT GET, AND WHY

  NEVER_MAPPED  (3)
    nothing was written: Tk has never mapped it, so <Map> never fired. A
    withdrawn window, an unshown notebook tab, or a widget the geometry
    manager could not fit.
      .!notebook.!frame2  (TFrame)
      .!frame  (Frame)
      .!frame.!label  (Label)

  NAME_MAY_BE_STALE  (1)
    the name written here is not what the widget's -text says now. A plain
    config(text=...) does not re-announce; call add_acc_object(widget), or
    drive it from a variable and bind_text_variable it.
      .!label3  (Label)   -text now says 'in progress'

  NAME_NOT_UNIQUE  (2)
    shares its role and its accessible name with another widget in the
    same window, so a client asking for it reaches one of them at random
    and a screen reader announces both of them the same way. Qualify the
    caption -- 'Browse... for Export Folder' -- with set_acc_name, or let
    infer_names_from_layout(root) qualify the generic ones for a whole
    window at once.
      .!label  (Label)
      .!label3  (Label)

  CANNOT_BE_PRESSED  (2)
    a press through the tree does nothing here. Whatever the MSAA proxy
    offers for it (a DefaultAction, and on a real button class an Invoke)
    is a synthesised BM_CLICK an owner-drawn Tk widget ignores. A wired
    class with a -command answers UIA itself and genuinely presses; a
    button with no command has nothing to run, and a role assigned by hand
    brings no working pattern yet, so a client must click this one.
      .!button  (Button)
      .!button2  (TButton)
...

LEFT ALONE ON PURPOSE

  NAMED_BY_ITS_TITLE  (2)
    a window, and `wm title` already gives it a correct accessible name.
    ...

Everything above is what tk-uia believes it wrote. It is not evidence that
a client can read it: IAccPropServices accepts a write to a window handle
nobody owns, answers S_OK, and changes nothing. Reading the same window
back from another process is the only thing that proves the bridge carried
it.
```

**`NEVER_MAPPED` is the line to read first, and it was the surprise.** `<Map>`
fires when Tk puts a widget on the screen and at no other time, so anything the
geometry manager never placed is invisible to accessibility, with no exception,
no warning and nothing in any log. Three widgets in that probe are in that
state: a frame that was never packed, its child, and the notebook tab nobody has
opened. The fourth way in is the one worth fearing, because it is the one nobody
writes on purpose. That window sets a fixed `geometry()`, and a Tk packer that
runs out of room silently drops whatever will not fit. There is no other way to
find out.

Each reason is one of the caveats above, and the catalogue is closed by that
rule: a `Gap` member has to correspond to a caveat this guide documents. The
member *names* (`NO_VALUE`, `NEVER_MAPPED`, …) are stable. They are what the
recipe below matches on.

**A report that showed only successes would be worse than none.** On a machine
where `enable()` returned `NATIVE` or `UNSUPPORTED`, nothing is annotated at
all, and a report of what went right would render as a blank page an author
could read as a clean bill of health. So the strategy is the first line, before
a single row, and every widget is listed as unwritten.

**Nothing here is verification, and the report says so itself.** It reports what
tk-uia *believes* it wrote. `IAccPropServices` accepts a write to a window
handle nobody owns, answers `S_OK`, and changes nothing, so "we wrote it" and "a
client can read it" are different claims, and only the first is in this report.
`check_screenreader()` answers a different question again ("is anything even
listening?") and is deliberately not folded in.

### The same report, as data

`describe(root).widgets` carries everything the text above prints, so nothing
has to be parsed back out of it.

| `WidgetDescription` | |
|---|---|
| `path` | the Tk path, `.!frame.!entry`. Never truncated, because finding the widget in your own source is the point |
| `tk_class` | what `winfo_class()` answers: `Entry`, `TEntry` |
| `role` | the `Role` written, or `None` where nothing was written at all |
| `name` | the accessible name written, or `None` |
| `value` | the accessible value written, or `None` |
| `automation_id` | the id `set_automation_id` wrote, or `None` |
| `shows_now` | what the widget's `-text` says at the moment of the walk, or `None` where it has no such option. The other half of `NAME_MAY_BE_STALE` |
| `kept_in_step` | which properties a variable is following, so they cannot go stale |
| `also_written` | description, help, action and state: whatever the table has no column for |
| `gaps` | the `Gap` members for this widget, which is the whole of what is wrong with it |
| `tabs` | a notebook's tab names, which are not widgets and appear nowhere else in the report |
| `is_window` | whether this is a toplevel, decided structurally rather than by class name |
| `patterns` | the `Pattern` members the widget answers for itself under `PROVIDED` |
| `answers_rows` | whether the widget's provider serves its rows or items directly |

| `Description` | |
|---|---|
| `strategy` | what `enable()` reported: `PROVIDED`, `ANNOTATED`, `NATIVE` or `UNSUPPORTED` |
| `root` | the path the walk started from |
| `widgets` | one `WidgetDescription` each, in walk order, the root first |
| `orphans` | paths annotated and not found under this root: either this is not the application's real root, or a widget went away by a route that never reached `forget()` |
| `provider_trouble` | bounded record of any exceptions swallowed by window procedures or COM callbacks |
| `providers_stood_down_because` | why native providers stood down (such as an unthreaded Tcl), or `None` |

**Gating on it in CI.** Collect the gaps outside a set you have accepted, and
assert the list is empty. The member names are stable, so accept them by name:
a new kind of gap then fails the build rather than moving a number nobody reads.

```python
from tk_uia import Gap

ACCEPTED = {Gap.NAMED_BY_ITS_TITLE, Gap.MENUS_ARE_NATIVE}


def test_this_window_leaves_a_client_nothing_it_cannot_read():
    root = build_your_window()
    tk_uia.enable(root)
    root.update()                      # <Map> is what annotates

    unaccepted = [
        (widget.path, gap.name)
        for widget in tk_uia.describe(root).widgets
        for gap in widget.gaps
        if gap not in ACCEPTED
    ]
    assert unaccepted == []
```

Run against
[COOKBOOK.md](https://github.com/HuzPro/tk-uia/blob/main/COOKBOOK.md)'s form as
that page leaves it, `unaccepted` is exactly the work that page has left to do:

```
[('.!frame.!button', 'NAME_NOT_UNIQUE'),
 ('.!frame2.!button', 'NAME_NOT_UNIQUE')]
```

With `infer_names_from_layout(root)`, the same gate reports `[]`. The two
accepted members are the ones with nothing to fix: a window is named by its
title, and a menu was accessible before this package was installed. Under
`annotate_only()`, or where a window includes command-less buttons, add
`Gap.CANNOT_BE_PRESSED` (and `Gap.NO_VALUE` for variable-less entries) as
appropriate.

### Closing the gap: compare it with what a client sees

Run `tk_uia.describe(root)` inside your application and a client-side dump from
outside it, either [pytest-uia](https://github.com/HuzPro/pytest-uia)'s or your
own `uiautomation` walk. Every widget the first says it named must appear in the
second with that name. Every widget the first reports as unwritten must appear
anonymous. Anything that disagrees is a write that returned `S_OK` and went
nowhere.

The script that does the comparison spans two repositories, so it stays a recipe
rather than becoming a feature in either. The most valuable half of it is
guarded here:
`tests/test_gui_description.py::test_every_name_the_description_says_it_wrote_is_a_name_a_client_in_another_process_can_read`
reads the description out of a live fixture app and checks every name it claims
against the real UI Automation tree.

## The forward path: this library is deliberately temporary

**TIP 733 is Final, and lands in Tk 9.1.** `win/tkWinAccessibility.c` is merged.
It is MSAA-based, uses the same role mapping this package does (Label →
StaticText), and auto-registers widgets on `<Map>` as `enable()` does. When you
have Tk 9.1, you should be using Tk's own.

The runway is long, which is why this exists:

| | |
|---|---|
| Tk 9.1 | beta today; stable expected around **September 2026** |
| CPython 3.13 / 3.14 | bundle **Tk 8.6.15**, none of it |
| CPython 3.15 | bundles **Tk 9.0.4**, still none of it |
| Earliest bundled accessible Tk | realistically **CPython 3.16** |

`enable()` already gates on this. It asks the interpreter for `info patchlevel`
(by digit runs, so the `9.1b1` betas parse), and for Tk ≥ 9.1 it confirms the
`tk accessible` ensemble really exists. It does that by handing `tk` a
subcommand it cannot have and reading the list of subcommands it complains back
with, so that no native accessibility command is ever *run*. Then it returns
`NATIVE` and binds nothing. A build with the feature compiled out still gets
annotated, because guessing `NATIVE` there would leave it mute.

The public surface deliberately mirrors TIP 733's vocabulary (`add_acc_object`,
`set_acc_role`, `set_acc_name`, `set_acc_value`, `set_acc_description`,
`set_acc_action`, `set_acc_help`, `set_acc_state`, `check_screenreader`) so that
migrating to Tk 9.1 is close to a rename. Wiring the native path, rather than
deferring to it, is a roadmap item blocked on Tk 9.1 being installable.

## Prior art, honestly

Nothing else does this on Windows.

- **pywinauto issue #84**, "support for Tkinter applications", has been open
  since **2015**.
- **`tka11y`** (2009) is Linux/ATK-only, and dead.
- **`tkaria11y`** (2025) drives text-to-speech directly from a Tk app. It never
  touches the accessibility tree, so a screen reader still announces nothing and
  no UIA client can see anything. Different problem, opposite direction.

That is the extent of the claim. This is a small library filling a gap that Tk
itself closes in 9.1.

## Measured

Windows 11, Python 3.13.1, **Tk 8.6.15**, read from a separate process through
`uiautomation`. Everything below either comes from a spec in `tests/` or is
reproducible by running `probes/what_enable_alone_gives_you.py`.

| | |
|---|---|
| Widget types probed bare | 30; `Name` and `AutomationId` empty on **all** of them |
| ttk widget types probed | 15; **all** anonymous `PaneControl`, and `ttk.Button` has no InvokePattern |
| Every widget class in both toolkits, surveyed three ways | [COVERAGE.md](https://github.com/HuzPro/tk-uia/blob/main/COVERAGE.md), regenerated by `probes/coverage_matrix.py` |
| Roles rejected because the bridge left them a `PaneControl` | `DIAGRAM`, `CLIENT`, `PANE`; every one accepted with `S_OK` and changed nothing |
| Annotation calls, all returning `S_OK` and all reading back cross-process | 11 |
| `FrameworkId` of an annotated Tk window | `'Win32'` |
| `ProviderDescription` | `Main:Nested [… Annotation(parent link):Microsoft: Annotation Proxy …; Main:Microsoft: MSAA Proxy …]` |
| `set_automation_id(w, 4207)` read back cross-process | `AutomationId == '4207'` |
| `InvokePattern.Invoke()` on an annotated Tk button | returns cleanly; press counter unchanged |
| `LegacyIAccessible.DoDefaultAction()` | returns cleanly; press counter unchanged |
| Hit-testing after annotation | `ElementFromPoint` identical before and after, 8/8 widgets |
| `tk.Entry(textvariable=…)` showing `buy milk`, after `enable()` alone | `EditControl`, `Name=''`, ValuePattern **`'buy milk'`**, and it follows the variable from then on |
| An entry driven by no variable, after `enable()` alone | ValuePattern **`''`**: nothing declared it, so nothing can follow it |
| Accessible name after `label.config(text="in progress")` | unchanged, still `'Task list'` |
| …and after `add_acc_object(label)` | `'in progress'` |
| `tk.Button(state=DISABLED)` after `enable()` | `IsEnabled` **`True`**, so the greyed button reads as usable |
| …and after `set_acc_state(button, 0x1)` | `IsEnabled` `False` |
| Annotated `Checkbutton` `ToggleState` | `1`, then `0` when the application set its variable to 0: correct, and live, with no call to this package |
| Write trace left on a `StringVar` after its bound widget is destroyed | **0** (`trace_info()` read inside the app) |
| `enable()` runtime dependencies | **0**, permanently |
| window-launching specs (marked gui or not), a real window each | ~50 s |

The `ProviderDescription` line is the useful one for anybody writing a UIA
client. A Tk window is served by the MSAA proxy but reports `FrameworkId`
`'Win32'`, where WinForms, also served by the MSAA proxy and also owner-drawn,
reports `'WinForm'`. That pair is how a test tool can tell a provider whose
`Invoke` works from one whose `Invoke` lies.

## Not yet verified: a real screen reader

Everything above is read back through UI Automation. That is the API a screen
reader consumes, which makes it the right boundary to have reached first. But
**"NVDA can read this tree" and "NVDA says the right thing at the right moment"
are different claims, and only the first is evidenced here.** Nothing in this
repository has been heard out loud.

**`describe(root)` does not move a single checkbox in this list.** It reports
what this library *believes* it wrote, which is strictly *less* verified than
the cross-process readback the gui specs already do. Comparing that belief
against what a client sees is a real and useful mechanism, and it is what
exposes an annotation that returned `S_OK` and went nowhere. It is still a
lesser thing than hearing a screen reader say the right words at the right
moment. Two gaps, both still open.

The gap matters because the failures it would catch are ones a tree assertion
cannot see: a name that is correct but announced at the wrong moment, a role
that reads correctly to a client and awkwardly to a listener, a control that is
announced twice, or focus that never moves at all. Closing it is the top item on
the [ROADMAP](https://github.com/HuzPro/tk-uia/blob/main/ROADMAP.md), and this
is what it involves:

- [ ] Install **NVDA** and a way to capture what it says: its own `nvda_speech`
      debug log, or the **NVDA Remote** add-on for reading speech off-machine.
- [ ] Confirm `check_screenreader()` reports `True` while NVDA is running. It is
      currently the one part of this library that talks about screen readers and
      has never met one.
- [ ] **Focus announcement:** tab to an annotated `tk.Button` and assert the
      speech contains its name *and* the word "button". That is the role
      reaching a listener, not just a client.
- [ ] **Entry announcement:** tab to an annotated `tk.Entry` and assert both its
      name and its current value are spoken. This is the case most likely to
      disappoint: a value written through `PROPID_ACC_VALUE` reads correctly to
      UIA, and whether NVDA announces it on focus is a separate question.
- [ ] **Live updates:** change a bound `StringVar` and assert the new text is
      announced without re-focusing, which is what `bind_text_variable` and
      `bind_value_variable` exist to make possible.
- [ ] **Nothing announced twice.** Annotation overlays properties on a window
      that oleacc is already proxying, and a duplicate announcement would be
      invisible to every assertion in this repo.
- [ ] **The control group:** run the same pass against a *bare* Tk window and
      capture what NVDA says without this library, so the before/after is
      evidence rather than assertion.
- [ ] **A second screen reader.** TIP 733 notes NVDA works best on Windows
      because it is MSAA-based, and that Narrator does not do as well. This
      library uses the same MSAA route, so that caveat probably applies here
      too. Worth confirming rather than repeating.
- [ ] Decide what, if any, of this can be automated. Screen-reader speech is
      timing-dependent and hard to assert on deterministically, so this may
      honestly belong as a recorded manual pass in the docs rather than as CI.

Until those are ticked, the honest claim this project makes is the narrow one:
**the accessibility tree tells the truth.** Whether a blind user has a good time
is a claim it has not yet earned.

## Development

```powershell
git clone https://github.com/HuzPro/tk-uia
cd tk-uia
py -m venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"        # or: pip install -e ".[dev]"

pytest -m "not gui" -q            # off Windows: instant, no windows. On
                                  # Windows it also runs the tree-only window
                                  # specs, which launch a real Tk app each.
pytest -m gui -q                  # the specs needing input or the foreground
pytest -q                         # everything

ruff check src tests probes
ruff format --check src tests probes
mypy src/tk_uia
```

The unit suite runs against a `RecordingStore` and a `FakeWidget`, with **no Tk,
no display, no Windows**, which is what lets it be the same suite on every
platform. The gui suite is the counterweight. `_accprop.py` is almost untested
by design, because a recording double would agree with a COM call that returned
`S_OK` and changed nothing, and that is the failure this package exists to
refuse. Its correctness comes from `tests/test_gui_annotations.py`, which
launches `tests/fixture_apps/annotated_app.py` into a process of its own and
reads it back with `uiautomation`. The one decision in it that *is* unit-tested
is what an application is told when a COM call refuses: which of the eleven
identical-looking annotation calls it was has to survive into the message, and
that is specifiable with no desktop and no live `oleacc`.

To run the platform-independence lane locally the way CI does, on a Python with
no `tkinter`, no `ctypes.windll` and no `uiautomation`:

```bash
wsl -- bash -lc 'cd /mnt/c/…/tk-uia && python3 -m venv .venv-linux \
  && ./.venv-linux/bin/pip install -e ".[dev]" && ./.venv-linux/bin/pytest -q'
```

On a distro whose `python3` ships without `ensurepip` there is nothing to
install. pytest is pure Python, so the Windows virtual environment's copy runs
there unchanged.

```bash
wsl -- bash -lc 'cd /mnt/c/…/tk-uia \
  && PYTHONPATH=src:.venv/Lib/site-packages python3 -m pytest -q'
```

Either way the gui specs are not collected at all. `collect_ignore_glob` in
`tests/conftest.py` drops `test_gui_*.py` off Windows, because a `skipif` marks
a test but cannot stop pytest importing the module carrying it. The two
Windows-only unit specs (`tests/test_com_diagnostics.py` and
`tests/test_out_parameters.py`) skip there instead, since they need Windows
`ctypes` machinery (`WINFUNCTYPE`, `SysAllocString`) but no desktop.

CI runs `ruff` and `mypy` on Ubuntu and `pytest -m "not gui"` on
{Ubuntu, Windows} x {3.10, 3.13, 3.14, 3.15}. The **Ubuntu lane is the meaningful one**: it
proves this package imports and runs where there is no Tk and no Windows, which
matters because it is installed at runtime inside somebody else's application.
The Windows lane also runs the tree-only window specs against real Tk fixture
apps; only the `gui`-marked specs, which need synthetic input or the
foreground, are local-only.

### Probes

`probes/` holds the scripts behind the numbers on this page, so that a reader
who doubts one can re-run it rather than take it on trust. They are not tests
and CI does not run them. They print measurements.

```powershell
python probes/what_enable_alone_gives_you.py
python probes/what_your_app_tells_windows.py
```

The first launches a window that calls `annotate_only(root)` and deliberately
says nothing else, then reads it back from this process. That is where the
empty ValuePattern, the stale name after `config(text=...)`, the disabled
button that reads as enabled, and the checkbox state that is right all along
come from for the annotation-only (MSAA) view.

The second builds the deliberately mixed window quoted under [What your own
application tells Windows](#what-your-own-application-tells-windows) and prints
its description, so that every line of that report can be re-run rather than
taken on trust. It reads nothing back and needs no client. It is the one probe
that costs nothing but a window.

### Layout

```
src/tk_uia/
├── __init__.py     # the public surface; imports neither tkinter nor ctypes.windll
├── roles.py        # MSAA role numbers, and ROLE_FOR_TK_CLASS
├── patterns.py     # UIA pattern ids shared between annotator, provider, and report
├── annotate.py     # annotation behaviour, over AccessibilityStore/TkWidget Protocols
├── provide.py      # native provider blueprints, ledger, and posting rules
├── describe.py     # what was written, what was not, and why (same Protocols)
├── layout.py       # the row-and-caption convention, applied only when asked for
├── tabs.py         # which handles a notebook's tabs need, where, and saying what
├── tkversion.py    # the Tk 9.1 capability and Tcl thread-support gate
├── _accprop.py     # IAccPropServices ctypes/COM adapter
├── _uiacore.py     # UIAutomationCore COM vtables, providers, rows, and events
├── _subclass.py    # SetWindowSubclass wrapper and never-raising window proc
├── _overlay.py     # the four Win32 calls a tab's borrowed window handle is made of
├── _tkwiring.py    # live Tk widget readers and pattern actions
├── _tkstrip.py     # where a real ttk.Notebook keeps its tabs, asked through Tcl
└── _tkvars.py      # an application's own variable, reached without destroying it
probes/             # the scripts behind the measurements above; not tests
```

Everything above the `_`-prefixed adapters talks to Protocols, which is why the
unit suite runs anywhere while keeping Win32, COM, and Tcl details isolated in
thin platform adapters.
