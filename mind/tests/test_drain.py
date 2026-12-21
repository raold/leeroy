"""conftest.drain(): until a live task set, which done callbacks shrink, has finished."""
import asyncio

import pytest

from conftest import drain, run


class Tasks(set):
    """A task set failing a drain() that reads it over and over without the loop running: such
    a loop starves every timer, so no timeout could end the test."""

    def __init__(self, *tasks):
        super().__init__(tasks)
        self.reads = 0

    def __iter__(self):
        self.reads += 1
        if self.reads > 50:
            raise AssertionError("drain() spun without letting the event loop run")
        return super().__iter__()


def test_drain_ends_when_a_finished_task_has_not_yet_left_its_set():
    """A finished task leaves its set on the loop's next turn, by its done callback. A drain
    that met it in between spun for good (the voice CI's stalls of 2026-12-21, #672)."""
    async def go():
        finished = asyncio.get_running_loop().create_future()
        finished.set_result(None)
        await drain(Tasks(finished))
    run(go())


async def met_after_it_ended(work, *, return_exceptions):
    """A task in a set with its done callback, drained after it has ended but before that
    callback has run (the loop has not had its next turn yet)."""
    tasks = set()
    task = asyncio.create_task(work())
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    await asyncio.sleep(0)  # it runs and ends; its done callback waits a turn
    assert task.done() and task in tasks
    await drain(tasks, return_exceptions=return_exceptions)


def test_drain_raises_a_failure_that_ended_before_its_callback_ran():
    """As gather() would: a task that failed is a failure while its callback waits (Codex, #673)."""
    async def fails():
        raise ValueError("boom")
    with pytest.raises(ValueError, match="boom"):
        run(met_after_it_ended(fails, return_exceptions=False))
    run(met_after_it_ended(fails, return_exceptions=True))


def test_drain_raises_a_cancellation_that_ended_before_its_callback_ran():
    """As gather() would: a cancelled task raises its CancelledError, unless return_exceptions."""
    async def cancelled():
        raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        run(met_after_it_ended(cancelled, return_exceptions=False))
    run(met_after_it_ended(cancelled, return_exceptions=True))


def test_drain_waits_for_the_unfinished_and_the_tasks_they_start():
    async def go():
        tasks, ran = set(), []

        async def work(n):
            await asyncio.sleep(0)
            ran.append(n)
            if n < 3:
                spawn(n + 1)

        def spawn(n):
            task = asyncio.create_task(work(n))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        spawn(1)
        await drain(tasks)
        assert ran == [1, 2, 3]
    run(go())
