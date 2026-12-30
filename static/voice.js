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
    var result=clean(s).split(' ').map(function(w) { return forms[w] || w; }).join(' ');
    return result.replace(/(^| )подсветка (?:для|за) телевизор(?= |$)/g,'$1подсветка за телевизор')
      .replace(/^(?:led|лед) (?:тв|tv|телевизор)$/,'подсветка за телевизор');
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
  var scene=/^(?:(?:запусти|включи|активируй) )?сцен[ау] (.+)$/.exec(phrase);
  if(scene){
    var choices=[];
    catalog.elements.forEach(function(e){
      if(!e.actions.run_scene || (catalog.context && catalog.context.indexOf(e.room)<0))return;
      function offer(title,args){
        choices.push({id:e.id,title:title,room:catalog.rooms[e.room]||e.room,action:'run_scene',args:args});
      }
      if(e.type==='scene' && [e.title].concat(e.aliases||[]).some(function(s){
        return norm(s).replace(/^сцена /,'')===scene[1];
      }))offer(e.title,{});
      if(e.type==='scenes')(e.scenes||[]).forEach(function(item){
        if(norm(item.title)===scene[1]||clean(item.key)===scene[1])offer(item.title,{scene:item.key});
      });
    });
    if(!choices.length)return fail('Сцена не найдена. Проверьте название и доступ в настройках Voice.');
    return {status:choices.length===1?'ready':'ambiguous',items:choices,group:false};
  }
  var words = phrase.split(' '), verb, unit = '', value = null;
  var verbs = Object.create(null);
  d.rules.forEach(function(r){
    r[0].split(' ').forEach(function(v){ verbs[v]=true; });
  });
  for (var i=words.length-1;i>=0;i--) {
    if (!verbs[words[i]]) continue;
    if (verb) return fail('Укажите одно действие.', 'invalid');
    verb=words.splice(i,1)[0];
  }
  // Remove just the measured value, keeping numbers in names such as «Свет 2».
  for (i=0;i<words.length;i++) {
    var token=words[i], half=token==='наполовину'||(token==='половину'&&words[i-1]==='на');
    if (!half&&!/^(%|процент(а|ов)?|градус(а|ов)?|°c|°с|кельвин(а|ов)?|k)$/.test(token)) continue;
    if (unit) return fail('Укажите одно значение.', 'invalid');
    var from=i;
    if (half) {
      unit='percent';value=50;
    } else {
      unit=/^(%|процент)/.test(token)?'percent':/^(кельвин|k)/.test(token)?'kelvin':'temperature';
      value=i>=2?number(words.slice(i-2,i).join(' ')):NaN;
      if (isNaN(value)) { value=i?number(words[i-1]):NaN; from--; }
      else from-=2;
      if (!isFinite(value)||(unit==='percent'&&value>100)) return fail('Проверьте число и диапазон.', 'invalid');
    }
    if (words[from-1]==='на') from--;
    words.splice(from,i-from+1);
    i=from-1;
  }
  // A named light and an absolute percentage imply a brightness command.
  if (!verb && unit==='percent' && words.length) verb='включи';
  var rules = d.rules.filter(function(r) {
    return r[0].split(' ').indexOf(verb) >= 0 && (unit ? r[2] === unit : r[3] !== null);
  });
  if (!rules.length) return fail('Неизвестное действие или не хватает единиц измерения.');
  var house=false;
  if (catalog.groups && /(^| )во всем доме( |$)/.test(words.join(' '))) {
    house=true;
    words=words.join(' ').replace(/(^| )во всем доме( |$)/,' ').trim().split(' ');
  }
  // Match complete room names at either edge. Never discard unknown words.
  var rooms=Object.create(null), candidates=[], results=[], ids=Object.create(null);
  Object.keys(catalog.rooms).forEach(function(k){
    [norm(k),norm(catalog.rooms[k])].forEach(function(label){
      if (!rooms[label]) rooms[label]=[];
      if (rooms[label].indexOf(k)<0) rooms[label].push(k);
    });
  });
  function candidate(label, rest) {
    if (!rooms[label]) return;
    if (!rest.length && unit!=='temperature') return;
    candidates.push({room:label, keys:rooms[label], words:rest});
  }
  for (i=1;i<=words.length;i++) {
    var prefix=words.slice(0,i), suffix=words.slice(words.length-i);
    if (/^(в|во|на)$/.test(prefix[0])) prefix.shift();
    if (/^(в|во|на)$/.test(suffix[0])) suffix.shift();
    candidate(prefix.join(' '),words.slice(i));
    if (i<words.length && !/^(в|во|на)$/.test(words[words.length-i-1]))
      candidate(suffix.join(' '),words.slice(0,words.length-i));
  }
  if (house && candidates.length) return fail('Укажите комнату или весь дом.', 'invalid');
  if (candidates.some(function(c){return c.keys.length>1;}))
    return fail('Несколько комнат с таким названием. Укажите ID комнаты.', 'invalid');
  // A full device name may itself end in a room name.
  candidates.push({room:null, keys:[], words:words});
  var matches=candidates.map(resolve);
  matches.forEach(function(m){
    m.items.forEach(function(item){
      if (!ids[item.id]) { ids[item.id]=true; results.push(item); }
    });
  });
  var valid=matches.filter(function(m){return m.items.length;});
  if (!valid.length) return matches[0];
  if (valid.length===1 || results.length===1) return valid[0];
  return {status:'ambiguous',items:results,group:false};

  function resolve(candidate) {
    var room=candidate.room, roomKeys=candidate.keys, parts=candidate.words;
    var group=/^(все|весь|всю)$/.test(parts[0]);
    var target=parts.slice(group?1:0).join(' ');
    var context = !room && catalog.context || [];
    var selected=null;
    if (catalog.groups) {
      var scope=room ? roomKeys[0] : catalog.panel_room || catalog.screen_room;
      var matches=catalog.groups.filter(function(g){
        return [g.name].concat(g.aliases).some(function(label){return norm(label)===target;});
      });
      if (house && !matches.length) return fail('Назовите группу устройств.', 'invalid');
      if (matches.length) {
        if (!scope && !house) return fail('Уточните комнату, например «включи свет в ванной».', 'invalid');
        selected=[];
        var names=Object.create(null), byRoom=Object.create(null);
        matches.forEach(function(g){
          if (!house && g.room!==scope) return;
          names[g.name]=true;
          byRoom[g.room]=(byRoom[g.room]||0)+1;
          selected=selected.concat(g.ids);
        });
        if (Object.keys(names).length>1 || Object.keys(byRoom).some(function(k){return byRoom[k]>1;}))
          return fail('Уточните название группы.', 'invalid');
        if (!selected.length) return fail('В этой группе нет доступных устройств.');
        group=true;
        context=house?[]:[scope];
      }
    }
    if (!selected && !room && Array.isArray(catalog.context) && !context.length)
      return fail("Уточните комнату.", "invalid");
    var groups = catalog.room_lights || {};
    var lights = room ? groups[roomKeys[0]] : catalog.lights;
    var configured = room ? Array.isArray(lights) : context.some(function(k){return Array.isArray(groups[k]);});
    var localLights = !catalog.groups && target === 'свет' && !unit && (configured || (lights||[]).length);
    if(localLights && !(lights||[]).length)return fail('Нет доступных устройств в группе света.');
    if (localLights) group=true;
    if (room === '' || (group && ((!house && !room && !context.length) || !target)) || (!target && !(room && unit === 'temperature')))
      return fail('Уточните устройство и комнату.', 'invalid');
    var byType = {'кондиционер':'ac','термостат':'thermostat','диммер':'dimmer','фанкойл':'fancoil',
                  'thermostat':'thermostat','air conditioner':'ac','dimmer':'dimmer'};
    var found = [], invalid = false, seen = Object.create(null);
    catalog.elements.forEach(function(e) {
      if (seen[e.id] || (room && roomKeys[0] !== e.room)) return;
      if (context.length && context.indexOf(e.room)<0) return;
      if (selected && selected.indexOf(e.id)<0) return;
      if (localLights && lights.indexOf(e.id)<0) return;
      var light = e.type === 'light' || e.type === 'dimmer';
      var cover = e.type === 'curtain' || e.type === 'roller';
      var named = [e.title].concat(e.aliases).some(function(s) {return norm(s) === target;});
      if (!selected && target === 'свет' && group && !light && !localLights) return;
      if (!selected && target && byType[target] !== e.type && !localLights && !named && !(light && target === 'свет') && !(cover && target === 'штора')) return;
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
    if (found.length>32 && group) return fail('В группе больше 32 устройств. Укажите комнату.', 'invalid');
    return {house:house,status:found.length > 1 && !group ? 'ambiguous' : 'ready', items:found, group:group};
  }
}
if (typeof module !== 'undefined') module.exports = parseVoice;
