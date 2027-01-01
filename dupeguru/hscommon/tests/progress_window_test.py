# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import threading
import time

from dupeguru.hscommon.gui.progress_window import ProgressWindow
from dupeguru.hscommon.jobprogress.job import JobCancelled


class FakeView:
    def __init__(self):
        self.progresses = []
        self.paused_states = []
        self.shown = 0
        self.closed = 0

    def show(self):
        self.shown += 1

    def close(self):
        self.closed += 1

    def set_progress(self, progress):
        self.progresses.append(progress)

    def set_paused(self, paused):
        self.paused_states.append(paused)

    def set_stages(self, stages):
        self.stages = list(stages)

    def refresh(self):
        pass


def make_progress_window():
    finished = []

    def on_error(jobid, err):
        raise err

    model = ProgressWindow(finished.append, on_error)
    view = FakeView()
    model.view = view
    model.jobdesc_textfield.view = view
    model.progressdesc_textfield.view = view
    return model, view, finished


def wait_until(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_pause_blocks_progress_until_resumed():
    model, view, finished = make_progress_window()
    started = threading.Event()
    release = threading.Event()
    after_progress = threading.Event()

    def target(j):
        j.start_job(1, "Working")
        started.set()
        assert release.wait(2)
        j.set_progress(50, "Halfway")
        after_progress.set()
        j.set_progress(100, "Done")

    model.run("scan", "Scanning", target)
    try:
        assert started.wait(2)
        assert model.pause() is True
        assert model.job_paused is True
        assert model._pause_event.is_set()
        model.pulse()
        assert view.paused_states[-1] is True

        release.set()
        assert not after_progress.wait(0.2)
        model.pulse()
        assert finished == []
        assert view.closed == 0

        assert model.toggle_pause() is False
        assert model.job_paused is False
        assert not model._pause_event.is_set()
        assert view.paused_states[-1] is False
        assert after_progress.wait(2)
        assert wait_until(lambda: not model._job_running)

        model.pulse()
        assert finished == ["scan"]
        assert view.closed == 1
    finally:
        release.set()
        model.resume()
        wait_until(lambda: not model._job_running)


def test_stage_lines_update_in_place_and_history():
    model, view, finished = make_progress_window()
    started = threading.Event()
    release = threading.Event()
    view.stages = []

    def target(j):
        j.set_progress(0, "Collecting files")
        child = j.start_subjob([1, 1])
        child.start_job(2, "Analyzing 0/2")
        child.add_progress(1, "Analyzed 1/2")
        child.start_job(10, "Matching 0/10")
        started.set()
        assert release.wait(2)

    model.run("scan", "Scanning", target)
    try:
        assert started.wait(2)
        model.pulse()
        assert view.stages == ["Collecting files", "Analyzed 1/2", "Matching 0/10"]
    finally:
        release.set()
        wait_until(lambda: not model._job_running)
        model.pulse()


def test_cancel_while_paused_wakes_job_and_does_not_finish():
    model, view, finished = make_progress_window()
    started = threading.Event()
    gate = threading.Event()
    cancelled = threading.Event()
    completed_step = threading.Event()

    def target(j):
        j.start_job(1, "Working")
        started.set()
        assert gate.wait(2)
        try:
            j.set_progress(50, "Halfway")
        except JobCancelled:
            cancelled.set()
            raise
        completed_step.set()

    model.run("scan", "Scanning", target)
    try:
        assert started.wait(2)
        assert model.pause() is True
        gate.set()
        assert not completed_step.wait(0.2)

        model.cancel()
        assert cancelled.wait(2)
        assert not completed_step.is_set()
        assert wait_until(lambda: not model._job_running)
        assert not model._pause_event.is_set()

        model.pulse()
        assert finished == []
        assert view.closed == 1
    finally:
        gate.set()
        model.cancel()
        wait_until(lambda: not model._job_running)
