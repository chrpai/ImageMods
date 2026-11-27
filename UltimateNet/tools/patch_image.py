#!/usr/bin/env python3
"""Add the Ultimate Net option to Image BBS 3.0's BASIC modules.

    python3 tools/patch_image.py IN_DIR OUT_DIR

IN_DIR holds the PRG files as they are on the BBS: im, sub.modem, i.t,
i.lo, and i/IM.modem, i/lo.login, i/lo.new (an "i/" name also as "i_..."
or "i-..."). OUT_DIR gets patched copies under the same names; modules
not found are skipped. Needs petcat (VICE).

Each change names the line it replaces and what that line must say now.
If a line was changed by other mods, the module is left alone and the
script says which line to merge by hand. New lines only go into numbers
that are free and that the program can't fall into.
"""
import os, subprocess, sys, tempfile

# The detection: the UCI answers ($DF1D reads $C9 when idle) and its
# network target identifies itself. Sets xu = -1 if found, 0 if not.
PROBE = lambda n: {
    n:     'xu=.:ifpeek(57117)<>201thenreturn',
    n + 1: 'poke57117,3:poke57117,1:poke57116,1:t=.',
    n + 2: 't=t+1:if(peek(57116)and48)=16andt<500then%d' % (n + 2),
    n + 3: 'b$="":fort=1to40:if(peek(57116)and128)thenb$=b$+chr$(peek(57118)):next',
    n + 4: 'poke57116,2:xu=-(left$(b$,19)="ultimate-ii network"):return',
}

PATCHES = {
    # boot: type 2 loads ml.rs232.net if the network target answers,
    # else the SwiftLink driver on an Ultimate, the user port elsewhere
    'im': {
        'replace': {
            # no bells: the connect banner (during terminal detection) and
            # the new mail notice rang the caller's bell
            3150: ('x=48:gosub1:&,2,2:c1$="{clr}{f6}{CTRL-G}"+a$+"{f6}{f6}":x=49:gosub1:&,2,2:c2$="{f6}{f6}"+a$+"{f6}{f6}"',
                   'x=48:gosub1:&,2,2:c1$="{clr}{f6}"+a$+"{f6}{f6}":x=49:gosub1:&,2,2:c2$="{f6}{f6}"+a$+"{f6}{f6}"'),
            4064: ('&"\\h9\\h9\\h7ed!{f6}{f6}{wht}{CTRL-G}You Have New E-Mail Waiting:{f6}{f6}{grn}Read Now? ":gosub96',
                   '&"\\h9\\h9\\h7ed!{f6}{f6}{wht}You Have New E-Mail Waiting:{f6}{f6}{grn}Read Now? ":gosub96'),
            # BASIC ends at $9C00, not $A000: the network driver has more
            # code, its receive ring and its send buffer at $9C00-$9FFF
            3002: ('open131,2,134,chr$(6):poke248,203:poke250,204:poke56,160:poke52,160',
                   'open131,2,134,chr$(6):poke248,203:poke250,204:poke56,156:poke52,156'),
            3096: ('dr=5:gosub4:a$=dr$+"ml.rs232":&,7,dv%,2:&,16,a',
                   'b$="":ifa=2thengosub3520:gosub3526'),
            3097: ('z3$="Reading System Info...":gosub3404',
                   'dr=5:gosub4:a$=dr$+"ml.rs232"+b$:&,7,dv%,2:&,16,a:z3$="Reading System Info...":gosub3404'),
            3510: ('&"{f6}RS232 Device Type:{f6}Enter 0 for User Port{f6}Enter 1 for Swiftlink{f6}> \\g1"',
                   'gosub3520:&"{f6}RS232 Device Type:{f6}Enter 0 for User Port{f6}Enter 1 for Swiftlink{f6}":ifxuthen:&"Enter 2 for Ultimate Net{f6}"'),
            3512: ('a=val(an$):ifa<0ora>1then3510',
                   '&"> \\g1":a=val(an$):ifa<0ora>1-xuthen3510'),
        },
        'add': {**PROBE(3520),
            3526: 'ifxuthenb$=".net":return',
            3527: 'a=-(peek(57117)=201):&"{f6}Ultimate Net not found!{f6}":return',
        },
    },
    # menus: flag 11 offers 2 = Ultimate Net when detected; the init string
    # is the relay address (host:port) for it
    'i/IM.modem': {
        'replace': {
            4074: ('a$=" Normal":ifmid$(mt$,11,1)="1"thena$="SwiftLink"',
                   'a$=mid$(" Normal     SwiftLink   Ultimate Net",val(mid$(mt$,11,1))*12+1,12)'),
            4196: ('b$="01":goto4004',
                   'gosub4450:b$="01":ifxuthen:&"{yel}2: {lblu}Ultimate Net (C64 Ultimate){f6}":b$="012"'),
            4220: ('&"{cyn}Current (Customizable) Init String:{f6}":a$=in$:ifin$="^"thena$="<None>"',
                   'b$="Init String":ifmid$(mt$,11,1)="2"thenb$="Relay (host:port)"'),
            4222: ('&"\\$a{f6}{cyn}Enter New Init String (35 Char. Max.):{f6}RETURN{$a0}to Keep The Same.{f6}"',
                   '&"\\$a{f6}{cyn}Enter New "+b$+" (35 Char. Max.):{f6}RETURN{$a0}to Keep The Same.{f6}"'),
        },
        'add': {**PROBE(4450),
            4197: 'goto4004',
            4221: '&"{cyn}Current "+b$+":{f6}":a$=in$:ifin$="^"thena$="<None>"',
        },
    },
    # modem setup: for Ultimate Net the init string is the relay address;
    # it goes into the driver's config block ($0812) instead of to the modem
    'sub.modem': {
        'replace': {
            60035: ('an$=in$:&,15,2:m$=an$:gosub60045',
                    'an$=in$:&,15,2:m$=an$:on-(mid$(mt$,11,1)="2")goto60041:gosub60045'),
            # stock bug, any interface: the login (i.lo 3114) always calls this
            # to answer, so with auto-answer the caller got "ata" as text. Only
            # send ATA while there is no carrier yet ($07F1 bit 7 = carrier).
            60180: ('onntgoto999:print#131,"ata":return',
                    'onntgoto999:on-(peek(2033)>127)goto999:print#131,"ata":return'),
            # the bare AT Image sends when it sets the baud rate without a
            # carrier (wakes a real modem): nothing to wake on Ultimate Net,
            # and the relay could be answering a caller just then
            # stock: Modem Config shows "DTR" for anything but "E" in flag 2,
            # but this used DTR only for "D", so a blank flag hung up with
            # +++ and ATH. Now it does what the screen says.
            60075: ('ifmid$(mt$,2,1)="D"then60295',
                    'ifmid$(mt$,2,1)<>"E"then60295'),
            60305: ('if(peek(2033)and128)=0thenprint#131,"at"',
                    'if(peek(2033)and128)=0andmid$(mt$,11,1)<>"2"thenprint#131,"at"'),
        },
        'add': {
            # host up to ":" (29 characters at most), port after it (6400);
            # only if the driver at $0800 is this one ("UN" at $0812)
            60041: 'a$=in$:b=6400:x=len(a$)+(a$="^"):on-(peek(2066)<>85)goto60395:on-(x=0)goto60043:fori=1tox:a=asc(mid$(a$,i))and127:if(a>44anda<58anda<>47)or(a>64anda<91)thennext:goto60043',
            60042: 'b=val(mid$(a$,i+1)):x=i-1',
            60043: 'c=.:x=x+(x>29)*(x-29):on-(x=0)goto60044:fori=1tox:a=asc(mid$(a$,i))and127:c=c-(peek(2070+i)<>a):poke2070+i,a:next',
            # 0 after the host, the port, and the request flag if anything changed
            60044: 'c=c-(peek(2071+x)<>.):poke2071+x,.:a=b-256*int(b/256):c=c-(peek(2068)<>a):poke2068,a:a=int(b/256):c=c-(peek(2069)<>a):poke2069,a:poke2070,peek(2070)or-(c<>0):goto60395',
        },
    },
    # Image Term: wait long enough for a TCP connect, and only call a 1
    # (CONNECT) a connection
    'i.t': {
        'replace': {
            3604: ('a$="":t=50', 'a$="":t=600'),
            3606: ('&,4:a=peek(780)and127:t=t-1:&,22,1:ifathenb=1:a=1:return',
                   '&,4:a=peek(780)and127:t=t-1:&,22,1:ifa=49thenb=1:a=1:return'),
        },
        'add': {
            3607: 'ifa=51thent=.',
        },
    },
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
    # new user: no bell at "Press RETURN To Continue"
    'i/lo.new': {
        'replace': {
            4062: ('&"{f6}Press RETURN To Continue.{f6}{f6}: {CTRL-G}\\i1"',
                   '&"{f6}Press RETURN To Continue.{f6}{f6}: \\i1"'),
        },
        'add': {},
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
