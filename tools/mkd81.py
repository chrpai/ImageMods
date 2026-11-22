# Build a blank 1581 D81 image holding the given PRG files.
import sys
out=sys.argv[1]; files=sys.argv[2:]   # pairs name=path
img=bytearray(819200)
def off(t,s): return ((t-1)*40+s)*256
def petname(n):
    b=bytearray(n.encode('ascii')); return bytes(b[:16].ljust(16,b'\xa0'))
free={t:set(range(40)) for t in range(1,81)}
free[40]=set(range(4,40))       # 40/0-3 = header, BAM, first dir sector
# header 40/0
h=off(40,0); img[h:h+2]=bytes([40,3]); img[h+2]=0x44
img[h+4:h+20]=petname('ZMODEM'); img[h+0x16:h+0x18]=b'ZM'; img[h+0x18]=0xa0
img[h+0x19:h+0x1b]=b'3D'; img[h+0x1b:h+0x1d]=b'\xa0\xa0'
# write files, allocate from track 39 downwards / 41 upwards
order=[t for p in zip(range(39,0,-1),range(41,81)) for t in p]
entries=[]
for spec in files:
    name,path=spec.split('=',1); ft=0x82
    if path.endswith(':seq'): path=path[:-4]; ft=0x81
    data=open(path,'rb').read()
    chunks=[data[i:i+254] for i in range(0,len(data),254)] or [b'']
    secs=[]
    for _ in chunks:
        t=next(t for t in order if free[t]); s=min(free[t]); free[t].remove(s); secs.append((t,s))
    for i,(c,(t,s)) in enumerate(zip(chunks,secs)):
        o=off(t,s)
        if i+1<len(secs): img[o:o+2]=bytes(secs[i+1])
        else: img[o]=0; img[o+1]=len(c)+1
        img[o+2:o+2+len(c)]=c
    entries.append((name,secs[0],len(secs),ft))
# directory 40/3
d=off(40,3); img[d]=0; img[d+1]=0xff
for i,(name,(t,s),n,ft) in enumerate(entries):
    e=d+i*32; img[e+2]=ft; img[e+3]=t; img[e+4]=s; img[e+5:e+21]=petname(name)
    img[e+30]=n&255; img[e+31]=n>>8
# BAM 40/1 (tracks 1-40) and 40/2 (41-80)
for k,(bs,t0) in enumerate(((1,1),(2,41))):
    o=off(40,bs)
    img[o:o+2]=bytes([40,2]) if bs==1 else bytes([0,0xff])
    img[o+2]=0x44; img[o+3]=0xbb; img[o+4:o+6]=b'ZM'; img[o+6]=0xc0; img[o+7]=0
    for i in range(40):
        t=t0+i; f=free[t]; p=o+16+i*6; img[p]=len(f)
        bits=sum(1<<s for s in f)
        img[p+1:p+6]=bits.to_bytes(5,'little')
open(out,'wb').write(img)
