# AnsiScreens

ANSI art for ANSI callers, byte for byte. Image BBS 3.0 normally sends every screen through its translation and MCI handling, which mangles real ANSI art: the escape sequences, and the CP437 block and line characters above $80. With this mod, a screen file that starts with ESC goes to an ANSI caller exactly as it is on disk. Nothing in Image's modules changes, so any screen read from a file anywhere in Image can be ANSI art.

## How it works

Every screen Image shows from a file goes through one ML function, `&,3`: it reads the open file a line at a time and prints it with MCI handling and translation. The mod hooks the start of that function:

- **Caller in ANSI mode (Image flag 18), and the file's first byte is ESC:** the whole file goes to the RS232 driver untouched. The sysop's console shows one line instead, for example `[ANSI s.login 2 80]`.
- **Anything else** is Image's own display, unchanged. That covers C/G and ASCII callers, ANSI callers with screens that start with anything but ESC (screens with MCI codes, for example), and the slow display (`&,3,2,n`). To check the first byte, the hook has to read it, so it hands that byte to Image's first read and gets out of the way.

Image already picks the screen version for the caller's mode, such as `s.login 2` for ANSI and `s.login 2 80` for 80 columns, so no renaming is needed. ANSI art files start with ESC by nature. To send a hand-made ANSI screen that starts with plain text raw, start it with a harmless `ESC[0m`.

It works with any RS232 driver. With the Ultimate Net driver and the HyperSpeed KERNAL, the art reaches the caller once the file has been read: the driver can't send while the KERNAL streams a file, so the art waits in its REU queue. That queue holds about 32 KB, so a bigger screen would be cut short. ANSI art is normally far smaller.

**80 columns for ANSI (optional, in `i.lo`):** a caller detected as ANSI is set to 80 columns without the "Are You in 80 Columns?" question, so they get the `... 2 80` screens. C/G callers are still asked.

**Login pause (optional):** after the login screen (`s.login`), ANSI and C/G callers get a yellow "-=[ Press Any Key ]=-", centered for their screen width, so the art isn't scrolled away by what follows. The screen is cleared when they press a key; if they hang up (or time out) there instead, they're logged off as usual. ASCII callers and the local console logon go through as before. Leave `i.lo` out when patching if you don't want it.

## Install

Copy `ml 3.0` (and `i.lo` for 80 columns and the login pause) off the BBS, then:

```
python3 tools/patch_ansi.py from-bbs/ patched/
```

The script needs `petcat` (from VICE) for `i.lo`. It checks everything it changes against stock Image 3.0 and leaves a file alone if anything differs. Running it twice is fine. Copy the patched files back and reboot.

It works alongside the other mods here: NoBells also patches `ml 3.0` (at $A426), and StreamlinedLogin also patches `i.lo` (line 3107). Neither touches what this mod changes.

## What it changes

| File | Where | Change |
| --- | --- | --- |
| `ml 3.0` | $9C00 | The entry jump of the bank that holds `&,3` (Image keeps it under the KERNAL at $FC00 and swaps it into $C000 to run; `ml 3.0` has it at $9C00-$9FFF) now goes to the hook |
| `ml 3.0` | $9F44-$9FFB | The hook, 184 bytes (`src/ansix.s`), at $C344 when the bank is in. These are zeros after the bank's last table. Only ML function 21 can read past that table, nothing calls it, and with the zeros it would write to $0000. |
| `i.lo` | 3116, 3117 (new), 3574, 3575, 3590-3591 (new) | Optional: 80 columns for ANSI callers, and the login pause |

## Build and test

Needs cc65 and Python 3 with `py65`, plus `petcat` (VICE) for the `i.lo` tests.

```
src/build.sh
python3 test/test_ansi.py
```

The test runs the hook in a 6502 emulator against stand-ins for Image's display, the KERNAL and the driver. It covers ANSI art sent byte for byte (ESC, CP437, $00 and $FF included), the placeholder, a one-byte file, and a file name without a drive. It also checks that a screen without ESC reaches Image's display with its first byte back in place, and that other callers and the slow display are left alone. Finally, it tests the patch tool on stand-ins.

`tools/patch_ansi.py` carries its own copy of the build. After a change to `src/ansix.s`, run `src/build.sh`, then `python3 tools/patch_ansi.py --update`.
