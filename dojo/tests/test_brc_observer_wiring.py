"""The Blackrock Caverns observer's wiring (modules/mod-dojo/src/Runtime/DojoBrcObserver.cpp). CI never compiles the
observer (training builds only), so what its Lib's tests cannot see is read from its source here: a UnitScript hook that
is overridden but missing from its hook list is silently never called."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import brc

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "modules" / "mod-dojo" / "src" / "Runtime"
OBSERVER = (RUNTIME / "DojoBrcObserver.cpp").read_text(encoding="utf-8")
STIMULUS = (RUNTIME / "DojoBrcStimulus.cpp").read_text(encoding="utf-8")
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib"

# Each script class of the observer, its overrides and the hook that makes the core call each of them.
HOOKS = dict(
    BrcMaps=dict(OnDestroyMap="ALLMAPHOOK_ON_DESTROY_MAP", OnMapUpdate="ALLMAPHOOK_ON_MAP_UPDATE",
                 OnPlayerEnterAll="ALLMAPHOOK_ON_PLAYER_ENTER_ALL", OnPlayerLeaveAll="ALLMAPHOOK_ON_PLAYER_LEAVE_ALL"),
    BrcSpells=dict(OnSpellCast="ALLSPELLHOOK_ON_CAST", OnSpellCastCancel="ALLSPELLHOOK_ON_CAST_CANCEL",
                   OnSpellPrepare="ALLSPELLHOOK_ON_PREPARE"),
    BrcXp=dict(OnPlayerGiveXP="PLAYERHOOK_ON_GIVE_EXP",
               OnPlayerRewardKillRewarder="PLAYERHOOK_ON_REWARD_KILL_REWARDER"))


def class_body(name: str) -> str:
    start = OBSERVER.index(f"class {name} ")
    return OBSERVER[start:OBSERVER.index("\n};\n", start)]


def method_body(text: str, name: str) -> str:
    start = re.search(rf"\bvoid {name}\(", text).start()
    end = re.search(r"\n    \}(\n|$)", text[start:]).end()
    return text[start:start + end]


def function_body(text: str, signature: str) -> str:
    """A file-scope function, comments gone."""
    start = text.index("\n" + signature + "(") + 1
    return re.sub(r"//[^\n]*", "", text[start:text.index("\n}\n", start)])


def words(text: str) -> str:
    """The code without its comments and line breaks, to compare it word for word."""
    return " ".join(re.sub(r"//[^\n]*", "", text).split())


def hook_name(method: str) -> str:
    return "UNITHOOK_" + re.sub(r"(?<!^)(?=[A-Z])", "_", method).upper()


class BrcObserverWiringTest(unittest.TestCase):
    def test_every_unit_hook_the_observer_overrides_is_in_its_hook_list(self):
        units = class_body("BrcUnits")
        hooks = set(re.findall(r"UNITHOOK_\w+", units[:units.index("{ }")]))
        overridden = re.findall(r"void (\w+)\([^)]*\) override", units)
        self.assertIn("OnHeal", overridden)
        for method in overridden:
            with self.subTest(method=method):
                self.assertIn(hook_name(method), hooks)

    def test_every_other_hook_is_in_its_own_class_s_list_too(self):
        """Without its hook the core never calls the method: `dark_command_casts` would read 0, a believable value."""
        for name, hooks in HOOKS.items():
            body = class_body(name)
            with self.subTest(name=name):
                self.assertEqual(set(re.findall(r"void (\w+)\([^)]*\) override", body)), set(hooks))
                self.assertEqual(set(re.findall(r"\b[A-Z]+HOOK_\w+", body[:body.index("{ }")])), set(hooks.values()))

    def test_a_heal_drops_its_pairs_tag_whatever_it_gave(self):
        """Review I1 on #722: OnHeal comes on every heal path in the same order, a full overheal with gain 0, so the
        pair's tag is dropped before anything reads the gain."""
        on_heal = re.sub(r"//[^\n]*", "", method_body(class_body("BrcUnits"), "OnHeal"))
        body = on_heal[on_heal.index("{"):]
        self.assertIn("HealLanded(", body)
        gain_read = re.search(r"\bgain\b", body)
        self.assertLess(body.index("HealLanded("), gain_read.start() if gain_read else len(body))

    def test_each_hook_tag_carries_the_game_time_ms(self):
        """Review I1 on #722: a tag is taken only by damage in its own ms, so each one is stamped with Now()."""
        pre_hit = method_body(class_body("BrcUnits"), "PreHit")
        self.assertRegex(pre_hit, r"run->PreHit\([^;]*Now\(\)\);")

    def test_twitchy_is_read_before_the_shadows_absorb(self):
        """The shadows' 76164 absorbs all damage, so OnDamage sees none: Twitchy is read in the hooks before absorbs."""
        units = class_body("BrcUnits")
        for hook in ("ModifyMeleeDamage", "ModifyPeriodicDamageAurasTick", "ModifySpellDamageTaken"):
            with self.subTest(hook=hook):
                self.assertIn("SeeShadowHit(", method_body(units, hook))
        self.assertNotIn("ShadowStruck(", method_body(units, "OnDamage"))

    def test_a_second_instance_marks_both_runs_plans_shared(self):
        """PM, 2026-12-24: the plan hook names no instance, so from the moment two are open neither run's plan counters
        say anything."""
        body = function_body(OBSERVER, "void Open")
        self.assertRegex(body, r"runs\.size\(\) > 1\)\s*for \(auto& \w+ : runs\)\s*\w+\.second\.PlansShared\(\);")
        self.assertLess(body.index("runs.emplace("), body.index("PlansShared("))

    def test_each_boss_s_state_is_its_own(self):
        """One boss's state read for all would open a pull for every boss at once, from the entry on."""
        body = function_body(OBSERVER, "std::array<uint8_t, BossCount> States")
        self.assertRegex(body, r"for \(uint32 i = 0; i < BossCount; \+\+i\)\n"
                               r"\s*states\[i\] = uint8\(script \? script->GetBossState\(i\) : TO_BE_DECIDED\);")

    def test_a_run_reads_the_bosses_as_its_first_player_enters(self):
        """A pull in the first second, before the first tick, is this run's: the watch starts from the states at the
        entry, before the stage or a tick reads or sets any."""
        body = function_body(OBSERVER, "void Open")
        self.assertRegex(body, r"if \(runs\.count\(instance\)\)\s*return;")
        self.assertRegex(body, r"runs\.emplace\(instance, Run\(instance\)\)\.first->second"
                               r"\.Baseline\(States\(ScriptOf\(map\)\)\);")
        self.assertEqual(OBSERVER.count(".Baseline("), 1)

    def test_a_run_opens_with_its_first_player_and_before_it_is_told_of_them(self):
        """Opened after, the first member would have no XP line and its arrival no stage; opened as the map is made, an
        instance nobody enters would have a run (review of #834, M2)."""
        self.assertEqual(len(re.findall(r"(?<!\w)Open\(", OBSERVER)), 2)  # its own definition, and the one call
        entry = method_body(class_body("BrcMaps"), "OnPlayerEnterAll")
        self.assertIn("Open(map);", entry)
        for told in ("->Arrived(", "->Entered("):
            self.assertLess(entry.index("Open(map);"), entry.index(told))

    def test_a_second_beside_raz_and_a_stalled_one_come_from_one_reading(self):
        """Gate rule H: raz_near_samples shows that raz_stall_near could have counted and stall_samples that the reading
        finds a stall at all, so all three come from one reading of the stall reason: anywhere for the last, then beside
        Raz for the others. They are handed over before the tick, once a second."""
        body = function_body(OBSERVER, "void Tick")
        look = body[body.index("DoForAllPlayers("):body.index("\n    });")]
        self.assertRegex(look, r"\{\n\s*PlayerbotAI\* ai = [^;]*;\n"
                               r"\s*if \(!ai \|\| !DcRun::Of\(ai\)\.enabled\)\n\s*return;\n"
                               r"\s*bool const stalled = !ai->[^;]*DcKey::StallReason[^;]*empty\(\);\n"
                               r"\s*stallAnywhere = stallAnywhere \|\| stalled;\n"
                               r"\s*if \(!raz \|\| !raz->IsAlive\(\) \|\| "
                               r"player->GetExactDist\(raz\) > RazNearYards\)\n\s*return;\n"
                               r"\s*besideRaz = true;\n\s*stallBesideRaz = stallBesideRaz \|\| stalled;\s*$")
        for flag, call in (("besideRaz", "BesideRaz"), ("stallAnywhere", "Stalled")):
            self.assertRegex(body, rf"\n    if \({flag}\)\n\s*run->{call}\(\);\n")
            self.assertEqual(body.count(f"{call}()"), 1)
            self.assertLess(body.index(f"run->{call}()"), body.index("run->Tick("))
        self.assertIn("run->Tick(states, razArea, stallBesideRaz, now)", body)  # raz_stall_near's own flag

    def test_the_fight_is_read_before_the_tick_that_may_end_it(self):
        """The end line's last reading and its living members come from the same second."""
        body = function_body(OBSERVER, "void Tick")
        self.assertLess(body.index("SeeFights("), body.index("run->Tick("))
        self.assertLess(body.index("TrashStanding("), body.index("run->Tick("))

    def test_the_chain_window_is_read_each_map_update_and_the_lib_says_when(self):
        """A half second is finer than the 1 s tick, so the window is asked for at every update, before the tick that
        may end the pull."""
        update = method_body(class_body("BrcMaps"), "OnMapUpdate")
        self.assertRegex(update, r"SeeWindow\(map\);\n\s*Tick\(map, diff\);")
        body = function_body(OBSERVER, "void SeeWindow")
        self.assertRegex(body, r"uint64 const now = Now\(\);\n\s*if \(!run \|\| !run->WindowDue\(now\)\)\n\s*return;")
        self.assertRegex(body, r"if \(!player->IsAlive\(\)\)\n\s*return;")
        self.assertIn("Write(run->Window(", body)

    def test_each_member_is_read_as_it_stands(self):
        """Every value of the window's member, in its place: rooted and moving swapped would tell the opposite of what
        happened, and no other test would see it (review of #835, M1)."""
        body = function_body(OBSERVER, "void SeeWindow")
        self.assertRegex(body, r"Creature\* romogg = script \? "
                               r"script->GetCreature\(uint32\(Boss::Romogg\)\) : nullptr;")
        self.assertRegex(body, r"double const yards = romogg \? double\(player->GetExactDist\(romogg\)\) : -1\.0;\s*"
                               r"seen\.members\.push_back\(WindowMember\{ player->GetGUID\(\)\.GetRawValue\(\), "
                               r"RoleOf\(player\), yards, SpotOf\(player\),\s*"
                               r"Rooted\(player\), player->isMoving\(\),\s*"
                               r"uint32\(player->GetMotionMaster\(\)->GetCurrentMovementGeneratorType\(\)\),\s*"
                               r"CastingOf\(player\), std::nullopt \}\);")

    def test_a_cast_still_being_made_is_told(self):
        """A healer who dies in the middle of a heal must not look like one whose order to run was refused (review of
        #835, I1). A bolt in flight keeps its slot; its cast is over."""
        body = function_body(OBSERVER, "uint32 CastingOf")
        self.assertRegex(body, r"cast = SlotNow\{ spell->GetSpellInfo\(\)->Id, "
                               r"spell->getState\(\) == SPELL_STATE_PREPARING \};")
        self.assertRegex(body, r"channel = SlotNow\{ spell->GetSpellInfo\(\)->Id, "
                               r"spell->getState\(\) != SPELL_STATE_FINISHED \};")
        for slot, spell in (("cast", "CURRENT_GENERIC_SPELL"), ("channel", "CURRENT_CHANNELED_SPELL")):
            self.assertRegex(body, rf"if \(Spell const\* spell = player->GetCurrentSpell\({spell}\)\)\n\s*{slot} = ")
        self.assertIn("return ReadCasting(cast, channel);", body)

    def test_the_camp_is_the_leading_tank_s_own(self):
        body = function_body(OBSERVER, "void SeeWindow")
        self.assertRegex(body, r"DcRun::Of\(ai\)\.enabled")
        self.assertRegex(body, r"GetValue<DcPullContext&>\(DcKey::PullContext\)->Get\(\)")
        self.assertRegex(body, r"if \(pull\.HasCamp\(\)\)\n\s*seen\.campYards = player->GetExactDist\(pull\.camp\);")

    def test_a_member_s_last_cast_is_no_trigger_of_another(self):
        """A proc after a charge would hide the charge."""
        body = function_body(OBSERVER, "void PlayerCast")
        self.assertRegex(body, r"bool const own = !spell->IsTriggered\(\);")
        self.assertRegex(body, r"if \(!shot && !burst && !own\)\n\s*return;")
        self.assertRegex(body, r"if \(own\)\n\s*run->MemberCast\(player->GetGUID\(\)\.GetRawValue\(\), spellInfo->Id, "
                               r"CastTarget\(player, target\),\s*Now\(\)\);")
        # The hooks run on every map's thread, and the run is shared.
        self.assertRegex(body, r"std::lock_guard<std::recursive_mutex> guard\(observer\);\n\s*"
                               r"Run\* run = RunOf\(player->FindMap\(\)\);")
        target = function_body(OBSERVER, "CastOn CastTarget")
        self.assertRegex(target, r"if \(!target\)\n\s*return ReadCast\(std::nullopt, false\);\n\s*"
                                 r"return ReadCast\(TargetNow\{ "
                                 r"target->GetCharmerOrOwnerPlayerOrPlayerItself\(\) != nullptr,\s*"
                                 r"!target->IsPlayer\(\) && target->GetEntry\(\) == Id::Romogg, "
                                 r"target->GetEntry\(\) \},\s*target == player\);")
        self.assertNotIn("CastOn::", target)

    def test_damage_into_romogg_is_read_with_the_hook_that_named_it(self):
        units = class_body("BrcUnits")
        self.assertRegex(method_body(units, "PreHit"),
                         r"!target->IsPlayer\(\) && target->GetEntry\(\) != Id::Romogg")
        for hook, kind in (("ModifySpellDamageTaken", "Spell"), ("ModifyPeriodicDamageAurasTick", "Dot")):
            with self.subTest(hook=hook):  # whoever the target is: PreHit itself says which it keeps
                self.assertRegex(method_body(units, hook),
                                 rf"override\n    \{{\n\s*if \(damage(?: > 0)? && spellInfo\)\n\s*"
                                 rf"PreHit\(target, attacker, BlowKind::{kind}, spellInfo->Id\);")
        damage = method_body(units, "OnDamage")
        self.assertRegex(damage, r"else if \(victim->GetEntry\(\) == Id::Romogg\)[^;]*?\n\s*run->Spilled\("
                                 r"victim->GetGUID\(\)\.GetRawValue\(\), attacker->GetGUID\(\)\.GetRawValue\(\),\s*"
                                 r"player->GetGUID\(\)\.GetRawValue\(\), RoleOf\(player\),\s*"
                                 r"attacker != player \? attacker->GetEntry\(\) : 0, damage, Now\(\)\);")

    def test_a_dark_command_is_counted_as_corla_begins_it(self):
        """A cast that is kicked never goes off, so OnSpellCast can't count it. The core calls OnSpellPrepare only once
        a cast has begun."""
        prepare = method_body(class_body("BrcSpells"), "OnSpellPrepare")
        self.assertRegex(prepare, r"bool const corlas = caster->GetEntry\(\) == Id::Corla && "
                                  r"spellInfo->Id == Id::DarkCommand;")
        self.assertRegex(prepare, r"if \(\(!corlas && !romoggs\) \|\| !Brc\(caster->FindMap\(\)\)\)\n\s*return;")
        self.assertRegex(prepare, r"if \(corlas\)\n\s*\{\n\s*run->DarkCommandBegins\(\);\n\s*return;\n\s*\}")
        self.assertEqual(OBSERVER.count("DarkCommandBegins("), 1)
        self.assertLess(prepare.index("guard(observer);"), prepare.index("DarkCommandBegins("))
        self.assertLess(prepare.index("DarkCommandBegins("), prepare.index("CallForHelpBegins("))

    def test_a_state_line_s_member_is_read_with_its_place_and_its_target_s_entry(self):
        body = function_body(OBSERVER, "PullNow PullOf")
        self.assertRegex(body, r"\n\s*member\.at = SpotOf\(player\);")
        self.assertRegex(body, r"\n\s*std::tie\(member\.on, member\.target\) = TargetOf\(player, boss\);")

    def test_corla_s_own_zealots_are_read_and_no_others(self):
        """Map 645 keeps evolved zealots on patrol of its own: only what she summoned is hers."""
        body = function_body(OBSERVER, "PullNow PullOf")
        self.assertRegex(body, r"if \(boss && which == Boss::Corla\)\n\s*now\.zealots = ZealotsOf\(boss\);")
        self.assertIn("std::vector<ZealotSeen> ZealotsOf(Creature* corla)", OBSERVER)
        zealots = function_body(OBSERVER, "std::vector<ZealotSeen> ZealotsOf")
        self.assertRegex(zealots, r"for \(uint32 entry : \{ Id::Zealot, Id::EvolvedZealot \}\)")
        self.assertRegex(zealots, r"if \(!summon \|\| summon->GetSummonerGUID\(\) != corla->GetGUID\(\)\)\n"
                                  r"\s*continue;")
        self.assertRegex(zealots, r"ZealotSeen\{ zealot->GetGUID\(\)\.GetRawValue\(\), entry,\s*"
                                  r"zealot->IsAlive\(\) \? double\(zealot->GetHealthPct\(\)\) : 0\.0,\s*"
                                  r"SpotOf\(zealot\),\s*zealot->GetAuraCount\(Id::Evolution\) \}")

    def test_whom_karsh_attacks_is_read_and_a_pet_goes_by_its_entry(self):
        body = function_body(OBSERVER, "PullNow PullOf")
        self.assertRegex(body, r"if \(boss && which == Boss::Karsh\)\n\s*now\.victim = VictimOf\(boss\);")
        self.assertIn("std::optional<VictimNow> VictimOf(Creature* karsh)", OBSERVER)
        self.assertEqual(words(function_body(OBSERVER, "std::optional<VictimNow> VictimOf")), words("""
std::optional<VictimNow> VictimOf(Creature* karsh)
{
    Unit* victim = karsh->GetVictim();
    if (!victim)
        return std::nullopt;
    return victim->IsPlayer() ? VictimNow{ victim->GetGUID().GetRawValue() }
                              : VictimNow{ std::nullopt, victim->GetEntry() };"""))

    def test_a_zealot_s_own_stack_comes_with_its_place(self):
        """The two posts are told apart by where their zealots kneel."""
        apply = method_body(class_body("BrcUnits"), "OnAuraApply")
        self.assertRegex(apply, r"aura->GetSpellInfo\(\)->StackAmount, atPost, SpotOf\(unit\)\)\);")

    # What a pull's lines say, word for word: every break of these leaves a line that looks right and is false, such as
    # no zealots or a member at 0.00/0.00 (review of #842, M3).

    def test_a_member_s_target_is_its_victim_and_else_what_it_has_selected(self):
        self.assertEqual(words(function_body(OBSERVER, "std::pair<On, uint32_t> TargetOf")), words("""
            std::pair<On, uint32_t> TargetOf(Player* player, Creature const* boss)
            {
                Unit* target = player->GetVictim();
                if (!target)
                    target = ObjectAccessor::GetUnit(*player, player->GetTarget());
                if (!target)
                    return ReadTarget(std::nullopt);
                return ReadTarget(TargetNow{ target->GetCharmerOrOwnerPlayerOrPlayerItself() != nullptr, target == boss,
                                             target->GetEntry() });"""))

    def test_all_her_zealots_are_read_kneeling_evolved_or_dead(self):
        self.assertEqual(words(function_body(OBSERVER, "std::vector<ZealotSeen> ZealotsOf")), words("""
            std::vector<ZealotSeen> ZealotsOf(Creature* corla)
            {
                std::vector<ZealotSeen> zealots;
                for (uint32 entry : { Id::Zealot, Id::EvolvedZealot })
                {
                    std::list<Creature*> found;
                    corla->GetCreatureListWithEntryInGrid(found, entry, SearchYards);
                    for (Creature* zealot : found)
                    {
                        TempSummon const* summon = zealot->ToTempSummon();
                        if (!summon || summon->GetSummonerGUID() != corla->GetGUID())
                            continue;
                        zealots.push_back(ZealotSeen{ zealot->GetGUID().GetRawValue(), entry,
                                                      zealot->IsAlive() ? double(zealot->GetHealthPct()) : 0.0,
                                                      SpotOf(zealot), zealot->GetAuraCount(Id::Evolution) });
                    }
                }
                return zealots;"""))
        self.assertRegex(OBSERVER, r"SearchYards = 100\.0f;")

    def test_a_pull_is_handed_on_as_it_was_read(self):
        """A value set after its member is stored is lost, and so is what is cleared again."""
        self.assertEqual(words(function_body(OBSERVER, "PullNow PullOf")), words("""
            PullNow PullOf(Map* map, InstanceScript* script, Boss which)
            {
                Creature* boss = script ? script->GetCreature(uint32(which)) : nullptr;
                std::optional<BossNow> seen;
                if (boss)
                    seen = BossNow{ boss->GetHealthPct(), boss->IsAlive(), boss->IsInCombat(), boss->IsInEvadeMode(),
                                    boss->FindCurrentSpellBySpellId(Id::Skullcracker) != nullptr,
                                    script->GetBossState(uint32(which)) == DONE };
                PullNow now = ReadBoss(seen);
                for (auto const& mob : TrashFighting(map, script))
                    now.trash.push_back(mob.second);
                if (boss && which == Boss::Corla)
                    now.zealots = ZealotsOf(boss);
                if (boss && which == Boss::Karsh)
                    now.victim = VictimOf(boss);
                map->DoForAllPlayers([&](Player* player) {
                    MemberNow member{};
                    member.guid = player->GetGUID().GetRawValue();
                    member.role = RoleOf(player);
                    member.alive = player->IsAlive();
                    member.healthPct = player->GetHealthPct();
                    if (player->GetMaxPower(POWER_MANA) > 0)
                        member.manaPct = player->GetPowerPct(POWER_MANA);
                    member.yards = boss ? double(player->GetExactDist(boss)) : -1.0;
                    member.z = player->GetPositionZ();
                    member.rooted = Rooted(player);
                    std::tie(member.on, member.target) = TargetOf(player, boss);
                    member.at = SpotOf(player);
                    now.members.push_back(member);
                });
                return now;"""))

    # Beauty's puppies: she summons them, so the trash's own way to the Lib (TrashOf) never tells of them.

    def test_her_living_puppies_are_read_as_she_is_engaged(self):
        self.assertIn("\nstd::vector<PupNow> PupsOf(Unit* beauty)\n", OBSERVER)
        self.assertEqual(words(function_body(OBSERVER, "std::vector<PupNow> PupsOf")), words("""
            std::vector<PupNow> PupsOf(Unit* beauty)
            {
                std::vector<PupNow> pups;
                for (uint32 entry : Id::Pups)
                {
                    std::list<Creature*> found;
                    beauty->GetCreatureListWithEntryInGrid(found, entry, SearchYards);
                    for (Creature* pup : found)
                        if (pup->IsAlive())
                            pups.push_back(PupNow{ pup->GetGUID().GetRawValue(), pup->IsInCombat() });
                }
                return pups;"""))

    def test_a_roar_is_told_of_as_it_has_gone_off(self):
        """The cast's hook runs once its hits are done, and the roar is instant: its fears are on, or were resisted. The
        line is there also if they all were."""
        cast = words(method_body(class_body("BrcSpells"), "OnSpellCast"))
        self.assertIn(words("""
            if (spellInfo->Id == Id::TerrifyingRoar)
            {
                std::vector<RoarMember> members;
                caster->GetMap()->DoForAllPlayers([&](Player* player) {
                    members.push_back(RoarMember{ RoleOf(player), player->IsAlive(),
                                                  player->HasAura(Id::TerrifyingRoar) });
                });
                Write(run->Roared(members, Now()));
            }"""), cast)
        self.assertEqual(OBSERVER.count("run->Roared("), 1)

    def test_an_engage_a_puppy_s_joining_and_trash_s_are_told_apart(self):
        """The core calls the hook after her script has called the puppies, so those already fight as she is read. The
        whole hook: a return for summoned creatures anywhere before would lose each puppy that joins later."""
        self.assertEqual(words("""
    void OnUnitEnterCombat(Unit* unit, Unit*) override
    {
            if (!unit || unit->IsPlayer() || !Brc(unit->FindMap()))
                return;
            std::lock_guard<std::recursive_mutex> guard(observer);
            Run* run = RunOf(unit->FindMap());
            if (!run)
                return;
            InstanceScript* script = ScriptOf(unit->GetMap());
            if (std::optional<Boss> const boss = BossOf(script, unit))
            {
                run->BossFights(*boss, Now());
                if (*boss == Boss::Beauty)
                    run->PupsAtEngage(PupsOf(unit), Now());
            }
            else if (IsPup(unit->GetEntry()))
                run->PupFights(unit->GetGUID().GetRawValue());
            else if (Creature* mob = TrashOf(script, unit))
                run->TrashFights(mob->GetGUID().GetRawValue(), mob->GetSpawnId(), mob->GetEntry(), Now());
    }"""), words(method_body(class_body("BrcUnits"), "OnUnitEnterCombat").replace(" /*victim*/", "")))

    def test_a_puppy_s_death_and_a_member_s_hit_on_runty_are_told(self):
        units = class_body("BrcUnits")
        self.assertIn("\n            if (IsPup(unit->GetEntry()))\n                run->PupDied(Now());\n",
                      method_body(units, "OnUnitDeath"))
        # beside the chain's, so a pet's hit is its owner's and nobody else's counts; nothing returns before
        self.assertIn(words("""
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
            if (!damage || !victim || !Brc(victim->FindMap()))
                return;
            std::lock_guard<std::recursive_mutex> guard(observer);
            Run* run = RunOf(victim->FindMap());
            if (!run)
                return;
            if (!victim->IsPlayer())
            {
            Player* player = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr;
            if (!player)
                return;
            if (victim->GetEntry() == Id::Chain)"""), words(method_body(units, "OnDamage")))
        self.assertIn(words("""
            else if (victim->GetEntry() == Id::Runty)
                run->RuntyHit();
            else if (Creature* mob = TrashOf(ScriptOf(victim->GetMap()), victim))"""),
                      words(method_body(units, "OnDamage")))
        for call in ("PupsAtEngage(", "PupFights(", "PupDied(", "RuntyHit("):
            with self.subTest(call=call):
                self.assertEqual(OBSERVER.count("run->" + call), 1)

    def test_an_empty_beam_s_line_reaches_the_log(self):
        """The Lib gives the lines back at a zealot's own stack and at her end; one that isn't written is lost."""
        apply = words(method_body(class_body("BrcUnits"), "OnAuraApply"))
        self.assertIn(words("""
            Player* member = unit->ToPlayer();
            bool const atPost = member && aura->GetId() == Id::Evolution && HoldsPost(member);
            Write(run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), amounts, Now(),
                                   aura->GetSpellInfo()->StackAmount, atPost, SpotOf(unit)));"""), apply)
        self.assertEqual(OBSERVER.count("->AuraApplied("), 1)
        self.assertIn("\n    Write(run->Tick(states, razArea, stallBesideRaz, now));\n",
                      function_body(OBSERVER, "void Tick"))
        self.assertEqual(OBSERVER.count("run->Tick("), 1)

    def test_every_death_in_the_instance_is_handed_on(self):
        """A zealot's too: its empty beam ends as `died`."""
        death = method_body(class_body("BrcUnits"), "OnUnitDeath")
        self.assertRegex(death, r"\n            run->Died\(WhoOf\(unit\), Now\(\)\);\n        \}\n    \}\s*$")
        self.assertRegex(words(death), r"\{ if \(!unit \|\| !Brc\(unit->FindMap\(\)\)\) return; "
                                       r"std::lock_guard<std::recursive_mutex> guard\(observer\); "
                                       r"if \(Run\* run = RunOf\(unit->FindMap\(\)\)\) \{ ")
        self.assertEqual(death.count("return;"), 1)

    def test_an_empty_beam_is_told_past_the_judge_s_own_15_s(self):
        [told] = re.findall(r"uint64_t UnbeamedMs = (\d+);", (LIB / "DojoBrc.h").read_text(encoding="utf-8"))
        self.assertEqual(int(told), brc.UNBEAMED_S * 1000)

    def test_only_a_stage_touches_the_instance(self):
        """The condition on carrying the diagnosis in round 3's build: a party from the entrance meets no change. The
        observer reads; only the stage writes to the instance, and only once a run has one."""
        body = function_body(OBSERVER, "void KeepStage")
        self.assertRegex(body, r"^void KeepStage\([^)]*\)\s*\{\s*if \(!run\.StageOf\(\)\)\s*return;")
        outside = OBSERVER.replace(OBSERVER[OBSERVER.index("\nvoid KeepStage("):
                                            OBSERVER.index("\n}\n", OBSERVER.index("\nvoid KeepStage("))], "")
        for write in ("SetBossState(", "SetData(", "DespawnOrUnsummon(", "NearTeleportTo(", "KillSelf(", "SetHealth("):
            with self.subTest(write=write):
                self.assertNotIn(write, outside)

    def test_the_lib_decides_what_the_observer_sees(self):
        """CI never compiles the observer, so it only collects: each rule is the Lib's, where a test runs it."""
        for signature, rule in (("PullNow PullOf", "ReadBoss("), ("std::pair<On, uint32_t> TargetOf", "ReadTarget("),
                                ("bool HoldsPost", "ReadPost("), ("std::pair<CutBy, uint32> CutOf", "ReadCut(")):
            with self.subTest(signature=signature):
                body = function_body(OBSERVER, signature)
                self.assertIn(rule, body)
                self.assertNotIn("AtPost(", body)
                self.assertNotRegex(body, r"\b(?:On|CutBy)::")
        self.assertRegex(function_body(OBSERVER, "PullNow PullOf"), r"GetBossState\(uint32\(which\)\)\s*==\s*DONE")

    def test_a_paid_kill_is_counted_before_the_dead_are_left_out(self):
        """Rule D: a dead member gets no XP, so its own hook call returns early; a living one's gives the kill."""
        body = method_body(class_body("BrcXp"), "OnPlayerGiveXP")
        self.assertLess(body.index("PaidKill("), body.index("XpGained("))

    def test_a_member_on_its_way_out_is_not_counted_as_paid(self):
        """The core pays nobody who isn't in the world (Player::IsAtGroupRewardDistance), alive or not."""
        body = method_body(class_body("BrcXp"), "OnPlayerGiveXP")
        self.assertRegex(body, r"if \(member->IsInWorld\(\) && member->IsAlive\(\)\)\s+alive\.insert\(")

    def test_a_kill_s_rate_reaches_the_run_for_the_share_of_five(self):
        """G10's gained5: the core shows a kill's rate in its own hook, just before that kill's XP."""
        xp = class_body("BrcXp")
        self.assertIn("PLAYERHOOK_ON_REWARD_KILL_REWARDER", xp)
        body = method_body(xp, "OnPlayerRewardKillRewarder")
        self.assertRegex(body, r"float& rate\) override")
        self.assertIn("run->KillRate(player->GetGUID().GetRawValue(), rate);", body)  # the core's own, nothing else

    def test_the_stimulus_writes_its_line_beside_each_failure_of_what_it_tests(self):
        """Rule B: every way the wiped boss, the puppy or the restarted instance can let the test down goes through
        FailTested, and every ending asks the Lib whether the failing line is due."""
        self.assertIn("Fail(why, true);", method_body(STIMULUS, "FailTested"))
        fail = re.search(r"^    void Fail\(std::string_view why, bool tested = false\)$.*?^    \}$", STIMULUS,
                         re.M | re.S)
        self.assertIsNotNone(fail, "no Fail that knows a tested failure")
        self.assertIn("bool const begun = S::TestBegun(start.kind, wiped, watch.Pulls());", fail[0])
        self.assertIn("if (S::EndingWritesLine(start.kind, tested && begun, !watch.BeautyOut(), locked, why)) "
                      "Line(puppy ? Dojo::Brc::FormatPuppyStim(watch.BeautyOut(), watch.Pulls()) "
                      ": Dojo::Brc::FormatWipeStim(restart, false, false, forcedPulls));", words(fail[0]))
        self.assertLess(fail[0].index("Line("), fail[0].index('Phase("cleanup")'))
        for step in ("Staged", "Pull", "Return", "PullPuppy", "PuppyHome"):
            with self.subTest(step=step):
                self.assertNotRegex(method_body(STIMULUS, step), r"(?<!Tested)\bFail\(")

    def test_every_ending_looks_for_beauty_before_it_decides_on_the_line(self):
        """C8 fails on Beauty in, so a timeout, an abort or a death must not end as no data once she was seen."""
        fail = re.search(r"^    void Fail\(std::string_view why.*?^    \}$", STIMULUS, re.M | re.S)[0]
        self.assertIn("LookForBeauty();", fail)
        self.assertLess(fail.index("LookForBeauty();"), fail.index("S::EndingWritesLine("))
        look = method_body(STIMULUS, "LookForBeauty")
        # before the first pull she tests nothing
        self.assertRegex(look, r"start\.kind != S::Kind::Puppy \|\| pull == 0")
        self.assertIn("!player->IsInWorld()", look)  # an abort or a timeout may come while he is on his way
        self.assertIn("map->GetId() == L::MapId && map->GetInstanceId() == instance", look)
        self.assertIn("watch.SawBeauty(BeautyIn(map));", look)
        self.assertIn("bool BeautyIn(Map* map) { Creature* beauty = BossCreature(map, Boss::Beauty); "
                      "return beauty && (beauty->IsInCombat() || Engaged(beauty, map, Boss::Beauty)); }",
                      words(STIMULUS))
        # nothing ends S4 but Fail and the line at the end of the watch
        for step in ("Spot", "Quiet", "PullPuppy", "PuppyHome"):
            with self.subTest(step=step):
                self.assertNotIn('Phase("cleanup")', method_body(STIMULUS, step))
        watch = method_body(STIMULUS, "PuppyWatch")
        self.assertLess(watch.index("FormatPuppyStim("), watch.index('Phase("cleanup")'))
        self.assertEqual(STIMULUS.count("failure = std::string(why);"), 1)

    def test_the_watch_after_the_second_pull_needs_a_living_fixture(self):
        """Beauty has nobody to join against once he is dead, so a watch over his corpse read as C8 passed."""
        watch = words(method_body(STIMULUS, "PuppyWatch"))
        self.assertIn("{ watch.SawBeauty(BeautyIn(map)); if (!player->IsAlive()) { "
                      "Dojo::Dungeon::FixtureDeath const death = Death(); "
                      "if (death.by == S::BeautyEntry) watch.SawBeauty(true); "
                      "Fail(Dojo::Dungeon::FixtureDied(death)); return; } "
                      "player->SetFullHealth(); if (phaseMs < WatchMs) return; Line(", watch)

    def test_obsidius_read_as_locked_is_kept_for_every_later_ending(self):
        """G8 fails on that reading, so a stranger's kill or a timeout in the pull after it must not end as no data."""
        staged = words(method_body(STIMULUS, "Staged"))
        self.assertIn("attackable = obsidius->IsAlive() && player->IsValidAttackTarget(obsidius); "
                      'facts["attackable" + when] = attackable; '
                      "locked = S::TestBegun(start.kind, wiped, pull) && !attackable; "
                      'Phase("pull");', staged)
        # a reading of the stimulus before must not fail this one
        start = STIMULUS[STIMULUS.index("    std::string Start(std::string const& args)"):]
        self.assertRegex(start[:start.index('Phase("login");')], r"cleanup = [\w =]*\blocked = [\w =]*false;")
        self.assertEqual(len(re.findall(r"\blocked = ", STIMULUS)), 4)  # its default, Start, Staged and Stage

    def test_wardens_back_after_a_restart_fail_it_without_a_staging_spot_too(self):
        stage = words(method_body(STIMULUS, "Stage"))
        self.assertIn("if (!chosen) { uint32 const wardens = LivingWardens(obsidius); "
                      'facts["wardens_alive"] = wardens; '
                      "locked = S::NoSpotReadsLocked(start.kind, wardens, obsidius->IsAlive()); "
                      'Fail("no_stage_spot"); return; }', stage)
        self.assertLess(stage.index("LoadWardens(map);"), stage.index("LivingWardens("))
        self.assertNotIn("IsImmuneToPC", stage)  # in the tick that loads him he always reads as immune

    def test_obsidius_is_read_only_once_his_own_second_is_over(self):
        """Time alone let a stalled world read him before he had freed himself, which fails G8 for the build."""
        staged = words(method_body(STIMULUS, "Staged"))
        self.assertIn("if (FixtureLost(player, map)) return; if (!stagedWait.Over(phaseMs)) return; ", staged)
        self.assertLess(staged.index("stagedWait.Over("), staged.index("BossCreature("))
        self.assertIn("void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; "
                      "stagedWait = {}; }", words(STIMULUS))  # S1 stands there twice
        self.assertEqual(STIMULUS.count("stagedWait"), 3)
        # the numbers the native tests pin, and no second set of them here
        self.assertNotRegex(STIMULUS, r"constexpr uint32 (SettleMs|AppearMs)\b")
        self.assertIn("bool const settled = back && alive && phaseMs >= backMs + S::AppearMs;",
                      words(method_body(STIMULUS, "Return")))
        self.assertIn("phaseMs < S::AppearMs", method_body(STIMULUS, "PuppyHome"))

    def test_the_wait_s_second_is_the_one_obsidius_takes(self):
        script = (REPO / "modules/mod-leeroy/src/Dungeons/BlackrockCaverns/Obsidius.cpp").read_text(encoding="utf-8")
        appear = script[script.index("void OnAppear() override"):script.index("void FreeIfUnlocked()")]
        self.assertRegex(appear, r"ai->FreeIfUnlocked\(\);\s+\}, 1s\);")
        self.assertIn("inline constexpr uint32_t ObsidiusFreesMs = 1000;",
                      (LIB / "DojoBrcStim.h").read_text(encoding="utf-8"))

    def test_a_dead_fixture_is_read_by_its_killer_before_the_boss_is_asked(self):
        """A dead fixture gets no answer from a boss or a puppy, which wrote a failing line for a fault of the setup."""
        for step in ("Staged", "Pull", "Quiet", "PullPuppy"):
            with self.subTest(step=step):
                first = method_body(STIMULUS, step).split("{\n", 1)[1]
                self.assertTrue(first.startswith("        if (FixtureLost(player, map))\n            return;\n"))
        lost = re.search(r"^    bool FixtureLost\(.*?^    \}$", STIMULUS, re.M | re.S)
        self.assertIsNotNone(lost, "no FixtureLost")
        alive, dead = lost[0].split("            return false;\n        }\n")
        self.assertIn("if (player->IsAlive())", alive)
        self.assertIn("player->SetFullHealth();", alive)  # it raises nobody, so only the living are healed
        self.assertIn("LookForBeauty();", dead)
        self.assertIn("bool const tested = S::TestBegun(start.kind, wiped, pull);", dead)
        self.assertIn("S::ReadDeath(start.kind, tested, open, !watch.BeautyOut(), death)", dead)
        self.assertLess(dead.index("LookForBeauty();"), dead.index("S::ReadDeath("))
        # Obsidius is read at the death in every phase, and this round's reading is no longer overwritten
        self.assertIn('open = S::AttackableAtDeath(state != "staged", attackable, now);', dead)
        self.assertRegex(dead, r"now = !obsidius \|\| \(obsidius->IsAlive\(\) && !obsidius->IsImmuneToPC\(\)\);")
        self.assertNotRegex(dead, r"\battackable = ")
        self.assertRegex(dead, r"case S::DeathReads::Nothing:\s+Fail\(Dojo::Dungeon::FixtureDied\(death\)\);")
        self.assertRegex(dead, r"case S::DeathReads::Fought:\s+if \(!tested\) \{ Wiped\(\); break; \}")
        # each case ends in its own phase: a second line of both 0, or a pull counted at each tick, would stay
        self.assertIn('Line(Dojo::Brc::FormatWipeStim(restart, state == "staged" || attackable, true, forcedPulls)); '
                      'Phase("cleanup"); break; case S::DeathReads::Locked: '
                      'Line(Dojo::Brc::FormatWipeStim(restart, false, false, forcedPulls)); Phase("cleanup"); break;',
                      words(dead))
        # Beauty may have left since her kill, so the kill itself says that she was in; Fail then writes the line
        self.assertRegex(dead, r"case S::DeathReads::BeautyCame:\s+watch\.SawBeauty\(true\);\s+"
                               r"Fail\(Dojo::Dungeon::FixtureDied\(death\)\);\s+break;")
        self.assertIn('case S::DeathReads::Answered: watch.Pulled(true); '
                      'facts["pull" + std::to_string(watch.Pulls()) + "_answered"] = true; '
                      'Phase(watch.Pulls() == 1 ? "puppy_home" : "puppy_watch"); break;', words(dead))
        self.assertIn("{ wiped = true; gone = back = false; ", words(method_body(STIMULUS, "Wiped")))
        for step in ("Engage", "Kill"):  # S3
            with self.subTest(step=step):
                body = words(method_body(STIMULUS, step))
                died = "if (!player->IsAlive()) { Fail(Dojo::Dungeon::FixtureDied(Death())); return; }"
                self.assertIn(died, body)
                self.assertLess(body.index(died), body.index("player->SetFullHealth();"))

    def test_the_fixture_is_watched_from_the_login_to_the_end_and_anew_after_a_wipe(self):
        for step in ("Login", "Raise"):
            with self.subTest(step=step):
                self.assertIn("Dojo::WatchFixture(player->GetGUID());", method_body(STIMULUS, step))
        for step in ("Cleanup", "PrepDone"):
            with self.subTest(step=step):
                self.assertIn("Dojo::WatchFixture(ObjectGuid::Empty);", method_body(STIMULUS, step))

    def test_the_wipe_line_counts_the_forced_pulls(self):
        self.assertRegex(method_body(STIMULUS, "Pull"), r"\+\+forcedPulls")
        self.assertIn("FormatWipeStim(start.kind == S::Kind::Restart, attackable, engaged, forcedPulls)", STIMULUS)


class BrcFollowWiringTest(unittest.TestCase):
    """The follower check's command (DojoBrcFollow.cpp): one member set down above the landing, once, then watched."""

    def source(self) -> str:
        return re.sub(r"//[^\n]*", "", (RUNTIME / "DojoBrcFollow.cpp").read_text(encoding="utf-8"))

    def test_it_is_registered(self):
        self.assertIn("AddSC_dojo_brc_follow();", (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8"))

    def test_it_moves_the_member_once_and_the_lib_judges_the_walk(self):
        source = self.source()
        self.assertEqual(len(re.findall(r"\b(?:NearTeleportTo|TeleportTo)\(", source)), 1)
        placing = re.search(r"if \(!placed\)\s*\{(.*?)\n        \}", source, re.S)
        self.assertRegex(placing[1], r"leader->GetPositionX\(\) >= pastX\)\s*return;\s*"
                                     r"mover->NearTeleportTo\([^;]*;\s*placed = true;")
        self.assertIn("watch.See(", source)
        self.assertIn("FormatFollow(", source)

    def test_the_clock_starts_once_the_member_stands_there(self):
        """A bot answers a near teleport on its own next update. Read before that, its jump to the spot would pass for a
        teleport of its own."""
        source = self.source()
        self.assertRegex(source, r"IsBeingTeleported\(\)")
        self.assertLess(source.index("SetDownYards"), source.index("watch.See("))

    def test_it_ends_with_its_party_before_anyone_is_moved(self):
        """Review I1 on #772: left armed, it would move a member of the next try's party."""
        source = self.source()
        self.assertRegex(source, r"if \(!walking && !party\.See\(Parties\(\)\)\)\s*"
                                 r"\{\s*End\(\"party_gone\"\);\s*return;\s*\}")
        self.assertLess(source.index("party.See("), source.index("NearTeleportTo("))
        self.assertIn('End("tank_not_past")', source)  # the time limit stays
        self.assertNotRegex(source, r"\buint32 instance\b")  # the Lib's pin is the only one

    def test_only_a_playerbot_is_offered_to_the_lib(self):
        self.assertRegex(self.source(), r"GET_PLAYERBOT_AI\(player\) != nullptr")

    def test_the_runner_can_stop_it(self):
        source = self.source()
        self.assertIn('{ "stop", Stop, SEC_CONSOLE, Console::Yes }', source)
        body = source[source.index("static bool Stop("):]
        self.assertRegex(body[:body.index("return true;")], r"if \(follow\.active\)\s*follow\.End\(\"stopped\"\);")


if __name__ == "__main__":
    unittest.main()
