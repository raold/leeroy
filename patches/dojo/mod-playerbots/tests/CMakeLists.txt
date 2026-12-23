cmake_minimum_required(VERSION 3.16)
project(dojo_playerbots_patch_tests CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(PLAYERBOTS_SOURCE "" CACHE PATH "mod-playerbots checkout after applying the production series, then the dojo's")
set(brc "${PLAYERBOTS_SOURCE}/src/Ai/Dungeon/BRC")
if(NOT EXISTS "${brc}/BRCPlanHook.h")
    message(FATAL_ERROR "Set PLAYERBOTS_SOURCE to the checkout with the dojo series applied")
endif()
enable_testing()
find_package(Threads REQUIRED)

# Dojo patch 0005: a training observer hears each change of a bot's Corla beam or Karsh tank plan.
add_executable(brc_plan_hook_test BrcPlanHook.cpp)
target_include_directories(brc_plan_hook_test PRIVATE "${brc}")
target_link_libraries(brc_plan_hook_test PRIVATE Threads::Threads)
add_test(NAME brc_plan_hook_test COMMAND brc_plan_hook_test)

# ... and every place the module reads a plan notes it: both reads of the beam plan and both of Karsh's.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${brc}/BRCTriggers.cpp")
file(READ "${brc}/BRCTriggers.cpp" triggers)
string(REGEX MATCHALL "Noted\\(bot, BrcPlanHook::Kind::Beam, BeamEscape\\(bot, beams, to\\)\\)" beam_noted "${triggers}")
string(REGEX MATCHALL "Noted\\(bot, BrcPlanHook::Kind::Karsh, KarshTankPlan\\(bot, karsh, to\\)\\)" karsh_noted "${triggers}")
string(REGEX MATCHALL "(BeamEscape\\(bot, beams, to\\)|KarshTankPlan\\(bot, karsh, to\\))" reads "${triggers}")
list(LENGTH beam_noted beams)
list(LENGTH karsh_noted karshes)
list(LENGTH reads all_reads)
if(NOT beams EQUAL 2 OR NOT karshes EQUAL 2 OR NOT all_reads EQUAL 4)
    message(FATAL_ERROR "BRCTriggers.cpp must note every beam and Karsh plan it reads (beam ${beams}/2, Karsh ${karshes}/2, "
                        "reads ${all_reads}/4)")
endif()
# 0007: a bot's Skullcracker plan reads playerbots 0100's escape, so one with no checked way out is heard as NoPath.
string(REGEX MATCHALL "BrcSkullcrackerEscape\\(bot, romogg, to\\) == BrcRules::MovePlan::NoPath" skull_no_path
       "${triggers}")
list(LENGTH skull_no_path no_paths)
if(NOT no_paths EQUAL 1)
    message(FATAL_ERROR "BRCTriggers.cpp's Skullcracker plan must read 0100's escape for NoPath (${no_paths}/1)")
endif()
