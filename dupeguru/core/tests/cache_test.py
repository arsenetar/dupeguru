# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2016 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import logging
import os
import sqlite3

import pytest

from dupeguru.hscommon.testutil import eq_

try:
    from dupeguru.core.pe import cache_sqlite
    from dupeguru.core.pe.cache import bytes_to_colors, colors_to_bytes
    from dupeguru.core.pe.cache_sqlite import SqliteCache
except ImportError:
    pytest.skip("Can't import the cache module, probably hasn't been compiled.")


class TestCaseColorsToString:
    def test_no_color(self):
        eq_(b"", colors_to_bytes([]))

    def test_single_color(self):
        eq_(b"\x00\x00\x00", colors_to_bytes([(0, 0, 0)]))
        eq_(b"\x01\x01\x01", colors_to_bytes([(1, 1, 1)]))
        eq_(b"\x0a\x14\x1e", colors_to_bytes([(10, 20, 30)]))

    def test_two_colors(self):
        eq_(b"\x00\x01\x02\x03\x04\x05", colors_to_bytes([(0, 1, 2), (3, 4, 5)]))


class TestCaseStringToColors:
    def test_empty(self):
        eq_([], bytes_to_colors(b""))

    def test_single_color(self):
        eq_([(0, 0, 0)], bytes_to_colors(b"\x00\x00\x00"))
        eq_([(2, 3, 4)], bytes_to_colors(b"\x02\x03\x04"))
        eq_([(10, 20, 30)], bytes_to_colors(b"\x0a\x14\x1e"))

    def test_two_colors(self):
        eq_([(10, 20, 30), (40, 50, 60)], bytes_to_colors(b"\x0a\x14\x1e\x28\x32\x3c"))

    def test_incomplete_color(self):
        # don't return anything if it's not a complete color
        eq_([], bytes_to_colors(b"\x01"))
        eq_([(1, 2, 3)], bytes_to_colors(b"\x01\x02\x03\x04"))


class BaseTestCaseCache:
    def get_cache(self, dbname=None):
        raise NotImplementedError()

    def test_empty(self):
        c = self.get_cache()
        eq_(0, len(c))
        with pytest.raises(KeyError):
            c["foo"]

    def test_set_then_retrieve_blocks(self):
        c = self.get_cache()
        b = [[(0, 0, 0), (1, 2, 3)]] * 8
        c["foo"] = b
        eq_(b, c["foo"])

    def test_delitem(self):
        c = self.get_cache()
        c["foo"] = [[]] * 8
        del c["foo"]
        assert "foo" not in c
        with pytest.raises(KeyError):
            del c["foo"]

    def test_persistance(self, tmpdir):
        DBNAME = tmpdir.join("hstest.db")
        c = self.get_cache(str(DBNAME))
        c["foo"] = [[(1, 2, 3)]] * 8
        del c
        c = self.get_cache(str(DBNAME))
        eq_([[(1, 2, 3)]] * 8, c["foo"])

    def test_filter(self):
        c = self.get_cache()
        c["foo"] = [[]] * 8
        c["bar"] = [[]] * 8
        c["baz"] = [[]] * 8
        c.filter(lambda p: not p.endswith("bar"))  # only 'bar' is removed
        eq_(2, len(c))
        assert "foo" in c
        assert "baz" in c
        assert "bar" not in c

    def test_clear(self):
        c = self.get_cache()
        c["foo"] = [[]] * 8
        c["bar"] = [[]] * 8
        c["baz"] = [[]] * 8
        c.clear()
        eq_(0, len(c))
        assert "foo" not in c
        assert "baz" not in c
        assert "bar" not in c

    def test_by_id(self):
        # it's possible to use the cache by referring to the files by their row_id
        c = self.get_cache()
        b = [[(0, 0, 0), (1, 2, 3)]] * 8
        c["foo"] = b
        foo_id = c.get_id("foo")
        eq_(c[foo_id], b)


class TestCaseSqliteCache(BaseTestCaseCache):
    def get_cache(self, dbname=None):
        if dbname:
            return SqliteCache(dbname)
        else:
            return SqliteCache()

    def test_get_multiple_no_ids(self):
        c = self.get_cache()
        try:
            assert list(c.get_multiple(iter(()))) == []
        finally:
            c.close()

    def test_get_multiple_single_id(self):
        c = self.get_cache()
        try:
            blocks = [[(1, 2, 3)]] * 8
            c["one.png"] = blocks
            rowid = c.get_id("one.png")
            assert list(c.get_multiple(iter((rowid,)))) == [(rowid, blocks)]
        finally:
            c.close()

    def test_get_multiple_batches_skip_duplicates_and_missing_ids(self, monkeypatch):
        monkeypatch.setattr(cache_sqlite, "_SQLITE_MAX_VARS", 2)
        c = self.get_cache()
        try:
            expected = []
            for index in range(5):
                path = f"{index}.png"
                blocks = [[(index, 2, 3)]] * 8
                c[path] = blocks
                expected.append((c.get_id(path), blocks))

            c.con.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 2)
            ids = [rowid for rowid, _ in reversed(expected)] + [expected[0][0], 100]
            assert list(c.get_multiple(iter(ids))) == expected
        finally:
            c.close()

    def test_purge_outdated_preserves_current_pictures(self, tmp_path):
        c = self.get_cache()
        try:
            current, stale, missing = (tmp_path / name for name in ("current.png", "stale.png", "missing.png"))
            for path in (current, stale, missing):
                path.touch()
                os.utime(path, (1_000_000_000, 1_000_000_000))
                c[str(path)] = [[]] * 8
            os.utime(stale, (1_000_000_010, 1_000_000_010))
            missing.unlink()

            c.purge_outdated()

            assert list(c) == [str(current)]
        finally:
            c.close()

    def test_purge_outdated_rolls_back_on_delete_error(self):
        c = self.get_cache()
        try:
            c["missing-first.png"] = [[]] * 8
            c["missing-second.png"] = [[]] * 8
            c.con.execute(
                "CREATE TRIGGER reject_second_delete BEFORE DELETE ON pictures "
                "WHEN old.path LIKE '%missing-second.png' BEGIN SELECT RAISE(ABORT, 'delete refused'); END"
            )

            with pytest.raises(sqlite3.IntegrityError, match="delete refused"):
                c.purge_outdated()

            assert set(c) == {os.path.realpath("missing-first.png"), os.path.realpath("missing-second.png")}
        finally:
            c.close()

    @pytest.mark.parametrize("version", [None, 1, SqliteCache.schema_version])
    def test_legacy_schema(self, tmpdir, version):
        dbname = str(tmpdir.join("legacy.db"))
        with sqlite3.connect(dbname) as conn:
            conn.execute("CREATE TABLE pictures(path TEXT, mtime INTEGER, blocks TEXT)")
            conn.execute("CREATE INDEX idx_path ON pictures(path)")
            conn.execute("INSERT INTO pictures VALUES ('old.png', 123, 'old blocks')")
            if version is not None:
                conn.execute("CREATE TABLE schema_version(version int PRIMARY KEY, description TEXT)")
                conn.execute("INSERT INTO schema_version VALUES (?, 'old schema')", [version])

        c = self.get_cache(dbname)
        try:
            c.purge_outdated()  # Used to raise 'no such column: mtime_ns'.
            assert "old.png" not in c
            blocks = [[(1, 2, 3)]] * 8
            c["new.png"] = blocks
            eq_(c["new.png"], blocks)
        finally:
            c.close()

    def test_missing_orientation_columns(self, tmpdir):
        dbname = str(tmpdir.join("orientations.db"))
        c = self.get_cache(dbname)
        c.con.execute("DROP TABLE pictures")
        c.con.execute("CREATE TABLE pictures(path TEXT, mtime_ns INTEGER, blocks BLOB)")
        c.close()

        c = self.get_cache(dbname)
        try:
            blocks = [[(1, 2, 3)]] * 8
            c["new.png"] = blocks
            eq_(c["new.png"], blocks)
        finally:
            c.close()

    def test_empty_schema_version(self, tmpdir):
        dbname = str(tmpdir.join("empty_version.db"))
        with sqlite3.connect(dbname) as conn:
            conn.execute("CREATE TABLE schema_version(version int PRIMARY KEY, description TEXT)")
        c = self.get_cache(dbname)
        try:
            c.purge_outdated()
            eq_(len(c), 0)
        finally:
            c.close()

    def test_update_existing_entry(self):
        c = self.get_cache()
        c["foo"] = [[(1, 2, 3)]] * 8
        c["foo"] = [[(4, 5, 6)]] * 8
        eq_([[(4, 5, 6)]] * 8, c["foo"])

    def test_batch_commit_persists_entries(self, tmpdir):
        dbname = str(tmpdir.join("batch.db"))
        c = self.get_cache(dbname)
        c.begin()
        c["foo"] = [[(1, 2, 3)]] * 8
        c["bar"] = [[(4, 5, 6)]] * 8
        c.commit()
        c.close()
        c = self.get_cache(dbname)
        try:
            eq_([[(1, 2, 3)]] * 8, c["foo"])
            eq_([[(4, 5, 6)]] * 8, c["bar"])
        finally:
            c.close()

    def test_raw_access(self, tmpdir):
        dbname = str(tmpdir.join("raw.db"))
        c = self.get_cache(dbname)
        blocks = [[(1, 2, 3), (4, 5, 6)]] + [[]] * 7
        c["foo"] = blocks
        try:
            eq_(b"\x01\x02\x03\x04\x05\x06", c.get_raw("foo")[0])
            eq_([(1, c.get_raw("foo"))], list(c.get_multiple_raw([c.get_id("foo")])))
            eq_([], list(c.get_multiple_raw([])))
        finally:
            c.close()

    def test_get_incomplete_paths(self):
        c = self.get_cache()
        c["full"] = [[(1, 2, 3)]] * 8
        c["partial"] = [[(1, 2, 3)]] + [[]] * 7
        eq_({os.path.realpath("partial")}, c.get_incomplete_paths())

    def test_readonly_rejects_writes(self, tmpdir):
        dbname = str(tmpdir.join("pictures.db"))
        c = SqliteCache(dbname)
        c["foo"] = [[(1, 2, 3)]] * 8
        c.close()
        c = SqliteCache(dbname, readonly=True)
        try:
            eq_([[(1, 2, 3)]] * 8, c["foo"])
            with pytest.raises(sqlite3.OperationalError):
                c["bar"] = [[]] * 8
        finally:
            c.close()

    def test_purge_outdated_detects_subsecond_mtime(self, tmpdir):
        path = tmpdir.join("picture.png")
        path.write("not really an image")
        c = self.get_cache()
        c[str(path)] = [[(1, 2, 3)]] * 8
        stat = os.stat(str(path))
        os.utime(str(path), ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        c.purge_outdated()
        assert str(path) not in c

    def test_purge_outdated_detects_older_mtime_at_reused_path(self, tmpdir):
        path = tmpdir.join("picture.png")
        path.write("first version of the file")
        c = self.get_cache()
        c[str(path)] = [[(1, 2, 3)]] * 8
        stored_mtime_ns = os.stat(str(path)).st_mtime_ns
        path.write("different file occupying the same path")
        # Simulate a rename/reuse where the replacement file has an older mtime.
        os.utime(str(path), ns=(stored_mtime_ns - 1_000_000_000, stored_mtime_ns - 1_000_000_000))
        c.purge_outdated()
        assert str(path) not in c

    def test_purge_outdated_keeps_unchanged_entry(self, tmpdir):
        path = tmpdir.join("picture.png")
        path.write("not really an image")
        c = self.get_cache()
        c[str(path)] = [[(1, 2, 3)]] * 8
        c.purge_outdated()
        assert str(path) in c

    def test_canonical_path_key_unifies_symlink(self, tmpdir):
        real = tmpdir.join("real.png")
        real.write("not really an image")
        link = tmpdir.join("link.png")
        try:
            os.symlink(str(real), str(link))
        except OSError:
            pytest.skip("symlinks not available")
        dbname = str(tmpdir.join("symlink.db"))
        blocks = [[(1, 2, 3)]] * 8
        c = SqliteCache(dbname)
        c[str(link)] = blocks
        assert str(real) in c
        assert str(link) in c
        eq_(blocks, c[str(real)])
        eq_({os.path.realpath(str(real))}, set(c))
        c.close()

    def test_purge_migrates_legacy_symlink_key_and_deduplicates(self, tmpdir):
        real = tmpdir.join("real.png")
        real.write("not really an image")
        link = tmpdir.join("link.png")
        try:
            os.symlink(str(real), str(link))
        except OSError:
            pytest.skip("symlinks not available")
        dbname = str(tmpdir.join("legacykey.db"))
        c = SqliteCache(dbname)
        mtime_ns = os.stat(str(real)).st_mtime_ns
        encoded = [b"\x01\x02\x03"] * 8
        for stored_path in (str(link), str(real)):
            c.con.execute(
                "INSERT INTO pictures(path, mtime_ns, blocks, blocks2, blocks3, blocks4, blocks5, blocks6, "
                "blocks7, blocks8) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [stored_path, mtime_ns] + encoded,
            )
        c.purge_outdated()
        eq_({os.path.realpath(str(real))}, set(c))
        eq_([[(1, 2, 3)]] * 8, c[str(real)])
        c.close()

    def test_purge_vacuums_after_mass_invalidation(self, tmpdir):
        dbname = str(tmpdir.join("mass.db"))
        c = SqliteCache(dbname)
        blocks = [[(1, 2, 3)] * 100] * 8
        for i in range(200):
            c[f"missing{i}.png"] = blocks
        size_before = os.path.getsize(dbname)
        c.purge_outdated()
        c.close()
        assert len(SqliteCache(dbname)) == 0
        assert os.path.getsize(dbname) < size_before

    def test_corrupted_db(self, tmpdir, monkeypatch):
        # If we don't do this monkeypatching, we get a weird exception about trying to flush a
        # closed file. I've tried setting logging level and stuff, but nothing worked. So, there we
        # go, a dirty monkeypatch.
        monkeypatch.setattr(logging, "warning", lambda *args, **kw: None)
        dbname = str(tmpdir.join("foo.db"))
        fp = open(dbname, "w")
        fp.write("invalid sqlite content")
        fp.close()
        c = self.get_cache(dbname)  # should not raise a DatabaseError
        c["foo"] = [[(1, 2, 3)]] * 8
        del c
        c = self.get_cache(dbname)
        eq_(c["foo"], [[(1, 2, 3)]] * 8)


class TestCaseCacheSQLEscape:
    def get_cache(self):
        return SqliteCache()

    def test_contains(self):
        c = self.get_cache()
        assert "foo'bar" not in c

    def test_getitem(self):
        c = self.get_cache()
        with pytest.raises(KeyError):
            c["foo'bar"]

    def test_setitem(self):
        c = self.get_cache()
        c["foo'bar"] = []

    def test_delitem(self):
        c = self.get_cache()
        c["foo'bar"] = [[]] * 8
        try:
            del c["foo'bar"]
        except KeyError:
            raise AssertionError() from None


class TestCaseMatchCache:
    def test_save_load_roundtrip_and_fingerprint(self, tmpdir):
        from dupeguru.core.pe.match_cache import MatchCache

        path = str(tmpdir.join("cached_pictures.db"))
        key_a = ("/photos/a.png", 111, 0)
        key_b = ("/photos/b.png", 222, 0)
        key_c = ("/photos/c.png", 333, 1)
        cache = MatchCache(path)
        # Pair given in reverse order must be stored canonically once.
        assert cache.save("fp1", [key_a, key_b, key_c], [(key_b, key_a, 98), (key_a, key_b, 10)])
        loaded = MatchCache(path)
        assert loaded.load("fp1") is True
        eq_({key_a, key_b, key_c}, loaded.manifest)
        eq_([(key_a, key_b, 98)], loaded.matches)
        # A different fingerprint (e.g. threshold changed) is not usable.
        mismatched = MatchCache(path)
        assert mismatched.load("fp2") is False
        eq_(set(), mismatched.manifest)
        eq_([], mismatched.matches)

    def test_save_replaces_previous_manifest(self, tmpdir):
        from dupeguru.core.pe.match_cache import MatchCache

        path = str(tmpdir.join("cached_pictures.db"))
        key_a = ("/photos/a.png", 111, 0)
        key_b = ("/photos/b.png", 222, 0)
        cache = MatchCache(path)
        assert cache.save("fp1", [key_a, key_b], [(key_a, key_b, 95)])
        assert cache.save("fp2", [key_a], [])
        loaded = MatchCache(path)
        assert loaded.load("fp2") is True
        eq_({key_a}, loaded.manifest)
        eq_([], loaded.matches)

    def test_missing_file_loads_empty(self, tmpdir):
        from dupeguru.core.pe.match_cache import MatchCache

        cache = MatchCache(str(tmpdir.join("nope.db")))
        assert cache.load("fp1") is False
