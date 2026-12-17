const assert = require('assert');
const fs = require('fs');
const {JSDOM} = require('jsdom');
const dom = new JSDOM('<label><input></label>', {runScripts: 'outside-only'});
const w = dom.window, input = w.document.querySelector('input');
w.eval(fs.readFileSync('static/js/topic-picker.js', 'utf8'));
const rows = [
 ['Sprut/355/13/15', 'On', 'spruthub', true],
 ['Sprut/341/13/15', 'TargetPosition', 'spruthub', true],
 ['Sprut/355/1/4', 'Identify', 'spruthub', true],
 ['Sprut/108/1/5', 'Manufacturer', 'spruthub', false],
 ['Sprut/999/13/15', 'On', 'spruthub', false],
 ['Sprut/888/13/15', 'On', 'spruthub', null],
 ['wb-mr6c/K1', 'switch', 'wb', true],
 ['wb-dimmer/level', 'range', 'wb', true]
].map(([channel,type,source,writable]) => ({channel,type,source,writable,title:'',value:'0',units:'',history:false}));
rows[6].rooms = ['Гостиная'];
w.WBTopicPicker(input, 'channel', done => done(null, {channels: rows}), () => {}, null, 'switch');
function search(q) { input.value=q; input.dispatchEvent(new w.Event('input')); return Array.from(w.document.querySelectorAll('.channel-options button')).map(b=>b.textContent); }
assert.strictEqual(search('').length, 2);
assert.strictEqual(search('sPrUt*15').length, 1);
assert.strictEqual(search('*sprut**15*').length, 1);
assert.strictEqual(search('15*sprut').length, 0);
assert.strictEqual(search('sprut.*15').length, 0);
assert.strictEqual(search('mr6c').length, 1);
assert.strictEqual(search('ГОСТ*mr6c*K1').length, 1);
const room = w.document.querySelector('select');
room.value = 'Гостиная';
assert.strictEqual(search('').length, 1);
room.value = '';
assert.strictEqual(search('*').length, 2);
dom.window.close();
console.log('topic picker: writable switch types, numeric exclusions, wildcard order, case and literals OK');
