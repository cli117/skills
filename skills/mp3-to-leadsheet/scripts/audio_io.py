"""Decode a user-selected file and keep an aligned, local set of stems."""
from pathlib import Path
import hashlib,json,os,subprocess

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def separate(audio,work,model_name='htdemucs'):
    import numpy as np
    import soundfile as sf
    audio=Path(audio).expanduser().resolve(strict=True)
    work=Path(work)
    work.mkdir(exist_ok=True,parents=True)
    with audio.open('rb') as fp:
        digest=hashlib.file_digest(fp,'sha256').hexdigest()
    ref=work/'input.json'
    if ref.exists():
        previous=load(ref)
        if (previous['sha256'],previous['model'])!=(digest,model_name):
            raise ValueError('该工作目录包含另一份输入或分轨版本，请另选目录。')
        if previous.get('device')=='cpu' and all((work/f'{name}.wav').exists() for name in ('mix','bass','accompaniment','vocals')) and (work/'stems.ready').is_file():
            return previous
    elif any(work.iterdir()):
        raise ValueError('请为此录音指定一个空工作目录。')
    metadata=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format_tags','-of','json',str(audio)]))
    tags={k.lower():v for k,v in metadata.get('format',{}).get('tags',{}).items()}
    data=dict(sha256=digest,model=model_name,device='cpu',title=tags.get('title','').strip() or audio.stem)
    dump(ref,data)
    for k,v in tags.items():
        if k.startswith(('lyrics','unsyncedlyrics','syncedlyrics')) and v.strip():
            (work/'embedded-lyrics.txt').write_text(v,encoding='utf-8')
            break
    (work/'stems.ready').unlink(missing_ok=True)
    (work/'pitch.npy').unlink(missing_ok=True)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(audio),'-map','0:a:0','-ar','44100','-ac','2','-c:a','pcm_f32le',str(work/'mix.wav')],check=True)
    os.environ['HF_HUB_OFFLINE']='1'
    import torch,random
    from demucs.apply import apply_model
    from demucs.hf import get_hf_model
    torch.manual_seed(2026)
    random.seed(2026)
    model=get_hf_model(model_name).eval()
    x,sr=sf.read(work/'mix.wav',dtype='float32')
    signal=torch.from_numpy(x.T.copy())
    mean,sd=signal.mean(0).mean(),signal.mean(0).std()
    if not torch.isfinite(sd) or sd<1.e-7:
        raise ValueError('音频过短或没有可识别的声音。')
    z=(signal-mean)/sd
    # Keep the low-frequency separation on CPU for consistent bass estimates.
    print(f'分离 {len(x)/sr:.1f} 秒音频 · CPU',flush=True)
    with torch.inference_mode():
        stems=apply_model(model,z[None],device='cpu',shifts=1,overlap=.25,split=True,progress=False)[0]
    for name in ('bass','vocals'):
        part=(stems[model.sources.index(name)]*sd+mean).numpy().T
        assert part.shape==x.shape and np.isfinite(part).all()
        sf.write(work/f'{name}.wav',part,sr,subtype='FLOAT')
        if name=='vocals':sf.write(work/'accompaniment.wav',x-part,sr,subtype='FLOAT')
    (work/'stems.ready').write_text(digest)
    return data
