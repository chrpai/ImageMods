# tools/patch_login.py on stand-ins for i/lo.login and i.lo (the stock lines
# it changes, and free numbers where it adds). Needs petcat (VICE).
#   python3 test/test_patch_login.py
import os, sys, subprocess, tempfile, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
tool = os.path.join(here, '..', 'tools', 'patch_login.py')
spec = importlib.util.spec_from_file_location('patch_login', tool)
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
login = pl.detok(os.path.join(out, 'i_lo.login'))
check('3 failed logins log off (was 5)', 'on-(k>2)goto4174' in login[4170] and 'goto4020' in login[4174])
check('i.lo: F7 straight to the login', pl.detok(os.path.join(out, 'i.lo'))[3107] == 'goto3116')

out2 = os.path.join(tmp, 'out2')
r = run(out, out2)
check('already patched: patched again, same files', r.returncode == 0 and all(
    open(os.path.join(out, f), 'rb').read() == open(os.path.join(out2, f), 'rb').read()
    for f in ('i_lo.login', 'i.lo')))

bad = os.path.join(tmp, 'bad')
stand_ins(bad, ('i/lo.login', 4150, 'rem another login mod'))
r = run(bad, os.path.join(tmp, 'x'))
check('a line changed by another mod: that module refused, the other patched',
      r.returncode != 0 or ('4150' in r.stdout and not os.path.exists(os.path.join(tmp, 'x', 'i_lo.login'))),
      r.stdout)
check('...i.lo still patched', os.path.exists(os.path.join(tmp, 'x', 'i.lo')))

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
