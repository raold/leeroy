cmake_minimum_required(VERSION 3.16)
project(playerbots_patch_tests CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(PLAYERBOTS_SOURCE "" CACHE PATH "mod-playerbots checkout after applying the patch series")
if(NOT EXISTS "${PLAYERBOTS_SOURCE}/src/Ai/Raid/ICC/ICCTriggers.cpp")
    message(FATAL_ERROR "Set PLAYERBOTS_SOURCE to the patched module checkout")
endif()

# Compile the real functions with fake game boundaries, never a copied policy.
function(extract_method source signature output)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${source}")
    file(READ "${source}" text)
    string(FIND "${text}" "${signature}" begin)
    if(begin LESS 0)
        message(FATAL_ERROR "Missing production method: ${signature}")
    endif()
    string(SUBSTRING "${text}" ${begin} -1 tail)
    string(FIND "${tail}" "\n}" end)
    if(end LESS 0)
        message(FATAL_ERROR "Unterminated production method: ${signature}")
    endif()
    math(EXPR size "${end}+2")
    string(SUBSTRING "${tail}" 0 ${size} method)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/${output}.inc" "${method}\n")
endfunction()
set(icc "${PLAYERBOTS_SOURCE}/src/Ai/Raid/ICC")
extract_method("${icc}/ICCTriggers.cpp" "bool IccGunshipRocketPackSetupTrigger::IsActive()" Trigger)
extract_method("${icc}/Action/ICCActions_GSB.cpp" "bool IccGunshipRocketPackSetupAction::Execute(" Execute)
extract_method("${icc}/Action/ICCActions_GSB.cpp" "Item* IccGunshipRocketPackSetupAction::FindRocketPack() const" Find)
extract_method("${icc}/Action/ICCActions_GSB.cpp" "bool IccGunshipRocketPackSetupAction::EquipRocketPack()" Equip)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp" "bool AvoidAoeAction::AvoidFilteredHazard()"
    AvoidFilteredHazard)
# Patch 0090: the level-up upkeep stops at 80, and a lowered level is no level-up.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/AutoMaintenanceOnLevelupAction.cpp"
    "bool AutoMaintenanceOnLevelupAction::Execute(" LevelUpExecute)
# Patch 0070: GO_GRIND/GO_CAMP end at a time or death limit, not only on arrival.
set(rpg "${PLAYERBOTS_SOURCE}/src/Ai/World/Rpg")
extract_method("${rpg}/NewRpgInfo.h" "struct NewRpgInfo" RpgInfo)
foreach(method NoteLife ChangeToGoGrind ChangeToGoCamp ChangeToWanderNpc ChangeToWanderRandom ChangeToIdle)
    extract_method("${rpg}/NewRpgInfo.cpp" "void NewRpgInfo::${method}(" Rpg${method})
endforeach()
extract_method("${rpg}/NewRpgInfo.cpp" "NewRpgStatus NewRpgInfo::GetStatus()" RpgGetStatus)
extract_method("${rpg}/Action/NewRpgAction.h" "class NewRpgStatusUpdateAction : public NewRpgBaseAction"
    RpgStatusUpdateAction)
extract_method("${rpg}/Action/NewRpgAction.cpp" "bool NewRpgStatusUpdateAction::Execute(" RpgStatusUpdateExecute)
# The death limit counts only deaths PlayerbotAI::UpdateAI notes, before UpdateAIReaction can return.
extract_method("${PLAYERBOTS_SOURCE}/src/Bot/PlayerbotAI.cpp" "void PlayerbotAI::UpdateAI(" RpgUpdateAI)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/RpgUpdateAI.inc" update_ai)
string(FIND "${update_ai}" "rpgInfo.NoteLife(bot->IsAlive());" note_life)
string(FIND "${update_ai}" "if (UpdateAIReaction(" reaction)
if(note_life LESS 0 OR reaction LESS 0 OR NOT note_life LESS reaction)
    message(FATAL_ERROR "PlayerbotAI::UpdateAI must call rpgInfo.NoteLife(bot->IsAlive()) before UpdateAIReaction")
endif()
# Patch 0071: only a fight with mobs pauses the travel stuck clock (#3032); a PvP loop still reaches the teleport.
foreach(method NoteCombat NoteCombatEnd SetMoveFarTo)
    extract_method("${rpg}/NewRpgInfo.cpp" "void NewRpgInfo::${method}(" Rpg${method})
endforeach()
extract_method("${rpg}/Action/NewRpgBaseAction.h" "class NewRpgBaseAction : public MovementAction" RpgBaseAction)
extract_method("${rpg}/Action/NewRpgBaseAction.cpp" "bool NewRpgBaseAction::MoveFarTo(" RpgMoveFarTo)
# UpdateAI's combat ticks and its combat exit edge go through those methods, never the old direct writes.
string(FIND "${update_ai}" "if (bot->IsInCombat())" combat_edge)
string(FIND "${update_ai}" "rpgInfo.NoteCombat(bot->GetCombatManager().HasPvPCombat());" note_combat)
string(FIND "${update_ai}" "if (inCombat)\n            rpgInfo.NoteCombatEnd();" note_combat_end)
string(FIND "${update_ai}" "rpgInfo.stuckTs" direct_stuck)
string(FIND "${update_ai}" "rpgInfo.nearestMoveFarDis" direct_progress)
if(combat_edge LESS 0 OR NOT combat_edge LESS note_combat OR NOT note_combat LESS note_combat_end
   OR NOT note_combat_end LESS reaction OR NOT direct_stuck EQUAL -1 OR NOT direct_progress EQUAL -1)
    message(FATAL_ERROR "PlayerbotAI::UpdateAI must pause the RPG stuck clock through rpgInfo.NoteCombat and NoteCombatEnd")
endif()
# Patch 0088: a connected bot is never loaded a second time, in the world or not.
set(bot "${PLAYERBOTS_SOURCE}/src/Bot")
extract_method("${bot}/PlayerbotMgr.h" "struct PendingBotLogin" PendingBotLogin)
extract_method("${bot}/PlayerbotMgr.cpp" "void PlayerbotHolder::AddPlayerBot(" AddPlayerBot)
# Patch 0089: equipment follows the server's level cap; ammo, potions, food and trade goods stay at 80.
set(items "${PLAYERBOTS_SOURCE}/src/Mgr/Item/RandomItemMgr.cpp")
extract_method("${items}" "RandomItemList const& RandomItemMgr::GetEquipmentNew(" EquipGetEquipmentNew)
foreach(method GetAmmo GetRandomPotion GetRandomFood GetRandomTrade NormalizeLevel)
    extract_method("${items}" "uint32 RandomItemMgr::${method}(" Equip${method})
endforeach()
extract_method("${items}" "void RandomItemMgr::BuildCacheEquipNew()" EquipBuildCacheEquipNew)
# Patch 0091: a bot's charter signature goes past the packet scripts first; no other packet of its does.
extract_method("${bot}/PlayerbotMgr.cpp" "void PlayerbotHolder::HandleBotPackets(" BotHandlePackets)
# Patch 0102: a bot answers a ready check with the state byte alone, as the client does.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/ReadyCheckAction.cpp" "static void SendReadyConfirm("
    SendReadyConfirm)
add_executable(rocket_pack_test RocketPack.cpp)
target_include_directories(rocket_pack_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(hazard_exit_tick_test HazardExitTick.cpp)
target_include_directories(hazard_exit_tick_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(level_up_upkeep_test LevelUpUpkeep.cpp)
target_include_directories(level_up_upkeep_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(rpg_travel_give_up_test RpgTravelGiveUp.cpp)
target_include_directories(rpg_travel_give_up_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(rpg_pvp_stuck_test RpgPvpStuck.cpp)
target_include_directories(rpg_pvp_stuck_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(add_bot_connected_test AddBotConnected.cpp)
target_include_directories(add_bot_connected_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(equipment_level_cap_test EquipmentLevelCap.cpp)
target_include_directories(equipment_level_cap_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
set_target_properties(equipment_level_cap_test PROPERTIES CXX_STANDARD 20)  # unordered_set::contains
add_executable(bot_petition_sign_test BotPetitionSign.cpp)
target_include_directories(bot_petition_sign_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(ready_check_answer_test ReadyCheckAnswer.cpp)
target_include_directories(ready_check_answer_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0092: Blackrock Caverns' bot rules live in their own header.
add_executable(brc_rules_test BrcRules.cpp)
target_include_directories(brc_rules_test PRIVATE "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
# Patch 0098: the healer guard's memory, healer by healer.
add_executable(brc_healer_guard_test BrcHealerGuard.cpp)
target_include_directories(brc_healer_guard_test PRIVATE "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
# ... and the position multiplier holds stock moves on what its triggers say.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC/BRCMultipliers.cpp"
    "float BrcPositionMultiplier::GetValue(Action* action)" BrcPositionMultiplier)
# Patch 0098: the chain multiplier also holds the tank's target pick, and the burst waits for a chain.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC/BRCMultipliers.cpp"
    "float BrcChainsOfWoeMultiplier::GetValue(Action* action)" BrcChainsOfWoeMultiplier)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC/BRCMultipliers.cpp"
    "float BrcBurstMultiplier::GetValue(Action* action)" BrcBurstMultiplier)
add_executable(brc_position_multiplier_test BrcPositionMultiplier.cpp)
target_include_directories(brc_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
# ... and every playerbots action its Rom'ogg rules name exists in the applied module.
add_executable(brc_action_names_test BrcActionNames.cpp)
target_include_directories(brc_action_names_test PRIVATE "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
target_compile_definitions(brc_action_names_test PRIVATE PLAYERBOTS_SOURCE_DIR="${PLAYERBOTS_SOURCE}")
# ... and the wiring around those rules, with fake game boundaries: who turns to a chain, who shoots it, when the burst
# waits, which cast the chain's spell listener stops, both triggers and both actions.
set(brc "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
extract_method("${brc}/BRCTriggers.cpp" "Creature* BrcEngagedBoss(Player* bot, uint32 entry)" BrcEngagedBoss)
extract_method("${brc}/BRCTriggers.cpp" "bool HealerHealing(Player* bot)" BrcHealerHealing)
extract_method("${brc}/BRCTriggers.cpp" "Unit* BrcChainToKill(Player* bot)" BrcChainToKill)
extract_method("${brc}/BRCTriggers.cpp" "Unit* BrcChainToShoot(Player* bot)" BrcChainToShoot)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcHoldsBurst(Player* bot)" BrcHoldsBurst)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcStopsCastForChain(Player* bot)" BrcStopsCastForChain)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcChainsOfWoeTrigger::IsActive()" BrcChainsOfWoeTrigger)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcChainRangedTrigger::IsActive()" BrcChainRangedTrigger)
extract_method("${brc}/BRCActions.cpp" "bool BrcAttackChainsOfWoeAction::Execute(Event /*event*/)"
    BrcAttackChainsOfWoeExecute)
extract_method("${brc}/BRCActions.cpp" "bool BrcChainRangedAction::Execute(Event /*event*/)" BrcChainRangedExecute)
extract_method("${brc}/BRCScripts.cpp" "class BrcChainsOfWoeSpellListenerScript : public AllSpellScript"
    BrcChainsOfWoeListener)
# Patch 0104: the attack on a chain sends the bot's pets there, with playerbots' own pet order.
extract_method("${PLAYERBOTS_SOURCE}/src/Util/EncounterHelpers.cpp" "bool IsControllableMinion(Unit* unit)"
    BrcIsControllableMinion)
extract_method("${PLAYERBOTS_SOURCE}/src/Util/EncounterHelpers.cpp"
    "bool CommandPetAttack(Creature* pet, Unit* target)" BrcCommandPetAttack)
add_executable(brc_chain_wiring_test BrcChainWiring.cpp)
target_include_directories(brc_chain_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# ... and a damage dealer on a chain fires its held boosts there, between its hits.
extract_method("${brc}/BRCTriggers.cpp" "Unit* BrcChainToBurst(PlayerbotAI*" BrcChainToBurst)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcChainBurstTrigger::IsActive()" BrcChainBurstTrigger)
extract_method("${brc}/BRCActions.cpp" "bool BrcChainBurstAction::Execute(Event /*event*/)" BrcChainBurstExecute)
add_executable(brc_chain_burst_test BrcChainBurst.cpp)
target_include_directories(brc_chain_burst_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# Patch 0100: The Skullcracker's escape, searched once per bot per cast, and its priority over every other action.
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::Caster CasterOf(Creature* romogg)" BrcCasterOf)
extract_method("${brc}/BRCTriggers.cpp" "bool InLavaOrSlime(Player* bot, G3D::Vector3 const& point)" BrcInLavaOrSlime)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::EscapePath WayOnFloor(Player* bot, PathGenerator& path,"
    BrcWayOnFloor)
extract_method("${brc}/BRCTriggers.cpp"
    "BrcRules::EscapePath PathTo(Player* bot, PathGenerator& path, BrcRules::Point spot)" BrcPathTo)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::Escape SearchEscape(Player* bot, Creature* romogg, uint32 cast)"
    BrcSearchEscape)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcSkullcrackerComing(Player* bot)" BrcSkullcrackerComing)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcSkullcrackerDanger(Player* bot)" BrcSkullcrackerDanger)
extract_method("${brc}/BRCTriggers.cpp" "void BrcSkullcrackerCastStarts(Creature* romogg)" BrcSkullcrackerCastStarts)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcSkullcrackerEscapeNow(Player* bot, Creature* romogg)"
    BrcSkullcrackerEscapeNow)
extract_method("${brc}/BRCTriggers.cpp"
    "BrcRules::MovePlan BrcSkullcrackerEscape(Player* bot, Creature* romogg, Position& to)" BrcSkullcrackerEscape)
extract_method("${brc}/BRCActions.cpp" "bool BrcSkullcrackerRunAction::Execute(Event /*event*/)"
    BrcSkullcrackerRunExecute)
extract_method("${brc}/BRCScripts.cpp" "class BrcSkullcrackerSpellListenerScript : public AllSpellScript"
    BrcSkullcrackerSpellListener)
extract_method("${brc}/BRCScripts.cpp" "class BrcSkullcrackerRootListenerScript : public UnitScript"
    BrcSkullcrackerRootListener)
# Patch 0108: a free bot keeps running. The two checks that refuse a repeated order are playerbots' own.
extract_method("${brc}/BRCTriggers.cpp" "bool BrcHoldsCharge(Player*" BrcHoldsCharge)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcSkullcrackerRunAgain(Player*" BrcSkullcrackerRunAgain)
extract_method("${brc}/BRCTriggers.cpp" "void BrcSkullcrackerRunOrdered(Player*" BrcSkullcrackerRunOrdered)
extract_method("${brc}/BRCTriggers.cpp" "bool FreeInBlast(Player*" BrcFreeInBlast)
extract_method("${brc}/BRCTriggers.cpp" "bool CountsAtBlow(AuraEffect const*" BrcCountsAtBlow)
extract_method("${brc}/BRCTriggers.cpp" "bool ImmuneToBlow(Player*" BrcImmuneToBlow)
extract_method("${brc}/BRCTriggers.cpp" "bool ImmuneToThisBlow(Player*" BrcImmuneToThisBlow)
extract_method("${brc}/BRCTriggers.cpp" "std::optional<CurrentSpellTypes> CastOf(Player*" BrcCastOf)
extract_method("${brc}/BRCTriggers.cpp" "void BrcSkullcrackerWake(Player*" BrcSkullcrackerWake)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp"
    "bool MovementAction::IsDuplicateMove(float x, float y, float z)" BrcIsDuplicateMove)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp"
    "bool MovementAction::IsWaitingForLastMove(MovementPriority priority)" BrcIsWaitingForLastMove)
add_executable(brc_escape_wiring_test BrcEscapeWiring.cpp)
target_include_directories(brc_escape_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
add_executable(brc_escape_priority_test BrcEscapePriority.cpp)
target_compile_definitions(brc_escape_priority_test PRIVATE PLAYERBOTS_SOURCE_DIR="${PLAYERBOTS_SOURCE}")
# Patch 0105: Corla's beam posts held in turns, the pure ledger on a simulated fight and the wiring around it.
# Patch 0115: what a member uses against The Skullcracker when it cannot get out of its reach.
add_executable(brc_defenses_test BrcDefenses.cpp)
target_include_directories(brc_defenses_test PRIVATE "${brc}")
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::Defense DefenseOf(SpellInfo const*" BrcDefenseOf)
extract_method("${brc}/BRCTriggers.cpp" "std::vector<BrcRules::Defense> ReadyDefenses(Player*" BrcReadyDefenses)
extract_method("${brc}/BRCTriggers.cpp" "bool GameAllows(Player*" BrcGameAllows)
extract_method("${brc}/BRCTriggers.cpp" "struct BlowScene" BrcBlowScene)
extract_method("${brc}/BRCTriggers.cpp" "BlowScene WhoIsHit(Player*" BrcWhoIsHit)
extract_method("${brc}/BRCTriggers.cpp" "bool LeapsOut(Player*" BrcLeapsOut)
extract_method("${brc}/BRCTriggers.cpp" "bool OnlyReplaces(SpellInfo const*" BrcOnlyReplaces)
extract_method("${brc}/BRCTriggers.cpp" "bool DoesItsWork(BrcRules::Defense const&" BrcDoesItsWork)
extract_method("${brc}/BRCTriggers.cpp" "bool DeflectsAtBlow(Player*" BrcDeflectsAtBlow)
extract_method("${brc}/BRCTriggers.cpp" "bool ActsNow(Player*" BrcActsNow)
extract_method("${brc}/BRCTriggers.cpp" "BrcDefensePlan BrcPlanDefense(Player*" BrcPlanDefense)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcDeflectsBlow(Player*" BrcDeflectsBlow)
extract_method("${brc}/BRCTriggers.cpp" "void BrcDefenseUsed(Player*" BrcDefenseUsed)
extract_method("${brc}/BRCTriggers.cpp" "void BrcCutCastsForDefense(Creature*" BrcCutCastsForDefense)
extract_method("${brc}/BRCTriggers.cpp" "void BrcBlowComes(Creature*" BrcBlowComes)
extract_method("${brc}/BRCTriggers.cpp" "void BrcBlowLanded(Creature*" BrcBlowLanded)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcSkullcrackerDefenseTrigger::IsActive()" BrcDefenseTrigger)
extract_method("${brc}/BRCActions.cpp" "bool BrcSkullcrackerDefenseAction::Execute(Event /*event*/)" BrcDefenseExecute)
extract_method("${brc}/BRCScripts.cpp" "class BrcSkullcrackerDefenseListenerScript : public AllSpellScript"
    BrcDefenseListener)
# How long a bot stood after its root dropped.
extract_method("${brc}/BRCTriggers.cpp" "void BrcRootEnded(Player*" BrcRootEnded)
extract_method("${brc}/BRCTriggers.cpp" "void BrcWatchFirstStep(Player*" BrcWatchFirstStep)
extract_method("${brc}/BRCTriggers.cpp" "void BrcLogFirstSteps(Creature*" BrcLogFirstSteps)
extract_method("${brc}/BRCTriggers.cpp" "void BrcChainDied(Unit*" BrcChainDied)
extract_method("${brc}/BRCScripts.cpp" "class BrcFirstStepListenerScript : public UnitScript" BrcFirstStepListener)
add_executable(brc_defense_wiring_test BrcDefenseWiring.cpp)
target_include_directories(brc_defense_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")

# Patch 0116: the healer hits Rom'ogg's chain while nobody attacks the group. The chain and the healer's guard are
# patch 0098's, extracted above.
add_executable(brc_chain_healer_test BrcChainHealer.cpp)
target_include_directories(brc_chain_healer_test PRIVATE "${brc}")
set(brc_chain_healer "${brc}/BRCChainHealer.cpp")
extract_method("${brc_chain_healer}" "struct ChainHealerView" BrcChainHealerView)
extract_method("${brc_chain_healer}" "ChainHealerView ViewOf(Player*" BrcChainHealerViewOf)
extract_method("${brc_chain_healer}" "bool BrcChainHealerTrigger::IsActive()" BrcChainHealerTrigger)
extract_method("${brc_chain_healer}" "bool BrcChainHealerAction::Execute(Event /*event*/)" BrcChainHealerExecute)
extract_method("${brc_chain_healer}" "void CutChainHealers(Player*" BrcCutChainHealers)
extract_method("${brc_chain_healer}" "void ChainHealerCast(Player*" BrcChainHealerCast)
extract_method("${brc_chain_healer}" "void LogChainHealers(Creature*" BrcLogChainHealers)
extract_method("${brc_chain_healer}" "class BrcChainHealerSpellListenerScript : public AllSpellScript"
    BrcChainHealerSpellListener)
extract_method("${brc_chain_healer}" "class BrcChainHealerDamageListenerScript : public UnitScript"
    BrcChainHealerDamageListener)
# The blow's spell by the source's own number: the test has its own to compare.
file(READ "${brc_chain_healer}" chain_healer_text)
string(REGEX MATCH "constexpr uint32 SKULLCRACKER_LANDS = [0-9]+" skullcracker_lands "${chain_healer_text}")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/BrcChainHealerBlow.inc" "${skullcracker_lands};\n")
add_executable(brc_chain_healer_wiring_test BrcChainHealerWiring.cpp)
target_include_directories(brc_chain_healer_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")

add_executable(brc_beam_turns_test BrcBeamTurns.cpp)
target_include_directories(brc_beam_turns_test PRIVATE "${brc}")
extract_method("${brc}/BRCTriggers.cpp" "bool FreeSpot(Player* bot, BrcRules::Point wanted, float z, Position& to)"
    BrcBeamFreeSpot)
extract_method("${brc}/BRCTriggers.cpp"
    "bool FirstFreeSpot(Player* bot, std::vector<BrcRules::Point> const& spots, float z, Position& to)"
    BrcBeamFirstFreeSpot)
extract_method("${brc}/BRCTriggers.cpp" "int StacksOf(Unit* unit, uint32 spellId)" BrcBeamStacksOf)
extract_method("${brc}/BRCTriggers.cpp" "std::vector<Beam> Beams(Creature* corla)" BrcBeamBeams)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::BeamLine LineOf(Beam const& beam)" BrcBeamLineOf)
extract_method("${brc}/BRCTriggers.cpp"
    "std::vector<BrcRules::BeamMember> PostMembers(Player* bot, Creature* corla)" BrcBeamPostMembers)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::BeamTurns& PostsNow(Player* bot, Creature* corla," BrcBeamPostsNow)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::MovePlan BeamEscape(Player* bot," BrcBeamEscape)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::MovePlan BeamLeavePlan(" BrcBeamLeavePlan)
foreach(method BeamMove HoldsBeamPost WaitsOutEvolution HoldsBeamCasts)
    extract_method("${brc}/BRCTriggers.cpp" "bool Brc${method}(Player* bot" Brc${method})
endforeach()
extract_method("${brc}/BRCTriggers.cpp" "void BrcCutBeamCasts(Unit* fed)" BrcCutBeamCasts)
extract_method("${brc}/BRCMultipliers.cpp" "float BrcBeamCastMultiplier::GetValue("
    BrcBeamCastMultiplier)
extract_method("${brc}/BRCScripts.cpp" "class BrcEvolutionSpellListenerScript : public AllSpellScript"
    BrcEvolutionListener)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcBeamWay(Player* bot, Position const& to, float& yards, char const*& why)"
    BrcBeamWay)
extract_method("${brc}/BRCTriggers.cpp" "void BrcBeamNoWay(Player* bot, Position const& to, char const* why)"
    BrcBeamNoWay)
extract_method("${brc}/BRCActions.cpp" "bool BrcCorlaBeamAction::Execute(Event /*event*/)" BrcCorlaBeamExecute)
add_executable(brc_beam_wiring_test BrcBeamWiring.cpp)
target_include_directories(brc_beam_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# Patch 0125: Karsh's tank lets his armour run out from 9 stacks on.
extract_method("${brc}/BRCTriggers.cpp" "Creature* KarshTankedBy(Player* bot)" BrcKarshTankedBy)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::MovePlan KarshTankPlan(Player* bot, Creature* karsh, Position& to)"
    BrcKarshTankPlan)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcHoldsKarsh(Player* bot)" BrcHoldsKarsh)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcKarshTankMove(Player* bot, Position& to)" BrcKarshTankMove)
add_executable(brc_karsh_wiring_test BrcKarshWiring.cpp)
target_include_directories(brc_karsh_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# Patch 0128: from a place that no straight line leaves, his tank takes the navmesh's way into the lava.
extract_method("${brc}/BRCTriggers.cpp"
    "Unit* IdleEnemyBy(Player* bot, std::vector<BrcRules::Place> const& way)" BrcIdleEnemyBy)
extract_method("${brc}/BRCTriggers.cpp"
    "BrcRules::KarshWay SearchKarshWay(Player* bot, std::vector<BrcRules::Point> const& spots, float z)"
    BrcSearchKarshWay)
extract_method("${brc}/BRCTriggers.cpp"
    "bool KarshWayRound(Player* bot, std::vector<BrcRules::Point> const& spots, float z, Position& to)"
    BrcKarshWayRound)
extract_method("${brc}/BRCTriggers.cpp" "std::optional<float> BrcKarshWayYards(Player* bot, Position const& to)"
    BrcKarshWayYards)
extract_method("${brc}/BRCTriggers.cpp" "void BrcKarshNoWay(" BrcKarshNoWay)
extract_method("${brc}/BRCTriggers.cpp" "void BrcKarshWayTaken(Player* bot, float yards)" BrcKarshWayTaken)
extract_method("${brc}/BRCActions.cpp" "bool BrcKarshTankAction::Execute(Event /*event*/)" BrcKarshTankExecute)
add_executable(brc_karsh_path_test BrcKarshPath.cpp)
target_include_directories(brc_karsh_path_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# Patch 0112: Corla's kneeling zealots are no target: the strategy's list, playerbots' own pick with it, and the step
# that takes a bot off one.
extract_method("${brc}/BRCStrategy.cpp" "void CataDungeonBrcStrategy::AppendTargetExclusions(" BrcTargetExclusions)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TargetValue.cpp"
    "GuidSet GatherStrategyTargetExclusions(PlayerbotAI* botAI, TargetValueExclusionType type)" BrcGatherExclusions)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TargetValue.cpp"
    "Unit* TargetValue::FindTarget(FindTargetStrategy* strategy, GuidSet const& exclusions)" BrcFindTarget)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcOnKneelingZealot(Player* bot, Unit* target)" BrcOnKneelingZealot)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcLeaveZealotTrigger::IsActive()" BrcLeaveZealotTrigger)
extract_method("${brc}/BRCActions.cpp" "bool BrcLeaveZealotAction::Execute(Event /*event*/)" BrcLeaveZealotExecute)
add_executable(brc_zealot_wiring_test BrcZealotWiring.cpp)
# Patch 0127: Karsh before his two Conflagrations: the rule, the strategy's list, and the whole pick of a melee bot and a
# caster with it, a person's marks and orders included.
extract_method("${brc}/BRCTriggers.cpp" "Creature* BrcEngagedBoss(Player* bot, uint32 entry)" BrcKarshEngagedBoss)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcOnLivingTank(Unit* mob)" BrcOnLivingTank)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcKarshFirst(Player* bot)" BrcKarshFirst)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcAskedFor(PlayerbotAI* botAI, Unit* mob)" BrcAskedFor)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/RtiTargetValue.cpp"
    "int32 RtiTargetValue::GetRtiIndex(std::string const rti)" BrcRtiIndex)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TargetValue.cpp"
    "bool FindTargetStrategy::IsHighPriority(Unit* attacker)" BrcHighPriority)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/DpsTargetValue.cpp" "Unit* DpsTargetValue::Calculate()" BrcDpsTarget)
extract_method("${brc}/BRCStrategy.cpp" "void CataDungeonBrcStrategy::SpareConflagrations(GuidSet& exclusions)"
    BrcSpareConflagrations)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/DpsTargetValue.cpp"
    "class GeneralFindTargetSmartStrategy : public FindTargetStrategy" BrcMeleePick)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/DpsTargetValue.cpp"
    "class CasterFindTargetSmartStrategy : public FindTargetStrategy" BrcCasterPick)
add_executable(brc_karsh_first_test BrcKarshFirst.cpp)
target_include_directories(brc_karsh_first_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
target_include_directories(brc_zealot_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0114: Beauty's spread, the choice of a spot without game objects and then its wiring.
add_executable(brc_beauty_spread_test BrcBeautySpread.cpp)
target_include_directories(brc_beauty_spread_test PRIVATE "${brc}")
extract_method("${brc}/BRCTriggers.cpp" "bool BrcBeautyCrowded(Player* bot)" BrcBeautyCrowded)
extract_method("${brc}/BRCTriggers.cpp" "BrcRules::SpreadScene BrcBeautyScene(" BrcBeautyScene)
extract_method("${brc}/BRCTriggers.cpp" "bool BrcFreeSpot(Player* bot, BrcRules::Point spot, Position& to)"
    BrcBeautyFreeSpot)
extract_method("${brc}/BRCActions.cpp" "bool BrcMovementAction::MoveToSpot(Position const& to)" BrcMoveToSpot)
extract_method("${brc}/BRCActions.cpp" "bool BrcBeautySpreadAction::Execute(Event /*event*/)" BrcBeautySpreadExecute)
add_executable(brc_beauty_wiring_test BrcBeautyWiring.cpp)
target_include_directories(brc_beauty_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${brc}")
# Patch 0094: Throne of the Tides' bot rules, the same way.
add_executable(tott_rules_test TottRules.cpp)
target_include_directories(tott_rules_test PRIVATE "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTMultipliers.cpp"
    "float TottPositionMultiplier::GetValue(Action* action)" TottPositionMultiplier)
add_executable(tott_position_multiplier_test TottPositionMultiplier.cpp)
target_include_directories(tott_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# ... the target and Absorb Magic multipliers, with the school a hit takes ...
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTMultipliers.cpp"
    "uint32 HitSchoolMask(Player* bot, SpellInfo const* spellInfo)" TottHitSchoolMask)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTMultipliers.cpp"
    "float TottForcedTargetMultiplier::GetValue(Action* action)" TottForcedTargetMultiplier)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTMultipliers.cpp"
    "float TottAbsorbMagicMultiplier::GetValue(Action* action)" TottAbsorbMagicMultiplier)
add_executable(tott_target_multipliers_test TottTargetMultipliers.cpp)
target_include_directories(tott_target_multipliers_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# ... and the elevator a bot left on the other floor takes.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp"
    "uint32 TottElevatorFor(Player* bot)" TottElevatorFor)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp"
    "Position TottElevatorAim(Player* bot, AreaTrigger const* at)" TottElevatorAim)
add_executable(tott_elevator_test TottElevator.cpp)
target_include_directories(tott_elevator_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# Patch 0119: ... and that it goes up before it rests, by the strategy's own hook into a rest under way.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp"
    "bool TottRestsAbove(Player*" TottRestsAbove)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp"
    "bool TottMayClimb(Player*" TottMayClimb)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTMultipliers.cpp"
    "float TottRestMultiplier::GetValue(" TottRestMultiplier)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTStrategy.cpp"
    "bool CataDungeonTottStrategy::EndsRest()" TottEndsRest)
add_executable(tott_rest_test TottRest.cpp)
target_include_directories(tott_rest_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# Patch 0120: a spot whose floor isn't there is refused, at every height the search looks at.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp"
    "const Movement::PointsArray MovementAction::SearchForBestPath(" NoFloorSearch)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp" "void MovementAction::SayNoFloor("
    NoFloorSay)
extract_method("${PLAYERBOTS_SOURCE}/src/Util/MeshTile.cpp" "bool MeshTile::IsAt(" NoFloorMeshTile)
add_executable(no_floor_test NoFloor.cpp)
target_include_directories(no_floor_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0121: no move takes a bot down through the floor, with the real way from "flee" to MoveTo's door, and the turn
# after it.
set(movement "${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/MovementActions.cpp")
extract_method("${movement}" "const Movement::PointsArray MovementAction::SearchForBestPath(" NoFloorDoorSearch)
extract_method("${movement}" "void MovementAction::SayNoFloor(" NoFloorDoorSay)
extract_method("${movement}" "bool MovementAction::GoesThroughFloor(" NoFloorDoorThrough)
extract_method("${movement}" "bool MovementAction::MoveTo(uint32 mapId, float x" NoFloorDoorMoveTo)
extract_method("${movement}" "bool MovementAction::Move(float angle, float distance)" NoFloorDoorMove)
extract_method("${movement}" "bool MovementAction::MoveAway(" NoFloorDoorMoveAway)
extract_method("${movement}" "bool FleeAction::Execute(" NoFloorDoorFlee)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/FollowActions.cpp" "bool FollowAction::GoToPlace("
    NoFloorDoorFollow)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/FollowActions.cpp" "void KeepOffHazards(" NoFloorDoorHazards)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Raid/SSC/SSCActions.cpp"
    "bool FathomLordKarathressDropToGroundAfterCycloneAction::Execute(" NoFloorDoorCyclone)
extract_method("${PLAYERBOTS_SOURCE}/src/Bot/Engine/Engine.cpp" "bool Engine::DoNextAction(" NoFloorDoorTurn)
add_executable(no_floor_door_test NoFloorDoor.cpp)
target_include_directories(no_floor_door_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
extract_method("${PLAYERBOTS_SOURCE}/src/Bot/PlayerbotAI.cpp" "void PlayerbotAI::EndRestEarly()" EndRestEarly)
add_executable(end_rest_test EndRest.cpp)
target_include_directories(end_rest_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# The wait has to end before UpdateAI asks it, and the strategy has to say that it may and hold food and drink.
string(FIND "${update_ai}" "    EndRestEarly();\n    if (!CanUpdateAI())" end_rest)
file(READ "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTStrategy.h" tott_strategy_header)
string(FIND "${tott_strategy_header}" "bool MayEndRest() const override { return true; }" tott_may_end_rest)
file(READ "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTStrategy.cpp" tott_strategy)
string(FIND "${tott_strategy}" "multipliers.push_back(new TottRestMultiplier(botAI, climb));" tott_rest_multiplier)
if(end_rest LESS 0 OR tott_may_end_rest LESS 0 OR tott_rest_multiplier LESS 0)
    message(FATAL_ERROR "Throne of the Tides' rest above is not wired: UpdateAI, MayEndRest or TottRestMultiplier")
endif()
# ... and the magic a bot already has under way at Ghur'sha when Absorb Magic comes up, with the hold on its pets
# and guardians.
set(tott_triggers "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp")
set(tott_actions "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTActions.cpp")
extract_method("${tott_triggers}" "bool Absorbing(Unit* unit)" TottAbsorbing)
extract_method("${tott_triggers}" "bool TottStopsMagic(Player* bot, bool stop)" TottStopsMagic)
extract_method("${tott_triggers}" "bool TottHoldsMinions(Player* bot, GuidVector const& attackers)" TottHoldsMinions)
extract_method("${tott_triggers}" "bool TottAbsorbMagicTrigger::IsActive()" TottAbsorbMagicTrigger)
extract_method("${tott_actions}" "bool TottStopMagicAction::Execute(Event /*event*/)" TottStopMagicExecute)
extract_method("${tott_actions}" "bool TottStopMagicAction::isUseful()" TottStopMagicUseful)
add_executable(tott_stops_magic_test TottStopsMagic.cpp)
target_include_directories(tott_stops_magic_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# ... and the steps out of its hazards, with the hazard scan they rest on.
extract_method("${tott_triggers}" "TottRules::Point PointOf(WorldObject const* object)" TottPointOf)
extract_method("${tott_triggers}" "TottRules::Point PointOf(Position const& position)" TottPointOfPosition)
extract_method("${tott_triggers}" "float SpellRadius(uint32 spellId)" TottSpellRadius)
extract_method("${tott_triggers}" "uint32 SummonerEntry(Creature* creature)" TottSummonerEntry)
extract_method("${tott_triggers}" "struct LiveHazard" TottLiveHazard)
extract_method("${tott_triggers}" "std::vector<LiveHazard> LiveHazards(Player* bot, WorldObject* center, float range)"
    TottLiveHazards)
extract_method("${tott_triggers}" "std::vector<TottRules::Zone> ZonesOf(std::vector<LiveHazard> const& live)"
    TottZonesOf)
extract_method("${tott_triggers}" "bool TottSpotInMagmaSplash(Player* bot, Creature* erunak, Position const& spot)"
    TottSpotInMagmaSplash)
extract_method("${tott_triggers}"
    "std::vector<Position> TottHazardSteps(Player* bot, Creature*& hazard, float& keepOut)" TottHazardSteps)
extract_method("${tott_triggers}"
    "std::vector<TottRules::Zone> TottHazardZones(Player* bot, WorldObject* center, float reach)" TottHazardZones)
extract_method("${tott_actions}" "bool TottLeaveMagmaSplashAction::Execute(Event /*event*/)" TottLeaveMagmaSplash)
add_executable(tott_steps_test TottSteps.cpp)
target_include_directories(tott_steps_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# ... and the targets Ozumat's phases give, where a bot stands in phase 3, and the lookups of him under them.
extract_method("${tott_triggers}" "struct KeptCreature" TottKeptCreature)
extract_method("${tott_triggers}" "struct OzumatFight" TottOzumatFight)
extract_method("${tott_triggers}" "struct OzumatSight" TottOzumatSight)
extract_method("${tott_triggers}"
    "Creature* KeptOrFound(Player* bot, KeptCreature& kept, WorldObject* from, uint32 entry)" TottKeptOrFound)
extract_method("${tott_triggers}" "bool SeesOzumat(Player* bot, Creature* ozumat)" TottSeesOzumat)
extract_method("${tott_triggers}"
    "Creature* OzumatRunning(Player* bot, TottRules::OzumatPhase& phase, Creature*& ozumat)" TottOzumatRunning)
extract_method("${tott_triggers}" "Unit* TottForcedTarget(Player* bot)" TottForcedTarget)
extract_method("${tott_triggers}" "bool TottHoldsByNeptulon(Player* bot, bool nobodyToHold)" TottHoldsByNeptulon)
extract_method("${tott_triggers}" "bool TottBackToNeptulon(Player* bot, bool nobodyToHold, Position& to)" TottBackToNeptulon)
add_executable(tott_ozumat_test TottOzumat.cpp)
target_include_directories(tott_ozumat_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# Patch 0122: phase 2's shared target.
extract_method("${tott_triggers}" "bool Attackable(Player* bot, Unit* unit)" TottSharedAttackable)
extract_method("${tott_triggers}" "template <class Rank>\nUnit* Ranked(" TottSharedRanked)
add_executable(tott_shared_target_test TottSharedTarget.cpp)
target_include_directories(tott_shared_target_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# ... and what its tank waits on.
extract_method("${tott_triggers}" "bool TottNeptulonTrigger::IsActive()" TottNeptulonTrigger)
extract_method("${tott_actions}" "bool TottBackToNeptulonAction::Execute(Event /*event*/)" TottBackToNeptulonExecute)
add_executable(tott_nobody_to_hold_test TottNobodyToHold.cpp)
target_include_directories(tott_nobody_to_hold_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0095: the pure Strand of the Ancients planner, compiled whole; it may include only standard headers.
set(sota "${PLAYERBOTS_SOURCE}/src/Ai/Base/Sota")
foreach(file SotaPlan.h SotaPlan.cpp)
    file(STRINGS "${sota}/${file}" sota_includes REGEX "^#include \"")
    foreach(line IN LISTS sota_includes)
        if(NOT line STREQUAL "#include \"SotaPlan.h\"")
            message(FATAL_ERROR "${file} must stay game-free: ${line}")
        endif()
    endforeach()
endforeach()
add_executable(sota_plan_test SotaPlanner.cpp "${sota}/SotaPlan.cpp")
target_include_directories(sota_plan_test PRIVATE "${sota}")
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(sota_plan_test PRIVATE -Wall -Wextra -Werror)
endif()
# Patch 0117: how one of our switches is read. A value the core can't read as a boolean means off.
extract_method("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp" "static bool SwitchOption(std::string const&"
    SwitchOption)
add_executable(config_switch_test ConfigSwitch.cpp)
target_include_directories(config_switch_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0096: Playerbots.SotaTactics is read as text and judged by Sota::TacticsOn (TestSwitch), so an unrecognised
# value switches the tactics off and a missing key keeps the compiled default, on (AGENTS.md: invalid means off).
set(config_cpp "${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${config_cpp}")
file(READ "${config_cpp}" config_text)
string(REGEX MATCHALL "Playerbots\\.SotaTactics" config_reads "${config_text}")
list(LENGTH config_reads config_read_count)
set(config_read "\n *SotaTactics = Sota::TacticsOn\\(sConfigMgr->GetOption<std::string>\\(")
string(APPEND config_read "\"Playerbots\\.SotaTactics\", \"1\"\\)\\);")
if(NOT config_text MATCHES "${config_read}" OR NOT config_read_count EQUAL 1)
    message(SEND_ERROR "sota_switch_invalid_off: PlayerbotAIConfig::Initialize must read Playerbots.SotaTactics once, "
                       "as SotaTactics = Sota::TacticsOn(sConfigMgr->GetOption<std::string>(\"Playerbots.SotaTactics\", "
                       "\"1\"));")
endif()
# Patch 0096: SotA bots get battleground + strand (Random BG resolved first), behind Playerbots.SotaTactics.
set(ai_factory "${PLAYERBOTS_SOURCE}/src/Bot/Factory/AiFactory.cpp")
extract_method("${ai_factory}" "void AiFactory::AddDefaultCombatStrategies(" SotaCombatEngine)
extract_method("${ai_factory}" "void AiFactory::AddDefaultNonCombatStrategies(" SotaNonCombatEngine)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaCombatEngine.inc" combat_engine)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaNonCombatEngine.inc" non_combat_engine)
set(sota_switch "bgType == BATTLEGROUND_SA && sPlayerbotAIConfig\\.SotaTactics")
foreach(engine combat non_combat)
    set(body "${${engine}_engine}")
    # Only whitespace between the switch's if and the one statement that adds strand, and nothing else names SotA or
    # strand: a second, ungated wiring beside the gated one cannot pass.
    string(REGEX MATCHALL "strand" strands "${body}")
    string(REGEX MATCHALL "BATTLEGROUND_SA" sa_tests "${body}")
    string(REGEX MATCHALL "${sota_switch}" gated_tests "${body}")
    list(LENGTH strands strand_count)
    list(LENGTH sa_tests sa_count)
    list(LENGTH gated_tests gated_count)
    if(NOT body MATCHES "\n *if \\(${sota_switch}\\)[ \n]*[A-Za-z]+->addStrateg[A-Za-z]*\\([^;]*\"strand\"[^;]*\\);"
       OR NOT strand_count EQUAL 1 OR NOT sa_count EQUAL gated_count)
        message(SEND_ERROR "sota_switch_gates_both_engines: the ${engine} engine must add strand once, directly under "
                           "if (bgType == BATTLEGROUND_SA && sPlayerbotAIConfig.SotaTactics), and test SotA nowhere "
                           "else (strand ${strand_count}, BATTLEGROUND_SA ${sa_count}, gated ${gated_count})")
    endif()
    # A Random BG that rolled SotA reads BATTLEGROUND_RB until GetBgTypeID(true) resolves it. The test starts a line,
    # so a comment or a string holding it does not count.
    string(REGEX MATCH "\n *if \\(bgType == BATTLEGROUND_RB\\)[^;]*bgType = [^;]*GetBgTypeID\\(true\\);" rb_block
           "${body}")
    string(FIND "${body}" "BATTLEGROUND_SA" first_sa)
    set(rb_at -1)
    if(NOT rb_block STREQUAL "")
        string(FIND "${body}" "${rb_block}" rb_at)
    endif()
    if(rb_at LESS 0 OR first_sa LESS 0 OR NOT rb_at LESS first_sa)
        message(SEND_ERROR "sota_rb_resolved_first: the ${engine} engine must set bgType from GetBgTypeID(true) for "
                           "BATTLEGROUND_RB before testing BATTLEGROUND_SA")
    endif()
endforeach()
# SotA's battleground strategy comes only with strand, under the switch; the upstream gate stays untouched.
if(NOT non_combat_engine MATCHES
   "\n *if \\(${sota_switch}\\)[ \n]*nonCombatEngine->addStrategiesNoInit\\(\"battleground\", \"strand\", nullptr\\);")
    message(SEND_ERROR "sota_switch_gates_battleground: the non-combat engine must add battleground with strand under "
                       "if (bgType == BATTLEGROUND_SA && sPlayerbotAIConfig.SotaTactics)")
endif()
# SotA registers in its own contexts, each added to the shared lists; a commented-out line does not count.
function(sota_creators header)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${sota}/${header}")
    file(READ "${sota}/${header}" context_text)
    foreach(name IN LISTS ARGN)
        if(NOT context_text MATCHES "\n[^\n/]*creators\\[\"${name}\"\\] = &")
            message(SEND_ERROR "sota_names_registered: ${header} must register creators[\"${name}\"]")
        endif()
    endforeach()
endfunction()
sota_creators(SotaStrategyContext.h "strand")
sota_creators(SotaValueContext.h "sota order" "sota state")
sota_creators(SotaTriggerContext.h "sota urgent" "sota order land" "sota order use" "sota order leave"
              "sota order board" "sota order hunt" "sota order crew" "sota reset" "sota order move"
              "sota order follow")
foreach(kind Strategy Trigger Value)
    set(build "${PLAYERBOTS_SOURCE}/src/Bot/Engine/BuildShared${kind}Contexts.cpp")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${build}")
    file(READ "${build}" build_text)
    string(TOLOWER "${kind}" list_name)
    if(NOT build_text MATCHES "\n *${list_name}Contexts\\.Add\\(new Sota${kind}Context\\(\\)\\);")
        message(SEND_ERROR "sota_names_registered: BuildShared${kind}Contexts.cpp must add Sota${kind}Context")
    endif()
endforeach()
# The order value: off with the switch (a reload leaves strand on bots in a match), built only on the bg's own map
# (GetBattleground() is set before the far teleport), its state cleared for each new match, and attackersSeen
# recorded for every role after a non-swap Plan.
extract_method("${sota}/SotaValues.cpp" "Sota::Order SotaOrderValue::Calculate()" SotaOrderCalculate)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaOrderCalculate.inc" order_value)
string(FIND "${order_value}" "SotaWorld::Get(" world_get)
string(FIND "${order_value}" "if (!sPlayerbotAIConfig.SotaTactics)" switch_off)
if(switch_off LESS 0 OR NOT switch_off LESS world_get
   OR NOT order_value MATCHES "if \\(!sPlayerbotAIConfig\\.SotaTactics\\)[^;]*return Sota::Order{};")
    message(SEND_ERROR "sota_order_off_with_switch: SotaOrderValue::Calculate must return Sota::Order{} while "
                       "Playerbots.SotaTactics is 0, before SotaWorld::Get")
endif()
string(FIND "${order_value}" "bot->FindMap() != bg->FindBgMap()" bg_map)
if(bg_map LESS 0 OR NOT bg_map LESS world_get)
    message(SEND_ERROR "sota_order_on_bg_map: SotaOrderValue::Calculate must call SotaWorld::Get only on the bg's map")
endif()
set(per_match "SotaBotState& state = context->GetValue<SotaBotState>\\(\"sota state\"\\)->RefGet\\(\\);[ \n]*")
string(APPEND per_match "if \\(bg->GetInstanceID\\(\\) != _instanceId\\)[ \n]*{[ \n]*state = SotaBotState{};[ \n]*")
string(APPEND per_match "_instanceId = bg->GetInstanceID\\(\\);[ \n]*}")
string(FIND "${order_value}" "state = SotaBotState{};" state_reset)
string(FIND "${order_value}" "Sota::Plan(" plan)
if(NOT order_value MATCHES "${per_match}" OR state_reset LESS 0 OR NOT state_reset LESS plan)
    message(SEND_ERROR "sota_state_per_match: SotaOrderValue::Calculate must clear sota state when the bot's "
                       "battleground instance changes, before Sota::Plan")
endif()
set(record "Sota::Plan\\([^;]*state\\.attackersSeen\\);[^;]*if \\(!order\\.swap\\)[^;]*")
if(NOT order_value MATCHES "${record}state\\.attackersSeen = order\\.attackers;")
    message(SEND_ERROR "sota_order_records_attackers: SotaOrderValue::Calculate must plan with state.attackersSeen "
                       "and then record order.attackers unless the order is a swap")
endif()
# R1: BGTactics yields SotA to the strand actions. Its bgType switch returns false for SotA before the default branch,
# which would call ResetStrategies() every tick and strip battleground and strand.
set(tactics_cpp "${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/BattleGroundTactics.cpp")
extract_method("${tactics_cpp}" "bool BGTactics::Execute(" SotaTactics)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaTactics.inc" tactics_execute)
string(FIND "${tactics_execute}" "switch (bgType)" tactics_switch)
string(REGEX MATCH "\n *case BATTLEGROUND_SA:[^\n]*\n *return false;" tactics_case "${tactics_execute}")
set(tactics_case_at -1)
if(NOT tactics_case STREQUAL "")
    string(FIND "${tactics_execute}" "${tactics_case}" tactics_case_at)
endif()
string(FIND "${tactics_execute}" "default:" tactics_default)
string(REGEX MATCHALL "BATTLEGROUND_SA" tactics_sa "${tactics_execute}")
list(LENGTH tactics_sa tactics_sa_count)
if(tactics_switch LESS 0 OR tactics_case_at LESS tactics_switch OR NOT tactics_case_at LESS tactics_default
   OR NOT tactics_sa_count EQUAL 1)
    message(SEND_ERROR "sota_tactics_case: BGTactics::Execute's switch (bgType) must have case BATTLEGROUND_SA: "
                       "return false; before its default:, and name SotA nowhere else")
endif()
# Task 9 carries. A bot still fighting at the round swap clears its state at once: the swap (and a reload of the
# switch to 0) runs sota move above combat. Actions read the battleground only through SotaWorld::BattlegroundOf,
# which holds it to the bot's own map (the order is cached for a second; GetBattleground() precedes the far teleport).
foreach(file SotaStrategy.cpp SotaTriggers.cpp SotaTriggers.h SotaActions.cpp SotaWorld.cpp)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${sota}/${file}")
endforeach()
file(READ "${sota}/SotaStrategy.cpp" strand_text)
file(READ "${sota}/SotaTriggers.cpp" sota_triggers_text)
set(reset_node "\n *triggers\\.push_back\\(new TriggerNode\\(\"sota reset\", {NextAction\\(\"sota move\", ")
set(reset_test "bool IsReset\\(Sota::Order const& order\\) { return order\\.swap \\|\\| ")
if(NOT strand_text MATCHES "${reset_node}ACTION_EMERGENCY \\+"
   OR NOT sota_triggers_text MATCHES "${reset_test}!sPlayerbotAIConfig\\.SotaTactics; }")
    message(SEND_ERROR "sota_swap_above_combat: strand must run sota move at ACTION_EMERGENCY on sota reset, which "
                       "fires on order.swap or the switch at 0")
endif()
# Walks advance every tick, the warmups too ("bg waiting" is checked every 30 s): a trigger on the cached order for the
# acts sota move carries out (Sota::Walks, tested by T), checked every tick (no interval given to Trigger).
file(READ "${sota}/SotaTriggers.h" sota_triggers_h)
set(walk_node "\n *triggers\\.push_back\\(new TriggerNode\\(\"sota order move\", {NextAction\\(\"sota move\", ")
if(NOT strand_text MATCHES "${walk_node}ACTION_BG \\+ 1\\.0f\\)}\\)\\);"
   OR NOT sota_triggers_text MATCHES "bool IsWalk\\(Sota::Order const& order\\) { return Sota::Walks\\(order\\.act"
   OR NOT sota_triggers_h MATCHES ": Trigger\\(botAI, name\\), _predicate\\(predicate\\)")
    message(SEND_ERROR "sota_walks_every_tick: strand must run sota move at ACTION_BG + 1 on sota order move, a "
                       "trigger checked every tick that fires on Sota::Walks(order.act)")
endif()
# PM ruling R-d: a bot whose master is a real player follows him and gets no order (TestLed). ReadMember reports the
# master once, from the bot's own AI, and reads no group or raid: the core puts a whole side in one battleground raid,
# so a group rule would take every bot on his side off the objectives (review round 1, M-1a: one assignment only).
# A bot its player commanded keeps its command: stay, follow, guard and runaway share one movement group (M-1b, M-3).
# strand follows on "sota order follow" with the stock follow action, at the stock follow strategy's 1.0, and only out
# of combat, as stock follow runs in the non-combat engine only.
extract_method("${sota}/SotaWorld.cpp" "Sota::Member ReadMember(Player* player" SotaReadMember)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaReadMember.inc" read_member)
string(FIND "${read_member}" "Group" read_member_group)
string(FIND "${read_member}" "Raid" read_member_raid)
string(REGEX MATCHALL "m\\.master[ ]*[-+|&^]?=[^=]" master_sets "${read_member}")
list(LENGTH master_sets master_set_count)
set(master_line "\n *m\\.master = botAI && botAI->HasGameClientMaster\\(\\) \\? ")
string(APPEND master_line "botAI->GetMaster\\(\\)->GetGUID\\(\\)\\.GetRawValue\\(\\) : 0;")
if(NOT read_member MATCHES "${master_line}" OR NOT master_set_count EQUAL 1 OR NOT read_member_group EQUAL -1
   OR NOT read_member_raid EQUAL -1)
    message(SEND_ERROR "sota_led_from_master: SotaWorld's ReadMember must set m.master once, to the bot's game-client "
                       "master from HasGameClientMaster(), and read no group or raid")
endif()
# Review round 2, N8: and nothing else in SotaWorld.cpp writes a member's master (a loop in Build that filled it from a
# group or raid leader would pass the ReadMember pins).
file(READ "${sota}/SotaWorld.cpp" sota_world_masters)
string(REGEX MATCHALL "(\\.|->)master[ \t]*[-+*/|&^]?=[^=]" world_master_sets "${sota_world_masters}")
list(LENGTH world_master_sets world_master_set_count)
if(NOT world_master_set_count EQUAL 1)
    message(SEND_ERROR "sota_master_set_once: SotaWorld.cpp must write a member's master exactly once, in ReadMember "
                       "(found ${world_master_set_count})")
endif()
set(command_or "[ \n]*\\|\\|[ \n]*")
set(commanded "\n *m\\.commanded = botAI && \\(botAI->HasStrategy\\(\"stay\", BOT_STATE_NON_COMBAT\\)${command_or}")
string(APPEND commanded "botAI->HasStrategy\\(\"follow\", BOT_STATE_NON_COMBAT\\)${command_or}")
string(APPEND commanded "botAI->HasStrategy\\(\"guard\", BOT_STATE_NON_COMBAT\\)${command_or}")
string(APPEND commanded "botAI->HasStrategy\\(\"runaway\", BOT_STATE_NON_COMBAT\\)\\);")
string(REGEX MATCHALL "m\\.commanded[ ]*[-+|&^]?=[^=]" commanded_sets "${read_member}")
list(LENGTH commanded_sets commanded_set_count)
if(NOT read_member MATCHES "${commanded}" OR NOT commanded_set_count EQUAL 1)
    message(SEND_ERROR "sota_commanded_movement: ReadMember must set m.commanded once, from the stay, follow, guard and "
                       "runaway strategies of the bot's non-combat engine")
endif()
# Review round 1, M-1c: SotA is recognised by its real type, so a Random Battleground that rolls SotA gets the same
# snapshot and orders as a queued one (AiFactory resolves BATTLEGROUND_RB the same way).
file(READ "${sota}/SotaWorld.cpp" sota_world_text)
string(REGEX MATCHALL "GetBgTypeID\\([^)]*\\)" world_types "${sota_world_text}")
set(is_sota "bool IsSota\\(Battleground\\* bg\\) { return bg && bg->GetBgTypeID\\(true\\) == BATTLEGROUND_SA && ")
string(APPEND is_sota "bg->FindBgMap\\(\\); }")
if(NOT sota_world_text MATCHES "${is_sota}" OR NOT world_types STREQUAL "GetBgTypeID(true)")
    message(SEND_ERROR "sota_is_sota_resolved: SotaWorld's IsSota must test GetBgTypeID(true) == BATTLEGROUND_SA, the "
                       "only type read in SotaWorld.cpp")
endif()
# Review round 1, M-2: Sota::Led finds the master in the snapshot, which holds only the players in the world on the
# battleground's own map; a master who left the match or logged out is not there, and his bot plays.
extract_method("${sota}/SotaWorld.cpp" "void Build(Battleground* bg, Entry& entry" SotaBuild)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaBuild.inc" sota_build)
set(build_members "\n *Map const\\* map = bg->FindBgMap\\(\\);[ \n]*for \\(auto const& pair : bg->GetPlayers\\(\\)\\)")
string(APPEND build_members "[ \n]*{[ \n]*Player\\* player = pair\\.second;[ \n]*")
string(APPEND build_members "if \\(player && player->IsInWorld\\(\\) && player->FindMap\\(\\) == map\\)[ \n]*")
string(APPEND build_members "s->members\\.push_back\\(ReadMember\\(player, \\*s, boats\\)\\);")
string(REGEX MATCHALL "members\\.push_back" build_pushes "${sota_build}")
list(LENGTH build_pushes build_push_count)
if(NOT sota_build MATCHES "${build_members}" OR NOT build_push_count EQUAL 1)
    message(SEND_ERROR "sota_snapshot_on_map: SotaWorld's Build must add only players in the world on the "
                       "battleground's map, once each")
endif()
# Review round 1, M-4: the instance's cache entry (snapshot, tracker, counters) goes with the battleground. Not at
# OnBattlegroundEnd: the bots stay for the leave window and their next Get() would make a fresh entry with zeroed
# counters and log a second end line. ~Battleground calls OnBattlegroundDestroy once everyone is gone.
set(bg_script_cpp "${PLAYERBOTS_SOURCE}/src/Script/Playerbots.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${bg_script_cpp}")
file(READ "${bg_script_cpp}" bg_script_text)
string(FIND "${bg_script_text}" "class PlayerBotsBGScript : public BGScript" bg_script_begin)
string(FIND "${bg_script_text}" "class PlayerbotsBattlefieldScript" bg_script_end)
set(bg_script "")
if(bg_script_begin GREATER -1 AND bg_script_end GREATER bg_script_begin)
    math(EXPR bg_script_size "${bg_script_end}-${bg_script_begin}")
    string(SUBSTRING "${bg_script_text}" ${bg_script_begin} ${bg_script_size} bg_script)
endif()
string(REGEX MATCHALL "SotaWorld::Forget\\(" forget_calls "${bg_script_text}")
list(LENGTH forget_calls forget_call_count)
set(forget_hook "void OnBattlegroundDestroy\\(Battleground\\* bg\\) override[ \n]*{[ \n]*")
string(APPEND forget_hook "SotaWorld::Forget\\(bg->GetInstanceID\\(\\)\\);[ \n]*}")
set(forget_body "void Forget\\(std::uint32_t instance\\)[ \n]*{[ \n]*std::lock_guard<std::mutex> guard\\(cacheLock\\);")
string(APPEND forget_body "[ \n]*cache\\.erase\\(instance\\);[ \n]*}")
if(NOT bg_script MATCHES "${forget_hook}" OR NOT forget_call_count EQUAL 1
   OR NOT sota_world_text MATCHES "${forget_body}")
    message(SEND_ERROR "sota_forget_at_destroy: PlayerBotsBGScript::OnBattlegroundDestroy must call "
                       "SotaWorld::Forget(bg->GetInstanceID()) once, and Forget erase the entry under cacheLock")
endif()
set(follow_node "\n *triggers\\.push_back\\(new TriggerNode\\(\"sota order follow\", ")
string(APPEND follow_node "{NextAction\\(\"follow\", 1\\.0f\\)}\\)\\);")
set(follow_test "bool SotaFollowTrigger::IsActive\\(\\)[ \n]*{[ \n]*return !bot->IsInCombat\\(\\) && ")
string(APPEND follow_test "context->GetValue<Sota::Order>\\(\"sota order\"\\)->Get\\(\\)\\.follow;[ \n]*}")
if(NOT strand_text MATCHES "${follow_node}" OR NOT sota_triggers_text MATCHES "${follow_test}")
    message(SEND_ERROR "sota_led_follows: strand must run the stock follow action at 1.0f on sota order follow, a "
                       "trigger that fires on order.follow out of combat")
endif()
# The relic opens as a client opens it: Opening 6247, its quick-open lock's spell, cast at the GO once
# GameObject::IsAtInteractDistance (Spell::CheckRange's model-box test) holds; a use counts only once the cast is
# accepted. CMSG_GAMEOBJ_USE is measured from the relic's centre, 15 yd over the floor, and is refused.
extract_method("${sota}/SotaActions.cpp" "bool SotaUseAction::Execute(" SotaUseExecute)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaUseExecute.inc" use_execute)
file(READ "${sota}/SotaActions.cpp" sota_actions_text)
string(FIND "${use_execute}" "IsAtInteractDistance(bot, spellInfo)" use_reach)
string(FIND "${use_execute}" "->prepare(" use_prepare)
string(FIND "${use_execute}" "SotaWorld::Count(" use_count)
string(FIND "${sota_actions_text}" "CMSG_GAMEOBJ_USE" use_packet)
if(NOT sota_actions_text MATCHES "constexpr std::uint32_t SPELL_OPEN_RELIC = 6247;" OR NOT use_packet EQUAL -1
   OR use_reach LESS 0 OR NOT use_reach LESS use_prepare OR NOT use_prepare LESS use_count
   OR NOT use_execute MATCHES "!= SPELL_CAST_OK\\)[^;]*_failedMs = [^;]*;[^;]*return false;")
    message(SEND_ERROR "sota_relic_opened_by_spell: SotaUseAction::Execute must cast SPELL_OPEN_RELIC (6247) after "
                       "IsAtInteractDistance(bot, spellInfo), count only an accepted cast, and send no "
                       "CMSG_GAMEOBJ_USE")
endif()
extract_method("${sota}/SotaWorld.cpp" "Battleground* BattlegroundOf(Player* bot)" SotaBattlegroundOf)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaBattlegroundOf.inc" battleground_of)
string(FIND "${sota_actions_text}" "GetBattleground()" actions_raw_bg)
if(NOT actions_raw_bg EQUAL -1 OR NOT battleground_of MATCHES "bot->FindMap\\(\\) == bg->FindBgMap\\(\\)")
    message(SEND_ERROR "sota_actions_on_bg_map: SotaActions.cpp must take the battleground only from "
                       "SotaWorld::BattlegroundOf, which checks bot->FindMap() == bg->FindBgMap()")
endif()
# Task 10, ruling R11: UpdateAI's 1 s transport check re-attaches a bot to whatever hull a ray finds under it, so it
# would drop a boat passenger the executor holds into the sea, or pull a bot jumping ashore back onto the deck. Two
# added lines, directly over the untouched stock check, holds the bots SotaWorld::HoldsBoatPassenger names for another
# second; nothing else tests the transport timer. HoldsBoatPassenger returns false, or Sota::KeepsAboard of the switch,
# strand and the bot's cached order: no early return holds a bot the switch (F4), the missing strand or an order that
# is not boat work (Review Focus #5: commanded bots, defenders) would release.
set(boat_hold "\n    if (!nextTransportCheck && SotaWorld::HoldsBoatPassenger(bot))")
string(APPEND boat_hold "\n        nextTransportCheck = 1000;")
string(APPEND boat_hold "\n    if (!nextTransportCheck)\n    {\n        nextTransportCheck = 1000;\n")
string(FIND "${update_ai}" "${boat_hold}" boat_guard)
string(REGEX MATCHALL "if \\(!nextTransportCheck" transport_tests "${update_ai}")
list(LENGTH transport_tests transport_test_count)
extract_method("${sota}/SotaWorld.cpp" "bool HoldsBoatPassenger(Player* bot)" SotaHoldsBoatPassenger)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaHoldsBoatPassenger.inc" holds_boat)
string(REPLACE "return false;" "" holds_held "${holds_boat}")
string(REGEX MATCHALL "return" holds_returns "${holds_held}")
list(LENGTH holds_returns holds_return_count)
set(keeps_aboard "\n    return Sota::KeepsAboard\\(sPlayerbotAIConfig\\.SotaTactics,")
string(APPEND keeps_aboard "[ \n]*botAI->HasStrategy\\(\"strand\"")
string(APPEND keeps_aboard "[^;]*order\\.act,[^;]*\\);")
if(boat_guard LESS 0 OR NOT transport_test_count EQUAL 2 OR NOT holds_return_count EQUAL 1
   OR NOT holds_boat MATCHES "${keeps_aboard}" OR NOT holds_boat MATCHES "GetValue<Sota::Order>\\(\"sota order\"\\)")
    message(SEND_ERROR "sota_boat_guard: PlayerbotAI::UpdateAI must hold with if (!nextTransportCheck && "
                       "SotaWorld::HoldsBoatPassenger(bot)) nextTransportCheck = 1000; directly over the untouched "
                       "if (!nextTransportCheck), and HoldsBoatPassenger may return only false or "
                       "Sota::KeepsAboard(sPlayerbotAIConfig.SotaTactics, botAI->HasStrategy(\"strand\"...), "
                       "order.act, ...)")
endif()
# Every sota action registers in SotaActionContext, which the shared action list adds, and strand names no other.
set(sota_actions "sota move" "sota use" "sota land" "sota board" "sota leave" "sota hunt" "sota crew")
set(action_context "${sota}/SotaActionContext.h")
set(action_build "${PLAYERBOTS_SOURCE}/src/Bot/Engine/BuildSharedActionContexts.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${action_context}" "${action_build}")
file(READ "${action_context}" action_context_text)
file(READ "${action_build}" action_build_text)
foreach(name IN LISTS sota_actions)
    if(NOT action_context_text MATCHES "\n[^\n/]*creators\\[\"${name}\"\\] = &")
        message(SEND_ERROR "sota_actions_registered: SotaActionContext.h must register creators[\"${name}\"]")
    endif()
endforeach()
if(NOT action_build_text MATCHES "\n *actionContexts\\.Add\\(new SotaActionContext\\(\\)\\);")
    message(SEND_ERROR "sota_actions_registered: BuildSharedActionContexts.cpp must add SotaActionContext")
endif()
string(REGEX MATCHALL "NextAction\\(\"sota [^\"]*\"" strand_actions "${strand_text}")
foreach(call IN LISTS strand_actions)
    string(REGEX REPLACE "^NextAction\\(\"(.*)\"$" "\\1" name "${call}")
    if(NOT name IN_LIST sota_actions)
        message(SEND_ERROR "sota_actions_registered: SotaStrategy.cpp runs \"${name}\", which no sota action "
                           "registers")
    endif()
endforeach()
# And every sota trigger strand fires on is registered.
file(READ "${sota}/SotaTriggerContext.h" trigger_context_text)
string(REGEX MATCHALL "TriggerNode\\(\"sota [^\"]*\"" strand_triggers "${strand_text}")
foreach(call IN LISTS strand_triggers)
    string(REGEX REPLACE "^TriggerNode\\(\"(.*)\"$" "\\1" name "${call}")
    if(NOT trigger_context_text MATCHES "\n[^\n/]*creators\\[\"${name}\"\\] = &")
        message(SEND_ERROR "sota_names_registered: SotaStrategy.cpp fires on \"${name}\", which SotaTriggerContext.h "
                           "does not register")
    endif()
endforeach()
# The shared context lists keep the last creator added under a name, so a strand or sota creator anywhere else could
# replace SotA's without a word: only Sota/ may register those names.
file(GLOB_RECURSE shadow_sources "${PLAYERBOTS_SOURCE}/src/*.h" "${PLAYERBOTS_SOURCE}/src/*.cpp")
foreach(source IN LISTS shadow_sources)
    if(source MATCHES "/src/Ai/Base/Sota/")
        continue()
    endif()
    file(STRINGS "${source}" shadows REGEX "creators\\[\"(strand\"|sota)")
    if(shadows)
        message(SEND_ERROR "sota_no_shadow: ${source} registers a strand or sota name outside Sota/: ${shadows}")
    endif()
endforeach()
# Patch 0097: Temple of the Jade Serpent's bot rules, as Throne of the Tides' are.
set(tjs "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TJS")
set(tjs_triggers "${tjs}/TJSTriggers.cpp")
add_executable(tjs_rules_test TjsRules.cpp)
target_include_directories(tjs_rules_test PRIVATE "${tjs}")
extract_method("${tjs}/TJSMultipliers.cpp" "float TjsPositionMultiplier::GetValue(Action* action)"
    TjsPositionMultiplier)
# ... with where it predicts a stock reach move ends (review r1, I3).
extract_method("${tjs}/TJSMultipliers.cpp"
    "bool ReachEnd(PlayerbotAI* botAI, Player* bot, Action* action, TjsRules::Point& end)" TjsReachEnd)
add_executable(tjs_position_multiplier_test TjsPositionMultiplier.cpp)
target_include_directories(tjs_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${tjs}")
# ... and R4 reads Wash Away 106331 on Mari, never a channel.
extract_method("${tjs}/TJSTriggers.cpp" "bool TjsWashAwayUp(Creature* mari)" TjsWashAwayUp)
add_executable(tjs_wash_away_test TjsWashAway.cpp)
target_include_directories(tjs_wash_away_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${tjs}")
# ... and a step a wall cuts short must end clear (Codex P2 on #697).
extract_method("${tjs}/TJSActions.cpp" "bool TjsLeaveHazardAction::Execute(Event /*event*/)" TjsLeaveHazardExecute)
# ... and the least-bad step itself, with the tags and keys it logs by (review r1, I4).
extract_method("${tjs}/TJSActions.cpp" "bool TjsLeaveHazardAction::StepLeastBad(" TjsStepLeastBad)
extract_method("${tjs}/TJSTriggers.h" "struct TjsHazardTag" TjsHazardTag)
extract_method("${tjs}/TJSTriggers.h" "struct TjsHazards" TjsHazardsStruct)
extract_method("${tjs_triggers}" "TjsHazardTag TjsTagOf(TjsHazards const& hazards, int hazard)" TjsTagOf)
extract_method("${tjs_triggers}" "uint64 TjsHazardKey(TjsHazards const& hazards, int hazard)" TjsHazardKey)
add_executable(tjs_leave_hazard_test TjsLeaveHazard.cpp)
target_include_directories(tjs_leave_hazard_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${tjs}")
# ... and the scans, steps, climb out of the pool, targets, dispel, exclusions and forced-target multiplier in a fake
# world (review r1, I4). The scan constants come with PointOf, the first function after them.
extract_method("${tjs_triggers}" "float const HAZARD_SEARCH" TjsTriggerConstants)
extract_method("${tjs_triggers}" "TjsRules::Point PointOf(Position const& position)" TjsPointOfPosition)
extract_method("${tjs_triggers}" "float SpellRadius(uint32 spellId)" TjsSpellRadius)
extract_method("${tjs_triggers}" "uint32 SummonerEntry(Creature* creature)" TjsSummonerEntry)
extract_method("${tjs_triggers}" "bool Attackable(Player* bot, Unit* unit)" TjsAttackable)
extract_method("${tjs_triggers}" "template <class Rank>" TjsRanked)
extract_method("${tjs_triggers}" "struct SeenVolley" TjsSeenVolley)
extract_method("${tjs_triggers}" "TjsRules::Volley CurrentVolley(Player* bot, Creature* mari)" TjsCurrentVolley)
extract_method("${tjs_triggers}" "void VolleyHazards(Player* bot, TjsHazards& hazards)" TjsVolleyHazards)
extract_method("${tjs_triggers}" "void ResidueHazards(Player* bot, TjsHazards& hazards)" TjsResidueHazards)
extract_method("${tjs_triggers}" "void FireHazards(Player* bot, TjsHazards& hazards)" TjsFireHazards)
extract_method("${tjs_triggers}" "Unit* TrialTarget(Player* bot)" TjsTrialTarget)
extract_method("${tjs_triggers}" "TjsRules::Role RoleOf(Creature* figment)" TjsRoleOf)
extract_method("${tjs_triggers}" "uint32 MagicDispel(PlayerbotAI* botAI, std::string& name)" TjsMagicDispel)
extract_method("${tjs_triggers}" "Creature* TjsBoss(Player* bot, uint32 boss)" TjsBoss)
extract_method("${tjs_triggers}" "bool TjsInHydrolance(Player* bot)" TjsInHydrolance)
extract_method("${tjs_triggers}" "bool TjsInShaResidue(Player* bot)" TjsInShaResidue)
extract_method("${tjs_triggers}" "TjsHazards TjsLiveHazards(Player* bot)" TjsLiveHazards)
extract_method("${tjs_triggers}" "bool TjsClearOf(TjsHazards const& hazards, TjsRules::Point spot)" TjsClearOf)
extract_method("${tjs_triggers}" "std::vector<Position> TjsStepSpots(Player* bot, TjsHazards const& hazards)"
    TjsStepSpots)
extract_method("${tjs_triggers}" "bool TjsPoolUnder(Player* bot, float x, float y, float& ground)" TjsPoolUnder)
extract_method("${tjs_triggers}" "bool TjsWalkwaySpot(Player* bot, Position& to)" TjsWalkwaySpot)
extract_method("${tjs_triggers}" "bool TjsWashAwayHolds(Player* bot)" TjsWashAwayHolds)
extract_method("${tjs_triggers}" "Unit* TjsForcedTarget(Player* bot)" TjsForcedTarget)
extract_method("${tjs_triggers}" "Player* TjsTouchToDispel(Player* bot, std::string& spell)" TjsTouchToDispel)
extract_method("${tjs}/TJSActions.cpp" "bool TjsLeavePoolAction::Execute(Event /*event*/)" TjsLeavePoolExecute)
extract_method("${tjs}/TJSMultipliers.cpp" "float TjsForcedTargetMultiplier::GetValue(Action* action)"
    TjsForcedTargetMultiplier)
extract_method("${tjs}/TJSStrategy.cpp" "void MopDungeonTjsStrategy::AppendTargetExclusions(" TjsTargetExclusions)
add_executable(tjs_world_test TjsWorld.cpp)
target_include_directories(tjs_world_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${tjs}")
# Patch 0099: the Stonecore's strategy (cata-stonecore). Its pure rules, compiled from STONECORERules.h ...
set(sc "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/STONECORE")
add_executable(stonecore_rules_test StonecoreRules.cpp)
target_include_directories(stonecore_rules_test PRIVATE "${sc}")
# ... the position multiplier, with where it predicts a stock reach move ends ...
extract_method("${sc}/STONECOREMultipliers.cpp" "float ScPositionMultiplier::GetValue(Action* action)"
    ScPositionMultiplier)
extract_method("${sc}/STONECOREMultipliers.cpp"
    "bool ReachEnd(PlayerbotAI* botAI, Player* bot, Action* action, StonecoreRules::Point& end)" ScReachEnd)
add_executable(stonecore_position_multiplier_test StonecorePositionMultiplier.cpp)
target_include_directories(stonecore_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${sc}")
# ... what Elementium Bulwark holds: the core's reflect rule, the spread of an area or a chain, the multiplier, a cast
# already under way and the spell listener (review r1, I1, M1 and M6) ...
set(sct "${sc}/STONECORETriggers.cpp")
extract_method("${sct}" "StonecoreRules::Point PointOf(WorldObject const* object)" ScbPointOfObject)
extract_method("${sct}" "StonecoreRules::Point PointOf(Position const& position)" ScbPointOfPosition)
extract_method("${sct}" "bool MidCast(Player* player)" ScbMidCast)
extract_method("${sct}" "bool ScReflectable(SpellInfo const* spellInfo)" ScReflectable)
extract_method("${sct}" "bool ScUnderBulwark(Unit* unit)" ScUnderBulwark)
extract_method("${sct}" "float ScSpread(SpellInfo const* spellInfo)" ScbSpread)
extract_method("${sct}" "bool ScReachesOzruk(" ScbReachesOzruk)
extract_method("${sct}" "bool ScCastReachesOzruk(Player* bot, Spell* spell, Unit* ozruk)" ScbCastReachesOzruk)
extract_method("${sct}" "bool ScStopsForBulwark(Player* bot, Unit* ozruk)" ScbStopsForBulwark)
extract_method("${sct}" "bool ScStopsReflectable(Player* bot, bool stop)" ScStopsReflectable)
extract_method("${sc}/STONECOREMultipliers.cpp" "float ScBulwarkMultiplier::GetValue(Action* action)"
    ScBulwarkMultiplier)
extract_method("${sc}/STONECOREScripts.cpp" "class ScSpellListenerScript : public AllSpellScript" ScbListener)
add_executable(stonecore_bulwark_test StonecoreBulwark.cpp)
target_include_directories(stonecore_bulwark_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${sc}")
# ... and the encounter wiring (review r1, I3): the hazard scans, the tank, the cache, the interrupter, the reach round a
# keep-out, the stop for a keep-out that just came up, the untouchable targets, the exclusions and both moving actions.
extract_method("${sct}" "StonecoreRules::Point PointOf(WorldObject const* object)" ScwPointOfObject)
extract_method("${sct}" "StonecoreRules::Point PointOf(Position const& position)" ScwPointOfPosition)
extract_method("${sct}" "float SpellRadius(uint32 spellId)" ScwSpellRadius)
extract_method("${sct}" "float ConeArc(uint32 spellId)" ScwConeArc)
extract_method("${sct}" "bool Casting(Unit* unit, uint32 spellId)" ScwCasting)
extract_method("${sct}" "bool MidCast(Player* player)" ScwMidCast)
extract_method("${sct}" "void AddCreatureZones(" ScwAddCreatureZones)
extract_method("${sct}" "void AddDynamicZones(" ScwAddDynamicZones)
extract_method("${sct}" "std::vector<StonecoreRules::Point> LastingDynamicObjects(" ScwLastingDynamicObjects)
extract_method("${sct}" "void CorborusHazards(Player* bot, StonecoreRules::Hazards& hazards)" ScwCorborusHazards)
extract_method("${sct}" "void SlabhideHazards(Player* bot, StonecoreRules::Hazards& hazards)" ScwSlabhideHazards)
extract_method("${sct}" "void OzrukHazards(Player* bot, StonecoreRules::Hazards& hazards)" ScwOzrukHazards)
extract_method("${sct}" "void AzilHazards(Player* bot, StonecoreRules::Hazards& hazards)" ScwAzilHazards)
extract_method("${sct}" "std::string ReadyInterrupt(Player* member, Creature* azil)" ScwReadyInterrupt)
extract_method("${sct}" "Creature* ScBoss(Player* bot, uint32 boss)" ScwBoss)
extract_method("${sct}" "bool ScAirPhase(Creature* slabhide)" ScwAirPhase)
extract_method("${sct}" "bool ScTank(Player* bot)" ScwTank)
extract_method("${sct}" "StonecoreRules::Hazards ScLiveHazards(Player* bot)" ScwLiveHazards)
extract_method("${sct}" "StonecoreRules::Hazards ScHazardsNow(Player* bot)" ScwHazardsNow)
extract_method("${sct}" "bool ScWaitsUnderSlabhide(Player* bot)" ScwWaitsUnderSlabhide)
extract_method("${sct}" "uint64 ScHazardKey(StonecoreRules::Hazards const& hazards, int hazard)" ScwHazardKey)
extract_method("${sct}" "float ScMeleeRange(Player* bot, Unit* target)" ScwMeleeRange)
extract_method("${sct}" "bool ScReachBlocked(Player* bot, Unit* target)" ScwReachBlocked)
extract_method("${sct}" "bool ScStopsForHazard(Player* bot)" ScwStopsForHazard)
extract_method("${sct}" "Creature* ScGripToInterrupt(Player* bot, std::string& spell)" ScwGripToInterrupt)
extract_method("${sct}" "bool ScUntouchable(Unit* unit)" ScwUntouchable)
set(sca "${sc}/STONECOREActions.cpp")
extract_method("${sca}" "bool ScMovementAction::WalkEnd(StonecoreRules::Point const& to, StonecoreRules::Point& end)"
    ScwWalkEnd)
extract_method("${sca}" "bool ScMovementAction::MovePathed(StonecoreRules::Point const& to)" ScwMovePathed)
extract_method("${sca}" "bool ScLeaveHazardAction::Execute(Event /*event*/)" ScwLeaveHazard)
extract_method("${sca}" "bool ScLeaveHazardAction::StepLeastBad(" ScwStepLeastBad)
extract_method("${sca}" "bool ScReachAroundAction::Execute(Event /*event*/)" ScwReachAround)
extract_method("${sc}/STONECOREStrategy.cpp" "void CataDungeonStonecoreStrategy::AppendTargetExclusions("
    ScwTargetExclusions)
add_executable(stonecore_world_test StonecoreWorld.cpp)
target_include_directories(stonecore_world_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${sc}")
# Patch 0101: The Vortex Pinnacle's strategy (cata-vortex-pinnacle). Its pure rules, compiled from
# VORTEXPINNACLERules.h ...
set(vp "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/VORTEXPINNACLE")
add_executable(vortex_pinnacle_rules_test VortexPinnacleRules.cpp)
target_include_directories(vortex_pinnacle_rules_test PRIVATE "${vp}")
# ... the position multiplier, with where it predicts a stock follow or reach move ends ...
extract_method("${vp}/VORTEXPINNACLEMultipliers.cpp" "float VpPositionMultiplier::GetValue(" VpPositionMultiplier)
extract_method("${vp}/VORTEXPINNACLEMultipliers.cpp" "bool MoveEnd(" VpMoveEnd)
add_executable(vortex_pinnacle_position_multiplier_test VortexPinnaclePositionMultiplier.cpp)
target_include_directories(vortex_pinnacle_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${vp}")
# ... and the encounter wiring: the five hazard scans, the boss and the tank, the cache, the stop for a keep-out that
# just came up, the follow end, the star, the drag, the gale's shooter, the exclusions, the listener and the actions.
set(vpt "${vp}/VORTEXPINNACLETriggers.cpp")
extract_method("${vpt}" "VortexPinnacleRules::Point PointOf(WorldObject const*" VpwPointOfObject)
extract_method("${vpt}" "VortexPinnacleRules::Point PointOf(Position const&" VpwPointOfPosition)
extract_method("${vpt}" "bool FirstReport(" VpwFirstReport)
extract_method("${vpt}" "float EffectRadius(" VpwEffectRadius)
extract_method("${vpt}" "float SpellRadius(" VpwSpellRadius)
extract_method("${vpt}" "float EffectValue(" VpwEffectValue)
extract_method("${vpt}" "float TriggeredRadius(" VpwTriggeredRadius)
extract_method("${vpt}" "float ConeArc(" VpwConeArc)
extract_method("${vpt}" "bool Casting(" VpwCasting)
extract_method("${vpt}" "bool MidCast(" VpwMidCast)
extract_method("${vpt}" "std::pair<uint32, uint64> SharedKey(" VpwSharedKey)
extract_method("${vpt}" "VortexPinnacleRules::Point AimOf(" VpwAimOf)
extract_method("${vpt}" "VortexPinnacleRules::Zone VortexZone(" VpwVortexZone)
extract_method("${vpt}" "bool StormsEdgeNow(" VpwStormsEdgeNow)
extract_method("${vpt}" "void ErtanHazards(" VpwErtanHazards)
extract_method("${vpt}" "void AltairusHazards(" VpwAltairusHazards)
extract_method("${vpt}" "void AsaadHazards(" VpwAsaadHazards)
extract_method("${vpt}" "void DragonHazards(" VpwDragonHazards)
extract_method("${vpt}" "void GaleHazards(" VpwGaleHazards)
extract_method("${vpt}" "bool GaleShot(" VpwGaleShots)
extract_method("${vpt}" "std::string ReadyShot(" VpwReadyShot)
extract_method("${vpt}" "Creature* VpBoss(" VpwBoss)
extract_method("${vpt}" "bool VpTank(" VpwTank)
extract_method("${vpt}" "VortexPinnacleRules::Hazards VpLiveHazards(" VpwLiveHazards)
extract_method("${vpt}" "VortexPinnacleRules::Hazards VpHazardsNow(" VpwHazardsNow)
extract_method("${vpt}" "bool VpInHazard(" VpwInHazard)
extract_method("${vpt}" "bool VpStopsForHazard(" VpwStopsForHazard)
extract_method("${vpt}" "uint64 VpHazardKey(" VpwHazardKey)
extract_method("${vpt}" "bool VpFollowEnd(" VpwFollowEnd)
extract_method("${vpt}" "Creature* VpStarToAttack(" VpwStarToAttack)
extract_method("${vpt}" "bool VpDragSpot(" VpwDragSpot)
extract_method("${vpt}" "Creature* VpGaleToShoot(" VpwGaleToShoot)
extract_method("${vpt}" "void VpNoteGaleShot(" VpwNoteGaleShot)
set(vpa "${vp}/VORTEXPINNACLEActions.cpp")
extract_method("${vpa}" "bool VpMovementAction::WalkEnd(" VpwWalkEnd)
extract_method("${vpa}" "bool VpMovementAction::MovePathed(" VpwMovePathed)
extract_method("${vpa}" "bool VpLeaveHazardAction::Execute(" VpwLeaveHazard)
extract_method("${vpa}" "bool VpLeaveHazardAction::StepLeastBad(" VpwStepLeastBad)
extract_method("${vpa}" "bool VpDragDragonAction::Execute(" VpwDragDragon)
extract_method("${vpa}" "bool VpAttackSkyfallStarAction::Execute(" VpwAttackStar)
extract_method("${vpa}" "bool VpShootGaleAction::Execute(" VpwShootGale)
extract_method("${vp}/VORTEXPINNACLEStrategy.cpp" "void CataDungeonVortexPinnacleStrategy::AppendTargetExclusions("
    VpwTargetExclusions)
extract_method("${vp}/VORTEXPINNACLEScripts.cpp" "class VpSpellListenerScript : public AllSpellScript" VpwListener)
add_executable(vortex_pinnacle_world_test VortexPinnacleWorld.cpp)
target_include_directories(vortex_pinnacle_world_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${vp}")
# Patch 0103: "invalid target" yields to an encounter's forced target, so Ghur'sha's enslaved member stays the target.
set(values "${PLAYERBOTS_SOURCE}/src/Ai/Base/Value")
extract_method("${values}/PvpValues.cpp" "bool IsUnavailableCombatTarget(Player const* player, Unit const* target)"
    ForcedUnavailable)
extract_method("${values}/AttackersValue.cpp" "bool AttackersValue::IsPossibleTarget(" ForcedPossibleTarget)
extract_method("${values}/AttackersValue.cpp" "bool AttackersValue::IsValidTarget(" ForcedValidTarget)
extract_method("${values}/InvalidTargetValue.cpp" "bool InvalidTargetValue::Calculate()" ForcedInvalidTarget)
add_executable(invalid_target_forced_test InvalidTargetForced.cpp)
target_include_directories(invalid_target_forced_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# ... the value that asks the strategies, and the answer Throne of the Tides' strategy gives it ...
extract_method("${values}/TargetValue.cpp" "Unit* EncounterForcedTargetValue::Calculate()" ForcedValue)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp" "bool Attackable(Player* bot, Unit* unit)"
    ForcedAttackable)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTTriggers.cpp" "Player* TottEnslavedMember(Player* bot)"
    ForcedTottEnslavedMember)
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTStrategy.cpp"
    "Unit* CataDungeonTottStrategy::GetForcedTarget()" ForcedTottStrategy)
add_executable(tott_forced_member_test TottForcedMember.cpp)
target_include_directories(tott_forced_member_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
# ... and the wiring between them. A value nobody registers, or a flag an engine never collects, leaves the rule off
# with nothing said.
function(require_text source text)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${source}")
    file(READ "${source}" content)
    string(FIND "${content}" "${text}" at)
    if(at LESS 0)
        message(FATAL_ERROR "Missing from ${source}: ${text}")
    endif()
endfunction()
require_text("${PLAYERBOTS_SOURCE}/src/Ai/Base/ValueContext.h"
    "creators[\"encounter forced target\"] = &ValueContext::encounter_forced_target;")
# No check interval behind the name: the value is worked out anew on every read.
require_text("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TargetValue.h"
    "const name = \"encounter forced target\")\n        : UnitCalculatedValue(botAI, name)\n")
foreach(engine Engine ReactionEngine)
    require_text("${PLAYERBOTS_SOURCE}/src/Bot/Engine/${engine}.cpp"
        "hasForcedTarget |= strategy->HasForcedTarget();")
endforeach()
require_text("${PLAYERBOTS_SOURCE}/src/Bot/PlayerbotAI.cpp" "engines[BOT_STATE_COMBAT]->HasForcedTarget()")
# Patch 0119's flag, without which no bot that already sits is ever asked.
require_text("${PLAYERBOTS_SOURCE}/src/Bot/Engine/Engine.cpp" "mayEndRest |= strategy->MayEndRest();")
require_text("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT/TOTTStrategy.h"
    "bool HasForcedTarget() const override { return true; }")
# Patch 0121: the two actions that follow a leader carry its mark, down to a lift too.
foreach(follow FollowActions ChatShortcutActions)
    require_text("${PLAYERBOTS_SOURCE}/src/Ai/Base/Actions/${follow}.h"
        "bool FollowsLeaderDown() const override { return true; }")
endforeach()
# Patch 0108's switch is on unless the config says otherwise: a config from before the patch doesn't have it.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcSkullcrackerKeepRunning = SwitchOption(\"Playerbots.BrcSkullcrackerKeepRunning\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcSkullcrackerKeepRunning = 1\n")
# ... and patch 0109's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcSkullcrackerQuickestWay = SwitchOption(\"Playerbots.BrcSkullcrackerQuickestWay\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcSkullcrackerQuickestWay = 1\n")
# ... and patch 0112's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcSpareKneelingZealots = SwitchOption(\"Playerbots.BrcSpareKneelingZealots\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcSpareKneelingZealots = 1\n")
# ... and patch 0127's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcKarshFirst = SwitchOption(\"Playerbots.BrcKarshFirst\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcKarshFirst = 1\n")
# ... and patch 0128's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcKarshPath = SwitchOption(\"Playerbots.BrcKarshPath\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcKarshPath = 1\n")
# Its list only holds while stock's own picks pass the list on: a tank's, a damage dealer's, and an area pick.
require_text("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TankTargetValue.cpp"
    "exclusions = GatherStrategyTargetExclusions(botAI, TargetValueExclusionType::TankTarget);")
require_text("${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/TankTargetValue.cpp"
    "FindTankTargetSmartStrategy strategy(botAI);\n    return FindTarget(&strategy, exclusions);")
foreach(pick Tank Dps)
    file(READ "${PLAYERBOTS_SOURCE}/src/Ai/Base/Value/${pick}TargetValue.cpp" content)
    if(content MATCHES "FindTarget\\(&strategy\\)")
        message(FATAL_ERROR "A pick in ${pick}TargetValue.cpp asks no strategy which units are no target")
    endif()
endforeach()
# So is patch 0114's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcBeautySpreadNearTank = SwitchOption(\"Playerbots.BrcBeautySpreadNearTank\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcBeautySpreadNearTank = 1\n")
# ... and patch 0115's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcSkullcrackerDefenses = SwitchOption(\"Playerbots.BrcSkullcrackerDefenses\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcSkullcrackerDefenses = 1\n")
# And patch 0116's.
require_text("${PLAYERBOTS_SOURCE}/src/PlayerbotAIConfig.cpp"
    "BrcChainHealer = SwitchOption(\"Playerbots.BrcChainHealer\", true);")
require_text("${PLAYERBOTS_SOURCE}/conf/playerbots.conf.dist" "\nPlayerbots.BrcChainHealer = 1\n")
# Patch 0107: a bot follows its master through a portal. The decision itself is tested in the module (tests/).
set(base "${PLAYERBOTS_SOURCE}/src/Ai/Base")
extract_method("${base}/Trigger/WorldPacketTrigger.h" "class AreaTriggerPacketTrigger : public WorldPacketTrigger"
    PortalPacketClass)
extract_method("${base}/Trigger/WorldPacketTrigger.cpp" "void AreaTriggerPacketTrigger::ExternalEvent(" PortalPacketEvent)
extract_method("${base}/Trigger/WorldPacketTrigger.cpp" "void AreaTriggerPacketTrigger::Reset()" PortalPacketReset)
extract_method("${base}/Strategy/WorldPacketHandlerStrategy.cpp" "void WorldPacketHandlerStrategy::InitTriggers("
    PortalStrategy)
extract_method("${base}/Actions/AreaTriggerAction.cpp" "void LogPortalEnd(" PortalLogEnd)
# Patch 0129: one that only a script opens.
extract_method("${base}/Actions/AreaTriggerAction.cpp" "bool ScriptTookMaster(" PortalScriptTookMaster)
extract_method("${base}/Actions/AreaTriggerAction.cpp" "uint32 PortalAction::WalkTo(" PortalWalkTo)
extract_method("${base}/Actions/AreaTriggerAction.cpp" "bool ReachAreaTriggerAction::Execute(Event event)" PortalReach)
extract_method("${base}/Actions/AreaTriggerAction.cpp" "bool AreaTriggerAction::Execute(Event /*event*/)" PortalUse)
extract_method("${base}/Trigger/WithinAreaTrigger.cpp" "bool WithinAreaTrigger::IsActive()" PortalTrigger)
extract_method("${base}/Actions/FoodActions.cpp" "bool UseItemAction::WalksToPortal()" PortalWalks)
extract_method("${base}/Actions/FoodActions.cpp" "bool DrinkAction::isUseful()" PortalDrink)
extract_method("${base}/Actions/FoodActions.cpp" "bool EatAction::isUseful()" PortalEat)
extract_method("${base}/Actions/TeleportAction.cpp" "bool TeleportAction::Execute(Event /*event*/)" PortalTeleport)
# Whether the bot stands in the trigger is the core's to say, asked as its own handler asks. No second box check.
file(STRINGS "${base}/Actions/AreaTriggerAction.cpp" portal_asks REGEX "IsInAreaTriggerRadius\\(at, 0\\.0f\\)")
list(LENGTH portal_asks portal_ask_count)
file(STRINGS "${base}/Actions/AreaTriggerAction.cpp" portal_box REGEX "(->|\\.)(radius|length|width|height|orientation)")
file(STRINGS "${base}/Trigger/WithinAreaTrigger.cpp" portal_old_box REGEX "(->|\\.)(radius|length|width|height|orientation)")
if(NOT portal_ask_count EQUAL 1 OR portal_box OR portal_old_box)
    message(FATAL_ERROR "The portal's box is the core's alone: ${portal_asks} ${portal_box} ${portal_old_box}")
endif()
# The strategy's nodes run in the test; what its names stand for is only read here.
require_text("${base}/WorldPacketTriggerContext.h"
    "creators[\"area trigger\"] = &WorldPacketTriggerContext::area_trigger;")
require_text("${base}/WorldPacketTriggerContext.h"
    "* area_trigger(PlayerbotAI* botAI) { return new AreaTriggerPacketTrigger(botAI); }")
require_text("${base}/WorldPacketTriggerContext.h"
    "creators[\"within area trigger\"] = &WorldPacketTriggerContext::within_area_trigger;")
require_text("${base}/WorldPacketTriggerContext.h"
    "* within_area_trigger(PlayerbotAI* botAI) { return new WithinAreaTrigger(botAI); }")
require_text("${base}/WorldPacketActionContext.h"
    "creators[\"area trigger\"] = &WorldPacketActionContext::area_trigger;")
require_text("${base}/WorldPacketActionContext.h"
    "creators[\"reach area trigger\"] = &WorldPacketActionContext::reach_area_trigger;")
# mod-leeroy's script says where its teleporters lead, so its own rule is compiled in and asked.
set(leeroy_lib "${CMAKE_CURRENT_SOURCE_DIR}/../../../modules/mod-leeroy/src/Lib")
add_executable(portal_wiring_test PortalWiring.cpp "${leeroy_lib}/LeeroyStonecorePolicy.cpp")
target_include_directories(portal_wiring_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${base}/Util" "${leeroy_lib}")
enable_testing()
add_test(NAME config_switch_test COMMAND config_switch_test)
add_test(NAME rocket_pack_test COMMAND rocket_pack_test)
add_test(NAME hazard_exit_tick_test COMMAND hazard_exit_tick_test)
add_test(NAME level_up_upkeep_test COMMAND level_up_upkeep_test)
add_test(NAME rpg_travel_give_up_test COMMAND rpg_travel_give_up_test)
add_test(NAME rpg_pvp_stuck_test COMMAND rpg_pvp_stuck_test)
add_test(NAME add_bot_connected_test COMMAND add_bot_connected_test)
add_test(NAME equipment_level_cap_test COMMAND equipment_level_cap_test)
add_test(NAME bot_petition_sign_test COMMAND bot_petition_sign_test)
add_test(NAME ready_check_answer_test COMMAND ready_check_answer_test)
add_test(NAME brc_rules_test COMMAND brc_rules_test)
add_test(NAME brc_healer_guard_test COMMAND brc_healer_guard_test)
add_test(NAME brc_position_multiplier_test COMMAND brc_position_multiplier_test)
add_test(NAME brc_action_names_test COMMAND brc_action_names_test)
add_test(NAME brc_chain_wiring_test COMMAND brc_chain_wiring_test)
add_test(NAME brc_chain_burst_test COMMAND brc_chain_burst_test)
add_test(NAME brc_chain_healer_test COMMAND brc_chain_healer_test)
add_test(NAME brc_chain_healer_wiring_test COMMAND brc_chain_healer_wiring_test)
add_test(NAME brc_escape_wiring_test COMMAND brc_escape_wiring_test)
add_test(NAME brc_escape_priority_test COMMAND brc_escape_priority_test)
add_test(NAME brc_defenses_test COMMAND brc_defenses_test)
add_test(NAME brc_defense_wiring_test COMMAND brc_defense_wiring_test)
add_test(NAME brc_beam_turns_test COMMAND brc_beam_turns_test)
add_test(NAME brc_beam_wiring_test COMMAND brc_beam_wiring_test)
add_test(NAME brc_karsh_wiring_test COMMAND brc_karsh_wiring_test)
add_test(NAME brc_karsh_path_test COMMAND brc_karsh_path_test)
add_test(NAME brc_zealot_wiring_test COMMAND brc_zealot_wiring_test)
add_test(NAME brc_karsh_first_test COMMAND brc_karsh_first_test)
add_test(NAME brc_beauty_spread_test COMMAND brc_beauty_spread_test)
add_test(NAME brc_beauty_wiring_test COMMAND brc_beauty_wiring_test)
add_test(NAME tott_rules_test COMMAND tott_rules_test)
add_test(NAME tott_position_multiplier_test COMMAND tott_position_multiplier_test)
add_test(NAME tott_target_multipliers_test COMMAND tott_target_multipliers_test)
add_test(NAME tott_elevator_test COMMAND tott_elevator_test)
add_test(NAME tott_rest_test COMMAND tott_rest_test)
add_test(NAME end_rest_test COMMAND end_rest_test)
add_test(NAME no_floor_test COMMAND no_floor_test)
add_test(NAME no_floor_door_test COMMAND no_floor_door_test)
add_test(NAME tott_stops_magic_test COMMAND tott_stops_magic_test)
add_test(NAME tott_steps_test COMMAND tott_steps_test)
add_test(NAME tott_ozumat_test COMMAND tott_ozumat_test)
add_test(NAME tott_shared_target_test COMMAND tott_shared_target_test)
add_test(NAME tott_nobody_to_hold_test COMMAND tott_nobody_to_hold_test)
add_test(NAME sota_plan_test COMMAND sota_plan_test)
add_test(NAME tjs_rules_test COMMAND tjs_rules_test)
add_test(NAME tjs_position_multiplier_test COMMAND tjs_position_multiplier_test)
add_test(NAME tjs_wash_away_test COMMAND tjs_wash_away_test)
add_test(NAME tjs_leave_hazard_test COMMAND tjs_leave_hazard_test)
add_test(NAME tjs_world_test COMMAND tjs_world_test)
add_test(NAME stonecore_rules_test COMMAND stonecore_rules_test)
add_test(NAME stonecore_position_multiplier_test COMMAND stonecore_position_multiplier_test)
add_test(NAME stonecore_bulwark_test COMMAND stonecore_bulwark_test)
add_test(NAME stonecore_world_test COMMAND stonecore_world_test)
add_test(NAME vortex_pinnacle_rules_test COMMAND vortex_pinnacle_rules_test)
add_test(NAME vortex_pinnacle_position_multiplier_test COMMAND vortex_pinnacle_position_multiplier_test)
add_test(NAME vortex_pinnacle_world_test COMMAND vortex_pinnacle_world_test)
add_test(NAME invalid_target_forced_test COMMAND invalid_target_forced_test)
add_test(NAME tott_forced_member_test COMMAND tott_forced_member_test)
add_test(NAME portal_wiring_test COMMAND portal_wiring_test)
