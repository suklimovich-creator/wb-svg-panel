"""Build the ES5 control renderer from the trusted, bundled tile templates."""
import json
from pathlib import Path
import sys

from jinja2 import Environment, nodes as n

mac = {}
for module in ['devices', 'ac', '_base', 'basic', 'chart', 'forecast']:
    template = Path('templates/tiles', module + '.j2').read_text(encoding='utf8')
    for m in Environment().parse(template).find_all(n.Macro):
        mac[('base.' if module == '_base' else '') + m.name] = m


def key(t):
    if isinstance(t, n.Name):
        return t.name
    if isinstance(t, n.Getattr):
        return key(t.node) + '.' + t.attr
    return '?'


# Include only macros reachable from the supported entry points.
q = ['tile_' + i for i in ['curtain', 'roller', 'ac', 'fancoil', 'light', 'thermostat', 'dimmer', 'chart', 'forecast', 'clock', 'scenes', 'camera', 'list', 'agenda', 'today', 'valve', 'tv', 'switch']]
for i in q:
    for t in mac[i].find_all(n.Call):
        k = key(t.node)
        if k not in mac and 'base.' + k in mac:
            k = 'base.' + k
        if k in mac and k not in q:
            q.append(k)


def macro(k):
    return 'draw_'+k.replace('.', '_')

def expr(t):
    if t is None: return "''"
    if isinstance(t,n.Const): return json.dumps(t.value,ensure_ascii=False)
    if isinstance(t,n.Name): return '$'+t.name
    if isinstance(t,n.Getattr): return 'get('+expr(t.node)+','+json.dumps(t.attr)+')'
    if isinstance(t,n.Getitem): return 'get('+expr(t.node)+','+expr(t.arg)+')'
    if isinstance(t,(n.List,n.Tuple)): return '['+','.join(map(expr,t.items))+']'
    if isinstance(t,n.Dict): return '{'+','.join(expr(x.key)+':'+expr(x.value) for x in t.items)+'}'
    if isinstance(t,n.Concat): return 'str('+')+str('.join(map(expr,t.nodes))+')'
    if isinstance(t,n.CondExpr):return '('+expr(t.test)+'?'+expr(t.expr1)+':'+expr(t.expr2)+')'
    if isinstance(t,n.Not):return '(!'+expr(t.node)+')'
    if isinstance(t,n.Neg):return '(-'+expr(t.node)+')'
    if isinstance(t,n.Test):
        assert t.name in ('none','defined')
        return '('+expr(t.node)+('===null)' if t.name=='none' else '!==undefined)')
    if isinstance(t,n.Compare):
        left=expr(t.expr)
        checks=[]
        for op in t.ops:
            right=expr(op.expr)
            if op.op=='in':checks.append(right+'.indexOf('+left+')>=0')
            else:checks.append(left+dict(eq='===',ne='!==',lt='<',gt='>',lteq='<=',gteq='>=')[op.op]+right)
            left=right
        return '('+'&&'.join(checks)+')'
    if isinstance(t,n.FloorDiv):return 'Math.floor('+expr(t.left)+'/'+expr(t.right)+')'
    if isinstance(t,n.BinExpr):
        op={n.Add:'+',n.Sub:'-',n.Mul:'*',n.Div:'/',n.Or:'||',n.And:'&&'}[type(t)]
        return '('+expr(t.left)+' '+op+' '+expr(t.right)+')'
    if isinstance(t,n.Filter):
        v=expr(t.node)
        a=expr(t.args[0]) if t.args else '0'
        if t.name=='list':return v
        if t.name in ('selectattr','rejectattr'):
            assert t.args[1].value=='in'
            return '('+v+'||[]).filter(function(x){return '+expr(t.args[2])+'.indexOf(get(x,'+a+'))'+('>=0' if t.name=='selectattr' else '<0')+';})'
        return {'min':'Math.min.apply(null,'+v+')','max':'Math.max.apply(null,'+v+')',
                'round':'round('+v+','+a+')','format':'fixed('+a+','+v+')',
                'length':v+'.length','upper':'str('+v+').toUpperCase()','float':'Number('+v+')',
                'join':v+'.join('+a+')','default':'('+v+'===undefined?'+a+':'+v+')'}[t.name]
    if isinstance(t,n.Call):
        k=key(t.node)
        if k=='PAL.info':return 'p.form'
        if k=='PAL.is_dark':return 'p.dark'
        if k=='range':return json.dumps(list(range(*(x.value for x in t.args))))
        if k=='dict':
            assert len(t.kwargs)==1 and t.kwargs[0].key=='on'
            return 'unlit('+expr(t.args[0])+')'
        if k not in mac:k='base.'+k
        assert k in q and not t.kwargs
        return macro(k)+'('+','.join(map(expr,t.args))+')'
    raise ValueError(t)

def body(nodes,depth=0):
    for t in nodes:
        if isinstance(t,n.Output):
            terms=[]
            for x in t.nodes:
                if isinstance(x,n.TemplateData):
                    terms.append(json.dumps(x.data,ensure_ascii=False))
                elif isinstance(x,n.Call):terms.append(expr(x))
                else:terms.append('esc('+expr(x)+')')
            yield 'out+='+ '+'.join(terms)+';'
        elif isinstance(t,n.Assign) and isinstance(t.target,n.Tuple):
            for x,y in zip(t.target.items,t.node.items):yield 'var '+expr(x)+'='+expr(y)+';'
        elif isinstance(t,n.Assign):yield 'var '+expr(t.target)+'='+expr(t.node)+';'
        elif isinstance(t,n.If):
            for i,b in enumerate([t]+t.elif_):
                yield ('else ' if i else '')+'if('+expr(b.test)+'){'
                yield from body(b.body,depth)
                yield '}'
            if t.else_:
                yield 'else {'
                yield from body(t.else_,depth)
                yield '}'
        elif isinstance(t,n.For):
            assert not t.test and not t.else_
            yield '('+expr(t.iter)+'||[]).forEach(function(item,index){'
            yield 'var $loop={index0:index,index:index+1,first:index===0};'
            if isinstance(t.target,n.Tuple):
                for i,x in enumerate(t.target.items):yield 'var '+expr(x)+'=item['+str(i)+'];'
            else:yield 'var '+expr(t.target)+'=item;'
            yield from body(t.body,depth+1)
            yield '});'
        else:raise ValueError(t)

def generate():
    yield """/* Generated by python tools/compile_controls.py from trusted Jinja macros.
   Data is XML-escaped. No template source or executable strings in the payload. */
function controlMarkup(p){
var $base={LOW:117,BEVEL:p.form.bevel},$fs=p.scale,$uid=p.uid,$rx=p.rx,$LOW=117,$DEPTH=p.form.depth,$NEU=$DEPTH==='neumo';
function str(x){return x==null?'':String(x);}
function get(o,k){if(Array.isArray(o) && k<0)k=o.length+k;var v=o!=null && Object.prototype.hasOwnProperty.call(o,k)?o[k]:undefined;return Array.isArray(v) && !v.length?null:v;}
function unlit(o){var r={};Object.keys(o).forEach(function(k){r[k]=o[k];});r.on=false;return r;}
function esc(x){return str(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&apos;');}
function round(x,d){return Number(Number(x).toFixed(d));}
function fixed(x,fmt){return Number(x).toFixed(fmt==='%.1f'?1:0);}"""
    for k in q:
        m=mac[k]
        yield 'function '+macro(k)+'('+','.join(map(expr,m.args))+'){'
        yield "var out='';"
        for a,v in zip(m.args[len(m.args)-len(m.defaults):],m.defaults):
            yield 'if('+expr(a)+'===undefined)'+expr(a)+'='+expr(v)+';'
        yield from body(m.body)
        yield 'return out;\n}'
    yield "if(p.type==='tv'&&!p.model.tvk)return draw_tile_switch(p.model);"
    yield 'switch(p.type){'
    for k in q:
        if k.startswith('tile_'):yield "case '"+k[5:]+"':return "+macro(k)+"(p.model);"
    yield '}}'

dest=Path('static/js/control-markup.js')
source='\n'.join(generate())+'\n'
if '--check' in sys.argv:
    if dest.read_text(encoding='utf8')!=source:sys.exit('Regenerate control-markup.js')
else:dest.write_text(source,encoding='utf8')
