// Run with node tests/test_keypad.cjs
const assert = require('node:assert/strict');
let Panel;
global.HTMLElement = class {};
global.customElements = {define: (_, ctor) => { Panel = ctor; }};
require('../custom_components/charm/frontend/charm-panel.js');
const timers = new Map();
global.setTimeout = (fn, ms) => { timers.set(fn, ms); return fn; };
global.clearTimeout = fn => timers.delete(fn);
for (const type of ['apple_tv', 'android_tv']) {
  const room = {id: 'a', type, android_api_configured: type === 'android_tv'};
  const panel = Object.create(Panel.prototype);
  const sent = [];
  Object.assign(panel, {_room: () => room, _selected:'a', _keypadTimer:null,
    _send: (action, payload) => sent.push([action, payload.channel])});
  for (const [raw, expected] of [['7','7.1'],['2','2.1'],['69','69.1'],['7.2','7.2'],
                                  ['1','1'],['70','70'],['6104','6104']]) {
    assert.equal(panel._resolveKeypadChannel(raw), expected);
  }
  panel._digits='7';
  panel._scheduleKeypadTune();
  assert.equal(timers.get(panel._keypadTimer),3000);
  timers.delete(panel._keypadTimer);
  panel._keypadTimer();
  assert.deepEqual(sent, [['tune','7.1']]);
  for (const digits of ['6','61','610','6104']) {
    panel._digits=digits;
    panel._scheduleKeypadTune();
  }
  assert.equal(timers.size,0);
  room.favorites=[{number:'7'}];
  assert.equal(panel._resolveKeypadChannel('7'),'7');
  room.favorites=[];
  room.exact_keypad_numbers=['7'];
  assert.equal(panel._resolveKeypadChannel('7'),'7');
  assert.equal(panel._resolveKeypadChannel('7.1'),'7.1');
}
