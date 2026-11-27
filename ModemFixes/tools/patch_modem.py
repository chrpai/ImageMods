#!/usr/bin/env python3
"""ModemFixes: fixes for bugs in Image BBS 3.0's modem handling, with any
interface (SwiftLink, user port, Ultimate Net).

    python3 tools/patch_modem.py IN_DIR OUT_DIR

IN_DIR holds the PRG files as they are on the BBS: sub.modem and i.t.
OUT_DIR gets patched copies under the same names; modules not found are
skipped. Needs petcat (VICE).

- sub.modem 60075: hang-up does what Modem Config shows. The config
  screen shows "DTR" for anything but "E" in flag 2, but the hang-up used
  DTR only for "D", so a blank flag sent the caller "+++" and "ATH".
- sub.modem 60180: the login (i.lo 3114) always calls the answer routine,
  so with auto-answer on, the caller got "ata" as text. ATA now goes out
  only while there's no carrier yet.
- i.t 3604-3607: Image Term waits up to 10 seconds for a dial (was about
  1), and only takes "1" (CONNECT) as a connection; any other answer used
  to count too, and "3" (NO CARRIER) now ends the wait.

Each change names the line it replaces and what that line must say now.
If a line was changed by other mods, the module is left alone and the
script says which line to merge by hand. Already patched lines are fine.
Other mods change other lines of sub.modem (UltimateNet), so the order
doesn't matter.
"""
import os, subprocess, sys, tempfile

PATCHES = {
    'sub.modem': {
        'replace': {
            # stock: Modem Config shows "DTR" for anything but "E" in flag 2,
            # but this used DTR only for "D", so a blank flag hung up with
            # +++ and ATH. Now it does what the screen says.
            60075: ('ifmid$(mt$,2,1)="D"then60295',
                    'ifmid$(mt$,2,1)<>"E"then60295'),
            # stock bug, any interface: the login (i.lo 3114) always calls this
            # to answer, so with auto-answer the caller got "ata" as text. Only
            # send ATA while there is no carrier yet ($07F1 bit 7 = carrier).
            60180: ('onntgoto999:print#131,"ata":return',
                    'onntgoto999:on-(peek(2033)>127)goto999:print#131,"ata":return'),
        },
        'add': {},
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
