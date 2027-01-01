# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2016 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import logging
import os.path as op
import re
import time
from collections import defaultdict, namedtuple

from dupeguru.core import engine
from dupeguru.hscommon.jobprogress import job
from dupeguru.hscommon.trans import tr
from dupeguru.hscommon.util import dedupe, get_file_ext, rem_file_ext

# It's quite ugly to have scan types from all editions all put in the same class, but because there's
# there will be some nasty bugs popping up (ScanType is used in core when in should exclusively be
# used in core_*). One day I'll clean this up.


class ScanType:
    FILENAME = 0
    FIELDS = 1
    FIELDSNOORDER = 2
    TAG = 3
    FOLDERS = 4
    CONTENTS = 5

    # PE
    FUZZYBLOCK = 10
    EXIFTIMESTAMP = 11


ScanOption = namedtuple("ScanOption", "scan_type label")

SCANNABLE_TAGS = ["track", "artist", "album", "title", "genre", "year"]

RE_DIGIT_ENDING = re.compile(r"\d+|\(\d+\)|\[\d+\]|{\d+}")


def is_same_with_digit(name, refname):
    # Returns True if name is the same as refname, but with digits (with brackets or not) at the end
    if not name.startswith(refname):
        return False
    end = name[len(refname) :].strip()
    return RE_DIGIT_ENDING.match(end) is not None


def remove_dupe_paths(files):
    # Returns files with duplicates-by-path removed. Files with the exact same path are considered
    # duplicates and only the first file to have a path is kept. In certain cases, we have files
    # that have the same path, but not with the same case, that's why we normalize. However, we also
    # have case-sensitive filesystems, and in those, we don't want to falsely remove duplicates,
    # that's why we have a `samefile` mechanism.
    result = []
    path2file = {}
    for f in files:
        normalized = str(f.path).lower()
        if normalized in path2file:
            try:
                if op.samefile(str(f.path), str(path2file[normalized].path)):
                    continue  # same file, it's a dupe
                else:
                    pass  # We don't treat them as dupes
            except OSError:
                continue  # File doesn't exist? Well, treat them as dupes
        else:
            path2file[normalized] = f
        result.append(f)
    return result


class Scanner:
    profile_scan = False

    def __init__(self):
        self.discarded_file_count = 0

    def _getmatches(self, files, j):
        if (
            self.size_threshold
            or self.large_size_threshold
            or self.scan_type
            in {
                ScanType.CONTENTS,
                ScanType.FOLDERS,
            }
        ):
            j = j.start_subjob([2, 8])
            if self.size_threshold:
                files = [f for f in files if f.size >= self.size_threshold]
            if self.large_size_threshold:
                files = [f for f in files if f.size <= self.large_size_threshold]
        if self.scan_type in {ScanType.CONTENTS, ScanType.FOLDERS}:
            return engine.getmatches_by_contents(files, bigsize=self.big_file_size_threshold, j=j)
        else:
            j = j.start_subjob([2, 8])
            kw = {}
            kw["match_similar_words"] = self.match_similar_words
            kw["weight_words"] = self.word_weighting
            kw["min_match_percentage"] = self.min_match_percentage
            if self.scan_type == ScanType.FIELDSNOORDER:
                self.scan_type = ScanType.FIELDS
                kw["no_field_order"] = True
            func = {
                ScanType.FILENAME: lambda f: engine.getwords(rem_file_ext(f.name)),
                ScanType.FIELDS: lambda f: engine.getfields(rem_file_ext(f.name)),
                ScanType.TAG: lambda f: [
                    engine.getwords(str(getattr(f, attrname)))
                    for attrname in SCANNABLE_TAGS
                    if attrname in self.scanned_tags
                ],
            }[self.scan_type]
            for index, f in enumerate(j.iter_with_progress(files, tr("Read metadata of %d/%d files")), start=1):
                logging.debug("Reading metadata of file #%d", index)
                f.words = func(f)
            return engine.getmatches(files, j=j, **kw)

    @staticmethod
    def _key_func(dupe):
        return -dupe.size

    @staticmethod
    def _tie_breaker(ref, dupe):
        refname = rem_file_ext(ref.name).lower()
        dupename = rem_file_ext(dupe.name).lower()
        if "copy" in dupename:
            return False
        if "copy" in refname:
            return True
        if is_same_with_digit(dupename, refname):
            return False
        if is_same_with_digit(refname, dupename):
            return True
        return len(dupe.path.parts) > len(ref.path.parts)

    @staticmethod
    def get_scan_options():
        """Returns a list of scanning options for this scanner.

        Returns a list of ``ScanOption``.
        """
        raise NotImplementedError()

    def _partition_exact_files(self, files, ignore_list):
        if not ignore_list:
            return [files]
        paths = {str(f.path) for f in files}
        ignored = defaultdict(set)
        for first, second in ignore_list:
            if first in paths and second in paths:
                ignored[first].add(second)
                ignored[second].add(first)
        if not ignored:
            return [files]
        partitions = []
        nonrefs = sorted((f for f in files if not f.is_ref), key=lambda f: str(f.path))
        refs = sorted((f for f in files if f.is_ref), key=lambda f: str(f.path))
        for f in nonrefs:
            Scanner._add_nonref_to_exact_partition(f, ignored.get(str(f.path), set()), partitions)
        self._assign_refs_to_exact_partitions(refs, ignored, partitions)
        return partitions

    @staticmethod
    def _add_nonref_to_exact_partition(f, conflicts, partitions):
        for partition in partitions:
            if not any(str(other.path) in conflicts for other in partition):
                partition.append(f)
                return
        partitions.append([f])

    def _iter_refs_by_preference(self, refs):
        remaining = sorted(refs, key=lambda f: str(f.path))
        while remaining:
            selected_ref = remaining[0]
            for candidate in remaining[1:]:
                if self._tie_breaker(selected_ref, candidate):
                    selected_ref = candidate
            remaining.remove(selected_ref)
            yield selected_ref

    @staticmethod
    def _apply_reference_assignment_path(start, partition_index, ref, parent_ref, parent_partition, assignments):
        current_partition = partition_index
        current_ref = ref
        while True:
            assignments[current_partition] = current_ref
            if current_ref is start:
                break
            previous_partition = parent_ref[current_ref]
            previous_ref = parent_partition[previous_partition]
            current_partition = previous_partition
            current_ref = previous_ref

    @staticmethod
    def _augment_reference_assignment(start, compatible, assignments):
        parent_ref = {start: None}
        parent_partition = {}
        seen_partitions = set()
        seen_refs = {start}

        def candidates_for(ref):
            return iter(sorted(compatible[ref], key=lambda index: index in assignments))

        stack = [(start, candidates_for(start))]
        while stack:
            ref, candidates = stack[-1]
            try:
                partition_index = next(candidates)
            except StopIteration:
                stack.pop()
                continue
            if partition_index in seen_partitions:
                continue
            seen_partitions.add(partition_index)
            parent_partition[partition_index] = ref
            occupant = assignments.get(partition_index)
            if occupant is None:
                Scanner._apply_reference_assignment_path(
                    start, partition_index, ref, parent_ref, parent_partition, assignments
                )
                return True
            if occupant not in seen_refs:
                seen_refs.add(occupant)
                parent_ref[occupant] = partition_index
                stack.append((occupant, candidates_for(occupant)))
        return False

    def _assign_refs_by_preference(self, refs, compatible, assignments, target_count, skipped_refs=frozenset()):
        ref_iterator = self._iter_refs_by_preference(refs)
        while len(assignments) < target_count:
            try:
                ref = next(ref_iterator)
            except StopIteration:
                break
            if ref not in skipped_refs and compatible[ref]:
                self._augment_reference_assignment(ref, compatible, assignments)

    def _assign_refs_to_exact_partitions(self, refs, ignored, partitions):
        compatible = {}
        for ref in refs:
            conflicts = ignored.get(str(ref.path), set())
            compatible[ref] = [
                index
                for index, partition in enumerate(partitions)
                if not any(str(other.path) in conflicts for other in partition)
            ]
        eligible_refs = [ref for ref in refs if compatible[ref]]
        assignments = {}
        singleton_indexes = {index for index, partition in enumerate(partitions) if len(partition) == 1}
        singleton_compatible = {
            ref: [index for index in compatible[ref] if index in singleton_indexes] for ref in eligible_refs
        }
        # Reference-only groups are unactionable, and one reference per partition is enough. Singleton
        # partitions need a reference to remain visible, so cover them before adding references to
        # partitions that already contain duplicate normal files. The augmenting search is iterative
        # so large ignore-partitioned scans can't hit recursion limits. Preference selection is lazy:
        # once every partition has a reference, the remaining references don't need to be ranked.
        if singleton_indexes:
            self._assign_refs_by_preference(eligible_refs, singleton_compatible, assignments, len(singleton_indexes))
        assigned_refs = set(assignments.values())
        self._assign_refs_by_preference(eligible_refs, compatible, assignments, len(partitions), assigned_refs)
        for index, ref in assignments.items():
            partitions[index].append(ref)

    def _limit_ref_files(self, files):
        refs = [f for f in files if f.is_ref]
        nonrefs = [f for f in files if not f.is_ref]
        if len(refs) > 1 and nonrefs:
            # Ref-ref matches are intentionally absent in the legacy pair representation, so only
            # one reference file can join a mixed exact group. Pick it deterministically.
            ordered_refs = sorted(refs, key=lambda f: str(f.path))
            selected_ref = ordered_refs[0]
            for candidate in ordered_refs[1:]:
                if self._tie_breaker(selected_ref, candidate):
                    selected_ref = candidate
            return [selected_ref] + nonrefs
        return files

    def _exact_file_partitions(self, group):
        group_files = list(group)
        if self.include_exists_check:
            # Files can disappear while their contents are being hashed.
            group_files = [f for f in group_files if f.exists()]
        if self.mix_file_kind:
            return [group_files]
        files_by_extension = defaultdict(list)
        for f in group_files:
            files_by_extension[get_file_ext(f.name)].append(f)
        return list(files_by_extension.values())

    def _split_exact_groups(self, groups, ignore_list):
        result = []
        for group in groups:
            for file_partition in self._exact_file_partitions(group):
                for files in self._partition_exact_files(file_partition, ignore_list):
                    files = self._limit_ref_files(files)
                    if len(files) > 1:
                        result.append(engine.Group.from_exact_duplicates(files, group.exact_match_percentage))
        return result

    def get_dupe_groups(self, files, ignore_list=None, j=job.nulljob):
        for f in (f for f in files if not hasattr(f, "is_ref")):
            f.is_ref = False
        files = remove_dupe_paths(files)
        logging.info("Getting matches. Scan type: %d", self.scan_type)
        matches_started = time.perf_counter()
        if self.scan_type == ScanType.CONTENTS:
            scan_job = j.start_subjob([2, 8])
            if self.size_threshold:
                files = [f for f in files if f.size >= self.size_threshold]
            if self.large_size_threshold:
                files = [f for f in files if f.size <= self.large_size_threshold]
            if self.include_exists_check:
                files = [f for f in files if f.exists()]
            groups = engine.getgroups_by_contents(files, bigsize=self.big_file_size_threshold, j=scan_job)
            matching_seconds = time.perf_counter() - matches_started
            logging.info(
                "Found %d files in %d exact duplicate groups in %.2fs",
                sum(len(g) for g in groups),
                len(groups),
                matching_seconds,
            )
            j.set_progress(100, tr("Almost done! Fiddling with results..."))
            grouping_started = time.perf_counter()
            groups = self._split_exact_groups(groups, ignore_list)
            # Exact scans can't have discarded matches.
            self.discarded_file_count = 0
        else:
            matches = self._getmatches(files, j)
            matching_seconds = time.perf_counter() - matches_started
            logging.info("Found %d matches in %.2fs", len(matches), matching_seconds)
            j.set_progress(100, tr("Almost done! Fiddling with results..."))
            grouping_started = time.perf_counter()
            # In removing what we call here "false matches", we first want to remove, if we scan by
            # folders, we want to remove folder matches for which the parent is also in a match (they're
            # "duplicated duplicates if you will). Then, we also don't want mixed file kinds if the
            # option isn't enabled, we want matches for which both files exist and, lastly, we don't
            # want matches with both files as ref.
            if self.scan_type == ScanType.FOLDERS and matches:
                allpath = {m.first.path for m in matches}
                allpath |= {m.second.path for m in matches}
                sortedpaths = sorted(allpath)
                toremove = set()
                last_parent_path = sortedpaths[0]
                for p in sortedpaths[1:]:
                    if last_parent_path in p.parents:
                        toremove.add(p)
                    else:
                        last_parent_path = p
                matches = [m for m in matches if m.first.path not in toremove or m.second.path not in toremove]
            if not self.mix_file_kind:
                matches = [m for m in matches if get_file_ext(m.first.name) == get_file_ext(m.second.name)]
            if self.include_exists_check:
                matches = [m for m in matches if m.first.exists() and m.second.exists()]
            matches = [m for m in matches if not (m.first.is_ref and m.second.is_ref)]
            if ignore_list:
                matches = [m for m in matches if not ignore_list.are_ignored(str(m.first.path), str(m.second.path))]
            logging.info("Grouping matches")
            groups = engine.get_groups(matches)
            if self.scan_type in {
                ScanType.FILENAME,
                ScanType.FIELDS,
                ScanType.FIELDSNOORDER,
                ScanType.TAG,
            }:
                matched_files = dedupe([m.first for m in matches] + [m.second for m in matches])
                self.discarded_file_count = len(matched_files) - sum(len(g) for g in groups)
            else:
                # Ticket #195
                # To speed up the scan, we don't bother comparing contents of files that are both ref
                # files. However, this messes up "discarded" counting because there's a missing match
                # in cases where we end up with a dupe group anyway (with a non-ref file). Because it's
                # impossible to have discarded matches in exact dupe scans, we simply set it at 0, thus
                # bypassing our tricky problem.
                # Also, although ScanType.FuzzyBlock is not always doing exact comparisons, we also
                # bypass ref comparison, thus messing up with our "discarded" count. So we're
                # effectively disabling the "discarded" feature in PE, but it's better than falsely
                # reporting discarded matches.
                self.discarded_file_count = 0
        groups = [g for g in groups if any(not f.is_ref for f in g)]
        grouping_seconds = time.perf_counter() - grouping_started
        logging.info("Created %d groups in %.2fs", len(groups), grouping_seconds)
        for g in groups:
            # Matches come in an order that can change from run to run (contents scans collect
            # files in sets), and files that tie on every rule below keep that order. Putting each
            # group in path order first makes the reference of such files the same in every scan:
            # the first of them by path.
            g.prioritize(lambda f: str(f.path))
            g.prioritize(self._key_func, self._tie_breaker)
        return groups

    match_similar_words = False
    min_match_percentage = 80
    mix_file_kind = True
    scan_type = ScanType.FILENAME
    scanned_tags = {"artist", "title"}
    size_threshold = 0
    large_size_threshold = 0
    big_file_size_threshold = 0
    word_weighting = False
    include_exists_check = True
