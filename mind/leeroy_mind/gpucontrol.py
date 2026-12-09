"""Owner-controlled GPU pause; no timer or background work may end it.

A GPU run (gputrain) pauses through the same action with its id (`action(..., run=id)`): the
stored pause then carries `{"run": id}`, and the run's restore ends it with the reason
`gpu_run`. His own Free GPU press while a run holds the pause takes the pause over (it becomes
his, with no new cleanup or unload) and tells the run, which ends `stopped_by_owner`."""
import asyncio
import json
import logging
import math
import re
import socket
import time
from pathlib import Path

from .llm.pause import PauseGate
from .logs import log

KEY = 'gpu:paused'
IN_GAME = 'Log out of WoW first: your game keeps the model loaded'
UNKNOWN = "Can't tell whether you're in WoW yet; try again in a moment."
STOPPING = 'GPU use is paused and will finish once the night has stopped.'
TAKEN_OVER = 'GPU use is paused. The GPU run stops and leaves the GPU free.'
RUN_STOPPING = 'GPU use resumes once the stopping GPU run has given the GPU back.'
JOINED = 'GPU use is paused. A stopping GPU run still holds the GPU and gives it back itself.'
RUN_ENDED = 'That GPU run is no longer under way: nothing was paused for it.'
PAUSE_WAIT_S = 60  # the op's wait for the night's cleanup; the pause then finishes by itself
REASONS = ('console', 'login', 'discord', 'gpu_run')
WORLDSERVER_CONF = Path(r'F:\azerothcore\build\bin\RelWithDebInfo\configs\worldserver.conf')
WORLD_PORT = 8085  # worldserver.conf's own default for WorldServerPort
WORLD_DIAL_S = 0.5
WORLD_TTL_S = 10.0  # a worldserver answer is reused this long (a closed port costs a 0.5 s dial)
WORLD_REFRESH_S = 5.0  # while his presence is unknown, the worldserver is dialled this often
WORLD_FRESH_S = 1.0  # a decision waits this long for a fresh answer, then counts it unknown
_WORLD_LINE = re.compile(r'^[ \t]*WorldServerPort[ \t]*=[ \t]*"?(\d{1,5})"?[ \t]*\r?$', re.MULTILINE)
_RUN_ID = re.compile(r'[a-z][a-z0-9-]{1,40}')


def since_value(raw):
    if raw is None:
        return None
    try:
        at = json.loads(raw)['at']
        return float(at) if type(at) in (float, int) and math.isfinite(at) and at >= 0 else 0.0
    except (ValueError, TypeError, KeyError):
        return 0.0  # a malformed stored pause must not silently enable the GPU


def run_value(raw):
    """The GPU run a stored pause belongs to, or None (his own Free GPU, or no pause)."""
    try:
        run = json.loads(raw).get('run')
    except (ValueError, TypeError, AttributeError):
        return None
    return run if isinstance(run, str) and _RUN_ID.fullmatch(run) else None


def attempt_value(raw):
    """The attempt a stored pause names (a CLI-mode run's hold records it beside the run), or None."""
    try:
        attempt = json.loads(raw).get('attempt')
    except (ValueError, TypeError, AttributeError):
        return None
    return attempt if type(attempt) is int and attempt >= 1 else None


def world_port(conf: Path) -> int:
    """worldserver.conf's WorldServerPort (that key only, the last one set); WORLD_PORT when it is
    absent or the file cannot be read."""
    try:
        text = Path(conf).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return WORLD_PORT
    ports = [int(p) for p in _WORLD_LINE.findall(text) if 0 < int(p) < 65536]
    return ports[-1] if ports else WORLD_PORT


def listening(port: int, *, timeout: float = WORLD_DIAL_S) -> bool:
    """Whether something accepts a TCP connection on 127.0.0.1:port within `timeout`."""
    try:
        socket.create_connection(('127.0.0.1', port), timeout=timeout).close()
    except OSError:
        return False
    return True


def world_server_listening(conf: Path | None = None) -> bool:
    """The worldserver's own port answers on this machine (it cannot be down while he plays)."""
    return listening(world_port(conf or WORLDSERVER_CONF))


def arguments(args):
    if not isinstance(args, dict) or set(args) != {'action'} or args['action'] not in (
            'status', 'pause', 'resume'):
        raise ValueError('gpu needs action: status, pause or resume')
    return dict(args)


class WorldWatch:
    """Whether the worldserver's port answers, without a dial on the event loop: the answer of a dial
    in a worker thread while it is at most WORLD_TTL_S old. With no fresh answer (none yet, or an old
    one, while a new dial runs) it says True: his presence then stays unknown, and an old "down" never
    counts as offline. With no event loop running, the dial is made at once.

    A fresh answer exists when a decision is made because GpuControl's refresher (keep_fresh) dials
    every WORLD_REFRESH_S while his presence is unknown, and because each decision (a pause, a run's
    pause, a go) first awaits fresh(), bounded by WORLD_FRESH_S; past that it stays unknown."""

    def __init__(self, conf):
        self._conf = conf
        self._up, self._at, self._task = True, -math.inf, None

    def _fresh(self):
        return time.monotonic() - self._at < WORLD_TTL_S

    def _dial(self):
        """The dial under way, or a new one (on the running loop)."""
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._refresh(), name='gpu-world-check')
        return self._task

    def __call__(self):
        if self._fresh():
            return self._up
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self._up, self._at = world_server_listening(self._conf()), time.monotonic()
            return self._up
        self._dial()
        return True  # no fresh answer: unknown, the fail-safe side

    async def fresh(self, timeout=WORLD_FRESH_S):
        """A fresh answer, waited for at most `timeout` (the dial goes on past it); False when none came."""
        if self._fresh():
            return True
        done, _ = await asyncio.wait({self._dial()}, timeout=timeout)
        if not done:
            log('gpu_world_check_slow', level=logging.WARNING, s=timeout)
            return False
        return self._fresh()

    async def keep_fresh(self, unknown):
        """The refresher: a dial every WORLD_REFRESH_S while `unknown()` (his presence is unknown), so
        the answer never grows old; none while it is known. One that dies logs a code, and answers then
        go back to unknown once they age."""
        try:
            while True:
                if unknown():
                    await asyncio.wait({self._dial()}, timeout=WORLD_TTL_S)
                await asyncio.sleep(WORLD_REFRESH_S)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log('gpu_world_refresher_failed', level=logging.WARNING, error=type(e).__name__)

    async def _refresh(self):
        try:
            up = await asyncio.to_thread(lambda: world_server_listening(self._conf()))
        except Exception:
            up = True  # a check that fails is never "offline"
        self._up, self._at = up, time.monotonic()

    async def close(self):
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


def _worldserver_conf(app):
    guild = getattr(app, 'guild', None)
    conf = getattr(getattr(guild, 'cfg', None), 'worldserver_conf', None)
    return conf if isinstance(conf, Path) else WORLDSERVER_CONF


async def loaded(admin, *, timeout=.5):
    """Ollama's /api/ps. The status strip's short timeout by default; None: the admin's own."""
    from .nightly.gpu import HttpOllamaAdmin
    if isinstance(admin, HttpOllamaAdmin):
        return await admin.loaded(timeout=timeout)
    if callable(getattr(admin, 'loaded', None)):
        return await admin.loaded()
    return [{'name': n, 'size_vram': 0} for n in await admin.loaded_models()]


class GpuControl:
    """`resume_hooks` are called with the reason each time resume_now ends a pause, and with
    'console_idle' at his Resume while `active_run()` names a GPU run and nothing is paused (the
    run hears it as his Abort only before or during its GPU part);
    `free_gpu_hooks` when his own pause arrives while `active_run()` names a GPU run (no await,
    either). `world_listening()` says whether the worldserver's port answers: while his presence
    is unknown and it does not, he cannot be in WoW, so presence counts as offline."""

    def __init__(self, app):
        self.app = app
        stored = app.store.get_meta(KEY)
        self.since = since_value(stored)
        self.run = run_value(stored) if self.since is not None else None  # the run whose pause this is
        self.resume_hooks = []
        self.free_gpu_hooks = []
        self.active_run = lambda: None  # gputrain.control sets it: the id of the run under way
        self.world_listening = self._world = WorldWatch(lambda: _worldserver_conf(app))
        app.register_background(self._keep_world)  # run() starts it, the shutdown cancels it
        self.gate = PauseGate(self.since is not None)
        self._lock = asyncio.Lock()
        self._restore_tasks = set()
        self._loaded = []
        self.unload_failed = self.gate.paused
        self._status_task = None
        self._status_at = -float('inf')
        self._finishing = None  # the pause's cleanup wait and unload, which may outlive the op
        self._finishing_run = None  # the GPU run whose own pause that cleanup is (None: his)
        self._ended = asyncio.Event()  # set when the pause in force ends; a new one for the next
        self.ends = 0  # how many pauses have ended
        app.arbiter.paused = self.gate.paused
        app.arbiter.on_login = lambda: self.resume_now('login')
        app.scheduler.gpu_gate = self.gate
        app.extractor.gpu_gate = self.gate
        app.writer.gpu_gate = self.gate
        if hasattr(app.llm, 'gpu_gate'):
            app.llm.gpu_gate = self.gate
        if hasattr(app.arbiter.admin, 'gpu_gate'):
            app.arbiter.admin.gpu_gate = self.gate
        voice = getattr(app, 'voice', None)
        if voice is not None and hasattr(voice, 'gpu_pins'):
            voice.gpu_pins.gpu_gate = self.gate
        app.register_shutdown_drain(self.close)

    @property
    def paused(self):
        """The pause (his Free GPU, or a GPU run's own). The gate may be closed beside it while a GPU run
        of another process still holds the GPU (PauseGate.held)."""
        return self.gate.own

    def _presence(self):
        """(known, online): known only from a hello on a live bridge; before the first one, while the
        bridge is down or when the session cannot be read, he may be in WoW."""
        app = self.app
        try:
            known = getattr(app, 'hello', None) is not None and app.bridge.connected
            online = app.world.human_online, app.night_scheduler.presence.online
        except Exception:
            return False, (None, None)
        return known, online

    def presence_unknown(self):
        known, online = self._presence()
        return not known or online[1] is None

    async def world_fresh(self, timeout=WORLD_FRESH_S):
        """Before a decision while his presence is unknown: a fresh worldserver answer, at most `timeout`
        away (a check without fresh(), as tests set, answers at once anyway)."""
        fresh = getattr(self.world_listening, 'fresh', None)
        if fresh is not None and self.presence_unknown():
            await fresh(timeout)

    async def _keep_world(self):
        await self._world.keep_fresh(self.presence_unknown)

    def refusal(self):
        app = self.app
        holders = app.arbiter.holders
        if 'human' in holders:
            return 'gpu_in_game', IN_GAME
        known, online = self._presence()
        if known and any(online):
            return 'gpu_in_game', IN_GAME
        if (not known or online[1] is None) and self._world_up():
            return 'gpu_presence_unknown', UNKNOWN
        if 'offline_raid' in holders:
            return 'gpu_held', 'An offline raid holds the GPU. Stop it in the Raid tab first.'
        other = holders - {'server', 'discord', 'voice_gpu', app.arbiter.borrow_holder}
        if other:
            # No training job takes a GPU lease today: lab trials and benchmarks are native body
            # jobs with no model. The words stay as a defence should one ever take a lease.
            return 'gpu_held', ('A Training lab trial holds the GPU. Stop it in the Training tab first.'
                if any('lab' in h or 'train' in h for h in other) else
                'A live GPU job holds the GPU (' + ', '.join(sorted(other)) + '). Stop it first.')
        return None, None

    def _world_up(self):
        """Whether the worldserver's port answers (the 11-30 dead end: with the worldserver down
        he cannot be in WoW). A check that fails counts as answering, so presence stays unknown.
        The default check (WorldWatch) never dials on the event loop."""
        try:
            return bool(self.world_listening())
        except Exception:
            return True

    def _active_run(self):
        try:
            return self.active_run()
        except Exception:
            return None

    def snapshot(self):
        return {'paused': self.paused, 'since': self.since, 'loaded': list(self._loaded),
                'holders': sorted(self.app.arbiter.holders), 'refusal': self.refusal()[1],
                'enabled': True, 'mind_down': False, 'unload_failed': self.unload_failed,
                'run': self._active_run() or self.run}

    async def status(self):
        try:
            self._loaded = await loaded(self.app.arbiter.admin)
        except Exception:
            if self.paused:
                self.unload_failed = True
            return {'ok': False, **self.snapshot(), 'error': 'gpu_status_failed',
                    'message': 'Ollama did not answer the GPU status request.'}
        if self.paused and not self._loaded:
            self.unload_failed = False
        return {'ok': True, **self.snapshot()}

    def refresh_status(self):
        now = asyncio.get_running_loop().time()
        if self._status_task is not None and not self._status_task.done():
            return
        if now - self._status_at < 5:
            return
        self._status_at = now
        self._status_task = asyncio.create_task(self._refresh_status(), name='gpu-residency')

    async def _refresh_status(self):
        try:
            await asyncio.wait_for(self.status(), 1)
        except TimeoutError:
            if self.paused:
                self.unload_failed = True

    async def action(self, args, *, run=None):
        """`run`: a GPU run's own pause (gputrain), stored with its id; only for `pause`."""
        action = arguments(args)['action']
        if run is not None and (action != 'pause' or not isinstance(run, str)
                                or not _RUN_ID.fullmatch(run)):
            raise ValueError('only a pause names a GPU run')
        if action == 'status':
            return await self.status()
        if action == 'resume':
            if not self.resume_now('console') and self._active_run() is not None:
                # Nothing paused (a GPU run's preflight or CPU work before its pause, or the run
                # past its GPU part): the run still hears his Resume. The pause is left as it is.
                self._tell(self.resume_hooks, 'gpu_resume_hook_failed', 'console_idle')
            await self.restore()
            held = getattr(self.app.arbiter, 'run_hold', None) is not None  # a stopping run still holds it
            return {'ok': True, **self.snapshot(), 'message': RUN_STOPPING if held else 'GPU use resumed.'}
        await self.world_fresh()  # his presence may hang on the worldserver: a fresh answer first
        async with self._lock:
            if run is not None and self._active_run() != run:
                # A run's pause that waited past its run (the run gave up on it): it pauses nothing.
                log('gpu_pause_refused', reason='gpu_run_ended')
                return {'ok': False, **self.snapshot(), 'error': 'gpu_run_ended', 'message': RUN_ENDED}
            if run is None and self.paused and self.run is not None:
                return self._take_over()
            code, reason = self.refusal()
            if code:
                log('gpu_pause_refused', reason=code)
                return {'ok': False, **self.snapshot(), 'error': code, 'message': reason}
            if run is None and self._active_run() is not None:
                self._tell(self.free_gpu_hooks, 'gpu_free_hook_failed')  # the run ends stopped_by_owner
            finishing = self._finishing
            # A pause already finishing is joined; one a resume interrupted is started afresh.
            if not self.paused or finishing is None or finishing.done():
                if not self.paused:
                    self.since = self.app.clock.now()
                    self.run = run
                    stored = {'at': self.since} if run is None else {'at': self.since, 'run': run}
                    with self.app.store.transaction():
                        self.app.store.set_meta(KEY, json.dumps(stored))
                # Preempt first, as his login does: the night and the booth are told to stop
                # before the gate closes, so they end interrupted at their next await rather
                # than failing on GpuPaused at their next model step.
                self._stop_gpu_work()
                self.unload_failed = True
                self.gate.set(True)
                self.app.arbiter.paused = True
                self.app.arbiter.needs_live_reload = True
                try:
                    server = getattr(self.app, 'server', None)
                    if server is not None:
                        await server.lease._release('gpu_pause')
                        await server.engine.tick(self.app.clock.now())
                    if not self.paused:
                        return self._interrupted()
                    discord = getattr(self.app, 'discord_talk', None)
                    if discord is not None:
                        await discord._release()
                    voice = getattr(self.app, 'voice', None)
                    tasks = tuple(getattr(voice, '_gpu_tasks', ()))
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                except Exception:
                    return self._failed([], 0)
                if not self.paused:
                    return self._interrupted()
                if finishing is not None and not finishing.done():
                    finishing.cancel()  # its pause was resumed: this one replaces it
                finishing = self._finishing = asyncio.create_task(self._finish(), name='gpu-pause')
                self._finishing_run = run
        # Outside the control lock, so Resume is never queued behind a slow cleanup. The pause
        # ending (his login, post or Resume) ends the wait too: the cleanup then stops at its next
        # step, and a hand-over that waits on a GPU run waiting on this op is never held up.
        await self._until_over(finishing, self._ended, PAUSE_WAIT_S)
        if not self.paused:
            return self._interrupted()
        if not finishing.done() or finishing.cancelled():  # still stopping, or a newer pause took over
            return {'ok': True, **self.snapshot(), 'pending': True, 'message': STOPPING}
        return finishing.result()

    @staticmethod
    async def _until_over(task, ended, timeout):
        waiter = asyncio.ensure_future(ended.wait())
        try:
            await asyncio.wait({task, waiter}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()

    async def settle(self, timeout):
        """A GPU run's pause, once its op answered: until the pause's cleanup (its wait and unload,
        which may outlive the op) is over. 'done' (over, still paused), 'ended' (the pause ended:
        his login, post or Resume; the cleanup stops at its next step) or 'busy' (`timeout` passed
        with the cleanup still under way: it may yet unload every model Ollama lists)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        ended = self._ended
        while self.paused and not ended.is_set():
            task = self._finishing
            if task is None or task.done():
                return 'done'
            left = deadline - loop.time()
            if left <= 0:
                return 'busy'
            await self._until_over(task, ended, left)
        return 'ended'

    def in_cleanup(self, run):
        """Whether the calling task is the cleanup of GPU run `run`'s own pause (its preempt call). His
        own Free GPU's cleanup is not: it waits for a run's hand-back as any hand-over does."""
        return (run is not None and self._finishing is not None and self._finishing_run == run
                and asyncio.current_task() is self._finishing)

    def _stop_gpu_work(self):
        """The night's, the booth's and the Render selfies run's own stop requests, with no await
        (the image stages are the night's, so their worker trees end with it). _finish then waits
        for the cleanup."""
        self.app.night_scheduler._stop_run()
        self.app.arbiter.cancel_borrow('gpu_pause')
        booth = getattr(self.app, 'selfie_booth', None)
        if booth is not None:
            booth.stop()
        manual = getattr(self.app, 'selfie_manual', None)
        if manual is not None:
            manual.stop('gpu_pause')

    async def _finish(self):
        """Wait for the night's and the booth's cleanup through the existing preempt, then unload
        every model Ollama lists. The cleanup wait is outside the arbiter's lock, so his login's
        hand-over is never held behind a slow worker tree."""
        names, freed = [], 0
        arbiter = self.app.arbiter
        if getattr(arbiter, 'run_hold', None) is not None:
            # A GPU run of another process still holds the GPU (gputrain): the pause stands at once, and
            # nothing is preempted or unloaded beside that run, which gives the GPU back by itself.
            self.unload_failed = False
            log('gpu_paused', unloaded=0, vram_mb=0, joined=arbiter.run_hold)
            return {'ok': True, **self.snapshot(), 'unloaded': [], 'freed_bytes': 0, 'message': JOINED}
        try:
            await arbiter.wait_borrow()
            if arbiter._preempt is not None:
                await arbiter._preempt()
            async with arbiter._lock:
                if not self.paused:
                    return self._interrupted()
                await self.gate.drain()
                self._loaded = await loaded(arbiter.admin, timeout=None)
                for model in tuple(self._loaded):
                    if not self.paused:
                        break  # a login or his post superseded this pause
                    await arbiter.admin.unload(model['name'])
                    names.append(model['name'])
                    freed += model['size_vram']
                    self._loaded = [m for m in self._loaded if m['name'] != model['name']]
                self._loaded = [m for m in self._loaded if m['name'] not in names]
        except Exception as e:
            log('gpu_pause_failed', level=logging.WARNING, reason=type(e).__name__)
            return self._failed(names, freed)
        if not self.paused:
            return self._interrupted()
        self.unload_failed = False
        log('gpu_paused', unloaded=len(names), vram_mb=round(freed / 1048576))
        return {'ok': True, **self.snapshot(), 'unloaded': names, 'freed_bytes': freed}

    def _failed(self, names, freed):
        self.unload_failed = True
        return {'ok': False, **self.snapshot(), 'error': 'gpu_pause_failed',
                'unloaded': names, 'freed_bytes': freed,
                'message': 'GPU use is paused, but unloading did not finish. Try Free GPU again.'}

    def _interrupted(self):
        return {'ok': False, **self.snapshot(), 'error': 'gpu_resumed',
                'message': 'GPU use resumed after your login or Discord post.'}

    def _take_over(self):
        """His Free GPU while a GPU run holds the pause: the pause becomes his (stored without the
        run, so it outlives the run and a restart), nothing more is stopped or unloaded (the run's
        own model is the run's to take away), and the run is told."""
        ended, self.run = self.run, None
        try:
            with self.app.store.transaction():
                self.app.store.set_meta(KEY, json.dumps({'at': self.since}))
        except Exception as e:
            log('gpu_pause_store_failed', level=logging.WARNING, reason=type(e).__name__)
        log('gpu_pause_taken_over', run=ended)
        self._tell(self.free_gpu_hooks, 'gpu_free_hook_failed')
        return {'ok': True, **self.snapshot(), 'unloaded': [], 'freed_bytes': 0, 'message': TAKEN_OVER}

    @staticmethod
    def _tell(hooks, failed, *args):
        for hook in tuple(hooks):
            try:
                hook(*args)
            except Exception as e:
                log(failed, level=logging.WARNING, error=type(e).__name__)

    def resume_now(self, reason):
        if reason not in REASONS:
            raise ValueError('invalid GPU resume reason')
        if not self.paused:
            return False
        self._end_pause(reason)
        self._tell(self.resume_hooks, 'gpu_resume_hook_failed', reason)
        if reason != 'console':
            task = asyncio.create_task(self.restore(), name='gpu-resume')
            self._restore_tasks.add(task)
            task.add_done_callback(self._restored)
        return True

    def hold_for_run(self, run, attempt=None):
        """At start: a GPU run of another process (CLI mode) is still giving the GPU back, so this mind
        starts paused for it: a stored pause naming the run (and its `attempt`, when given), as the run's
        own would be (nothing runs yet, so nothing is stopped or unloaded). A pause already in force (his
        own Free GPU, or a run's) stays as it is. True when it paused. The gate closes before the store: a
        failed write still pauses. `run` None (the run's id could not be read): a stored pause that names
        no run, which a later start keeps as his own (the fail-safe side); the caller ends it by its
        `since`."""
        if run is not None and (not isinstance(run, str) or not _RUN_ID.fullmatch(run)):
            raise ValueError('a run id names the pause')
        if attempt is not None and (type(attempt) is not int or attempt < 1):
            raise ValueError('an attempt is a positive int')
        if self.paused:
            return False
        self.since, self.run = self.app.clock.now(), run
        self.unload_failed = True
        self.gate.set(True)
        self.app.arbiter.paused = True
        self.app.arbiter.needs_live_reload = True
        log('gpu_paused_for_run', run=run or '-')
        try:
            with self.app.store.transaction():
                stored = {'at': self.since} if run is None else {'at': self.since, 'run': run}
                if run is not None and attempt is not None:
                    stored['attempt'] = attempt
                self.app.store.set_meta(KEY, json.dumps(stored))
        except Exception as e:
            log('gpu_pause_store_failed', level=logging.WARNING, reason=type(e).__name__)
        return True

    def forget_run_pause(self):
        """At start: a stored pause a GPU run left behind (it names the run: the mind stopped
        mid-run) ends; his own Free GPU, which names no run, stays. No hook, no restore task
        (nothing runs yet). True when it ended one."""
        if not self.paused or self.run is None:
            return False
        self._end_pause('gpu_run')
        return True

    def _end_pause(self, reason):
        # Open the gate before the store: a failed delete must never keep members silent while
        # he plays. The stored pause then outlives this one (a restart would pause again).
        self.since = None
        self.run = None
        self.unload_failed = False
        self.app.arbiter.paused = False
        self.gate.set(False)
        ended, self._ended = self._ended, asyncio.Event()
        ended.set()
        self.ends += 1
        log('gpu_resumed', reason=reason)
        try:
            with self.app.store.transaction():
                self.app.store.conn.execute('DELETE FROM meta WHERE key=?', (KEY,))
        except Exception as e:
            log('gpu_resume_store_failed', level=logging.WARNING, reason=type(e).__name__)

    def _restored(self, task):
        self._restore_tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log('gpu_resume_failed', reason=type(task.exception()).__name__)

    async def restore(self):
        async with self._lock:
            if self.paused or self.app.stopping:
                return
            server = getattr(self.app, 'server', None)
            if server is not None and server.config.enabled:
                await server.lease.tick(self.app.clock.now())
                await server.lease.handback()

    async def close(self):
        await self._world.close()
        tasks = tuple(self._restore_tasks) + tuple(
            t for t in (self._status_task, self._finishing) if t is not None)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
