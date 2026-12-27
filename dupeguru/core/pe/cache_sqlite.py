# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2016 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import logging
import os
import os.path as op
import sqlite3 as sqlite
from pathlib import Path

from dupeguru.core.pe.cache import bytes_to_colors, colors_to_bytes
from dupeguru.hscommon.util import sanitize_log_text

MEMORY_DB = ":memory:"
SCHEMA_VERSION_INSERT = "INSERT OR REPLACE INTO schema_version VALUES (:version, :description)"


def _canonical_path(path):
    """Return the resolved absolute path used as a picture-cache key.

    Canonicalizing keys means a transferred cache still hits when the same
    pictures are reached through a symlinked folder or a different mount
    spelling, instead of storing a second copy of every row.
    """
    return op.realpath(str(path))


_SQLITE_MAX_VARS = 500


class SqliteCache:
    """A class to cache picture blocks in a sqlite backend."""

    schema_version = 5
    schema_version_description = "Upright block grids only, plus cached picture-match results."

    create_table_query = (
        "CREATE TABLE IF NOT EXISTS "
        "pictures(path TEXT, mtime_ns INTEGER, blocks BLOB, blocks2 BLOB, blocks3 BLOB, "
        "blocks4 BLOB, blocks5 BLOB, blocks6 BLOB, blocks7 BLOB, blocks8 BLOB)"
    )
    create_index_query = "CREATE INDEX IF NOT EXISTS idx_path on pictures (path)"
    drop_table_query = "DROP TABLE IF EXISTS pictures"
    drop_index_query = "DROP INDEX IF EXISTS idx_path"

    # Match-result tables live in the same database file as the picture
    # blocks (see dupeguru.core.pe.match_cache). Keeping them together means one
    # file to transfer/clear, and matches stay atomic with the blocks.
    create_match_meta_query = "CREATE TABLE IF NOT EXISTS match_meta (key TEXT PRIMARY KEY, value TEXT)"
    create_match_manifest_query = (
        "CREATE TABLE IF NOT EXISTS match_manifest (path TEXT NOT NULL, mtime_ns INTEGER NOT NULL, "
        "is_ref INTEGER NOT NULL, PRIMARY KEY (path, mtime_ns, is_ref))"
    )
    create_match_matches_query = (
        "CREATE TABLE IF NOT EXISTS match_matches (path_a TEXT NOT NULL, mtime_a INTEGER NOT NULL, "
        "is_ref_a INTEGER NOT NULL, path_b TEXT NOT NULL, mtime_b INTEGER NOT NULL, "
        "is_ref_b INTEGER NOT NULL, percentage INTEGER NOT NULL, "
        "PRIMARY KEY (path_a, mtime_a, is_ref_a, path_b, mtime_b, is_ref_b))"
    )
    drop_match_queries = (
        "DROP TABLE IF EXISTS match_meta",
        "DROP TABLE IF EXISTS match_manifest",
        "DROP TABLE IF EXISTS match_matches",
    )

    def __init__(self, db=MEMORY_DB, readonly=False):
        self.dbname = db
        self.readonly = readonly
        self.con = None
        self._create_con()

    def __contains__(self, key):
        sql = "select count(*) from pictures where path = ?"
        result = self.con.execute(sql, [_canonical_path(key)]).fetchall()
        return result[0][0] > 0

    def __delitem__(self, key):
        if key not in self:
            raise KeyError(key)
        sql = "delete from pictures where path = ?"
        self.con.execute(sql, [_canonical_path(key)])

    # Optimized
    def __getitem__(self, key):
        if isinstance(key, int):
            sql = (
                "select blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
                "from pictures "
                "where rowid = ?"
            )
        else:
            sql = (
                "select blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
                "from pictures "
                "where path = ?"
            )
        blocks = self.con.execute(sql, [key if isinstance(key, int) else _canonical_path(key)]).fetchone()
        if blocks:
            result = [bytes_to_colors(block) for block in blocks]
            return result
        else:
            raise KeyError(key)

    def get_raw(self, key):
        """Return packed block bytes for ``key`` without tuple conversion."""
        if isinstance(key, int):
            sql = (
                "select blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
                "from pictures where rowid = ?"
            )
        else:
            sql = (
                "select blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
                "from pictures where path = ?"
            )
        blocks = self.con.execute(sql, [key if isinstance(key, int) else _canonical_path(key)]).fetchone()
        if blocks:
            return tuple(block or b"" for block in blocks)
        raise KeyError(key)

    def __iter__(self):
        sql = "select path from pictures"
        result = self.con.execute(sql)
        return (row[0] for row in result)

    def __len__(self):
        sql = "select count(*) from pictures"
        result = self.con.execute(sql).fetchall()
        return result[0][0]

    def __setitem__(self, path_str, blocks):
        if self.readonly:
            raise sqlite.OperationalError("attempt to write a readonly database")
        path_str = _canonical_path(path_str)
        blocks = [colors_to_bytes(block) for block in blocks]
        try:
            mtime = os.stat(path_str).st_mtime_ns
        except OSError:
            mtime = 0
        if path_str in self:
            sql = (
                "update pictures set blocks = ?, blocks2 = ?, blocks3 = ?, blocks4 = ?, blocks5 = ?, blocks6 = ?, "
                "blocks7 = ?, blocks8 = ?, mtime_ns = ? "
                "where path = ?"
            )
        else:
            sql = (
                "insert into pictures(blocks,blocks2,blocks3,blocks4,blocks5,blocks6,blocks7,blocks8,mtime_ns,path) "
                "values(?,?,?,?,?,?,?,?,?,?)"
            )
        try:
            self.con.execute(sql, blocks + [mtime, path_str])
        except sqlite.OperationalError:
            logging.warning("Picture cache could not set value")
        except sqlite.DatabaseError as e:
            logging.warning("DatabaseError while setting picture cache value: %s", sanitize_log_text(e))

    def _create_con(self, second_try=False):
        if self.readonly and self.dbname != MEMORY_DB:
            uri = Path(self.dbname).resolve().as_uri() + "?mode=ro"
            self.con = sqlite.connect(uri, uri=True, isolation_level=None)
            return
        try:
            self.con = sqlite.connect(self.dbname, isolation_level=None)
            self._check_upgrade()
        except sqlite.DatabaseError as e:  # corrupted db
            if second_try:
                raise  # Something really strange is happening
            logging.warning("Could not create picture cache: %s", sanitize_log_text(e))
            self.con.close()
            os.remove(self.dbname)
            self._create_con(second_try=True)

    def _vacuum(self):
        try:
            self.con.execute("VACUUM")
        except sqlite.DatabaseError as e:
            logging.warning("Picture cache vacuum failed: %s", sanitize_log_text(e))

    def _check_upgrade(self) -> None:
        vacuum = False
        with self.con as conn:
            has_schema = conn.execute(
                "SELECT NAME FROM sqlite_master WHERE type='table' AND name='schema_version'"
            ).fetchall()
            version = None
            if has_schema:
                row = conn.execute("SELECT version FROM schema_version ORDER BY version DESC").fetchone()
                if row:
                    version = row[0]
            else:
                conn.execute("CREATE TABLE schema_version (version int PRIMARY KEY, description TEXT)")
            if version == self.schema_version:
                # Older builds can recreate pictures without updating schema_version.
                # Check the actual table before trusting the version marker.
                try:
                    # WHERE 1=0 validates column names without reading any cached rows.
                    conn.execute(
                        "SELECT path, mtime_ns, blocks, blocks2, blocks3, blocks4, blocks5, "
                        "blocks6, blocks7, blocks8 FROM pictures WHERE 1=0"
                    )
                except sqlite.OperationalError:
                    version = None
            if version == 3 and self.schema_version != version:
                # Schema 3 stored all eight orientation grids (blocks2..blocks8)
                # when rotated matching was enabled. Later schemas store only
                # the upright grid and derive variants at match time, so keep
                # the existing rows and clear the rotated slots instead of
                # discarding the whole cache.
                has_pictures = conn.execute(
                    "SELECT NAME FROM sqlite_master WHERE type='table' AND name='pictures'"
                ).fetchall()
                if has_pictures:
                    conn.execute(
                        "UPDATE pictures SET blocks2 = CAST(x'' AS BLOB), blocks3 = CAST(x'' AS BLOB), "
                        "blocks4 = CAST(x'' AS BLOB), blocks5 = CAST(x'' AS BLOB), blocks6 = CAST(x'' AS BLOB), "
                        "blocks7 = CAST(x'' AS BLOB), blocks8 = CAST(x'' AS BLOB)"
                    )
                conn.execute(
                    SCHEMA_VERSION_INSERT,
                    {"version": self.schema_version, "description": self.schema_version_description},
                )
                vacuum = True
            elif version == 4 and self.schema_version != version:
                # Schema 5 only adds the match-result tables; picture rows
                # carry over unchanged.
                conn.execute(
                    SCHEMA_VERSION_INSERT,
                    {"version": self.schema_version, "description": self.schema_version_description},
                )
            elif version != self.schema_version:
                conn.execute(self.drop_table_query)
                for drop_query in self.drop_match_queries:
                    conn.execute(drop_query)
                vacuum = True
                conn.execute(
                    SCHEMA_VERSION_INSERT,
                    {"version": self.schema_version, "description": self.schema_version_description},
                )
            conn.execute(self.create_table_query)
            conn.execute(self.create_index_query)
            conn.execute(self.create_match_meta_query)
            conn.execute(self.create_match_manifest_query)
            conn.execute(self.create_match_matches_query)
        if vacuum:
            # Reclaim pages freed by dropping/clearing rotated slots so the
            # file does not keep carrying the old rows alongside new ones.
            self._vacuum()

    def clear(self):
        self.close()
        if self.dbname != MEMORY_DB:
            os.remove(self.dbname)
        self._create_con()

    def close(self):
        if self.con is not None:
            self.con.close()
        self.con = None

    def begin(self):
        """Begin an explicit transaction for batching cache writes."""
        if self.readonly:
            raise sqlite.OperationalError("attempt to write a readonly database")
        if self.con is not None and not self.con.in_transaction:
            self.con.execute("BEGIN")

    def commit(self):
        """Commit the current explicit transaction, if any."""
        if self.con is not None and self.con.in_transaction:
            self.con.commit()

    def filter(self, func):
        to_delete = [key for key in self if not func(key)]
        for key in to_delete:
            del self[key]

    def get_id(self, path):
        sql = "select rowid from pictures where path = ?"
        result = self.con.execute(sql, [_canonical_path(path)]).fetchone()
        if result:
            return result[0]
        else:
            raise ValueError(path)

    def get_multiple(self, rowids):
        ids = sorted(set(rowids))
        for start in range(0, len(ids), _SQLITE_MAX_VARS):
            chunk = ids[start : start + _SQLITE_MAX_VARS]
            placeholders = ",".join("?" * len(chunk))
            sql = (
                "select rowid, blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
                f"from pictures where rowid in ({placeholders}) order by rowid"
            )
            for rowid, *blocks in self.con.execute(sql, chunk):
                yield rowid, [bytes_to_colors(block) for block in blocks]

    def get_incomplete_paths(self):
        """Return paths missing any packed block slot (e.g. upright-only rows)."""
        sql = (
            "select path from pictures where coalesce(length(blocks), 0) = 0 "
            "or coalesce(length(blocks2), 0) = 0 or coalesce(length(blocks3), 0) = 0 "
            "or coalesce(length(blocks4), 0) = 0 or coalesce(length(blocks5), 0) = 0 "
            "or coalesce(length(blocks6), 0) = 0 or coalesce(length(blocks7), 0) = 0 "
            "or coalesce(length(blocks8), 0) = 0"
        )
        return {_canonical_path(row[0]) for row in self.con.execute(sql)}

    def get_multiple_raw(self, rowids):
        """Return packed block bytes without converting them to Python tuples."""
        rowids = list(rowids)
        if not rowids:
            return iter(())
        ids = ",".join(map(str, rowids))
        sql = (
            "select rowid, blocks, blocks2, blocks3, blocks4, blocks5, blocks6, blocks7, blocks8 "
            f"from pictures where rowid in ({ids})"
        )
        cur = self.con.execute(sql)

        def rows():
            for row in cur:
                yield row[0], tuple(block or b"" for block in row[1:])

        return rows()

    def _classify_purge_row(self, rowid, path_str, mtime_ns, seen):
        """Return (delete, canonicalize) for one cache row."""
        if not mtime_ns or not op.exists(path_str):
            return True, None
        try:
            picture_mtime = os.stat(path_str).st_mtime_ns
        except OSError:
            return True, None
        if picture_mtime != mtime_ns:
            return True, None
        # Not outdated. Requiring an exact match also catches a different
        # file reusing an old path after a rename preserved its older mtime.
        canonical = _canonical_path(path_str)
        if canonical in seen:
            # Duplicate row for the same file under a different path
            # spelling (for example through a symlink); keep one copy.
            return True, None
        seen.add(canonical)
        if canonical != path_str:
            return False, (canonical, rowid)
        return False, None

    def purge_outdated(self):
        """Go through the cache and purge outdated records.

        A record is outdated if the picture doesn't exist or if its mtime is greater than the one in
        the db.
        """
        todelete = []
        tocanonicalize = []
        seen = set()
        sql = "select rowid, path, mtime_ns from pictures"
        cur = self.con.execute(sql)
        for rowid, path_str, mtime_ns in cur:
            delete, canonicalize = self._classify_purge_row(rowid, path_str, mtime_ns, seen)
            if delete:
                todelete.append(rowid)
            elif canonicalize is not None:
                tocanonicalize.append(canonicalize)
        if todelete:
            with self.con:
                self.con.execute("BEGIN")
                self.con.executemany("DELETE FROM pictures WHERE rowid = ?", [(rowid,) for rowid in todelete])
        for canonical, rowid in tocanonicalize:
            self.con.execute("update pictures set path = ? where rowid = ?", (canonical, rowid))
        if len(todelete) >= 100:
            # Reclaim space freed by a mass invalidation (for example a
            # transferred cache whose entries no longer match) so the file
            # does not keep growing alongside the re-analyzed rows.
            self._vacuum()
