# ++ ZMODEM for Image BBS v3.0

A native 6502 Zmodem module that plugs into Image BBS the same way `++ XMODEM` and `++ PUNTER` do. It handles uploads and downloads, both single files and batches.

Tested on a C64 Ultimate running Image BBS 3.0, with the emulated SwiftLink at 38400 baud and callers on SyncTERM over telnet. Every file in those tests came through byte-identical:

| Transfer | Speed |
|---|---|
| Upload (single or batch) | about 2550 cps |
| Download (single or batch) | about 2300 to 2500 cps |

## Files

| File | What it is |
|---|---|
| `src/build.sh` | Builds `src/zmodem-sw.prg`, **the release module** (upload and download, fills $C000-$CAFE), `src/zmodem-net.prg`, the same for Ultimate Net (see below), `src/zmodem.prg`, the loader stub that picks one of those two (see below), and `src/zmodem-log.prg`, an upload-only test build. After every call, the test build writes a log to `ZMLOG` (SEQ, device 8, drive 0). The GitHub Action builds and tests all of them on every push. Every push to `main` that passes also publishes the mods as zips in a new GitHub release (see the root README). |
| `s.m.protos.seq` | The stock Image 3.0 `s.m.protos` with the Zmodem line added (raw SEQ data). Also included in each release. |
| `s.protos.seq` | The protocol help text callers can read online: Image's stock text plus a Zmodem paragraph (raw SEQ data). |
| `src/` | ca65 source (`zmodem.s`), linker configs (`zmf.cfg` for the full build, `zm.cfg` for the test build), and `build.sh`. Needs cc65. |
| `test/` | Test harness. It runs the module in a 6502 emulator (py65) against real `sz`/`rz` from lrzsz. |
| `tools/mkd81.py` | Builds the release disk image `zmodem.d81` with the exact C64 file names. The GitHub Action runs it. |
| `diag/` | `zmlog5.py` decodes the test build's log. `muterz.py` wraps `rz` so it goes quiet after ZEOF, the way SyncTERM does when a file's size doesn't match. |

## Install

1. Download `Zmodem.zip` from the latest GitHub release. `zmodem.d81` in it holds `++ ZMODEM` (the loader), `++ ZMODEM.SW`, `++ ZMODEM.NET`, `S.M.PROTOS` and `S.PROTOS` under their exact C64 names, so you can copy them straight to the BBS drives. The zip also has the same files for a PC, as `++ zmodem.prg`, `++ zmodem.sw.prg`, `++ zmodem.net.prg`, `s.m.protos.seq` and `s.protos.seq`; drop the `.prg` and `.seq` when you put them on the C64, or copy them in with a tool that lets you name the file type. Copy all three `++ ZMODEM` files to the drive the BBS loads `++ XMODEM` from (`dr=5`). The one you pick in `s.m.protos` is `++ zmodem`; the other two are loaded by it, the Ultimate Net one when the Ultimate Net driver is running and the SwiftLink one otherwise. That means a board can be switched from SwiftLink to Ultimate Net, or back, without changing anything here.
2. Replace `s.m.protos` on the drive the BBS reads it from (`dr=1`, see `sub.protos` line 60035) with the one in this folder. It's the stock file with one line added at the end:

   ```
   zmodem10 Zmodem
   ```

   That's how it looks on the C64. The stored bytes are `ZMODEM10 ` + $DA + `MODEM`, ending with CR.

   Each line of `s.m.protos` is laid out like this:
   * Columns 1-6 hold the module name. The BBS loads `++ ` + name.
   * Column 7 is the option digit, passed to the module as `&,16,4,f`.
   * Column 8 is the batch digit. 0 allows batch transfers. 1 makes the BBS say "batch not supported".
   * Column 9 is a space, and the display name starts at column 10.
   * Lines end with CR ($0D). The BBS reads to the end of the file, up to 20 lines.

   **Telnet mode is on by default.** It's for callers who reach the BBS over telnet through a modem emulator that passes telnet bytes straight through, such as the C64 Ultimate's SwiftLink. Telnet clients send a data byte $FF as $FF $FF. In telnet mode, the module turns $FF $FF back into $FF, drops other telnet commands, and doubles each $FF it sends. Option digit 0 or 1 keeps telnet mode on. Option digit 2 (`zmodem20`) turns it off, for a real modem.
3. Optionally replace `s.protos` (the protocol help text for callers) with the one in this folder, which adds a Zmodem paragraph.
4. Image keeps a ++ module in memory until a differently named one loads. To load a new build without rebooting, pick another protocol such as Punter, then pick Zmodem again.

## How it plugs in

* BASIC loads `"++ "+name` to $C000 and calls it with `&,16,n`. The ML passes `n` in X straight to $C000.
* The functions match `++ XMODEM`:

  | Call | What it does |
  |---|---|
  | `&,16` | Sends the file open on logical file 2. |
  | `&,16,1` | Receives into logical file 2. |
  | `&,16,2` | Batch-send header. The name is in `an$`, and `an$=""` ends the batch. |
  | `&,16,3` | Batch-receive header. Returns the name in `an$` with `,s` or `,p` added, or `""` when the batch is done. |
  | `&,16,4,f` | Sets the option byte. |

* Results come back in the same variables:
  * `a%` holds the size in Commodore blocks: bytes divided by 254, rounded up. Image stores it as the file's block count in the listing.
  * `b%` holds the number of bad or retried blocks.
  * `rc` holds the byte count. BASIC turns it into `b`, and `b=0` means the transfer failed.
* Modem output goes to file 131. Input reads the SwiftLink driver directly ($0803 to re-enable receive, then $0809 to read a byte), which is what `&,4` does without its dispatcher overhead.
* The C= key or a carrier drop aborts a transfer. The clock and the Good/Bad/Bytes counters on screen rows 14-15 update while it runs.
* **Turbo:** Image keeps the C64 Ultimate's CPU at 1 MHz while the screen is on, by writing $D030. The module sets $D030 to 1 (turbo) during a transfer and restores Image's value from $03C6 afterwards. On a stock C64 that write does nothing.

## Uploads (caller sends)

* **With the SwiftLink driver** (recognised by the JMPs at $0828/$082B and its command byte), the module tells the sender it has a 16K buffer and can overlap I/O. SyncTERM then streams continuously and only stops to wait every 16K.
  * Before each disk write, the module turns RTS off and waits until the line goes quiet.
  * It then writes through the Kernal CHKOUT/CLRCHN that the driver saved, not the driver's hooks, which would turn receive off. Afterwards it puts RTS back.
  * If the driver's 128-byte ring is about to overflow while it waits, it writes anyway and asks the sender to resend from the right position (ZRPOS).
  * A buffer that small is why the module advertises 16K and not unlimited. With no limit, SyncTERM queued tens of KB between itself and the C64, and the end of the file arrived too late.
* **With any other driver**, it advertises 512 bytes with no overlap, so the sender waits after each subpacket. It keeps the first 512 bytes of each 1K subpacket and asks for the rest again. That's slow but safe.
* If a subpacket's CRC fails after part of it was already written to disk, the upload is aborted, because those bytes can't be taken back.
* **Filenames in batch uploads:** names are cut to 16 characters, and `,` ends a name. Names ending in `.prg` are saved as PRG and everything else as SEQ. For single uploads, Image asks the caller which type to use.

## Downloads (caller receives)

* The module sends 512-byte subpackets. Each one ends with ZCRCW and waits for the receiver's ZACK. On the C64 Ultimate, the disk reads at about 68 KB/s, so the line and that ACK round trip set the speed, not the disk.
* **Exact file size.** SyncTERM needs the real size in the file header (ZFILE). Without it, SyncTERM:
  * reports "Incomplete download";
  * stops a batch after the first file;
  * skips a file you already have a copy of.

  So before each file, the module reads it through once to count the bytes. It then closes logical file 2 and opens it again under the same name Image used.
  * The name is rebuilt by letting BASIC evaluate `MID$(STR$(dr%(bn+6)),2)+":"+an$`. That's Image's own formula for the drive prefix (IM line 2) plus the file name.
  * `dr$` can't be used directly, because Image resets it to the system drive when it loads `sub.display` just before the transfer.
  * The device comes from the Kernal's open-file table.
* **Delay on slow drives.** Counting takes as long as reading the whole file, so the caller sees a pause before each download. The count runs before the module contacts the terminal, so the first file of a session can't time out. These figures are rough, from typical drive speeds:

  | Drive | Pause before a download |
  |---|---|
  | C64 Ultimate, SD2IEC, or CMD with a fast loader | About 12 s for 800K, barely noticeable for small files |
  | 1581 or a JiffyDOS drive | Tens of seconds for big files |
  | Stock 1541 (about 400 bytes/s) | Minutes. A 170K file takes about 7 minutes to count, and the transfer itself is also limited by the disk. |

  The risky case is the 2nd or later file of a batch, which is counted while SyncTERM waits between files. SyncTERM gives up after about 100 seconds, so a later file that takes longer than that to count fails the batch. On a stock 1541, that's anything over about 40K. A count over 10 seconds just shows a harmless timeout warning in SyncTERM.
* **When a file of the same name already exists on the caller's side**, SyncTERM's resume feature decides what happens:

  | Caller's existing copy | What SyncTERM does |
  |---|---|
  | None | Downloads normally. |
  | Same size or bigger | Assumes it already has the file and skips it ("Local file size >= remote file size"). Delete or rename the local copy to download it again. |
  | Smaller | Assumes an interrupted download. It asks the sender for a CRC-32 of the first N bytes, where N is the size of its copy, so it could resume from there. |

  The module can't calculate that CRC-32 (no room), so it answers with a value that never matches. SyncTERM logs "Remote file has different CRC value: 00000000" and downloads the whole file fresh. Resuming partway through a download isn't supported. If a receiver asks to start at an offset, the module skips that file.
* After the last data, the module sends ZEOF and waits 4 seconds for the receiver's ZRINIT. If none comes, it ends the session quietly instead of hanging. This is a fallback for receivers that don't answer.
* No "rz" text is sent before the start header. SyncTERM and other terminals start their download on the Zmodem header itself.

## Ultimate Net build (C64 Ultimate network driver)

`src/zmodem-net.prg` (`++ ZMODEM.NET` on the disk image) is a second build for Image boards that reach their callers through the C64 Ultimate's network and a relay ([UltimateNetImageBBS](https://github.com/chrpai/UltimateNetImageBBS)), not a SwiftLink. The loader stub picks it when the Ultimate Net driver is installed, so there is nothing to choose by hand.

**Downloads are sent from the REU.** With the C64 Ultimate's HyperSpeed Kernal, reading a file leaves the rest of it pending in the Ultimate's command interface, between one CHRIN and the next. The network driver needs that same interface to send. If the module read a block, sent it, then read the next one, the rest of the file would be lost and the receiver would see it end early. So before anything is sent, the module reads the whole file into the REU. This replaces the second read the full build uses to count the size. It then sends every block from the REU.

* **Turn the REU on** in the C64 Ultimate's menu, at least as big as the largest file callers download. A D64 needs 256 KB; 16 MB covers anything.
* There's a short pause before the transfer starts while the file is read. A D64 takes about 3 seconds on the Ultimate's drive.
* **Downloads stream.** Because the whole file is in the REU, the module sends one ZDATA header and then 512-byte subpackets back to back (ZCRCG, ZCRCE on the last), without waiting for an acknowledgement after each one. Between subpackets it checks for anything coming back. If the receiver asks for a resend (ZRPOS), the module goes back to that position in the REU and carries on. Waiting after every 512 bytes cost a full round trip through the relay and the Internet each time, which held downloads to about 2,000-2,600 cps.
* **The file starts at 64 KB in the REU, and every block gets its REU address set.** The C64 Ultimate's REU address counter wraps at 512 KB during a transfer, even with a 16 MB REU. A block that crossed a 512 KB boundary would land at the start of the REU instead.
* **REU too small:** the module writes a marker at the start of the REU, and checks it after reading the file in. If the file wrapped over it, nothing is sent and the download fails cleanly.
* **An REU is required.** Without one, downloads are cancelled before anything is sent. Reading the file while sending doesn't work with the HyperSpeed Kernal, and the streaming needs the whole file at hand to go back for a resend.
* **Telnet mode:** the relay already handles telnet, so this build ignores the telnet option digit. The same `s.m.protos` works with both builds.
* **No SwiftLink code.** The SwiftLink build's streaming uploads hold the sender off with RTS through the SwiftLink driver. That doesn't apply to the network driver, so the code is left out, which also makes room for the REU code.
* **Uploads stream.** The module asks for an 8 KB window with full-duplex (the SwiftLink build asks for 16 KB). SyncTERM waits only 10 seconds for each acknowledgement, and older network drivers took data in at only about 1.5 KB a second, so a 16 KB window timed out. SyncTERM sends 1 KB subpackets even when asked for 512, and the buffer holds 512, so the first half of each one goes to disk before its CRC arrives. While the disk is busy the network driver reads nothing, so the rest waits in TCP and nothing is lost. Before this, the module kept the first half and asked for the second again (ZRPOS) on every subpacket, which held uploads to about 340 cps until SyncTERM gave up. A bad CRC after an early write still ends the upload, as with the SwiftLink; over TCP that shouldn't happen.

The SwiftLink build (`zmodem-sw.prg`) is unchanged.

## The loader stub (`++ zmodem`)

The two builds can't both fit in the 2.8 KB at $C000 (each leaves about 1 to 5 bytes free), so `++ zmodem` is a small stub (`src/zstub.s`, 247 bytes). On its first call after Image loads it, the stub looks at $0812, where the Ultimate Net driver has "UN", and loads `++ ZMODEM.NET` if it finds that and `++ ZMODEM.SW` if not. It loads the file over itself at $C000 and jumps there with the same X and Y, so the call that triggered the load goes on in the real module. Image doesn't load a ++ module again until a different one was used, and loads the stub afresh after a reboot, so the choice is made again every time the BBS starts.

The load is done the way `ml 3.0` does it for Image's own modules (SETMSG 0, SETLFS 1 with the device at $07F7 and SA 0, SETNAM, the RS232 driver disabled around the LOAD). The drive prefix comes from `dr$`, which line 28 of `im` has just set, found in BASIC's variable table. The part that runs during the LOAD sits in $0200-$0233, BASIC's input buffer, with the file name at $0238. If the file isn't there, the stub returns to Image without doing anything, so the transfer fails and the stub is tried again at the next call.

## Limits

* **CRC-16 only.** The module never offers CRC-32, so senders fall back to CRC-16. ZBIN32 headers and ZCHALL aren't supported.
* **Memory:**
  * Module code fills $C000-$CAFE. The resident ML starts at $CB00.
  * The transfer buffer is $0400-$05FF (the top of the screen), the same area `++ XMODEM` uses.
  * The full build keeps its working variables in the BASIC input buffer at $0200-$022D. They only need to last for one call.
* **Abort** happens after 16 errors in a row, on the C= key, on carrier loss, or when the remote sends 5 CANs. The module then sends 10 CANs.
* **Skipped files:** if the caller's terminal skips a file in a batch download, it's reported as a failure, which ends the batch.

## Test build log (ZMLOG)

The upload-only test build writes `ZMLOG` after every call. Decode it with `python3 diag/zmlog5.py ZMLOG.seq`. The log shows the driver state, the counters, the headers sent and received, and every disk write with the ring fill before and after.

## Building and testing

```
apt install cc65 lrzsz && pip install py65
sh src/build.sh
cd test && TELNET=1 SWL=1 ZPRG=../src/zmodem-sw.prg python3 tests.py 't_download_single(60000)' 't_download_batch()' 't_upload_single(30720)' 't_upload_batch()'
```

* `SWL=1` emulates the SwiftLink driver, and `TELNET=1` emulates the telnet $FF doubling.
* For the Ultimate Net build use `ZPRG=../src/zmodem-net.prg` and `REU=<size in KB>`, for example `REU=16384`, to emulate an REU. Leave `REU` out to test without one. `t_download_reu_too_small()` with `REU=128` checks that an REU smaller than the file is refused.
* `python3 test/test_stub.py` tests the loader stub. It checks the file picked for each driver, the calls it makes (the same as `ml 3.0`'s), that X and Y come back unchanged and that nothing outside its own memory is written.
* The harness also emulates the parts of Image the module depends on: the variable calls, the Kernal file table, BASIC's expression evaluation for the reopen name, and the input buffer being overwritten between calls.

Results with the current builds:

| BBS action | Case | Result |
|---|---|---|
| Download | Single files of 60 KB and 174 KB, size sent correctly | Pass |
| Download | Batch of 4 files, including exact 512-byte and 1-byte files | Pass |
| Download | 0.3% of incoming bytes corrupted | Recovers, pass |
| Download (Ultimate Net) | 800 KB file (a full D81's worth), REU wrapping at 512 KB as on the C64 Ultimate | Pass |
| Download (Ultimate Net) | 800 KB file streamed, 0.03% of outgoing bytes corrupted (271 resends) | Recovers, pass |
| Download (Ultimate Net) | 60 KB file streamed, 0.1% of outgoing bytes corrupted | Recovers, pass |
| Download | Receiver goes quiet after ZEOF (`diag/muterz.py`) | Ends after 4 s, file intact |
| Upload | Single files of 30 KB and 30,720 bytes (exact 1K multiple) | Pass |
| Upload | Batch of 3 files: `.txt`, `.Prg`, empty | Pass |
| Upload | Noise with the SwiftLink driver | Aborts (by design: a bad CRC after an early write) |
| Upload | Noise with another driver | Recovers, pass |
