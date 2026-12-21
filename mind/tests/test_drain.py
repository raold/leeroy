"""conftest.drain(): until a live task set, which done callbacks shrink, has finished."""
import asyncio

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
