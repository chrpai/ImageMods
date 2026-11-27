# ImageMods

Mods for [Image BBS](https://en.wikipedia.org/wiki/Image_BBS) 3.0 on the Commodore 64, mostly for running a board on a C64 Ultimate.

| Folder | What it is |
| --- | --- |
| [`UltimateNet`](UltimateNet) | An RS232 driver (`ml.rs232.net`) that talks TCP through the C64 Ultimate's network interface instead of a SwiftLink. Callers come in through a [telnet relay](https://github.com/chrpai/relay). It also holds patches to Image's BASIC modules: the Ultimate Net option, a streamlined login, no bells, and modem fixes. |
| [`Zmodem`](Zmodem) | A Zmodem protocol module (`++ zmodem`) for Image, with a SwiftLink build and an Ultimate Net build. The Ultimate Net build streams from an REU cache: about 48,000 cps down and 20,000 cps up on a C64 Ultimate. |
| [`Punter`](Punter) | A patch for Image's own `++ punter` that makes it faster with the Ultimate Net driver. |
| [`UltimateRTC`](UltimateRTC) | Image sets its clock from the C64 Ultimate's real-time clock at boot. |

Each folder has its own README with install steps, build instructions and tests. They build with cc65 and test in a 6502 emulator (py65). CI runs all of it on every push.

## History

`UltimateNet` and `Zmodem` were separate repos, `UltimateNetImageBBS` and `ZModemImageBBS`. Both were merged in here with their history. Their earlier commits use the paths from before the merge (`src/netdrv.s`, not `UltimateNet/src/netdrv.s`), so a path-limited `git log -- Zmodem` shows only what came after. To see a mod's whole history, start from the merge commit:

```
git log 35b0100^2          # Zmodem (ZModemImageBBS)
git log 74cb0be^2          # UltimateNet (UltimateNetImageBBS)
```
