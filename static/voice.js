/* Чистый разбор. Вход — текст и снимок каталога, выход — только предложения. */
function parseVoice(text, catalog, lang) {
  'use strict';
  var d = catalog.dictionary, forms = Object.create(null);
  function clean(s) {
    return s.toLowerCase().replace(/ё/g,'е').replace(/(\d),(\d)/g,'$1.$2')
      .replace(/%/g,' % ').replace(/\s+/g,' ').trim();
  }
  d.forms.forEach(function(line) {
    var words = line.split(' ');
    words.forEach(function(w) { forms[w] = words[0]; });
  });
  function norm(s) {
    return clean(s).split(' ').map(function(w) { return forms[w] || w; }).join(' ');
  }
  function fail(reason, status) { return {status:status || 'unsupported', reason:reason, items:[]}; }
  function number(s) {
    if (/^\d+(\.\d+)?$/.test(s)) return Number(s);
    var parts = s.split(' '), a = d.numbers[0], b = d.numbers[1];
    if (parts.length === 1 && a.indexOf(s) >= 0) return a.indexOf(s);
    var tens = b.indexOf(parts[0]), unit = a.indexOf(parts[1]);
    if (tens >= 2 && parts.length === 1) return tens * 10;
    if (parts.length === 2 && tens >= 2 && tens < 10 && unit > 0 && unit < 10) return tens*10 + unit;
    return NaN;
  }
  // Map only supported single English commands into the same validated grammar.
  if (lang === 'en') {
    var en = clean(text).replace(/[.!?]$/, '').replace(/^the /,'');
    if (/\b(not|never|don't|do|and|or|after|later|without|except|unless|more|less|then)\b/.test(en))
      return fail('Use one direct command.');
    var verbs = {'turn on':'включи','turn off':'выключи',open:'открой',close:'закрой',stop:'останови',set:'установи'};
    var start = /^(turn on|turn off|open|close|stop|set) (.+)$/.exec(en);
    if (!start) return fail('Try Turn on the light or Close curtains.');
    text = verbs[start[1]]+' '+start[2].replace(/^(all )?(the )?/, function(_,all){return all?'весь ':'';})
      .replace(/ in (the )?/g,' в ').replace(/ to (\d)/,' на $1')
      .replace(/ percent$/,' %').replace(/ degrees?$/,' градусов')
      .replace(/^((?:весь )?)lights?(?= |$)/,'$1свет').replace(/^((?:весь )?)curtains?(?= |$)/,'$1штора');
  }
  var phrase = norm(clean(text).replace(/[.!?]$/, ''));
  if (!phrase || phrase.length > 200) return fail('Введите одну короткую команду.', 'invalid');
  if (/(^| )(не|ни|нет|нельзя|без|отмени)( |$)/.test(phrase)) return fail('Команда содержит отрицание.');
  if (/(^| )(и|или|через|потом|затем|больше|меньше|прибавь|убавь|таймер|ярче|темнее|воду|охрану)( |$)|[,;:+]/.test(phrase))
    return fail('Нужна одна команда без таймера и относительных изменений.');
  var words = phrase.split(' '), verb = words.shift(), unit = '', value = null;
  var last = words[words.length-1];
  if (last === 'наполовину' || words.slice(-2).join(' ') === 'на половину') {
    words.splice(last === 'наполовину' ? -1 : -2);
    unit = 'percent'; value = 50;
  } else if (/^(%|процент(а|ов)?|градус(а|ов)?|°c|°с|кельвин(а|ов)?|k)$/.test(last)) {
    unit = /^(%|процент)/.test(last) ? 'percent' : /^(кельвин|k)/.test(last) ? 'kelvin' : 'temperature';
    words.pop();
    var len = 2;
    value = number(words.slice(-2).join(' '));
    if (isNaN(value)) { value = number(words.slice(-1).join(' ')); len = 1; }
    if (!isFinite(value) || (unit === 'percent' && value > 100)) return fail('Проверьте число и диапазон.', 'invalid');
    words.splice(-len);
    if (words[words.length-1] === 'на') words.pop();
  }
  var rules = d.rules.filter(function(r) {
    return r[0].split(' ').indexOf(verb) >= 0 && (unit ? r[2] === unit : r[3] !== null);
  });
  if (!rules.length) return fail('Неизвестное действие или не хватает единиц измерения.');
  var group = /^(все|весь|всю)$/.test(words[0]);
  if (group) words.shift();
  var split = words.findIndex(function(w) { return /^(в|во|на)$/.test(w); });
  var room = split < 0 ? null : words.splice(split).slice(1).join(' ');
  var target = words.join(' ');
  var context = !room && catalog.context || [];
  if (!room && Array.isArray(catalog.context) && !context.length)
    return fail("Уточните комнату.", "invalid");
  var roomKeys = Object.keys(catalog.rooms).filter(function(k){
    return norm(catalog.rooms[k])===room || norm(k)===room;
  });
  if(room && roomKeys.length>1)return fail('Несколько комнат с таким названием. Укажите ID комнаты.', 'invalid');
  var groups = catalog.room_lights || {};
  var lights = room ? groups[roomKeys[0]] : catalog.lights;
  var configured = room ? Array.isArray(lights) : context.some(function(k){return Array.isArray(groups[k]);});
  var localLights = target === 'свет' && !unit && (configured || (lights||[]).length);
  if(localLights && !(lights||[]).length)return fail('Нет доступных устройств в группе света.');
  if (localLights) group=true;
  if (room === '' || (group && ((!room && !context.length) || !target)) || (!target && !(room && unit === 'temperature')))
    return fail('Уточните устройство и комнату.', 'invalid');
  var byType = {'кондиционер':'ac','термостат':'thermostat','диммер':'dimmer','фанкойл':'fancoil',
                'thermostat':'thermostat','air conditioner':'ac','dimmer':'dimmer'};
  var found = [], invalid = false, seen = Object.create(null);
  catalog.elements.forEach(function(e) {
    if (seen[e.id] || (room && (!e.room || (roomKeys[0] !== e.room && norm(e.room) !== room)))) return;
    if (context.length && context.indexOf(e.room)<0) return;
    if (localLights && lights.indexOf(e.id)<0) return;
    var light = e.type === 'light' || e.type === 'dimmer';
    var cover = e.type === 'curtain' || e.type === 'roller';
    var named = [e.title].concat(e.aliases).some(function(s) {return norm(s) === target;});
    if (target === 'свет' && group && !light && !localLights) return;
    if (target && byType[target] !== e.type && !localLights && !named && !(light && target === 'свет') && !(cover && target === 'штора')) return;
    rules.some(function(r) {
      var schema = e.actions[r[1]];
      if (!schema) return false;
      var p = schema.properties[r[2]], v = unit ? value : r[3], args = {};
      if (!p || (p.enum && p.enum.indexOf(v) < 0)) return false;
      var steps = (v - p.minimum) / p.step;
      if (unit && (v < p.minimum || v > p.maximum || (p.step && Math.abs(steps - Math.round(steps)) > 1e-7))) {
        invalid = true; return false;
      }
      args[r[2]] = v;
      var item={id:e.id, room:catalog.rooms[e.room] || e.room, title:e.title, action:r[1], args:args, unit:p.unit || ''};
      if(r[1]==='set_brightness' && (v===0 || /^(включи|включить|зажги)$/.test(verb))){
        if(!e.actions.set_power){invalid=true;return false;}
        if(v===0){item.action='set_power';item.args={on:false};item.unit='';}
        else item.turnOn=true;
      }
      found.push(item);
      seen[e.id] = true;
      return true;
    });
  });
  if (invalid && (group || !found.length)) return fail('Значение вне диапазона или не соответствует шагу.', 'invalid');
  if (!found.length) return fail('Нет совпадения. Проверьте комнату, название и доступные действия.');
  return {status:found.length > 1 && !group ? 'ambiguous' : 'ready', items:found, group:group};
}
if (typeof module !== 'undefined') module.exports = parseVoice;
