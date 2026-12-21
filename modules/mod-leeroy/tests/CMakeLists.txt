# This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

cmake_minimum_required(VERSION 3.16)
project(leeroy_tests CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

file(GLOB LEEROY_TEST_SOURCES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/*.cpp")
file(GLOB LEEROY_LIB_SOURCES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/../src/Lib/*.cpp")

add_executable(leeroy_tests ${LEEROY_TEST_SOURCES} ${LEEROY_LIB_SOURCES})

# Compile the actual Mimiron reconciliation against a strict persistence fake.
set(completion_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/LeeroyRaidCompletion.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${completion_source}")
file(READ "${completion_source}" completion_text)
string(FIND "${completion_text}" "namespace Leeroy::RaidCompletion" completion_begin)
string(SUBSTRING "${completion_text}" ${completion_begin} -1 completion_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/RaidCompletion.inc" "${completion_body}")

# Compile the actual PvP standing service against strict database, player and script fakes. Only the core
# boundary above its namespace (player lookups, the steady clock) and its includes are replaced.
set(standing_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/PvpStanding.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${standing_source}")
file(READ "${standing_source}" standing_text)
string(FIND "${standing_text}" "namespace Leeroy::Guild" standing_begin)
string(FIND "${standing_text}" "void AddSC_leeroy_pvp_standing()" standing_end)
math(EXPR standing_size "${standing_end}-${standing_begin}")
string(SUBSTRING "${standing_text}" ${standing_begin} ${standing_size} standing_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/PvpStanding.inc" "${standing_body}")
# Compile the actual instance-map feed against fakes that refuse reads of players on another map.
set(instance_map_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/LeeroyInstanceMap.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${instance_map_source}")
file(READ "${instance_map_source}" instance_map_text)
string(FIND "${instance_map_text}" "namespace Leeroy::InstanceMap" instance_map_begin)
string(SUBSTRING "${instance_map_text}" ${instance_map_begin} -1 instance_map_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/InstanceMap.inc" "${instance_map_body}")

# Run the actual arena sign-up packet hook against a fake world, opcode table and handler.
set(arena_signup_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/LeeroyArenaSignup.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${arena_signup_source}")
file(READ "${arena_signup_source}" arena_signup_text)
string(FIND "${arena_signup_text}" "namespace\n{" arena_signup_begin)
string(FIND "${arena_signup_text}" "void AddSC_leeroy_arena_signup()" arena_signup_end)
math(EXPR arena_signup_size "${arena_signup_end}-${arena_signup_begin}")
string(SUBSTRING "${arena_signup_text}" ${arena_signup_begin} ${arena_signup_size} arena_signup_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/ArenaSignup.inc" "${arena_signup_body}")

# Exercise the actual damage hook with strict unit/ownership boundaries.
set(hazard_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/HazardJob.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${hazard_source}")
file(READ "${hazard_source}" hazard_text)
string(FIND "${hazard_text}" "struct PoisonRoutes" hazard_begin)
string(FIND "${hazard_text}" "// Map threads: each member's last answer" hazard_end)
math(EXPR hazard_size "${hazard_end}-${hazard_begin}")
string(SUBSTRING "${hazard_text}" ${hazard_begin} ${hazard_size} hazard_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/HazardTelemetry.inc" "${hazard_body}")

# Exercise the actual per-connection table admission, including its capacity and reset.
set(mechanic_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/MechanicJob.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${mechanic_source}")
file(READ "${mechanic_source}" mechanic_text)
string(FIND "${mechanic_text}" "void RegisterMechanicsHandler()" mechanic_begin)
string(SUBSTRING "${mechanic_text}" ${mechanic_begin} -1 mechanic_tail)
string(FIND "${mechanic_tail}" "\nnamespace" mechanic_size)
string(SUBSTRING "${mechanic_tail}" 0 ${mechanic_size} mechanic_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MechanicTables.inc" "${mechanic_body}")

# Run the real journal, restore, commands and tick: everything in LevelFollow.cpp but the command table. The database
# commits its transactions later, as the core's does.
set(level_follow_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/LevelFollow.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${level_follow_source}")
file(READ "${level_follow_source}" level_follow_text)
foreach(part Rule Commands)
    if(part STREQUAL "Rule")
        set(part_start "constexpr std::uint32_t kPassMs")
        set(part_end "std::string NameOf(")
    else()
        set(part_start "static bool HandleList(")
        set(part_end "void AddLevelFollowScripts()")
    endif()
    string(FIND "${level_follow_text}" "${part_start}" part_begin)
    string(FIND "${level_follow_text}" "${part_end}" part_finish)
    math(EXPR part_size "${part_finish}-${part_begin}")
    string(SUBSTRING "${level_follow_text}" ${part_begin} ${part_size} part_body)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/LevelFollow${part}.inc" "${part_body}")
endforeach()

# Exercise the production loot receipt adapter with delayed database/bridge boundaries.
set(loot_receipt_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/LootReceipts.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${loot_receipt_source}")
file(READ "${loot_receipt_source}" loot_receipt_text)
string(FIND "${loot_receipt_text}" "namespace Leeroy::Guild" loot_receipt_begin)
string(SUBSTRING "${loot_receipt_text}" ${loot_receipt_begin} -1 loot_receipt_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/LootReceipts.inc" "${loot_receipt_body}")

# Compile the real receipt adapter against delayed database/game boundary fakes.
# Only its AzerothCore includes are replaced; changes to the implementation must
# exercise these tests, and synchronous database calls cannot compile in the fake.
foreach(part h cpp)
    set(receipt_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/MemberDungeonReceipts.${part}")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${receipt_source}")
    file(READ "${receipt_source}" receipt_text)
    string(FIND "${receipt_text}" "namespace Leeroy::Guild" receipt_begin)
    string(SUBSTRING "${receipt_text}" ${receipt_begin} -1 receipt_body)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MemberDungeonReceipts.${part}.inc" "${receipt_body}")
endforeach()
set(raid_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Guild/OfflineRaidJob.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${raid_source}")
file(READ "${raid_source}" raid_text)
string(FIND "${raid_text}" "void DesignateRaidTank(" tank_begin)
string(FIND "${raid_text}" "void Grouping(Job& job)" tank_end)
math(EXPR tank_size "${tank_end}-${tank_begin}")
string(SUBSTRING "${raid_text}" ${tank_begin} ${tank_size} tank_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/OfflineRaidTank.inc" "${tank_body}")
string(FIND "${raid_text}" "bool Checkpoint(Job& job" checkpoint_begin)
string(FIND "${raid_text}" "void SetupFailure(Job& job" checkpoint_end)
math(EXPR checkpoint_size "${checkpoint_end}-${checkpoint_begin}")
string(SUBSTRING "${raid_text}" ${checkpoint_begin} ${checkpoint_size} checkpoint_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MemberDungeonCheckpoint.inc" "${checkpoint_body}")
foreach(part Admission Replay Stop Tick Disable)
    if(part STREQUAL "Admission")
        set(part_start "bool AwaitDungeonPersistence(Job& job)")
        set(part_end "bool Checkpoint(Job& job")
    elseif(part STREQUAL "Replay")
        set(part_start "std::optional<LeeroyCommandResult> MemberDungeonStartReplay(")
        set(part_end "LeeroyCommandResult StartRaidJob(")
    elseif(part STREQUAL "Stop")
        set(part_start "void Stop(Job& job")
        set(part_end "bool AwaitDungeonPersistence(Job& job)")
    elseif(part STREQUAL "Tick")
        set(part_start "void TickOfflineRaid(")
        set(part_end "std::string MemberDungeonFor(")
    else()
        set(part_start "void DisableOwnedRun(Job& job)")
        set(part_end "bool RestoreWaitOverride(Job& job)")
    endif()
    string(FIND "${raid_text}" "${part_start}" part_begin)
    string(FIND "${raid_text}" "${part_end}" part_finish)
    math(EXPR part_size "${part_finish}-${part_begin}")
    string(SUBSTRING "${raid_text}" ${part_begin} ${part_size} part_body)
    file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MemberDungeon${part}.inc" "${part_body}")
endforeach()
# Which heroic the owner's add may wait for: from MemberDungeonFor to the dojo-only block after it.
string(FIND "${raid_text}" "std::string MemberDungeonFor(" handoff_begin)
string(SUBSTRING "${raid_text}" ${handoff_begin} -1 handoff_rest)
string(FIND "${handoff_rest}" "#if defined(DOJO_OFFLINE_ACCEPTANCE)" handoff_size)
string(SUBSTRING "${handoff_rest}" 0 ${handoff_size} handoff_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MemberDungeonHandoff.inc" "${handoff_body}")
set(command_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/LeeroyCommands.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${command_source}")
file(READ "${command_source}" command_text)
string(FIND "${command_text}" "std::string ExecuteExtension(" command_begin)
string(FIND "${command_text}" "ObjectGuid PlayerGuid(" command_end)
math(EXPR command_size "${command_end}-${command_begin}")
string(SUBSTRING "${command_text}" ${command_begin} ${command_size} command_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/MemberDungeonDispatch.inc" "${command_body}")

# Exercise the actual send boundary, with only game objects/transports faked.
string(FIND "${command_text}" "std::string_view ExecuteSay(" say_begin)
string(FIND "${command_text}" "// Runs inside the caller's LeeroyBridgeSpeech;" say_end)
math(EXPR say_size "${say_end}-${say_begin}")
string(SUBSTRING "${command_text}" ${say_begin} ${say_size} say_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/ExecuteSay.inc" "${say_body}")

# Exercise the production mail commit/readback lane with delayed database boundaries.
set(mail_source "${CMAKE_CURRENT_SOURCE_DIR}/../src/Realm/RealmMail.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${mail_source}")
file(READ "${mail_source}" mail_text)
string(FIND "${mail_text}" "void CommitMail(" mail_begin)
string(FIND "${mail_text}" "RealmStep Send(" mail_end)
math(EXPR mail_size "${mail_end}-${mail_begin}")
string(SUBSTRING "${mail_text}" ${mail_begin} ${mail_size} mail_body)
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/RealmMailCommit.inc" "${mail_body}")

target_include_directories(leeroy_tests PRIVATE
    "${CMAKE_CURRENT_BINARY_DIR}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../src/Lib"
    "${CMAKE_CURRENT_SOURCE_DIR}/../deps")

set(LEEROY_BOOST_INCLUDE_DIR "" CACHE PATH "Boost include directory (for boost.asio)")
if (LEEROY_BOOST_INCLUDE_DIR)
    target_include_directories(leeroy_tests SYSTEM PRIVATE "${LEEROY_BOOST_INCLUDE_DIR}")
endif()

target_compile_definitions(leeroy_tests PRIVATE BOOST_ASIO_NO_DEPRECATED)
target_compile_definitions(leeroy_tests PRIVATE LEEROY_TEST_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/fixtures")
target_compile_definitions(leeroy_tests PRIVATE LEEROY_SOURCE="${CMAKE_CURRENT_SOURCE_DIR}/../src")

find_package(Threads REQUIRED)
target_link_libraries(leeroy_tests PRIVATE Threads::Threads)

if (WIN32)
    target_compile_definitions(leeroy_tests PRIVATE _WIN32_WINNT=0x0A00)
    target_link_libraries(leeroy_tests PRIVATE ws2_32 mswsock)
endif()

if (MSVC)
    target_compile_options(leeroy_tests PRIVATE /utf-8 /W4 /permissive- /EHsc)
else()
    target_compile_options(leeroy_tests PRIVATE -Wall -Wextra)
endif()

enable_testing()
add_test(NAME leeroy_tests COMMAND leeroy_tests)
