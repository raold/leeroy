// Patch 0130: who counts as a bot when a bot hears a line. Both functions come from the applied module; the sessions,
// the accounts and the bots' AI are game boundaries. Every failing check prints.
#include <cstdint>
#include <iostream>
#include <map>
#include <set>

using uint32 = std::uint32_t;

int failures = 0;
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "chat speaker regression: " << what << "\n";
    ++failures;
}

using ObjectGuid = std::uint64_t;
struct Player;
struct PlayerbotAI
{
    Player* master = nullptr;
    Player* GetMaster() { return master; }
};
struct Player
{
    PlayerbotAI* ai = nullptr;
};
PlayerbotAI* AiOf(Player* player) { return player ? player->ai : nullptr; }
#define GET_PLAYERBOT_AI(player) AiOf(player)

std::map<ObjectGuid, Player*> connected;
struct ObjectAccessor
{
    static Player* FindConnectedPlayer(ObjectGuid guid) { return connected.count(guid) ? connected[guid] : nullptr; }
};
struct PlayerbotAIConfig
{
    std::set<uint32> randomAccounts;
    bool IsInRandomAccountList(uint32 id) { return randomAccounts.count(id) != 0; }
} sPlayerbotAIConfig;

#include "ChatIsSelfBot.inc"
#include "ChatIsBotSpeaking.inc"

int main()
{
    constexpr uint32 Random = 7, Other = 8;
    constexpr ObjectGuid Speaker = 50, Gone = 51;
    sPlayerbotAIConfig.randomAccounts = { Random };
    Player speaker, person;
    PlayerbotAI ai;
    connected[Speaker] = &speaker;

    check(!IsBotSpeaking(Speaker, Other), "a person is none");
    check(IsBotSpeaking(Speaker, Random) && IsBotSpeaking(Gone, Random), "whoever is on a random bot's account is one");

    speaker.ai = &ai;
    check(IsBotSpeaking(Speaker, Other), "a bot on an account of another name is one");
    ai.master = &person;
    check(IsBotSpeaking(Speaker, Other), "one that follows a person as well");
    ai.master = &speaker;
    check(!IsBotSpeaking(Speaker, Other), "a person whose own character runs the AI is none");

    check(!IsBotSpeaking(Gone, Other), "nor is somebody who has left");
    if (failures)
        return 1;
    std::cout << "chat speaker ok\n";
    return 0;
}
