# Copyright 2016 Virgil Dupras
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import logging
import os

import sqlite3
from pytest import raises, skip
from hscommon.testutil import eq_

try:
    from core.pe.cache import colors_to_bytes, bytes_to_colors
    from core.pe.cache_sqlite import SqliteCache
except ImportError:
    skip("Can't import the cache module, probably hasn't been compiled.")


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
        with raises(KeyError):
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
        with raises(KeyError):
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
            with raises(sqlite3.OperationalError):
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
            skip("symlinks not available")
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
            skip("symlinks not available")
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
        with raises(KeyError):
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
            assert False


class TestCaseMatchCache:
    def test_save_load_roundtrip_and_fingerprint(self, tmpdir):
        from core.pe.match_cache import MatchCache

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
        from core.pe.match_cache import MatchCache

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
        from core.pe.match_cache import MatchCache

        cache = MatchCache(str(tmpdir.join("nope.db")))
        assert cache.load("fp1") is False
