from pathlib import Path

import pytest

from hscommon.jobprogress.job import Job
from hscommon.testutil import eq_

from core import app as app_module
from core import engine, fs
from core.tests.base import TestApp


@pytest.fixture
def pairs(tmp_path):
    """An app whose results hold 450 pairs of real files, every duplicate marked."""
    files = []
    for i in range(450):
        for name in "ab":
            p = tmp_path / f"{name}{i:04d}"
            p.write_bytes(f"{i}".encode())
            f = fs.File(p)
            f.is_ref = False
            files.append(f)
    for f in files:
        f.digest = f.digest_partial = f.digest_samples = f.path.read_bytes()
    app = TestApp().app
    app.results.groups = engine.get_groups(engine.getmatches_by_contents(files))
    app.mark_all()
    eq_(app.results.mark_count, 450)
    return app


class FakeTrash:
    """send2trash that removes the files, records each call, and fails on paths named in ``bad``."""

    def __init__(self, bad=()):
        self.calls = []
        self.bad = set(bad)

    def __call__(self, paths):
        paths = [paths] if isinstance(paths, str) else paths
        self.calls.append(len(paths))
        for p in paths:
            if Path(p).name in self.bad:
                raise OSError(f"can't trash {Path(p).name}")
            Path(p).unlink()


class RecordingJob(Job):
    """Counts the progress added; Job itself caps it at the maximum, which would hide a file
    counted twice."""

    def __init__(self):
        self.added = 0
        super().__init__(1, lambda progress, desc="": True)

    def add_progress(self, progress=1, desc=""):
        self.added += progress
        super().add_progress(progress, desc)


def delete(app, trash, monkeypatch, direct=False):
    monkeypatch.setattr(app_module, "send2trash", trash)
    job = RecordingJob()
    app._do_delete(job, False, False, direct)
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


def test_marked_references_go_in_the_same_batches(pairs, monkeypatch):
    pairs.options["allow_marking_refs"] = True
    refs = [g.ref for g in pairs.results.groups[:100]]
    for ref in refs:
        assert pairs.results.mark_ref(ref)
    trash = FakeTrash()
    job = delete(pairs, trash, monkeypatch)
    eq_(trash.calls, [200, 200, 150])  # 450 duplicates and 100 references
    assert not any(ref.path.exists() for ref in refs)
    eq_(pairs.results.problems, [])
    eq_(job.added, 550)  # each file counted once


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
