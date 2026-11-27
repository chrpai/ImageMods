# tools/patch_nobells.py on stand-ins for im, i/lo.new and ml 3.0 (the
# stock lines and bytes it touches). Needs petcat (VICE).
#   python3 test/test_patch_nobells.py
import os, sys, subprocess, tempfile, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
tool = os.path.join(here, '..', 'tools', 'patch_nobells.py')
spec = importlib.util.spec_from_file_location('patch_nobells', tool)
nb = importlib.util.module_from_spec(spec); spec.loader.exec_module(nb)

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

def stand_ins(d, ml_bytes=None):
    os.makedirs(d, exist_ok=True)
    for module, spec in nb.BASIC.items():
        lines = {n: old for n, (old, new) in spec.items()}
        lines[min(lines) - 2] = 'rem before'
        lines[max(lines) + 2] = 'rem after'
        nb.tok(lines, os.path.join(d, module.replace('/', '_')))
    ml = bytearray([0x00, 0x6c]) + bytearray(0xa500 - 0x6c00)
    off = 0xa426 - 0x6c00 + 2
    ml[off:off + 5] = ml_bytes or nb.ML[0][2]
    open(os.path.join(d, 'ml 3.0'), 'wb').write(ml)

def run(src, dst):
    return subprocess.run([sys.executable, tool, src, dst], capture_output=True, text=True)

tmp = tempfile.mkdtemp()
src, out = os.path.join(tmp, 'in'), os.path.join(tmp, 'out')
stand_ins(src)
r = run(src, out)
check('stock files: all three patched', r.returncode == 0 and r.stdout.count('patched ->') == 3, r.stdout)
im = nb.detok(os.path.join(out, 'im'))
new = nb.detok(os.path.join(out, 'i_lo.new'))
check('im 3150, 4064: no {CTRL-G}', all('{CTRL-G}' not in im[n] for n in (3150, 4064)) and im[3150] == nb.BASIC['im'][3150][1])
check('i/lo.new 4062: no {CTRL-G}', new[4062] == nb.BASIC['i/lo.new'][4062][1])
check('the other lines untouched', im[3148] == 'rem before' and new[4064] == 'rem after')
ml = open(os.path.join(out, 'ml 3.0'), 'rb').read()
check('ml 3.0: RTS at $A426', ml[0xa426 - 0x6c00 + 2] == 0x60)

out2 = os.path.join(tmp, 'out2')
r = run(out, out2)
check('already patched: patched again, same files', r.returncode == 0 and all(
    open(os.path.join(out, f), 'rb').read() == open(os.path.join(out2, f), 'rb').read()
    for f in ('im', 'i_lo.new', 'ml 3.0')))

bad = os.path.join(tmp, 'bad')
stand_ins(bad, ml_bytes=bytes([0xea] * 5))
r = run(bad, os.path.join(tmp, 'x'))
check('another ml 3.0: refused, the rest still patched',
      r.returncode == 1 and 'A426' in r.stdout and not os.path.exists(os.path.join(tmp, 'x', 'ml 3.0'))
      and os.path.exists(os.path.join(tmp, 'x', 'im')), r.stdout)

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
