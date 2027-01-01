# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License for more details.

"""Persistent cache of picture-match results between scans.

The match-result tables live in the same database files as the picture
blocks (``cached_pictures.db`` / ``cached_pictures_draft.db``, tables
``match_meta``/``match_manifest``/``match_matches``), so transferring or
clearing the picture cache transfers or clears matches with it. This
module caches which picture pairs matched in a completed scan, together
with a manifest of the pictures (canonical path + ``mtime_ns`` + reference
flag) that took part in that scan. On a later scan with the same settings
(fingerprint), pairs whose pictures are both unchanged from the manifest
are known: they either appear in the stored matches or they were compared
and did not match. Only pairs involving a new or changed picture need to
be recomputed, which makes re-scans of mostly static libraries much
cheaper.
"""

import logging
import os
import sqlite3
from pathlib import Path

from dupeguru.core.pe.cache_sqlite import SqliteCache
from dupeguru.hscommon.util import sanitize_log_text


def _canonical_pair(key_a, key_b):
    return (key_a, key_b) if key_a <= key_b else (key_b, key_a)


class MatchCache:
    """Match-manifest store inside a picture-cache database file."""

    def __init__(self, path):
        self.path = path
        self.fingerprint = None
        self.manifest = set()
        self.matches = []

    def load(self, fingerprint):
        """Load manifest/matches if the stored fingerprint matches.

        Returns True when a usable cache was loaded. Any problem (missing
        file/tables, different settings) leaves the cache empty, which
        simply means the next scan compares everything again.
        """
        if not self.path or not os.path.isfile(self.path):
            return False
        try:
            conn = sqlite3.connect(Path(self.path).resolve().as_uri() + "?mode=ro", uri=True)
            try:
                row = conn.execute("SELECT value FROM match_meta WHERE key = 'fingerprint'").fetchone()
                if row is None or row[0] != fingerprint:
                    return False
                self.manifest = {
                    (path, mtime_ns, is_ref)
                    for path, mtime_ns, is_ref in conn.execute("SELECT path, mtime_ns, is_ref FROM match_manifest")
                }
                self.matches = [
                    ((path_a, mtime_a, is_ref_a), (path_b, mtime_b, is_ref_b), percentage)
                    for path_a, mtime_a, is_ref_a, path_b, mtime_b, is_ref_b, percentage in conn.execute(
                        "SELECT path_a, mtime_a, is_ref_a, path_b, mtime_b, is_ref_b, percentage FROM match_matches"
                    )
                ]
            finally:
                conn.close()
        except sqlite3.Error as e:
            logging.warning("Picture match cache could not be read (%s)", sanitize_log_text(e))
            return False
        self.fingerprint = fingerprint
        return True

    def save(self, fingerprint, manifest_keys, match_triples):
        """Replace the stored manifest/matches. Returns True on success.

        The database file is shared with the picture blocks, so on failure
        we never delete it; the scan simply recomputes matches next time.
        """
        if not self.path:
            return False
        try:
            conn = sqlite3.connect(self.path, isolation_level=None)
            try:
                conn.execute(SqliteCache.create_match_meta_query)
                conn.execute(SqliteCache.create_match_manifest_query)
                conn.execute(SqliteCache.create_match_matches_query)
                conn.execute("BEGIN")
                try:
                    conn.execute("DELETE FROM match_meta")
                    conn.execute("DELETE FROM match_manifest")
                    conn.execute("DELETE FROM match_matches")
                    conn.execute("INSERT INTO match_meta VALUES ('fingerprint', ?)", (fingerprint,))
                    conn.executemany(
                        "INSERT OR IGNORE INTO match_manifest VALUES (?, ?, ?)",
                        sorted(set(manifest_keys)),
                    )
                    canonical = {}
                    for key_a, key_b, percentage in match_triples:
                        if key_a == key_b:
                            continue
                        pair = _canonical_pair(key_a, key_b)
                        if pair not in canonical or percentage > canonical[pair]:
                            canonical[pair] = percentage
                    conn.executemany(
                        "INSERT OR IGNORE INTO match_matches VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [
                            (key_a[0], key_a[1], key_a[2], key_b[0], key_b[1], key_b[2], percentage)
                            for (key_a, key_b), percentage in sorted(canonical.items())
                        ],
                    )
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()
        except (OSError, sqlite3.Error) as e:
            logging.warning("Picture match cache could not be written (%s)", sanitize_log_text(e))
            return False
        return True
