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
const kitchen=JSON.parse(JSON.stringify(catalog));
kitchen.elements.find(e=>e.type==='dimmer').title='Подсветка';
const at=parse('Включи подсветку на кухне на 10 процентов',kitchen);
assert.strictEqual(at.status,'ready');
assert.strictEqual(at.items[0].turnOn,true);
assert.deepStrictEqual(at.items[0].args,{percent:10});
assert(!run('Сделай подсветку в гостиной на 40%').items[0].turnOn);
ready('Включи подсветку в гостиной на 0%','set_power',{on:false});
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

catalog.context=['living','kitchen'];
catalog.room_lights={living:['library:lamp'],kitchen:['inline:home:d']};
assert.deepStrictEqual(run('Включи свет на кухне.').items.map(x=>x.id),['inline:home:d']);
assert.strictEqual(parse('Turn on the light in kitchen.',catalog,'en').items.length,1);
assert.strictEqual(parse('Turn off all lights',catalog,'en').items.length,2);
assert.strictEqual(parse('Turn off the light and open curtains',catalog,'en').items.length,0);
catalog.room_lights.kitchen=[];
assert.strictEqual(run('Включи свет на кухне').items.length,0);

const bath=JSON.parse(JSON.stringify(catalog));
bath.rooms.living='Ванна';
for(const room of ['ванной','ванне','ванную','ванну']) {
  assert.strictEqual(parse('включи подсветку в '+room,bath).status,'ready');
}
const spots=JSON.parse(JSON.stringify(bath));
spots.context=[];
spots.elements.find(e=>e.room==='living').title='Споты';
spots.elements.find(e=>e.room==='kitchen'&&e.type==='dimmer').title='Споты';
for(const text of ['Включи споты ванна','Ванна включи споты','Споты в ванной включи',
  'Включи в ванной споты','Ванная споты включить','в ванной включи споты']) {
  const match=parse(text,spots);
  assert.strictEqual(match.status,'ready',text);
  assert.deepStrictEqual(match.items.map(x=>x.id),['library:lamp']);
  assert.deepStrictEqual(match.items[0].args,{on:true});
}
for(const text of ['на сорок два процента споты ванна включи','ванна установи 42% споты','споты на 42% в ванной включи']){
  const match=parse(text,spots);
  assert.strictEqual(match.status,'ready',text);
  assert.deepStrictEqual(match.items[0].args,{percent:42});
}
for(const text of ['не включи споты ванна','споты включи выключи ванна','включи споты ванна кухня',
  'споты ванна включи 40% 50%','споты включи гараж','включи споты','споты включи ванна неизвестно'])
  assert.deepStrictEqual(parse(text,spots).items,[],text);
spots.context=['living','kitchen'];
assert.strictEqual(parse('споты включи',spots).status,'ambiguous');
spots.elements.find(e=>e.type==='dimmer').aliases.push('Споты ванна');
assert.strictEqual(parse('Включи споты ванна',spots).status,'ambiguous');
spots.rooms.kitchen='Ванная';
assert.strictEqual(parse('Включи споты ванна',spots).status,'invalid');
const tv=JSON.parse(JSON.stringify(catalog));
tv.elements.find(e=>e.id==='library:lamp').title='LED Телевизор';
for(const phrase of ['подсветку для телевизорами пятьдесят процентов','подсветка за телевизором на 50%', 'установи подсветку за телевизором на 50%']){
  const r=parse(phrase,tv);
  assert.equal(r.status,'ready',JSON.stringify(r));
  assert.equal(r.items[0].id,'library:lamp');
  assert.deepEqual(r.items[0].args,{percent:50});
}
for(const phrase of ['подсветка за телевизором 150%','не подсветка за телевизором 50%','подсветка за телевизором','подсветка за телевизором -50%'])
  assert.equal(parse(phrase,tv).items.length,0);

const lamp=tv.elements.find(e=>e.id==='library:lamp');
lamp.actions.set_color_temperature={properties:{kelvin:{minimum:2700,maximum:6500,unit:'K'}}};
for(const k of [2700,4000,6500]){
  const r=parse('Установи подсветку за телевизором на '+k+' кельвинов',tv);
  assert.strictEqual(r.status,'ready',JSON.stringify(r));
  assert.strictEqual(r.items[0].action,'set_color_temperature');
  assert.deepStrictEqual(r.items[0].args,{kelvin:k});
}
assert.equal(parse('Установи подсветку за телевизором на 7000 кельвинов',tv).items.length,0);

for(const [phrase,k] of [['подсветка телевизором полностью холодный свет',6500],
  ['сделай теплый свет в гостиной',2700],['установи нейтральный свет в гостиной',4000]]){
  const r=parse(phrase,tv);
  assert.strictEqual(r.status,'ready',JSON.stringify(r));
  assert.deepStrictEqual(r.items[0].args,{kelvin:k});
}
assert.equal(parse('не включи холодный свет в гостиной',tv).items.length,0);
assert.equal(parse('установи теплый свет в гостиной на 30 процентов',tv).items.length,0);
