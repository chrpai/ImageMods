# ModemFixes

Fixes for bugs in Image BBS 3.0's modem handling. They apply with any interface: SwiftLink, user port or Ultimate Net.

## What it fixes

| Module | Line | Bug |
| --- | --- | --- |
| `sub.modem` | 60075 | Modem Config shows "DTR" as the hang-up method for anything but `E` in flag 2, but the hang-up used DTR only for `D`. With a blank flag, Image hung up with `+++` and `ATH`, which a caller on a modem emulator or relay sees as text. Now it does what the screen says. |
| `sub.modem` | 60180 | The login (`i.lo` 3114) always calls the answer routine. With auto-answer on, the modem had already answered, so the caller got `ata` as text. `ATA` now goes out only while there's no carrier yet. |
| `i.t` | 3604-3607 | Image Term gave a dial about a second, and took any answer as a connection. It now waits up to 10 seconds, enough for a TCP connect through a relay or modem emulator, and only takes `1` (CONNECT) as a connection. `3` (NO CARRIER) ends the wait. |

## Install

Copy `sub.modem` and `i.t` off the BBS, then:

```
python3 tools/patch_modem.py from-bbs/ patched/
```

The script needs `petcat` (from VICE). It checks each line it changes against stock Image 3.0, and leaves a module alone if a line was changed by another mod, saying which line to merge by hand. Running it twice is fine. Copy the patched files back.

UltimateNet changes other lines of `sub.modem`, so the two can be applied in either order with the same result.

## Test

```
python3 test/test_patch_modem.py
```
