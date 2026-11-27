#!/usr/bin/env python3
"""Packages one zip per mod into dist/. Run from the repo root after the
build artifacts are downloaded to art/<artifact-name>/ (see ci.yml)."""
import os, zipfile

OUT = 'dist'
ZM = 'art/zmodem/'            # Zmodem build outputs (prg, seq, d81)
NET = 'art/ml.rs232.net/'     # UltimateNet driver build

# Patch-script mods: the README and the tools the README tells you to run.
SCRIPT_MODS = {
    'AnsiScreens':     ['tools/patch_ansi.py'],
    'AutoBoot':        ['tools/patch_autoboot.py'],
    'ModemFixes':      ['tools/patch_modem.py'],
    'NoBells':         ['tools/patch_nobells.py'],
    'Punter':          ['tools/patch_punter.py'],
    'StreamlinedLogin': ['tools/patch_login.py'],
    'UltimateRTC':     ['tools/patch_rtc.py'],
}

def files_for(mod):
    """Returns [(path on disk, name inside the zip)]."""
    f = [(f'{mod}/README.md', 'README.md')]
    if os.path.exists(f'{mod}/LICENSE'):
        f.append((f'{mod}/LICENSE', 'LICENSE'))
    if mod in SCRIPT_MODS:
        f += [(f'{mod}/{p}', p) for p in SCRIPT_MODS[mod]]
    elif mod == 'UltimateNet':
        f += [(NET + 'ml.rs232.net.prg', 'ml.rs232.net.prg'),
              ('UltimateNet/tools/patch_image.py', 'tools/patch_image.py'),
              ('UltimateNet/tools/Get-UltimateNetState.ps1', 'tools/Get-UltimateNetState.ps1')]
    elif mod == 'Zmodem':
        f += [(ZM + 'zmodem.d81', 'zmodem.d81'),
              (ZM + 'zmodem.prg', '++ zmodem.prg'),          # the loader stub
              (ZM + 'zmodem-sw.prg', '++ zmodem.sw.prg'),    # SwiftLink / any other driver
              (ZM + 'zmodem-net.prg', '++ zmodem.net.prg'),  # Ultimate Net
              (ZM + 's.m.protos.seq', 's.m.protos.seq'),
              (ZM + 's.protos.seq', 's.protos.seq'),
              (ZM + 'zmodem-log.prg', 'test-build/++ zmodem-log.prg'),
              ('Zmodem/diag/zmlog5.py', 'test-build/zmlog5.py')]
    return f

os.makedirs(OUT, exist_ok=True)
for mod in list(SCRIPT_MODS) + ['UltimateNet', 'Zmodem']:
    path = f'{OUT}/{mod}.zip'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for src, name in files_for(mod):
            z.write(src, name)       # fails loudly if a file is missing
    print(path)
