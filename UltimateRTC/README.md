# UltimateRTC

Image BBS 3.0 sets its clock from the C64 Ultimate's real-time clock at boot, so there's no manual entry and no CMD device.

Image can read the time from a CMD device (clock type CMD). This patch makes that path ask the C64 Ultimate first. The Ultimate answers through its command interface (UCI) with its battery-backed clock, and the patch turns the answer into the text a CMD device would give. Image's own clock code then reads it unchanged. Only if the Ultimate doesn't answer does Image go to the CMD device as before.

By Christopher Painter.

## Install

1. Copy `im` off the BBS and patch it:

   ```
   python3 tools/patch_rtc.py im im.patched
   ```

   The script needs `petcat` (from VICE). It checks that line 3348 is Image's stock text and that lines 3368-3394 are free (or already this patch), and writes nothing otherwise. Copy the result back as `im`.
2. Set Image's clock type to CMD: `e.data` record 37 = 8.
3. Reboot. During boot Image shows "Setting Clock by CMD Device..." and takes the Ultimate's time.

It works with any RS232 driver and alongside the other mods here. UltimateNet's `patch_image.py` changes different lines of `im`, so the two can be applied in either order with the same result.

## What it changes

| Lines | Change |
| --- | --- |
| 3348 | Calls the UCI read (3368) first, with the RS232 driver paused around it (`sys2054` = $0806 disable, `sys2051` = $0803 enable); the CMD device's `T-RA` only if that returned nothing |
| 3368-3382 | Sends the UCI command (DOS target, $26 get time), reads the reply and the status, and acknowledges. With no answer in 20,000 polls, it aborts the command and returns with nothing |
| 3384-3394 | Turns the Ultimate's answer (weekday, `YYYY/MM/DD HH:MM:SS`) into the CMD format, `WED. MM/DD/YY HH:MM:SS PM`, which lines 3350-3356 read as before |

The pause around the read matters with the Ultimate Net driver ([`../UltimateNet`](../UltimateNet)). Its timer interrupt uses the same UCI 60 times a second, and a tick landing in the middle of the read would mix the two commands. Disable finishes the driver's own command and masks its interrupt; enable lets it go on.

## Test

```
python3 test/test_patch_rtc.py
```

It patches a stand-in for `im` (the stock lines the patch touches, and their neighbours). It checks the result, that patching twice gives the same file, and that a changed line 3348, or a line in 3368-3394 already in use, is refused.
