// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red B2: a stub that breaks the absence rules of TestSbScripts.cpp and TestSbLicence.cpp on purpose, so each is seen
// to fail on its own rule. The tests read it as text; #if 0 keeps it out of the build. Green B replaces it.

#if 0
BossBoundaryData const boundaries =
{
    { DATA_OOK_OOK, RoomShape(kOokBoundary) },
    { DATA_OOK_OOK, RoomHeight(kOokBoundary) },
    { DATA_HOPTALLUS, RoomShape(kHoptallusBoundary) },
    { DATA_HOPTALLUS, RoomHeight(kHoptallusBoundary) },
    { DATA_YAN_ZHU, RoomShape(kYanZhuBoundary) },
    { DATA_YAN_ZHU, RoomHeight(kYanZhuBoundary) },
    { DATA_YAN_ZHU, RoomHeight(kOokBoundary) },
};

DoorData const doorData[] =
{
    { GO_OOK_EXIT_DOOR, DATA_OOK_OOK, DOOR_TYPE_PASSAGE },
    { GO_OOK_DOOR, DATA_OOK_OOK, DOOR_TYPE_PASSAGE },
    { GO_HOPTAL_ENTRANCE, DATA_HOPTALLUS, DOOR_TYPE_ROOM },
    { GO_INVIS_DOOR, DATA_HOPTALLUS, DOOR_TYPE_PASSAGE },
    { GO_YANJU_ENTRANCE, DATA_YAN_ZHU, DOOR_TYPE_ROOM },
    { GO_BREWERY_DOOR_A, DATA_HOPTALLUS, DOOR_TYPE_PASSAGE },
};

struct instance_stormstout_brewery : public InstanceScript
{
    std::string SaveString()
    {
        SetPersistentDataCount(3);
        StorePersistentData(0, (std::min)(GetPersistentData(0), 40u));
        SetBossState(DATA_OOK_OOK, SPECIAL);
        return GetSaveData();
    }

    Creature* OokOok() { return FindSpawn(5406020); }
};

void RegisterInstance()
{
}

void AddSC_leeroy_stormstout_brewery()
{
    Leeroy::Sb::RegisterInstance();
}
#endif
