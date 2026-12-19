-- His "that read like a bot" flags (signals/flags.py): one row per flagged member line, never
-- shown to a member or a prompt. ref is 'c:<chat_line>' (game) or 'd:<discord_message>'.
-- owner_flag_unmatched counts a game flag that matched no line he could have seen (ts only).
CREATE TABLE owner_flag (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, ref TEXT NOT NULL UNIQUE,   -- 'c:<chat_line>' / 'd:<discord_message>'
  guid INTEGER NOT NULL CHECK (guid > 0),
  family TEXT NOT NULL CHECK (family IN ('game','private','discord')),
  source TEXT NOT NULL CHECK (source IN ('discord','game')));
CREATE TABLE owner_flag_unmatched (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, guid INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL CHECK (source IN ('discord','game')),
  UNIQUE (ts, guid, source));   -- a replayed event counts once
