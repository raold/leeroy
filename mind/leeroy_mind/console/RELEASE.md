# Release the guild console

Use this checklist in an authorized installation window. The owner must be known offline for the release. The later in-game acceptance pass starts after services are healthy. Keep the private log, backup locations and rollback line with the release owner.

Shipped features ship on. If one misbehaves after the release, switch it off
with the [rollback guide](ROLLOUT.md): rollback order, what to check, and which
switches need a restart or a reload.

## 1. Establish the release inputs

- [ ] Find the last installed commit and the merged commits on public main that are still missing. Compare by content, since installed commits have other SHAs. List them in main's order, and note for each one left out why: a commit that needs a skipped one will conflict. The script never fetches: fetch first, or it refuses a commit that isn't on the local `origin/main`.
- [ ] Look at the paths those commits touch. Without a flag the script takes only `mind/`, `selfie/`, `voice/`, `picker/`, `.github/` and a few root files. `modules/`, `config/` and `patches/` need `--native`, `scripts/` needs `--allow-scripts`. It always refuses anything else, the dojo included.
- [ ] For `--native`, check that CI built the final source, and that the live configs have the keys it needs: `config/` in the repository is an export, never the live file.
- [ ] Compare the installed database's `PRAGMA user_version` (read-only) with the newest file in `leeroy_mind/storage/migrations`. The release runs `db migrate`, which applies every missing migration in order. Read the ones that will run: an older build refuses a newer database, so a rollback then needs the snapshot too. [Migrator](../storage/db.py)
- [ ] Shipped features ship on. Set an explicit `false` with a comment only where the owner has ruled it.
- [ ] Changes under `voice/` need the voice service stopped first.
- [ ] The checkout must be clean. Uncommitted edits in it are set aside before the release and put back right after it, byte for byte, with `scripts/ac-release-edits.py` (`aside`, then `back`). Until they are back, the mind runs without them, so restart it and the console afterwards. Never commit, reset or drop them for a release.

## 2. Preview and run the release

In Git Bash on the selected install, with the commits in order:

```sh
bash scripts/ac-release.sh --dry-run <commit>...            # add --native or --allow-scripts as needed
bash scripts/ac-release.sh <commit>...                      # the same line without --dry-run
```

- [ ] Read every line of the dry run. It refuses a dirty tree, an unfinished Git operation, another release's or a build's lock, an active GPU run, an owner who is online or whose state is unknown, and open raids. `--allow-raid ID` excuses one raid and needs approval for exactly that raid. Commits that are already installed are skipped.
- [ ] Check that there is room for a whole copy of `mind.db`, and for the native binaries with `--native`. Check the newest verified guild backup and what it covers: the release's own snapshot holds the mind's database only, not the characters.
- [ ] Run it and keep the output private. It stops the services, copies `mind.db` to `snapshots/pre-release-<stamp>.db`, and applies the commits. With `--native` it also saves the old binaries, applies missing module patches and builds. Then it migrates, starts the services, restarts the installed console task and runs the health check.
- [ ] Check the installed HEAD, the schema version, a fresh bridge greeting and the console. Commits are cherry-picked, so the install has SHAs of its own: compare About with **that checkout's** HEAD. If the output says the console task is absent or didn't start, start the console by hand. [Release script](../../../scripts/ac-release.sh) and [snapshot and rollback helper](../../../scripts/ac-release-data.py)

A judged dungeon has its own way in, `scripts/ac-release-judged.py` (`check`, `go`, `back`, `after`); its docstring explains it.

## 3. Check the scheduled tasks and phone

In PowerShell, inspect the installed console task before reinstalling it. Read the executable and arguments on its `runs` line.

```powershell
.\scripts\ac-console-schedule.ps1 -Status
```

Copy the installed action's `--root`, `--data-dir` and `--key-file` paths into the placeholders below. Use the key file's path only. Verify its `--allow-host` against the approved MagicDNS hostname. If the task is absent, obtain the approved installation paths and host before continuing. Preview the replacement in the same PowerShell session.

```powershell
$consoleTask = @{
    Root      = '<installed root>'
    DataDir   = '<installed data directory>'
    KeyFile   = '<installed stable key file path>'
    AllowHost = '<approved MagicDNS hostname>'
}
.\scripts\ac-console-schedule.ps1 -Show @consoleTask
```

Compare the preview's executable, working directory and arguments with the approved installation. After they match, replace the task using the same values. Check the resulting `runs` line against the preview. Preserve the existing health and backup schedules and backup configuration.

```powershell
.\scripts\ac-console-schedule.ps1 -Install @consoleTask
.\scripts\ac-console-schedule.ps1 -Status
.\scripts\ac-health-schedule.ps1 -Status
.\scripts\ac-guild-backup-schedule.ps1 -Status
```

- [ ] Verify `leeroy-console` is the owner's Limited interactive logon task, starts the installation's mind venv hidden with the correct host and stable key, and runs a single instance. Check that the task actually starts the new code and that a restart preserves the trusted bookmark. Keep the loopback listener and tailnet-only Tailscale Serve mapping. Test the phone on the tailnet, dark/light themes, scrollable rails, Channels drawer, help, Escape/Close and return focus. Only rotate a key when intended, then restart and validate the replacement and old bookmark. [Console task](../../../scripts/ac-console-schedule.ps1)
- [ ] Check `leeroy-health` runs every 15 minutes while the user is logged on. If absent from an installation intended to use it, install with `scripts/ac-health-schedule.ps1 -Install`. Verify a fresh result and the matching health record. [Health task](../../../scripts/ac-health-schedule.ps1)
- [ ] Verify the daily guild backup task, mounted destination, last run, manifest, verification result and chosen DB coverage. Default is 03:00 local. Preview with `scripts/ac-guild-backup-schedule.ps1 -Show -At '03:00'`; reinstall with `-Install` and the approved configuration, adding `-WithDb` only when native DB coverage is intended. A missed run starts when the user next logs on. Check the backup privately. [Backup task](../../../scripts/ac-guild-backup-schedule.ps1)

## 4. Accept the console with the owner out and in

Start with known logout, then repeat the second column of observations after a fresh owner login. Record the observed time, installation SHA, tab, check and outcome. Keep private text, photos, prompts and keys out of evidence shared publicly. Inspect available controls and receipts. A release alone does not authorize a real transfer, vote, stop, GPU render or force-release.

| Tab | Owner out | Owner in |
| --- | --- | --- |
| Tonight | Read each card's source and date. Confirm known logout and last night or a specific missing reason. | Verify observed login and refreshed kit/signups without exposing private messages. |
| Comms | Discord channels, authorized DMs and groups are readable. WoW send explains the offline gate. Inspect eligible guarded heroic posts and a fresh playing indication if a run exists. | Check the right WoW audience, owner/bridge and reply availability. Check voice room, mute/deafen and receipts for an intended reply. Discord stays separate. |
| Raid | Read recent ledger and any owned offline run. Check current phase and available controls. | Check the actual owner group, leader eligibility and current phase. An intended summon needs its own ACK/job after any handback and a quiet owner group. |
| Guild | Check roster, awards, Decisions and any pending or talk-only state. Inspect exact outflow/mail evidence if present. | Check the current roster and only the eligible poll or overrule. A scheduled rank/strategy restoration remains pending until its own evidence. |
| Social | Read dated relationship/history panels or explicit setup/empty states. | Follow a face into the correct member. Verify history stays tied to its recorded source and date. |
| Personas | Open a profile, Insight, dials and active nudges. Verify stale pins, expiry, disabled edits and applicable photo gates. | Check the profile deep link, scoped Message/Whisper, preview gate and current string eligibility. Any approved action needs its own result. |
| Board | Check forum, delivered letters, write-ups and pending replies. | Check audience, reply/withdraw state and the same stored history after refresh. |
| Calendar | Verify local dates, pending/posted events, signups and missed nights. | Check the owner's signup and a participant profile against the same event. |
| Bank | Check snapshot source/age, purchased or empty tabs, and reconciled withdrawal outflow. | Check refreshed stock and separate money/movement history. A confirmed posting has no mail-header number. |
| Realm | Read rivals, world cards and first-kill rows. For an enabled due day block, check the exact permit and native step evidence. | Observe only a validated overlapping request yielding the activity; verify handback and original command separately. |
| Training | Read the overhead gate, trials, coverage days and eligible cohorts. Keep any unresolved cleanup fenced. | Inspect the played human-raid cohort, applicable strategy and measured evidence. Preserve the distinction between recorded, adopted and effective. |
| Dojo | Check its isolated layout, build/baseline and named gate or explicit absent state. | Verify the same named scenario/replay. The live game login does not start a Dojo job. |
| Library | Check local text search, source and any missing schema. Inspect the deeper-search gate. | Check deeper search only with a resident embedding model and compatible mind. Ordinary text search remains available. |
| Lab | Inspect pending decisions, scores, denominators and freeze state. Verify control or read-only mode. | Check eligible visible feedback and weight version. Private/deleted content stays scoped. |
| Ops | Check each panel, source age, switch dependencies, release drift, schedules and backup. Check fresh preview availability only for an intended operation. | Known login blocks Ops writes. Check the current reason and health separately. Read-only panels remain available. |
| Mind | Verify process family/lock, bridge and game/voice links, positively known absence, filtered logs and resident models. | Confirm a fresh owner session and voice-to-mind link separately. Stop/restart requests must show the in-game confirmation. |

- [ ] On each tab open **?**, check its heading and About version/source, then close it and verify focus returns. Check nested Personas and both header GPU controls. Check that losing a source produces a reason or stale timestamp and that new observations clear it. Use a rehearsal for disruptive mind-down, no-control, missing-schema, timeout and rotation fault cases.
- [ ] When the release touches Decisions, verify `[server]` and `[decisions]` are on (both default on) after restarting mind and console. Apply the intended roster/mail/restock native keys with `.reload config`, reconnect, and check `member_bank_mail`. Separate private officer posts, one withdrawal, in-flight mail and confirmed posting. A late job repairs only the exact original reference. Inspect strategy/roster restoration at its safe point. [Decision rollout](../decisions/README.md#release-and-switches)
- [ ] When it touches day plans, verify both planning and Realm physical switches (all default on), a fresh `day_plan_handoff_v1` greeting and the relevant day's schedule. Check arrival and activity separately from planning. Login can coexist with day activity. A validated add, raid or string can yield it. Check deadline, native cleanup and the original request's result. Preserve any dispatched unknown across reboot. [Day plans](../godmode/README.md)
- [ ] When it touches heroics, verify both heroic switches (both default on), guarded Discord posts, valid DungeonClear driver/strategies and `member_dungeon_v1`. Observe proposal, final-roster consent, the original start, the bound map 602 copy and fresh five-member progress before crediting play. Login alone keeps an accepted run. Confirm encounter facts only for their witnesses; split witnesses can yield separate results without a party-wide speaker. Verify the original native terminal and matching later returned status separately.
- [ ] A shared slot released after a verified cleanup failure and 600 seconds can admit disjoint members. Inspect the original roster's exact handback before reuse. A crash before initial group creation can clear with matching current and persisted origin/difficulty/leader proof for the leader and verified receipt revision. A missing session, independent owner or group, changed state, or unverified readback leaves the hold pending. Preserve the receipt and escalate contradictory evidence; Ops Realm release cannot clear it. [Heroic receipt inspection](../godmode/README.md#inspecting-an-unresolved-return)

## 5. Handle failure or roll back

1. Read the stage and the printed recovery line. A failed dry run or preflight means correct the named prerequisite before retrying.
2. After a later failure the script takes the release back by itself. The services are stopped by then, and it needs that stop confirmed before it restores the checkout and the finished SQLite snapshot. After a native build attempt it also restores the saved binaries. Check the actual result of every step and subsequent restart.
3. A final **post-release health FAIL** returns exit **2** with the completed release still installed. That is expected when the game servers were off on purpose: health then fails for them and for what depends on them. Don't run the printed rollback line for that. Inspect the individual check with Ops and the [health command](../../../scripts/ac-health.sh), its age, owning service and evidence. Decide with the release owner whether to correct that cause in place or roll back. An exit code alone does not establish which stage failed.
4. For an authorized manual rollback, preserve the failed installation's diagnostics, outstanding native receipts and any data created after the snapshot. Use this run's printed pre-release SHA, snapshot and recovery line. Confirm services stopped before restoring matching files. Omit a snapshot restore if the helper says it was never created. Verify the restored database, prior native build/binaries, restarted services and console task. Recheck health, About, schedules and private phone access. Restoring mind SQLite does not undo native gameplay or settle native member receipts.
5. If stop, restore, build or restart cannot be verified, retain the backup and journals and report the exact failed stage to the release owner. Preserve unresolved body fences for independent handback. Record actual live acceptance separately from rehearsal results.
