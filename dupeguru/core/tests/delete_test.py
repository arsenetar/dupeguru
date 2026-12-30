# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from pathlib import Path

import pytest

from dupeguru.core import app as app_module
from dupeguru.core import engine, fs
from dupeguru.core.tests.base import TestApp
from dupeguru.hscommon.jobprogress.job import Job, JobCancelled
from dupeguru.hscommon.testutil import eq_


def make_pairs(tmp_path, count=450, separate_dirs=False):
    """Build an app whose results hold ``count`` pairs of real files, every duplicate marked."""
    files = []
    for i in range(count):
        for name in "ab":
            if separate_dirs:
                parent = tmp_path / f"{name}_{i:04d}"
                parent.mkdir()
                p = parent / f"{name}{i:04d}"
            else:
                p = tmp_path / f"{name}{i:04d}"
            p.write_bytes(f"{i}".encode())
            f = fs.File(p)
            f.is_ref = False
            f.digest = f.digest_partial = f.digest_samples = p.read_bytes()
            files.append(f)
    app = TestApp().app
    app.results.groups = engine.get_groups(engine.getmatches_by_contents(files))
    app.mark_all()
    eq_(app.results.mark_count, count)
    return app


@pytest.fixture
def pairs(tmp_path):
    """An app whose results hold 450 pairs of real files, every duplicate marked."""
    return make_pairs(tmp_path, count=450)


class FakeTrash:
    """send2trash that removes the files, records each call, and fails on paths named in ``bad``."""

    def __init__(self, bad=(), unicode_bad=()):
        self.calls = []
        self.bad = set(bad)
        self.unicode_bad = set(unicode_bad)

    def __call__(self, paths):
        paths = [paths] if isinstance(paths, str) else paths
        self.calls.append(len(paths))
        for p in paths:
            name = Path(p).name
            if name in self.unicode_bad:
                raise UnicodeEncodeError("utf-8", name, 0, 1, "surrogates not allowed")
            if name in self.bad:
                raise OSError(f"can't trash {name}")
            Path(p).unlink()


class RecordingJob(Job):
    """Counts the progress added; Job itself caps it at the maximum, which would hide a file
    counted twice."""

    def __init__(self, cancel_after_updates=None):
        self.added = 0
        self._updates = 0
        self._cancel_after_updates = cancel_after_updates
        super().__init__(1, self._on_progress)

    def _on_progress(self, progress, desc=""):
        if self._cancel_after_updates is not None and self._updates >= self._cancel_after_updates:
            return False
        self._updates += 1
        return True

    def add_progress(self, progress=1, desc=""):
        self.added += progress
        super().add_progress(progress, desc)


def delete(
    app,
    trash,
    monkeypatch,
    *,
    direct=False,
    link_deleted=False,
    use_hardlinks=False,
    platform="win32",
    job=None,
):
    monkeypatch.setattr(app_module.sys, "platform", platform)
    monkeypatch.setattr(app_module, "send2trash", trash)
    if job is None:
        job = RecordingJob()
    app._do_delete(job, link_deleted, use_hardlinks, direct)
    return job


def test_files_go_to_the_trash_in_batches(pairs, monkeypatch):
    trash = FakeTrash()
    marked = [d.path for d in pairs.results.dupes]
    job = delete(pairs, trash, monkeypatch)
    eq_(trash.calls, [200, 200, 50])
    assert not any(p.exists() for p in marked)
    eq_(pairs.results.groups, [])
    eq_(pairs.results.problems, [])
    eq_(job.added, 450)  # each file counted once


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_non_windows_uses_per_item_trash(tmp_path, monkeypatch, platform):
    app = make_pairs(tmp_path, count=10)
    trash = FakeTrash()
    marked = [d.path for d in app.results.dupes]
    job = delete(app, trash, monkeypatch, platform=platform)
    eq_(trash.calls, [1] * 10)
    assert not any(p.exists() for p in marked)
    eq_(app.results.groups, [])
    eq_(app.results.problems, [])
    eq_(job.added, 10)


def test_a_failing_file_costs_one_extra_call(pairs, monkeypatch):
    bad = pairs.results.dupes[210].path.name  # in the second batch
    trash = FakeTrash(bad=[bad])
    job = delete(pairs, trash, monkeypatch)
    eq_(job.added, 450)  # the 10 trashed before the failure are counted once, as done
    # The second batch stops at the bad file, as the shell's does, having trashed the 10 before it;
    # the bad file is tried alone, and the 189 after it go on in one call. The other batches go whole.
    eq_(trash.calls, [200, 200, 1, 189, 50])
    [(dupe, error)] = pairs.results.problems
    eq_(dupe.path.name, bad)
    eq_(error, f"can't trash {bad}")
    assert dupe.path.exists()
    eq_(len(pairs.results.groups), 1)  # only the failed file's group is left
    assert pairs.results.is_marked(dupe)


def test_several_failing_files_in_one_batch(pairs, monkeypatch):
    dupes = pairs.results.dupes
    bad = [dupes[i].path.name for i in (0, 1, 150, 199)]  # first, second, middle and last
    trash = FakeTrash(bad=bad)
    delete(pairs, trash, monkeypatch)
    # 200 stops at once: the first file alone, then 199, which stops at once too: the second alone,
    # then 198, which trashes 148 and stops at the middle one: it alone, then the 49 after it,
    # which stop at the last: it alone. Then the next two batches.
    eq_(trash.calls, [200, 1, 199, 1, 198, 1, 49, 1, 200, 50])
    eq_(sorted(d.path.name for d, _ in pairs.results.problems), sorted(bad))
    eq_(len(pairs.results.groups), 4)


def test_a_file_that_trashes_on_its_own_try(pairs, monkeypatch):
    # A batch fails on a file that then goes to the trash alone (a passing lock, say): it's
    # trashed, not reported, and the batch carries on.
    flaky = pairs.results.dupes[5].path.name
    trash = FakeTrash(bad=[flaky])
    original = trash.__call__

    def call(paths):
        if isinstance(paths, str):
            trash.bad.discard(Path(paths).name)
        return original(paths)

    monkeypatch.setattr(app_module.sys, "platform", "win32")
    monkeypatch.setattr(trash, "__call__", call)
    monkeypatch.setattr(app_module, "send2trash", call)
    job = RecordingJob()
    pairs._do_delete(job, False, False, False)
    eq_(trash.calls, [200, 1, 194, 200, 50])
    eq_(pairs.results.problems, [])
    eq_(pairs.results.groups, [])


def test_direct_deletion_doesnt_use_the_trash(pairs, monkeypatch):
    trash = FakeTrash()
    marked = [d.path for d in pairs.results.dupes]
    job = delete(pairs, trash, monkeypatch, direct=True)
    eq_(trash.calls, [])
    eq_(job.added, 450)
    assert not any(p.exists() for p in marked)
    eq_(pairs.results.groups, [])


def test_unicode_encode_error_isolated_per_file(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=10)
    bad = app.results.dupes[4].path.name
    trash = FakeTrash(unicode_bad=[bad])
    job = delete(app, trash, monkeypatch)
    eq_(trash.calls, [10, 1, 5])
    eq_(job.added, 10)
    [(dupe, error)] = app.results.problems
    eq_(dupe.path.name, bad)
    assert "surrogates not allowed" in error
    assert dupe.path.exists()
    eq_(len(app.results.groups), 1)
    assert app.results.is_marked(dupe)


def test_cancellation_reconciles_completed_batch_before_aborting(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=450, separate_dirs=True)
    app.options["clean_empty_dirs"] = True
    dupes = list(app.results.dupes)
    bad = dupes[5]
    trash = FakeTrash(bad=[bad.path.name])
    # Update 0 is start_job(); update 1 is add_progress() after the first batch -> cancel there.
    job = RecordingJob(cancel_after_updates=1)
    with pytest.raises(JobCancelled):
        delete(app, trash, monkeypatch, job=job)
    # Only the first batch ran (stopping at bad, retrying bad alone, then the remaining 194).
    eq_(trash.calls, [200, 1, 194])
    eq_(job.added, 200)
    # First batch succeeded files (199 of 200) are gone from disk, their empty folders removed,
    # and they are already removed from Results.
    batch1_succeeded = [d for d in dupes[:200] if d is not bad]
    assert not any(d.path.exists() for d in batch1_succeeded)
    assert not any(d.path.parent.exists() for d in batch1_succeeded)
    assert all(app.results.get_group_of_duplicate(d) is None for d in batch1_succeeded)
    # The failed file from batch 1 remains on disk, in Results, marked, and in problems.
    assert bad.path.exists()
    assert app.results.get_group_of_duplicate(bad) is not None
    assert app.results.is_marked(bad)
    eq_([(d, e) for d, e in app.results.problems], [(bad, f"can't trash {bad.path.name}")])
    # Batches 2 and 3 (250 files) were never trashed, remain on disk, in Results, and marked.
    remaining = dupes[200:]
    assert all(d.path.exists() for d in remaining)
    assert all(app.results.get_group_of_duplicate(d) is not None for d in remaining)
    assert all(app.results.is_marked(d) for d in remaining)
    eq_(len(app.results.groups), 251)
    eq_(app.results.mark_count, 251)


def test_cancellation_reconciles_replacement_links_for_completed_batch(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=250)
    dupes = list(app.results.dupes)
    ref_by_dupe = {d: app.results.get_group_of_duplicate(d).ref.path for d in dupes}
    bad = dupes[10]
    trash = FakeTrash(bad=[bad.path.name])
    job = RecordingJob(cancel_after_updates=1)
    with pytest.raises(JobCancelled):
        delete(app, trash, monkeypatch, link_deleted=True, use_hardlinks=True, job=job)
    # Completed batch succeeded files were replaced with hardlinks to their ref and removed from Results.
    for d in dupes[:200]:
        if d is bad:
            assert d.path.exists()
            assert app.results.is_marked(d)
            continue
        assert d.path.exists()
        assert app.results.get_group_of_duplicate(d) is None
        assert d.path.stat().st_ino == ref_by_dupe[d].stat().st_ino
    # Second batch was untouched and remains marked in Results.
    for d in dupes[200:]:
        assert d.path.exists()
        assert d.path.stat().st_ino != ref_by_dupe[d].stat().st_ino
        assert app.results.is_marked(d)
    eq_(app.results.mark_count, 51)


def test_missing_files_skipped_from_batch_and_counted_once(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=10)
    missing = app.results.dupes[3]
    missing.path.unlink()
    trash = FakeTrash()
    job = delete(app, trash, monkeypatch, link_deleted=True, use_hardlinks=True)
    eq_(trash.calls, [9])
    eq_(job.added, 10)
    eq_(app.results.groups, [])
    eq_(app.results.problems, [])
    # Missing file did not get a replacement link.
    assert not missing.path.exists()


def test_cancelled_delete_refreshes_result_table_via_progress_window(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=250)
    app._results_changed()
    eq_(len(app.result_table), 500)
    dupes = list(app.results.dupes)
    app.selected_dupes = [dupes[0], dupes[200]]
    trash = FakeTrash()
    job = RecordingJob(cancel_after_updates=1)
    with pytest.raises(JobCancelled):
        delete(app, trash, monkeypatch, job=job)
    # Simulate ProgressWindow.pulse() finishing a cancelled DELETE job on the main thread.
    app.progress_window.create_job()
    app.progress_window.jobid = app_module.JobType.DELETE
    app.progress_window._job_running = False
    app.progress_window.job_cancelled = True
    app.progress_window.pulse()
    # Table rows and selected_dupes are refreshed so no stale rows remain.
    eq_(len(app.result_table), 100)
    eq_(app.selected_dupes, [dupes[200]])
    eq_(app.without_ref(app.selected_dupes), [dupes[200]])


def test_inaccessible_path_probe_recorded_as_problem(tmp_path, monkeypatch):
    app = make_pairs(tmp_path, count=6)
    dupes = list(app.results.dupes)
    unreadable_initial = dupes[1]
    unreadable_recovery = dupes[4]
    failing_trash = dupes[3]
    original_exists = Path.exists
    recovery_probes = 0

    def fake_exists(self):
        nonlocal recovery_probes
        if self == unreadable_initial.path:
            raise PermissionError(f"access denied: {self.name}")
        if self == unreadable_recovery.path:
            recovery_probes += 1
            if recovery_probes > 1:
                raise PermissionError(f"access denied during recovery: {self.name}")
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", fake_exists)
    trash = FakeTrash(bad=[failing_trash.path.name])
    job = delete(app, trash, monkeypatch)
    eq_(job.added, 6)
    problem_names = {d.path.name for d, _ in app.results.problems}
    eq_(problem_names, {unreadable_initial.path.name, failing_trash.path.name, unreadable_recovery.path.name})
    eq_(len(app.results.groups), 3)
    for d in dupes:
        if d.path.name in problem_names:
            assert app.results.is_marked(d)
        else:
            assert not original_exists(d.path)
            assert app.results.get_group_of_duplicate(d) is None


def test_nested_folders_with_link_deleted_no_false_failure(tmp_path, monkeypatch):
    ref_parent = tmp_path / "ref_parent"
    ref_child = ref_parent / "sub"
    ref_child.mkdir(parents=True)
    dup_parent = tmp_path / "dup_parent"
    dup_child = dup_parent / "sub"
    dup_child.mkdir(parents=True)

    f_ref_child = fs.Folder(ref_child)
    f_dup_child = fs.Folder(dup_child)
    f_ref_parent = fs.Folder(ref_parent)
    f_dup_parent = fs.Folder(dup_parent)
    for o in (f_ref_child, f_dup_child, f_ref_parent, f_dup_parent):
        o.is_ref = False
    # Child precedes parent in results.dupes
    g_child = engine.Group()
    g_child.add_match(engine.Match(f_ref_child, f_dup_child, 100))
    g_parent = engine.Group()
    g_parent.add_match(engine.Match(f_ref_parent, f_dup_parent, 100))
    app = TestApp().app
    app.results.groups = [g_child, g_parent]
    app.mark_all()

    links_created = []

    def fake_symlink(src, dst):
        if not Path(dst).parent.exists():
            raise FileNotFoundError(dst)
        links_created.append((src, dst))

    def fake_trash(paths):
        for p in [paths] if isinstance(paths, str) else paths:
            path = Path(p)
            if path.is_dir():
                for child in sorted(path.rglob("*"), reverse=True):
                    child.rmdir() if child.is_dir() else child.unlink()
                path.rmdir()
            elif path.exists():
                path.unlink()

    monkeypatch.setattr(app_module.os, "symlink", fake_symlink)
    delete(app, fake_trash, monkeypatch, link_deleted=True, use_hardlinks=False)
    eq_(app.results.problems, [])
    eq_(app.results.groups, [])
    eq_(links_created, [(str(ref_parent), str(dup_parent))])


def test_nested_descendant_skips_empty_dir_cleanup_under_trashed_parent(tmp_path, monkeypatch):
    ref_parent = tmp_path / "ref_parent"
    ref_sub = ref_parent / "empty_sub"
    ref_sub.mkdir(parents=True)
    dup_parent = tmp_path / "dup_parent"
    dup_sub = dup_parent / "empty_sub"
    dup_sub.mkdir(parents=True)
    dup_leaf = dup_sub / "leaf"
    dup_leaf.mkdir()
    ref_leaf = tmp_path / "ref_leaf"
    ref_leaf.mkdir()

    f_ref_parent = fs.Folder(ref_parent)
    f_dup_parent = fs.Folder(dup_parent)
    f_ref_leaf = fs.Folder(ref_leaf)
    f_dup_leaf = fs.Folder(dup_leaf)
    for o in (f_ref_parent, f_dup_parent, f_ref_leaf, f_dup_leaf):
        o.is_ref = False
    # Parent precedes descendant in results.dupes
    g_parent = engine.Group()
    g_parent.add_match(engine.Match(f_ref_parent, f_dup_parent, 100))
    g_leaf = engine.Group()
    g_leaf.add_match(engine.Match(f_ref_leaf, f_dup_leaf, 100))
    app = TestApp().app
    app.options["clean_empty_dirs"] = True
    app.results.groups = [g_parent, g_leaf]
    app.mark_all()

    cleaned_dirs = []

    def fake_clean(path):
        cleaned_dirs.append(path)

    def fake_trash(paths):
        for p in [paths] if isinstance(paths, str) else paths:
            path = Path(p)
            if path.is_dir():
                for child in sorted(path.rglob("*"), reverse=True):
                    child.rmdir() if child.is_dir() else child.unlink()
                path.rmdir()
            elif path.exists():
                path.unlink()

    monkeypatch.setattr(app, "clean_empty_dirs", fake_clean)
    monkeypatch.setattr(app_module.os, "symlink", lambda src, dst: None)
    delete(app, fake_trash, monkeypatch, link_deleted=True, use_hardlinks=False)
    eq_(app.results.problems, [])
    eq_(app.results.groups, [])
    # Only the parent's parent is cleaned; descendant does not clean beneath the replaced parent.
    eq_(cleaned_dirs, [dup_parent.parent])
    assert ref_sub.exists()
