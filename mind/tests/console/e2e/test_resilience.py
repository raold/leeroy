import asyncio
import json

import pytest

from .test_tabs import open_console, tab_names, visit


@pytest.mark.parametrize("broken_body", ["{", json.dumps({"roster": [None]})])
def test_malformed_poll_keeps_last_good_data_and_recovers(rehearsal, broken_body):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            panel = await visit(r.page, "guild")
            await expect(panel).to_contain_text("Juniper")
            async def broken(route):
                await route.fulfill(status=200, content_type="application/json", body=broken_body)
            await r.page.route("**/api/guild", broken)
            await visit(r.page, "raid")
            await visit(r.page, "guild")
            await expect(r.page.locator("#guild-stale")).to_contain_text("Stale: keeping the last good data")
            await expect(panel).to_contain_text("Juniper")
            await r.page.unroute("**/api/guild", broken)
            await visit(r.page, "raid")
            await visit(r.page, "guild")
            await expect(r.page.locator("#guild-stale")).to_be_hidden()
            await expect(panel).to_contain_text("Juniper")
            assert not r.errors, r.errors
    asyncio.run(run())


def test_discord_malformed_refresh_keeps_messages_draft_and_recovers(rehearsal):
    async def run():
        from playwright.async_api import expect
        from leeroy_mind.discord import store
        async with rehearsal() as r:
            store.post(r.app.store, channel="general", author=101, origin="mind",
                       text="Fixture Discord message", now=r.app.clock.now())
            await open_console(r)
            await r.page.locator('#dc-channels [data-view="d:general"]').click()
            await expect(r.page.locator("#feed")).to_contain_text("Fixture Discord message")
            draft = r.page.locator("#dc-text")
            await draft.fill("Unsent fixture draft")
            async def broken(route):
                response = await route.fetch(); data = await response.json()
                data["members"] = [None]
                await route.fulfill(response=response, json=data)
            await r.page.route("**/api/discord?*", broken)
            await r.page.evaluate("async () => (await import('/static/js/comms/discordstate.mjs')).refreshDiscord()")
            await expect(r.page.locator("#comms-stale")).to_contain_text("Stale:")
            await expect(r.page.locator("#feed")).to_contain_text("Fixture Discord message")
            await expect(draft).to_have_value("Unsent fixture draft")
            await r.page.unroute("**/api/discord?*", broken)
            await r.page.evaluate("async () => (await import('/static/js/comms/discordstate.mjs')).refreshDiscord()")
            await expect(r.page.locator("#comms-stale")).to_be_hidden()
            await expect(draft).to_have_value("Unsent fixture draft")
            # Whole-item budgets can omit every item without implying an empty store.
            async def omitted(route):
                response = await route.fetch(); data = await response.json()
                for key in ("messages", "quotes", "pins", "threads"):
                    data[key] = []
                data["limited"] = {"messages": True, "quotes": False, "pins": True, "threads": True}
                await route.fulfill(response=response, json=data)
            await r.page.route("**/api/discord?*", omitted)
            await r.page.evaluate("async () => (await import('/static/js/comms/discordstate.mjs')).refreshDiscord()")
            await expect(r.page.locator("#feed")).to_contain_text("Earlier messages remain saved.")
            await expect(r.page.locator("#feed")).not_to_contain_text("Nothing said here yet")
            for shelf, empty in (("pins", "No pinned messages"), ("threads", "No threads here yet")):
                await r.page.locator("#dc-" + shelf).click()
                await expect(r.page.locator("#dc-panel")).to_contain_text("More remain saved.")
                await expect(r.page.locator("#dc-panel")).not_to_contain_text(empty)
            await expect(draft).to_have_value("Unsent fixture draft")
            await r.page.unroute("**/api/discord?*", omitted)
            assert not r.errors, r.errors
    asyncio.run(run())


def test_insight_bad_claim_list_keeps_card_budget_and_draft(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r); await visit(r.page, "personas")
            await r.page.get_by_role("button", name="Profile of Arkon", exact=True).click()
            budget = r.page.get_by_label("Awareness token budget")
            await budget.select_option("small")
            await r.page.locator("#insight-line").fill("Unsent claim fixture")
            before = await r.page.locator("#insight-card").inner_text()
            async def broken(route):
                response = await route.fetch(); data = await response.json()
                data["claims"] = {"state": "ok", "live": [None], "history": []}
                await route.fulfill(response=response, json=data)
            await r.page.route("**/api/persona/insight?*", broken)
            await budget.focus()
            await r.page.evaluate("async () => (await import('/static/js/insight.mjs')).pollInsight(101)")
            await expect(r.page.locator("#personas-stale")).to_contain_text("Stale:")
            await expect(budget).to_be_focused(); await expect(budget).to_have_value("small")
            await expect(r.page.locator("#insight-card")).to_have_text(before)
            await expect(r.page.locator("#insight-line")).to_have_value("Unsent claim fixture")
            await r.page.unroute("**/api/persona/insight?*", broken)
            await r.page.evaluate("async () => (await import('/static/js/insight.mjs')).pollInsight(101)")
            await expect(r.page.locator("#personas-stale")).to_be_hidden()
            assert not r.errors, r.errors
    asyncio.run(run())


def test_ops_unknown_status_is_stale_and_dialog_keyboard_returns_focus(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            r.console.s.ops_actions = True
            await open_console(r); await visit(r.page, "ops")
            opener = r.page.get_by_role("button", name="Take a snapshot", exact=True)
            await expect(opener).to_be_enabled(); await opener.focus()
            await r.page.keyboard.press("Enter")
            dialog = r.page.locator("#ops-action-dialog")
            await expect(dialog).to_be_visible()
            await r.page.get_by_label("Snapshot label", exact=True).fill("fixture")
            await r.page.locator("#ops-action-cancel").focus(); await r.page.keyboard.press("Tab")
            assert await r.page.evaluate("document.activeElement.closest('dialog') !== null")
            await r.page.keyboard.press("Escape")
            await expect(dialog).not_to_be_visible(); await expect(opener).to_be_focused()
            async def broken(route):
                await route.fulfill(status=200, content_type="application/json", json={
                    "enabled": True, "reason": "", "operation": {"id": "fixture", "action": "snapshot",
                        "state": "unknown-state", "message": "Malformed fixture state"}})
            await r.page.route("**/api/ops/action", broken)
            await r.page.evaluate("async () => (await import('/static/js/opsactions.mjs')).refreshActions()")
            await expect(r.page.locator("#ops-stale")).to_contain_text("Stale:")
            await expect(r.page.locator("#ops-action-message")).to_contain_text("unavailable")
            await r.page.unroute("**/api/ops/action", broken)
            await r.page.evaluate("async () => (await import('/static/js/opsactions.mjs')).refreshActions()")
            await expect(r.page.locator("#ops-stale")).to_be_hidden()
            await expect(opener).to_be_enabled()
            assert not r.console._ops_actions.operation
            assert not r.errors, r.errors
    asyncio.run(run())


def test_keyboard_tabs_focus_ring_and_gallery_trap_return(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            tabs = await tab_names(r.page)
            await r.page.locator("#t-comms").focus()
            start = tabs.index('comms')
            for tab in tabs[start+1:] + tabs[:start+1]:
                await r.page.keyboard.press("ArrowRight")
                button = r.page.locator("#t-" + tab)
                await expect(button).to_be_focused()
                await expect(button).to_have_attribute("aria-selected", "true")
                assert await button.evaluate("e => getComputedStyle(e).outlineStyle !== 'none'")
                # Tab leaves the roving tablist into the main scroll region, then controls.
                await r.page.keyboard.press("Tab")
                await expect(r.page.locator("main")).to_be_focused()
                await r.page.keyboard.press("Shift+Tab")
                await expect(button).to_be_focused()
            await r.page.keyboard.press("End")
            await expect(r.page.locator("#t-mind")).to_be_focused()
            await r.page.keyboard.press("Home")
            await expect(r.page.locator("#t-" + tabs[0])).to_be_focused()
            for _ in range(tabs.index("personas")):
                await r.page.keyboard.press("ArrowRight")
            gallery_requested, release_gallery = asyncio.Event(), asyncio.Event()
            async def loading_gallery(route):
                gallery_requested.set()
                await release_gallery.wait()
                await route.continue_()
            await r.page.route("**/api/selfies/gallery?*", loading_gallery)
            opener = r.page.get_by_role("button", name="Browse photos of Arkon", exact=True).first
            await opener.focus()
            await r.page.keyboard.press("Enter")
            dialog = r.page.get_by_role("dialog")
            await expect(dialog).to_be_visible()
            close = dialog.get_by_role("button", name="Close", exact=True)
            await expect(close).to_be_focused()
            try:
                await asyncio.wait_for(gallery_requested.wait(), 5)
                # Only Close is enabled while the response is held. Loading must
                # remain trapped, but its tab order is not the loaded tab order.
                await r.page.keyboard.press("Shift+Tab")
                await expect(close).to_be_focused()
            finally:
                release_gallery.set()
            await expect(dialog.locator(".gallery-strip button").first).to_be_visible()
            await expect(dialog.get_by_role("button", name="Next", exact=True)).to_be_enabled()
            # Reproduce the old flaky interleaving: Shift+Tab happened while
            # loading, then Next became enabled before Tab. Next is correct.
            await r.page.keyboard.press("Tab")
            await expect(dialog.get_by_role("button", name="Next", exact=True)).to_be_focused()
            await close.focus()
            await r.page.keyboard.press("Shift+Tab")
            await expect(dialog.locator(".gallery-strip button").last).to_be_focused()
            await r.page.keyboard.press("Tab")
            await expect(close).to_be_focused()
            await r.page.unroute("**/api/selfies/gallery?*", loading_gallery)
            await r.page.keyboard.press("Escape")
            await expect(dialog).to_have_count(0)
            await expect(opener).to_be_focused()
            await r.page.locator("#t-personas").focus()
            await expect(r.page.locator("#t-personas")).to_be_focused()
            await r.page.keyboard.press("End")
            await expect(r.page.locator("#t-mind")).to_have_attribute("aria-selected", "true")
            await expect(r.page.locator("#t-mind")).to_be_focused()
            stop = r.page.locator('button[data-svc="mind"][data-act="stop"]')
            r.expected_http_errors.add(("/api/control", 409))  # explicit confirmation required
            await stop.focus()
            await r.page.keyboard.press("Enter")
            confirmation = r.page.get_by_role("alertdialog")
            await expect(confirmation).to_be_visible()
            await expect(r.page.locator("#confirm-no")).to_be_focused()
            await r.page.keyboard.press("Shift+Tab")
            await expect(r.page.locator("#confirm-yes")).to_be_focused()
            await r.page.keyboard.press("Tab")
            await expect(r.page.locator("#confirm-no")).to_be_focused()
            await r.page.keyboard.press("Escape")
            await expect(confirmation).to_be_hidden()
            await expect(stop).to_be_focused()
            assert not r.handle.acts  # keyboard cancellation never stopped the rehearsal
            assert not r.errors, r.errors
    asyncio.run(run())


def test_large_gallery_keeps_every_displayed_thumbnail_loaded(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await visit(r.page, "personas")
            async def large_gallery(route):
                response = await route.fetch()
                data = await response.json()
                photo = data["view"]["photos"][0]
                data["view"]["photos"] = [dict(photo, id=f"fixture-{i}", rendered=1000-i,
                    cover=False, thumbnail=photo["thumbnail"] + f"&fixture={i}") for i in range(100)]
                await route.fulfill(response=response, json=data)
            async def thumbnail(route):
                # Reuse an invented fixture image, with distinct cache keys.
                response = await route.fetch(url=route.request.url.split("&fixture=")[0])
                await route.fulfill(response=response)
            await r.page.route("**/api/selfies/photo?*fixture=*", thumbnail)
            await r.page.route("**/api/selfies/gallery?*", large_gallery)
            await r.page.get_by_role("button", name="Browse photos of Arkon", exact=True).first.click()
            dialog = r.page.get_by_role("dialog")
            for start, count in ((0, 32), (32, 32), (64, 32), (96, 4)):
                if start:
                    await dialog.get_by_role("button", name=f"Photo {start}", exact=True).click()
                    await dialog.get_by_role("button", name="Next", exact=True).click()
                await expect(dialog.locator(".gallery-strip button")).to_have_count(count)
                await expect(dialog.locator(".gallery-strip img")).to_have_count(count)
                await expect(dialog.get_by_role("button", name=f"Photo {start + 1}", exact=True)).to_have_attribute("aria-current", "true")
                await expect(dialog.locator(".gallery-image")).to_be_visible()
            await dialog.get_by_role("button", name="Previous", exact=True).click()
            await expect(dialog.get_by_role("button", name="Photo 96", exact=True)).to_have_attribute("aria-current", "true")
            await expect(dialog.locator(".gallery-strip img")).to_have_count(32)
            await dialog.get_by_role("button", name="Close", exact=True).click()
            # Thumbnails and status-pushed gallery reads may still be in their handlers: let them finish before
            # the browser closes, as the roster test does (#731 item 4).
            await r.page.unroute_all(behavior="wait")
            assert not r.errors, r.errors
    asyncio.run(run())


def test_mind_bridge_and_voice_down_up_are_words_on_every_tab(rehearsal):
    async def run():
        from playwright.async_api import expect
        from console.test_console_voice import FakeVoice
        from leeroy_mind.console.voicelink import RETRY_MAX_S
        from leeroy_mind.console.ws import WsClient
        from selfies.fakes import until
        async with rehearsal() as r:
            fake = FakeVoice()
            await fake.start()
            r.ports.add(fake.port)
            r.console.s.voice_enabled = True
            r.console.s.voice_ui_port = fake.port
            r.console.relay._connect = WsClient.connect
            r.console.relay._retry_s = 0.05
            try:
                await open_console(r)
                await expect(r.page.locator("#s-vlink")).to_contain_text("voice linked")
                await r.bridge.go_down()
                await expect(r.page.locator("#s-bridge")).to_contain_text("down")
                for tab in await tab_names(r.page):
                    await visit(r.page, tab)
                    await expect(r.page.locator("#s-bridge")).to_contain_text("down")
                await r.bridge.come_up()
                # The roster's online set survives disconnect. Wait for the greeted
                # transport that this fixture's tcp() reports to the status strip.
                # Backoff.next() caps its jitter at _maximum; allow the greeting too.
                await until(lambda: r.bridge._client is not None and r.bridge._client_ready.is_set(),
                            r.app.bridge._backoff._maximum + 2)
                await expect(r.page.locator("#s-bridge")).not_to_contain_text("down")
                await fake.close()
                await expect(r.page.locator("#s-vlink")).to_contain_text("voice service down")
                for tab in await tab_names(r.page):
                    await visit(r.page, tab)
                    await expect(r.page.locator("#s-vlink")).to_contain_text("voice service down")
                fake.peers.clear()
                await fake.start()
                r.ports.add(fake.port)
                r.console.s.voice_ui_port = fake.port
                # While the service was away the relay's waits grew to RETRY_MAX_S, so its next
                # try can come that long after the start: wait for its link, then for the strip.
                await until(lambda: r.console.relay.connected, RETRY_MAX_S + 2)
                await expect(r.page.locator("#s-vlink")).to_contain_text("voice linked")
                await r.stop_mind()
                await expect(r.page.locator("#s-mind")).to_contain_text("mind stopped")
                for tab in await tab_names(r.page):
                    await visit(r.page, tab)
                    await expect(r.page.locator("#s-mind")).to_contain_text("mind stopped")
                await r.start_mind()
                # This fixture has no mind.log growth hint: the settled process probe
                # discovers an external start on its next 15 s pass, plus the 2 s strip.
                from leeroy_mind.console.app import SNAPSHOT_S, STATUS_S
                await expect(r.page.locator("#s-mind")).to_contain_text(
                    "mind running", timeout=(SNAPSHOT_S + STATUS_S) * 1000)
                assert not r.errors, r.errors
            finally:
                await fake.close()
    asyncio.run(run())


def test_a_health_reply_older_than_a_status_push_never_puts_its_strip_back(rehearsal):
    """#731 item 3 (#733's red 98928231): the Mind tab's health reply carries the strip it took when its read
    began. A status push that lands while the read is out is newer, so the reply must not put the older strip
    back. A strip from a restarted console (another epoch, its sequence started again) always applies.
    Every text the pill takes is recorded: while the console is new its strip still settles and pushes, and a
    later push would hide an older strip that was put back for a moment."""
    async def run():
        from playwright.async_api import expect
        from console.test_console_voice import FakeVoice
        from leeroy_mind.console.ws import WsClient

        def mark(event):  # a log line that shows when renderHealth has drawn this reply (its strip is set with it)
            return [{"ts": "2026-12-23T12:00:00", "level": "INFO", "event": event, "fields": {}}]

        async def record(page):  # from now on, each text the voice pill takes
            await page.evaluate("""() => {
              const pill = document.getElementById("s-vlink");
              window.vlinkSeen = [];
              if (!window.vlinkObserver) {
                window.vlinkObserver = new MutationObserver(() => window.vlinkSeen.push(pill.textContent));
                window.vlinkObserver.observe(pill, { subtree: true, childList: true, characterData: true });
              }
            }""")

        async def recorded(page):
            return await page.evaluate("() => window.vlinkSeen.slice()")

        async with rehearsal() as r:
            fake = FakeVoice()
            await fake.start()
            r.ports.add(fake.port)
            r.console.s.voice_enabled = True
            r.console.s.voice_ui_port = fake.port
            r.console.relay._connect = WsClient.connect
            r.console.relay._retry_s = 0.05
            vlink, log = r.page.locator("#s-vlink"), r.page.locator("#h-log")
            taken, release, restart, done = asyncio.Event(), asyncio.Event(), asyncio.Event(), asyncio.Event()
            reads, older = [], {}

            async def health(route):
                reads.append(1)
                try:
                    if len(reads) == 1:  # the first read takes its strip now, and its reply lands after the push
                        response = await route.fetch()
                        body = await response.json()
                        older.update(body["strip"])
                        taken.set()
                        await asyncio.wait_for(release.wait(), 30)
                        await route.fulfill(response=response, json={**body, "log": mark("older_reply")})
                    elif len(reads) == 2:  # a restarted console's strip: another epoch, a lower sequence
                        await asyncio.wait_for(restart.wait(), 60)
                        response = await route.fetch()
                        body = await response.json()
                        await route.fulfill(response=response, json={
                            **body, "strip": {**older, "epoch": "restarted-console", "seq": 0},
                            "log": mark("restarted_console")})
                    else:  # later polls wait, so none corrects the strip while it is checked
                        await done.wait()
                        await route.continue_()
                except Exception:
                    if not done.is_set():
                        raise

            await r.page.route("**/api/health", health)
            try:
                await open_console(r)
                await expect(vlink).to_contain_text("voice linked")
                await visit(r.page, "mind")
                await asyncio.wait_for(taken.wait(), 10)
                assert older["voice"] == {"enabled": True, "service": True, "link": True}
                await fake.close()
                await expect(vlink).to_contain_text("voice service down")  # the push
                await record(r.page)
                release.set()
                await expect(log).to_contain_text("older_reply")  # drawn: its strip was weighed in the same task
                seen = await recorded(r.page)
                assert not [t for t in seen if "voice linked" in t], seen
                await expect(vlink).to_contain_text("voice service down")
                await record(r.page)
                restart.set()
                await visit(r.page, "ops")
                await visit(r.page, "mind")
                await expect(log).to_contain_text("restarted_console")
                seen = await recorded(r.page)
                assert [t for t in seen if "voice linked" in t], seen  # the restarted console's strip applied
                assert not r.errors, r.errors
            finally:
                await r.page.unroute_all(behavior="ignoreErrors")
                done.set()
                release.set()
                restart.set()
                await fake.close()
    asyncio.run(run())


def test_the_voice_row_never_shows_an_older_health_reply_s_process_over_the_strip(rehearsal):
    """#731 item 5 (#739 r1 M3): #739 keeps a newer status push over an older health reply's strip, but the Mind tab's
    voice row read its process facts (the voice lock, its pid) from the latest reply drawn, whatever its age. The voice
    service stops while a read is out: the strip says "voice service down", and the reply, taken while the service ran,
    put "running", its old pid and Restart/Stop back on the row until the next poll. A reply as new as the strip still
    counts its lock (a service starting holds the lock before it links). The rehearsal runs no voice process, so each
    reply here says the lock was held (pid 4321), as the real one does while the service runs."""
    async def run():
        from playwright.async_api import expect
        from console.test_console_voice import FakeVoice
        from leeroy_mind.console.ws import WsClient

        def mark(event):  # a log line that shows when renderHealth has drawn this reply (the row is drawn with it)
            return [{"ts": "2026-12-24T12:00:00", "level": "INFO", "event": event, "fields": {}}]

        def held(body, event):  # the reply of a read that began while the voice service held its lock
            return {**body, "voice": {**body["voice"], "lock": True, "pid": 4321, "detail": ""}, "log": mark(event)}

        async with rehearsal() as r:
            fake = FakeVoice()
            await fake.start()
            r.ports.add(fake.port)
            r.console.s.voice_enabled = True
            r.console.s.voice_ui_port = fake.port
            r.console.relay._connect = WsClient.connect
            r.console.relay._retry_s = 0.05
            vlink, log = r.page.locator("#s-vlink"), r.page.locator("#h-log")
            state, proc = r.page.locator("#w-state"), r.page.locator("#w-proc")
            taken, release, current, done = asyncio.Event(), asyncio.Event(), asyncio.Event(), asyncio.Event()
            reads, first = [], {}

            async def health(route):
                reads.append(1)
                try:
                    if len(reads) == 1:  # taken now, while the service runs; its reply lands after the stop's push
                        response = await route.fetch()
                        body = await response.json()
                        first.update(body["voice"])
                        taken.set()
                        await asyncio.wait_for(release.wait(), 30)
                        await route.fulfill(response=response, json=held(body, "older_reply"))
                    elif len(reads) == 2:  # taken after the push: as new as the strip
                        await asyncio.wait_for(current.wait(), 60)
                        response = await route.fetch()
                        body = await response.json()
                        await route.fulfill(response=response, json=held(body, "current_reply"))
                    else:  # later polls wait, so none corrects the row while it is checked
                        await done.wait()
                        await route.continue_()
                except Exception:
                    if not done.is_set():
                        raise

            await r.page.route("**/api/health", health)
            try:
                await open_console(r)
                await expect(vlink).to_contain_text("voice linked")
                await visit(r.page, "mind")
                await asyncio.wait_for(taken.wait(), 10)
                assert first["service"] is True  # read with the relay up (r1): the reply's facts predate the stop
                await fake.close()
                await expect(vlink).to_contain_text("voice service down")  # the push
                release.set()
                await expect(log).to_contain_text("older_reply")  # drawn: the row was drawn in the same task
                await expect(state).to_contain_text("stopped")
                await expect(proc).to_have_text("none")
                await expect(vlink).to_contain_text("voice service down")
                current.set()
                await expect(log).to_contain_text("current_reply", timeout=15000)  # the next poll's, 5 s on
                await expect(state).to_contain_text("running")  # its lock counts: the strip is no newer
                await expect(proc).to_have_text("pid 4321")
                assert not r.errors, r.errors
            finally:
                await r.page.unroute_all(behavior="ignoreErrors")
                done.set()
                release.set()
                current.set()
                await fake.close()
    asyncio.run(run())


def voice_rehearsal(r):
    """A FakeVoice the relay links to, as #739's tests set it up."""
    from console.test_console_voice import FakeVoice
    from leeroy_mind.console.ws import WsClient
    fake = FakeVoice()
    r.console.s.voice_enabled = True
    r.console.relay._connect = WsClient.connect
    r.console.relay._retry_s = 0.05
    return fake


def test_the_voice_row_drops_a_lock_read_before_a_stop_its_reply_s_strip_shows(rehearsal):
    """#748 r1 I1: _health reads the relay state and the voice lock before its Ollama, GPU and endpoint probes, and
    takes the strip after them. A stop in that gap gives a reply whose strip is current (it applies, "voice service
    down") while its lock and pid were read with the service up. The reply's own voice.service says when they were
    read: up, under a strip that now says down, they predate the stop, and the row drops them, only them."""
    async def run():
        from playwright.async_api import expect

        def mark(event):  # a log line that shows when renderHealth has drawn this reply (the row is drawn with it)
            return [{"ts": "2026-12-24T12:00:00", "level": "INFO", "event": event, "fields": {}}]

        async with rehearsal() as r:
            fake = voice_rehearsal(r)
            await fake.start()
            r.ports.add(fake.port)
            r.console.s.voice_ui_port = fake.port
            vlink, log = r.page.locator("#s-vlink"), r.page.locator("#h-log")
            state, proc = r.page.locator("#w-state"), r.page.locator("#w-proc")
            stopped, done, faked = asyncio.Event(), asyncio.Event(), []

            async def health(route):
                try:
                    if not stopped.is_set():  # before the stop: the console's own reply
                        await route.continue_()
                    elif not faked:  # taken after the stop's push, its voice facts read before the stop
                        faked.append(1)
                        response = await route.fetch()
                        body = await response.json()
                        voice = {**body["voice"], "service": True, "lock": True, "pid": 4321, "detail": ""}
                        await route.fulfill(response=response, json={**body, "voice": voice,
                                                                     "log": mark("pre_stop_facts")})
                    else:  # later polls wait, so none corrects the row while it is checked
                        await done.wait()
                        await route.continue_()
                except Exception:
                    if not done.is_set():
                        raise

            await r.page.route("**/api/health", health)
            try:
                await open_console(r)
                await expect(vlink).to_contain_text("voice linked")
                await fake.close()
                await expect(vlink).to_contain_text("voice service down")  # the push
                stopped.set()
                await visit(r.page, "mind")
                await expect(log).to_contain_text("pre_stop_facts", timeout=15000)
                await expect(vlink).to_contain_text("voice service down")
                await expect(state).to_contain_text("stopped")
                await expect(proc).to_have_text("none")
                await expect(r.page.locator("#w-ports")).to_contain_text(f"page {fake.port}")  # the rest stays
                assert not r.errors, r.errors
            finally:
                await r.page.unroute_all(behavior="ignoreErrors")
                done.set()
                await fake.close()
    asyncio.run(run())


def test_a_lock_held_without_a_link_stays_on_the_voice_row_through_an_unrelated_push(rehearsal):
    """#748 r1 I2: a service starting holds its lock before it links, so a reply read with the relay down and the
    lock held says "running". A later push about something else (here the bridge going down) is newer than the
    reply's strip but says nothing about the voice: the row keeps the lock, its pid and the reply's ports."""
    async def run():
        from playwright.async_api import expect

        def mark(event):  # a log line that shows when renderHealth has drawn this reply (the row is drawn with it)
            return [{"ts": "2026-12-24T12:00:00", "level": "INFO", "event": event, "fields": {}}]

        async with rehearsal() as r:
            fake = voice_rehearsal(r)
            await fake.start()
            r.ports.add(fake.port)
            r.console.s.voice_ui_port = fake.port
            vlink, log = r.page.locator("#s-vlink"), r.page.locator("#h-log")
            state, proc, ports = r.page.locator("#w-state"), r.page.locator("#w-proc"), r.page.locator("#w-ports")
            stopped, done, faked = asyncio.Event(), asyncio.Event(), []

            async def health(route):
                try:
                    if not stopped.is_set():  # before the stop: the console's own reply
                        await route.continue_()
                    elif not faked:  # read with the relay down, the lock held: a service starting
                        faked.append(1)
                        response = await route.fetch()
                        body = await response.json()
                        voice = {**body["voice"], "lock": True, "pid": 4321, "detail": ""}
                        await route.fulfill(response=response, json={**body, "voice": voice,
                                                                     "log": mark("held_unlinked")})
                    else:  # later polls wait, so none corrects the row while it is checked
                        await done.wait()
                        await route.continue_()
                except Exception:
                    if not done.is_set():
                        raise

            await r.page.route("**/api/health", health)
            try:
                await open_console(r)
                await expect(vlink).to_contain_text("voice linked")
                await fake.close()
                await expect(vlink).to_contain_text("voice service down")
                stopped.set()
                await visit(r.page, "mind")
                await expect(log).to_contain_text("held_unlinked", timeout=15000)
                await expect(state).to_contain_text("running")
                await expect(proc).to_have_text("pid 4321")
                await r.bridge.go_down()  # a push newer than the reply's strip, about something else
                await expect(r.page.locator("#h-bridge")).to_contain_text("down")  # drawn by the row's own redraw
                await expect(state).to_contain_text("running")
                await expect(proc).to_have_text("pid 4321")
                await expect(ports).to_contain_text(f"page {fake.port}")
                await r.bridge.come_up()
                assert not r.errors, r.errors
            finally:
                await r.page.unroute_all(behavior="ignoreErrors")
                done.set()
                await fake.close()
    asyncio.run(run())


def test_changed_roster_keeps_the_profile_button_focused(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await r.page.clock.install()
            await open_console(r)
            await visit(r.page, "personas")
            profile = r.page.get_by_role("button", name="Profile of Arkon", exact=True)
            await expect(profile).to_be_visible()
            async def changed(route):
                response = await route.fetch()
                body = await response.json()
                body["recent_days"] = 8
                await route.fulfill(response=response, json=body)
            await r.page.route("**/api/personas?*", changed)
            await profile.focus()
            await r.page.clock.fast_forward(30001)
            await expect(r.page.locator("#p-memhead")).to_contain_text("8 d")
            await expect(profile).to_be_focused()
            await r.page.keyboard.press("Enter")
            await expect(r.page.locator("#p-detail")).to_be_visible()
            # Opening the member asks the roster again through `changed`: let that read finish before the
            # browser closes, or its response is disposed mid-read and Browser.close raises it (#731 item 4).
            await r.page.unroute_all(behavior="wait")
            assert not r.errors, r.errors
    asyncio.run(run())
