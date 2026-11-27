# UltimateNetImageBBS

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
| `tools/patch_image.py` | Adds the new option to your Image BASIC modules |

## How it fits Image

Image's RS232 drivers live at $0800 with a jump table (init, enable, disable, get byte, put byte, control), hook the KERNAL I/O vectors, keep the receive ring indices at $029B/$029C, and report carrier in $D009. This driver does the same, so `ml 3.0`, Punter, Xmodem and ZMODEM work unchanged.

- **Memory:** $0800-$0BFF (Image's driver and buffer pages), $CF00-$CFFF (more code and a 64 byte receive ring) and $1764-$177F (variables). Image 3.0's memory map lists the last two as unused, and none of the stock ML or modules touch them.
- **UCI use:** only from a CIA2 timer NMI, about 60 times a second. That NMI is masked whenever Image disables the driver and while a disk channel is open, so it never collides with the HyperSpeed KERNAL's own UCI traffic (SoftIEC).
- **Link to the relay:** bytes both ways, $FF doubled. From the relay, $FF $01 / $FF $00 is carrier on / off. From the driver, $FF $02 says hello and $FF $00 means DTR dropped (hang up).
- **Relay address:** the modem init string becomes the relay address (`host:port`, port 6400 by default). `sub.modem` puts it into the driver's config block ("UN" at $0812, then port, request flag and host name) each time Image sets up the modem, and only asks the driver to reconnect when it changed. Until the relay is reached, the driver answers every AT command with OK itself, so Image's modem setup goes through.

## Install

1. Build (or take `ml.rs232.net.prg` from a CI run) and copy it to your Image program drive as `ml.rs232.net`.
2. Patch your BASIC modules. Copy `im`, `sub.modem`, `i/IM.modem` and `i.t` off the BBS, then:

   ```
   python3 tools/patch_image.py from-bbs/ patched/
   ```

   The script needs `petcat` (from VICE). It checks each line it changes against the stock Image 3.0 text and refuses to touch a module where a line was changed by another mod, telling you which line to merge by hand. Copy the patched modules back.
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
| `im` | 3096-3097, 3520-3527 | At boot, type 2 loads `ml.rs232.net` if the network interface answers; otherwise it says so and uses the SwiftLink driver on an Ultimate, the user port elsewhere |
| `im` | 3510-3512 | First-time setup offers 2 when the network interface answers |
| `i/IM.modem` | 4074, 4196-4197, 4450-4454 | Flag 11 shows and offers Ultimate Net |
| `i/IM.modem` | 4220-4222 | The init string is labeled "Relay (host:port)" for type 2 |
| `sub.modem` | 60035, 60041-60044 | For type 2, the init string goes into the driver as the relay address instead of to the modem |
| `i.t` | 3604-3607 | Image Term waits up to 10 seconds for a dial, and only takes `1` (CONNECT) as a connection |

## Build and test

Needs cc65 (`ca65`, `ld65`), and for the tests Python 3 with `py65`.

```
src/build.sh
python3 test/test_netdrv.py
```

The tests cover installing the hooks, the offline OK answers, connecting to the relay (and retrying), data and escapes, the receive ring under a long stream, sending with $FF doubled, DTR drop, losing and regaining the link, a new relay address, disable and enable around a running UCI read, a reply left open by another program, and the KERNAL hooks for device 2 and disk channels.

VICE can't emulate the UCI network target, so the end-to-end test is on a C64 Ultimate.

## Known limits

- The receive ring is 64 bytes (Image's own is 128). Reads happen up to 60 times a second, so incoming data tops out around 3.7 KB/s.
- Relay host names can be up to 29 characters.
- A disk channel that stays open (CHKIN without CLRCHN) holds off network reads until it's closed.

## License

MIT
