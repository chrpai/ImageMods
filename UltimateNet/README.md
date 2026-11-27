# Ultimate Net driver

Ultimate Net for Image BBS: an RS232 driver for Image BBS 3.0 that talks TCP through the network interface of a C64 Ultimate (or Ultimate 64 / Ultimate-II+), using the Ultimate Command Interface (UCI), instead of the emulated SwiftLink and its modem emulation.

The UCI can't accept incoming connections, so the driver dials out to a [telnet relay](https://github.com/chrpai/relay) and the relay plays the modem: it answers Image's AT commands, gives Image callers (carrier, then `CONNECT`), and dials out for `ATD` (Image Term, network mail). Telnet callers are handled by the relay, so Image only ever sees plain bytes.

It adds a third RS232 interface type to Image, **2 = Ultimate Net**, which is only offered when the Ultimate's network interface answers.

## What's here

| Path | What it is |
| --- | --- |
| `src/netdrv.s` | The driver (ca65) |
| `src/loader.s` | `ml.rs232.net`: loads at $C000 at boot, copies the driver into place and starts it |
| `src/build.sh` | Builds `build/ml.rs232.net.prg` |
| `test/test_netdrv.py` | Runs the driver in a 6502 emulator (py65) against a fake UCI |
| `tools/patch_image.py` | Adds the new option (and the login and bell changes below) to your Image BASIC modules |
| `tools/patch_ml.py` | Optional: silences the bells Image's prompts ring (`\b` codes) in `ml 3.0` |
| `tools/Get-UltimateNetState.ps1` | Reads the driver's state from a running C64 Ultimate over its REST API, for debugging |

## How it fits Image

Image's RS232 drivers live at $0800 with a jump table (init, enable, disable, get byte, put byte, control), hook the KERNAL I/O vectors, keep the receive ring indices at $029B/$029C, and report carrier in $D009. This driver does the same, so `ml 3.0`, Punter, Xmodem and ZMODEM work unchanged.

- **Memory:** $0800-$0BFF (Image's driver and buffer pages), $CF00-$CFFF (more code) and $1764-$177F (variables), which Image 3.0 doesn't use, plus $9C00-$9FFF: more code, a 256-byte receive ring at $9D00 and a 255-byte send buffer at $9E00. The patched `im` ends BASIC at $9C00 instead of $A000 to make room, which costs BASIC 1 KB. The loader checks for that and installs nothing if BASIC still reaches $A000, so an unpatched `im` gives you a BBS without a modem rather than a crash.
- **Not the RAM under the ROMs.** Image keeps parts of its ML in the RAM under the KERNAL and the I/O area and swaps them in and out ($CB00), so all of $D000-$FFFF is taken.
- **REU (optional):** with an REU, the driver queues output the Ultimate can't take yet in $8000-$FFFF of REU bank 0, up to 128 blocks of 255 bytes. The Zmodem module uses REU address 0 and 64 KB up, so they don't collide. The driver keeps the REU registers as it found them, in case the module was setting them up when the NMI came.
- **UCI use:** from a CIA2 timer NMI, about 60 times a second, and from the main program, with the NMI masked, when the send buffer fills. Writes carry up to 255 bytes and reads up to 255. A write runs on in the Ultimate while the buffer fills again: the driver collects its status just before its next command, or on the next tick, so the C64 doesn't sit idle waiting for each one. Every KERNAL disk call goes through the driver's hooks, which finish any command of the driver's first. The NMI is masked whenever Image disables the driver and while a disk channel is the current input or output.
- **The HyperSpeed KERNAL's file data is left alone.** After a CHKIN on a disk file, the KERNAL leaves the file's data waiting in the UCI and reads it byte by byte with CHRIN, across CLRCHN and the next CHKIN, until the file is done or the KERNAL's next disk command. While anything that isn't the driver's own is waiting there, or the KERNAL is building a command ($029E bit 7), the driver sends and reads nothing. Output waits in the send buffer and then the REU queue. That's what happens while Image shows a menu, and the caller gets it once the file is closed. Earlier versions took that data out of the way, which ended the file early, so callers never saw menus. Data still waiting half a second after the last disk CHKIN counts as left over, and the NMI ends it, so a file Image stopped reading can't hold the network up for good. (3 ticks was tried and broke Zmodem downloads.)
- **Link to the relay:** bytes both ways, $FF doubled. From the relay, $FF $01 / $FF $00 is carrier on / off. From the driver, $FF $02 says hello and $FF $00 means DTR dropped (hang up).
- **Relay address:** the modem init string becomes the relay address (`host:port`, port 6400 by default). `sub.modem` puts it into the driver's config block ("UN" at $0812, then port, request flag and host name) each time Image sets up the modem, and only asks the driver to reconnect when it changed. Until the relay is reached, the driver answers every AT command with OK itself, so Image's modem setup goes through.

## Install

1. Build (or take `ml.rs232.net.prg` from a CI run) and copy it to your Image program drive as `ml.rs232.net`.
2. Patch your BASIC modules. Copy `im`, `sub.modem`, `i/IM.modem`, `i.t`, `i/lo.login`, `i/lo.new` and `i.lo` off the BBS (on the Ultimate's file system, `i/` names are stored as `I{2F}...`), then:

   ```
   python3 tools/patch_image.py from-bbs/ patched/
   ```

   The script needs `petcat` (from VICE). It checks each line it changes against the stock Image 3.0 text and refuses to touch a module where a line was changed by another mod, telling you which line to merge by hand. Modules it doesn't find are skipped. Copy the patched modules back. **`im` must be patched before you install this driver:** the driver needs the room line 3002 makes, and its loader installs nothing without it.

   Optionally, `python3 tools/patch_ml.py "ml 3.0" "ml 3.0.patched"` silences the bells that Image's prompts ring for callers.
3. In Image's modem config (`i/IM.modem`):
   - **Flag 11:** choose `2: Ultimate Net` (only listed when the Ultimate answers).
   - **Init string:** shown as "Relay (host:port)"; enter your relay, e.g. `192.168.1.20:6400`.
   - **Hang-up method:** DTR (`D`). The relay doesn't do the `+++` escape.
   - **Auto-answer:** on (`S0=1`).
4. Turn off the Ultimate's own modem emulation (ACIA); Image doesn't use it any more.
5. Run the relay with `TelnetDetectMilliseconds` at 300 so telnet callers are handled.
6. Reboot the BBS.

### What the patches change

| Module | Lines | Change |
| --- | --- | --- |
| `im` | 3002 | BASIC ends at $9C00 instead of $A000 (room for the driver at $9C00-$9FFF) |
| `im` | 3096-3097, 3520-3527 | At boot, type 2 loads `ml.rs232.net` if the network interface answers; otherwise it says so and uses the SwiftLink driver on an Ultimate, the user port elsewhere |
| `im` | 3510-3512 | First-time setup offers 2 when the network interface answers |
| `i/IM.modem` | 4074, 4196-4197, 4450-4454 | Flag 11 shows and offers Ultimate Net |
| `i/IM.modem` | 4220-4222 | The init string is labeled "Relay (host:port)" for type 2 |
| `sub.modem` | 60035, 60041-60044 | For type 2, the init string goes into the driver as the relay address instead of to the modem |
| `i.t` | 3604-3607 | Image Term waits up to 10 seconds for a dial, and only takes `1` (CONNECT) as a connection |
| `sub.modem` | 60075 | Hang-up does what Modem Config shows: DTR for anything but `E` in flag 2 (stock used DTR only for `D`, so a blank flag sent `+++` and `ATH` to the caller) |
| `sub.modem` | 60180 | Stock bug, any interface: `ATA` is sent only while there's no carrier yet, so callers no longer see "ata" as text |
| `sub.modem` | 60305 | No bare `AT` when the baud rate is set without carrier (nothing to wake on Ultimate Net) |
| `im` | 3150, 4064 | No bell in the connect banner or the new mail notice |
| `i/lo.login` | 4052, 4105, 4111-4118, 4150, 4170-4174, 4194 | Streamlined login: no "Press RETURN" step or "Login:" prompt; the options (`!`, `*`, `M`, `X`, and `I` at the console) are listed once and typed at the handle prompt; three failed logins log the caller off; a login that matches no account skips the security check (its long pause and bell) |
| `i/lo.new` | 4062 | No bell at "Press RETURN To Continue" |
| `i.lo` | 3107 | Console login (F7) goes straight to the login; `I` there is instant login |

## Punter

Image's own `++ punter` works with this driver, at about 500 cps. [`../Punter`](../Punter) has a patch for it that reads downloads into the REU first and polls through the driver. Through `control` with A = $FD, it tells the driver a transfer is waiting, so the driver reads on demand and sends queued output on each poll.

## Build and test

Needs cc65 (`ca65`, `ld65`), and for the tests Python 3 with `py65`.

```
src/build.sh
python3 test/test_netdrv.py
```

The tests cover installing the hooks, the offline OK answers, connecting to the relay (and retrying), data and escapes, the receive ring under a long stream, sending with $FF doubled, DTR drop, losing and regaining the link, a new relay address, disable and enable around a running UCI read, the KERNAL's file data left alone while a menu is shown (with and without an REU), left-over data ended after half a second, the REU registers kept across the driver's own transfers, the loader refusing an unpatched `im`, and the KERNAL hooks for device 2 and disk channels.

VICE can't emulate the UCI network target, so the end-to-end test is on a C64 Ultimate.

## Known limits

- Reads happen on the timer, up to 60 times a second, at most 255 bytes each. While a stream is coming in (a read brought 32 bytes or more in the last half second, as during an upload), `get` also reads at once whenever the ring is empty, so a transfer runs as fast as the Ultimate answers. Otherwise it stays on the timer. Image looks for a key after every character it prints, so if typed keys counted as a stream, every character would wait for a read and menus would crawl.
- Without an REU, at most 255 bytes of output can wait while a file is open; a longer menu loses the rest for the caller.
- Relay host names can be up to 29 characters.
- A disk channel that stays open (CHKIN without CLRCHN) holds off network reads until it's closed.

## License

MIT
