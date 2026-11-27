# Punter for Image BBS on Ultimate Net

A patch for Image BBS 3.0's own Punter module (`++ punter`) that makes it faster and steadier with the [Ultimate Net driver](../UltimateNet).

Image's own `++ punter` works with this driver, but slowly: about 500 cps. `tools/patch_punter.py` makes it faster without touching the protocol itself, which stays Image's code. That includes its batch mode and its Relaxed and Image 1.3 variants.

```
python3 tools/patch_punter.py "++ punter" "++ punter.patched"
```

Copy the result back as `++ punter`. The script checks every byte it changes against the stock module, and writes nothing if anything differs. It adds 404 bytes after the module, at $C968-$CAFB, and makes three changes:

- **Downloads read the whole file into the REU first.** Punter used to read each block from disk as it went. With the HyperSpeed KERNAL, that leaves the rest of the file waiting in the Ultimate's command interface, and the driver can't send until it clears, for up to half a second per block. Now the file goes into the REU before the transfer, from 64 KB up, as the Zmodem module does. The blocks come from there. Without an REU, Punter reads the disk as before. A file bigger than the REU ends the transfer with nothing sent.
- **Polls go through the driver.** Punter used to check the receive ring itself, so the driver didn't know a protocol was waiting, and each handshake code waited for the driver's next tick. Now each poll calls the driver (`control` with A = $FD, then `get`), which reads on demand while a transfer is running. It also sends anything still queued right away, such as a code or short block Punter just sent, instead of on the next tick, since a poll means the protocol is waiting for the answer to it. With another driver, the poll works as before.
- **The rest is untouched.** Punter's waits already use Image's jiffy counter, not CPU loops, so they're right at any CPU speed. When the BBS sends, Punter keeps sending `GOO` for about 15 seconds. A terminal that doesn't start Punter downloads by itself (DIALTONE, for example) has to be set to receive before then.

## Build and test

Needs cc65 (`ca65`, `ld65`), and Python 3 with `py65`. The tests run the additions against the real Ultimate Net driver, so build that too:

```
../UltimateNet/src/build.sh
src/build.sh
python3 test/test_punter.py
```

`tools/patch_punter.py` carries its own copy of the build, so sysops don't need cc65. After a change to `src/punterx.s`, run `src/build.sh` and then `python3 tools/patch_punter.py --update`. The tests check that the script and the build match.

They cover the patch itself: the bytes changed, the additions' place, and refusing a module that isn't stock. They also cover the REU cache for files of many sizes, across a 64 KB bank and the 512 KB boundary, a second file in a batch, no REU, and a file bigger than the REU. Finally, they cover the poll with the Ultimate Net driver (codes read with no driver tick) and with another driver. Image's Punter protocol code itself isn't run.

## Results

On a C64 Ultimate through the relay, with DIALTONE as the caller: uploads about 1,165 cps (500 before), downloads about 700 cps or better. Punter stops for a three-way handshake after every 254-byte block, so most of each block's time is the protocol's own pauses on both ends, not the network. For speed, use Zmodem ([`../Zmodem`](../Zmodem)).
