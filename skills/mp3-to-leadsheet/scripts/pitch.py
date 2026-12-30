"""Monophonic vocal draft from a separated stem. Inputs are mono at 16 kHz."""
import numpy as np
from scipy import signal, ndimage

RATE = 16000
HOP = 160

def _frames(x, n):
    return np.lib.stride_tricks.sliding_window_view(np.pad(x, n//2), n)[::HOP]


def _crepe(x):
    import torch
    import torchcrepe
    device = 'cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu'
    samples = torch.from_numpy(np.ascontiguousarray(x)).unsqueeze(0)

    @torch.inference_mode()
    def infer(dev):
        chunks = torchcrepe.preprocess(samples, RATE, hop_length=HOP, batch_size=256, device=dev)
        return np.concatenate([torchcrepe.infer(z, model='full', device=dev).cpu().numpy() for z in chunks])
    try:
        probs = infer(device)
    except RuntimeError:
        if device == 'cpu':
            raise
        probs = infer('cpu')
    # CREPE bins start at 1997.379 cents relative to 10 Hz. Decode without random dither.
    base = 69 + 12*np.log2(10/440) + 19.97379408437619
    peak = np.argmax(probs, axis=1)
    bins = np.clip(peak[:, None] + np.arange(-4, 5), 0, probs.shape[1]-1)
    w = np.take_along_axis(probs, bins, axis=1)
    return base + .2*(bins*w).sum(1)/(w.sum(1)+1e-9), w.max(1)


def _decode(midi, valid):
    # Penalise transitions more than ordinary fluctuations about a sung pitch.
    # State 0 is unvoiced. Potts transitions allow true interval leaps.
    pitches = np.arange(26, 95)
    score = 1 - np.minimum(1.35, ((midi[:, None]-pitches)/1.1)**2)
    score[~valid] = -1
    score = np.column_stack((np.where(valid, -.3, 1), score))
    prev = np.zeros_like(score, dtype=np.uint8)
    steps = np.arange(score.shape[1])
    v = score[0]
    for k in range(1, len(score)):
        best = v.argmax()
        switch = v[best] - (4.6 if best else 3.5)
        prev[k] = np.where(v < switch, best, steps)
        v = np.maximum(v, switch) + score[k]
    path = np.empty(len(prev), dtype=np.int16)
    path[-1] = v.argmax()
    for k in range(len(path)-1, 0, -1):
        path[k-1] = prev[k, path[k]]
    return np.r_[0, pitches][path]


def vocal_notes(x, beat, tuning=0., cache=None):
    """Return unquantised (onset, offset, MIDI, confidence) observations."""
    x = signal.sosfilt(signal.butter(3, 50, btype='highpass', fs=RATE, output='sos'), x).astype('float32')
    frames = _frames(x, 480)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    ref = np.percentile(rms, 98)
    if ref < 1e-5:
        ref = rms.max()
    if ref < 1e-5:
        return []
    # Retiming and key review use the same measured pitch contour.
    if cache is not None and cache.is_file():
        midi, confidence = np.load(cache, allow_pickle=False)
    else:
        midi, confidence = _crepe(x)
        if cache is not None:
            tmp = cache.with_suffix('.tmp.npy')
            np.save(tmp, np.stack([midi,confidence]), allow_pickle=False)
            tmp.replace(cache)
    midi = ndimage.median_filter(midi - tuning, size=5)
    valid = (rms > max(2e-5, ref * .045)) & (confidence > .26)
    pitches = _decode(midi, valid)
    # A consonant or a new vowel may begin a syllable on the same sung note.
    peaks = []
    window = np.hanning(frames.shape[1]).astype('float32')
    for k in range(0, len(frames), 1024):
        mag = np.abs(np.fft.rfft(frames[k:k+1024]*window, axis=1))[:, 4:108]
        peaks.append(np.sqrt(mag))
    peaks = np.concatenate(peaks)
    flux = np.r_[0., 0., np.maximum(peaks[2:]-peaks[:-2], 0).mean(1)]
    gap = max(6, round(beat*100/5))
    attacks, _ = signal.find_peaks(flux, distance=gap, prominence=.60*np.percentile(flux, 94))
    cuts = set(np.flatnonzero(np.diff(pitches))+1)
    for k in attacks:
        if not pitches[k] or k < gap or k+gap >= len(rms):
            continue
        if np.any(pitches[k-gap:k+gap] != pitches[k]):
            continue
        pre, after = rms[k-gap:k], rms[k:k+gap]
        if pre.min() < .58*min(pre.max(), after.max()) and rms[k] > .07*ref:
            cuts.add(k)
    events = []
    a = 0
    for b in sorted(cuts)+[len(pitches)]:
        if pitches[a] and b-a >= max(4, gap//2) and rms[a:b].max() > ref*.065:
            conf = round(float(confidence[a:b].mean()), 3)
            events.append((a/100, b/100, int(pitches[a]), conf))
        a = b
    return events
