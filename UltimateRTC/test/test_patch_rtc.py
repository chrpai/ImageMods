# tools/patch_rtc.py on a stand-in for im (the stock lines it touches, and
# their neighbours). Needs petcat (VICE).
#   python3 test/test_patch_rtc.py
import os, sys, tempfile, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('patch_rtc', os.path.join(here, '..', 'tools', 'patch_rtc.py'))
pr = importlib.util.module_from_spec(spec); spec.loader.exec_module(pr)

ok = True
def check(name, cond, info=''):
    global ok
    print(('OK  ' if cond else 'FAIL'), name, '' if cond else info)
    ok &= bool(cond)

tmp = tempfile.mkdtemp()
def prg(lines, name):
    p = os.path.join(tmp, name)
    pr.tok(lines, p)
    return p

stock = {
    3346: 'rem before',
    3348: pr.REPLACE[3348][0],
    3350: 'z$=left$(a$,2)',
    3366: 'gosub3364:sys49152:sys49155:goto3362',
    3400: 'z1$="":z2$=""',
}
src = prg(stock, 'im')
out = os.path.join(tmp, 'im.out')
check('stock im: patched', pr.patch(src, out) == [])
got = pr.detok(out)
check('line 3348: the UCI read first, the driver paused around it',
      got[3348] == pr.REPLACE[3348][1] and 'sys2054:gosub3368:sys2051' in got[3348])
check('lines 3368-3394 added', all(got.get(n) == t for n, t in pr.ADD.items()))
check('the other lines untouched', all(got[n] == stock[n] for n in (3346, 3350, 3366, 3400)))
check('no answer: the command is aborted', 'pokewu,4:return' in got[3370])

out2 = os.path.join(tmp, 'im.out2')
check('already patched: patched again, same result',
      pr.patch(out, out2) == [] and open(out, 'rb').read() == open(out2, 'rb').read())

changed = dict(stock); changed[3348] = 'z3$="my own clock code"'
p = pr.patch(prg(changed, 'im.changed'), os.path.join(tmp, 'x1'))
check('line 3348 changed by another mod: refused', p and '3348' in p[0] and not os.path.exists(os.path.join(tmp, 'x1')))

used = dict(stock); used[3370] = 'rem taken'
p = pr.patch(prg(used, 'im.used'), os.path.join(tmp, 'x2'))
check('line 3370 already used: refused', p and '3370' in p[0] and not os.path.exists(os.path.join(tmp, 'x2')))

print('\nall passed' if ok else '\nFAILED')
sys.exit(0 if ok else 1)
