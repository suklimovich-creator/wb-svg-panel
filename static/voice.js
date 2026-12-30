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
  if (/(^| )(и|или|через|потом|затем|больше|меньше|прибавь|убавь|таймер|воду|охрану)( |$)|[,;:+]/.test(phrase))
    return fail('Нужна одна команда без таймера.');
  var scene=/^(?:(?:запусти|включи|активируй) )?сцен[ау] (.+)$/.exec(phrase);
  if(scene){
    var choices=[],suggest=scene[1]==='выкуп все';
    function sceneName(s){
      var label=norm(s).replace(/^сцена /,'');
      return /^(выкл\.?|выключи|выключить|отключи|отключить) все$/.test(label)?'выключи все':label;
    }
    var wanted=suggest?'выключи все':sceneName(scene[1]);
    catalog.elements.forEach(function(e){
      if(!e.actions.run_scene || (catalog.context && catalog.context.indexOf(e.room)<0))return;
      function offer(title,args){
        choices.push({id:e.id,title:title,room:catalog.rooms[e.room]||e.room,action:'run_scene',args:args});
      }
      if(e.type==='scene' && [e.title].concat(e.aliases||[]).some(function(s){
        return sceneName(s)===wanted;
      }))offer(e.title,{});
      if(e.type==='scenes')(e.scenes||[]).forEach(function(item){
        if(sceneName(item.title)===wanted||clean(item.key)===wanted)offer(item.title,{scene:item.key});
      });
    });
    if(!choices.length)return fail('Сцена не найдена. Проверьте название и доступ в настройках Voice.');
    return {status:!suggest&&choices.length===1?'ready':'ambiguous',items:choices,group:false,
            suggestion:suggest,reason:suggest?'Вы имели в виду сцену «Выкл. всё»?':''};
  }
  // Explicit device intents keep valve operations separate from covers.
  var special=null, option='', match;
  if (/^(закрой|закрыть|перекрой) кран( |$)/.test(phrase)) {
    special=['','close_valve','',null];
    phrase=phrase.slice(phrase.indexOf(' ')+1);
  } else if (/(^| )телевизор( |$)/.test(phrase)) {
    phrase=phrase.replace(/(^| )(переключи звук)(?= |$)/,'$1звук');
    Object.keys(d.keys||{}).sort(function(a,b){return d.keys[b].length-d.keys[a].length;}).some(function(key){
      var padded=' '+phrase+' ', part=' '+d.keys[key]+' ';
      if(padded.indexOf(part)<0)return false;
      special=['','press_key','key',key];option=d.keys[key];
      phrase=padded.replace(part,' ').trim();return true;
    });
  } else if ((match=/(^| )(режим|скорость) ([а-я0-9]+)(?= |$)/.exec(phrase))) {
    special=match[2]==='режим'?['','set_mode','mode',null]:['','set_fan','fan',null];
    option=({'один':'1','два':'2','три':'3','обогрев':'нагрев'})[match[3]]||match[3];
    phrase=phrase.replace(match[0],' ').replace(/ +/g,' ').trim();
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
  // A white preset is resolved per lamp, using its advertised Kelvin range.
  var preset=null, rest=words.join(' ');
  var white=/(^| )(?:полностью |максимально )?(теплый|холодный|нейтральный) (?:белый )?(свет|цвет)(?= |$)/.exec(rest);
  if(white){
    if(verb&&['сделай','установи','поставь','выставь'].indexOf(verb)<0)
      return fail('Скажите «Установи холодный свет» и назовите комнату.');
    verb='установи';unit='kelvin';preset=white[2];
    rest=rest.replace(white[0],' ').replace(/ +/g,' ').trim();
    if(!rest||/^(в|во|на) /.test(rest))rest=('свет '+rest).trim();
    words=rest.split(' ');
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
  var relative=words.filter(function(w){return /^(ярче|темнее|теплее|холоднее)$/.test(w);});
  var delta=0;
  if(relative.length){
    if(relative.length!==1||special||preset||(verb&&verb!=='сделай')||(unit&&(unit!=='percent'||value<=0)))
      return fail('Укажите одно изменение в процентах.', 'invalid');
    var direction=relative[0];
    words.splice(words.indexOf(direction),1);
    unit=/^(ярче|темнее)$/.test(direction)?'percent':'kelvin';
    delta=(/^(ярче|холоднее)$/.test(direction)?1:-1)*(value||10)/100;
    verb='сделай';
    if(!words.length||/^(в|во|на)$/.test(words[0]))words.unshift('свет');
  }
  if(special&&(unit||(verb&&!(special[1].indexOf('set_')===0&&/^(поставь|установи|включи|выставь)$/.test(verb)))))
    return fail('Укажите одно действие.', 'invalid');
  // A named light and an absolute percentage imply a brightness command.
  if (!verb && unit==='percent' && words.length) verb='включи';
  var rules = special ? [special] : d.rules.filter(function(r) {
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
    if((preset||delta)&&target==='подсветка телевизор')target='подсветка за телевизор';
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
    var byType = {'телевизор':'tv','кран':'valve','кондиционер':'ac','термостат':'thermostat','диммер':'dimmer','фанкойл':'fancoil',
                  'thermostat':'thermostat','air conditioner':'ac','dimmer':'dimmer'};
    var missing=false, limit=false, found = [], invalid = false, seen = Object.create(null);
    catalog.elements.forEach(function(e) {
      if (seen[e.id] || (room && roomKeys[0] !== e.room)) return;
      if (context.length && context.indexOf(e.room)<0) return;
      if (selected && selected.indexOf(e.id)<0) return;
      if (localLights && lights.indexOf(e.id)<0) return;
      var light = e.type === 'light' || e.type === 'dimmer';
      var cover = e.type === 'curtain' || e.type === 'roller';
      var named = [e.title].concat(e.aliases).some(function(s) {return norm(s) === target;});
      if(special&&group)return;
      if(target==='телевизор'&&e.type!=='tv')return;
      if (!selected && target === 'свет' && group && !light && !localLights) return;
      if (!selected && target && byType[target] !== e.type && !localLights && !named && !(light && target === 'свет') && !(cover && target === 'штора')) return;
      rules.some(function(r) {
        var schema = e.actions[r[1]];
        if (!schema) return false;
        var p = schema.properties[r[2]], v = unit ? value : r[3], args = {};
        if(r[1]==='close_valve')p={};
        if(e.options&&e.options[r[1]]){
          var labels=e.options[r[1]];
          var keys=Object.keys(labels).filter(function(k){return clean(labels[k])===option;});
          if(keys.length!==1)return false;
          v=keys[0];
        }
        if (!p || (p.enum && p.enum.indexOf(v) < 0)) return false;
        if(preset){
          v=preset==='теплый'?p.minimum:preset==='холодный'?p.maximum:Math.max(p.minimum,Math.min(4000,p.maximum));
          if(!isFinite(v)){invalid=true;return false;}
        }
        if(delta){
          var current=(e.levels||{})[r[1].slice(4)];
          if(typeof current!=='number'||!isFinite(current)||current<p.minimum||current>p.maximum){
            missing=true;return false;
          }
          v=Math.max(p.minimum,Math.min(p.maximum,Math.round(current+delta*(p.maximum-p.minimum))));
          if(v===current){limit=true;return false;}
        }
        var steps = (v - p.minimum) / p.step;
        if (unit && (v < p.minimum || v > p.maximum || (p.step && Math.abs(steps - Math.round(steps)) > 1e-7))) {
          invalid = true; return false;
        }
        if(r[2])args[r[2]] = v;
        var item={id:e.id, room:catalog.rooms[e.room] || e.room, title:e.title, action:r[1], args:args, unit:p.unit || ''};
        if(delta)item.expected=current;
        if(option)item.option=option;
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
    if(missing)return fail('Нет свежих данных об уровне света. Повторите позже.', 'invalid');
    if(limit&&!found.length)return fail('Свет уже на пределе диапазона.');
    if (invalid && (group || !found.length)) return fail('Значение вне диапазона или не соответствует шагу.', 'invalid');
    if (!found.length) return fail('Нет совпадения. Проверьте комнату, название и доступные действия.');
    if (found.length>32 && group) return fail('В группе больше 32 устройств. Укажите комнату.', 'invalid');
    return {house:house,status:found.length > 1 && !group ? 'ambiguous' : 'ready', items:found, group:group};
  }
}
if (typeof module !== 'undefined') module.exports = parseVoice;
