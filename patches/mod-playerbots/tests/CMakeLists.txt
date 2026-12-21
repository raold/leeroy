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
# Patch 0092: Blackrock Caverns' bot rules live in their own header.
add_executable(brc_rules_test BrcRules.cpp)
target_include_directories(brc_rules_test PRIVATE "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
# ... and the position multiplier holds stock moves on what its triggers say.
extract_method("${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC/BRCMultipliers.cpp"
    "float BrcPositionMultiplier::GetValue(Action* action)" BrcPositionMultiplier)
add_executable(brc_position_multiplier_test BrcPositionMultiplier.cpp)
target_include_directories(brc_position_multiplier_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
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
extract_method("${tott_triggers}" "bool TottHoldsByNeptulon(Player* bot)" TottHoldsByNeptulon)
extract_method("${tott_triggers}" "bool TottBackToNeptulon(Player* bot, Position& to)" TottBackToNeptulon)
add_executable(tott_ozumat_test TottOzumat.cpp)
target_include_directories(tott_ozumat_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/TOTT")
enable_testing()
add_test(NAME rocket_pack_test COMMAND rocket_pack_test)
add_test(NAME hazard_exit_tick_test COMMAND hazard_exit_tick_test)
add_test(NAME level_up_upkeep_test COMMAND level_up_upkeep_test)
add_test(NAME rpg_travel_give_up_test COMMAND rpg_travel_give_up_test)
add_test(NAME rpg_pvp_stuck_test COMMAND rpg_pvp_stuck_test)
add_test(NAME add_bot_connected_test COMMAND add_bot_connected_test)
add_test(NAME equipment_level_cap_test COMMAND equipment_level_cap_test)
add_test(NAME bot_petition_sign_test COMMAND bot_petition_sign_test)
add_test(NAME brc_rules_test COMMAND brc_rules_test)
add_test(NAME brc_position_multiplier_test COMMAND brc_position_multiplier_test)
add_test(NAME tott_rules_test COMMAND tott_rules_test)
add_test(NAME tott_position_multiplier_test COMMAND tott_position_multiplier_test)
add_test(NAME tott_target_multipliers_test COMMAND tott_target_multipliers_test)
add_test(NAME tott_elevator_test COMMAND tott_elevator_test)
add_test(NAME tott_stops_magic_test COMMAND tott_stops_magic_test)
add_test(NAME tott_steps_test COMMAND tott_steps_test)
add_test(NAME tott_ozumat_test COMMAND tott_ozumat_test)
