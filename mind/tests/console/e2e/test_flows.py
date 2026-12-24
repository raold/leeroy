"""User actions cross browser -> console -> real control endpoint -> production stores."""
import asyncio
import json
import re

from conftest import HUMAN
from console.rig import KEY
from leeroy_mind.selfies import store as photos
from selfies.fakes import until

from .test_tabs import open_console, visit


async def submit(r, button, path, *, ok=True):
    """Click, then take the POST's answer as the page read it (conftest.ANSWERS)."""
    seen = await r.page.evaluate("window.__answers.length")
    await button.click()
    answer = await r.page.wait_for_function(
        "([path, seen]) => window.__answers.slice(seen).find((a) => a.path === path) || null",
        arg=[path, seen], timeout=130000)
    answer = await answer.json_value()
    assert answer["text"] is not None, f"{path}: the page could not read the answer"
    result = json.loads(answer["text"])
    assert result.get("ok") is ok, result
    return result


def test_comms_send_and_refusals(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await r.page.locator("#say-text").fill("Tea is packed for the rehearsal.")
            await submit(r, r.page.locator("#say-send"), "/api/say")
            await expect(r.page.locator("#tab-comms")).to_contain_text("Tea is packed for the rehearsal.")
            await expect(r.page.locator("#say-text")).to_have_value("")
            commands = len(r.bridge.commands)
            await r.page.locator("#say-text").fill("/dance")
            await expect(r.page.locator("#say-send")).to_be_disabled()
            await expect(r.page.locator("#say-why")).to_have_text("Slash commands aren't sent from here.")
            response = await r.context.request.post(r.url + "/api/say", data={
                "channel": "guild", "text": "/dance"}, headers={
                "X-Console-Key": KEY, "Origin": r.url})
            assert response.status == 400
            assert not (await response.json())["ok"]
            assert not any(c.get("text") == "/dance" for c in r.bridge.commands[commands:])
            # A past whisper makes a selectable thread; the cast says Juniper is offline.
            await r.bridge.push({"type": "chat", "channel": "whisper", "from_guid": 110,
                "from_name": "Juniper", "to_guid": HUMAN, "text": "See you next rehearsal.",
                "map": 0, "zone": 1519})
            await r.page.locator('[data-view="w:110"]').click()
            await r.page.locator("#say-text").fill("Are you there?")
            r.expected_http_errors.add(("/api/say", 409))
            refused = await submit(r, r.page.locator("#say-send"), "/api/say", ok=False)
            assert "offline" in refused["error"].lower(), refused
            await expect(r.page.locator("#say-why")).to_contain_text("offline")
            assert not any(c.get("type") == "owner_say" and c.get("to_guid") == 110
                           for c in r.bridge.commands)
            assert not r.errors, r.errors
    asyncio.run(run())


def test_board_reply_and_withdraw(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            panel = await visit(r.page, "board")
            await panel.get_by_role("button", name="Reply", exact=True).click()
            await r.page.locator("#board-reply-text").fill("I will bring the cups.")
            reply = await submit(r, panel.locator(".replybox").get_by_role("button", name="Send"), "/api/board")
            await expect(panel.locator(".reply")).to_contain_text("I will bring the cups.")
            await submit(r, panel.get_by_role("button", name="Withdraw"), "/api/board")
            await expect(panel.locator(".reply")).to_contain_text("withdrawn")
            row = r.app.store.conn.execute("SELECT state FROM board_reply WHERE id=?", (reply["id"],)).fetchone()
            assert row[0] == "withdrawn"
            assert not r.errors, r.errors
    asyncio.run(run())


def test_photo_pick_undo_more_and_gallery_cover(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await visit(r.page, "personas")
            row = r.page.locator('.sfrow[data-guid="101"]')
            await submit(r, row.locator('[data-index="0"]'), "/api/selfie")
            assert photos.current(r.app.store, 101).idx == 0
            await submit(r, r.page.locator("#sf-status").get_by_role("button", name="Undo"), "/api/selfie")
            assert photos.current(r.app.store, 101) is None
            await submit(r, row.get_by_role("button", name="4 more"), "/api/selfie")
            assert any(s.guid == 101 and s.set_no == 2 for s in photos.queued_sets(r.app.store))
            await r.page.get_by_role("button", name="Browse photos of Arkon").first.click()
            gallery = r.page.get_by_role("dialog", name="Arkon", exact=True)
            await expect(gallery.locator(".gallery-image")).to_be_visible()
            await gallery.get_by_role("button", name="Photo 2", exact=True).click()
            await submit(r, gallery.get_by_role("button", name="Make cover"), "/api/selfie")
            assert photos.current(r.app.store, 101).idx == 1
            await expect(gallery.locator(".gallery-actions")).to_contain_text("Cover")
            await gallery.get_by_role("button", name="Close", exact=True).click()
            await expect(gallery).to_have_count(0)
            assert not r.errors, r.errors
    asyncio.run(run())


def test_gallery_show_all_sets_lists_earlier_looks_and_is_remembered(rehearsal):
    async def run():
        import base64
        from playwright.async_api import expect
        from console.rig import SYNTHETIC_JPEG_B64
        from leeroy_mind.selfies import files
        from selfies.fakes import ready
        async with rehearsal() as r:
            store = r.app.store
            ready(store, r.data, 101, 2)  # her second set, from looks newer than set 1's
            for index in range(4):
                for thumb in (False, True):
                    files.candidate(r.data, 101, 2, index, thumb=thumb).write_bytes(
                        base64.b64decode(SYNTHETIC_JPEG_B64))
            with store.transaction():
                for set_no in (1, 2):
                    store.conn.execute("UPDATE selfie_set SET persona_version=?, rendered=? "
                                       "WHERE guid=101 AND set_no=?", (set_no, 1000 * set_no, set_no))
            photos.pick(store, 101, 2, 0, source="console", now=3000)
            await open_console(r)
            await visit(r.page, "personas")
            opener = r.page.get_by_role("button", name="Browse photos of Arkon").first
            await opener.click()
            gallery = r.page.get_by_role("dialog", name="Arkon", exact=True)
            every = gallery.get_by_role("button", name="Show all sets", exact=True)
            await expect(every).to_have_attribute("aria-pressed", "false")
            await expect(gallery).to_contain_text("4 photos of earlier looks hidden.")
            await expect(gallery.locator(".gallery-strip button")).to_have_count(4)
            await every.click()
            await expect(every).to_have_attribute("aria-pressed", "true")
            await expect(gallery).to_contain_text("Showing 4 photos of earlier looks too.")
            await expect(gallery.locator(".gallery-strip button")).to_have_count(8)
            await expect(gallery.locator(".gallery-strip button.earlier")).to_have_count(4)
            await gallery.get_by_role("button", name="Photo 6, earlier looks", exact=True).click()
            await expect(gallery.locator(".gallery-nav")).to_contain_text("6 / 8")
            await expect(gallery.locator(".gallery-nav")).to_contain_text("earlier looks")
            await expect(gallery.locator(".gallery-image")).to_be_visible()
            await expect(gallery.locator("#gallery-why")).to_contain_text("New photos take their face")
            assert await r.page.evaluate("localStorage.getItem('guild-console-gallery-all')") == '"all"'
            await gallery.get_by_role("button", name="Close", exact=True).click()
            await expect(gallery).to_have_count(0)
            await opener.click()  # remembered: opens with every set
            await expect(every).to_have_attribute("aria-pressed", "true")
            await expect(gallery.locator(".gallery-strip button")).to_have_count(8)
            await gallery.get_by_role("button", name="Photo 6, earlier looks", exact=True).click()
            await submit(r, gallery.get_by_role("button", name="Make cover"), "/api/selfie")
            assert (photos.current(store, 101).set_no, photos.current(store, 101).idx) == (1, 1)
            await expect(gallery).to_contain_text("No photos of earlier looks.")
            await expect(gallery.locator(".gallery-strip button.earlier")).to_have_count(0)
            await every.click()
            await expect(every).to_have_attribute("aria-pressed", "false")
            assert await r.page.evaluate("localStorage.getItem('guild-console-gallery-all')") == '"current"'
            await expect(gallery.locator(".gallery-strip button")).to_have_count(8)  # set 2 is newer
            await gallery.get_by_role("button", name="Close", exact=True).click()
            assert not r.errors, r.errors
    asyncio.run(run())


def test_tuning_set_preview_refused_and_undo(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await visit(r.page, "personas")
            await r.page.get_by_role("button", name="Profile of Arkon", exact=True).click()
            dial = r.page.locator("#p-dials .dial").filter(has=r.page.get_by_role("slider", name="talkative", exact=True))
            await dial.get_by_role("slider").fill("8")
            await submit(r, dial.get_by_role("button", name="Set", exact=True), "/api/tune")
            await expect(dial).to_contain_text("your value 8")
            wording = r.page.locator("#p-dials .dial").filter(has=r.page.get_by_role("slider", name="argumentative", exact=True))
            slider = wording.get_by_role("slider")
            await slider.fill("10" if int(await slider.input_value()) <= 5 else "1")
            # The fake model manager may have simulated a login preload. This
            # preview specifically covers the absent-model state, without loading one.
            r.app.arbiter.admin.loaded.clear()
            model_calls = list(r.app.arbiter.admin.calls)
            r.expected_http_errors.add(("/api/tune", 409))
            result = await submit(r, wording.get_by_role("button", name="Preview", exact=True), "/api/tune", ok=False)
            assert "isn't loaded" in result["error"], result
            assert r.app.arbiter.admin.calls == model_calls
            await expect(wording.locator(".pv-inline")).to_contain_text("isn't loaded")
            change = r.page.locator("#t-history .chg").filter(has_text="6 → 8")
            await submit(r, change.get_by_role("button", name="Undo", exact=True), "/api/tune")
            await expect(dial).to_contain_text("your value 6")
            assert not r.errors, r.errors
    asyncio.run(run())


class TuningReads:
    """The page's /api/tuning reads (PATH) through a route. hold() arms the next read to reach the console at once, so
    its reply holds mind.db as it was then, and to be answered only on release, as a slow read on a busy runner is. It
    asks for one through showTab(view), as opening a member does (every showTab runs the tab's show, which reads
    /api/tuning and the roster): "personas/101" opens Arkon's page; "personas" keeps the list, where the Tuning panels
    are."""

    PATH = re.compile(r"/api/tuning$")

    def __init__(self, page):
        self.page, self.armed = page, False
        self.fetched, self.release = asyncio.Event(), asyncio.Event()

    async def start(self):
        await self.page.route(self.PATH, self._route)

    async def answer(self, response):
        """What a read answers, fixed as it reaches the console."""
        return {"response": response}

    async def _route(self, route):
        response = await route.fetch()
        reply = {"response": response}
        try:
            reply = await self.answer(response)
            if self.armed and route.request.method == "GET":
                self.armed = False
                self.fetched.set()
                await self.release.wait()  # every test releases in its finally
        finally:
            await route.fulfill(**reply)  # a held read is always answered

    async def hold(self, view):
        self.armed = True
        for _ in range(5):  # asked again only when a read already out had not reached the route within 3 s
            await self.page.evaluate("async (v) => (await import('/static/js/tabs.mjs')).showTab(v)", view)
            try:
                await asyncio.wait_for(self.fetched.wait(), 3)
                return
            except TimeoutError:
                continue
        raise AssertionError(f"no {self.PATH.pattern} read was held")


class RosterReads(TuningReads):
    """The same hold on the roster's reads. A read that reaches the console once changed is set answers with recent_days
    8, a roster change the page sees only by reading again; the held read reached it before, so it keeps the old
    roster."""

    PATH = re.compile(r"/api/personas\?offset=\d+$")
    changed = False

    async def answer(self, response):
        if not self.changed:
            return await super().answer(response)
        body = await response.json()
        body["recent_days"] = 8
        return {"response": response, "json": body}


class DialOffReads(TuningReads):
    """The same hold; once off is set, each read answers with Arkon's talkative dial no longer applying (as when the
    persona it reads changed), so his page draws that row with its note and no slider."""

    off = False

    async def answer(self, response):
        if not self.off:
            return await super().answer(response)
        body = await response.json()
        name = next(d["name"] for d in body["view"]["dials"] if d["label"] == "talkative")
        member = next(m for m in body["view"]["members"] if m["guid"] == 101)
        member["dials"][name] = {**member["dials"][name], "applies": False, "note": "no longer applies"}
        return {"response": response, "json": body}


async def open_arkon_talkative(r):
    await open_console(r)
    await visit(r.page, "personas")
    await r.page.get_by_role("button", name="Profile of Arkon", exact=True).click()
    dial = r.page.locator("#p-dials .dial").filter(has=r.page.get_by_role("slider", name="talkative", exact=True))
    from playwright.async_api import expect
    await expect(dial).to_contain_text("your value 6")
    return dial


def test_a_dial_set_while_an_older_tuning_read_is_out_draws_the_set_value(rehearsal):
    """The CI flake on #720 and #729: opening a member read /api/tuning again, and on a busy runner that read was still
    out when the Set's change landed. pollTuning dropped every refresh asked while a read was out, the Set's own and the
    tuning event's among them, so the read begun before the change was the last one drawn: "your value 6" until the
    next poll, 30 s on."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            reads = TuningReads(r.page)
            await reads.start()
            try:
                dial = await open_arkon_talkative(r)
                await reads.hold("personas/101")
                await dial.get_by_role("slider").fill("8")
                await submit(r, dial.get_by_role("button", name="Set", exact=True), "/api/tune")
                reads.release.set()
                await expect(dial).to_contain_text("your value 8")
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_redraw_of_the_dials_keeps_a_value_moved_and_not_yet_set(rehearsal):
    """The flake's other window: a read's reply redrew the dials between moving a slider and pressing Set, so the slider
    went back to the stored 6 and Set sent 6. A value moved and not yet set or cleared now stays through a redraw."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            reads = TuningReads(r.page)
            await reads.start()
            try:
                dial = await open_arkon_talkative(r)
                await dial.get_by_role("slider").fill("8")
                row = await dial.element_handle()
                await reads.hold("personas/101")
                reads.release.set()
                await r.page.wait_for_function("(row) => !row.isConnected", arg=row)  # the reply redrew the dials
                await expect(dial.get_by_role("slider")).to_have_value("8")
                await submit(r, dial.get_by_role("button", name="Set", exact=True), "/api/tune")
                await expect(dial).to_contain_text("your value 8")
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_redraw_keeps_a_world_heat_value_moved_and_not_yet_set(rehearsal):
    """The Heat panel's sliders on the same page had the dials' second race: a read's reply redrew the panel between
    moving the world heat slider and pressing Set, so Set sent the stored value. They keep a moved value too. The member
    heat card shares the slider; the rehearsal's cast has no women to draw one, so a node test (state.test.mjs) ties its
    key to the one its Set and Clear settle. The
    rehearsal writes every shipped switch off, so this one turns heat on (the mind refuses a heat Set with it off)."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal(heat=True) as r:
            reads = TuningReads(r.page)
            await reads.start()
            try:
                await open_console(r)
                await visit(r.page, "personas")
                panel = r.page.locator("#t-heat")
                heat = panel.get_by_role("slider", name="World heat", exact=True)
                await expect(heat).to_be_visible()
                stored, lo = int(await heat.input_value()), int(await heat.get_attribute("min"))
                moved = str(stored - 1 if stored > lo else stored + 1)
                await heat.fill(moved)
                row = await heat.element_handle()
                await reads.hold("personas")  # the Heat panel is on the list; a member's page hides it
                reads.release.set()
                await r.page.wait_for_function("(e) => !e.isConnected", arg=row)  # the reply redrew the panel
                await expect(heat).to_have_value(moved)
                await submit(r, panel.get_by_role("button", name="Set", exact=True), "/api/tune")
                await expect(panel).to_contain_text(f"Heat {moved}, set here.")
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_slider_moved_back_to_its_stored_value_gives_way_to_a_newer_one(rehearsal):
    """A value moved back to the stored one is no longer a move, so a later change to the stored value (an Undo here;
    a group, another tab, the night) draws, instead of the old number staying on the slider until a reload."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            dial = await open_arkon_talkative(r)
            slider = dial.get_by_role("slider")
            await slider.fill("8")
            await submit(r, dial.get_by_role("button", name="Set", exact=True), "/api/tune")
            await expect(dial).to_contain_text("your value 8")
            await slider.fill("7")
            await slider.fill("8")
            change = r.page.locator("#t-history .chg").filter(has_text="6 → 8")
            await submit(r, change.get_by_role("button", name="Undo", exact=True), "/api/tune")
            await expect(dial).to_contain_text("your value 6")
            await expect(slider).to_have_value("6")
            assert not r.errors, r.errors
    asyncio.run(run())


def test_a_roster_refresh_asked_while_a_roster_read_is_out_reads_once_more(rehearsal):
    """#731 item 1, #730's race on the roster: a selfie event (or a member change) asked for a roster refresh while a
    roster read was out, and pollPersonas dropped the ask, so the roster kept the old photo or state until the next
    poll, 30 s on. An ask made meanwhile now reads once more when that read ends."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            reads = RosterReads(r.page)
            await reads.start()
            try:
                await open_console(r)
                await visit(r.page, "personas")
                await expect(r.page.get_by_role("button", name="Profile of Arkon", exact=True)).to_be_visible()
                memhead = r.page.locator("#p-memhead")
                await expect(memhead).not_to_contain_text("8 d")
                await reads.hold("personas")
                reads.changed = True  # the roster changes after the held read reached the console
                await r.page.evaluate("async () => (await import('/static/js/core.mjs')).emit('selfie', {guid: 101})")
                reads.release.set()
                await expect(memhead).to_contain_text("8 d")
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_redraw_of_the_dials_keeps_the_focus_on_the_slider_being_stepped(rehearsal):
    """#731 item 2: a keyboard user steps a dial's slider with the arrow keys and a read's reply redraws the dials. The
    row was rebuilt, so focus fell to <body> and the next arrow key scrolled the page. Focus now comes back to the
    slider in the row with the same key, and the next arrow key moves it on."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            reads = TuningReads(r.page)
            await reads.start()
            try:
                dial = await open_arkon_talkative(r)
                slider = dial.get_by_role("slider")
                await slider.focus()
                await r.page.keyboard.press("ArrowRight")
                await expect(slider).to_have_value("7")
                await reads.hold("personas/101")
                row = await dial.element_handle()
                reads.release.set()
                await r.page.wait_for_function("(row) => !row.isConnected", arg=row)  # the reply redrew the dials
                await expect(slider).to_be_focused()
                await r.page.keyboard.press("ArrowRight")
                await expect(slider).to_have_value("8")
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_slider_gone_in_the_redraw_leaves_the_focus_on_its_row_not_the_page(rehearsal):
    """#747 r1 M1: a keyboard user steps a dial and the reply that redraws the dials has it off (it no longer applies):
    the row comes back with its note and no slider. Focus fell to <body>, and the next arrow key scrolled the page; it
    now stays on the row, under the same key."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            reads = DialOffReads(r.page)
            await reads.start()
            try:
                dial = await open_arkon_talkative(r)
                slider = dial.get_by_role("slider")
                await slider.focus()
                await r.page.keyboard.press("ArrowRight")
                await expect(slider).to_have_value("7")
                row = await dial.element_handle()
                reads.off = True  # the held read answers with the dial off
                await reads.hold("personas/101")
                reads.release.set()
                await r.page.wait_for_function("(row) => !row.isConnected", arg=row)  # the reply redrew the dials
                off = r.page.locator("#p-dials .dial.off", has_text="no longer applies")
                await expect(off).to_have_count(1)
                await expect(off.get_by_role("slider")).to_have_count(0)
                await expect(off).to_be_focused()
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_redraw_of_the_heat_panel_keeps_the_focus_on_the_world_heat_slider(rehearsal):
    """#731 item 2 for the Heat panel's slider, which had no key to be found again by: it now sits in a row keyed by its
    control (world||heat), as a dial's does, so a redraw gives the focus back to it."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal(heat=True) as r:
            reads = TuningReads(r.page)
            await reads.start()
            try:
                await open_console(r)
                await visit(r.page, "personas")
                heat = r.page.locator("#t-heat").get_by_role("slider", name="World heat", exact=True)
                await expect(heat).to_be_visible()
                stored, lo = int(await heat.input_value()), int(await heat.get_attribute("min"))
                step, moved = ("ArrowLeft", stored - 1) if stored > lo else ("ArrowRight", stored + 1)
                await heat.focus()
                await r.page.keyboard.press(step)
                await expect(heat).to_have_value(str(moved))
                before = await heat.element_handle()
                await reads.hold("personas")  # the Heat panel is on the list; a member's page hides it
                reads.release.set()
                await r.page.wait_for_function("(e) => !e.isConnected", arg=before)  # the reply redrew the panel
                await expect(heat).to_be_focused()
                await expect(heat).to_have_value(str(moved))
                await r.page.keyboard.press("ArrowRight" if step == "ArrowLeft" else "ArrowLeft")  # r1 M4: it works
                await expect(heat).to_have_value(str(stored))
                assert not r.errors, r.errors
            finally:
                reads.release.set()
                await r.page.unroute_all(behavior="wait")
    asyncio.run(run())


def test_a_world_heat_preview_draws_under_its_slider(rehearsal):
    """Previews moved inline under their control's row (data-preview-key) the day heat came in, and the heat rows never
    got a key, so the Heat panel's Preview drew nothing. With the key item 2 gives them, a heat preview draws under its
    slider as a dial's does."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal(heat=True) as r:
            await open_console(r)
            await visit(r.page, "personas")
            panel = r.page.locator("#t-heat")
            heat = panel.get_by_role("slider", name="World heat", exact=True)
            await expect(heat).to_be_visible()
            value = await heat.input_value()
            await submit(r, panel.get_by_role("button", name="Preview", exact=True), "/api/tune")
            card = panel.get_by_role("group", name=f"Preview: heat {value}", exact=True)
            await expect(card).to_be_visible()
            await expect(card.get_by_role("status")).not_to_be_empty()
            assert not r.errors, r.errors
    asyncio.run(run())


def test_raid_offline_reasons_and_mind_stop_start(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await r.bridge.push({"type": "logout", "guid": HUMAN, "human": True})
            await until(lambda: not r.app.world.human_online)
            await expect(r.page.locator("#s-game")).to_contain_text("Not in game")
            panel = await visit(r.page, "raid")
            await expect(panel).to_contain_text("you're not in game")
            for button in await panel.locator("button[data-raid], #r-go").all():
                await expect(button).to_be_disabled()
                await expect(button).to_have_attribute("title", re.compile(r".+"))
            await visit(r.page, "mind")
            await submit(r, r.page.locator('[data-svc="mind"][data-act="stop"]'), "/api/control")
            await expect(r.page.locator("#s-mind")).to_contain_text("mind stopped", timeout=15000)
            assert r.task.done()
            await submit(r, r.page.locator('[data-svc="mind"][data-act="start"]'), "/api/control")
            await expect(r.page.locator("#s-mind")).to_contain_text("mind running", timeout=15000)
            assert not r.task.done() and r.app.world.human_online
            assert r.handle.acts == ["stop", "start"]
            assert not r.errors, r.errors
    asyncio.run(run())


def test_hide_comms_panel_widens_the_feed_and_a_face_brings_it_back(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await visit(r.page, "comms")
            right = r.page.locator("#comms-right")
            hide, show = r.page.locator("#c-panel"), r.page.locator("#c-panel-show")
            await expect(right).to_be_visible()
            await expect(hide).to_have_text("Hide panel")
            await expect(show).to_be_hidden()
            # Hide sits in the panel's own top-right corner
            rb, hb = await right.bounding_box(), await hide.bounding_box()
            assert rb["x"] <= hb["x"] and hb["x"] + hb["width"] <= rb["x"] + rb["width"]
            assert (rb["x"] + rb["width"]) - (hb["x"] + hb["width"]) < 40 and hb["y"] - rb["y"] < 40
            narrow = (await r.page.locator(".feedpanel").bounding_box())["width"]
            await hide.click()
            await expect(right).to_be_hidden()
            await expect(show).to_have_text("Show panel")
            await expect(show).to_have_attribute("aria-expanded", "false")
            await expect(show).to_be_focused()
            assert (await r.page.locator(".feedpanel").bounding_box())["width"] > narrow + 200
            await show.click()
            await expect(right).to_be_visible()
            await expect(show).to_be_hidden()
            await expect(hide).to_be_focused()
            # A member's face in the feed asks for their card, which lives in the panel
            await hide.click()
            await expect(right).to_be_hidden()
            face = r.page.locator("#feed [data-card]").first
            await expect(face).to_be_visible()
            await face.click()
            await expect(right).to_be_visible()
            await expect(r.page.locator("#mcard")).to_be_visible()
            await expect(show).to_be_hidden()
            # Hidden again, the choice outlives a reload (theme.js applies it before paint)
            await hide.click()
            await expect(right).to_be_hidden()
            r.expected_http_errors.add(("/api/events", 403))
            r.expected_http_errors.add(("/api/discord", 403))  # Comms polls Discord too
            await r.page.reload()
            await expect(r.page.locator("html")).to_have_attribute("data-comms-panel", "hidden")
            await expect(r.page.locator("#c-panel-show")).to_be_visible()
            assert not r.errors, r.errors
    asyncio.run(run())


def test_hide_photos_draws_initials_and_is_remembered(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await visit(r.page, "personas")
            row = r.page.locator('.sfrow[data-guid="101"]')
            await submit(r, row.locator('[data-index="0"]'), "/api/selfie")
            tab = r.page.locator("#tab-personas")
            photo = tab.locator('img.av[data-face-guid="101"]').first
            await expect(photo).to_be_visible()
            await r.page.locator("#photos").click()
            await expect(r.page.locator("html")).to_have_attribute("data-photos", "hidden")
            await expect(r.page.locator("#photos")).to_have_text("Show photos")
            await expect(r.page.locator("#photos")).to_have_attribute("aria-pressed", "true")
            await expect(r.page.locator("img.av")).to_have_count(0)
            await expect(tab.locator('span.av[data-face-guid="101"]').first).to_be_visible()
            await r.page.locator("#photos").click()
            await expect(r.page.locator("#photos")).to_have_text("Hide photos")
            await expect(photo).to_be_visible()
            await r.page.locator("#photos").click()
            await visit(r.page, "comms")  # the keyless reload polls only what the theme test expects
            r.expected_http_errors.add(("/api/events", 403))
            r.expected_http_errors.add(("/api/discord", 403))  # Comms polls Discord too
            await r.page.reload()
            await expect(r.page.locator("html")).to_have_attribute("data-photos", "hidden")
            await expect(r.page.locator("#photos")).to_have_text("Show photos")
            assert not r.errors, r.errors
    asyncio.run(run())


def test_theme_persists_key_does_not_and_origin_gate(rehearsal):
    async def run():
        from playwright.async_api import expect
        async with rehearsal() as r:
            await open_console(r)
            await r.page.locator("#theme").click()
            await expect(r.page.locator("html")).to_have_attribute("data-theme", "light")
            assert "key=" not in r.page.url
            response = await r.context.request.post(r.url + "/api/say", data={
                "channel": "guild", "text": "Never sent."}, headers={
                "X-Console-Key": KEY, "Origin": "https://wrong-origin.invalid"})
            assert response.status == 403
            assert not any(c.get("text") == "Never sent." for c in r.bridge.commands)
            r.expected_http_errors.add(("/api/events", 403))
            r.expected_http_errors.add(("/api/discord", 403))  # Comms polls Discord too
            await r.page.reload()
            await expect(r.page.locator("html")).to_have_attribute("data-theme", "light")
            await expect(r.page.locator("#s-lost")).to_contain_text("opened without its key")
            await expect(r.page.locator("#say-send")).to_be_disabled()
            stored = await r.page.evaluate("({local: {...localStorage}, session: {...sessionStorage}})")
            assert KEY not in str(stored)
            assert not r.errors, r.errors
    asyncio.run(run())


def test_strings_in_game_taken_and_refused_in_his_fight(rehearsal):
    """D6 Part B: a member's in-game strings are buttons; each goes to native once, and its
    answer (what she did, or native's refusal in his fight) is shown in words, never retried."""
    async def run():
        from playwright.async_api import expect
        async with rehearsal(godmode=True) as r:
            await open_console(r)
            await visit(r.page, "personas")
            await r.page.get_by_role("button", name="Profile of Arkon", exact=True).click()
            strings = r.page.locator("#p-strings")
            await expect(strings.get_by_role("button", name="Duel me", exact=True)).to_be_enabled()
            taken = await submit(r, strings.get_by_role("button", name="Come to me", exact=True), "/api/string")
            assert (taken["state"], taken["reason"]) == ("taken", "came"), taken
            await expect(strings).to_contain_text("She's on her way to you.")
            r.bridge.strings["sit"] = "combat"
            refused = await submit(r, strings.get_by_role("button", name="Sit", exact=True), "/api/string")
            assert (refused["state"], refused["reason"]) == ("not_taken", "combat"), refused
            await expect(strings).to_contain_text("Someone is in a fight.")
            sent = [(c["guid"], c["kind"]) for c in r.bridge.commands if c.get("type") == "string_do"]
            assert sent == [(101, "come_to_me"), (101, "sit")]
            assert not r.errors, r.errors
    asyncio.run(run())
