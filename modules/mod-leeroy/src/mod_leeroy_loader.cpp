// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

void AddSC_leeroy_world();
void AddSC_leeroy_cast();
void AddSC_leeroy_events();
void AddSC_leeroy_guild_life();
void AddSC_leeroy_training();
void AddSC_leeroy_realm();
void AddSC_leeroy_queue_fence();
void AddSC_leeroy_raid_completion();
void AddSC_leeroy_pvp_standing();
void AddSC_leeroy_instance_map();
void AddSC_leeroy_owner_move();
void AddSC_leeroy_owner_flag();
void AddSC_leeroy_arena_signup();
void AddSC_leeroy_blackrock_caverns();
void AddSC_leeroy_throne_of_the_tides();
void AddSC_leeroy_temple_of_the_jade_serpent();
void AddSC_leeroy_stonecore();
void AddSC_leeroy_stormstout_brewery();

void Addmod_leeroyScripts()
{
    AddSC_leeroy_world();
    AddSC_leeroy_cast();
    AddSC_leeroy_events();
    AddSC_leeroy_guild_life();
    AddSC_leeroy_training();
    AddSC_leeroy_realm();
    AddSC_leeroy_queue_fence();
    AddSC_leeroy_raid_completion();
    AddSC_leeroy_pvp_standing();
    AddSC_leeroy_instance_map();
    AddSC_leeroy_owner_move();
    AddSC_leeroy_owner_flag();
    // After the realm and queue fences, which must see these packets first: hooks run in this order.
    AddSC_leeroy_arena_signup();
    AddSC_leeroy_blackrock_caverns();
    AddSC_leeroy_throne_of_the_tides();
    AddSC_leeroy_temple_of_the_jade_serpent();
    AddSC_leeroy_stonecore();
    AddSC_leeroy_stormstout_brewery();
}
