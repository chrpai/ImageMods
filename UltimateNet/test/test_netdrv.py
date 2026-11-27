# Ultimate Net driver for Image BBS (src/netdrv.s) against a fake UCI
# network target, in a 6502 emulator. Run after src/build.sh:
#   python3 test/test_netdrv.py
import os, sys
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory

here = os.path.dirname(os.path.abspath(__file__))
build = os.path.join(here, '..', 'build')
prg = open(os.path.join(build, 'ml.rs232.net.prg'), 'rb').read()
sym = {}
for l in open(os.path.join(build, 'netdrv.lbl')):
    p = l.split()
    if len(p) == 3:
        sym[p[2].lstrip('.')] = int(p[1], 16)

HEAD, TAIL, CARRIER = 0x029b, 0x029c, 0xd009
CFG = 0x0814                      # port lo, port hi, req, host...
SENTINEL = 0xfff0

class FakeNet:
    """The UCI network target, as far as the driver uses it."""
    def __init__(self):
        self.state = 0; self.cmd = []; self.data = []; self.stat = []
        self.busy = 0             # status reads that still say busy
        self.read_busy = 2        # a READ stays busy this many status reads
        self.remote = []          # bytes the relay will send
        self.closed = False       # relay closed the connection
        self.reset = False        # connection reset (the relay restarted)
        self.sent = []            # bytes written to the socket
        self.opens = []; self.closes = []; self.reads = []
        self.open_ok = True
        self.foreign = False      # a reply of somebody else is waiting
        self.fchunks = 0          # ...and this many more chunks after it
        self.fbusy = 0
        self.slow = 0             # extra busy status reads for every command
        self.reu = True           # the C64 has an REU
    def status(self, a):
        if self.foreign:
            if self.fbusy > 0:            # the Ultimate fetching the next chunk
                self.fbusy -= 1
                return 0x10
            return 0x20 | 0x80
        if self.state == 1:
            if self.busy > 0:
                self.busy -= 1
                return 0x10
            self.state = 2
        v = self.state << 4
        if self.data: v |= 0x80
        if self.stat: v |= 0x40
        return v
    def control(self, a, v):
        if v & 4:
            self.state = 0; self.data = []; self.stat = []; self.cmd = []
        if v & 1:
            self.run(self.cmd); self.cmd = []; self.state = 1
        if v & 2:
            self.state = 0; self.data = []; self.stat = []
            if self.foreign and self.fchunks > 0:
                self.fchunks -= 1; self.fbusy = 3
            else:
                self.foreign = False
    def reply(self, data, stat=b"00,OK", busy=0):
        self.data = list(data); self.stat = list(stat); self.busy = busy + self.slow
    def run(self, c):
        assert c[0] == 3, c
        op = c[1]
        if op == 7:
            port = c[2] | c[3] << 8
            host = bytes(c[4:c.index(0, 4)]).decode('latin1')
            self.opens.append((host, port))
            if self.open_ok:
                self.closed = False; self.reply([5], busy=3)
            else:
                self.reply([], b"84,UNRESOLVED HOST", busy=3)
        elif op == 9:
            self.closes.append(c[2]); self.reply([])
        elif op == 0x10:
            assert c[2] == 5, c
            n = c[3] | c[4] << 8
            self.reads.append(n)
            if self.remote:
                d = self.remote[:n]; self.remote = self.remote[n:]
                self.reply([len(d) & 255, len(d) >> 8] + d, busy=self.read_busy)
            elif self.closed:
                self.reply([0, 0], b"01,CONNECTION CLOSED BY HOST", busy=self.read_busy)
            elif self.reset:
                self.reply([255, 255], b"02,NO DATA: 104", busy=self.read_busy)
            else:
                self.reply([255, 255], b"02,NO DATA: 11", busy=self.read_busy)
        elif op == 0x11:
            assert c[2] == 5, c
            self.sent += c[3:]; self.reply([len(c) - 3, 0])
        else:
            self.reply([], b"21,UNKNOWN COMMAND")

class C64:
    def __init__(self, net):
        self.net = net
        mem = ObservableMemory()
        self.mem = mem
        for i, b in enumerate(prg[2:]):
            mem[0xc000 + i] = b
        mem.subscribe_to_read([0xdf1c], net.status)
        mem.subscribe_to_read([0xdf1d], lambda a: 0xc9)
        mem.subscribe_to_read([0xdf1e], lambda a: net.data.pop(0) if net.data else 0)
        mem.subscribe_to_read([0xdf1f], lambda a: net.stat.pop(0) if net.stat else 0)
        mem.subscribe_to_write([0xdf1c], net.control)
        mem.subscribe_to_write([0xdf1d], lambda a, v: net.cmd.append(v))
        self.icr_mask = 0
        self.icr_flag = 0
        mem.subscribe_to_write([0xdd0d], self.icr_write)
        mem.subscribe_to_read([0xdd0d], self.icr_read)
        # the VIC's raster line moves on by itself (the driver times its
        # waits by it); here one line per read
        self.raster = 0
        self.rstep = 1; self.rcount = 0   # reads per raster line (more: a faster CPU)
        def raster(a):
            self.rcount += 1
            if self.rcount >= self.rstep:
                self.rcount = 0
                self.raster = (self.raster + 1) & 0xff
            return self.raster
        mem.subscribe_to_read([0xd012], raster)
        # KERNAL vectors: recognisable values, and stubs that return
        for v in range(0x0318, 0x0334, 2):
            mem[v] = 0x00; mem[v + 1] = 0xe0 + (v - 0x318) // 2
        for i in range(0xe000, 0xe00e * 1 + 1):
            pass
        for page in range(0xe0, 0xee):
            mem[page << 8] = 0x60          # RTS
        # CHKIN / CHKOUT / CLRCHN set the current devices, as the KERNAL does
        for addr, code in ((0xe300, [0xa5, 0xba, 0x85, 0x99, 0x60]),
                           (0xe400, [0xa5, 0xba, 0x85, 0x9a, 0x60]),
                           (0xe500, [0xa9, 0x00, 0x85, 0x99, 0xa9, 0x03, 0x85, 0x9a, 0x60])):
            for i, v in enumerate(code): mem[addr + i] = v
        mem[0x99] = 0; mem[0x9a] = 3
        mem[0xf30f] = 0xa9; mem[0xf310] = 0x00; mem[0xf311] = 0x60   # FINDFN: found
        mem[0xf31f] = 0x60                                         # SETFN
        mem[CARRIER] = 0x55
        mem[0x38] = 0x9c                   # BASIC ends at $9C00 (patched im)
        # REU (REU=0 in the environment of a C64: none). Registers at
        # $DF02-$DF0A keep what is written; a write to $DF01 with bit 7 runs
        # the transfer.
        self.reu = bytearray(1 << 20) if net.reu else None
        self.dmas = 0
        if self.reu is not None:
            mem.subscribe_to_write([0xdf01], self.dma)
        else:
            mem.subscribe_to_read(list(range(0xdf00, 0xdf0b)), lambda a: 0xff)
        self.m = MPU(memory=mem)
    def dma(self, a, cmd):
        if not cmd & 0x80: return cmd
        m = self.mem
        c64 = m[0xdf02] | m[0xdf03] << 8
        ra = m[0xdf04] | m[0xdf05] << 8 | m[0xdf06] << 16
        n = m[0xdf07] | m[0xdf08] << 8 or 0x10000
        fixc = m[0xdf0a] & 0x80; fixr = m[0xdf0a] & 0x40   # fixed addresses
        for i in range(n):
            r = (ra + (0 if fixr else i)) % len(self.reu); c = (c64 + (0 if fixc else i)) & 0xffff
            if cmd & 3 == 0: self.reu[r] = m[c]
            elif cmd & 3 == 1: m[c] = self.reu[r]
        self.dmas += 1
        if not fixc: c64 = (c64 + n) & 0xffff               # registers move on
        if not fixr: ra = (ra + n) & 0xffffff
        m[0xdf02] = c64 & 0xff; m[0xdf03] = c64 >> 8
        m[0xdf04] = ra & 0xff; m[0xdf05] = ra >> 8 & 0xff; m[0xdf06] = ra >> 16
        m[0xdf07] = 1; m[0xdf08] = 0
        return cmd & 0x7f
    def chkin_disk(self):
        """CHKIN on a disk file (logical file 2, device 8), as Image does
        before it reads a menu"""
        self.mem[0xba] = 8
        self.call(self.mem[0x31e] | self.mem[0x31f] << 8, 0, 2, 0)
    def clrchn(self):
        self.call(self.mem[0x322] | self.mem[0x323] << 8)
    def icr_write(self, a, v):
        if v & 0x80: self.icr_mask |= v & 0x7f
        else: self.icr_mask &= ~v & 0x7f
    def icr_read(self, a):
        v = self.icr_flag
        self.icr_flag = 0
        return (v | 0x80) if v & self.icr_mask else v
    def call(self, addr, a=0, x=0, y=0, limit=3000000):
        m = self.m
        m.sp = 0xfd
        m.memory[0x1fe] = (SENTINEL - 1) & 255; m.memory[0x1ff] = (SENTINEL - 1) >> 8
        m.pc = addr; m.a = a; m.x = x; m.y = y
        n = 0
        while m.pc != SENTINEL:
            m.step(); n += 1
            assert n < limit, 'call %04x did not return' % addr
        return m.a, m.x, m.y, m.p & 1
    def tick(self, n=1):
        """n timer NMIs, if the driver has them enabled"""
        for _ in range(n):
            if not self.icr_mask & 1:
                continue
            self.icr_flag = 1
            m = self.m
            m.sp = 0xfa
            # stack as an NMI leaves it: return address, then flags
            m.memory[0x1fd] = SENTINEL >> 8; m.memory[0x1fc] = SENTINEL & 255
            m.memory[0x1fb] = 0x20
            m.sp = 0xfa
            m.pc = self.mem[0x0318] | self.mem[0x0319] << 8
            k = 0
            while m.pc != SENTINEL:
                m.step(); k += 1
                assert k < 3000000, 'NMI did not return'
    def put(self, data):
        for b in data:
            a, x, y, c = self.call(0x080c, b, 0x11, 0x22)
            assert (a, x, y) == (b, 0x11, 0x22), 'put: registers not kept'
    def get_all(self):
        out = []
        while True:
            a, x, y, c = self.call(0x0809, 0, 0x33, 0x44)
            assert (x, y) == (0x33, 0x44), 'get: registers not kept'
            if c: break
            out.append(a)
        return bytes(out)
    def relay(self, host=b"relay.lan", port=6400):
        mem = self.mem
        mem[CFG] = port & 255; mem[CFG + 1] = port >> 8
        for i, b in enumerate(host + b"\0"):
            mem[CFG + 3 + i] = b
        mem[CFG + 2] = 1
    def state(self):
        return self.mem[sym['state']]

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

def booted(net=None):
    net = net or FakeNet()
    c = C64(net)
    c.call(0xc000)
    return net, c

def linked(**kw):
    net, c = booted()
    c.relay(**kw)
    c.tick(30)
    return net, c

# BASIC still ends at $A000 (im not patched): the loader installs nothing
net = FakeNet(); c = C64(net); c.mem[0x38] = 0xa0
c.call(0xc000)
check('im not patched: the driver is not installed', c.mem[0x318] | c.mem[0x319] << 8 != sym['nmi'] and c.mem[0x9c00] == 0)

# install
net, c = booted()
check('NMI vector points at the driver', c.mem[0x318] | c.mem[0x319] << 8 == sym['nmi'])
check('OPEN vector hooked', c.mem[0x31a] | c.mem[0x31b] << 8 == sym['h_open'])
check('old OPEN kept behind a JMP', c.mem[sym['hooks'] + 3] == 0x4c and c.mem[sym['hooks'] + 4] == 0x00 and c.mem[sym['hooks'] + 5] == 0xe1)
check('no carrier at start', c.mem[CARRIER] == 0x00)
check('timer NMI enabled', c.icr_mask & 1)
check('config block at $0814 after "UN"', c.mem[0x812] == ord('U') and c.mem[0x813] == ord('N') and sym['rport'] == 0x0814 and sym['req'] == 0x0816 and sym['host'] == 0x0817)

# offline: every command line gets 0
c.put(b"ATZ\r")
check('offline: ATZ answered 0', c.get_all() == b"0\r")
c.put(b"ATE0V0\rATS0=1\r")
check('offline: each line answered', c.get_all() == b"0\r0\r")
c.tick(100)
check('no relay address: stays put', net.opens == [] and c.state() == 0)

# connect to the relay
net, c = booted()
c.relay(b"relay.lan", 6400)
c.tick(12)
check('relay request opens the connection', net.opens == [("relay.lan", 6400)])
c.tick(5)
check('on the relay', c.state() == 3)
c.tick(3)
check('hello sent first', net.sent[:2] == [0xff, 0x02], net.sent)

net, c = booted()
c.relay(b"10.0.0.2", 23)
c.tick(20)
check('other port', net.opens == [("10.0.0.2", 23)])

# relay unreachable: try again later
net = FakeNet(); net.open_ok = False
net, c = booted(net)
c.relay()
c.tick(20)
check('failed open retries later', len(net.opens) == 1 and c.state() == 1)
c.tick(260)
check('...and tries again', len(net.opens) == 2)

# data from the relay
net, c = linked()
net.remote = list(b"0\r") + [0xff, 0x01] + list(b"hello") + [0xff, 0xff] + list(b"x") + [0xff, 0x00]
c.tick(10)
check('data and escapes', c.get_all() == b"0\rhello\xffx", c.get_all())
check('carrier off again after $FF $00', c.mem[CARRIER] == 0x00)

net, c = linked()
net.remote = [0xff, 0x01]
c.tick(10)
check('carrier on after $FF $01', c.mem[CARRIER] == 0x10)

net, c = linked()
net.remote = [0xff]
c.tick(10)
net.remote = [0x01]
c.tick(10)
check('escape split across reads', c.mem[CARRIER] == 0x10)

# big stream: the 64 byte ring is never overrun
net, c = linked()
data = [i & 255 for i in range(3000) if i & 255 != 255]
net.remote = list(data)
got = b""
for _ in range(400):
    c.tick(1)
    got += c.get_all()
    if len(got) >= len(data): break
check('stream arrives whole, in order', got == bytes(data), (len(got), len(data)))
check('reads never ask for more than fits', max(net.reads) <= 255, max(net.reads))

# while data flows, get reads at once when the ring is empty (an upload
# goes as fast as the UCI answers, not 60 reads a second)
net, c = linked()
net.remote = [0x41] * 40
c.tick(10)
c.get_all()                               # a stream started (40 at once)
data = [i & 255 for i in range(5000) if i & 255 != 255]
net.remote = list(data)
got = b""
for _ in range(2000):
    got += c.get_all()                    # no ticks at all
    if len(got) >= len(data): break
check('data flowing: get reads on its own, no ticks', got == bytes(data), (len(got), len(data)))
c.tick(40)                                # the line goes quiet (half a second)
reads = len(net.reads)
for _ in range(20): c.get_all()
check('...quiet: back to the tick', len(net.reads) == reads, len(net.reads) - reads)
net.remote = [0x42]
c.tick(10)
check('...and the next byte comes in on the tick', c.get_all() == b'B')

# a key typed is no stream: get doesn't read on its own, so printing (Image
# looks for a key after every character) isn't held up by READs
net, c = linked()
net.remote = [0x41]
c.tick(10)
check('a key comes in', c.get_all() == b'A')
reads = len(net.reads)
for _ in range(50): c.get_all()
check('...no READs from get after it', len(net.reads) == reads, len(net.reads) - reads)

# a protocol tells the driver a transfer is waiting (control $FD, patched
# Punter on every poll): short codes are read at once, no tick needed
net, c = linked()
c.tick(40)                                # quiet line, nothing flowing
net.remote = list(b'S/B')
got = b''
for _ in range(10):
    c.call(0x080f, 0xfd)
    got += c.get_all()
check('control $FD: get reads at once (no ticks)', got == b'S/B', got)
net.sent = []
c.put(b'ACK')                             # a code goes out...
c.call(0x080f, 0xfd); c.get_all()         # ...and the protocol polls
check('...a code just sent goes out on the poll, not the tick', bytes(net.sent) == b'ACK', net.sent)

# not while a disk channel is current
net, c = linked()
net.remote = [0x41] * 40
c.tick(10)
c.get_all()
net.remote = [0x43]
c.mem[0x99] = 8
reads = len(net.reads)
c.get_all()
check('disk channel current: get reads nothing', len(net.reads) == reads)
c.mem[0x99] = 0

# sending
net, c = linked()
net.sent = []
c.put(b"Hello\xffthere")
c.tick(3)
check('bytes go out, $FF doubled', bytes(net.sent) == b"Hello\xff\xffthere", net.sent)

net, c = linked()
net.sent = []
data = bytes(i % 251 for i in range(700))
c.put(data)
check('255 queued: sent at once, in one write', len(net.sent) == 510, len(net.sent))
c.tick(5)
check('...and the rest on the next tick', bytes(net.sent) == data, len(net.sent))
check('...no bad status', c.mem[sym['nbad']] == 0, c.mem[sym['nbad']])

# a write started while a disk file is being read (Image showing a screen)
# is finished before put returns: the KERNAL's next read must not meet it
net, c = linked()
net.slow = 5
c.put(bytes(300))
check('no disk channel: a full buffer goes out in a write that runs on', c.mem[sym['pend']] == 4)
net, c = linked()
net.slow = 5
c.mem[0x99] = 8
c.put(bytes(300))
check('disk file current: that write is finished before put returns', c.mem[sym['pend']] == 0 and len(net.sent) >= 255)
c.mem[0x99] = 0

# Image shows a menu: CHKIN on the file, and the KERNAL keeps the file's
# data waiting in the UCI between CHRINs. Nothing of it is taken; the
# output for the caller waits (buffer, then the REU) and goes out after.
net, c = linked()
net.sent = []
c.chkin_disk(); c.clrchn()
net.foreign = True; net.fchunks = 5
menu = bytes(i % 247 for i in range(3000))
c.put(menu)
for _ in range(10):                       # Image reads on: a CHKIN per
    c.chkin_disk(); c.clrchn()            # character, so many per tick
    c.tick(1)
check('menu: the KERNAL\'s file data left alone', net.foreign and net.fchunks == 5)
check('...nothing sent meanwhile', net.sent == [], len(net.sent))
check('...the output parked in the REU', c.mem[sym['qcount']] == 11, c.mem[sym['qcount']])
net.foreign = False                       # the file is done
c.tick(20)
check('...then all of it goes out, in order', bytes(net.sent) == menu, len(net.sent))
check('...no bad status', c.mem[sym['nbad']] == 0, c.mem[sym['nbad']])

# the same without an REU: the first 255 bytes wait, the rest is dropped;
# nothing is written past the buffer
net = FakeNet(); net.reu = False
net, c = booted(net); c.relay(); c.tick(30)
net.sent = []
c.chkin_disk(); c.clrchn()
c.mem[0x9eff] = 0xa5
net.foreign = True
c.put(menu)
check('no REU: the buffer stops at 255', c.mem[sym['txlen']] == 255, c.mem[sym['txlen']])
check('...nothing written past it', c.mem[0x9eff] == 0xa5)
net.foreign = False
c.tick(10)
check('...the first 255 go out', bytes(net.sent) == menu[:255], len(net.sent))

# a reply nobody reads (no disk CHKIN for half a second): ended by the NMI
net, c = linked()
net.sent = []
c.chkin_disk(); c.clrchn()
net.foreign = True; net.fchunks = 2
c.put(b"later")
c.tick(25)
check('fresh KERNAL data: kept', net.foreign)
c.tick(20)
check('...left over after 30 ticks: ended', not net.foreign)
check('...and the output goes out', bytes(net.sent) == b"later", net.sent)

# the KERNAL building a command ($029E bit 7, a disk write): hands off
net, c = linked()
net.sent = []
c.mem[0x029e] = 0x80
c.put(b"wait")
reads = len(net.reads); cmds = len(net.cmd)
c.tick(10)
check('KERNAL building a command: nothing of ours', net.sent == [] and len(net.reads) == reads and len(net.cmd) == cmds)
c.mem[0x029e] = 0
c.tick(5)
check('...then it goes out', bytes(net.sent) == b"wait")

# the REU registers are kept across the driver's own transfers (the Zmodem
# module may be setting them up when the NMI comes)
net, c = linked()
net.sent = []
c.chkin_disk(); c.clrchn()
net.foreign = True
c.put(bytes(600))
regs = [0x12, 0x34, 0x56, 0x78, 0x09, 0x9a, 0x02, 0x00, 0x00]
for i, v in enumerate(regs): c.mem[0xdf02 + i] = v
net.foreign = False
c.tick(10)
check('REU registers kept across the queue', [c.mem[0xdf02 + i] for i in range(9)] == regs and len(net.sent) == 600)

net, c = linked()
net.sent = []
c.call(0x080f, 0xfe)
c.call(0x080f, 0xff)
c.tick(3)
check('DTR drop tells the relay', net.sent == [0xff, 0x00], net.sent)
c.call(0x080f, 3)
c.tick(3)
check('baud rate changes send nothing', net.sent == [0xff, 0x00])

# a reply nobody took, in chunks, while the main program sends (Zmodem):
# the main program leaves it; the NMI ends it, then the data goes out
net, c = linked()
net.sent = []
c.chkin_disk(); c.clrchn()               # (the KERNAL's disk use: our
net.foreign = True; net.fchunks = 5       # own command is finished first)
c.put(bytes(range(40)))
check('foreign reply: not taken by the main program', net.foreign and net.fchunks == 5)
c.tick(60)                                # (a few ticks per chunk)
check('...ended by the NMI', not net.foreign)
check('...and the data still goes out', bytes(net.sent) == bytes(range(40)), len(net.sent))
check('...no bad status', c.mem[sym['nbad']] == 0, c.mem[sym['nbad']])

# turbo (Zmodem switches it on): the CPU polls many times per raster line,
# and the Ultimate takes its time; the driver still waits it out instead of
# aborting its write
net, c = linked()
net.sent = []
c.rstep = 40                              # 40 polls per line
net.slow = 100000                         # a slow Ultimate: ~2500 lines (~0.16 s)
c.put(bytes(range(30)))
c.tick(5)
check('turbo, slow Ultimate: the write still goes out', bytes(net.sent) == bytes(range(30)), len(net.sent))
check('...no bad status', c.mem[sym['nbad']] == 0, c.mem[sym['nbad']])

# relay goes away
net, c = linked()
net.closed = True
c.tick(10)
net.closed = False
c.tick(10)
check('one bad status keeps the link', net.closes == [] and c.state() == 3 and c.mem[sym['nbad']] >= 1 and c.mem[sym['errs']] == 0,
      (net.closes, c.state(), c.mem[sym['nbad']], c.mem[sym['errs']]))
check('...and leaves the status for a dump', c.mem[sym['bad']] != 0)

net, c = linked()
net.closed = True
c.tick(80)
check('lost link: socket closed, carrier off', net.closes == [5] and c.mem[CARRIER] == 0x00 and c.state() == 1)
net.closed = False
c.tick(80)
check('...and back on the relay', len(net.opens) == 2 and c.state() == 3)

# relay restarted: the Ultimate says "02,NO DATA: 104" (connection reset)
net, c = linked()
net.reset = True
c.tick(80)
check('connection reset (relay restart): link dropped', net.closes == [5] and c.state() in (1, 2),
      (net.closes, c.state()))
net.reset = False
c.tick(80)
check('...and back on the relay', len(net.opens) == 2 and c.state() == 3)

# "02,NO DATA" with no errno, or errno 11, is just no data
net, c = linked()
c.tick(200)
check('no data (errno 11) keeps the link', net.closes == [] and c.state() == 3)

# new relay address while linked
net, c = linked()
c.relay(b"other.lan", 6401)
c.tick(30)
check('new relay address: reconnects there', net.closes == [5] and net.opens[-1] == ("other.lan", 6401))

# disable: a running read is finished, no NMIs until enable
net, c = linked()
net.read_busy = 1000
for _ in range(20):
    if c.mem[sym['pend']] == 1: break
    c.tick(1)
check('a read is running', c.mem[sym['pend']] == 1)
net.busy = 3
c.call(0x0806)
check('disable finishes the read', c.mem[sym['pend']] == 0 and net.state == 0)
check('disable masks the timer NMI', not c.icr_mask & 1)
reads = len(net.reads)
c.tick(20)
check('no UCI use while disabled', len(net.reads) == reads)
c.call(0x0803)
c.tick(10)
check('enable lets it run again', len(net.reads) > reads)

# put while disabled still queues; it goes out after enable
net, c = linked()
net.sent = []
c.call(0x0806)
c.put(b"abc")
c.tick(5)
check('nothing sent while disabled', net.sent == [])
c.call(0x0803)
c.tick(3)
check('...sent after enable', bytes(net.sent) == b"abc")

# a reply of somebody else (HyperSpeed's open CHKIN) is ended first
net, c = linked()
c.call(0x0806); c.call(0x0803)            # (our own read finished first)
net.foreign = True
c.tick(10)
check('foreign reply acknowledged, then our read', not net.foreign and len(net.reads) > 0)

# no carrier from the relay keeps Image's flag
net, c = linked()
check('linked, no caller: no carrier', c.mem[CARRIER] == 0x00)

# KERNAL hooks
net, c = linked()
c.mem[0xba] = 2
c.call(sym['h_chkin'], 0, 131)
check('CHKIN device 2: input device 2, NMI on', c.mem[0x99] == 2 and c.icr_mask & 1)
c.call(sym['h_ckout'], 0, 131)
check('CHKOUT device 2: output device 2', c.mem[0x9a] == 2)
net.remote = list(b"Q")
c.tick(10)
a, x, y, cy = c.call(sym['h_getin'])
check('GETIN on device 2 reads the ring', a == ord('Q') and not cy)
a, x, y, cy = c.call(sym['h_getin'])
check('...0 when empty', a == 0)
c.mem[0xba] = 8
c.call(sym['h_chkin'], 0, 2)
check('CHKIN disk: NMI masked', not c.icr_mask & 1 and c.mem[0x99] == 8)
c.call(sym['h_open'])
check('...and stays masked through OPEN/CLOSE', not c.icr_mask & 1)
c.call(sym['h_clrch'])
check('CLRCHN: NMI back on', c.icr_mask & 1)
c.mem[0xba] = 3
c.call(sym['h_ckout'], 0, 3)
check('CHKOUT screen: NMI on', c.icr_mask & 1)

# CHKIN / CHKOUT keep Y, as the KERNAL's do (++ ZMODEM counts with Y
# across CHKOUT 131 / CHROUT / CLRCHN)
for dev, entry in ((2, 'h_ckout'), (2, 'h_chkin'), (8, 'h_ckout'), (8, 'h_chkin')):
    c.mem[0xba] = dev
    a, x, y, cy = c.call(sym[entry], 0, 131, 0x03)
    check('%s device %d keeps Y' % (entry, dev), y == 0x03, hex(y))
    c.call(sym['h_clrch'])

# a disk channel replaced without CLRCHN doesn't leave the NMI masked
c.mem[0xba] = 8
c.call(sym['h_ckout'], 0, 2)
check('CHKOUT disk: NMI masked', not c.icr_mask & 1)
c.mem[0xba] = 3
c.call(sym['h_ckout'], 0, 3)
check('CHKOUT screen after it, no CLRCHN: NMI on again', c.icr_mask & 1)
c.mem[0xba] = 8
c.call(sym['h_chkin'], 0, 2)
c.mem[0xba] = 0
c.call(sym['h_chkin'], 0, 0)
check('CHKIN keyboard after CHKIN disk, no CLRCHN: NMI on again', c.icr_mask & 1)

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
