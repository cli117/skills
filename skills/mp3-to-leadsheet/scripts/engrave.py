"""Render a three-staff lead sheet from the same timed notes as the player."""
import json,os,subprocess,shutil,re,sys
from pathlib import Path
from fractions import Fraction
from notation import spell,split_duration,duration_info
from transpose import display_key
from audio_io import dump

TEMPLATE=Path(__file__).resolve().parent.parent/'assets/score.ly'
def quoted(text):
    return json.dumps(' '.join(str(text).split()),ensure_ascii=False)

def lily_name(s):
    return s[0].lower()+{'b':'es','#':'is','':''}[s[1:]]

def note_name(n,k,mode,chord=None):
    m=re.fullmatch(r'([A-G][b#]?)(-?\d+)',spell(n,k,mode,chord))
    oct=int(m[2])-3
    return lily_name(m[1])+("'"*oct)+(','*(-oct))

def mark(text):
    pieces=re.split('([#b♯♭])',text)
    return r'\markup \concat { '+' '.join(
        r'\raise #0.30 \fontsize #-2 \flat' if c in ('b','♭') else
        r'\raise #0.67 \fontsize #-2 \sharp' if c in ('#','♯') else quoted(c)
        for c in pieces if c)+' }'

def lines_for(song):
    ends=[];first=0;weight=0
    for i,b in enumerate(song['bars']):
        n=max(6,len(b['notes'])+len(b['chords'])*.75,
              sum(len(c['name'])+1 for c in b['chords'])/2.3,
              sum(len(v.get('ly',''))+1 for v in b['notes'])/3.4)
        if i>first and (weight+n>34 or i-first>=4):
            ends.append(i);first=i;weight=0
        weight+=n
        if b.get('break') or b.get('page'):
            ends.append(i+1);first=i+1;weight=0
    count=len(song['bars'])
    if not ends or ends[-1]<count:ends.append(count)
    if len(ends)>1 and ends[-1]-ends[-2]==1 and ends[-2]-(ends[-3] if len(ends)>2 else 0)>2:
        prev=song['bars'][ends[-2]-1]
        if not prev.get('break') and not prev.get('page'):ends[-2]-=1
    return ends

def meter_length(meter,ppq):
    return int(Fraction(meter)*4*ppq)

def write_source(song):
    key,mode,ppq=song['tonic'],song['mode'],song['ppq']
    parts={s:[] for s in ('VOCAL','LYRICS','HARMONY','RIGHT','LEFT')}
    ends=lines_for(song)
    carry=None
    unit=4*ppq
    meter=song['meter']
    last_len=None
    vmark=r'\once \override NoteHead.color = #(rgb-color 0.08 0.14 0.16) '
    for i,b in enumerate(song['bars'],1):
        pos=0;size=b['length'];mel=[];piano=[[],[]];ly=[];ch=[]
        shared=''
        if i==1 or 'tonic' in b:
            key,mode=b.get('tonic',key),b.get('mode',mode)
            shared+=fr'\key {lily_name(key)} \{mode} '
        if i==1 or 'meter' in b:
            meter=b.get('meter',meter)
            shared+=fr'\numericTimeSignature \time {meter} '
            last_len=meter_length(meter,ppq)
        clock=''
        if size!=last_len:
            clock=fr'\set Timing.measureLength = #(bar-length {size} {unit}) '
            last_len=size
        shared+=clock
        mel.append(shared)
        if b.get('section'):
            mel.append((r'\bar "||" ' if i>1 else '')+r'\sect '+quoted(b['section']))
        def emit(out,t,d,what,tail=False,style=None):
            if not d:return
            ticks=split_duration(t,d,ppq,meter)
            for j,n in enumerate(ticks):
                kind,dotted,trip=duration_info(n,ppq)
                num={'whole':'1','half':'2','quarter':'4','eighth':'8','16th':'16','32nd':'32','64th':'64','128th':'128'}[kind]
                atom=what+num+('.' if dotted else '')
                if style is not None:
                    if j==0:
                        atom=vmark+atom
                        if style.get('grace') is not None:atom=r'\appoggiatura '+note_name(style['grace'],key,mode)+'16 '+atom
                        if style.get('slur')=='start':atom+='('
                    if j==len(ticks)-1 and style.get('slur')=='stop':atom+=')'
                if what!='r' and (tail or j+1<len(ticks)):atom+='~'
                out.append(r'\tuplet 3/2 { '+atom+' }' if trip else atom)
        def lyrics(text,d):
            if not d:return
            syllable=quoted(text.removesuffix('-')) if text else r'\skip '
            ly.append(syllable+f'1*{d}/{unit}'+(' --' if text.endswith('-') else ''))
        for v in b['notes']:
            t,d=v['t'],v['d']
            emit(mel,pos,t-pos,'r');lyrics('',t-pos)
            emit(mel,t,d,note_name(v['p'],key,mode),v.get('tie',False),v)
            lyrics(v.get('ly',''),d);pos=t+d
        if not b['notes']:mel.append(f'R1*{size}/{unit}')
        else:emit(mel,pos,size-pos,'r')
        lyrics('',size-pos)
        seg=[(c['t'],c,True) for c in b['chords']]
        if not seg or seg[0][0]:seg.insert(0,(0,carry,False))
        for j,(t,c,hit) in enumerate(seg):
            stop=seg[j+1][0] if j+1<len(seg) else size
            d=stop-t
            if hit:
                ch.append(r'\once \override ChordName.text = '+mark(c['name'])+f' c1*{d}/{unit}')
            else:ch.append(f's1*{d}/{unit}')
            following=song['bars'][i]['chords'] if i<len(song['bars']) else []
            tied=stop==size and i<len(song['bars']) and (not following or following[0]['t']>0)
            for h,side in enumerate(('right','left')):
                pitches=c[side] if c else []
                stack='<'+' '.join(note_name(n,key,mode,c['name']) for n in pitches)+'>' if pitches else 'r'
                if stack=='r' and d==size:piano[h].append(f'R1*{size}/{unit}')
                else:emit(piano[h],t,d,stack,tied)
            carry=c
        br=r'\bar "|."' if i==len(song['bars']) else r'| \pageBreak' if b.get('page') else r'| \break' if i in ends else '|'
        parts['VOCAL'].append(' '.join(mel)+' '+br)
        parts['LYRICS'].append(' '.join(ly))
        parts['HARMONY'].append(' '.join(ch)+' |')
        parts['RIGHT'].append(shared+' '.join(piano[0])+' |')
        parts['LEFT'].append(shared+' '.join(piano[1])+' |')
    args={s:'\n'.join(values) for s,values in parts.items()}
    if sys.platform == 'linux':
        args.update(HEADING='Noto Sans CJK SC Bold',BODY='Noto Sans CJK SC',
                    TEXT='Noto Sans CJK SC',CHORD='Noto Sans CJK SC Bold')
    else:
        args.update(HEADING='Hiragino Sans GB W6',BODY='Hiragino Sans GB W3',
                    TEXT='Avenir Next Medium',CHORD='Avenir Next Bold')
    pretty=display_key(song['tonic'],song['mode'])
    title=song['title']
    text=f"{pretty}     {song['meter']}     ♩ = {song['bpm']:.1f}".removesuffix('.0')
    args.update(TITLE=quoted(title),SIZE=str(3 if len(title)<=18 else 1 if len(title)<=32 else -1),
                LABEL=quoted(text),FOOT=quoted('人声与钢琴   ·   '+pretty+'   /   '+song.get('edition','原调')))
    return re.sub(r'@([A-Z]+)@',lambda m:args[m[1]],TEMPLATE.read_text()),ends

def geometry(pdf,song,ends):
    import pymupdf as pm
    result=[];first=1
    with pm.open(pdf) as pages:
        for page in pages:
            paths=[a['rect'] for a in page.get_drawings()]
            lines=sorted(r.y0 for r in paths if r.width>page.rect.width*.75 and r.height<.1)
            # Header and footer rules are isolated from the five-line staves.
            lines=[y for y in lines if sum(abs(t-y)<19 for t in lines)>=5]
            if len(lines)%15 or not lines:raise ValueError(f'Staff layout on page {page.number+1}: {len(lines)} lines')
            heads=[];harmony=[]
            for block in page.get_text('rawdict')['blocks']:
                for line in block.get('lines',[]):
                    for span in line['spans']:
                        for g in span['chars']:
                            if g['c']==' ':continue
                            x,y=g['origin']
                            if span['color']==0x142429:
                                heads.append((x+(g['bbox'][2]-g['bbox'][0])/2,y))
                            if span['color']==0x113740:harmony.append((x,y))
            for j in range(0,len(lines),15):
                last=ends[len(result)]
                top0,vm,rm,lm=lines[j],lines[j+2],lines[j+7],lines[j+12]
                hx=sorted(t for t in heads if abs(t[1]-vm)<30)
                cx=sorted(t for t in harmony if vm-65<t[1]<vm)
                bars=[];step=(vm-top0)/2
                for x in sorted(r.x0 for r in paths if abs(r.y0-top0)<.22 and abs(r.height-step*4)<.4 and r.width<1.5 and r.x0>60):
                    if not bars or x-bars[-1]>4:bars.append(x)
                cells=song['bars'][first-1:last]
                nnotes=sum(len(b['notes']) for b in cells)
                nchars=sum(len(c['name']) for b in cells for c in b['chords'])
                if len(hx)!=nnotes or len(cx)!=nchars or len(bars)!=len(cells):
                    raise ValueError(f'Layout {first}-{last}: notes {len(hx)}/{nnotes}, symbols {len(cx)}/{nchars}, bars {len(bars)}/{len(cells)}')
                cy=max((t[1] for t in cx),default=vm-18)
                notes=[];chords=[]
                for m,b in enumerate(cells,first):
                    for n in b['notes']:
                        x,y=hx.pop(0)
                        notes.append(dict(m=m,t=n['t'],x=round(x,2),y=round(y,2)))
                    for c in b['chords']:
                        x,y=cx[0]
                        del cx[:len(c['name'])]
                        chords.append(dict(m=m,t=c['t'],x=round(x,2),y=round(cy,2)))
                left=min([77]+[n['x']-4 for n in (notes+chords) if n['m']==first])
                result.append(dict(page=page.number+1,a=first,b=last,top=max(vm-47,0),bottom=lm+31,
                    edges=[round(x,2) for x in [left]+bars],vocal_y=vm,right_y=rm,left_y=lm,chord_y=cy,notes=notes,chords=chords))
                first=last+1
    if first!=len(song['bars'])+1:raise ValueError('Incomplete PDF')
    for a,b in zip(result,result[1:]):
        if a['page']==b['page'] and a['bottom']>b['top']:
            a['bottom']=b['top']=(a['bottom']+b['top'])/2
    return result

def render(song,work,pdf):
    work.mkdir(parents=True,exist_ok=True)
    src,ends=write_source(song)
    ly=work/'score.ly'; ly.write_text(src)
    exe=os.environ.get('LILYPOND') or shutil.which('lilypond') or str(Path.home()/'.local/share/mp3-to-leadsheet/lilypond/bin/lilypond')
    log=work/'engrave.log'
    with log.open('w') as f:
        subprocess.run([exe,'-dno-point-and-click','-o',str(work/'score'),str(ly)],stdout=f,stderr=f,check=True)
    if 'warning:' in log.read_text():print('请检查排谱提示',log)
    source=work/'score.pdf'
    layout=geometry(source,song,ends)
    dump(work/'layout.json',layout)
    shutil.copyfile(source,pdf)
    return layout
