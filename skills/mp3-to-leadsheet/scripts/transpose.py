"""Lower a fully voiced score by a whole tone, including modulations and inversions."""
from copy import deepcopy
from notation import parse_chord

LETTERS='CDEFGAB'
NATURAL=dict(zip(LETTERS,(0,2,4,5,7,9,11)))
ALTER={'b':-1,'':0,'#':1}
PITCHES=tuple(k+a for k in LETTERS for a in ALTER)

def pc(p):
    return (NATURAL[p[0]]+ALTER[p[1:]])%12

def fifths(k,mode):
    if mode not in ('major','minor') or k not in PITCHES:
        raise ValueError(f'Invalid key {k} {mode}')
    return 'FCGDAEB'.index(k[0])-1+7*ALTER[k[1:]]-(3 if mode=='minor' else 0)

def display_key(k,m):
    return k.replace('b','♭').replace('#','♯')+{'major':'大调','minor':'小调'}[m]

def lower_key(k,m):
    # Choose the closest readable signature; prefer a diatonic second at a tie.
    fifths(k,m)
    options=[a for a in PITCHES if pc(a)==(pc(k)-2)%12]
    return min(options,key=lambda a:(abs(fifths(a,m)),a[0]!=LETTERS[LETTERS.index(k[0])-1]))

def lower_chord(name,old,new,mode):
    root,suffix,bass=parse_chord(name)
    if root is None:return 'N.C.'
    shift=LETTERS.index(new[0])-LETTERS.index(old[0])
    def moved(n):
        goal=LETTERS[(LETTERS.index(n[0])+shift)%7]
        choices=[a for a in PITCHES if pc(a)==(pc(n)-2)%12]
        def cost(a):
            awkward=a in ('Cb','B#','Fb','E#')
            in_key=abs(fifths(new,mode)-fifths(a,'major'))<=5
            return (awkward and not in_key, a[0]!=goal, len(a),abs(fifths(a,'major')-fifths(new,mode)))
        return min(choices,key=cost)
    return moved(root)+suffix+('/'+moved(bass) if bass else '')

def lower(song):
    out=deepcopy(song)
    old,mode=out['tonic'],out['mode']
    new=out['tonic']=lower_key(old,mode)
    for bar in out['bars']:
        if 'tonic' in bar:
            old,mode=bar['tonic'],bar.get('mode',mode)
            new=bar['tonic']=lower_key(old,mode)
        for note in bar['notes']:
            for field in ('p','grace'):
                if note.get(field) is not None:note[field]-=2
        for c in bar['chords']:
            c['name']=lower_chord(c['name'],old,new,mode)
            for side in ('left','right'):
                c[side]=[v-2 for v in c[side]]
    return out
