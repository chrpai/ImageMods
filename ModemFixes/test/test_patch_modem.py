# tools/patch_modem.py on stand-ins for sub.modem and i.t (the stock lines
# it changes, and free numbers where it adds). Needs petcat (VICE).
#   python3 test/test_patch_modem.py
import os, sys, subprocess, tempfile, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
tool = os.path.join(here, '..', 'tools', 'patch_modem.py')
spec = importlib.util.spec_from_file_location('patch_modem', tool)
pl = importlib.util.module_from_spec(spec); spec.loader.exec_module(pl)

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

def stand_ins(d, change=None):
    os.makedirs(d, exist_ok=True)
    for module, spec in pl.PATCHES.items():
        lines = {n: old for n, (old, new) in spec['replace'].items()}
        lines[1] = 'rem untouched'
        if change and change[0] == module:
            lines[change[1]] = change[2]
        pl.tok(lines, os.path.join(d, module.replace('/', '_')))

def run(src, dst):
    return subprocess.run([sys.executable, tool, src, dst], capture_output=True, text=True)

tmp = tempfile.mkdtemp()
src, out = os.path.join(tmp, 'in'), os.path.join(tmp, 'out')
stand_ins(src)
r = run(src, out)
check('stock lines: both modules patched', r.returncode == 0 and r.stdout.count('patched ->') == 2, r.stdout)
for module, spec in pl.PATCHES.items():
    got = pl.detok(os.path.join(out, module.replace('/', '_')))
    check('%s: every changed line as the patch says' % module,
          all(got.get(n) == new for n, (old, new) in spec['replace'].items()))
    check('%s: the added lines there' % module,
          all(got.get(n) == t for n, t in spec['add'].items() if t is not None))
    check('%s: other lines untouched' % module, got.get(1) == 'rem untouched')
sm = pl.detok(os.path.join(out, 'sub.modem'))
check('hang-up: DTR for anything but E', sm[60075] == 'ifmid$(mt$,2,1)<>"E"then60295')
check('ATA only without carrier', 'peek(2033)>127' in sm[60180])
it = pl.detok(os.path.join(out, 'i.t'))
check('Image Term: only "1" is a connection, "3" ends the wait', 'ifa=49then' in it[3606] and it[3607] == 'ifa=51thent=.')

out2 = os.path.join(tmp, 'out2')
r = run(out, out2)
check('already patched: patched again, same files', r.returncode == 0 and all(
    open(os.path.join(out, f), 'rb').read() == open(os.path.join(out2, f), 'rb').read()
    for f in ('sub.modem', 'i.t')))

bad = os.path.join(tmp, 'bad')
stand_ins(bad, ('sub.modem', 60180, 'rem another modem mod'))
r = run(bad, os.path.join(tmp, 'x'))
check('a line changed by another mod: that module refused, the other patched',
      r.returncode != 0 or ('60180' in r.stdout and not os.path.exists(os.path.join(tmp, 'x', 'sub.modem'))),
      r.stdout)
check('...i.t still patched', os.path.exists(os.path.join(tmp, 'x', 'i.t')))

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
