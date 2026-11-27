#!/usr/bin/env python3
"""AnsiScreens: ANSI art goes to ANSI callers byte for byte.

    python3 tools/patch_ansi.py IN_DIR OUT_DIR

IN_DIR holds the files as they are on the BBS: "ml 3.0", and i.lo if you
want the login pause. OUT_DIR gets patched copies under the same names;
files not found are skipped. Needs petcat (VICE) for i.lo.

ml 3.0   A hook on Image's file display (&,3), which every module uses for
         screens read from files. For a caller in ANSI mode, a file that
         starts with ESC goes to the RS232 driver untouched (no
         translation, no MCI codes), and the console shows
         "[ANSI s.login 2 80]". Everything else is Image's own
         display. The hook (src/ansix.s, built into this script) goes into
         free space at the end of the bank that holds &,3: "ml 3.0" bytes
         $9F44-$9FFF, $C344-$C3FF when Image swaps the bank in; the bank's
         entry jump ($9C00) points to it.
i.lo     Optional: a caller detected as ANSI is set to 80 columns
         without being asked (lines 3574-3575), and after the login screen
         (s.login) ANSI and C/G callers get a centered yellow "-=[ Press Any Key ]=-", so the art isn't
         scrolled away (new lines 3117, 3590-3591; a hang-up there logs
         the caller off).

Each change is checked against stock Image 3.0 first: if anything differs,
that file is left alone and the script says what. Running it on files
already patched is fine. Other mods here change other places of the same
files (NoBells: ml 3.0 $A426; StreamlinedLogin: i.lo 3107).

After a change to src/ansix.s, run src/build.sh and then
    python3 tools/patch_ansi.py --update
"""
import os, subprocess, sys, tempfile

ML_LOAD = 0x6c00                  # "ml 3.0" loads here
BANK = 0x9c00                     # the &,3 bank in the file (runs at $C000)
XADDR = 0xc344                    # where the hook runs ($C344-$C3FF)
ENTRY_OLD = bytes([0x4c, 0x3c, 0xc0])    # JMP $C03C

# src/ansix.s, built (src/build.sh)
XCODE = bytes.fromhex(
    "c000d043ad02132904f03c8af0038ef707aef70720c6ff20cfff8dfac3a6908e"
    "fbc3c91bf039ad2a038dfcc3ad2b038dfdc3a98e8d2a03a9c38d2b03aef707a0"
    "00203cc04c96c34c3cc02096c3adfac31860adfcc38d2a03adfdc38d2b0360a2"
    "00bdf4c320d2ffe8e006d0f5a000c4b7f009b1bbc8c93ad0f5f002a000c4b7f0"
    "0cb1bbc92cf00620d2ffc8d0f0a95d20d2ffa90d20d2ffadfac3200c08adfbc3"
    "d00b20cfffa6908efbc34cdec34cccff5b414e53492000000000"
)
HOOK = 0xc344

LOGIN = {
    'replace': {
        3116: ('gosub3594:dr=1:a$="s.login":gosub3050:a$="lo."+"login":gosub3052:goto72',
               'gosub3594:dr=1:a$="s.login":gosub3050:gosub3117:a$="lo."+"login":gosub3052:goto72'),
        # ANSI (nl=2): 80 columns without asking; others are asked as before
        3574: ('&"{lblu}Are You in 80 Columns{cyn}?: ":a=-(nl=1):ona+1gosub96,94:ll%=40+(40*a):l9%=ll%',
               'a=1:ifnl<>2then:&"{lblu}Are You in 80 Columns{cyn}?: ":a=-(nl=1):ona+1gosub96,94'),
        3575: ('poke951,ll%:j$=ak$',
               'll%=40+(40*a):l9%=ll%:poke951,ll%:j$=ak$'),
    },
    'add': {
        # ANSI (nl=2) and C/G (nl=1) callers, not ASCII or a local logon
        # (zz<>0: no carrier, 3590 would log it off); centered for the
        # caller's width (999 in im is a RETURN)
        3117: 'on-(nl=.orzz<>.)goto999:&"{f6}{yel}"+left$("' + ' ' * 39 + '",(ll%-21)/2)+"-=[ Press Any Key ]=-":goto3590',
        # wait for a key, but log off on a hang-up or time-out, as the
        # detection loop (3552) does: a \\g1 wait would not notice either
        3590: '&,22,5:&,4:a=peek(780)and127:if(peek(2033)and128)<>128ortr%<1then3508',
        3591: 'on-(a=.)goto3590:&"{clr}":return',
    },
}


def patch_ml(data):
    """data: "ml 3.0". Returns it patched, or raises ValueError."""
    data = bytearray(data)
    if len(data) < 2 or (data[0] | data[1] << 8) != ML_LOAD:
        raise ValueError('not "ml 3.0" (it loads at $6C00)')
    entry = BANK - ML_LOAD + 2
    free = BANK + (XADDR - 0xc000) - ML_LOAD + 2
    new_entry = bytes([0x4c, HOOK & 0xff, HOOK >> 8])
    here = bytes(data[free:free + len(XCODE)])
    if bytes(data[entry:entry + 3]) == new_entry and here == XCODE:
        return bytes(data)                      # already patched
    if bytes(data[entry:entry + 3]) != ENTRY_OLD:
        raise ValueError('$9C00 holds %s, expected %s (JMP $C03C)'
                         % (bytes(data[entry:entry + 3]).hex(' '), ENTRY_OLD.hex(' ')))
    if len(here) < len(XCODE) or here != bytes(len(XCODE)):
        raise ValueError('$9F44-$9FFF is not free (zeros)')
    data[free:free + len(XCODE)] = XCODE
    data[entry:entry + 3] = new_entry
    return bytes(data)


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
        if num.isdigit():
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


def patch_login(src, dst):
    """Returns a list of problems (empty: written)."""
    lines = detok(src)
    problems = ['line %d is not what this patch expects:\n  found:    %s\n  expected: %s'
                % (n, lines.get(n), old)
                for n, (old, new) in LOGIN['replace'].items() if lines.get(n) not in (old, new)]
    problems += ['line %d is already used: %s' % (n, lines[n])
                 for n, t in LOGIN['add'].items() if n in lines and lines[n] != t]
    if problems:
        return problems
    for n, (old, new) in LOGIN['replace'].items():
        lines[n] = new
    lines.update(LOGIN['add'])
    tok(lines, dst)
    return []


def update():
    here = os.path.dirname(os.path.abspath(__file__))
    build = os.path.join(here, '..', 'build')
    blob = open(os.path.join(build, 'ansix.bin'), 'rb').read()
    hook = None
    for line in open(os.path.join(build, 'ansix.lbl')):
        p = line.split()
        if len(p) == 3 and p[2] == '.hook':
            hook = int(p[1], 16)
    src = open(__file__).read()
    h = blob.hex()
    body = '\n'.join('    "%s"' % h[i:i + 64] for i in range(0, len(h), 64))
    start = src.index('XCODE = bytes.fromhex(')
    end = src.index('\nHOOK = ', start)
    end = src.index('\n', end + 1) + 1
    src = src[:start] + 'XCODE = bytes.fromhex(\n' + body + '\n)\nHOOK = 0x%04x\n' % hook + src[end:]
    open(__file__, 'w').write(src)
    print('updated: %d bytes' % len(blob))


def main():
    if sys.argv[1:] == ['--update']:
        update()
        return
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    src_dir, dst_dir = sys.argv[1], sys.argv[2]
    os.makedirs(dst_dir, exist_ok=True)
    ok = True
    ml = next((n for n in ('ml 3.0', 'ml_3.0', 'ml-3.0')
               if os.path.exists(os.path.join(src_dir, n))), None)
    if ml:
        try:
            out = patch_ml(open(os.path.join(src_dir, ml), 'rb').read())
            open(os.path.join(dst_dir, ml), 'wb').write(out)
            print('ml 3.0: patched -> %s' % os.path.join(dst_dir, ml))
        except ValueError as e:
            ok = False
            print('ml 3.0: not patched: %s' % e)
    else:
        print('ml 3.0: not found in %s, skipped' % src_dir)
    if os.path.exists(os.path.join(src_dir, 'i.lo')):
        problems = patch_login(os.path.join(src_dir, 'i.lo'), os.path.join(dst_dir, 'i.lo'))
        if problems:
            ok = False
            print('i.lo: not patched\n  ' + '\n  '.join(problems))
        else:
            print('i.lo: patched (80 columns, login pause) -> %s' % os.path.join(dst_dir, 'i.lo'))
    else:
        print('i.lo: not found, no login pause')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
