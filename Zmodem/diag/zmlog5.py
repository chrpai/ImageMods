import sys
d=open(sys.argv[1],'rb').read()
assert d[:6]==b'ZMLOG5', d[:6]
h=d[6:16]
print('RTS byte $081a: %02x'%h[0])
print('good %d  bad %d  bytes %d'%(h[1]|h[2]<<8, h[3]|h[4]<<8, h[5]|h[6]<<8|h[7]<<16))
n=h[8]; w=h[9]; ev=d[16:16+n]
T='ZRQINIT ZRINIT ZSINIT ZACK ZFILE ZSKIP ZNAK ZABORT ZFIN ZRPOS ZDATA ZEOF ZFERR ZCRC ZCHALL ZCOMPL ZCAN ZFREECNT ZCOMMAND ZSTDERR'.split()
names={0x04:'D not SwiftLink driver',0x06:'F ring filled while waiting',0x05:'E error -> ZRPOS',0x01:'A abort after early write',0x17:'W disk write',0x08:'H header received',0x13:'S header sent',0x0f:'O output dev after CHKOUT',0x10:'P CHKOUT 131 FAILED, dev',0x15:'U 6551 status'}
print('%d event bytes, log wrapped %d times after the first 8 events'%(n,w))
KEEP=32
order=list(range(0,min(KEEP,n),4))
if w: order+= ['...']+list(range(n,128,4))+list(range(KEEP,n,4))
else: order+=list(range(KEEP,n,4))
for i in order:
    if i=='...': print('  ... (wrapped)'); continue
    c,a,b,f=d[16+i:20+i]
    if c in (0x0f,0x10,0x15): print('  %-24s $%02x'%(names[c],a)); continue
    if c in (8,0x13): print('  %-24s %s'%(names[c], T[a] if a<len(T) else hex(a)))
    else: print('  %-24s ring %3d -> %3d   frames %3d'%(names.get(c,hex(c)),a,b,f))
