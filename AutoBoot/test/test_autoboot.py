# The AutoBoot patch without the KERNAL itself (it isn't ours to ship): a
# stand-in with the free space and the reset jump of u64hskernal931v4.bin.
# Run after src/build.sh:
#   python3 test/test_autoboot.py
# With the real KERNAL, set KERNAL=path/to/u64hskernal931v4.bin to check
# the result against the known patched file too.
import os, sys, hashlib, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('patch_autoboot', os.path.join(here, '..', 'tools', 'patch_autoboot.py'))
pa = importlib.util.module_from_spec(spec); spec.loader.exec_module(pa)

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

build = open(os.path.join(here, '..', 'build', 'autoboot.bin'), 'rb').read()
lbl = {}
for l in open(os.path.join(here, '..', 'build', 'autoboot.lbl')):
    p = l.split()
    if len(p) == 3: lbl[p[2].lstrip('.')] = int(p[1], 16)
check('patch_autoboot.py carries the current build of autoboot.s', pa.XCODE == build)
check('the code fits the free space ($FB18-$FC56)', len(build) <= pa.FREE and lbl['boot'] == 0xfb18)

k = bytearray(range(256)) * 32                       # a stand-in KERNAL
k[0xfb18 - 0xe000:0xfc57 - 0xe000] = bytes([0x33]) * (0xfc57 - 0xfb18)
k[0xfcff - 0xe000:0xfd02 - 0xe000] = bytes([0x6c, 0x00, 0xa0])
out = pa.patch(bytes(k), check_sha=False)
check('the code goes to $FB18', out[0xfb18 - 0xe000:0xfb18 - 0xe000 + len(build)] == build)
check('the reset routine ends with JMP $FB18', out[0xfcff - 0xe000:0xfd02 - 0xe000] == bytes([0x4c, 0x18, 0xfb]))
check('nothing else changed', all(out[i] == k[i] for i in range(8192)
      if not (0xfb18 - 0xe000 <= i < 0xfb18 - 0xe000 + len(build) or 0xfcff - 0xe000 <= i < 0xfd02 - 0xe000)))

# the loader is copied to $02A7 and ends on the IERROR/IMAIN vectors
stub = build[lbl['stub_load'] - 0xfb18:lbl['stub_end'] - 0xfb18]
check('the loader fills $02A7-$0303, ending on IERROR ($E38B) and IMAIN ($02A7)',
      0x02a7 + len(stub) == 0x0304 and stub[-4:] == bytes([0x8b, 0xe3, 0xa7, 0x02]))
check('it loads "IMAGE 3.0"', b'IMAGE 3.0' in stub)
check('...and clears $02A7 (Image\'s typed-ahead keys) before it RUNs Image',
      bytes([0xa9, 0x00, 0x8d, 0xa7, 0x02, 0x20, 0x71, 0xa8, 0x4c, 0xae, 0xa7]) in stub)

for what, bad in (('not free', 0xfb20), ('another reset jump', 0xfcff)):
    b2 = bytearray(k); b2[bad - 0xe000] = 0xea
    try:
        pa.patch(bytes(b2), check_sha=False); check('refused: ' + what, False)
    except ValueError:
        check('refused: ' + what, True)
try:
    pa.patch(bytes(k)); check('refused: not u64hskernal931v4.bin', False)
except ValueError as e:
    check('refused: not u64hskernal931v4.bin', 'SHA-256' in str(e))

real = os.environ.get('KERNAL')
if real:
    data = open(real, 'rb').read()
    check('the real KERNAL: patched as the known file',
          hashlib.sha256(pa.patch(data)).hexdigest() == pa.RESULT_SHA256)
old = os.environ.get('OLD')       # the earlier build's KERNAL, if at hand
if old:
    check('the earlier build: patched to the same file',
          hashlib.sha256(pa.patch(open(old, 'rb').read())).hexdigest() == pa.RESULT_SHA256)

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
