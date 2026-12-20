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
    // Last: it handles a packet itself, so the realm and queue fences must see it first (hooks run in this order).
    AddSC_leeroy_arena_signup();
}
