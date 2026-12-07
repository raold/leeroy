import { $, clear, clock, el, emit, on, str } from "../core.mjs";
import { isoSecond } from "../dates.mjs";
import { S, roomName } from "../state.mjs";
import { feedbackButtons } from "./feedback.mjs";
import { face, faceButton } from "../faces.mjs";
import { currentView, openView } from "./feedview.mjs";
import { botName, channelOf, groupMessages, memberGroups, memberStatus, mentionsHim, presenceDot, quoteOf, reactActionFor, reactionBar, viewOfChannel, voiceSeats } from "./discord.mjs";
import { DISCORD, discordBusy, discordReason, mutateDiscord, refreshDiscord, saveDiscordRead, watchDiscord } from "./discordstate.mjs";
import { CUSTOM_PICKER, PICKER, customSegments, customUrl, isCustom, isOneEmoji } from "./emoji.mjs";
import { photoBox, photoDraft, photoPreparing, clearPhoto, preparePhoto, renderPhotoDraft, retainVideos, setupPhotoComposer, videoBox } from "./photoview.mjs";
import { setupDropZone } from "./dropzone.mjs";
import { voiceBox, retainVoicePlayers } from "./voiceplayer.mjs";
import { voiceDraft, voicePreparing, clearVoice, prepareVoice, renderVoiceDraft, setupVoiceComposer } from "./voicerecorder.mjs";
import { groupList, groupPanel, groupReason, currentGroup } from "./groups.mjs";
import { castVote, pollCard } from "../decisions.mjs";
import { itemSegments, itemTip, qualityClass } from "./items.mjs";

var shown = "", thread = 0, panel = "", reply = null, entryMark = 0, drawing = "";
var drafts = new Map(), replyDrafts = new Map(), folded = new Set(), dialog = null, returnTo = null, failure = "";
var input = $("dc-text"), box = $("feed");
var photoBusy = false;
function button(text, cls) { var b = el("button", cls || "", text); b.type = "button"; return b; }
function active() { return !!channelOf(currentView()); }
function privateDm() { return /^dm:[1-9]\d{0,9}$/.test(channelOf(shown)) && !thread; }
function windowData() { return DISCORD.window(currentView(), thread); }
function name(guid) { return guid === 0 ? 'System' : DISCORD.name(guid); }
function author(m) { return m.bot ? botName(m.bot) : name(m.author); }
// The guild's own emoji ([culture] emoji): each SVG fetched once into a blob: URL (the page's
// CSP takes images only from blob: and data:), drawn where a registered shortcode stands.
var emojiUrls = new Map();
function emojiImg(code) {
  var img = el("img", "dc-emoji"); img.alt = code; img.title = code; img.width = 20; img.height = 20;
  if (!emojiUrls.has(code)) {
    emojiUrls.set(code, fetch(customUrl(code)).then(function (r) { return r.ok ? r.blob() : null; })
      .then(function (b) { return b ? URL.createObjectURL(b) : ""; }).catch(function () { emojiUrls.delete(code); return ""; }));
  }
  emojiUrls.get(code).then(function (url) { if (url) { img.src = url; } });
  return img;
}
function emojiText(parent, text) {
  if (!DISCORD.custom_emoji) { parent.appendChild(document.createTextNode(text)); return; }
  customSegments(text).forEach(function (seg) {
    parent.appendChild(seg.code ? emojiImg(seg.code) : document.createTextNode(seg.text));
  });
}
function focusKey(root) {
  var a = document.activeElement;
  return a && root.contains(a) && a.dataset.focus ? a.dataset.focus : "";
}
function restore(root, key) {
  var e = key ? root.querySelector('[data-focus="' + CSS.escape(key) + '"]') : null;
  if (e) { e.focus({ preventScroll: true }); }
  return !!e;
}
function routeKey() { return shown + ":" + thread; }
function keepDraft() {
  if (!shown) { return; }
  var key = routeKey(); drafts.delete(key); replyDrafts.delete(key);
  if (input.value || reply) { drafts.set(key, input.value); replyDrafts.set(key, reply); }
  while (drafts.size > 60) { var oldest = drafts.keys().next().value; drafts.delete(oldest); replyDrafts.delete(oldest); }
}
function loadDraft() { input.value = drafts.get(routeKey()) || ""; reply = replyDrafts.get(routeKey()) || null; failure = ""; }
function chooseThread(id) {
  keepDraft(); thread = id || 0; panel = ""; drawing = ""; loadDraft();
  watchDiscord(currentView(), thread); render(); input.focus();
}
function dot(state) {
  var d = el("span", "dc-presence dc-" + (state || "offline"), presenceDot(state));
  return d;
}
function renderLists() {
  var left = $("dc-channels"), key = focusKey(left); clear(left);
  if (!DISCORD.loaded) { left.appendChild(el("p", "none", DISCORD.error || "Loading the guild's Discord…")); }
  DISCORD.categories.forEach(function (category) {
    var details = el("details", "dc-category"); details.open = !folded.has(category.key);
    var summary = el("summary", "sec", category.name); summary.dataset.focus = "category-" + category.key;
    details.appendChild(summary);
    details.addEventListener("toggle", function () {
      if (!details.isConnected) { return; }
      if (details.open) { folded.delete(category.key); } else { folded.add(category.key); }
    });
    category.channels.forEach(function (channel) { details.appendChild(channelButton(channel.id, "# " + channel.name, channel.officers_only)); });
    left.appendChild(details);
  });
  var seats = voiceSeats(DISCORD.voice_seats, DISCORD.members, performance.now()/1000,
    !!(S.voice && (S.voice.room || S.voice.where?.[S.voice.human])));
  if (seats.length) {
    var rooms = el("details", "dc-category"); rooms.open = true;
    rooms.appendChild(el("summary", "sec", "VOICE"));
    seats.forEach(function (r) {
      rooms.appendChild(el("div", "ch", roomName(r.id)));
      r.people.forEach(function (m) {
        var row = el("div", "dc-member"); row.appendChild(el("span", "who", m.name));
        row.appendChild(el("small", "badge", "in voice")); rooms.appendChild(row);
      });
    });
    left.appendChild(rooms);
  }
  restore(left, key);
  // The DMs are drawn with the whisper threads, as one list of conversations (leftview.mjs)
  var groups = $("dc-groups"), gkey = focusKey(groups); clear(groups);
  groupList(groups, channelButton);
  restore(groups, gkey);
}
function channelButton(channel, label, locked) {
  var view = viewOfChannel(channel), b = button("", "ch" + (currentView() === view ? " on" : ""));
  b.dataset.view = view; b.dataset.focus = view;
  b.appendChild(el("span", "nm", label));
  if (locked) { b.appendChild(el("span", "lock", "Officers")); }
  var unread = DISCORD.unread(view);
  if (unread) { b.appendChild(el("span", "badge", String(unread))); b.setAttribute("aria-label", label + ", " + unread + " unread"); }
  if (currentView() === view) { b.setAttribute("aria-current", "true"); }
  return b;
}
function renderMembers() {
  var members = $("dc-members"); members.hidden = !active();
  if (!active()) { return; }
  var key = focusKey(members); clear(members);
  if (groupPanel(members,currentView())) { restore(members,key); return; }
  members.appendChild(el("h3", "", "Guild members"));
  memberGroups(DISCORD.members).forEach(function (g) {
    members.appendChild(el("h4", "sec", g.role + " — " + g.members.length));
    g.members.forEach(function (m) {
      var row = el("div", "dc-member dc-class-" + m.class_key);
      var portrait = faceButton(m.guid, m.name, "list"); portrait.dataset.focus = "member-card-" + m.guid;
      row.appendChild(portrait);
      var words = el("div", "dc-member-words"); words.appendChild(el("span", "who", m.name));
      words.appendChild(dot(m.presence.state));
      memberStatus(m).forEach(text => words.appendChild(el("small", "muted", text)));
      row.appendChild(words);
      if (DISCORD.dms.some(function (d) { return d.guid === m.guid; })) {
        var dm = button("DM"); dm.dataset.dm = m.guid; dm.dataset.focus = "dm-" + m.guid;
        dm.setAttribute("aria-label", "Message " + m.name); row.appendChild(dm);
      }
      members.appendChild(row);
    });
  });
  restore(members, key);
}
// The text as text; a [Name] the console resolved becomes an item name with its popover.
function messageBody(m) {
  var body = el("div", "body");
  itemSegments(str(m.text), m.items).forEach(function (seg, i) {
    if (!seg.item) { emojiText(body, seg.text); return; }
    var wrap = el("span", "dc-item-wrap"), id = "dc-item-" + m.id + "-" + i;
    var name = el("button", "dc-item " + qualityClass(seg.item.quality), seg.text); name.type = "button";
    name.setAttribute("aria-describedby", id);
    var tip = el("span", "dc-item-tip"); tip.id = id; tip.setAttribute("role", "tooltip");
    itemTip(seg.item).forEach(function (line, n) { tip.appendChild(el("span", n ? "" : "dc-item-name " + qualityClass(seg.item.quality), line)); });
    wrap.appendChild(name); wrap.appendChild(tip); body.appendChild(wrap);
  });
  return body;
}
function messageRow(item, data) {
  var m = item.message, mine = m.author === DISCORD.human.guid, deleted = m.deleted !== null;
  var row = el("article", "msg dc-message" + (item.grouped ? " dc-grouped" : "") + (mine ? " mine" : "")
    + (mentionsHim(m.text, DISCORD.human.name) ? " dc-mentioned" : ""));
  row.dataset.id = m.id;
  if (!item.grouped) {
    var portrait = m.bot ? face(0, author(m), "feed") : mine ? face(m.author, name(m.author), "feed", { you: true }) : faceButton(m.author, name(m.author), "feed");
    if (!mine && !m.bot) { portrait.dataset.focus = m.id + ":card"; } row.appendChild(portrait);
  }
  else { row.appendChild(el("span", "dc-time-small", clock(m.ts * 1000).slice(0, 5))); }
  var content = el("div", "dc-content");
  if (!item.grouped) {
    var head = el("header", "h"), who = el("span", "who", mine ? "You" : author(m)); head.appendChild(who);
    if (m.bot) { head.appendChild(el("span", "dc-bot-tag", "BOT")); }
    var time = el("time", "t", clock(m.ts * 1000)); time.dateTime = new Date(m.ts * 1000).toISOString();
    time.title = isoSecond(m.ts); head.appendChild(time); content.appendChild(head);
  }
  var quote = quoteOf(m, (data.quotes || []).concat(data.messages), function (guid) {
    var q = (data.quotes || []).concat(data.messages).find(function (x) { return x.id === m.reply_to; });
    return q && q.bot ? botName(q.bot) : name(guid);
  });
  if (quote) { var q = el("blockquote", "dc-quote"); q.appendChild(el("b", "", quote.name)); q.appendChild(el("span", "", quote.text)); content.appendChild(q); }
  if (!deleted && m.voice_note && privateDm()) { content.appendChild(voiceBox(m, mine ? 'you' : name(m.author), mine)); }
  else { content.appendChild(deleted ? el("div", "body", "Message deleted") : messageBody(m)); }
  if (!deleted && m.video) { content.appendChild(videoBox(m, mine ? "you" : author(m))); }
  else if (!deleted && m.image) { content.appendChild(photoBox(m, author(m))); }
  if (!deleted && m.poll) { content.appendChild(pollCard(m.poll, discordReason(), discordBusy)); }
  if (!deleted && !mine && m.origin==='mind') {
    var feedback = feedbackButtons(m,name(m.author));
    content.appendChild(feedback || el('small','hint','Feedback unavailable: this older message has no unique stored chat line.'));
  }
  if (m.edited && !deleted) { content.appendChild(el("small", "muted", "edited")); }
  if (m.pinned && !deleted) { content.appendChild(el("small", "dc-pin", "Pinned")); }
  if (!deleted) {
    var reactions = el("div", "dc-reactions");
    reactionBar(m.reactions, DISCORD.human.guid, name).forEach(function (r) {
      var custom = DISCORD.custom_emoji && isCustom(r.emoji);
      var b = button(custom ? "" : r.emoji + " " + r.count, "dc-reaction"); b.title = r.who;
      if (custom) { b.appendChild(emojiImg(r.emoji)); b.appendChild(document.createTextNode(" " + r.count)); }
      b.setAttribute("aria-pressed", String(r.mine)); b.setAttribute("aria-label", r.emoji + ": " + r.who);
      b.dataset.action = r.mine ? "unreact" : "react-emoji"; b.dataset.emoji = r.emoji;
      b.dataset.message = m.id; b.dataset.focus = m.id + ":" + r.emoji;
      b.disabled = !!groupReason(currentView()) || !!discordReason() || discordBusy; reactions.appendChild(b);
    });
    if (m.bot_flagged) {
      var flag = button("\u{1F916} Flagged (private) - remove", "dc-reaction"); flag.setAttribute("aria-pressed", "true");
      flag.dataset.action = "unreact"; flag.dataset.emoji = "\u{1F916}"; flag.dataset.message = m.id;
      flag.dataset.focus = m.id + ":bot-flag"; flag.disabled = !!groupReason(currentView()) || !!discordReason() || discordBusy;
      reactions.appendChild(flag);
    }
    content.appendChild(reactions);
    var actions = el("div", "dc-message-actions");
    [["reply", "Reply"], ["react", "React"], [m.pinned ? "unpin" : "pin", m.pinned ? "Unpin" : "Pin"], ["thread", "Thread"]]
      .concat(mine ? [["edit", "Edit"], ["delete", "Delete"]] : []).forEach(function (a) {
        var b = button(a[1]); b.dataset.action = a[0]; b.dataset.message = m.id; b.dataset.focus = m.id + ":" + a[0];
        b.setAttribute("aria-label", a[1] + " message by " + author(m));
        b.disabled = !!groupReason(currentView()) || !!discordReason() || discordBusy; actions.appendChild(b);
      }); content.appendChild(actions);
    (data.threads || []).filter(function (t) { return t.parent === m.id; }).forEach(function (t) {
      var b = button(t.name + " · " + t.count + " replies", "dc-thread-link"); b.dataset.thread = t.id;
      b.dataset.focus = "thread-" + t.id; content.appendChild(b);
    });
  }
  row.appendChild(content); return row;
}
function renderPanel(data) {
  var target = $("dc-panel"), key = focusKey(target); clear(target); target.hidden = !panel;
  $("dc-pins").setAttribute("aria-expanded", String(panel === "pins"));
  $("dc-threads").setAttribute("aria-expanded", String(panel === "threads"));
  if (!panel) { return; }
  target.appendChild(el("h4", "", panel === "pins" ? "Pinned messages" : "Threads"));
  var list = data ? data[panel] || [] : [];
  if (data?.limited?.[panel]) { target.appendChild(el("p", "hint", "Showing " + list.length + " " + panel + ". More remain saved.")); }
  if (!list.length && !data?.limited?.[panel]) { target.appendChild(el("p", "muted", panel === "pins" ? "No pinned messages here." : "No threads here yet. Start one from a message.")); }
  list.forEach(function (item) {
    if (panel === "threads") {
      var b = button(item.name + " · " + item.count + " replies", "dc-thread-link"); b.dataset.thread = item.id; b.dataset.focus = "thread-" + item.id; target.appendChild(b);
    } else {
      var p = el("blockquote", "dc-quote"); p.appendChild(el("b", "", name(item.author))); p.appendChild(el("span", "", item.text));
      target.appendChild(p);
    }
  }); restore(target, key);
}
function renderMessages(data) {
  var signature = JSON.stringify([shown, thread, data, entryMark, discordBusy, discordReason(), DISCORD.human]);
  if (signature === drawing) { return; }
  retainVoicePlayers(privateDm() && data ? data.messages.filter(m => m.voice_note && m.deleted === null).map(m => m.id) : []);
  retainVideos(data ? data.messages.filter(m => m.video && m.deleted === null).map(m => m.id) : []);
  var key = focusKey(box), top = box.scrollTop, bottom = box.scrollHeight - top - box.clientHeight < 40;
  var newView = !drawing; drawing = signature; clear(box);
  if (!data) { box.appendChild(el("p", "empty muted", DISCORD.error || "Loading messages…")); return; }
  if (!data.messages.length && !data.limited?.messages) { box.appendChild(el("p", "empty muted", "Nothing said here yet. Say hello.")); }
  var divided = false;
  groupMessages(data.messages).forEach(function (item) {
    if (!divided && entryMark && item.message.id > entryMark && item.message.origin !== "human") {
      box.appendChild(el("div", "dc-new", "New messages")); divided = true; item.grouped = false;
    }
    box.appendChild(messageRow(item, data));
  });
  if (data.limited?.messages || data.messages.length === 100) {
    box.prepend(el("p", "hint", "Showing the latest " + data.messages.length + " messages. Earlier messages remain saved."));
  }
  if (data.limited?.quotes) { box.prepend(el("p", "hint", "Some reply previews are outside this window.")); }
  box.scrollTop = newView || bottom ? box.scrollHeight : top; restore(box, key);
}
function renderComposer() {
  var reason = groupReason(currentView()) || discordReason(), count = Array.from(input.value).length;
  var note = DISCORD.voice_notes && privateDm() && voiceDraft(routeKey());
  var recording = voicePreparing(routeKey());
  input.disabled = !!reason; input.readOnly = discordBusy || photoBusy || !!note || recording;
  var attached = DISCORD.photos && photoDraft(routeKey());
  var preparing = photoPreparing(routeKey());
  $("dc-send").disabled = !!reason || discordBusy || photoBusy || preparing || recording ||
    (!input.value.trim() && !attached && !note) || (!note && count > 2000);
  renderPhotoDraft(routeKey(), DISCORD.photos, !!reason || discordBusy || photoBusy || preparing || recording || !!note, DISCORD.videos);
  renderVoiceDraft(routeKey(), DISCORD.voice_notes && privateDm(), !!reason || discordBusy || photoBusy || preparing || !!attached);
  $("dc-emoji").disabled = !!reason || discordBusy || recording || !!note;
  $("dc-count").textContent = count + " / 2000"; $("dc-count").classList.toggle("bad", count > 2000);
  $("dc-to").textContent = DISCORD.title(currentView()) + (thread ? " thread" : "");
  var uploading = photoBusy && attached && attached.kind === "video";
  $("dc-why").textContent = reason || (preparing ? "Your photo is being prepared…" : failure || (uploading ? "Uploading your video…" : discordBusy ? "Saving…" : "Enter sends · Shift+Enter starts a new line"));
  $("dc-reply").hidden = !reply;
  $("dc-reply-name").textContent = reply ? "Replying to " + name(reply.author) + ": " + str(reply.text).slice(0, 100) : "";
}
function render() {
  var yes = active(); $("dc-tools").hidden = !yes; $("dc-composer").hidden = !yes; $("composer").hidden = yes;
  if (!yes) { $("dc-panel").hidden = true; retainVoicePlayers([]); retainVideos([]); drops.hide(); renderVoiceDraft(routeKey(), false, true); renderMembers(); return; }
  var data = windowData(), t = data && (data.threads || []).find(function (x) { return x.id === thread; });
  $("feed-title").textContent = DISCORD.title(currentView()) + (t ? " / " + t.name : "");
  var channel = DISCORD.channels().find(function (c) { return c.id === channelOf(currentView()); });
  $("feed-hint").textContent = DISCORD.error || groupReason(currentView()) || (channel && channel.topic) ||
    (currentGroup(currentView()) ? 'A private group with you and a few members.' : "A private conversation between you and this member.");
  $("dc-back").hidden = !thread;
  renderMessages(data); renderPanel(data); renderComposer(); renderMembers();
  if (data && !thread && document.visibilityState === "visible" && S.tab === "comms") { DISCORD.markRead(currentView()); saveDiscordRead(); }
  renderLists(); emit("discord-read");
}
function onView() {
  var next = currentView();
  if (shown !== next) { keepDraft(); shown = next; thread = 0; panel = ""; drawing = ""; entryMark = DISCORD.read[next] || 0; loadDraft(); }
  watchDiscord(active() ? next : "", thread); render();
}
function message(id) { var data = windowData(); return data && data.messages.find(function (m) { return m.id === id; }); }
function fail(error) { failure = error.message || "That change was not saved."; renderComposer(); emit("note", failure); }
function send() {
  if (!active() || $("dc-send").disabled) { return; }
  var text = input.value, key = routeKey(), body = { action: "post", channel: channelOf(shown), text: text };
  if (thread) { body.thread = thread; } if (reply) { body.reply_to = reply.id; }
  failure = "";
  var photo = DISCORD.photos ? photoDraft(key) : null;
  var note = DISCORD.voice_notes && privateDm() ? voiceDraft(key) : null;
  photoBusy = !!photo || !!note; renderComposer();
  (note ? prepareVoice(note) : preparePhoto(photo)).then(function (token) {
    if (note) { body.voice = token; delete body.text; }
    else if (token) { body[photo.kind === "video" ? "video" : "image"] = token; }
    return mutateDiscord(body);
  }).then(function () {
    clearPhoto(key, photo);
    clearVoice(key, note);
    if (!note) { drafts.delete(key); } replyDrafts.delete(key);
    if (key === routeKey() && input.value === text) { if (!note) { input.value = ""; } reply = null; renderComposer(); input.focus(); }
  }).catch(function (error) {
    // A refused/uncertain post may already have consumed the token. Preserve
    // the local photo, but stage a fresh token if he chooses to retry.
    if (photo) { photo.token = null; }
    if (note) { note.token = null; }
    fail(error);
  }).finally(function () { photoBusy = false; renderComposer(); });
}
// Why he cannot attach a photo or video to the open conversation now ('' when he can): the
// Attach button, a drop and a paste all ask this one rule.
function attachRefusal() {
  if (!active()) { return "Open a channel or DM to attach a photo or video."; }
  if (!DISCORD.photos) { return "Photo uploads are off in this mind."; }
  var reason = groupReason(currentView()) || discordReason();
  if (reason) { return reason; }
  if (discordBusy || photoBusy) { return "Wait until the message on its way is saved."; }
  if (voicePreparing(routeKey()) || voiceDraft(routeKey())) { return "Send or discard the voice note first."; }
  return "";
}
function note(words) { failure = words; renderComposer(); }
var attachments = setupPhotoComposer({ key:routeKey, refusal:attachRefusal,
  videos:() => ({ on:DISCORD.videos, off:DISCORD.videos_off }), changed:renderComposer, failed:fail, noted:note });
var drops = setupDropZone({ zone:$("feed").closest(".feedpanel"), overlay:$("dc-drop"), title:$("dc-drop-title"),
  hint:$("dc-drop-hint"), open:active, drop:function (files) { if (attachments.attach(files)) { input.focus(); } },
  state:function () { return { why:attachRefusal(), hint:DISCORD.videos
    ? "A photo, or an mp4, webm or mov video up to 50 MiB" : "A photo" }; } });
setupVoiceComposer({ key:routeKey, enabled:() => active() && DISCORD.voice_notes && privateDm() &&
  !discordBusy && !photoBusy && !discordReason() && !photoPreparing(routeKey()) && !photoDraft(routeKey()),
  changed:renderComposer, failed:fail });
function openDialog(mode, m, trigger) {
  dialog = { mode: mode, message: m }; returnTo = trigger || document.activeElement;
  $("dc-dialog-title").textContent = { emoji: "Add an emoji", react: "React to this message", edit: "Edit your message", thread: "Start a thread", delete: "Delete your message?" }[mode];
  $("dc-dialog-error").textContent = "";
  $("dc-dialog-value").value = mode === "edit" ? m.text : "";
  $("dc-dialog-value").hidden = mode === "delete" || mode === "emoji";
  $("dc-dialog-label").textContent = mode === "thread" ? "Thread name (up to 60 characters)" : mode === "react" ? "Or paste one emoji" : "Message (up to 2000 characters)";
  $("dc-dialog-label").hidden = mode === "delete" || mode === "emoji";
  $("dc-dialog-submit").hidden = mode === "emoji";
  $("dc-dialog-submit").textContent = mode === "delete" ? "Delete message" : "Save";
  $("dc-delete-hint").hidden = mode !== "delete";
  var emojis = $("dc-emoji-groups"); clear(emojis); emojis.hidden = mode !== "emoji" && mode !== "react";
  if (!emojis.hidden) { PICKER.concat(DISCORD.custom_emoji ? [CUSTOM_PICKER] : []).forEach(function (g) {
    emojis.appendChild(el("h4", "", g.name)); var grid = el("div", "dc-emoji-grid");
    g.emoji.forEach(function (emoji) {
      var custom = isCustom(emoji), b = button(custom ? "" : emoji);
      if (custom) { b.appendChild(emojiImg(emoji)); }
      b.dataset.pickEmoji = emoji; b.setAttribute("aria-label", emoji); grid.appendChild(b);
    }); emojis.appendChild(grid);
  }); }
  $("dc-dialog").showModal();
  if (!$("dc-dialog-value").hidden) { $("dc-dialog-value").focus(); }
}
function insertEmoji(emoji) {
  var start = input.selectionStart, end = input.selectionEnd;
  input.setRangeText(emoji, start, end, "end"); $("dc-dialog").close(); renderComposer(); input.focus();
}
function submitDialog(emoji) {
  if (!dialog || discordBusy) { return; }
  var mode = dialog.mode, value = emoji || $("dc-dialog-value").value, m = dialog.message;
  if (mode === "emoji") { insertEmoji(value); return; }
  if (mode === "react" && (!isOneEmoji(value, DISCORD.custom_emoji) || Array.from(value).length > 16)) { $("dc-dialog-error").textContent = "Choose or paste one emoji."; return; }
  if (mode === "thread" && (!value.trim() || Array.from(value.trim()).length > 60)) { $("dc-dialog-error").textContent = "Use a thread name of 1 to 60 characters."; return; }
  var body = { action: mode === "react" ? reactActionFor(m, value) : mode, message: m.id };
  if (mode === "react") { body.emoji = value; } if (mode === "edit") { body.text = value; } if (mode === "thread") { body.name = value; }
  $("dc-dialog-submit").disabled = true;
  mutateDiscord(body).then(function (j) { $("dc-dialog").close(); if (mode === "thread") { chooseThread(j.id); } })
    .catch(function (error) { $("dc-dialog-error").textContent = error.message; })
    .finally(function () { $("dc-dialog-submit").disabled = false; });
}
function action(ev) {
  var target = ev.target.closest("[data-action], [data-thread], [data-dm]"); if (!target) { return; }
  if (target.dataset.dm) { openView("dm:" + target.dataset.dm); input.focus(); return; }
  if (target.dataset.thread) { chooseThread(Number(target.dataset.thread)); return; }
  if (target.dataset.action === "poll-vote") {
    castVote(Number(target.dataset.poll), target.dataset.option).then(refreshDiscord).catch(fail); return;
  }
  var m = message(Number(target.dataset.message)), act = target.dataset.action; if (!m) { return; }
  if (act === "reply") { reply = m; renderComposer(); input.focus(); }
  else if (act === "thread") {
    var existing = (windowData().threads || []).find(function (t) { return t.parent === m.id; });
    if (existing) { chooseThread(existing.id); } else { openDialog(act, m, target); }
  } else if (["react", "edit", "delete"].indexOf(act) >= 0) { openDialog(act, m, target); }
  else { var body = { action: act === "react-emoji" ? "react" : act, message: m.id }; if (target.dataset.emoji) { body.emoji = target.dataset.emoji; } mutateDiscord(body).catch(fail); }
}
$("tab-comms").addEventListener("click", action);
$("dc-send").addEventListener("click", send);
input.addEventListener("input", function () { failure = ""; renderComposer(); });
input.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); if (!ev.repeat) { send(); } } });
$("dc-cancel-reply").addEventListener("click", function () { reply = null; renderComposer(); input.focus(); });
$("dc-emoji").addEventListener("click", function (ev) { openDialog("emoji", null, ev.currentTarget); });
$("dc-back").addEventListener("click", function () { chooseThread(0); });
$("dc-pins").addEventListener("click", function () { panel = panel === "pins" ? "" : "pins"; renderPanel(windowData()); });
$("dc-threads").addEventListener("click", function () { panel = panel === "threads" ? "" : "threads"; renderPanel(windowData()); });
$("dc-dialog-cancel").addEventListener("click", function () { $("dc-dialog").close(); });
$("dc-dialog-close").addEventListener("click", function () { $("dc-dialog").close(); });
$("dc-dialog-form").addEventListener("submit", function (ev) { ev.preventDefault(); submitDialog(); });
$("dc-emoji-groups").addEventListener("click", function (ev) { var b = ev.target.closest("[data-pick-emoji]"); if (b) { submitDialog(b.dataset.pickEmoji); } });
$("dc-dialog").addEventListener("close", function () {
  dialog = null; var key = returnTo && returnTo.dataset.focus;
  if (returnTo && returnTo.isConnected) { returnTo.focus({ preventScroll: true }); }
  else if (!restore(box, key)) { input.focus(); }
});
on("discord-open", onView);
on("feed", function () { if (!active()) { onView(); } });
on("discord-view", function () { render(); renderLists(); });
on("status", render);
on("comms-show", onView);
