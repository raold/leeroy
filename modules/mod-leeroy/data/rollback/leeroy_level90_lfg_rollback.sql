-- Undoes leeroy_level90_lfg.sql: without these rows the server goes back to its LFGDungeons.dbc.
-- Written by modules/mod-leeroy/tools/level90_lfg.py. Run it by hand with the worldserver stopped,
-- after removing leeroy_level90_lfg.sql from data/sql/db-world/, or a later start may apply it again.

DELETE FROM `lfgdungeons_dbc` WHERE `ID` IN (46, 159, 202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 216, 217, 218, 219, 220, 221, 223, 224, 225, 226, 227, 237, 238, 239, 240, 241, 242, 243, 244, 245, 246, 247, 248, 249, 250, 251, 252, 253, 254, 255, 256, 257, 261, 262, 279, 280, 293, 294);
