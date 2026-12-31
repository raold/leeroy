-- The items of Stormstout Brewery. Written by modules/mod-leeroy/tools/level90_items.py from stormstout_brewery.json:
-- change those, not this file. The client needs the item_dbc rows in its own Item.dbc.
-- Never delete these rows once somebody owns one of the items; stop the loot instead.

REPLACE INTO `item_dbc` (`ID`, `ClassID`, `SubclassID`, `Sound_Override_Subclassid`, `Material`, `DisplayInfoID`, `InventoryType`, `SheatheType`) VALUES
(80892, 2, 7, -1, 1, 50996, 13, 3),
(80893, 4, 0, -1, 8, 50990, 23, 0),
(80894, 2, 4, -1, 1, 57084, 13, 3),
(80895, 2, 3, -1, 1, 41433, 26, 0),
(80896, 4, 2, -1, 8, 49354, 5, 0),
(80897, 4, 1, -1, 7, 52311, 9, 0),
(80898, 4, 3, -1, 5, 52313, 7, 0),
(80899, 4, 4, -1, 6, 51710, 9, 0),
(80900, 4, 2, -1, 8, 51460, 3, 0),
(80901, 4, 4, -1, 6, 52567, 7, 0),
(80902, 4, 3, -1, 5, 52327, 5, 0),
(80903, 4, 1, -1, 6, 53121, 6, 0);

REPLACE INTO `item_template` (`entry`, `class`, `subclass`, `SoundOverrideSubclass`, `name`, `displayid`, `Quality`, `Flags`, `BuyPrice`, `SellPrice`, `InventoryType`, `AllowableClass`, `AllowableRace`, `ItemLevel`, `RequiredLevel`, `stat_type1`, `stat_value1`, `stat_type2`, `stat_value2`, `stat_type3`, `stat_value3`, `stat_type4`, `stat_value4`, `stat_type5`, `stat_value5`, `stat_type6`, `stat_value6`, `dmg_min1`, `dmg_max1`, `dmg_type1`, `armor`, `delay`, `ammo_type`, `RangedModRange`, `spellid_1`, `spelltrigger_1`, `bonding`, `Material`, `sheath`, `block`, `MaxDurability`, `RequiredDisenchantSkill`, `DisenchantID`) VALUES
(80892, 2, 7, -1, 'Ook''s Hozen Slicer', 50996, 3, 0, 1500270, 300054, 13, -1, -1, 410, 85, 4, 135, 7, 149, 32, 67, 37, 85, 0, 0, 0, 0, 676, 1255, 0, 0, 2600, 0, 0, 0, 0, 1, 1, 3, 0, 90, 325, 54),
(80893, 4, 0, -1, 'Bottle of Potent Potables', 50990, 3, 0, 213737, 53434, 23, -1, -1, 410, 85, 5, 107, 7, 107, 32, 97, 36, 105, 45, 148, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 8, 0, 0, 0, 325, 54),
(80894, 2, 4, -1, 'Gao''s Keg Tapper', 57084, 3, 0, 1403124, 280624, 13, -1, -1, 410, 85, 3, 103, 7, 104, 31, 67, 32, 85, 38, 124, 0, 0, 676, 1255, 0, 0, 2600, 0, 0, 0, 0, 1, 1, 3, 0, 90, 325, 54),
(80895, 2, 3, -1, 'Yan-Zhu''s Pressure Valve', 41433, 3, 0, 1056409, 211281, 26, -1, -1, 410, 85, 3, 76, 7, 76, 31, 44, 32, 65, 38, 91, 0, 0, 849, 1578, 0, 0, 2800, 3, 100, 0, 0, 1, 1, 0, 0, 75, 325, 54),
(80896, 4, 2, -1, 'Nimbletoe Chestguard', 49354, 3, 0, 989778, 197955, 5, -1, -1, 410, 85, 3, 241, 7, 242, 32, 185, 36, 178, 38, 290, 0, 0, 0, 0, 0, 996, 0, 0, 0, 0, 0, 1, 8, 0, 0, 100, 325, 54),
(80897, 4, 1, -1, 'Bracers of Displaced Air', 52311, 3, 0, 499625, 99925, 9, -1, -1, 410, 85, 5, 107, 7, 107, 32, 92, 36, 108, 45, 148, 0, 0, 0, 0, 0, 233, 0, 0, 0, 0, 0, 1, 7, 0, 0, 30, 325, 54),
(80898, 4, 3, -1, 'Hopping Mad Leggings', 52313, 3, 0, 997265, 199453, 7, -1, -1, 410, 85, 3, 241, 7, 242, 31, 182, 32, 182, 38, 290, 0, 0, 0, 0, 0, 1936, 0, 0, 0, 0, 0, 1, 5, 0, 0, 90, 325, 54),
(80899, 4, 4, -1, 'Bubble-Breaker Bracers', 51710, 3, 0, 503390, 100678, 9, -1, -1, 410, 85, 4, 157, 7, 222, 13, 94, 14, 106, 0, 0, 0, 0, 0, 0, 0, 1731, 0, 0, 0, 0, 0, 1, 6, 0, 0, 45, 325, 54),
(80900, 4, 2, -1, 'Fizzy Spaulders', 51460, 3, 0, 752206, 150441, 3, -1, -1, 410, 85, 3, 179, 7, 180, 32, 126, 36, 142, 38, 215, 0, 0, 0, 0, 0, 748, 0, 0, 0, 0, 0, 1, 8, 0, 0, 60, 325, 54),
(80901, 4, 4, -1, 'Sudsy Legplates', 52567, 3, 0, 1008547, 201709, 7, -1, -1, 410, 85, 5, 193, 6, 182, 7, 192, 36, 182, 45, 265, 0, 0, 0, 0, 0, 3462, 0, 0, 0, 0, 0, 1, 6, 0, 0, 100, 325, 54),
(80902, 4, 3, -1, 'Uncasked Chestguard', 52327, 3, 0, 1012342, 202468, 5, -1, -1, 410, 85, 5, 193, 6, 201, 7, 192, 36, 152, 45, 265, 0, 0, 0, 0, 0, 2213, 0, 0, 0, 0, 0, 1, 5, 0, 0, 120, 325, 54),
(80903, 4, 1, -1, 'Fermenting Belt', 53121, 3, 0, 510972, 102194, 6, -1, -1, 410, 85, 5, 143, 6, 155, 7, 143, 36, 103, 45, 197, 0, 0, 0, 0, 0, 299, 0, 0, 0, 0, 0, 1, 6, 0, 0, 30, 325, 54);
