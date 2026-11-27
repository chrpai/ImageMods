#!/usr/bin/env python3
"""StreamlinedLogin: a shorter login for Image BBS 3.0.

    python3 tools/patch_login.py IN_DIR OUT_DIR

IN_DIR holds the PRG files as they are on the BBS: i/lo.login (also as
"i_lo.login" or "i-lo.login") and i.lo. OUT_DIR gets patched copies under
the same names; modules not found are skipped. Needs petcat (VICE).

- No "Press RETURN/ENTER To Login" step and no "Login:" prompt: the
  options are listed once, and typed at the handle prompt (a handle is
  4-20 characters, so one character is never one; digits still go
  through as ID numbers).
- At the console, I (instant login) is one of those options, and F7 goes
  straight to the login instead of asking "RETURN for normal or I for
  instant".
- Three failed logins and the caller is logged off (was five); a failed
  login asks again without listing the options again.
- A login that matches no account skips the security check: it writes a
  log, mails the account's owner and updates stats (the long pause and the
  bell), and there is no account. A wrong password still runs it.

Each change names the line it replaces and what that line must say now.
If a line was changed by other mods, the module is left alone and the
script says which line to merge by hand. Already patched lines are fine.
"""
import os, subprocess, sys, tempfile

PATCHES = {
    # login: no "Press RETURN to Login" step and no "Login:" prompt. The
    # options are listed once and typed at the handle prompt instead (a
    # handle is 4-20 characters, so one character is never one; digits
    # still go through as ID numbers). A failed login asks again without
    # listing the options again.
    'i/lo.login': {
        'replace': {
            4105: ('&"{f6}{f6} {cyn}Press {yel}RETURN{cyn}/{yel}ENTER {cyn}To Login\\_39  Press {f5}{yel}!{cyn}{f5} To Logoff"',
                   '&"{f6}{f6} {cyn}Press {f5}{yel}!{cyn}{f5} To Logoff"'),
            4112: ('&"{f6}{f6} {yel}Login{wht}: \\g1":on-(tr%<1)goto4020:a$=an$',
                   'goto4150'),
            4114: ('x=-(a$="!")-2*(a$="{f7}")-3*(a$="X")-4*(a$="M"):ifa$="I"thenmm=11:goto3000',
                   'x=-(a$="!")-2*(a$="{f7}"ora$="*")-3*(a$="X")-4*(a$="M"):ifa$="I"thenmm=11:goto3000'),
            4116: ('c=.:onxgosub4030,4032,4034,4040:on-(tr%<1)goto4020:mm=14:oncgoto4102,3000',
                   'c=.:onxgosub4030,4032,4034,4040:on-(tr%<1)goto4020:mm=14:oncgoto4150,3000'),
            4118: ('ifx=.then:&"Continue Login{f6}{f6}"',
                   'ifx=.then4151'),
            4150: ('&"{f6}{cyn}Enter Your {wht}Handle {cyn}Or {wht}Login {cyn}ID#{f6}{f6}\\b1: {wht}\\i1":on-(tr%<1)goto4020:dd$=an$',
                   '&"{f6}{cyn}Enter Your {wht}Handle {cyn}Or {wht}Login {cyn}ID#{f6}{f6}\\b1: {wht}\\i1":on-(tr%<1)goto4020:dd$=an$:a$=an$:on-(len(a$)=1)goto4114'),
            4052: ('&"{f6}{f6} Sorry, no new users are being accepted at this time.{f6}{f6}":goto4102',
                   '&"{f6}{f6} Sorry, no new users are being accepted at this time.{f6}{f6}":goto4150'),
            4170: ('ac%=16:k=k+1:on-(k>4)goto4020:lp=1:&"{f6}{f6}Enter {f5}NEW{f5} if you have no Login"',
                   'ac%=16:id=.:x%=.:i%=.:k%=.:k=k+1:on-(k>2)goto4174:lp=1:&"{f6}{f6}Enter {f5}NEW{f5} if you have no Login"'),
            # a login that isn't valid for any account (bad handle or ID):
            # no security check. It writes a log, mails the account owner and
            # updates stats, which is the long pause and the bell, and there
            # is no account to tell. A wrong password still runs it.
            4194: ('&"{f6}{f6}Login is not valid.":a$="telecheck":gosub4004:goto4170',
                   '&"{f6}{f6}Login is not valid.":on-(id=.)goto4170:a$="telecheck":gosub4004:goto4170'),
            4172: ('lp=1:&" ID, or {f5}HELP{f5} if you are having trouble logging on.{f6}":goto4102',
                   'lp=1:&" ID, or {f5}HELP{f5} if you are having trouble logging on.{f6}":goto4150'),
        },
        'add': {
            # at the console: list I (instant login) with the other options
            # (falls in from 4110, on purpose)
            4111: 'ifzzthen:&"{f6} Press {f5}{yel}I{cyn}{f5} For Instant Login"',
            # three failed logins and the caller is logged off (was five)
            4174: '&"{f6}{f6}Too many failed login attempts.{f6}":goto4020',
        },
    },
    # console login (F7): no "RETURN for normal or I for instant" question;
    # straight to the login, where I is one of the options
    'i.lo': {
        'replace': {
            3107: ('&,22,5', 'goto3116'),
        },
        'add': {},
    },
}

def names(module):
    base = module.replace('/', '_')
    return [module.replace('/', '_'), module.replace('/', '-'), base]


def detok(path):
    with tempfile.NamedTemporaryFile(suffix='.txt', delete=False) as t:
        out = t.name
    subprocess.run(['petcat', '-2', '-o', out, '--', path], check=True,
                   stderr=subprocess.DEVNULL)
    lines = {}
    for l in open(out, encoding='latin1'):
        l = l.rstrip('\n')
        if not l.strip():
            continue
        num, _, text = l.strip().partition(' ')
        lines[int(num)] = text
    os.unlink(out)
    return lines


def tok(lines, path):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='latin1') as t:
        for n in sorted(lines):
            t.write('%d %s\n' % (n, lines[n]))
        src = t.name
    subprocess.run(['petcat', '-w2', '-l', '0801', '-o', path, '--', src], check=True,
                   stderr=subprocess.DEVNULL)
    os.unlink(src)


def patch(module, spec, src, dst):
    lines = detok(src)
    problems = []
    for n, (old, new) in spec['replace'].items():
        if lines.get(n) == new:
            continue                                # already patched
        if lines.get(n) != old:
            problems.append('line %d is not what this patch expects:\n  found:    %s\n  expected: %s'
                            % (n, lines.get(n), old))
    for n, text in spec['add'].items():
        if text is not None and n in lines and lines[n] != text:
            problems.append('line %d is already used: %s' % (n, lines[n]))
    if problems:
        print('%s: not patched\n  %s' % (module, '\n  '.join(problems)))
        return False
    for n, (old, new) in spec['replace'].items():
        lines[n] = new
    for n, text in spec['add'].items():
        if text is not None:
            lines[n] = text
    tok(lines, dst)
    print('%s: patched -> %s' % (module, dst))
    return True


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    src_dir, dst_dir = sys.argv[1], sys.argv[2]
    os.makedirs(dst_dir, exist_ok=True)
    ok = True
    for module, spec in PATCHES.items():
        src = next((os.path.join(src_dir, n) for n in names(module)
                    if os.path.exists(os.path.join(src_dir, n))), None)
        if src is None:
            print('%s: not found in %s, skipped' % (module, src_dir))
            continue
        ok &= patch(module, spec, src, os.path.join(dst_dir, os.path.basename(src)))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
