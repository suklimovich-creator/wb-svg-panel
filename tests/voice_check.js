const assert = require('assert');
const parse = require('../static/voice.js');
const catalog = JSON.parse(require('fs').readFileSync(0,'utf8'));
const run = s => parse(s, catalog);
function ready(phrase, action, args) {
  const r = run(phrase);
  assert.strictEqual(r.status,'ready',phrase + JSON.stringify(r));
  assert.strictEqual(r.items.length,1);
  assert.strictEqual(r.items[0].action,action);
  assert.deepStrictEqual(r.items[0].args,args);
}
ready('Сделай подсветку в гостиной на сорок процентов','set_brightness',{percent:40});
ready('Сделай ЛЮСТРУ на 40%','set_brightness',{percent:40});
ready('Закрой шторы в спальне','move_cover',{direction:'close'});
ready('Открой римскую штору на 30 процентов','set_position',{percent:30});
for(const half of ['наполовину','на половину']) ready('Открой шторы '+half,'set_position',{percent:50});
ready('Поставь в детской 22,5 градуса','set_target',{temperature:22.5});
ready('Выключи весь свет на кухне','set_power',{on:false});
assert.strictEqual(run('Включи свет').status,'ambiguous');
assert.strictEqual(run('Включи свет').items.length,2);
assert.strictEqual(run('Выключи весь свет на кухне').items[0].id,'inline:home:d');
for(const text of ['Поставь в детской 22,3 градуса','Сделай подсветку на 140%']) assert.strictEqual(run(text).status,'invalid');
for(const text of ['Не включай свет','Включи свет через час','Открой воду','Сними охрану',
  'Включи свет в гараже','Сделай подсветку на 40 процентов больше','Включи свет и выключи розетку',
  'Включи весь свет','Открой шторы на -5%','Выключи лампочку']) assert.strictEqual(run(text).items.length,0,text);
catalog.context=['living','kitchen'];
catalog.lights=['library:lamp','inline:home:d'];
assert.strictEqual(run('Включи свет').items.length,2);
assert.strictEqual(run('Включи свет').status,'ready');
assert.strictEqual(run('Включи свет на кухне').items.length,1);
catalog.context=['living'];
assert.strictEqual(run('Включи свет').items.length,1);
catalog.context=[];
assert.strictEqual(run('Включи свет').status,'invalid');
assert.strictEqual(run('Включи свет на кухне').items.length,1);
