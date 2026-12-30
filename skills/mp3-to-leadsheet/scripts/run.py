"""Local transcription, listening review and export entry point."""
import argparse
import json
import math
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path

from audio_io import dump, load, separate
from engrave import meter_length, render
from notation import parse_chord, voice, write_xml
from transpose import display_key, fifths, lower, pc

def summarize(song):
    bars = song['bars']
    return dict(title=song['title'], key=display_key(song['tonic'],song['mode']),
                bpm=song['bpm'], meter=song['meter'], bars=len(bars),
                notes=sum(len(b['notes']) for b in bars),
                lyrics=sum(bool(n.get('ly')) for b in bars for n in b['notes']),
                chords=sum(len(b['chords']) for b in bars))

def prepare(args):
    from analyze import analyze
    w = args.work
    target = w/'score.json'
    if target.exists() and not args.regrid:
        raise ValueError('已存在工作谱。可以直接 review 或 export，用 --regrid 仅刷新分析和 draft.json。')
    meta = separate(args.audio, w, args.model)
    title = load(target)['title'] if target.exists() else meta['title']
    song = analyze(w, args.title or title, bpm=args.bpm, meter=args.meter,
                   tonic=args.tonic, mode=args.mode, downbeat=args.downbeat)
    dump(w/'draft.json', song)
    if not target.exists():
        dump(target, song)
    info = load(w/'analysis.json')
    ranked = info['key_candidates']
    if len(ranked)>1 and ranked[0][2]-ranked[1][2]<.07:
        print('调性候选接近，请结合终止式和实际落音复核。')
    print(json.dumps({**summarize(song), 'draft':str(w/'draft.json'),
                      'key_candidates':info['key_candidates'], 'downbeat':info['downbeat'],
                      'embedded_lyrics':(w/'embedded-lyrics.txt').exists()},ensure_ascii=False))

def attacks(song):
    tied = False
    for b in song['bars']:
        group = []
        for n in b['notes']:
            if not tied:
                group.append(n)
            tied = n.get('tie',False)
        yield group

def review(args, song):
    bars = song['bars']
    a,b = args.start, args.end or min(args.start+7,len(bars))
    if not 1 <= a <= b <= len(bars):
        raise ValueError(f'选择 1 到 {len(bars)} 之间的小节')
    print('小节   秒   字位数   和弦@tick   |   音高@tick+时值 (~延音)')
    for i, (bar, syllables) in enumerate(zip(bars,attacks(song)),1):
        if a <= i <= b:
            ch = ' '.join(f"{c['name']}@{c['t']}" for c in bar['chords'])
            notes = ' '.join(f"{n['p']}@{n['t']}+{n['d']}"+('~' if n.get('tie') else '')+n.get('ly','') for n in bar['notes'])
            print(f"{i:3} {bar['time']:7.2f} {len(syllables):2}   {ch}  |  {notes}")
    if args.track:
        start = max(0,bars[a-1]['time']-.12)
        end = bars[b-1]['time']+bars[b-1]['duration']+.15
        target = args.work/f'{args.track}-{a}-{b}.mp3'
        subprocess.run(['ffmpeg','-v','error','-y','-nostdin','-ss',str(start),
                        '-i',str(args.work/(args.track+'.wav')),'-t',str((end-start)/args.speed),
                        '-ac','1','-ar','24000','-af',f'atempo={args.speed}','-b:a','64k',str(target)],check=True)
        print(target)

def lyrics(args,song):
    groups = dict(enumerate(attacks(song),1))
    done = set()
    for line in args.file.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        bar,*tokens = line.split()
        i = int(bar)
        if i not in groups or i in done or len(tokens) != len(groups[i]):
            raise ValueError(f'第 {i} 小节不存在、重复或字数不符，期望 {len(groups.get(i,[]))}，读取 {len(tokens)}。本次未写入。')
        done.add(i)
        for n,t in zip(groups[i],tokens):
            if t == '_':
                n.pop('ly',None)
            else:
                n['ly'] = t
    check(song)
    tmp = args.work/'score.tmp'
    dump(tmp,song)
    tmp.replace(args.work/'score.json')
    print(json.dumps(summarize(song),ensure_ascii=False))

def check(song):
    if not song['title'].strip() or not song['bars'] or not 0<song['bpm']<1000:
        raise ValueError('需要曲名、有效速度和至少一个小节')
    key, mode, meter = song['tonic'],song['mode'],song['meter']
    last_end = None
    offset = 0
    tied = None
    for i,b in enumerate(song['bars'],1):
        key,mode,meter = b.get('tonic',key),b.get('mode',mode),b.get('meter',meter)
        size = b['length']
        def require(valid,why):
            if not valid:
                raise ValueError(f'第 {i} 小节 · {why}')
        require('mode' not in b or 'tonic' in b,'局部调性需同时填写主音和调式')
        require(abs(fifths(key,mode)) <= 7,'请选择七个升降号以内的等音调')
        require(isinstance(size,int) and 0<size<=meter_length(meter,song['ppq']),'小节长度与拍号不符')
        require(b['time']>=0 and b['duration']>0 and math.isfinite(b['duration']+b['time']),'起止时间错误')
        require(last_end is None or abs(b['time']-last_end)<.002,'小节时间不连续，检查上一小节的 duration')
        last_end = b['time']+b['duration']
        pos = 0
        for n in b['notes']:
            t,d,p = n['t'],n['d'],n['p']
            require(all(isinstance(x,int) for x in (t,d,p)) and pos<=t and d>0 and t+d<=size,'人声音符重叠或跨界')
            require(0<=p<=127 and 0<=n.get('grace',p)<=127,'音高越界')
            if tied:
                require(tied==(offset+t,p) and not n.get('ly'),'延音必须紧接同音，延续处不再填词')
            pos = t+d
            tied = (offset+pos,p) if n.get('tie') else None
        offset += size
        pos = -1
        for c in b['chords']:
            require(isinstance(c['t'],int) and pos<c['t']<size,'和弦起点重复或越界')
            pos = c['t']
            root,_,bass = parse_chord(c['name'])
            if 'left' in c and 'right' in c:
                notes = c['left']+c['right']
                require(all(isinstance(p,int) and 0<=p<=127 for p in notes),'钢琴音高越界')
                require((not notes and not root) or (root and notes and min(notes)%12==pc(bass or root)),'最低音与和弦不符')
    if tied:
        raise ValueError('末尾延音没有接续音符')

def check_editions(original, lowered):
    """Read the actual exported notes, including grace notes and both piano staves."""
    def extract(path,shift):
        xml = ET.parse(path)
        for part in xml.findall('part'):
            for bar in part.findall('measure'):
                yield part.get('id'),bar.get('number')
                for n in bar.findall('note'):
                    p = n.find('pitch')
                    midi = None
                    if p is not None:
                        midi = (12*(1+int(p.findtext('octave'))) + pc(p.findtext('step'))
                                + int(p.findtext('alter','0')) + shift)
                    yield (midi,n.findtext('duration'),n.findtext('staff'),n.findtext('lyric/text'),
                           n.find('chord') is not None,[t.get('type') for t in n.findall('tie')])
                for h in bar.findall('harmony'):
                    def value(kind):
                        node = h.find(kind)
                        if node is None or h.findtext('kind')=='none':
                            return None
                        return (pc(node.findtext(kind+'-step'))+int(node.findtext(kind+'-alter','0'))+shift)%12
                    yield value('root'),h.find('kind').get('text'),value('bass'),h.findtext('offset','0')
    for before,after in zip(extract(original,-2),extract(lowered,0),strict=True):
        if before!=after:
            raise ValueError(f'降全音复核失败 · 预期 {before}，实际 {after}')


def publish(stage, name):
    for n in range(1,10000):
        candidate = stage.parent/(name if n==1 else f'{name} ({n})')
        if not candidate.exists():
            stage.rename(candidate)
            return candidate
    raise FileExistsError(name)

def export(args,song):
    w = args.work
    check(song)
    voice(song)
    check(song)
    song['edition'] = '原调'
    second = lower(song)
    second['edition'] = '降全音'
    check(second)
    name = re.sub(r'[/\\:\x00-\x1f]','-',song['title']).strip('. ')[:54] or '弹唱'
    args.out.mkdir(parents=True,exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=args.out,prefix='.engraving-'))
    try:
        for s,base in [(song,w),(second,w/'lowered')]:
            key = display_key(s['tonic'],s['mode'])
            stem = f"{name}-{s['edition']}-{key}"
            pdf = stage/(stem+'.pdf')
            xml = stage/(stem+'.musicxml')
            layout = render(s,base,pdf)
            dump(base/'voiced.json',s)
            printed = deepcopy(s)
            for row,nxt in zip(layout,layout[1:]):
                printed['bars'][row['b']-1]['break' if row['page']==nxt['page'] else 'page'] = True
            write_xml(printed,xml)
            parts = ET.parse(xml).findall('part')
            if len(parts)!=2 or any(len(p.findall('measure'))!=len(s['bars']) for p in parts):
                raise ValueError('MusicXML 小节数或声部数错误')
            if s is song:
                original, original_xml = pdf, xml
            else:
                check_editions(original_xml,xml)
        if not args.no_player:
            from player import build_player
            (w/'voicings.pdf').unlink(missing_ok=True)
            build_player(song,w,original,stage/(name+'-跟唱.html'))
            if (w/'voicings.pdf').is_file():
                shutil.copyfile(w/'voicings.pdf',stage/(name+'-开放式和弦手型.pdf'))
        dest = publish(stage,name+'-弹唱谱')
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print(json.dumps({**summarize(song),'lowered':display_key(second['tonic'],second['mode']),
                      'output':str(dest),'files':sorted(p.name for p in dest.iterdir())},ensure_ascii=False))

def main():
    parser = argparse.ArgumentParser(prog='score', description='本地 MP3 弹唱谱工作流',
                                     epilog='离线检查用 score doctor，初始化用 score setup [--install-system] [htdemucs|htdemucs_ft]')
    commands = parser.add_subparsers(dest='cmd',required=True)
    for name in ('prepare','review','lyrics','export'):
        p = commands.add_parser(name)
        p.add_argument('--work',required=True,type=Path)
        if name=='prepare':
            p.add_argument('audio',type=Path)
            p.add_argument('--title')
            p.add_argument('--model',default='htdemucs',choices=['htdemucs','htdemucs_ft'])
            p.add_argument('--bpm',type=float)
            p.add_argument('--meter')
            p.add_argument('--tonic')
            p.add_argument('--mode',choices=['major','minor'])
            p.add_argument('--downbeat',type=float)
            p.add_argument('--regrid',action='store_true',help='重新分析到 draft.json，保留 score.json')
        elif name=='review':
            p.add_argument('--start',type=int,default=1)
            p.add_argument('--end',type=int)
            p.add_argument('--track',choices=['mix','vocals','accompaniment','bass'])
            p.add_argument('--speed',type=float,default=1.)
        elif name=='lyrics':
            p.add_argument('file',type=Path)
        elif name=='export':
            p.add_argument('--out',type=Path,required=True)
            p.add_argument('--no-player',action='store_true',help='只排两套合谱')
    args = parser.parse_args()
    args.work = args.work.expanduser().resolve()
    if args.cmd=='prepare':
        return prepare(args)
    if args.cmd=='export':
        args.out = args.out.expanduser().resolve()
    if args.cmd=='review' and not .5<=args.speed<=2:
        parser.error('speed must be between 0.5 and 2')
    return {'export':export,'review':review,'lyrics':lyrics}[args.cmd](args,load(args.work/'score.json'))

if __name__=='__main__':
    main()
