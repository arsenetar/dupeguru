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


def test_a_failed_batch_is_retried_file_by_file(pairs, monkeypatch):
    bad = pairs.results.dupes[210].path.name  # in the second batch
    trash = FakeTrash(bad=[bad])
    delete(pairs, trash, monkeypatch)
    # The second batch stops at the bad file, as the shell's does, having trashed the 10 before it;
    # the bad file and the 189 after it are each tried alone. The other batches go whole.
    eq_(trash.calls, [200, 200] + [1] * 190 + [50])
    [(dupe, error)] = pairs.results.problems
    eq_(dupe.path.name, bad)
    eq_(error, f"can't trash {bad}")
    assert dupe.path.exists()
    eq_(len(pairs.results.groups), 1)  # only the failed file's group is left
    assert pairs.results.is_marked(dupe)


def test_direct_deletion_doesnt_use_the_trash(pairs, monkeypatch):
    trash = FakeTrash()
    marked = [d.path for d in pairs.results.dupes]
    job = delete(pairs, trash, monkeypatch, direct=True)
    eq_(trash.calls, [])
    eq_(job.added, 450)
    assert not any(p.exists() for p in marked)
    eq_(pairs.results.groups, [])
