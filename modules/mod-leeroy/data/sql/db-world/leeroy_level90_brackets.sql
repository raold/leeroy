-- Slavery Valley's level-80 bracket takes levels up to 90, as patches/mod-individual-progression/0003 does for every
-- other battleground and arena. Nothing happens in a database without that row.
-- Undo: the same statement with 85.
UPDATE `pvpdifficulty_dbc` SET `MaxLevel` = 90 WHERE `ID` = 115 AND `MapID` = 801 AND `MinLevel` = 80;
