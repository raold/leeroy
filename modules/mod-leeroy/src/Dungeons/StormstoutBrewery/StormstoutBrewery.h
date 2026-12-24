// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red B2: a stub that breaks the absence rules of TestSbScripts.cpp and TestSbLicence.cpp on purpose, so each is seen
// to fail on its own rule. The tests read it as text; #if 0 keeps it out of the build. Green B replaces it.

#pragma once

#if 0
enum SbDoors
{
    GO_BREWERY_DOOR_A = 211135,
    GO_BREWERY_DOOR_B = 211137,
};
#endif
