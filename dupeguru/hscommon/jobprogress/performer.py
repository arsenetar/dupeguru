# Created By: Virgil Dupras
# Created On: 2010-11-19
# Copyright 2011 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import multiprocessing
import sys
from threading import Condition, Thread
from typing import Callable, Tuple

from dupeguru.hscommon.jobprogress.job import Job, JobCancelled, JobInProgressError


class ThreadedJobPerformer:
    """Run threaded jobs and track progress.

    To run a threaded job, first create a job with _create_job(), then call _run_threaded(), with
    your work function as a parameter.

    Example:

    j = self._create_job()
    self._run_threaded(self.some_work_func, (arg1, arg2, j))
    """

    _job_running = False
    last_error = None

    def __init__(self) -> None:
        self._state_condition = Condition()
        self._pause_event: multiprocessing.synchronize.Event | None = None
        self._job_running = False
        self.job_paused = False
        self.job_cancelled = False
        self._stage_texts: list[str] = []
        self._stage_indices: dict[object, int] = {}

    # --- Protected
    def create_job(self) -> Job:
        with self._state_condition:
            if self._job_running:
                raise JobInProgressError()
            self.last_progress: int | None = -1
            self.last_desc = ""
            self.job_cancelled = False
            self.job_paused = False
            self._stage_texts = []
            self._stage_indices = {}
            # Shared with multiprocessing workers so that pausing also stops
            # worker processes between tasks.
            self._pause_event = multiprocessing.Event()
        return Job(1, self._update_progress, pause_event=self._pause_event, stage_callback=self._update_stage)

    def _update_stage(self, stage_id, desc: str) -> None:
        with self._state_condition:
            index = self._stage_indices.get(stage_id)
            if index is None:
                self._stage_indices[stage_id] = len(self._stage_texts)
                self._stage_texts.append(desc)
            else:
                self._stage_texts[index] = desc

    def get_stage_lines(self):
        with self._state_condition:
            return list(self._stage_texts)

    def _async_run(self, *args) -> None:
        target = args[0]
        args = tuple(args[1:])
        self.last_error = None
        try:
            target(*args)
        except JobCancelled:
            pass
        except Exception as e:
            self.last_error = e
            self.last_traceback = sys.exc_info()[2]
        finally:
            with self._state_condition:
                self._job_running = False
                self.job_paused = False
                if self._pause_event is not None:
                    self._pause_event.clear()
                self.last_progress = None
                self._state_condition.notify_all()

    def reraise_if_error(self) -> None:
        """Reraises the error that happened in the thread if any.

        Call this after the caller of run_threaded detected that self._job_running returned to False
        """
        if self.last_error is not None:
            raise self.last_error.with_traceback(self.last_traceback)

    def _update_progress(self, newprogress: int, newdesc: str = "") -> bool:
        self.last_progress = newprogress
        if newdesc:
            self.last_desc = newdesc
        with self._state_condition:
            while self.job_paused and not self.job_cancelled:
                self._state_condition.wait()
            return not self.job_cancelled

    def pause(self) -> bool:
        """Pause the running job at its next progress checkpoint.

        Returns True if the job was running and is now paused.
        """
        with self._state_condition:
            if not self._job_running or self.job_cancelled:
                return False
            self.job_paused = True
            if self._pause_event is not None:
                self._pause_event.set()
            return True

    def resume(self) -> bool:
        """Resume a paused job. Returns True if the job was paused."""
        with self._state_condition:
            if not self.job_paused or self.job_cancelled:
                return False
            self.job_paused = False
            if self._pause_event is not None:
                self._pause_event.clear()
            self._state_condition.notify_all()
            return True

    def toggle_pause(self) -> bool:
        """Toggle the paused state and return the resulting paused state."""
        if self.job_paused:
            self.resume()
        else:
            self.pause()
        with self._state_condition:
            return self.job_paused

    def cancel(self) -> None:
        """Cancel the running job and release any paused job."""
        with self._state_condition:
            if not self._job_running:
                return
            self.job_cancelled = True
            self.job_paused = False
            if self._pause_event is not None:
                self._pause_event.clear()
            self._state_condition.notify_all()

    def run_threaded(self, target: Callable, args: Tuple = ()) -> None:
        with self._state_condition:
            if self._job_running:
                raise JobInProgressError()
            self._job_running = True
        args = (target,) + args
        try:
            Thread(target=self._async_run, args=args).start()
        except Exception:
            with self._state_condition:
                self._job_running = False
            raise
