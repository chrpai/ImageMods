#!/usr/bin/env python3
"""UltimateRTC: Image BBS 3.0 sets its clock from the C64 Ultimate's
real-time clock.

    python3 tools/patch_rtc.py IN_IM OUT_IM

IN_IM is "im" as it is on the BBS. Needs petcat (VICE).

With the clock type set to CMD (e.data record 37: 8), Image's line 3348
reads the time from a CMD device with "T-RA". After this patch it first
asks the C64 Ultimate through its command interface (UCI, DOS target,
command $26: get time), and turns the answer into the same text a CMD
device gives, so Image's own lines 3350-3356 read it unchanged. Only if
the Ultimate doesn't answer does it go to the CMD device as before.

The RS232 driver is paused around the read ($0806 disable, $0803 enable):
the Ultimate Net driver uses the same UCI from its timer interrupt. Every
Image RS232 driver has those two entries, so this is safe with any.

Line 3348 must be the stock text, and lines 3368-3394 must be free (or
already this patch). Otherwise nothing is written and the script says
which line to merge by hand. Lines changed by other mods (such as
UltimateNet's patch_image.py) don't matter: the two patch different lines.
"""
import os, subprocess, sys, tempfile

REPLACE = {
    3348: ('z3$="Setting Clock by CMD{$a0}Device...":gosub3404:close15:open15,y%,15:print#15,"t-ra":&,2,15',
           'z3$="Setting Clock by CMD{$a0}Device...":gosub3404:sys2054:gosub3368:sys2051:ifa$=""thenclose15:open15,y%,15:print#15,"t-ra":&,2,15'),
}

# the read: command, reply, status. No answer in 20000 polls: abort the
# command and return with a$="" (3348 then asks the CMD device).
ADD = {
    3368: 'wu=57116:a$="":pokewu,8:pokewu,2:pokewu+1,1:pokewu+1,38:pokewu+1,1:pokewu,1:wk=0',
    3370: 'wk=wk+1:ifwk>20000thenpokewu,4:return',
    3372: 'if(peek(wu)and32)=0then3370',
    3374: 'wq$=""',
    3375: 'ifpeek(wu)<128then3380',
    3376: 'wq$=wq$+chr$(peek(wu+2)):goto3375',
    3380: 'if(peek(wu)and64)thenwk=peek(wu+3):goto3380',
    3382: 'pokewu,2:iflen(wq$)<23thenreturn',
    # "YYYY/MM/DD HH:MM:SS" with the weekday first -> "WED. MM/DD/YY HH:MM:SS PM"
    3384: 'wd$="":forwk=1to3:wc=asc(mid$(wq$,wk)):ifwc>96thenwc=wc-32',
    3386: 'wd$=wd$+chr$(wc):next',
    3388: 'wh=val(mid$(wq$,16,2)):wa$="a":ifwh>11thenwa$="p":wh=wh-12',
    3390: 'ifwh=0thenwh=12',
    3392: 'a$=wd$+". "+mid$(wq$,10,2)+"/"+mid$(wq$,13,2)+"/"+mid$(wq$,7,2)+" "',
    3394: 'a$=a$+right$("0"+mid$(str$(wh),2),2)+mid$(wq$,18,6)+" "+wa$+"m":return',
}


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


def patch(src, dst):
    """Returns a list of problems (empty: patched and written)."""
    lines = detok(src)
    problems = []
    for n, (old, new) in REPLACE.items():
        if lines.get(n) not in (old, new):
            problems.append('line %d is not what this patch expects:\n  found:    %s\n  expected: %s'
                            % (n, lines.get(n), old))
    for n, text in ADD.items():
        if n in lines and lines[n] != text:
            problems.append('line %d is already used: %s' % (n, lines[n]))
    if problems:
        return problems
    for n, (old, new) in REPLACE.items():
        lines[n] = new
    lines.update(ADD)
    tok(lines, dst)
    return []


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    problems = patch(sys.argv[1], sys.argv[2])
    if problems:
        print('%s: not patched, nothing written\n  %s' % (sys.argv[1], '\n  '.join(problems)))
        sys.exit(1)
    print('%s: patched -> %s' % (sys.argv[1], sys.argv[2]))


if __name__ == '__main__':
    main()
