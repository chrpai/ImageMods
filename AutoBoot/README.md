# AutoBoot

The C64 Ultimate boots straight into Image BBS: at power-on or reset, a 10-second countdown, then Image loads and runs by itself.

```
IMAGE BBS AUTOSTART

PRESS RETURN TO BOOT NOW
PRESS ANY OTHER KEY FOR BASIC

STARTING IN 10
```

- **RETURN** boots Image at once.
- **Any other key** goes to BASIC, with the usual banner.
- **When the countdown runs out,** Image boots: `IMAGE 3.0` is loaded from device 8 and run, as `LOAD"IMAGE 3.0",8,1` and `RUN` would.

The countdown uses the jiffy clock and knows PAL from NTSC, so it lasts 10 seconds at any CPU speed.

## The KERNAL

This patches the HyperSpeed KERNAL `u64hskernal931v4.bin`. That's a modified HyperSpeed KERNAL, with SoftIEC through the Ultimate's command interface, whose origin isn't documented. It isn't included here: bring your own copy. The script only patches that exact file, checked by its SHA-256:

```
STOCK  u64hskernal931v4.bin  (SHA-256 in tools/patch_autoboot.py)
```

The patch makes two changes:

| Where | Change |
| --- | --- |
| $FB18-$FC56 | The autoboot code, 319 bytes. In this KERNAL that space is unused filler (`$33`); the tape routines that were there in the stock KERNAL had already been removed. |
| $FCFF | The end of the reset routine: `JMP ($A000)` (BASIC cold start) becomes `JMP $FB18`. |

Nothing else changes. The KERNAL's own SoftIEC and UCI code is untouched.

## Install

```
python3 tools/patch_autoboot.py u64hskernal931v4.bin u64hskernal931v4_autoboot.bin
```

On the C64 Ultimate, select the result as the KERNAL ROM. A full power cycle tests it; a reset does too.

## How it works

`src/autoboot.s` has the code. After BASIC's usual init (vectors, RAM), it prints the message and counts down, one second at a time on the jiffy clock. To boot, it copies a small loader to $02A7-$0303 and jumps there. The loader sets the screen black, loads `IMAGE 3.0` with secondary address 1, relinks the program, clears $02A7 (Image reads that byte as its typed-ahead key buffer, and the loader's own code there would feed it garbage keys that cut screens short), does a `CLR` and starts BASIC's interpreter on it, just as `RUN` does. The loader ends on the IERROR and IMAIN vectors ($0300-$0303), and the first thing it does is set IMAIN back to BASIC's main loop.

## Build and test

Needs cc65, and Python 3.

```
src/build.sh
python3 test/test_autoboot.py
KERNAL=u64hskernal931v4.bin python3 test/test_autoboot.py   # with the real KERNAL too
```

`tools/patch_autoboot.py` carries its own copy of the build, so it runs without cc65. After a change to `src/autoboot.s`, run `src/build.sh`, then `python3 tools/patch_autoboot.py --update`. With the real KERNAL, the test also checks the result against the known patched file. The tool also takes the earlier build (`u64hskernal931v4_imageboot_v3_countdown10.bin`, which left $02A7 set) and gives the same result.
