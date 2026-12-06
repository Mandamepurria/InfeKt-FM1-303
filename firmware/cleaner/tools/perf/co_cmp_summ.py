# co_cmp_summ.py OUT...: co_cmp_sweep.py's tables (the CO_CMP engine's lines) per class: blocks, the largest difference of
# co_runs against co_rung (the oscillators' units), of the emphasis' state, blocks whose clock or phases differ
import re,collections,sys
d=collections.defaultdict(lambda:[0,0.,0.,0.,0])
for fn in sys.argv[1:]:
    for l in open(fn):
        m=re.match(r'cls (\d) ia\s+(\d+)\+?\s+blocks\s+(\d+) maxdiff (\S+) maxval (\S+) rel\s+(\S+) dB em (\S+) state (\d+)',l)
        c,ia,nb,md,mo,rel,em,st=m.groups(); k=(int(c),min(int(ia),12) if int(ia)<64 else 64); e=d[k]
        e[0]+=int(nb); e[1]=max(e[1],float(md)); e[2]=max(e[2],float(mo)); e[3]=max(e[3],float(em)); e[4]+=int(st)
cl={0:'normal, >=12 (as 1.19.50)',1:'6-voice, >=12 (as 1.19.50)',2:'6-voice, 6-11 (new)'}
for c in range(3):
    ks=[k for k in d if k[0]==c]
    if not ks: continue
    nb=sum(d[k][0] for k in ks); md=max(d[k][1] for k in ks); em=max(d[k][3] for k in ks); st=sum(d[k][4] for k in ks)
    print('%-28s blocks %7d maxdiff %.2e em %.2e state-mismatch %d'%(cl[c],nb,md,em,st))
    if c==2:
        for k in sorted(ks): print('    ia %2d blocks %6d maxdiff %.2e maxval %.3f'%(k[1],d[k][0],d[k][1],d[k][2]))
