"""Common pitch spelling, piano voicing and MusicXML export for a lead sheet."""
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import re
from xml.etree import ElementTree as ET

LETTERS = 'CDEFGAB'
NATURAL = dict(zip(LETTERS, (0, 2, 4, 5, 7, 9, 11)))
ALTER = {'': 0, 'b': -1, '#': 1}
SIGN = {v: k for k, v in ALTER.items()}

# Degrees also disambiguate pitch spelling, including thirds and sevenths.
# Each extension is (MusicXML degree, alteration, degree type).
KINDS = {
    '': ('major', '1 3 5'), 'm': ('minor', '1 b3 5'),
    '5': ('power', '1 5'), 'aug': ('augmented', '1 3 #5'),
    'dim': ('diminished', '1 b3 b5'), 'dim7': ('diminished-seventh', '1 b3 b5 bb7'),
    'm7b5': ('half-diminished', '1 b3 b5 b7'),
    'sus2': ('suspended-second', '1 2 5'), 'sus4': ('suspended-fourth', '1 4 5'),
    '6': ('major-sixth', '1 3 5 6'), 'm6': ('minor-sixth', '1 b3 5 6'),
    '6/9': ('major-sixth', '1 3 5 6 9', (9, 0, 'add')),
    'm6/9': ('minor-sixth', '1 b3 5 6 9', (9, 0, 'add')),
    'add9': ('major', '1 3 5 9', (9, 0, 'add')),
    'madd9': ('minor', '1 b3 5 9', (9, 0, 'add')),
    '7': ('dominant', '1 3 5 b7'), 'maj7': ('major-seventh', '1 3 5 7'),
    'm7': ('minor-seventh', '1 b3 5 b7'), 'mMaj7': ('major-minor', '1 b3 5 7'),
    '7sus4': ('suspended-fourth', '1 4 5 b7', (7, -1, 'add')),
    '7b9': ('dominant', '1 3 5 b7 b9', (9, -1, 'add')),
    '7#9': ('dominant', '1 3 5 b7 #9', (9, 1, 'add')),
    '7b5': ('dominant', '1 3 b5 b7', (5, -1, 'alter')),
    '7#5': ('augmented-seventh', '1 3 #5 b7'),
    '7alt': ('dominant', '1 3 b7 #9 b13', (9, 1, 'add'), (13, -1, 'add')),
    '9': ('dominant-ninth', '1 3 5 b7 9'),
    'm9': ('minor-ninth', '1 b3 5 b7 9'), 'maj9': ('major-ninth', '1 3 5 7 9'),
    '9sus4': ('suspended-fourth', '1 4 5 b7 9', (7, -1, 'add'), (9, 0, 'add')),
    '11': ('dominant-11th', '1 3 5 b7 9 11'),
    'm11': ('minor-11th', '1 b3 5 b7 9 11'),
    'maj7#11': ('major-seventh', '1 3 5 7 #11', (11, 1, 'add')),
    '13': ('dominant-13th', '1 3 5 b7 9 13'),
    'm13': ('minor-13th', '1 b3 5 b7 9 13'),
    'maj13': ('major-13th', '1 3 5 7 9 13'),
}
ALIASES = {'M':'', 'maj':'', 'min':'m', 'min7':'m7', 'M7':'maj7', 'M9':'maj9',
           'sus':'sus4', '7sus':'7sus4', 'mMaj7':'mMaj7', 'mM7':'mMaj7', 'mmaj7':'mMaj7',
           'ø7':'m7b5', 'ø':'m7b5', '°':'dim', '°7':'dim7', '+':'aug', '69':'6/9'}


@lru_cache(maxsize=512)
def parse_chord(name):
    name = name.strip().replace('♭', 'b').replace('♯', '#')
    if name in ('N.C.', 'N.C', 'NC', 'N'):
        return None, 'none', None
    match = re.fullmatch(r'([A-G][b#]?)(.*?)(?:/([A-G][b#]?))?', name)
    if not match:
        raise ValueError(f'Invalid chord symbol {name!r}')
    root, quality, bass = match.groups()
    quality = ALIASES.get(quality, quality)
    if quality not in KINDS:
        raise ValueError(f'Unsupported chord quality {quality!r} in {name!r}')
    return root, quality, bass


def _pc(name):
    return (NATURAL[name[0]] + ALTER[name[1:]]) % 12


@lru_cache(maxsize=128)
def key_fifths(tonic, mode):
    n = 'FCGDAEB'.index(tonic[0]) - 1 + ALTER[tonic[1:]] * 7 - (3 if mode == 'minor' else 0)
    return n - 12 if n > 7 else n + 12 if n < -7 else n


def _signature(letter, fifths):
    if fifths < 0:
        return -int(letter in 'BEADGCF'[:-fifths])
    return int(letter in 'FCGDAEB'[:fifths])


@lru_cache(maxsize=512)
def _tones(name):
    root, quality, bass = parse_chord(name)
    result = {}
    if root:
        for token in KINDS[quality][1].split():
            degree = (int(token.lstrip('b#')) - 1) % 7
            delta = token.count('#') - token.count('b')
            pc = (_pc(root) + NATURAL[LETTERS[degree]] + delta) % 12
            result[pc] = LETTERS[(LETTERS.index(root[0]) + degree) % 7]
        if bass:
            result[_pc(bass)] = bass[0]
    return result


@lru_cache(maxsize=4096)
def spell(midi: int, tonic: str, mode: str, chord: str | None = None) -> str:
    """Spell MIDI numbers in key, preferring unambiguous, single-accidental chord tones."""
    pc = midi % 12
    fifths = key_fifths(tonic, mode)
    preferred = _tones(chord).get(pc) if chord else None
    if not preferred and mode == 'minor' and pc == (_pc(tonic) - 1) % 12:
        preferred = LETTERS[LETTERS.index(tonic[0]) - 1]
    options = []
    for letter in LETTERS:
        alter = (pc - NATURAL[letter] + 6) % 12 - 6
        if alter not in SIGN:
            continue
        cost = (letter != preferred, alter != _signature(letter, fifths), abs(alter),
                (alter < 0 if fifths >= 0 else alter > 0))
        options.append((cost, letter, alter))
    _, letter, alter = min(options)
    octave = (midi - NATURAL[letter] - alter) // 12 - 1
    return letter + SIGN[alter] + str(octave)


@lru_cache(maxsize=12)
def _durations(ppq):
    types = ('whole','half','quarter','eighth','16th','32nd','64th','128th')
    table = {}
    for i, typ in enumerate(types):
        for num, den, dotted, triple in [(1,1,False,False),(3,2,True,False),(2,3,False,True)]:
            d, r = divmod(4*ppq*num, (2**i)*den)
            if not r and d:
                table[d] = typ, dotted, triple
    return table


def duration_info(d, ppq):
    return _durations(ppq)[d]


@lru_cache(maxsize=2048)
def _split(t, d, ppq, meter):
    if d < 0 or int(d) != d:
        raise ValueError(f'Invalid duration {d}')
    if not d:
        return ()
    info = _durations(ppq)
    if d in info and not info[d][2]:
        return (d,)
    n, den = map(int, meter.split('/'))
    beat = 4 * ppq // den * (3 if den == 8 and n >= 6 and n % 3 == 0 else 1)
    # Prefer a legible split on the next strong beat. Avoid triplets on a straight grid.
    choices = [v for v in info if v <= d]
    if not choices:
        raise ValueError(f'PPQ {ppq} cannot spell {d} ticks')
    straight = [v for v in choices if not info[v][2]]
    if d in info:
        return (d,)
    if straight and d % min(straight) == 0:
        choices = straight
    elif d % max(1, ppq // 3) == 0:
        choices = [v for v in choices if v % max(1, ppq // 3) == 0]
    to_beat = beat - t % beat
    length = to_beat if t % beat and to_beat in choices else max(choices, key=lambda v: ((t+v) % beat == 0, v))
    return (length,) + _split(t + length, d - length, ppq, meter)


def split_duration(t: int, d: int, ppq: int, meter: str) -> list[int]:
    return list(_split(t, d, ppq, meter))


def _gap_cost(hand, minimum):
    return sum(max(0, minimum - (b-a))**2 for a,b in zip(hand, hand[1:]))


@lru_cache(maxsize=512)
def _candidates(name, fixed_left, fixed_right):
    root, _, bass = parse_chord(name)
    if not root:
        return [(0, (), ())]
    if fixed_left is not None and fixed_right is not None:
        return [(0, fixed_left, fixed_right)]
    pitches, low = set(_tones(name)), _pc(bass or root)
    lefts = []
    if fixed_left is None:
        for first in range(34, 50):
            if first % 12 != low:
                continue
            upper = [n for n in range(first+5, min(59,first+13)) if n % 12 in pitches]
            for count in (1, 2):
                lefts.extend((first,)+p for p in combinations(upper,count))
    else:
        lefts = [fixed_left]
    # Enumerate compact, playable right-hand inversions above a spread bass interval.
    if fixed_right is None:
        pool = [n for n in range(51,81) if n % 12 in pitches]
        rights = [p for k in range(2,5) for p in combinations(pool,k)
                  if 5 <= p[-1]-p[0] <= 12 and p[-1] >= 61]
    else:
        rights = [fixed_right]
    result = []
    for left in lefts:
        for right in rights:
            if not left or not right or right[0]-left[-1] < 2:
                continue
            if {n % 12 for n in left+right} != pitches:
                continue
            gap = right[0]-left[-1]
            weight = (.24*abs(left[0]-41) + .32*abs(right[-1]-72)
                      + .22*abs(right[-1]-right[0]-9) + .2*abs(gap-10)
                      + .7*max(0, 5-gap) + .6*max(0, 23-right[-1]+left[0])
                      + 1.2*_gap_cost(left,4) + 1.2*_gap_cost(right,3)
                      + 1.8*max(0,len(left)-2) + 4.8*max(0,len(left)+len(right)-max(4,len(pitches))))
            if left[-1]-left[0] in (7,10,11):
                weight -= 1
            if left[-1]-left[0] in (6,12):
                weight += 1
            result.append((weight,left,right))
    if not result:
        raise ValueError(f'Provide playable left and right hand notes for {name}')
    return sorted(result)[:24]


@lru_cache(maxsize=8192)
def _movement(old, new):
    _, l0, r0 = old
    _, l1, r1 = new
    if not l0 or not l1:
        return 0
    common = sum(1 for n in r1 if n in r0)
    return (.30*abs(l1[0]-l0[0]) + .19*abs(l1[-1]-l0[-1])
            + .50*abs(r1[-1]-r0[-1]) + .22*abs(r1[0]-r0[0])
            + .55*max(0,abs(l1[0]-l0[0])-7) - .85*common)


def voice(song: dict) -> None:
    """Choose smooth inversions over all attacks; respect explicit hand assignments."""
    events = [e for b in song['bars'] for e in b['chords']]
    if not events:
        return
    layers = [_candidates(e['name'], *(tuple(e[k]) if k in e else None
                                      for k in ('left','right'))) for e in events]
    costs = [p[0] for p in layers[0]]
    back = [[]]
    for prev, cur in zip(layers,layers[1:]):
        winners = [min((costs[k]+p[0]+_movement(q,p),k) for k,q in enumerate(prev))
                   for p in cur]
        costs = [a for a,_ in winners]
        back.append([b for _,b in winners])
    j = costs.index(min(costs))
    for i in range(len(events)-1,-1,-1):
        _, left, right = layers[i][j]
        events[i].setdefault('left',list(left))
        events[i].setdefault('right',list(right))
        if i:
            j = back[i][j]


def _el(node, tag, value=None, **attrs):
    child = ET.SubElement(node, tag, {k.replace('_','-'):str(v) for k,v in attrs.items()})
    if value is not None:
        child.text = str(value)
    return child


def _harmony(bar, event):
    root, quality, bass = parse_chord(event['name'])
    h = _el(bar,'harmony',print_frame='no')

    def symbol(tag, pitch):
        group = _el(h,tag)
        step = _el(group,tag+'-step',pitch[0] if pitch else 'C')
        if not pitch:
            step.set('text','')
        elif pitch[1:]:
            _el(group,tag+'-alter',ALTER[pitch[1:]])

    symbol('root',root)
    kind, _, *degrees = KINDS[quality] if root else ('none','')
    _el(h,'kind',kind,text=quality if root else 'N.C.')
    if bass:
        symbol('bass',bass)
    for n, amount, action in degrees:
        degree = _el(h,'degree',print_object='no')
        _el(degree,'degree-value',n)
        _el(degree,'degree-alter',amount)
        _el(degree,'degree-type',action)
    if event['t']:
        _el(h,'offset',event['t'])


def _attributes(bar, first, piano, tonic, mode, ppq, meter, key_change, time_change):
    if not (first or key_change or time_change):
        return
    a = _el(bar,'attributes')
    if first:
        _el(a,'divisions',ppq)
    if first or key_change:
        key = _el(a,'key')
        _el(key,'fifths',key_fifths(tonic,mode))
        _el(key,'mode',mode)
    if first or time_change:
        t = _el(a,'time')
        beats, unit = meter.split('/')
        _el(t,'beats',beats)
        _el(t,'beat-type',unit)
    if not first:
        return
    if piano:
        _el(a,'staves',2)
        _el(a,'part-symbol','brace',top_staff=1,bottom_staff=2)
    for i in range(2 if piano else 1):
        clef = _el(a,'clef',**({'number':i+1} if piano else {}))
        _el(clef,'sign','F' if i else 'G')
        _el(clef,'line',4 if i else 2)


def _staff_notes(bar, staff, items, meter, ppq, tonic, mode, held, syllable):
    # Each member of a chord shares the same duration. Only the first advances time.
    fifths = key_fifths(tonic,mode)
    alterations = {}
    for item in items:
        pieces = [0] if item.get('is_grace') else split_duration(item['t'],item['d'],ppq,meter)
        for part, duration in enumerate(pieces):
            typ,dotted,triple = duration_info(duration,ppq) if duration else ('16th',False,False)
            initial = part == 0
            final = part == len(pieces)-1
            pitches = item['pitches']
            if held and set(pitches) != set(held):
                raise ValueError(f"Unresolved tie at measure {bar.get('number')} staff {staff}")
            for j, midi in enumerate(pitches or [None]):
                node = _el(bar,'note')
                if not duration:
                    _el(node,'grace',slash='no')
                ties = []
                if midi is None:
                    _el(node,'rest')
                else:
                    if j:
                        _el(node,'chord')
                    if midi in held:
                        note_name = held.pop(midi)
                        ties.append('stop')
                    else:
                        note_name = spell(midi,tonic,mode,item.get('name'))
                    if not final or item.get('tie'):
                        ties.append('start')
                        held[midi] = note_name
                    step, accidental, octave = re.fullmatch(r'([A-G])([b#]?)(-?\d+)',note_name).groups()
                    alt = ALTER[accidental]
                    pitch = _el(node,'pitch')
                    _el(pitch,'step',step)
                    if alt:
                        _el(pitch,'alter',alt)
                    _el(pitch,'octave',octave)
                if duration:
                    _el(node,'duration',duration)
                for kind in ties:
                    _el(node,'tie',type=kind)
                _el(node,'voice',5 if staff==2 else 1)
                _el(node,'type',typ)
                if dotted:
                    _el(node,'dot')
                if midi is not None and 'stop' not in ties:
                    prior = alterations.get((step,octave),_signature(step,fifths))
                    if prior != alt:
                        _el(node,'accidental',{-1:'flat',0:'natural',1:'sharp'}[alt])
                    alterations[step,octave] = alt
                if triple:
                    mod = _el(node,'time-modification')
                    _el(mod,'actual-notes',3)
                    _el(mod,'normal-notes',2)
                if staff:
                    _el(node,'staff',staff)
                slurs = []
                if initial and item.get('slur') == 'start':
                    slurs.append(('start',1))
                if final and item.get('slur') == 'stop':
                    slurs.append(('stop',1))
                if initial and item.get('grace') is not None:
                    slurs.append(('stop',2))
                if not duration:
                    slurs.append(('start',2))
                if ties or slurs:
                    notation = _el(node,'notations')
                    for kind in ties:
                        _el(notation,'tied',type=kind)
                    for kind, number in slurs:
                        _el(notation,'slur',type=kind,number=number)
                if initial and item.get('ly'):
                    text = str(item['ly'])
                    lyric = _el(node,'lyric',number=1)
                    middle = text.endswith('-')
                    _el(lyric,'syllabic',('middle' if syllable else 'begin') if middle
                        else ('end' if syllable else 'single'))
                    _el(lyric,'text',text[:-1] if middle else text)
                    syllable = middle
    return syllable


def _vocal_items(bar):
    t = 0
    for n in bar['notes']:
        if n['t'] < t or n['d'] <= 0 or n['t']+n['d'] > bar['length']:
            raise ValueError(f'Overlapping or out-of-bar vocal note: {n}')
        if n['t'] > t:
            yield dict(t=t,d=n['t']-t,pitches=[])
        if n.get('grace') is not None:
            yield dict(t=n['t'],is_grace=True,pitches=[n['grace']])
        yield dict(n,pitches=[n['p']])
        t = n['t']+n['d']
    if t < bar['length']:
        yield dict(t=t,d=bar['length']-t,pitches=[])


def _piano_items(bar, current, next_bar, hand):
    events = bar['chords']
    if not events or events[0]['t']:
        events = [dict(current,t=0)] + events
    for i, e in enumerate(events):
        last = i+1 == len(events)
        end = bar['length'] if last else events[i+1]['t']
        if end <= e['t'] or end > bar['length']:
            raise ValueError(f'Invalid chord timing: {e}')
        tie = last and next_bar is not None and (
            not next_bar['chords'] or next_bar['chords'][0]['t'] > 0)
        yield dict(t=e['t'],d=end-e['t'],pitches=e[hand],name=e['name'],tie=tie)


def _header(song):
    score = ET.Element('score-partwise',version='4.0')
    _el(_el(score,'work'),'work-title',song['title'])
    defaults = _el(score,'defaults')
    scale = _el(defaults,'scaling')
    _el(scale,'millimeters',6.25)
    _el(scale,'tenths',40)
    page = _el(defaults,'page-layout')
    _el(page,'page-height',1900.8)
    _el(page,'page-width',1344)
    margins = _el(page,'page-margins',type='both')
    for side in ('left','right','top','bottom'):
        _el(margins,side+'-margin',82)
    credit = _el(score,'credit',page=1)
    _el(credit,'credit-type','title')
    _el(credit,'credit-words',song['title'],default_x=82,default_y=1785,
        font_size=20,font_weight='bold',justify='left',valign='baseline')
    plist = _el(score,'part-list')
    for ch, name, number in [(1,'人声',74),(2,'钢琴',1)]:
        part = _el(plist,'score-part',id=f'P{ch}')
        _el(part,'part-name',name,print_object='no')
        inst = _el(part,'score-instrument',id=f'P{ch}-I1')
        _el(inst,'instrument-name','Voice' if ch==1 else 'Acoustic Grand Piano')
        midi = _el(part,'midi-instrument',id=f'P{ch}-I1')
        _el(midi,'midi-channel',ch)
        _el(midi,'midi-program',number)
        _el(midi,'volume',87 if ch==1 else 70)
    return score


def write_xml(song: dict, out: Path) -> None:
    """Write a two-part MusicXML score, preserving the supplied performance pitches."""
    score = _header(song)
    parts = [_el(score,'part',id='P1'),_el(score,'part',id='P2')]
    held = [{},{},{}]
    syllable = False
    current = dict(name='N.C.',left=[],right=[])
    tonic,mode,meter,bpm,ppq = (song[k] for k in ('tonic','mode','meter','bpm','ppq'))
    bars = song['bars']
    for i, b in enumerate(bars):
        first = i == 0
        next_bar = bars[i+1] if i+1 < len(bars) else None
        tonic1,mode1,meter1,bpm1 = (b.get(k,v) for k,v in
                                    [('tonic',tonic),('mode',mode),('meter',meter),('bpm',bpm)])
        key_change = (tonic1,mode1)!=(tonic,mode)
        time_change = meter1!=meter
        speed_change = bpm1!=bpm
        tonic,mode,meter,bpm = tonic1,mode1,meter1,bpm1
        beats,unit = map(int,meter.split('/'))
        implicit = {'implicit':'yes'} if b['length']*unit < 4*beats*ppq else {}
        vocal, piano = [_el(p,'measure',number=i+1,**implicit) for p in parts]
        for staff,bar in enumerate((vocal,piano)):
            if not first and (bars[i-1].get('break') or bars[i-1].get('page')):
                _el(bar,'print',**({'new_page':'yes'} if bars[i-1].get('page') else {'new_system':'yes'}))
            _attributes(bar,first,staff,tonic,mode,ppq,meter,key_change,time_change)
        if first or speed_change:
            direction = _el(vocal,'direction',placement='above')
            met = _el(_el(direction,'direction-type'),'metronome')
            _el(met,'beat-unit','quarter')
            _el(met,'per-minute',round(bpm))
            _el(direction,'sound',tempo=round(bpm,5))
        if b.get('section'):
            direction = _el(vocal,'direction',placement='above')
            _el(_el(direction,'direction-type'),'words',b['section'],font_weight='bold')
        for chord in b['chords']:
            _harmony(vocal,chord)
        syllable = _staff_notes(vocal,0,_vocal_items(b),meter,ppq,tonic,mode,held[0],syllable)
        for staff, hand in enumerate(('right','left'),1):
            if staff==2:
                _el(_el(piano,'backup'),'duration',b['length'])
            items = _piano_items(b,current,next_bar,hand)
            _staff_notes(piano,staff,items,meter,ppq,tonic,mode,held[staff],False)
        if b['chords']:
            current = b['chords'][-1]
        if next_bar is None or next_bar.get('section'):
            for bar in (vocal,piano):
                _el(_el(bar,'barline',location='right'),'bar-style',
                    'light-heavy' if next_bar is None else 'light-light')
    if any(held):
        raise ValueError('Unresolved ties at end of score')
    ET.indent(score,space='  ')
    preamble = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
                '"http://www.musicxml.org/dtds/partwise.dtd">\n')
    with Path(out).open('x',encoding='utf-8') as stream:
        stream.write(preamble+ET.tostring(score,encoding='unicode')+'\n')
