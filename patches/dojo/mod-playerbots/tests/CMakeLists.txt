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

# ... and every place the module reads a plan notes it: both reads of the beam plan and both of Karsh's. The escape is
# read inside the beam plan alone (0105), so nobody reads it unheard.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${brc}/BRCTriggers.cpp")
file(READ "${brc}/BRCTriggers.cpp" triggers)
string(REGEX MATCHALL "Noted\\(bot, BrcPlanHook::Kind::Beam, BeamLeavePlan\\(bot, beams, order, to\\)\\)" beam_noted
       "${triggers}")
string(REGEX MATCHALL "Noted\\(bot, BrcPlanHook::Kind::Karsh, KarshTankPlan\\(bot, karsh, to\\)\\)" karsh_noted "${triggers}")
string(REGEX MATCHALL "(BeamLeavePlan\\(bot, beams, order, to\\)|KarshTankPlan\\(bot, karsh, to\\))" reads
       "${triggers}")
string(REGEX MATCHALL "BeamEscape\\(bot, beams, to\\)" escape_reads "${triggers}")
list(LENGTH beam_noted beams)
list(LENGTH karsh_noted karshes)
list(LENGTH reads all_reads)
list(LENGTH escape_reads escapes)
if(NOT beams EQUAL 2 OR NOT karshes EQUAL 2 OR NOT all_reads EQUAL 4 OR NOT escapes EQUAL 1)
    message(FATAL_ERROR "BRCTriggers.cpp must note every beam and Karsh plan it reads (beam ${beams}/2, Karsh ${karshes}/2, "
                        "reads ${all_reads}/4, escapes ${escapes}/1)")
endif()
# 0007: a bot's Skullcracker plan reads playerbots 0100's escape, so one searched with no checked way out is heard as
# NoPath and one never searched in the cast as Unsearched; Stay, within a yard of its spot, is heard as Go. The
# patterns stop short of each statement's ";": a match holding one would count as two list items.
string(REGEX MATCHALL "BrcRules::MovePlan const escape = BrcSkullcrackerEscape\\(bot, romogg, to\\)" skull_reads
       "${triggers}")
string(REGEX MATCHALL "plan = escape == BrcRules::MovePlan::Stay \\? BrcRules::MovePlan::Go : escape" skull_heard
       "${triggers}")
list(LENGTH skull_reads skull_read)
list(LENGTH skull_heard skull_hears)
if(NOT skull_read EQUAL 1 OR NOT skull_hears EQUAL 1)
    message(FATAL_ERROR "BRCTriggers.cpp's Skullcracker plan must read 0100's escape as heard (${skull_read}/1, "
                        "${skull_hears}/1)")
endif()
