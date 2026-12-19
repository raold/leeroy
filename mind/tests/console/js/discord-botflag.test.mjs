import test from 'node:test';
import assert from 'node:assert/strict';
import { reactActionFor } from '../../../leeroy_mind/console/static/js/comms/discord.mjs';

test('choosing the bot emoji on a flagged message removes the flag; anything else reacts', () => {
  assert.equal(reactActionFor({ bot_flagged: true }, '\u{1F916}'), 'unreact');
  assert.equal(reactActionFor({}, '\u{1F916}'), 'react');
  assert.equal(reactActionFor({ bot_flagged: true }, '❤️'), 'react');
});
