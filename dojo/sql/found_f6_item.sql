-- F6's test item (brc-dojo-gate 2b, re-registered 2026-12-20), dojo only: never loaded into a live schema.
-- Signet of Transformation (55265, leeroy_level90_items_blackrock_caverns.sql) under the dojo-only entry 990085
-- with RequiredLevel 85, because every converted Blackrock Caverns item is RequiredLevel 78. Any class can wear
-- a ring, so only its level can refuse it. Load with `realm sql-load --file` before world-start.

REPLACE INTO `item_dbc` (`ID`, `ClassID`, `SubclassID`, `Sound_Override_Subclassid`, `Material`, `DisplayInfoID`, `InventoryType`, `SheatheType`) VALUES
(990085, 4, 0, -1, 3, 33808, 11, 0);

REPLACE INTO `item_template` (`entry`, `class`, `subclass`, `SoundOverrideSubclass`, `name`, `displayid`, `Quality`, `Flags`, `BuyPrice`, `SellPrice`, `InventoryType`, `AllowableClass`, `AllowableRace`, `ItemLevel`, `RequiredLevel`, `stat_type1`, `stat_value1`, `stat_type2`, `stat_value2`, `stat_type3`, `stat_value3`, `stat_type4`, `stat_value4`, `stat_type5`, `stat_value5`, `stat_type6`, `stat_value6`, `dmg_min1`, `dmg_max1`, `dmg_type1`, `armor`, `delay`, `ammo_type`, `RangedModRange`, `spellid_1`, `spelltrigger_1`, `bonding`, `Material`, `sheath`, `block`, `MaxDurability`, `RequiredDisenchantSkill`, `DisenchantID`) VALUES
(990085, 4, 0, -1, 'Dojo Signet of Transformation', 33808, 3, 524288, 213737, 53434, 11, -1, -1, 308, 85, 4, 133, 7, 147, 32, 77, 36, 77, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 0, 0, 0, 325, 54);
