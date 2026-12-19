"""TE-0 reference cases only. Takes an explicit local tzdb dir, no network."""
from datetime import date,datetime,timedelta,timezone
from zoneinfo import reset_tzpath, ZoneInfo
from pathlib import Path
from itertools import combinations
from random import Random
import sys
assert not sys.flags.optimize
reset_tzpath([str(Path(sys.argv[1]).resolve(strict=True))])
utc=timezone.utc
D=timedelta(days=1)
def resolve(wall,z):
    t=datetime.fromisoformat(wall)
    zone=ZoneInfo(z)
    candidates={t.replace(tzinfo=zone,fold=f).astimezone(utc) for f in (0,1)}
    return sorted(i for i in candidates if i.astimezone(zone).replace(tzinfo=None)==t)
ny='America/New_York'
def minutes(a,b):return (b-a)//timedelta(minutes=1)
assert len(resolve('2026-03-08T02:30',ny))==0
assert len(resolve('2026-11-01T01:30',ny))==2
assert minutes(*resolve('2026-11-01T01:30',ny))==60
assert len(resolve('2026-11-01T01:30','Asia/Shanghai'))==1
assert minutes(*resolve('2026-04-05T01:45','Australia/Lord_Howe'))==30
for start,stop,m in [('03-08','03-09',1380),('11-01','11-02',1500)]:
    assert minutes(*[resolve('2026-'+v+'T00:00',ny)[0] for v in (start,stop)])==m
assert minutes(*[resolve('2026-03-0'+str(i)+'T09:00',ny)[0] for i in [7,8]])==1380
print('DST gap, fold 60/30, ordinary Shanghai, 23/25 hour days & 09:00 wall recurrence OK')
def clip(a,b,l,r):
    assert a<b and l<r
    return (max(a,l),min(b,r)) if a<r and b>l else None
assert clip(1380,1440,1440,2880)==None and clip(1380,1470,1440,2880)==(1440,1470)
def conflicts(rows):
    active=[];out=set()
    for a,b,i in sorted(rows):
        active=[(end,j) for end,j in active if end>a]
        for _,j in active:out.add(tuple(sorted((j,i))))
        active.append((b,i))
    return out
def free(rows):
    pos=0;out=[]
    for a,b,_ in sorted(rows):
        if a>pos:out.append((pos,a))
        pos=max(pos,b)
    if pos<1440:out.append((pos,1440))
    return out
r=Random(17018)
for _ in range(300):
    rows=[]
    for i in range(r.randrange(0,34)):
        t=r.randrange(-180,1600);s=clip(t,t+r.randrange(1,241),0,1440)
        if s:rows.append((*s,i))
    assert conflicts(rows)=={(i,j) for (a,b,i),(x,y,j) in combinations(rows,2) if a<y and x<b}
    busy={k for a,b,_ in rows for k in range(a,b)}
    gaps=free(rows)
    assert {k for a,b in gaps for k in range(a,b)}==set(range(1440))-busy
print('midnight, adjacent boundaries, 300 seeded overlap and availability sets OK')
# Bounded occurrence expansion + separate effective exception lookup for moved-in events.
start=date(2026,12,7);lo=start+7*D;hi=lo+7*D
series={('S',start+i*D):start+i*D for i in range(21)}
exceptions={('S',start):lo,('S',lo+D):hi,('S',lo+2*D):None}
def view(l,r):
    return {**{k:v for k,v in series.items() if l<=v<r and k not in exceptions},
            **{k:v for k,v in exceptions.items() if v is not None and l<=v<r}}
a=view(lo,hi)
assert len(a)==6 and a['S',start]==a['S',lo]==lo
assert ('S',lo+D) not in a and ('S',lo+2*D) not in a and ('S',start) not in view(start,lo)
assert view(hi,hi+7*D)['S',lo+D]==hi
print('original identity, moved in, moved out, overlapping same-series dates & cancellation OK')
