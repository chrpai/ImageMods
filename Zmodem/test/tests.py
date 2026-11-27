import os, sys, shutil, random, time, filecmp
sys.path.insert(0, os.path.dirname(__file__))
from harness import BBS, petscii
W = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'work')
random.seed(1)
def opt(bbs):
    f = os.environ.get('OPTF')   # option digit override, e.g. 4 = no size count
    bbs.call(4, int(f) if f else 1 if os.environ.get('TELNET') == '1' else 2)
    return bbs
def fresh(n):
    d = os.path.join(W, n); shutil.rmtree(d, ignore_errors=True); os.makedirs(d); return d
def data(n): return bytes(random.randrange(256) for _ in range(n))

def t_download_single(size=3000, noise=0.0):
    d = fresh('dl1'); bbs = opt(BBS(['rz', '-vv', '-y'], d, noise=noise))
    bbs.disk_in = data(size); bbs.vars[0] = petscii('test.prg')
    r = bbs.call(0); bbs.proc.wait(10)
    got = open(os.path.join(d, 'test.prg'), 'rb').read()
    print('download single noise=%s' % noise, r, 'OK' if got == bbs.disk_in else 'MISMATCH %d' % len(got), bbs.reopens, 'REU DMAs: %d' % bbs.dmas)

def t_download_batch(sizes=(700, 1, 2049, 512)):
    d = fresh('dlb'); bbs = opt(BBS(['rz', '-vv', '-y'], d))
    files = {}
    for i, sz in enumerate(sizes):
        nm = 'file%d' % i
        bbs.disk_in = data(sz); bbs.disk_ip = 0; bbs.status = 0; bbs.d2open = True
        bbs.vars[0] = petscii(nm + ',p'); r1 = bbs.call(2)
        files[nm] = bbs.disk_in
        r = bbs.call(0); print(' batch file', nm, sz, r1['rc'], r)
    bbs.vars[0] = b''; bbs.call(2); bbs.proc.wait(10)
    ok = all(open(os.path.join(d, n), 'rb').read() == v for n, v in files.items())
    print('download batch', 'OK' if ok else 'MISMATCH', bbs.reopens)

def t_download_reu_too_small():
    # REU smaller than the file: refused before anything is sent
    d = fresh('dlsmall'); bbs = opt(BBS(['rz', '-vv', '-y'], d))
    bbs.disk_in = data(len(bbs.reu) + 1000); bbs.vars[0] = petscii('big.prg')
    r = bbs.call(0); bbs.proc.kill()
    print('download REU too small', r, 'OK' if r['rc'] == 0 and not bbs.sent.count(b'*'[0]) > 20 else 'MISMATCH (sent anyway)')

def t_upload_single(size=5000, noise=0.0):
    d = fresh('ul1'); src = os.path.join(d, 'Upload.PRG'); open(src, 'wb').write(data(size))
    bbs = opt(BBS(['sz', '-vv', 'Upload.PRG'], d, noise=noise))
    r = bbs.call(1); bbs.proc.wait(10)
    print('upload single noise=%s' % noise, r, 'OK' if bytes(bbs.disk_out) == open(src, 'rb').read() else 'MISMATCH %d' % len(bbs.disk_out))

def t_upload_batch():
    d = fresh('ulb'); names = ['a.txt', 'Big.Prg', 'empty']; sizes = [100, 4000, 0]
    for n, s in zip(names, sizes): open(os.path.join(d, n), 'wb').write(data(s))
    bbs = opt(BBS(['sz', '-vv'] + names, d))
    got = {}
    while True:
        r = bbs.call(3)
        if not r['an']: break
        bbs.disk_out = bytearray(); r2 = bbs.call(1)
        got[r['an']] = bytes(bbs.disk_out); print(' got', r['an'], r2)
    bbs.proc.wait(10)
    ok = [got.get(petscii(n.split('.')[0])) for n in names]
    print('upload batch names', list(got.keys()))
    ok = all(open(os.path.join(d, n), 'rb').read() == v for n, v in zip(names, got.values()))
    print('upload batch', 'OK' if ok else 'MISMATCH')

if __name__ == "__main__":
  for t in sys.argv[1:]:
    st = time.time(); eval(t); print('  (%.1fs)' % (time.time() - st))
