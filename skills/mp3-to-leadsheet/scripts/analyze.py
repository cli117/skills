"""Estimate a reviewable piano/vocal draft from aligned local WAV stems."""
import json
from pathlib import Path

import numpy as np
from scipy import ndimage, signal, fft
import soundfile as sf

from pitch import RATE, vocal_notes
from transpose import pc, PITCHES

PPQ = 12
SHARPS = "C C# D D# E F F# G G# A A# B".split()
FLATS = "C Db D Eb E F Gb G Ab A Bb B".split()
MAJOR = "C Db D Eb E F F# G Ab A Bb B".split()
MINOR = "C C# D Eb E F F# G G# A Bb B".split()


def _load(path):
    x, rate = sf.read(path, always_2d=True, dtype='float32')
    return signal.resample_poly(x.mean(axis=1), RATE, rate)


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def _flux(x):
    win = np.hanning(640).astype('float32')
    v = np.lib.stride_tricks.sliding_window_view(np.pad(x, 320), 640)[::80]
    out = []
    for j in range(0, len(v), 2048):
        z = np.abs(fft.rfft(v[j:j+2048] * win))
        out.append(np.sqrt(z[:, 1:240]))
    z = np.concatenate(out)
    onset = np.maximum(z[2:] - z[:-2], 0).mean(axis=1)
    onset = np.r_[0., onset, 0.]
    ref = np.percentile(onset, 98)
    return np.clip(onset / max(ref, 1e-6), 0, 3)


def _profiles(audio, with_bass=False):
    """Track tuned local spectral peaks in 50-ms frames, separating the bass register."""
    audio = signal.resample_poly(audio, 1, 4)
    v = np.lib.stride_tricks.sliding_window_view(np.pad(audio, 720), 1440)[::200]
    win = np.hanning(1440).astype('float32')
    peaks = []
    for j in range(0, len(v), 256):
        z = np.abs(fft.rfft(v[j:j+256]*win, 4096))[:, :1560]
        p, b = np.where((z[:, 1:-1] > z[:, :-2]) & (z[:, 1:-1] >= z[:, 2:]) &
                        (z[:, 1:-1] > .045*z.max(1, keepdims=True)))
        b += 1
        a, m, c = z[p, b-1], z[p, b], z[p, b+1]
        freq = (b + .5*(c-a)/np.maximum(2*m-c-a, 1e-8)) * 4000/4096
        peaks.append((p+j, 69+12*np.log2(freq/440), m))
    t, n, w = map(np.concatenate, zip(*peaks))
    upper = (n >= 44) & (n < 90)
    offset = np.angle(np.sum(w[upper]*np.exp(2j*np.pi*n[upper]))) / (2*np.pi)
    midi = np.rint(n-offset).astype(int)
    strength = (w**.78)*np.exp(-2*(midi-n+offset)**2)
    def fold(mask, value):
        a = np.zeros((len(v), 12))
        np.add.at(a, (t[mask], midi[mask] % 12), value[mask])
        return a
    low = fold((midi>=23)&(midi<=(58 if with_bass else 47)), strength*2**((42-n)/22))
    return fold(upper, strength), low, float(offset)


def _tempo(on):
    # Choose a pulse by both autocorrelation and phase concentration. Refine
    # frequencies across the whole performance to avoid drift on a click track.
    y = on - on.mean()
    ac = signal.correlate(y, y, mode='full', method='fft')[len(y)-1:]
    ac = ndimage.gaussian_filter1d(ac, 2.4)
    ac = ac / max(ac[0], 1e-8)
    size = fft.next_fast_len(max(65536, 8*len(y)))
    spec = np.abs(fft.rfft(y, size)) / max(on.sum(), 1e-8)
    bpm = np.arange(48., 211., .01)
    lag = 12000/bpm
    def periodic(k):
        return np.interp(lag*k, np.arange(len(ac)), ac, right=0)
    def strength(k):
        return np.interp(size*k/lag, np.arange(len(spec)), spec)
    raw = periodic(1) + .45*periodic(2) + .20*periodic(3) + .35*periodic(.5)
    raw += 1.5*strength(1) + .85*strength(2) + .45*strength(4)
    score = raw * np.exp(-.5*(np.log2(bpm/112)/.91)**2)
    j = int(np.argmax(score))
    return float(bpm[j]) if score[j] > .01 else 110., float(score[j])


def _phase(on, period):
    p = np.arange(0, period, .005)
    z = ndimage.gaussian_filter1d(on, 4)
    times = p[:, None] + np.arange(0, len(on)/200, period)
    vals = np.interp(times*200, np.arange(len(z)), z, right=0)
    return float(p[vals.sum(1).argmax()])


def _bars(on, harm, low, bpm, meter, downbeat):
    dur = (len(on)-1)/200
    tempo, score = _tempo(on)
    if meter:
        num, den = map(int, meter.split('/'))
        if num < 1 or den not in (2, 4, 8, 16):
            raise ValueError('Unsupported meter')
    compound = meter and den == 8 and num >= 6 and num%3 == 0
    q_per_pulse = 1.5 if compound else 1
    if bpm is None:
        bpm = tempo*q_per_pulse
    period = q_per_pulse*60/bpm
    phase = _phase(on, period)
    pulse = np.arange(phase, dur, period)
    def novelty(x):
        s = _unit(x)
        before = np.clip(np.round((pulse-period*.32)*20).astype(int), 0, len(x)-1)
        after = np.clip(np.round((pulse+period*.32)*20).astype(int), 0, len(x)-1)
        return 1-(s[before]*s[after]).sum(1)
    peaks = np.interp(200*pulse, np.arange(len(on)), ndimage.maximum_filter1d(on, 14))
    accent = novelty(harm) + .65*novelty(low) + .32*peaks
    def group(k):
        seq = np.array([v.mean() if len(v) else 0 for v in (accent[i::k] for i in range(k))])
        return seq.argmax(), np.max(seq)-np.mean(seq)
    if not meter:
        meter = '3/4' if len(pulse)>=9 and group(3)[1] > 1.32*group(4)[1]+.02 else '4/4'
        num, den = map(int, meter.split('/'))
    length = num*4*PPQ//den
    span = 60/bpm * length/PPQ
    if downbeat is None:
        offset = group(max(1, round(span/period)))[0]
        downbeat = phase + offset*period
        if downbeat > span-.05:
            downbeat = max(0., downbeat-span)
    if not 0 <= downbeat < dur:
        if downbeat >= dur and dur < span:
            downbeat = 0.
        else:
            raise ValueError('downbeat must be inside the audio')
    pickup = float(downbeat % span)
    if span-pickup < 1e-7:
        pickup = 0.
    bars = []
    if pickup >= .06:
        ticks = max(3, round(pickup/span*length/3)*3)
        bars.append(dict(time=0., duration=round(pickup, 7), length=ticks, notes=[], chords=[]))
    for t in np.arange(pickup, dur-.03, span):
        duration = min(span, dur-t)
        ticks = min(length, max(3, round(duration/span*length/3)*3))
        bars.append(dict(time=round(float(t), 7), duration=round(float(duration), 7),
                         length=ticks, notes=[], chords=[]))
    if not bars:
        raise ValueError('Audio is too short')
    return bars, meter, round(float(bpm), 4), dict(pulse_bpm=round(tempo, 2), pulse_strength=round(score, 3),
                                                  downbeat=round(float(downbeat), 4))


def _key(harm, low, vocals, tonic, mode):
    v = np.zeros(12)
    for a,b,p,c in vocals:
        v[p%12] += (b-a)*c
    hist = _unit(_unit(harm).mean(0)) + .38*_unit(_unit(low).mean(0)) + .65*_unit(v)
    models = {'major':[6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88],
              'minor':[6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17]}
    if tonic and tonic not in PITCHES:
        raise ValueError(f"Invalid tonic {tonic}")
    ranks = []
    for typ, model in models.items():
        # Blend tonal prominence with scale membership so a long vocal note
        # doesn't by itself turn the third of a key into a new tonic.
        scale = np.zeros(12)
        scale[[0,2,4,5,7,9,11] if typ=='major' else [0,2,3,5,7,8,10]] = 1
        template = _unit(2*_unit(model-np.mean(model)) + _unit(scale-scale.mean()))
        for i in range(12):
            if tonic and pc(tonic) != i: continue
            if mode and mode != typ:continue
            profile = np.roll(template, i)
            ranks.append((float(profile @ _unit(hist-hist.mean())), i, typ))
    if not ranks:
        raise ValueError('tonic or mode is invalid')
    ranks.sort(reverse=True)
    def label(k, typ):return (MAJOR if typ=='major' else MINOR)[k]
    _, root, typ = ranks[0]
    return tonic or label(root,typ),typ,[[label(i,m),m,round(x,3)] for x,i,m in ranks[:4]]

CHORDS = {'':(0,4,7), 'm':(0,3,7), '7':(0,4,7,10), 'm7':(0,3,7,10), 'maj7':(0,4,7,11),
          'dim':(0,3,6), 'm7b5':(0,3,6,10), 'sus4':(0,5,7), 'sus2':(0,2,7), 'aug':(0,4,8),
          'add9':(0,4,7,2), '9':(0,4,7,10,2), 'maj9':(0,4,7,11,2), 'm9':(0,3,7,10,2)}


def _chords(bars,harm,low,tonic,mode,has_bass):
    # Score chord templates over overlapping sixteenths, then decode jointly.
    # A change away from a strong beat needs more supporting evidence.
    root = pc(tonic)
    flat = tonic.endswith('b') or (tonic=='F' if mode=='major' else tonic in ('D','G','C','F'))
    names = FLATS if flat else SHARPS
    scale = (0,2,4,5,7,9,11) if mode=='major' else (0,2,3,5,7,8,10)
    diatonic = {(root+k)%12 for k in scale}
    candidates = [(r,q) for r in range(12) for q in CHORDS]
    templates = np.zeros((len(candidates),12))
    penalties = []
    for j,(r,q) in enumerate(candidates):
        pcs=[(r+v)%12 for v in CHORDS[q]]
        templates[j,pcs]=[1,.91,.84,.82,.74][:len(pcs)]
        penalties.append(.026*(len(pcs)-3) + .019*len(set(pcs)-diatonic)
                         + (.035 if q in ('dim','sus4','sus2','aug') else 0))
    grid = [(i,t,bar['time']+t*bar['duration']/bar['length'])
            for i,bar in enumerate(bars) for t in range(0,bar['length'],3)]
    frames = np.rint(np.array([s for i,t,s in grid])*20).astype(int)
    width = max(1,round(bars[-1]['duration']*60/bars[-1]['length']))
    def pool(profile):
        z = ndimage.uniform_filter1d(profile,max(3,width),axis=0)
        centers = frames + max(1,width//2)
        return np.maximum(0,z[np.minimum(centers,len(z)-1)])
    h, b = pool(harm),pool(low)
    energy = np.linalg.norm(h,axis=1)+np.linalg.norm(b,axis=1)
    silent = energy < max(np.percentile(energy,92)*.045,1e-5)
    h, b = _unit(h), _unit(b)
    x = _unit(h + .32*b)
    roots = np.array([r for r,q in candidates])
    scores = x @ _unit(templates).T - penalties
    scores += (.16 if has_bass else .10)*b[:,roots] + .035*x[:,roots]
    scores[silent] = 0
    history = np.zeros_like(scores,dtype=np.int16)
    v = scores[0]
    ids = np.arange(len(candidates))
    for j in range(1,len(grid)):
        t = grid[j][1]
        cost = .16 if t%12==0 else .31 if t%6==0 else .41
        k = v.argmax()
        option = v[k] - (0 if silent[j-1] else cost)
        history[j] = np.where(v<option,k,ids)
        v = np.maximum(v,option)+scores[j]
    path=np.empty(len(grid),dtype=int)
    path[-1]=v.argmax()
    for j in range(len(grid)-1,0,-1):
        path[j-1]=history[j,path[j]]
    path[silent] = -1
    starts = np.r_[0, np.flatnonzero(np.diff(path))+1, len(path)]
    review=[]
    for a,z in zip(starts,starts[1:]):
        i,t,s=grid[a]
        label='N.C.'
        if path[a]>=0:
            r,q=candidates[path[a]]
            label=names[r]+q
            bs=b[a:z].mean(0);lo=bs.argmax()
            pcs=(lo-r)%12
            if lo!=r and bs[lo]>(.66 if has_bass else .80) and bs[lo]-bs[r]>.27 and (pcs in CHORDS[q] or (has_bass and bs[lo]>.87)):
                label+='/'+names[lo]
            means=scores[a:z].mean(0)
            order=means.argsort()[::-1][:3]
            if means[order[0]]-means[order[1]] < .03 or z-a<=2:
                review.append([i+1,t,label,[names[candidates[j][0]]+candidates[j][1] for j in order]])
        bars[i]['chords'].append(dict(t=t,name=label))
    return review


def _notes(events,bars,tonic,mode):
    start = [b['time'] for b in bars] + [bars[-1]['time']+bars[-1]['duration']]
    ticks = np.cumsum([0]+[b['length'] for b in bars])
    root = pc(tonic)
    scale = (0,2,4,5,7,9,11) if mode=='major' else (0,2,3,5,7,8,10)
    def snap(t):
        return int(round(np.interp(t,start,ticks)/3)*3)
    clean=[]
    events=list(events)
    for j,(a,b,p,c) in enumerate(events):
        if b-a<.065 or c<.33:continue
        # Absorb short pitch scoops into the destination, never force a whole
        # phrase to the nearest scale tones.
        if j+1<len(events):
            na,nb,npitch,nc=events[j+1]
            if (p-root)%12 not in scale and abs(npitch-p)==1 and na-b<.04 and b-a<.16 and nb-na>b-a:
                events[j+1]=(a,nb,npitch,nc)
                continue
        if clean and a-clean[-1][1] < .075:
            clean[-1][1]=a
        clean.append([a,b,p,c])
    review=[]
    for j,(a,b,p,c) in enumerate(clean):
        left=snap(a)
        right=min(snap(b),snap(clean[j+1][0]) if j+1<len(clean) else ticks[-1])
        if right<=left:continue
        idx=int(np.searchsorted(ticks,left,side='right'))-1
        if c<.57 or right-left==3 or (p-root)%12 not in scale:
            review.append([idx+1,int(left-ticks[idx]),round(float(a),3),p,c])
        while left<right:
            end=min(right,int(ticks[idx+1]))
            note=dict(t=int(left-ticks[idx]),d=int(end-left),p=p)
            if end<right:note['tie']=True
            bars[idx]['notes'].append(note)
            left=end;idx+=1
    return review


def analyze(work: Path, title: str, *, bpm=None, meter=None, tonic=None, mode=None, downbeat=None):
    """Draft from aligned stems. bpm is in quarters/minute; downbeat is absolute seconds."""
    work=Path(work)
    x=_load(work/'mix.wav')
    if len(x)<RATE*.25 or np.max(np.abs(x))<1e-5:
        raise ValueError('No usable audio')
    if bpm is not None and not 10<=bpm<=500:
        raise ValueError('bpm must be in quarter notes/minute')
    acc=_load(work/'accompaniment.wav')
    basspath=work/'bass.wav'
    has_bass=basspath.is_file()
    h,b,tuning=_profiles(acc)
    if has_bass:
        _,bass,_=_profiles(_load(basspath),True)
        if np.max(bass)>1e-5:b=bass
        else:has_bass=False
    bars, meter, bpm, report = _bars(_flux(x), h, b, bpm, meter, downbeat)
    num,den = map(int,meter.split('/'))
    if len(bars)>1 and bars[0]['duration'] < num*240/(den*bpm)-.001:
        n=round((bars[1]['time']-.05)*RATE)
        if n<1 or np.max(np.abs(x[:n]))<.015*np.max(np.abs(x)):bars.pop(0)
    events=vocal_notes(_load(work/'vocals.wav'),60/bpm,tuning,work/'pitch.npy')
    tonic,mode,rank=_key(h,b,events,tonic,mode)
    report.update(key_candidates=rank,meter=meter,bpm=bpm,tuning_cents=round(tuning*100,1),
                  chord_review=_chords(bars,h,b,tonic,mode,has_bass),
                  pitch_review=_notes(events,bars,tonic,mode))
    (work/'analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2), encoding='utf-8')
    return dict(title=title,tonic=tonic,mode=mode,bpm=bpm,meter=meter,ppq=PPQ,bars=bars)
