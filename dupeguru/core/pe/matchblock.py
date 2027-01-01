# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2007 Virgil Dupras
# SPDX-FileCopyrightText: 2015 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import logging
import math
import multiprocessing
import os
import time
from itertools import combinations

from PIL import Image

from dupeguru.core.engine import Match
from dupeguru.core.fs import NOT_SET
from dupeguru.core.pe import image
from dupeguru.core.pe.block import compare_packed
from dupeguru.core.pe.cache_sqlite import SqliteCache
from dupeguru.core.pe.match_cache import MatchCache
from dupeguru.hscommon.jobprogress import job
from dupeguru.hscommon.trans import tr
from dupeguru.hscommon.util import extract, iterconsume, sanitize_log_text

# OPTIMIZATION NOTES:
# The bottleneck of the matching phase is CPU, which is why we use multiprocessing. However, another
# bottleneck that shows up when a lot of pictures are involved is Disk IO's because blocks
# constantly have to be read from disks by subprocesses. This problem is especially big on CPUs
# with a lot of cores. Therefore, we must minimize Disk IOs. The best way to achieve that is to
# separate the files to scan in "chunks" and it's by chunk that blocks are read in memory and
# compared to each other. Each file in a chunk has to be compared to each other, of course, but also
# to files in other chunks. So chunkifying doesn't save us any actual comparison, but the advantage
# is that instead of reading blocks from disk number_of_files**2 times, we read it
# number_of_files*number_of_chunks times.
# Determining the right chunk size is tricky, because if it's too big, too many blocks will be in
# memory at the same time and we might end up with memory trashing, which is awfully slow. So,
# because our *real* bottleneck is CPU, the chunk size must simply be enough so that the CPU isn't
# starved by Disk IOs.

BLOCK_COUNT_PER_SIDE = 15
DEFAULT_CHUNK_SIZE = 1000
MIN_CHUNK_SIZE = 100
PAUSE_POLL_INTERVAL = 0.1
CACHE_COMMIT_INTERVAL = 500

# Worker processes inherit this event via the Pool initializer. The main
# process sets it while the job is paused so that workers stop taking and
# executing new tasks.
_worker_pause_event = None

# Enough so that we're sure that the main thread will not wait after a result.get() call
# cpucount+1 should be enough to be sure that the spawned process will not wait after the results
# collection made by the main process.
try:
    RESULTS_QUEUE_LIMIT = multiprocessing.cpu_count() + 1
except Exception:
    # I had an IOError on app launch once. It seems to be a freak occurrence. In any case, we want
    # the app to launch, so let's just put an arbitrary value.
    logging.warning("Had problems to determine cpu count on launch.")
    RESULTS_QUEUE_LIMIT = 8


def get_cache(cache_path, readonly=False):
    return SqliteCache(cache_path, readonly=readonly)


def _cache_key(path_str):
    return os.path.realpath(str(path_str))


ROTATION_OFF = 0
ROTATION_90 = 1
ROTATION_180 = 2
ROTATION_ALL = 3

# Cache slots (1-based orientations in image._ORIENTATION_TRANSPOSE) compared
# for each rotation mode. True rotations are 1 (0°), 3 (180°), 6 and 8 (±90°);
# the remaining slots are mirrored variants.
_ROTATION_SLOTS = {
    ROTATION_OFF: (0,),
    ROTATION_90: (0, 5, 7),
    ROTATION_180: (0, 2, 5, 7),
    ROTATION_ALL: tuple(range(8)),
}


def _rotation_mode(match_rotated=False, match_rotation=None):
    """Resolve a rotation setting to a mode int (0=off, 1=±90°, 2=180°, 3=all).

    ``match_rotated`` keeps its legacy meaning: True allowed all eight
    orientations. ``match_rotation`` (int mode or "off"/"90"/"180"/"all")
    takes precedence when given.
    """
    value = match_rotation if match_rotation is not None else match_rotated
    if value is True:
        return ROTATION_ALL
    if value is False or value is None:
        return ROTATION_OFF
    if isinstance(value, str):
        return {
            "off": ROTATION_OFF,
            "none": ROTATION_OFF,
            "90": ROTATION_90,
            "±90": ROTATION_90,
            "180": ROTATION_180,
            "all": ROTATION_ALL,
            "360": ROTATION_ALL,
        }.get(value.strip().lower(), ROTATION_OFF)
    try:
        mode = int(value)
    except (TypeError, ValueError):
        return ROTATION_OFF
    return min(ROTATION_ALL, max(ROTATION_OFF, mode))


def _match_cache_fingerprint(threshold, match_scaled, mode, jpeg_downscale):
    return "|".join(
        [
            "v1",
            f"block_schema={SqliteCache.schema_version}",
            f"threshold={threshold}",
            f"scaled={int(bool(match_scaled))}",
            f"rotation={mode}",
            f"downscale={int(bool(jpeg_downscale))}",
            f"block_count={BLOCK_COUNT_PER_SIDE}",
        ]
    )


def _picture_match_key(picture):
    try:
        mtime_ns = os.stat(picture.unicode_path).st_mtime_ns
    except (AttributeError, OSError):
        return None
    # is_ref is part of the key: ref/ref pairs are skipped by the matcher,
    # so changing a folder's state must recompute pairs involving it.
    return (_cache_key(picture.unicode_path), mtime_ns, 1 if getattr(picture, "is_ref", False) else 0)


def _init_worker(pause_event=None):
    global _worker_pause_event
    _worker_pause_event = pause_event


def _wait_if_paused():
    event = _worker_pause_event
    if event is None:
        return
    while event.is_set():
        # Event.wait() returns immediately while the event is set, so polling
        # with sleep is required to actually suspend the worker's CPU time.
        time.sleep(PAUSE_POLL_INTERVAL)


def _get_process_count(task_count, max_workers=0):
    if task_count <= 1:
        return 1
    available = multiprocessing.cpu_count()
    try:
        limit = int(max_workers)
    except (TypeError, ValueError):
        limit = 0
    if limit > 0:
        available = min(available, limit)
    return max(1, min(available, task_count))


def _prepare_picture(payload):
    index, path_str, with_dimensions, needs_blocks, match_rotated, jpeg_downscale = payload
    _wait_if_paused()
    extension = str(path_str).rsplit(".", 1)[-1].lower() if "." in str(path_str) else ""
    started = time.perf_counter()
    try:
        dimensions, blocks = image.get_picture_analysis(
            path_str,
            BLOCK_COUNT_PER_SIDE,
            with_dimensions=with_dimensions,
            needs_blocks=needs_blocks,
            match_rotated=match_rotated,
            jpeg_downscale=jpeg_downscale,
        )
        return index, dimensions, blocks, None, time.perf_counter() - started, extension
    except MemoryError as e:
        return index, None, None, ("memory", str(e)), time.perf_counter() - started, extension
    except (OSError, ValueError) as e:
        return (
            index,
            None,
            None,
            ("error", sanitize_log_text(str(e))),
            time.perf_counter() - started,
            extension,
        )


class _PrepareState:
    def __init__(self, pictures, cache, j, total, desc_format):
        self.pictures = pictures
        self.cache = cache
        self.j = j
        self.total = total
        self.desc_format = desc_format
        self.prepared_indices = set()
        self.decode_seconds_by_format = {}
        self.processed = 0
        self.cache_write_seconds = 0.0
        self.cache_commit_seconds = 0.0
        self.cache_commits = 0
        self.analyzed_count = 0
        self.error_count = 0
        self.cached_count = 0
        self.dimension_only_count = 0
        self.in_cache_transaction = False
        self.pending_cache_writes = 0

    def handle_result(self, result):
        index, dimensions, blocks, error, decode_seconds, extension = result
        if decode_seconds:
            self.decode_seconds_by_format[extension] = (
                self.decode_seconds_by_format.get(extension, 0.0) + decode_seconds
            )
        picture = self.pictures[index]
        if error is not None:
            self._handle_error(index, picture, error)
        else:
            self._handle_success(index, picture, dimensions, blocks)
        self.processed += 1
        self.j.add_progress(1, self.desc_format % (self.processed, self.total))

    def _handle_error(self, index, picture, error):
        self.error_count += 1
        kind, message = error
        if kind == "memory":
            logging.warning(
                "Ran out of memory while reading picture #%d of size %d",
                index + 1,
                picture.size,
            )
            if picture.size < 10 * 1024 * 1024:
                raise MemoryError(message)
        else:
            logging.warning("%s", sanitize_log_text(message))

    def _handle_success(self, index, picture, dimensions, blocks):
        if dimensions is not None:
            picture.dimensions = dimensions
        if blocks is not None:
            self._write_blocks(picture, blocks)
        self.prepared_indices.add(index)

    def _write_blocks(self, picture, blocks):
        write_started = time.perf_counter()
        if not self.in_cache_transaction:
            self.cache.begin()
            self.in_cache_transaction = True
        self.cache[picture.unicode_path] = blocks
        self.cache_write_seconds += time.perf_counter() - write_started
        self.pending_cache_writes += 1
        self.analyzed_count += 1
        if self.pending_cache_writes >= CACHE_COMMIT_INTERVAL:
            commit_started = time.perf_counter()
            self.cache.commit()
            self.cache_commit_seconds += time.perf_counter() - commit_started
            self.in_cache_transaction = False
            self.pending_cache_writes = 0
            self.cache_commits += 1

    def commit_pending(self):
        if self.in_cache_transaction:
            commit_started = time.perf_counter()
            self.cache.commit()
            self.cache_commit_seconds += time.perf_counter() - commit_started
            self.in_cache_transaction = False
            self.cache_commits += 1


def _collect_work_items(pictures, cache, with_dimensions, jpeg_downscale, state, j):
    work_items = []
    total = len(pictures)
    desc_format = state.desc_format
    for index, picture in enumerate(pictures):
        if not picture.path:
            # XXX Find the root cause of this. I've received reports of crashes where we had
            # "Analyzing picture at " (without a path) in the debug log. It was an iPhoto scan.
            # For now, I'm simply working around the crash by ignoring those, but it would be
            # interesting to know exactly why this happens. I'm suspecting a malformed
            # entry in iPhoto library.
            logging.warning("We have a picture with a null path here")
            state.processed += 1
            j.add_progress(1, desc_format % (state.processed, total))
            continue
        logging.debug("Analyzing picture #%d", index + 1)
        cache_key = _cache_key(picture.unicode_path)
        needs_blocks = cache_key not in cache
        if not needs_blocks:
            state.cached_count += 1
        if not needs_blocks and not with_dimensions:
            state.prepared_indices.add(index)
            state.processed += 1
            j.add_progress(1, desc_format % (state.processed, total))
            continue
        if not needs_blocks:
            state.dimension_only_count += 1
        # Only the upright grid is cached; rotated variants are derived
        # from it in the matching workers (see _expand_rotated_blocks).
        work_items.append((index, picture.unicode_path, with_dimensions, needs_blocks, False, jpeg_downscale))
    return work_items


def _run_prepare_workers(work_items, state, j, max_workers):
    if not work_items:
        return 1
    process_count = _get_process_count(len(work_items), max_workers)
    if process_count <= 1:
        for item in work_items:
            j.check_if_cancelled()
            state.handle_result(_prepare_picture(item))
        return process_count
    pause_event = getattr(j, "pause_event", None)
    try:
        pool = multiprocessing.Pool(
            process_count,
            initializer=_init_worker,
            initargs=(pause_event,),
        )
    except PermissionError as e:
        logging.warning("Cannot start picture analysis workers (%s). Analyzing pictures serially.", e)
        for item in work_items:
            j.check_if_cancelled()
            state.handle_result(_prepare_picture(item))
        return 1
    try:
        for result in pool.imap_unordered(_prepare_picture, work_items, chunksize=1):
            state.handle_result(result)
        pool.close()
        pool.join()
    except BaseException:
        pool.terminate()
        pool.join()
        raise
    return process_count


def prepare_pictures(
    pictures,
    cache_path,
    with_dimensions,
    j=job.nulljob,
    max_workers=0,
    profile_scan=False,
    stats=None,
    jpeg_downscale=False,
):
    # The MemoryError handlers in there use logging without first caring about whether or not
    # there is enough memory left to carry on the operation because it is assumed that the
    # MemoryError happens when trying to read an image file, which is freed from memory by the
    # time that MemoryError is raised.
    start_time = time.perf_counter()
    cache = get_cache(cache_path)
    cache_purge_seconds = 0.0
    cache_lookup_seconds = 0.0
    work_items = []
    process_count = 1
    analysis_seconds = 0.0
    state = None
    try:
        purge_started = time.perf_counter()
        cache.purge_outdated()
        cache_purge_seconds = time.perf_counter() - purge_started
        total = len(pictures)
        desc_format = tr("Analyzed %d/%d pictures")
        j.start_job(total, desc_format % (0, total))
        state = _PrepareState(pictures, cache, j, total, desc_format)
        lookup_started = time.perf_counter()
        work_items = _collect_work_items(pictures, cache, with_dimensions, jpeg_downscale, state, j)
        cache_lookup_seconds = time.perf_counter() - lookup_started
        analysis_started = time.perf_counter()
        process_count = _run_prepare_workers(work_items, state, j, max_workers)
        analysis_seconds = time.perf_counter() - analysis_started
        j.set_progress(100, desc_format % (total, total))
    except MemoryError:
        logging.warning("Ran out of memory while preparing pictures")
    finally:
        if state is not None:
            state.commit_pending()
        cache.close()
    total_seconds = time.perf_counter() - start_time
    analyzed_count = 0
    cached_count = 0
    dimension_only_count = 0
    error_count = 0
    cache_write_seconds = 0.0
    cache_commit_seconds = 0.0
    cache_commits = 0
    decode_seconds_by_format = {}
    prepared_indices = set()
    if state is not None:
        analyzed_count = state.analyzed_count
        cached_count = state.cached_count
        dimension_only_count = state.dimension_only_count
        error_count = state.error_count
        cache_write_seconds = state.cache_write_seconds
        cache_commit_seconds = state.cache_commit_seconds
        cache_commits = state.cache_commits
        decode_seconds_by_format = state.decode_seconds_by_format
        prepared_indices = state.prepared_indices
    if stats is not None:
        stats.update(
            {
                "pictures": len(pictures),
                "analyzed": analyzed_count,
                "cached": cached_count,
                "dimension_only": dimension_only_count,
                "errors": error_count,
                "work_items": len(work_items),
                "workers": process_count,
                "cache_purge_seconds": cache_purge_seconds,
                "cache_lookup_seconds": cache_lookup_seconds,
                "cache_write_seconds": cache_write_seconds,
                "cache_commit_seconds": cache_commit_seconds,
                "cache_commits": cache_commits,
                "decode_seconds_by_format": dict(decode_seconds_by_format),
                "analysis_seconds": analysis_seconds,
                "total_seconds": total_seconds,
            }
        )
    decode_format_text = (
        ", ".join(
            f"{extension or 'unknown'}={seconds:.2f}s"
            for extension, seconds in sorted(decode_seconds_by_format.items(), key=lambda item: -item[1])
        )
        or "none"
    )
    logging.info(
        "Picture analysis finished: %d pictures in %.2fs "
        "(%d block analyses, %d dimension-only reads, %d cache hits, %d errors; "
        "workers=%d, cache purge %.2fs, cache lookup %.2fs, "
        "cache write %.2fs, %d commit(s) %.2fs; jpeg_downscale=%s, decode by format: %s)%s",
        len(pictures),
        total_seconds,
        analyzed_count,
        dimension_only_count,
        cached_count,
        error_count,
        process_count,
        cache_purge_seconds,
        cache_lookup_seconds,
        cache_write_seconds,
        cache_commits,
        cache_commit_seconds,
        "on" if jpeg_downscale else "off",
        decode_format_text,
        " [profile]" if profile_scan else "",
    )
    return [pictures[index] for index in sorted(prepared_indices)]


def get_chunks(pictures, process_count=None):
    if process_count is None:
        process_count = multiprocessing.cpu_count()
    process_count = max(1, process_count)
    # There are K*(K+1)/2 chunk-pair tasks. Aim for a handful of tasks per
    # worker for load balancing without creating so many chunks that each
    # chunk is repeatedly reloaded from SQLite. The old 2*process_count
    # minimum produced thousands of tiny tasks on high-core machines.
    target_tasks = process_count * 4
    min_chunk_count = max(1, math.ceil((math.sqrt(1 + 8 * target_tasks) - 1) / 2))
    chunk_count = len(pictures) // DEFAULT_CHUNK_SIZE
    chunk_count = max(min_chunk_count, chunk_count)
    chunk_size = (len(pictures) // chunk_count) + 1
    chunk_size = max(MIN_CHUNK_SIZE, chunk_size)
    logging.info(
        "Creating %d chunks with a chunk size of %d for %d pictures (workers=%d)",
        chunk_count,
        chunk_size,
        len(pictures),
        process_count,
    )
    chunks = [pictures[i : i + chunk_size] for i in range(0, len(pictures), chunk_size)]
    return chunks


def get_match(first, second, percentage):
    if percentage < 0:
        percentage = 0
    return Match(first, second, percentage)


def _dimension_group_key(dimensions, match_rotated=False, match_rotation=None):
    width, height = dimensions
    if width is None or height is None:
        return dimensions
    if _rotation_mode(match_rotated, match_rotation) and width > height:
        return (height, width)
    return dimensions


def _expand_rotated_blocks(blocks, match_rotated=False, match_rotation=None):
    """Derive the requested orientation grids from the stored upright grid.

    Caches store only the upright packed grid (slot 0); expanding it here
    keeps rotated matching from multiplying the cache size by eight and
    avoids extracting eight full-resolution transposes during analysis.
    Slots outside the requested rotation mode are left empty.
    """
    mode = _rotation_mode(match_rotated, match_rotation)
    if mode == ROTATION_OFF or len(blocks) < 8 or not blocks[0]:
        return blocks
    packed = blocks[0]
    if len(packed) % 3:
        return blocks
    count = len(packed) // 3
    side = int(count**0.5)
    if side * side != count:
        return blocks
    expanded = list(blocks[:8])
    small = None
    for slot in _ROTATION_SLOTS[mode]:
        if slot == 0 or expanded[slot]:
            continue
        if small is None:
            small = Image.frombytes("RGB", (side, side), packed)
        transpose = image._ORIENTATION_TRANSPOSE[slot + 1]
        expanded[slot] = small.transpose(transpose).tobytes()
    return tuple(expanded)


def _load_raw_groups(cache, ids, picinfo, match_rotated=False, match_rotation=None):
    mode = _rotation_mode(match_rotated, match_rotation)
    groups = {}
    for rowid, blocks in cache.get_multiple_raw(ids):
        if mode:
            blocks = _expand_rotated_blocks(blocks, match_rotation=mode)
        dimensions, is_ref = picinfo[rowid]
        key = _dimension_group_key(dimensions, match_rotation=mode)
        groups.setdefault(key, []).append((rowid, is_ref, blocks))
    return groups


_PROFILE_KEYS = (
    "pairs_checked",
    "prefiltered",
    "similarity_calls",
    "load_seconds",
    "pair_loop_seconds",
    "similarity_seconds",
    "compare_seconds",
    "total_seconds",
)


def _now(enabled):
    return time.perf_counter() if enabled else 0.0


def _elapsed(start, enabled):
    return time.perf_counter() - start if enabled else 0.0


def _accumulate_profile(profile_totals, chunk_stats):
    for key in _PROFILE_KEYS:
        profile_totals[key] += chunk_stats.get(key, 0)
    profile_totals["max_task_seconds"] = max(profile_totals["max_task_seconds"], chunk_stats.get("total_seconds", 0.0))


def _collect_results(
    async_results,
    matches,
    comparison_count,
    comparisons_to_do,
    profile_totals,
    profile_scan,
    j,
    collect_all=False,
):
    # collect results and wait until the queue is small enough to accomodate a new results.
    limit = 0 if collect_all else RESULTS_QUEUE_LIMIT
    while len(async_results) > limit:
        # This loop can wait for workers; give pause/cancel a chance to
        # take effect even when no result is ready yet and avoid busy
        # spinning a CPU core while workers are busy.
        j.check_if_cancelled()
        ready, working = extract(lambda r: r.ready(), async_results)
        if not ready:
            time.sleep(0.01)
            continue
        for result in ready:
            chunk_matches, chunk_stats = result.get()
            matches += chunk_matches
            if profile_scan:
                _accumulate_profile(profile_totals, chunk_stats)
            async_results.remove(result)
            comparison_count += 1
    progress_msg = tr("Performed %d/%d chunk matches") % (
        comparison_count,
        len(comparisons_to_do),
    )
    j.set_progress(comparison_count, progress_msg)
    return matches, comparison_count


def _compare_groups(ref_groups, other_groups, threshold, mode, profile_scan):
    results = []
    totals = {
        "pairs_checked": 0,
        "prefiltered": 0,
        "similarity_calls": 0,
        "similarity_seconds": 0.0,
        "pair_loop_seconds": 0.0,
    }

    def run_group(ref_items, other_items):
        outcome = compare_packed(
            ref_items,
            other_items,
            threshold,
            mode,
            profile_scan,
            _wait_if_paused,
        )
        if profile_scan:
            chunk_results, chunk_pairs, chunk_prefiltered, chunk_calls, chunk_similarity_seconds, chunk_loop_seconds = (
                outcome
            )
            results.extend(chunk_results)
            totals["pairs_checked"] += chunk_pairs
            totals["prefiltered"] += chunk_prefiltered
            totals["similarity_calls"] += chunk_calls
            totals["similarity_seconds"] += chunk_similarity_seconds
            totals["pair_loop_seconds"] += max(0.0, chunk_loop_seconds - chunk_similarity_seconds)
        else:
            results.extend(outcome)

    if other_groups is None:
        groups = [(group, None) for group in ref_groups.values() if len(group) > 1]
    else:
        groups = [(ref_group, other_groups[key]) for key, ref_group in ref_groups.items() if other_groups.get(key)]
    for ref_items, other_items in groups:
        run_group(ref_items, other_items)
    return results, totals


def _async_compare(
    ref_ids,
    other_ids,
    dbname,
    threshold,
    picinfo,
    match_rotated=False,
    profile_scan=False,
    match_rotation=None,
):
    # The list of ids in ref_ids have to be compared to the list of ids in other_ids. other_ids
    # can be None. In this case, ref_ids has to be compared with itself
    # picinfo is a dictionary {pic_id: (dimensions, is_ref)}
    mode = _rotation_mode(match_rotated, match_rotation)
    _wait_if_paused()
    start_time = _now(profile_scan)
    cache = get_cache(dbname, readonly=True)
    try:
        load_started = _now(profile_scan)
        ref_groups = _load_raw_groups(cache, ref_ids, picinfo, match_rotation=mode)
        other_groups = (
            _load_raw_groups(cache, other_ids, picinfo, match_rotation=mode) if other_ids is not None else None
        )
        load_seconds = _elapsed(load_started, profile_scan)
    finally:
        cache.close()

    compare_started = _now(profile_scan)
    results, totals = _compare_groups(ref_groups, other_groups, threshold, mode, profile_scan)
    compare_seconds = _elapsed(compare_started, profile_scan)
    total_seconds = _elapsed(start_time, profile_scan)
    stats = {
        "pairs_checked": totals["pairs_checked"],
        "prefiltered": totals["prefiltered"],
        "similarity_calls": totals["similarity_calls"],
        "load_seconds": load_seconds,
        "cache_load_seconds": load_seconds,
        "pair_loop_seconds": totals["pair_loop_seconds"],
        "similarity_seconds": totals["similarity_seconds"],
        "compare_seconds": compare_seconds,
        "total_seconds": total_seconds,
    }
    return results, stats


def async_compare(ref_ids, other_ids, dbname, threshold, picinfo, match_rotated=False, match_rotation=None):
    results, _ = _async_compare(
        ref_ids, other_ids, dbname, threshold, picinfo, match_rotated, match_rotation=match_rotation
    )
    return results


_DECODE_SECONDS_PER_PICTURE = 0.12
_DIMENSION_ONLY_SECONDS_PER_PICTURE = 0.0002
_MATCHING_SECONDS_PER_PAIR = 0.9e-6


def _progress_weights(analysis_cost, matching_cost):
    """Split 1000 progress units between analysis, matching and verification."""
    verify_cost = max(0.002 * max(analysis_cost, matching_cost), 1e-9)
    costs = [max(0.0, analysis_cost), max(0.0, matching_cost), verify_cost]
    total = sum(costs)
    units = [max(1, int(round(1000 * cost / total))) for cost in costs]
    while sum(units) > 1000:
        candidates = [index for index, unit in enumerate(units) if unit > 1]
        index = max(candidates, key=lambda candidate: costs[candidate])
        units[index] -= 1
    while sum(units) < 1000:
        units[0 if costs[0] >= costs[1] else 1] += 1
    return units


def _matching_seconds_per_pair(threshold, match_rotated=False, match_rotation=None):
    factor = 1.0 + max(0.0, 95.0 - float(threshold)) / 20.0
    factor = min(factor, 3.5)
    mode = _rotation_mode(match_rotated, match_rotation)
    factor *= {ROTATION_OFF: 1.0, ROTATION_90: 1.8, ROTATION_180: 2.2, ROTATION_ALL: 2.5}[mode]
    return _MATCHING_SECONDS_PER_PAIR * factor


def _count_picture_work(pictures, cached_paths, with_dimensions, previous_keys):
    needs_blocks = 0
    dimension_only = 0
    cache_hits = 0
    previous_count = 0
    for picture in pictures:
        if not getattr(picture, "path", None):
            continue
        if previous_keys is not None and _picture_match_key(picture) in previous_keys:
            previous_count += 1
        unicode_path = _cache_key(getattr(picture, "unicode_path", str(picture.path)))
        if unicode_path not in cached_paths:
            needs_blocks += 1
        elif not with_dimensions:
            cache_hits += 1
        else:
            dimension_only += 1
    return needs_blocks, dimension_only, cache_hits, previous_count


def _estimate_pairs(pictures, match_scaled, mode):
    total_pairs = len(pictures) * (len(pictures) - 1) // 2
    pairs = total_pairs
    if match_scaled or not pictures:
        return pairs
    known_dimensions = []
    for picture in pictures:
        try:
            dimensions = object.__getattribute__(picture, "dimensions")
        except AttributeError:
            continue
        if dimensions is NOT_SET or dimensions == (0, 0):
            continue
        known_dimensions.append(_dimension_group_key(dimensions, match_rotation=mode))
    if len(known_dimensions) < 2 or len(known_dimensions) * 2 < len(pictures):
        return pairs
    from collections import Counter

    counts = Counter(known_dimensions)
    known_pairs = sum(count * (count - 1) // 2 for count in counts.values())
    known_total = len(known_dimensions) * (len(known_dimensions) - 1) // 2
    if known_total:
        pairs = int(total_pairs * known_pairs / known_total)
    return pairs


def _estimate_picture_work(
    pictures,
    cache_path,
    with_dimensions,
    match_rotated,
    match_scaled,
    threshold,
    match_rotation=None,
    previous_keys=None,
):
    """Estimate analysis/matching work from cache state for progress weights."""
    mode = _rotation_mode(match_rotated, match_rotation)
    pictures = list(pictures)
    cache = get_cache(cache_path)
    try:
        cached_paths = {_cache_key(path) for path in cache}
    finally:
        cache.close()

    needs_blocks, dimension_only, cache_hits, previous_count = _count_picture_work(
        pictures, cached_paths, with_dimensions, previous_keys
    )
    total_pairs = len(pictures) * (len(pictures) - 1) // 2
    pairs = _estimate_pairs(pictures, match_scaled, mode)
    if previous_keys is not None and total_pairs:
        # Pairs of unchanged pictures are reused from the match cache and
        # are not recomputed by the workers.
        previous_pairs = previous_count * (previous_count - 1) // 2
        pairs = int(pairs * max(0, total_pairs - previous_pairs) / total_pairs)

    analysis_cost = needs_blocks * _DECODE_SECONDS_PER_PICTURE + dimension_only * _DIMENSION_ONLY_SECONDS_PER_PICTURE
    matching_cost = pairs * _matching_seconds_per_pair(threshold, match_rotation=mode)
    return {
        "needs_blocks": needs_blocks,
        "dimension_only": dimension_only,
        "cache_hits": cache_hits,
        "pairs": pairs,
        "analysis_cost": analysis_cost,
        "matching_cost": matching_cost,
        "weights": _progress_weights(analysis_cost, matching_cost),
    }


def _picinfo(picture, match_scaled):
    if match_scaled:
        return ((None, None), picture.is_ref)
    return (picture.dimensions, picture.is_ref)


def _map_picture_ids(pictures, cache_path):
    cache = get_cache(cache_path)
    id2picture = {}
    try:
        for picture in pictures:
            try:
                picture.cache_id = cache.get_id(picture.unicode_path)
                id2picture[picture.cache_id] = picture
            except ValueError:
                pass
    finally:
        cache.close()
    return id2picture, [p for p in pictures if hasattr(p, "cache_id")]


def _build_picture_keys(pictures):
    picture_key_by_id = {}
    id_by_picture_key = {}
    for picture in pictures:
        key = _picture_match_key(picture)
        if key is not None:
            picture_key_by_id[picture.cache_id] = key
            id_by_picture_key[key] = picture.cache_id
    return picture_key_by_id, id_by_picture_key


def _split_previous(chunk, is_previous):
    new_chunk = [p for p in chunk if not is_previous(p)]
    old_chunk = [p for p in chunk if is_previous(p)]
    return new_chunk, old_chunk


def _self_chunk_comparisons(ref_chunk, is_previous):
    new_chunk, old_chunk = _split_previous(ref_chunk, is_previous)
    comparisons = []
    if new_chunk and old_chunk:
        comparisons.append((new_chunk, old_chunk))
    if new_chunk:
        comparisons.append((new_chunk, None))
    return comparisons


def _cross_chunk_comparisons(ref_chunk, other_chunk, is_previous):
    new_ref, old_ref = _split_previous(ref_chunk, is_previous)
    new_other, _old_other = _split_previous(other_chunk, is_previous)
    comparisons = []
    if new_ref:
        comparisons.append((new_ref, other_chunk))
    if old_ref and new_other:
        comparisons.append((old_ref, new_other))
    return comparisons


def _build_comparisons(chunks, previous_keys, picture_key_by_id):
    def is_previous(picture):
        return picture_key_by_id.get(picture.cache_id) in previous_keys

    comparisons = []
    for ref_chunk, other_chunk in combinations(chunks + [None], 2):
        if other_chunk is None:
            comparisons.extend(_self_chunk_comparisons(ref_chunk, is_previous))
        else:
            comparisons.extend(_cross_chunk_comparisons(ref_chunk, other_chunk, is_previous))
    return comparisons


def _dispatch_comparisons(
    pool,
    comparisons_to_do,
    cache_path,
    threshold,
    mode,
    profile_scan,
    match_scaled,
    j,
    async_results,
    matches,
    profile_totals,
):
    comparison_count = 0
    for ref_chunk, other_chunk in comparisons_to_do:
        picinfo = {p.cache_id: _picinfo(p, match_scaled) for p in ref_chunk}
        ref_ids = [p.cache_id for p in ref_chunk]
        if other_chunk is not None:
            other_ids = [p.cache_id for p in other_chunk]
            picinfo.update({p.cache_id: _picinfo(p, match_scaled) for p in other_chunk})
        else:
            other_ids = None
        args = (ref_ids, other_ids, cache_path, threshold, picinfo, mode, profile_scan)
        if pool is None:
            chunk_matches, chunk_stats = _async_compare(*args)
            matches += chunk_matches
            if profile_scan:
                _accumulate_profile(profile_totals, chunk_stats)
            comparison_count += 1
            progress_msg = tr("Performed %d/%d chunk matches") % (
                comparison_count,
                len(comparisons_to_do),
            )
            j.set_progress(comparison_count, progress_msg)
            continue
        async_results.append(pool.apply_async(_async_compare, args))
        matches, comparison_count = _collect_results(
            async_results,
            matches,
            comparison_count,
            comparisons_to_do,
            profile_totals,
            profile_scan,
            j,
        )
    matches, comparison_count = _collect_results(
        async_results,
        matches,
        comparison_count,
        comparisons_to_do,
        profile_totals,
        profile_scan,
        j,
        collect_all=True,
    )
    return matches, comparison_count


def _verify_matches(matches, id2picture, threshold, match_scaled, j):
    result = []
    myiter = j.iter_with_progress(
        iterconsume(matches, reverse=False),
        tr("Verified %d/%d matches"),
        every=10,
        count=len(matches),
    )
    for ref_id, other_id, percentage in myiter:
        ref = id2picture[ref_id]
        other = id2picture[other_id]
        if percentage == 100:
            ref_digest, other_digest = ref.digest, other.digest
            if ref_digest is None or other_digest is None or ref_digest != other_digest:
                percentage = 99
        if percentage >= threshold:
            if not match_scaled:
                _ = ref.dimensions  # pre-read dimensions for display in results
                _ = other.dimensions
            result.append(get_match(ref, other, percentage))
    return result


def _log_matching_summary(
    pictures_count,
    total_seconds,
    chunk_count,
    task_count,
    process_count,
    analysis_seconds,
    id_map_seconds,
    matching_seconds,
    verification_seconds,
    raw_match_count,
):
    logging.info(
        "Picture matching finished: %d pictures in %.2fs (%d chunks, %d tasks, %d workers; "
        "analysis %.2fs, id map %.2fs, chunk matching %.2fs, verification %.2fs); %d raw matches",
        pictures_count,
        total_seconds,
        chunk_count,
        task_count,
        process_count,
        analysis_seconds,
        id_map_seconds,
        matching_seconds,
        verification_seconds,
        raw_match_count,
    )


def _log_matching_profile(profile_totals, analysis_stats):
    logging.info(
        "Picture matching profile: pairs=%d color_prefiltered=%d similarity_calls=%d; "
        "worker cache_load=%.2fs pair_loop=%.2fs similarity=%.2fs compare=%.2fs total=%.2fs max_task=%.2fs; "
        "analysis blocks=%d dimension_only=%d cache_hits=%d errors=%d cache_write=%.2fs",
        profile_totals["pairs_checked"],
        profile_totals["prefiltered"],
        profile_totals["similarity_calls"],
        profile_totals["load_seconds"],
        profile_totals["pair_loop_seconds"],
        profile_totals["similarity_seconds"],
        profile_totals["compare_seconds"],
        profile_totals["total_seconds"],
        profile_totals["max_task_seconds"],
        analysis_stats.get("analyzed", 0),
        analysis_stats.get("dimension_only", 0),
        analysis_stats.get("cached", 0),
        analysis_stats.get("errors", 0),
        analysis_stats.get("cache_write_seconds", 0.0),
    )


def _save_match_cache(match_cache, match_fingerprint, picture_key_by_id, result):
    match_cache.save(
        match_fingerprint,
        picture_key_by_id.values(),
        [
            (
                picture_key_by_id[match.first.cache_id],
                picture_key_by_id[match.second.cache_id],
                match.percentage,
            )
            for match in result
            if match.first.cache_id in picture_key_by_id and match.second.cache_id in picture_key_by_id
        ],
    )


def getmatches(
    pictures,
    cache_path,
    threshold,
    match_scaled=False,
    match_rotated=False,
    j=job.nulljob,
    max_workers=0,
    profile_scan=False,
    jpeg_downscale=False,
    match_rotation=None,
):
    mode = _rotation_mode(match_rotated, match_rotation)
    # Match results are stored in tables inside the picture-cache database
    # itself, so they are transferred/cleared together with the blocks.
    match_cache = MatchCache(cache_path if cache_path and cache_path != ":memory:" else None)
    match_fingerprint = _match_cache_fingerprint(threshold, match_scaled, mode, jpeg_downscale)
    previous_keys = set()
    previous_matches = []
    if match_cache.load(match_fingerprint):
        previous_keys = match_cache.manifest
        previous_matches = match_cache.matches
    total_started = time.perf_counter()
    profile_totals = {
        "pairs_checked": 0,
        "prefiltered": 0,
        "similarity_calls": 0,
        "load_seconds": 0.0,
        "pair_loop_seconds": 0.0,
        "similarity_seconds": 0.0,
        "compare_seconds": 0.0,
        "total_seconds": 0.0,
        "max_task_seconds": 0.0,
    }
    progress_estimate = _estimate_picture_work(
        pictures,
        cache_path,
        not match_scaled,
        mode,
        match_scaled,
        threshold,
        previous_keys=previous_keys or None,
    )
    progress_weights = progress_estimate["weights"]
    logging.info(
        "Picture progress weights: analysis=%d matching=%d verification=%d "
        "(decode=%d dimension-only=%d cache hits=%d estimated pairs=%d)",
        progress_weights[0],
        progress_weights[1],
        progress_weights[2],
        progress_estimate["needs_blocks"],
        progress_estimate["dimension_only"],
        progress_estimate["cache_hits"],
        progress_estimate["pairs"],
    )
    j = j.start_subjob(progress_weights)
    analysis_started = time.perf_counter()
    analysis_stats = {}
    pictures = prepare_pictures(
        pictures,
        cache_path,
        not match_scaled,
        j=j,
        max_workers=max_workers,
        profile_scan=profile_scan,
        stats=analysis_stats,
        jpeg_downscale=jpeg_downscale,
    )
    analysis_seconds = time.perf_counter() - analysis_started
    j = j.start_subjob(progress_weights[1:], tr("Preparing for matching"))
    id_map_started = time.perf_counter()
    id2picture, pictures = _map_picture_ids(pictures, cache_path)
    id_map_seconds = time.perf_counter() - id_map_started
    picture_key_by_id, id_by_picture_key = _build_picture_keys(pictures)
    pictures_count = len(pictures)
    process_count = _get_process_count(len(pictures), max_workers)
    pause_event = getattr(j, "pause_event", None)
    try:
        pool = multiprocessing.Pool(
            process_count,
            initializer=_init_worker,
            initargs=(pause_event,),
        )
    except PermissionError as e:
        logging.warning("Cannot start picture matching workers (%s). Comparing pictures serially.", e)
        pool = None
    async_results = []
    # Pairs of unchanged pictures from the previous scan are reused: they
    # are either in the match cache or were compared and did not match.
    matches = [
        (id_by_picture_key[key_a], id_by_picture_key[key_b], percentage)
        for key_a, key_b, percentage in previous_matches
        if key_a in id_by_picture_key and key_b in id_by_picture_key
    ]
    chunks = get_chunks(pictures, process_count)
    chunk_count = len(chunks)
    # We add a None element at the end of the chunk list because each chunk has to be compared
    # with itself. Thus, each chunk will show up as a ref_chunk having other_chunk set to None once.
    # Only pairs involving a new/changed picture are dispatched to workers;
    # unchanged-vs-unchanged pairs come from the match cache above.
    comparisons_to_do = _build_comparisons(chunks, previous_keys, picture_key_by_id)
    task_count = len(comparisons_to_do)
    j.start_job(len(comparisons_to_do))
    pool_terminated = False
    matching_complete = False
    matching_started = time.perf_counter()
    try:
        try:
            matches, _comparison_count = _dispatch_comparisons(
                pool,
                comparisons_to_do,
                cache_path,
                threshold,
                mode,
                profile_scan,
                match_scaled,
                j,
                async_results,
                matches,
                profile_totals,
            )
        except MemoryError:
            # Rare, but possible, even in 64bit situations (ref #264). What do we do now? We free us
            # some wiggle room, log about the incident, and stop matching right here. We then process
            # the matches we have. The rest of the process doesn't allocate much and we should be
            # alright.
            if pool is not None:
                pool.terminate()
            pool_terminated = True
            del comparisons_to_do, chunks, pictures  # some wiggle room for the next statements
            logging.warning("Ran out of memory when scanning! We had %d matches.", len(matches))
            del matches[-len(matches) // 3 :]  # some wiggle room to ensure we don't run out of memory again.
        else:
            if pool is not None:
                pool.close()
            matching_complete = True
        matching_seconds = time.perf_counter() - matching_started
        raw_match_count = len(matches)
        verification_started = time.perf_counter()
        result = _verify_matches(matches, id2picture, threshold, match_scaled, j)
        verification_seconds = time.perf_counter() - verification_started
        total_seconds = time.perf_counter() - total_started
        _log_matching_summary(
            pictures_count,
            total_seconds,
            chunk_count,
            task_count,
            process_count,
            analysis_seconds,
            id_map_seconds,
            matching_seconds,
            verification_seconds,
            raw_match_count,
        )
        if profile_scan:
            _log_matching_profile(profile_totals, analysis_stats)
        if matching_complete:
            _save_match_cache(match_cache, match_fingerprint, picture_key_by_id, result)
        return result
    except BaseException:
        if pool is not None and not pool_terminated:
            pool.terminate()
        raise
    finally:
        if pool is not None:
            pool.join()


multiprocessing.freeze_support()
