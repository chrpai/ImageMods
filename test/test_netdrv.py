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
    def status(self, a):
        if self.foreign:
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
            self.state = 0; self.data = []; self.stat = []; self.foreign = False
    def reply(self, data, stat=b"00,OK", busy=0):
        self.data = list(data); self.stat = list(stat); self.busy = busy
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
        self.m = MPU(memory=mem)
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
c.tick(5)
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
check('reads never ask for more than fits', max(net.reads) <= 63, max(net.reads))

# sending
net, c = linked()
net.sent = []
c.put(b"Hello\xffthere")
c.tick(3)
check('bytes go out, $FF doubled', bytes(net.sent) == b"Hello\xff\xffthere", net.sent)

net, c = linked()
net.sent = []
c.put(bytes(range(65)))
check('a full queue is sent at once', len(net.sent) >= 24)
c.tick(5)
check('...and the rest on the next tick', bytes(net.sent) == bytes(range(65)), len(net.sent))

net, c = linked()
net.sent = []
c.call(0x080f, 0xfe)
c.call(0x080f, 0xff)
c.tick(3)
check('DTR drop tells the relay', net.sent == [0xff, 0x00], net.sent)
c.call(0x080f, 3)
c.tick(3)
check('baud rate changes send nothing', net.sent == [0xff, 0x00])

# relay goes away
net, c = linked()
net.closed = True
c.tick(5)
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
