#!/usr/bin/env python3
"""NoBells: Image BBS 3.0 without the bells it rings on callers.

    python3 tools/patch_nobells.py IN_DIR OUT_DIR

IN_DIR holds the files as they are on the BBS: "ml 3.0", im and i/lo.new
(an "i/" name also as "i_..." or "i-..."). OUT_DIR gets patched copies
under the same names; files not found are skipped. Needs petcat (VICE)
for the BASIC modules.

  ml 3.0      the \\b text code (\\b1, \\b3 ...) rings the caller's bell, and
              Image's prompts are full of them. Its handler is LDA #$07 :
              JMP $A6C7; an RTS in its place makes every \\b silent.
  im 3150     the connect banner (during terminal detection)
  im 4064     the new mail notice
  i/lo.new    4062: "Press RETURN To Continue"

Each change names what must be there now. If a file was changed there by
another mod (or is another version), it is left alone and the script says
what to merge by hand. Running it on files already patched is fine. Other
mods that change different lines of the same files (UltimateNet,
UltimateRTC) don't matter.
"""
import os, subprocess, sys, tempfile

ML = [
    # (what, address, stock bytes, new bytes)
    ('\\b codes', 0xa426, bytes([0xa9, 0x07, 0x4c, 0xc7, 0xa6]), bytes([0x60])),
]

BASIC = {
    'im': {
        3150: ('x=48:gosub1:&,2,2:c1$="{clr}{f6}{CTRL-G}"+a$+"{f6}{f6}":x=49:gosub1:&,2,2:c2$="{f6}{f6}"+a$+"{f6}{f6}"',
               'x=48:gosub1:&,2,2:c1$="{clr}{f6}"+a$+"{f6}{f6}":x=49:gosub1:&,2,2:c2$="{f6}{f6}"+a$+"{f6}{f6}"'),
        4064: ('&"\\h9\\h9\\h7ed!{f6}{f6}{wht}{CTRL-G}You Have New E-Mail Waiting:{f6}{f6}{grn}Read Now? ":gosub96',
               '&"\\h9\\h9\\h7ed!{f6}{f6}{wht}You Have New E-Mail Waiting:{f6}{f6}{grn}Read Now? ":gosub96'),
    },
    'i/lo.new': {
        4062: ('&"{f6}Press RETURN To Continue.{f6}{f6}: {CTRL-G}\\i1"',
               '&"{f6}Press RETURN To Continue.{f6}{f6}: \\i1"'),
    },
}


def names(module):
    return [module.replace('/', '_'), module.replace('/', '-')]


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


def patch_basic(spec, src, dst):
    """Returns a list of problems (empty: written)."""
    lines = detok(src)
    problems = ['line %d is not what this patch expects:\n  found:    %s\n  expected: %s'
                % (n, lines.get(n), old)
                for n, (old, new) in spec.items() if lines.get(n) not in (old, new)]
    if problems:
        return problems
    for n, (old, new) in spec.items():
        lines[n] = new
    tok(lines, dst)
    return []


def patch_ml(src, dst):
    """Returns a list of problems (empty: written)."""
    data = bytearray(open(src, 'rb').read())
    load = data[0] | data[1] << 8
    problems = []
    for what, addr, old, new in ML:
        off = addr - load + 2
        here = bytes(data[off:off + len(old)])
        if here == old:
            data[off:off + len(new)] = new
        elif here[:len(new)] != new:
            problems.append('%s: $%04X holds %s, expected %s'
                            % (what, addr, here.hex(' '), old.hex(' ')))
    if problems:
        return problems
    open(dst, 'wb').write(data)
    return []


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    src_dir, dst_dir = sys.argv[1], sys.argv[2]
    os.makedirs(dst_dir, exist_ok=True)
    ok = True
    jobs = [('ml 3.0', ['ml 3.0', 'ml_3.0', 'ml-3.0'], patch_ml)]
    jobs += [(m, names(m), lambda s, d, spec=spec: patch_basic(spec, s, d))
             for m, spec in BASIC.items()]
    for module, candidates, fn in jobs:
        name = next((n for n in candidates if os.path.exists(os.path.join(src_dir, n))), None)
        if not name:
            print('%s: not found in %s, skipped' % (module, src_dir))
            continue
        problems = fn(os.path.join(src_dir, name), os.path.join(dst_dir, name))
        if problems:
            ok = False
            print('%s: not patched\n  %s' % (module, '\n  '.join(problems)))
        else:
            print('%s: patched -> %s' % (module, os.path.join(dst_dir, name)))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
