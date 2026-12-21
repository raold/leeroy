// Game boundaries only. The RandomItemMgr lookups and BuildCacheEquipNew come from the applied module.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using uint8 = std::uint8_t;
using int32 = std::int32_t;
using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "equipment level cap regression: " << what << "\n";
    throw std::runtime_error(what);
}

#define DEFAULT_MAX_LEVEL 80
#define LOG_INFO(channel, ...) static_cast<void>(0)
uint32 getMSTime() { return 0; }
uint32 GetMSTimeDiffToNow(uint32) { return 0; }

enum ServerConfigs { CONFIG_MAX_PLAYER_LEVEL };
struct World
{
    uint32 maxPlayerLevel = 80;
    uint32 getIntConfig(ServerConfigs) const { return maxPlayerLevel; }
} world;
World* sWorld = &world;

struct
{
    uint32 RandomBotMaxLevel = 80;
    bool LimitGearExpansion = true;
} sPlayerbotAIConfig;

namespace Acore::Containers
{
template <class C>
auto SelectRandomContainerElement(C const& container) { return container.front(); }
}

enum InventoryType { INVTYPE_HEAD = 1 };
enum { ITEM_CLASS_WEAPON = 2, ITEM_CLASS_ARMOR = 4 };
enum { ITEM_QUALITY_EPIC = 4 };
enum EquipmentSlots { EQUIPMENT_SLOT_HEAD };
struct ItemTemplate
{
    uint32 ItemId;
    uint32 RequiredLevel;
    uint32 Class = ITEM_CLASS_ARMOR;
    uint32 Quality = ITEM_QUALITY_EPIC;
    uint32 InventoryType = INVTYPE_HEAD;
};
using ItemTemplateContainer = std::map<uint32, ItemTemplate>;

struct Quest
{
    int32 level;
    std::vector<uint32> RewardItemId;
    std::vector<uint32> RewardChoiceItemId;
    bool IsRepeatable() const { return false; }
    int32 GetQuestLevel() const { return level; }
    uint32 GetRequiredClasses() const { return 0; }
    uint32 GetRewItemsCount() const { return uint32(RewardItemId.size()); }
    uint32 GetRewChoiceItemsCount() const { return uint32(RewardChoiceItemId.size()); }
};
struct ObjectMgr
{
    ItemTemplateContainer items;
    std::map<uint32, Quest const*> quests;
    ItemTemplate const* GetItemTemplate(uint32 id) const
    {
        auto const itr = items.find(id);
        return itr == items.end() ? nullptr : &itr->second;
    }
    ItemTemplateContainer const* GetItemTemplateStore() const { return &items; }
    std::map<uint32, Quest const*> const& GetQuestTemplates() const { return quests; }
} objectMgr;
ObjectMgr* sObjectMgr = &objectMgr;

using RandomItemList = std::vector<uint32>;
struct RandomItemMgr
{
    RandomItemList const& GetEquipmentNew(uint32 level, InventoryType invType) const;
    uint32 GetAmmo(uint32 level, uint32 subClass) const;
    uint32 GetRandomPotion(uint32 level, uint32 effect) const;
    uint32 GetRandomFood(uint32 level, uint32 category) const;
    uint32 GetRandomTrade(uint32 level) const;
    uint32 NormalizeLevel(uint32 level) const;
    void BuildCacheEquipNew();

    static bool IsValidItem(ItemTemplate const*) { return true; }
    std::vector<EquipmentSlots> const* GetViableSlots(InventoryType) const { return &slots; }

    std::vector<EquipmentSlots> slots{EQUIPMENT_SLOT_HEAD};
    std::unordered_map<uint32, std::unordered_map<InventoryType, RandomItemList>> equipCacheNew;
    std::unordered_map<uint32, std::unordered_map<uint32, RandomItemList>> ammoCache;
    std::unordered_map<uint32, std::unordered_map<uint32, RandomItemList>> potionCache;
    std::unordered_map<uint32, std::unordered_map<uint32, RandomItemList>> foodCache;
    std::unordered_map<uint32, RandomItemList> tradeCache;
};

#include "EquipNormalizeLevel.inc"
#include "EquipGetEquipmentNew.inc"
#include "EquipGetAmmo.inc"
#include "EquipGetRandomPotion.inc"
#include "EquipGetRandomFood.inc"
#include "EquipGetRandomTrade.inc"
#include "EquipBuildCacheEquipNew.inc"

// An item's id is its required level, or 1000 + the quest level for a reward that has none of its own.
constexpr uint32 REWARD = 1000;
constexpr uint32 REWARD_OF_75_WEARABLE_AT_68 = 2000;

RandomItemMgr build(uint32 maxPlayerLevel)
{
    static Quest const at80{80, {REWARD + 80}, {}};
    static Quest const at85{85, {REWARD + 85}, {REWARD + 86}};
    static Quest const at91{91, {REWARD + 91}, {}};
    static Quest const at75{75, {REWARD_OF_75_WEARABLE_AT_68}, {}};

    world.maxPlayerLevel = maxPlayerLevel;
    objectMgr.items.clear();
    for (uint32 level = 60; level <= 95; ++level)
        objectMgr.items[level] = ItemTemplate{level, level};
    for (uint32 reward : {80, 85, 86, 91})
        objectMgr.items[REWARD + reward] = ItemTemplate{REWARD + reward, 0};
    objectMgr.items[REWARD_OF_75_WEARABLE_AT_68] = ItemTemplate{REWARD_OF_75_WEARABLE_AT_68, 68};
    objectMgr.quests = {{1, &at80}, {2, &at85}, {3, &at91}, {4, &at75}};

    RandomItemMgr mgr;
    mgr.BuildCacheEquipNew();
    // The consumable caches end at 80; the entries above it stand for anything a later build might put there.
    for (uint32 level : {80, 90})
    {
        mgr.ammoCache[level][0] = {level};
        mgr.potionCache[level][0] = {level};
        mgr.foodCache[(level - 1) / 10][0] = {level};
        mgr.tradeCache[(level - 1) / 10] = {level};
    }
    return mgr;
}

RandomItemList equipment(RandomItemMgr const& mgr, uint32 level)
{
    RandomItemList list = mgr.GetEquipmentNew(level, INVTYPE_HEAD);
    std::sort(list.begin(), list.end());
    return list;
}

void equipmentAsksForTheBotsOwnLevel()
{
    RandomItemMgr const mgr = build(90);
    check(equipment(mgr, 90) == RandomItemList{90}, "at 90, equipment must ask for 90");
    check(equipment(mgr, 95) == RandomItemList{90}, "equipment must stop at the server's level cap");
}

void consumablesStayAt80()
{
    RandomItemMgr const mgr = build(90);
    check(mgr.GetRandomFood(90, 0) == 80, "at 90, food must ask for 80");
    check(mgr.GetRandomPotion(90, 0) == 80, "at 90, potions must ask for 80");
    check(mgr.GetAmmo(90, 0) == 80, "at 90, ammo must ask for 80");
    check(mgr.GetRandomTrade(90) == 80, "at 90, trade goods must ask for 80");
}

void questRewardsFollowTheCap()
{
    RandomItemMgr const mgr = build(90);
    check(equipment(mgr, 85) == RandomItemList{85, REWARD + 85, REWARD + 86},
          "a level-85 quest's rewards must be offered at 85");
    for (uint32 level = 1; level <= 90; ++level)
        for (uint32 item : equipment(mgr, level))
            check(item != REWARD + 91, "a reward of a quest above the cap must never be offered");
}

// What a level-80 bot could pick from before the cap moved: its usual window, 80 down to 71.
void aLevel80BotPicksTheSameItems()
{
    RandomItemMgr const before = build(80);
    RandomItemMgr const after = build(90);
    check(equipment(before, 80) == RandomItemList{80, REWARD + 80}, "a level-80 bot's items at cap 80");
    for (uint32 level = 80; level > 70; --level)
        check(equipment(after, level) == equipment(before, level), "a level-80 bot must pick the same items at cap 90");
}

// Bots already past a cap of 80 keep asking for 80.
void aBotAboveTheCapAsksForTheCap()
{
    RandomItemMgr const mgr = build(80);
    check(equipment(mgr, 83) == equipment(mgr, 80), "at cap 80, a level-83 bot must ask for 80");
}

// A lower cap must not move a quest's reward down to the level on the item.
void aLowerCapKeepsQuestRewardsWhereTheyWere()
{
    RandomItemMgr const mgr = build(70);
    check(equipment(mgr, 68) == RandomItemList{68}, "at cap 70, a level-75 quest's reward must not be offered at 68");
}

int main()
{
    int failed = 0;
    for (auto test : {equipmentAsksForTheBotsOwnLevel, consumablesStayAt80, questRewardsFollowTheCap,
                      aLevel80BotPicksTheSameItems, aBotAboveTheCapAsksForTheCap,
                      aLowerCapKeepsQuestRewardsWhereTheyWere})
    {
        try
        {
            test();
        }
        catch (std::exception const&)
        {
            ++failed;
        }
    }
    std::cout << (failed ? "failed: " + std::to_string(failed) : std::string("equipment level cap tests passed")) << "\n";
    return failed;
}
