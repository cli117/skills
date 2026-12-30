"""Offline singing practice from one prepared score and its local vocal stem."""
import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image
import pymupdf as fitz
import soundfile as sf

from notation import spell

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
RATE = 44100
SLOWEST = .65  # Same as the slowest button in the template.


def encode(raw):
    return base64.b64encode(raw).decode('ascii')


def mp3(path, audio, stereo=False):
    wav = path.with_suffix('.wav')
    sf.write(wav, audio, RATE, subtype='PCM_24')
    options = ['-joint_stereo', '0', '-b:a', '160k'] if stereo else ['-b:a', '112k']
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', wav,
                    '-c:a', 'libmp3lame', *options, path], check=True)
    return encode(path.read_bytes())


def at(bar, tick):
    return round(bar['time'] + bar['duration'] * tick / bar['length'], 6)


def sing_track(song, work, tmp):
    vocal, rate = sf.read(work/'vocals.wav', dtype='float32', always_2d=True)
    if rate != RATE:
        raise ValueError('vocals.wav must be 44100 Hz')
    vocal = vocal.mean(axis=1)
    bars = song['bars']
    duration = max(len(vocal)/rate, at(bars[-1], bars[-1]['length']))
    guide = np.zeros(round(duration*rate), dtype=np.float32)
    notes = []
    tied = False
    for bar in bars:
        for n in bar['notes']:
            start = at(bar, n['t'])
            end = at(bar, n['t'] + n['d'])
            if tied and n['p'] == notes[-1][2]:
                notes[-1][1] = end
            else:
                if n.get('grace') is not None:
                    cut = start + min(.14, (end-start)*.28)
                    notes.append([start, cut, n['grace']])
                    start = cut
                notes.append([start, end, n['p']])
            tied = n.get('tie', False)
    for start, end, pitch in notes:
        a, b = max(0, round(start*rate)), min(len(guide), round((end+.085)*rate))
        if b <= a:
            continue
        t = np.arange(b-a)/rate
        phase = t * (2*np.pi*440*2**((pitch-69)/12))
        tone = np.sin(phase) + .24*np.sin(2*phase) + .1*np.sin(3*phase)
        stop = end-start-min(.04, (end-start)*.12)
        env = (1-np.exp(-t/.007))*np.exp(-np.maximum(0, t-stop)/.018)
        guide[a:b] += .255*tone*env*(.67 + .33*np.exp(-t/.2))
    channels = np.zeros((len(guide), 2), dtype='float32')
    channels[:len(vocal), 0] = np.tanh(vocal * min(5, .77/max(.01, np.max(abs(vocal)))))
    channels[:, 1] = guide
    return duration, 'data:audio/mpeg;base64,' + mp3(tmp/'practice.mp3', channels, True)


def hand_data(song, duration):
    bank, events, variants = {}, [], {}
    tonic, mode = song['tonic'], song['mode']
    for m, bar in enumerate(song['bars'], 1):
        tonic, mode = bar.get('tonic', tonic), bar.get('mode', mode)
        for c in bar['chords']:
            name = c['name']
            voice = None
            if name != 'N.C.':
                pair = tuple(tuple(c[k]) for k in ('left', 'right'))
                if not all(pair):
                    raise ValueError(f'Missing two-hand voicing at bar {m}: {name}')
                forms = variants.setdefault(name, {})
                if pair not in forms:
                    voice = str(len(bank))
                    forms[pair] = voice
                    labels = [' '.join(spell(p, tonic, mode, name) for p in hand) for hand in pair]
                    bank[voice] = dict(name=name, left=labels[0], right=labels[1], pitches=pair,
                                       bar=m, length=2.6)
                voice = forms[pair]
            events.append(dict(t=at(bar, c['t']), m=m, q=c['t'], name=name, voice=voice))
    for forms in variants.values():
        for number, key in enumerate(forms.values(), 1):
            bank[key]['variant'] = str(number) if len(forms)>1 else ''
    for e, nxt in zip(events, events[1:] + [{'t':duration}]):
        if e['voice'] is not None:
            v = bank[e['voice']]
            # Natural piano decay; never stretch it into the next MP3 slice.
            v['length'] = max(v['length'], min(18, (nxt['t']-e['t'])/SLOWEST+.08))
    return events, bank


def render_piano(notes, tmp):
    if sys.platform == 'linux':
        import pretty_midi
        piano = pretty_midi.Instrument(program=0)
        piano.notes = [pretty_midi.Note(vel, p, start, end) for start, end, p, vel in notes]
        # Render offline with the bundled TimGM6mb bank or a local GM SoundFont.
        samples = piano.fluidsynth(fs=RATE, synthesizer=os.getenv('LEADSHEET_SOUNDFONT'))
        samples /= 32768
        sf.write(tmp/'bank.wav', samples, RATE, subtype='FLOAT')
        return
    (tmp/'piano.tsv').write_text(''.join(
        f'{start:.6f}\t{end:.6f}\t{p}\t{vel}\n' for start, end, p, vel in notes))
    (tmp/'modules').mkdir()
    subprocess.run(['swiftc', '-module-cache-path', tmp/'modules', ASSETS/'piano-render.swift',
                    '-o', tmp/'render'], check=True)
    subprocess.run([tmp/'render', tmp/'piano.tsv', tmp/'bank.wav'], check=True)


def piano_audio(bank, tmp):
    if not bank:
        return ''
    offset = .45
    notes = []
    for v in bank.values():
        v['offset'] = round(offset, 6)
        end = offset + v['length']
        left, right = v.pop('pitches')
        for p in left + right:
            vel = (73 if p==left[0] else 60) if p in left else (68 if p==right[-1] else 62)
            notes.append((offset, end, p, vel))
        offset = end + 1.15
    render_piano(notes, tmp)
    audio = np.zeros(round(offset*RATE), dtype='float32')
    with sf.SoundFile(tmp/'bank.wav') as f:
        for v in bank.values():
            first = round(v['offset']*RATE)
            f.seek(first)
            block = f.read(round((v['length']+.55)*RATE), dtype='float32', always_2d=True).mean(axis=1)
            rms = np.mean(block[:RATE]**2)**.5
            if rms < 1e-6:
                raise ValueError('Piano rendered silence')
            block *= min(.137/rms, .77/np.max(abs(block)))
            block[-RATE//4:] *= np.linspace(1,0,RATE//4)
            audio[first:first+len(block)] = block
    return mp3(tmp/'open.mp3', audio)


def png(page, rect, scale=3.3):
    pix = page.get_pixmap(clip=rect, matrix=fitz.Matrix(scale,scale), alpha=False)
    image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    fp = io.BytesIO()
    image.quantize(96, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(fp, format='PNG')
    return 'data:image/png;base64,' + encode(fp.getvalue())


def lily_note(note):
    letter, accidental, octave = re.fullmatch(r'([A-G])([#b]*)(-?\d+)', note).groups()
    octaves = int(octave)-3
    return (letter.lower() + accidental.replace('b', 'es').replace('#', 'is')
            + "'"*max(octaves,0) + ','*max(-octaves,0))


def chart(song, bank, work, tmp):
    """One mini grand staff per voicing. Reuse these vector cells in the chart PDF."""
    if not bank:
        return ''
    source = [(ASSETS/'hand.ly').read_text(), r'\book {']
    for v in bank.values():
        source.append(r'\bookpart { \score { \new PianoStaff <<')
        for hand, clef in [('right','treble'), ('left','bass')]:
            notes = ' '.join(map(lily_note, v[hand].split()))
            source.append(r'\new Staff { \clef '+clef+r' \time 2/1 s1 <'+notes+'>1 }')
        source.append('>> } }')
    source.append('}')
    (tmp/'hands.ly').write_text('\n'.join(source))
    lily = os.environ.get('LILYPOND') or shutil.which('lilypond') or Path.home()/'.local/share/mp3-to-leadsheet/lilypond/bin/lilypond'
    subprocess.run([lily,'-dno-point-and-click','--loglevel=ERROR','-o',tmp/'hands',tmp/'hands.ly'],check=True)
    cards = fitz.open(tmp/'hands.pdf')
    document = fitz.open()
    if len(cards) != len(bank):
        raise ValueError('LilyPond hand count mismatch')
    ink=(.075,.20,.23)
    teal=(.04,.38,.39)

    def write(x,y,text,size,font='helv',color=ink,center=False,width=510):
        size = min(size, width/max(1,fitz.get_text_length(text,fontname=font,fontsize=1)))
        if center:
            x -= fitz.get_text_length(text,fontname=font,fontsize=size)/2
        page.insert_text((x,y),text,fontsize=size,fontname=font,color=color)

    for i,v in enumerate(bank.values()):
        if i%30==0:
            page = document.new_page(width=595,height=842)
            write(32,39,song['title'],17,'china-s',width=325)
            write(404,38,'钢琴开放排列',11,'china-s',teal)
            write(532,38,f'{i//30+1} / {(len(bank)+29)//30}',9)
            page.draw_line((32,50),(563,50),color=teal,width=.65)
            write(32,68,'双手同时按下，上谱表为右手，下谱表为左手。数字表示音区，C4 为中央 C。',9,'china-s')
        x, y = 85.5+(i%5)*106, 83+(i%30//5)*120
        label = v['name'] + (' ('+v['variant']+')' if v['variant'] else '')
        write(x,y+10,label,11,'hebo',ink,True,98)
        region = fitz.Rect(x-49,y+13,x+49,y+94)
        page.show_pdf_page(region,cards,i)
        write(x,y+103,'R   '+v['right'],8.4,'hebo',teal,True,99)
        write(x,y+114,'L   '+v['left'],8.4,'hebo',ink,True,99)
        v['img'] = png(cards[i],cards[i].rect)
    document.set_metadata({'title':song['title']+' · 钢琴开放排列'})
    path = work/'voicings.pdf'
    document.save(path,garbage=4,deflate=True)
    cards.close()
    document.close()
    return encode(path.read_bytes())


def staff_index(note):
    return 7*int(re.search(r'-?\d+$', note)[0]) + 'CDEFGAB'.index(note[0])


def held_x(page, box, x0, x1, keys):
    """Locate a tied chord after a barline, where no chord symbol is printed."""
    clip = fitz.Rect(box.x0+x0, box.y0+keys[0][1]-10, box.x0+x1, box.y1)
    found = []
    for block in page.get_text('rawdict', clip=clip)['blocks']:
        for line in block.get('lines', []):
            for span in line['spans']:
                if not span['font'].startswith('Emmentaler'):
                    continue
                for c in span['chars']:
                    x, y = c['origin']
                    width = c['bbox'][2] - c['bbox'][0]
                    if 5.1 < width < 7.4 and c['c'] != ' ':
                        found.append((x+width/2-box.x0,y-box.y0))
    # Require both hands at the expected staff positions to exclude rests and clefs.
    for x,y in sorted(found):
        if abs(y-keys[0][1]-4) < .5 and any(abs(v-keys[1][1]-4) < .5 and abs(x-u)<7
                                             for u,v in found):
            return x
    return None


def rows(song, layout, pdf, events, bank):
    """Map PDF coordinates to each image. Local ticks use the actual length of each bar."""
    result = []
    lookup = {(e['m'],e['q']):i for i,e in enumerate(events)}
    active = None
    with fitz.open(pdf) as doc:
        for sys in layout:
            a, b = sys['a'], sys['b']
            if a != (result[-1]['b']+1 if result else 1) or len(sys['edges']) != b-a+2:
                raise ValueError(f'Non-contiguous layout at bar {a}')
            page = doc[sys['page']-1]
            top = sys['top']
            box = fitz.Rect(20, top, page.rect.width-20, sys['bottom'])
            mid = sys['vocal_y']
            right, left = sys['right_y'], sys['left_y']
            split = (mid+right)/2 + 4 - top
            edges = [x-box.x0 for x in sys['edges']]
            notes = {(n['m'],n['t']): n for n in sys['notes']}
            symbols = {(c['m'],c['t']): c for c in sys['chords']}
            hits, marks, piano = [], [], []
            for m in range(a,b+1):
                bar = song['bars'][m-1]
                ticks = {0, *(c['t'] for c in bar['chords'])}
                x0, x1 = edges[m-a:m-a+2]
                onsets = {n['t'] for n in bar['notes']}
                stops = {n['t'] + n['d'] for n in bar['notes']} - {bar['length']}
                for q in sorted(ticks | onsets | stops):
                    idx = lookup.get((m,q))
                    n, sym = notes.get((m,q)), symbols.get((m,q))
                    time = at(bar, q)
                    x = x0+7 + (x1-x0-7)*q/bar['length']
                    if n:
                        x = n['x']-box.x0
                    elif sym:
                        x = sym['x']-box.x0+3
                    if q not in ticks and q not in onsets:
                        # Release the sung pitch as soon as a notated rest starts.
                        x = max(x, marks[-1]['x']+2)
                    marks.append(dict(m=m,t=time,x=x,y=n['y']-top if n else None))
                    if idx is not None:
                        event = events[idx]
                        active = bank.get(event['voice'])
                        name = event['name']
                        l = sym['x']-box.x0-3 if sym else x-6
                        y = (sym['y'] if sym else sys['chord_y'])-top-10
                        if hits:
                            hits[-1][3] = min(hits[-1][3], l-hits[-1][1])
                        hits.append([idx,l,y,min(max(13,len(name)*5.4+7),box.width-l),15])
                    if q not in ticks:
                        continue
                    keys = []
                    if active:
                        for side, y0, ref in [('right',right,'B4'), ('left',left,'D3')]:
                            ys = [y0-top-(staff_index(p)-staff_index(ref))*2.1
                                  for p in active[side].split()]
                            keys.append([x,min(ys)-4,max(ys)-min(ys)+8])
                        if not sym and not n:
                            x = held_x(page,box,x0,x1,keys) or x
                            marks[-1]['x'] = x
                            for key in keys:
                                key[0] = x
                    piano.append(dict(m=m,t=time,x=x,keys=keys,silent=not active))
            result.append(dict(a=a,b=b,w=box.width,h=box.height,split=split,src=png(page,box),
                               marks=marks,piano=piano,hits=hits,bars=edges[1:]))
    if not result or result[-1]['b'] != len(song['bars']):
        raise ValueError('Layout does not cover the entire score')
    return result


def build_player(song: dict, work: Path, pdf: Path, out: Path) -> None:
    """Write a self-contained practice HTML and the associated voicings PDF."""
    if out.exists():
        raise FileExistsError(out)
    layout = json.loads((work/'layout.json').read_text())
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        tmp = Path(scratch)
        duration, vocal = sing_track(song, work, tmp)
        events, bank = hand_data(song, duration)
        images = rows(song, layout, pdf, events, bank)
        piano = piano_audio(bank, tmp)
        chart_pdf = chart(song, bank, work, tmp)
    bars = song['bars']
    starts = [at(b,0) for b in bars] + [at(bars[-1],bars[-1]['length'])]
    shortcuts = [i for i,b in enumerate(bars,1) if b.get('section')]
    if len(shortcuts)<2:
        shortcuts = [row['a'] for row in images]
    if len(shortcuts)>6:
        shortcuts = [shortcuts[i] for i in np.linspace(0,len(shortcuts)-1,6,dtype=int)]
    payload = dict(title=song['title'], meter=song['meter'], bpm=song['bpm'], duration=duration,
                   starts=starts, rows=images, shortcuts=shortcuts, events=events, bank=bank,
                   vocal=vocal, piano=piano, chartPDF=chart_pdf, scorePDF=encode(pdf.read_bytes()))
    data = json.dumps(payload, ensure_ascii=False, separators=(',',':'), allow_nan=False)
    template = (ASSETS/'player.html').read_text()
    with out.open('x', encoding='utf-8') as f:
        f.write(template.replace('__SONG__', data.replace('<', r'\u003c')))
