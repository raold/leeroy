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
add_executable(rocket_pack_test RocketPack.cpp)
target_include_directories(rocket_pack_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(hazard_exit_tick_test HazardExitTick.cpp)
target_include_directories(hazard_exit_tick_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(rpg_travel_give_up_test RpgTravelGiveUp.cpp)
target_include_directories(rpg_travel_give_up_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(rpg_pvp_stuck_test RpgPvpStuck.cpp)
target_include_directories(rpg_pvp_stuck_test PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
# Patch 0072: the pure Strand of the Ancients planner, compiled whole; it may include only standard headers.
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
# Patch 0073: SotA bots get battleground + strand (Random BG resolved first), behind Playerbots.SotaTactics.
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
        message(FATAL_ERROR "sota_switch_gates_both_engines: the ${engine} engine must add strand once, directly under "
                            "if (bgType == BATTLEGROUND_SA && sPlayerbotAIConfig.SotaTactics), and test SotA nowhere "
                            "else (strand ${strand_count}, BATTLEGROUND_SA ${sa_count}, gated ${gated_count})")
    endif()
    # A Random BG that rolled SotA reads BATTLEGROUND_RB until GetBgTypeID(true) resolves it.
    string(REGEX MATCH "if \\(bgType == BATTLEGROUND_RB\\)[^;]*bgType = [^;]*GetBgTypeID\\(true\\);" rb_block "${body}")
    string(FIND "${body}" "BATTLEGROUND_SA" first_sa)
    set(rb_at -1)
    if(NOT rb_block STREQUAL "")
        string(FIND "${body}" "${rb_block}" rb_at)
    endif()
    if(rb_at LESS 0 OR first_sa LESS 0 OR NOT rb_at LESS first_sa)
        message(FATAL_ERROR "sota_rb_resolved_first: the ${engine} engine must set bgType from GetBgTypeID(true) for "
                            "BATTLEGROUND_RB before testing BATTLEGROUND_SA")
    endif()
endforeach()
# SotA's battleground strategy comes only with strand, under the switch; the upstream gate stays untouched.
if(NOT non_combat_engine MATCHES
   "\n *if \\(${sota_switch}\\)[ \n]*nonCombatEngine->addStrategiesNoInit\\(\"battleground\", \"strand\", nullptr\\);")
    message(FATAL_ERROR "sota_switch_gates_battleground: the non-combat engine must add battleground with strand under "
                        "if (bgType == BATTLEGROUND_SA && sPlayerbotAIConfig.SotaTactics)")
endif()
# SotA registers in its own contexts, each added to the shared lists; a commented-out line does not count.
function(sota_creators header)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${sota}/${header}")
    file(READ "${sota}/${header}" context_text)
    foreach(name IN LISTS ARGN)
        if(NOT context_text MATCHES "\n[^\n/]*creators\\[\"${name}\"\\] = &")
            message(FATAL_ERROR "sota_names_registered: ${header} must register creators[\"${name}\"]")
        endif()
    endforeach()
endfunction()
sota_creators(SotaStrategyContext.h "strand")
sota_creators(SotaValueContext.h "sota order" "sota state")
sota_creators(SotaTriggerContext.h "sota urgent" "sota order land" "sota order use" "sota order leave"
              "sota order board" "sota order hunt" "sota order crew" "sota reset" "sota order move")
foreach(kind Strategy Trigger Value)
    set(build "${PLAYERBOTS_SOURCE}/src/Bot/Engine/BuildShared${kind}Contexts.cpp")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${build}")
    file(READ "${build}" build_text)
    string(TOLOWER "${kind}" list_name)
    if(NOT build_text MATCHES "\n *${list_name}Contexts\\.Add\\(new Sota${kind}Context\\(\\)\\);")
        message(FATAL_ERROR "sota_names_registered: BuildShared${kind}Contexts.cpp must add Sota${kind}Context")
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
    message(FATAL_ERROR "sota_order_off_with_switch: SotaOrderValue::Calculate must return Sota::Order{} while "
                        "Playerbots.SotaTactics is 0, before SotaWorld::Get")
endif()
string(FIND "${order_value}" "bot->FindMap() != bg->FindBgMap()" bg_map)
if(bg_map LESS 0 OR NOT bg_map LESS world_get)
    message(FATAL_ERROR "sota_order_on_bg_map: SotaOrderValue::Calculate must call SotaWorld::Get only on the bg's map")
endif()
set(per_match "SotaBotState& state = context->GetValue<SotaBotState>\\(\"sota state\"\\)->RefGet\\(\\);[ \n]*")
string(APPEND per_match "if \\(bg->GetInstanceID\\(\\) != _instanceId\\)[ \n]*{[ \n]*state = SotaBotState{};[ \n]*")
string(APPEND per_match "_instanceId = bg->GetInstanceID\\(\\);[ \n]*}")
string(FIND "${order_value}" "state = SotaBotState{};" state_reset)
string(FIND "${order_value}" "Sota::Plan(" plan)
if(NOT order_value MATCHES "${per_match}" OR state_reset LESS 0 OR NOT state_reset LESS plan)
    message(FATAL_ERROR "sota_state_per_match: SotaOrderValue::Calculate must clear sota state when the bot's "
                        "battleground instance changes, before Sota::Plan")
endif()
set(record "Sota::Plan\\([^;]*state\\.attackersSeen\\);[^;]*if \\(!order\\.swap\\)[^;]*")
if(NOT order_value MATCHES "${record}state\\.attackersSeen = order\\.attackers;")
    message(FATAL_ERROR "sota_order_records_attackers: SotaOrderValue::Calculate must plan with state.attackersSeen "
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
    message(FATAL_ERROR "sota_tactics_case: BGTactics::Execute's switch (bgType) must have case BATTLEGROUND_SA: "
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
    message(FATAL_ERROR "sota_swap_above_combat: strand must run sota move at ACTION_EMERGENCY on sota reset, which "
                        "fires on order.swap or the switch at 0")
endif()
# Walks advance every tick, the warmups too ("bg waiting" is checked every 30 s): a trigger on the cached order for the
# acts sota move carries out (Sota::Walks, tested by T), checked every tick (no interval given to Trigger).
file(READ "${sota}/SotaTriggers.h" sota_triggers_h)
set(walk_node "\n *triggers\\.push_back\\(new TriggerNode\\(\"sota order move\", {NextAction\\(\"sota move\", ")
if(NOT strand_text MATCHES "${walk_node}ACTION_BG \\+ 1\\.0f\\)}\\)\\);"
   OR NOT sota_triggers_text MATCHES "bool IsWalk\\(Sota::Order const& order\\) { return Sota::Walks\\(order\\.act"
   OR NOT sota_triggers_h MATCHES ": Trigger\\(botAI, name\\), _predicate\\(predicate\\)")
    message(FATAL_ERROR "sota_walks_every_tick: strand must run sota move at ACTION_BG + 1 on sota order move, a "
                        "trigger checked every tick that fires on Sota::Walks(order.act)")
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
    message(FATAL_ERROR "sota_relic_opened_by_spell: SotaUseAction::Execute must cast SPELL_OPEN_RELIC (6247) after "
                        "IsAtInteractDistance(bot, spellInfo), count only an accepted cast, and send no "
                        "CMSG_GAMEOBJ_USE")
endif()
extract_method("${sota}/SotaWorld.cpp" "Battleground* BattlegroundOf(Player* bot)" SotaBattlegroundOf)
file(READ "${CMAKE_CURRENT_BINARY_DIR}/SotaBattlegroundOf.inc" battleground_of)
string(FIND "${sota_actions_text}" "GetBattleground()" actions_raw_bg)
if(NOT actions_raw_bg EQUAL -1 OR NOT battleground_of MATCHES "bot->FindMap\\(\\) == bg->FindBgMap\\(\\)")
    message(FATAL_ERROR "sota_actions_on_bg_map: SotaActions.cpp must take the battleground only from "
                        "SotaWorld::BattlegroundOf, which checks bot->FindMap() == bg->FindBgMap()")
endif()
enable_testing()
add_test(NAME rocket_pack_test COMMAND rocket_pack_test)
add_test(NAME hazard_exit_tick_test COMMAND hazard_exit_tick_test)
add_test(NAME rpg_travel_give_up_test COMMAND rpg_travel_give_up_test)
add_test(NAME rpg_pvp_stuck_test COMMAND rpg_pvp_stuck_test)
add_test(NAME sota_plan_test COMMAND sota_plan_test)
