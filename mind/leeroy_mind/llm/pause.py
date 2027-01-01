"""One process-wide admission gate for the owner's persisted GPU pause, also closed while a GPU run
of another process still holds the GPU (`held`: gputrain's late CLI-mode run)."""
import asyncio


class PauseGate:
    def __init__(self, paused=False):
        self.own = paused   # GpuControl's pause: his Free GPU, or a GPU run's own pause
        self.held = False   # another process's GPU run still holds the GPU, whatever the pause
        self._ready = asyncio.Event()
        if not paused:
            self._ready.set()
        self._active = set()
        self._pause_cancelled = set()
        self._lingering = set()

    @property
    def paused(self):
        """Closed: model requests are refused (GpuPaused) and wait() waits."""
        return self.own or self.held

    @paused.setter
    def paused(self, value):
        self.own = value

    def set(self, paused):
        self.own = paused
        self._sync()

    def hold(self, held):
        """Closes the gate while another process's GPU run holds the GPU (independent of the pause:
        ending the pause leaves it closed), and opens it again, unless a pause stands, once it does not."""
        self.held = bool(held)
        self._sync()

    def _sync(self):
        (self._ready.clear if self.paused else self._ready.set)()

    def check(self):
        if self.paused:
            from .client import GpuPaused
            raise GpuPaused('The GPU is paused.')

    async def wait(self):
        await self._ready.wait()

    async def run(self, factory):
        self.check()
        task = asyncio.create_task(factory())
        self._active.add(task)
        try:
            return await task
        except asyncio.CancelledError:
            if task in self._pause_cancelled and not asyncio.current_task().cancelling():
                from .client import GpuPaused
                raise GpuPaused('A GPU pause interrupted this request.') from None
            raise
        finally:
            self._active.discard(task)
            self._pause_cancelled.discard(task)

    def linger(self, work):
        """A request whose caller stopped waiting while its thread still runs: the next drain
        waits for it too, so a pause never unloads before a late load lands."""
        self._lingering.add(work)
        work.add_done_callback(self._lingered)

    def _lingered(self, work):
        self._lingering.discard(work)
        if not work.cancelled():
            work.exception()  # retrieved: the caller that would have read it is gone

    @property
    def lingering(self):
        """A request whose caller is gone is still out."""
        return bool(self._lingering)

    async def landed(self):
        """Wait until the lingering requests have ended. It cancels nothing."""
        if self._lingering:
            await asyncio.wait(tuple(self._lingering))

    async def drain(self):
        tasks = tuple(self._active)
        self._pause_cancelled.update(tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.landed()
