# Developer Guide

When looking at a non-trivial codebase for the first time, it's very difficult to understand
anything of it until you get the "Big Picture". This page is meant to, hopefully, make you get
dupeGuru's big picture.

## Branches and tags

The git repo has one main branch, `master`. It represents the latest "stable development commit",
that is, the latest commit that doesn't include in-progress features. This branch should always
be buildable, `tox` should always run without errors on it.

When a feature/bugfix has an atomicity of a single commit, it's alright to commit right into
`master`. However, if a feature/bugfix needs more than a commit, it should live in a separate
topic branch until it's ready.

Every release is tagged with the version number. For example, there's a `2.8.2` tag for the
v2.8.2 release.

## Architecture overview

dupeGuru does not follow strict Model/View/Controller boundaries. The important split is instead
between the toolkit-independent core in `dupeguru/core` and the Qt interface in `dupeguru/qt`.
The core owns scanning, matching, results, marking, deletion behavior, and view-independent GUI
state. Qt owns widgets, preferences, platform integration, and the actual windows.

The central core object is {class}`dupeguru.core.app.DupeGuru`. A duplicate scan is started with
{meth}`dupeguru.core.app.DupeGuru.start_scanning()`, directories are added through
{meth}`dupeguru.core.app.DupeGuru.add_directory()`, and result operations such as marking, copying,
moving, and deleting are driven through the same model object.

The Qt shell is the separate `DupeGuru` class in `dupeguru/qt/app.py`. It owns the core model as
`self.model`, copies user preferences into the model's `options`, and implements the view methods
the core expects, such as creating and showing the results window. Some core state is exposed
through small view-independent GUI objects under `dupeguru/core/gui/` and
`dupeguru/hscommon/gui/`; Qt classes bind to those objects rather than duplicating their state.

(jobs)=
(scan-flow)=

## Scan and job flow

Long-running operations must not block the Qt event loop. The core model therefore owns a
{class}`~dupeguru.hscommon.gui.progress_window.ProgressWindow`, which is also a
{class}`~dupeguru.hscommon.jobprogress.performer.ThreadedJobPerformer`. When the model calls
`_start_job()`, the job target is run in a worker thread and receives a
{class}`~dupeguru.hscommon.jobprogress.job.Job` object for progress and cancellation reporting.
The Qt progress window periodically calls `pulse()` from the main thread, updates its progress bar,
and invokes the model's completion, error, or cancellation callback when the worker finishes.

A scan follows this path:

1. The Qt preferences are copied into the core model's `options`.
2. {meth}`dupeguru.core.app.DupeGuru.start_scanning()` chooses the scanner class for the current
   application mode and copies relevant options onto that scanner.
3. The worker collects files or folders from {class}`dupeguru.core.directories.Directories`.
4. The scanner returns duplicate groups, which are stored in
   {attr}`dupeguru.core.app.DupeGuru.results`.
5. The completion callback commits the hash-cache database, refreshes result notifications, and asks
   the Qt view to show either the results window or the "No duplicates found" message.

Worker code should report progress through its `Job` object and must not directly manipulate Qt
widgets. UI updates belong in the main-thread `pulse()` and completion callbacks.

## Core principles

The core of filename, tag, and exact-content matching takes place in {mod}`dupeguru.core.engine`;
picture scans use the picture-specific scanner and block-comparison code instead. For filename and
tag scans, {func}`dupeguru.core.engine.getmatches` takes a list of {class}`dupeguru.core.fs.File`
instances and returns a list of `(firstfile, secondfile, match_percentage)` matches. Then,
{func}`dupeguru.core.engine.get_groups` takes a list of matches and returns a list of
{class}`.Group` instances (a {class}`.Group` is basically a list of {class}`.File` matching
together). Exact contents scans instead use {func}`dupeguru.core.engine.getgroups_by_contents` to
build complete groups directly, avoiding the quadratic number of match pairs otherwise needed for a
large duplicate group.

When a scan is over, the final result (the list of groups) is placed into
{attr}`dupeguru.core.app.DupeGuru.results`, which is a {class}`dupeguru.core.results.Results` instance. The
{class}`~.Results` instance is where all the dupe marking, sorting, removing, power marking, etc.
takes place.

## API

```{toctree}
:maxdepth: 2

core/index
hscommon/index
```
