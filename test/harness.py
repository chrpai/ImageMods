"""Run ++ ZMODEM in a 6502 emulator with Image BBS / Kernal calls stubbed,
talking to real lrzsz (sz/rz) over pipes."""
import os, sys, subprocess, threading, queue, time, random
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory

PRG = os.environ.get('ZPRG', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'zmodem.prg'))

class BBS:
    def __init__(self, cmd, cwd, noise=0.0):
        self.mem = ObservableMemory()
        self.mpu = MPU(memory=self.mem)
        d = open(PRG, 'rb').read()
        la = d[0] | d[1] << 8
        for i, b in enumerate(d[2:]):
            self.mem[la + i] = b
        self.vars = {0: b''}
        self.flag16 = 1
        self.out = None; self.inp = None
        self.disk_in = b''; self.disk_ip = 0; self.status = 0
        self.disk_out = bytearray()
        self.rc = None
        self.noise = noise
        self.onoise = float(os.environ.get('ONOISE', '0'))
        self.telnet = os.environ.get('TELNET') == '1'; self.iac = False
        self.rxq = queue.Queue(); self.pending = bytearray()
        self.proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=open(os.path.join(cwd, 'lrzsz.log'), 'ab'))
        threading.Thread(target=self._reader, daemon=True).start()
        m = self.mem
        m.subscribe_to_read([0x029b], lambda a: int(os.environ.get('RING', '0')))  # ring head (fill)
        m.subscribe_to_read([0x029c], lambda a: 0)
        self.ras = 0
        self.budget = 20
        def ras(a):
            self.ras = (self.ras + 1) & 0xff
            return self.ras
        m.subscribe_to_read([0xd012], ras)  # raster: advances per read
        m.subscribe_to_read([0x1307], lambda a: 0x08)
        m.subscribe_to_read([0x028d], lambda a: 0)
        m.subscribe_to_read([0x03c5], lambda a: self._jiffy())
        self.j0 = 0
        m.subscribe_to_write([0x03c5], lambda a, v: self._setj(v))
        self.sent = bytearray()
        self.logfile = bytearray(); self.logname = b''
        self.swl = os.environ.get('SWL') == '1'   # SwiftLink ML.RS232 present
        self.rawwrites = 0
        self.d2open = True; self.reopens = []; self.lfs = None; self.drive = 12
        m[1] = 0x36
        m[0x98] = 1; m[0x259] = 2; m[0x263] = 8   # Kernal file table: LFN 2 on device 8
        m[0x704] = 0xa0; m[0x705] = 0xb1; m[0x706] = 0xb2; m[0x707] = 0xa0   # transfer screen: Drive  12
        m[0xfd42] = 0xd2; m[0xfd43] = 0xff   # Kernal vector table: CHROUT
        if self.swl:
            m[0x0828] = 0x4c; m[0x082b] = 0x4c; m[0x081a] = 0x09
        # REU (env REU = size in KB, e.g. 16384; unset or 0 = none). Its
        # registers at $DF00-$DF0A; a write to $DF01 with bit 7 runs a DMA.
        self.reukb = int(os.environ.get('REU', '0'))
        self.reu = bytearray(self.reukb * 1024)
        self.dmas = 0
        if self.reukb:
            m.subscribe_to_write([0xdf01], lambda a, v: self._dma(v))   # returns the value kept
        else:
            m.subscribe_to_read(list(range(0xdf00, 0xdf0b)), lambda a: 0xff)

    def _dma(self, cmd):
        m = self.mem
        if not cmd & 0x80: return cmd
        c64 = m[0xdf02] | m[0xdf03] << 8
        ra = m[0xdf04] | m[0xdf05] << 8 | m[0xdf06] << 16
        n = m[0xdf07] | m[0xdf08] << 8 or 0x10000
        size = len(self.reu)
        for i in range(n):
            # the C64 Ultimate's REU address counter wraps at 512K
            r = (ra & ~0x7ffff | (ra + i) & 0x7ffff) % size; c = (c64 + i) & 0xffff
            if cmd & 3 == 0: self.reu[r] = m[c]
            elif cmd & 3 == 1: m[c] = self.reu[r]
            else: raise Exception('REU command %02x' % cmd)
        self.dmas += 1
        if not cmd & 0x20:                      # no autoload: addresses move on
            c64 = (c64 + n) & 0xffff; ra = ra & ~0x7ffff | (ra + n) & 0x7ffff
            m[0xdf02] = c64 & 0xff; m[0xdf03] = c64 >> 8
            m[0xdf04] = ra & 0xff; m[0xdf05] = ra >> 8 & 0xff; m[0xdf06] = ra >> 16
            m[0xdf07] = 1; m[0xdf08] = 0
        return cmd & 0x7f                       # (what $DF01 holds after)

    def _reader(self):
        while True:
            b = self.proc.stdout.read1(4096)
            if not b: break
            if self.telnet: b = b.replace(b'\xff', b'\xff\xff')
            self.rxq.put(b)

    def _avail(self):
        while not self.rxq.empty():
            self.pending += self.rxq.get()
        if not self.pending:
            time.sleep(0.0005)
        return len(self.pending) > 0

    # 1 tick per real 1/60 s so sz/rz timeouts and ours agree
    def _jiffy(self):
        return min(255, int((time.time() - self.j0) * 60))
    def _setj(self, v):
        self.j0 = time.time() - v / 60.0

    def rts(self):
        m = self.mpu
        lo = self.mem[0x100 + ((m.sp + 1) & 0xff)]; hi = self.mem[0x100 + ((m.sp + 2) & 0xff)]
        m.sp = (m.sp + 2) & 0xff
        m.pc = ((hi << 8) | lo) + 1

    def setc(self, c):
        m = self.mpu
        m.p = (m.p | m.CARRY) if c else (m.p & ~m.CARRY)

    def getb(self):
        m = self.mpu
        if self.swl and self.mem[0x081a] == 0x03:
            # RTS off: the sender stops after what's in flight
            if self.budget <= 0:
                m.a = 0; self.setc(1); return
            self.budget -= 1
        else:
            self.budget = 20
        self._avail()
        if self.pending:
            b = self.pending.pop(0)
            if self.noise and random.random() < self.noise:
                b ^= 0x5a
            m.a = b; self.setc(0)
        else:
            m.a = 0; self.setc(1)

    def trap(self):
        m = self.mpu; pc = m.pc; mem = self.mem
        if pc == 0xcd03:
            f = m.a
            if f == 0x04:
                self.getb()
            elif f == 0x1d:
                v = self.vars.get(m.x, b'0:' if m.x == 0x21 else b'')
                mem[0x61] = len(v); mem[0x62] = 0x00; mem[0x63] = 0x30
                for i, c in enumerate(v): mem[0x3000 + i] = c
            elif f == 0x1e:
                if m.x == 0:
                    ln = mem[0x61]; p = mem[0x62] | mem[0x63] << 8
                    self.vars[0] = bytes(mem[p + i] for i in range(ln))
                elif m.x in (0x1e, 0x1f):
                    self.vars[m.x] = mem[0x61] << 8 | mem[0x62]
                elif m.x == 0x11:   # packed float -> rc
                    e = mem[0x61]
                    if e == 0: self.rc = 0
                    else:
                        man = (mem[0x62] | 0x80) << 24 | mem[0x63] << 16 | mem[0x64] << 8 | mem[0x65]
                        self.rc = man * 2.0 ** (e - 0x80 - 32)
                        assert self.rc == int(self.rc); self.rc = int(self.rc)
            elif f == 0x34:
                if m.y == 3: mem[0x62] = self.flag16
                else: self.flag16 = m.y
            else:
                raise Exception('mlcall %02x' % f)
        elif pc == 0xffc9 or (self.swl and pc == 0x0828):
            if pc == 0x0828: self.rawwrites += 1
            self.out = m.x; self.setc(0)
        elif pc == 0x0803:
            pass
        elif pc == 0x0809:
            self.getb()
        elif pc == 0xffc6:
            self.inp = m.x; self.setc(0)
        elif pc == 0xffcc or (self.swl and pc == 0x082b):
            self.out = self.inp = None
        elif pc == 0xffd2 or pc == 0x080c:
            if pc == 0x080c or self.out == 0x83:   # $080C: the driver's put
                b = m.a
                if self.onoise and random.random() < self.onoise: b ^= 0x21
                if self.telnet:
                    if self.iac:
                        self.iac = False
                        if b != 0xff: raise Exception('BBS sent bare IAC %02x' % b)
                        b = None
                    elif b == 0xff: self.iac = True
                if b is not None: self.proc.stdin.write(bytes([b]))
                self.sent.append(m.a)
                if len(self.sent) > 64: self.flush()
            elif self.out == 2:
                self.disk_out.append(m.a)
            elif self.out == 9:
                self.logfile.append(m.a)
            else:
                raise Exception('chrout to %r' % self.out)
        elif pc == 0xffcf:
            assert self.inp == 2 and self.d2open
            if self.disk_ip < len(self.disk_in):
                m.a = self.disk_in[self.disk_ip]; self.disk_ip += 1
                self.status = 64 if self.disk_ip >= len(self.disk_in) else 0
            else:
                m.a = 13; self.status = 0x42
        elif pc == 0xffb7:
            m.a = self.status
            m.p = (m.p & ~m.ZERO) | (m.ZERO if m.a == 0 else 0)
        elif pc in (0xffba, 0xffbd, 0xffc0, 0xffc3):
            if pc == 0xffbd:
                self.logname = bytes(mem[(m.x | m.y << 8) + i] for i in range(m.a))
            if pc == 0xffba: self.lfs = (m.a, m.x, m.y)
            if pc == 0xffc3 and m.a == 2: self.d2open = False
            if pc == 0xffc0:
                if self.lfs[0] == 2:
                    assert self.lfs == (2, 8, 2) and not self.d2open, self.lfs
                    self.reopens.append(self.logname)
                    self.d2open = True; self.disk_ip = 0; self.status = 0
                else: self.logfile = bytearray()
            self.setc(0)
        elif pc == 0xad9e:   # FRMEVL: expect MID$(STR$(DR%(BN+6)),2)+":"+AN$
            p = mem[0x7a] | mem[0x7b] << 8
            txt = bytes(mem[p + i] for i in range(26))
            assert txt == bytes.fromhex('ca28c42844522528424eaa3629292c3229aa223a22aa414e2400'), txt.hex()
            assert mem[1] == 0x37
            v = str(self.drive).encode() + b':' + self.vars.get(0, b'')
            for i, c in enumerate(v): mem[0x3100 + i] = c
            self.estr = len(v)
        elif pc == 0xb6a3:   # FRESTR
            m.a = self.estr; mem[0x22] = 0x00; mem[0x23] = 0x31
        elif pc == 0xbc4f:
            self.rc = mem[0x62] << 16 | mem[0x63] << 8 | mem[0x64]
            mem[0x66] = 0
        else:
            return False
        self.rts()
        return True

    def flush(self):
        if self.sent:
            try: self.proc.stdin.flush()
            except BrokenPipeError: pass
            self.sent = bytearray()

    def call(self, x, y=0, limit=int(os.environ.get("CALLLIMIT", "60"))):
        m = self.mpu
        # return to $fff0
        m.sp = 0xf0
        self.mem[0x1f1] = 0xef; self.mem[0x1f2] = 0xff
        m.pc = 0xc000; m.x = x; m.y = y; m.a = 0
        self.mem[0x7a] = 0x34; self.mem[0x7b] = 0x12
        for i in range(0x200, 0x259): self.mem[i] = random.randrange(256)   # BASIC input buffer
        t = time.time(); n = 0
        traps = {0xad9e, 0xb6a3, 0x0803, 0x0809, 0x080c, 0x0828, 0x082b, 0xcd03, 0xffc9, 0xffc6, 0xffcc, 0xffd2, 0xffcf, 0xffb7, 0xbc4f, 0xffba, 0xffbd, 0xffc0, 0xffc3}
        while m.pc != 0xfff0:
            if m.pc in traps and (self.swl or m.pc >= 0x0900 or m.pc in (0x0803, 0x0809, 0x080c)):
                if m.pc in (0xffcc, 0xcd03, 0x082b, 0x0809): self.flush()
                self.trap(); continue
            if m.pc < 0x0800 and m.pc not in (0,):
                pass
            m.step(); n += 1
            if time.time() - t > limit:
                raise Exception('timeout in call X=%d pc=%04x' % (x, m.pc))
        self.flush()
        assert self.mem[0x7a] == 0x34 and self.mem[0x7b] == 0x12 and self.mem[1] == 0x36, 'TXTPTR/$01 not restored'
        return dict(a=self.vars.get(0x1e), b=self.vars.get(0x1f), rc=self.rc, an=self.vars.get(0))

def petscii(s):
    return s.swapcase().encode()
