# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2009 Virgil Dupras
# SPDX-FileCopyrightText: 2015 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2027 Andrew Senetar and dupeGuru contributors

import os
import typing
from os import urandom
from pathlib import Path

import pytest

from dupeguru.core import fs
from dupeguru.core.engine import getmatches_by_contents
from dupeguru.core.scanner import Scanner, ScanType
from dupeguru.core.tests.directories_test import create_fake_fs, make_folder_link
from dupeguru.hscommon.testutil import eq_

hasher: typing.Callable
try:
    import xxhash

    hasher = xxhash.xxh128
except ImportError:
    import hashlib

    hasher = hashlib.md5


def create_fake_fs_with_random_data(rootpath):
    rootpath = rootpath.joinpath("fs")
    rootpath.mkdir()
    rootpath.joinpath("dir1").mkdir()
    rootpath.joinpath("dir2").mkdir()
    rootpath.joinpath("dir3").mkdir()
    data1 = urandom(200 * 1024)  # 200KiB
    data2 = urandom(1024 * 1024)  # 1MiB
    data3 = urandom(10 * 1024 * 1024)  # 10MiB
    with rootpath.joinpath("file1.test").open("wb") as fp:
        fp.write(data1)
    with rootpath.joinpath("file2.test").open("wb") as fp:
        fp.write(data2)
    with rootpath.joinpath("file3.test").open("wb") as fp:
        fp.write(data3)
    with rootpath.joinpath("dir1", "file1.test").open("wb") as fp:
        fp.write(data1)
    with rootpath.joinpath("dir2", "file2.test").open("wb") as fp:
        fp.write(data2)
    with rootpath.joinpath("dir3", "file3.test").open("wb") as fp:
        fp.write(data3)
    return rootpath


def test_size_aggregates_subfiles(tmpdir):
    p = create_fake_fs(Path(str(tmpdir)))
    b = fs.Folder(p)
    eq_(b.size, 12)


def test_digest_aggregate_subfiles_sorted(tmpdir):
    # dir.allfiles can return child in any order. Thus, bundle.digest must aggregate
    # all files' digests it contains, but it must make sure that it does so in the
    # same order everytime.
    p = create_fake_fs_with_random_data(Path(str(tmpdir)))
    b = fs.Folder(p)
    digest1 = fs.File(p.joinpath("dir1", "file1.test")).digest
    digest2 = fs.File(p.joinpath("dir2", "file2.test")).digest
    digest3 = fs.File(p.joinpath("dir3", "file3.test")).digest
    digest4 = fs.File(p.joinpath("file1.test")).digest
    digest5 = fs.File(p.joinpath("file2.test")).digest
    digest6 = fs.File(p.joinpath("file3.test")).digest
    # The expected digest is the hash of digests for folders and the direct digest for files
    folder_digest1 = hasher(digest1).digest()
    folder_digest2 = hasher(digest2).digest()
    folder_digest3 = hasher(digest3).digest()
    digest = hasher(folder_digest1 + folder_digest2 + folder_digest3 + digest4 + digest5 + digest6).digest()
    eq_(b.digest, digest)


def test_partial_digest_aggregate_subfile_sorted(tmpdir):
    p = create_fake_fs_with_random_data(Path(str(tmpdir)))
    b = fs.Folder(p)
    digest1 = fs.File(p.joinpath("dir1", "file1.test")).digest_partial
    digest2 = fs.File(p.joinpath("dir2", "file2.test")).digest_partial
    digest3 = fs.File(p.joinpath("dir3", "file3.test")).digest_partial
    digest4 = fs.File(p.joinpath("file1.test")).digest_partial
    digest5 = fs.File(p.joinpath("file2.test")).digest_partial
    digest6 = fs.File(p.joinpath("file3.test")).digest_partial
    # The expected digest is the hash of digests for folders and the direct digest for files
    folder_digest1 = hasher(digest1).digest()
    folder_digest2 = hasher(digest2).digest()
    folder_digest3 = hasher(digest3).digest()
    digest = hasher(folder_digest1 + folder_digest2 + folder_digest3 + digest4 + digest5 + digest6).digest()
    eq_(b.digest_partial, digest)

    digest1 = fs.File(p.joinpath("dir1", "file1.test")).digest_samples
    digest2 = fs.File(p.joinpath("dir2", "file2.test")).digest_samples
    digest3 = fs.File(p.joinpath("dir3", "file3.test")).digest_samples
    digest4 = fs.File(p.joinpath("file1.test")).digest_samples
    digest5 = fs.File(p.joinpath("file2.test")).digest_samples
    digest6 = fs.File(p.joinpath("file3.test")).digest_samples
    # The expected digest is the digest of digests for folders and the direct digest for files
    folder_digest1 = hasher(digest1).digest()
    folder_digest2 = hasher(digest2).digest()
    folder_digest3 = hasher(digest3).digest()
    digest = hasher(folder_digest1 + folder_digest2 + folder_digest3 + digest4 + digest5 + digest6).digest()
    eq_(b.digest_samples, digest)


def test_has_file_attrs(tmpdir):
    # a Folder must behave like a file, so it must have mtime attributes
    b = fs.Folder(Path(str(tmpdir)))
    assert b.mtime > 0
    eq_(b.extension, "")


def test_folder_digests_include_links_without_following_them(tmpdir):
    root = Path(str(tmpdir))
    target = root.joinpath("target")
    target.mkdir()
    target.joinpath("target.txt").write_bytes(b"target")
    first = root.joinpath("first")
    second = root.joinpath("second")
    for path in (first, second):
        path.mkdir()
        path.joinpath("same.txt").write_bytes(b"same")
    make_folder_link(first.joinpath("link"), target)

    eq_(fs.Folder(first).size, fs.Folder(second).size)
    assert fs.Folder(first).digest != fs.Folder(second).digest
    assert fs.Folder(first).digest_partial != fs.Folder(second).digest_partial
    assert fs.Folder(first).digest_samples != fs.Folder(second).digest_samples

    digest = fs.Folder(first).digest
    target.joinpath("target.txt").write_bytes(b"changed target")
    eq_(fs.Folder(first).digest, digest)


@pytest.fixture
def digest_cache(monkeypatch):
    db = fs.FilesDB()
    db.connect(":memory:")
    monkeypatch.setattr(fs, "filesdb", db)
    yield db
    db.close()


def test_digest_lookup_stat_failure_does_not_match(tmp_path, monkeypatch, digest_cache):
    for name in ("a", "b"):
        (tmp_path / name).write_bytes(name.encode() * (4 * fs.CHUNK_SIZE))
    files = fs.get_files(tmp_path)
    for file in files:
        file.is_ref = False
    paths = {file.path for file in files}
    stat = Path.stat

    def failing_stat(path, *args, **kwargs):
        if path in paths:
            raise OSError("could not stat file")
        return stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", failing_stat)

    assert not getmatches_by_contents(files, bigsize=fs.MIN_FILE_SIZE)
    for file in files:
        assert file.digest is None
        assert file.digest_partial is None
        assert file.digest_samples is None


def test_folders_with_unreadable_children_do_not_match(tmp_path, monkeypatch, digest_cache):
    child_paths = set()
    folders = []
    for name in ("a", "b"):
        path = tmp_path / name
        path.mkdir()
        child = path / "child"
        child.write_bytes(name.encode())
        child_paths.add(child)
        folders.append(fs.Folder(path))
    open_file = Path.open

    def failing_open(path, *args, **kwargs):
        if path in child_paths:
            raise PermissionError("cannot read child")
        return open_file(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    scanner = Scanner()
    scanner.scan_type = ScanType.FOLDERS

    assert not scanner.get_dupe_groups(folders)
    for folder in folders:
        for field in ("digest", "digest_partial", "digest_samples"):
            assert getattr(folder, field) is None
            assert object.__getattribute__(folder, field) is None


def test_zero_byte_files_match_without_hashing(tmp_path, digest_cache):
    for name in ("a", "b"):
        (tmp_path / name).touch()
    files = fs.get_files(tmp_path)
    for file in files:
        file.is_ref = False

    assert len(getmatches_by_contents(files)) == 1
    for file in files:
        assert digest_cache.get(file.path, "digest") is None
        assert digest_cache.get(file.path, "digest_partial") is None


def test_folders_without_data_match_only_when_they_hold_the_same(tmp_path):
    # Their size is 0, as is that of zero byte files, but that doesn't make them the same.
    folders = {}
    for name in ("empty 1", "empty 2", "file 1", "file 2", "link 1", "link 2", "other link"):
        folders[name] = tmp_path / name
        folders[name].mkdir()
    (folders["file 1"] / "file").touch()
    (folders["file 2"] / "file").touch()
    make_folder_link(folders["link 1"] / "link", folders["empty 1"])
    make_folder_link(folders["link 2"] / "link", folders["empty 1"])
    make_folder_link(folders["other link"] / "link", folders["empty 2"])
    scanner = Scanner()
    scanner.scan_type = ScanType.FOLDERS

    groups = scanner.get_dupe_groups([fs.Folder(path) for path in folders.values()])
    eq_(
        sorted(sorted(folder.name for folder in group) for group in groups),
        [["empty 1", "empty 2"], ["file 1", "file 2"], ["link 1", "link 2"]],
    )


def test_updated_file_does_not_reuse_stale_digests(tmpdir):
    db = fs.FilesDB()
    db.connect(str(tmpdir.join("digests.db")))
    try:
        path = Path(str(tmpdir.join("file.test")))
        path.write_bytes(b"old")
        db.put(path, "digest", b"old digest")

        old_stat = path.stat()
        path.write_bytes(b"new")
        os.utime(path, ns=(old_stat.st_atime_ns + 1_000_000_000, old_stat.st_mtime_ns + 1_000_000_000))
        db.put(path, "digest_partial", b"new partial digest")

        eq_(db.get(path, "digest"), None)
        eq_(db.get(path, "digest_partial"), b"new partial digest")
    finally:
        db.close()


@pytest.mark.parametrize("ignore_mtime", [False, True])
def test_filesdb_digest_keys(tmp_path, ignore_mtime):
    db = fs.FilesDB()
    db.connect(tmp_path / "digests.db")
    db.ignore_mtime = ignore_mtime
    try:
        path = tmp_path / "file.test"
        path.write_bytes(b"data")
        digests = {"digest": b"full", "digest_partial": b"partial", "digest_samples": b"samples"}
        for key, digest in digests.items():
            assert db.get(path, key) is None
            db.put(path, key, digest)
        for key, digest in digests.items():
            assert db.get(path, key) == digest

        before = path.stat()
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 10_000_000_000))
        for key, digest in digests.items():
            assert db.get(path, key) == (digest if ignore_mtime else None)
    finally:
        db.close()


@pytest.mark.parametrize("ignore_mtime", [False, True])
def test_filesdb_rejects_unknown_key(tmp_path, ignore_mtime):
    db = fs.FilesDB()
    db.connect(tmp_path / "digests.db")
    db.ignore_mtime = ignore_mtime
    try:
        path = tmp_path / "file.test"
        path.touch()
        with pytest.raises(ValueError, match="Invalid cache key"):
            db.get(path, "unknown")
        with pytest.raises(ValueError, match="Invalid cache key"):
            db.put(path, "unknown", b"digest")
    finally:
        db.close()
