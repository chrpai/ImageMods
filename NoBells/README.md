# NoBells

Image BBS 3.0 without the bells it rings on callers' terminals. They come from the `\b` codes in Image's prompts and a few `{CTRL-G}`s in its BASIC.

## Install

Copy `ml 3.0`, `im` and `i/lo.new` off the BBS (on the Ultimate's file system, `i/` names are stored as `I{2F}...`), then:

```
python3 tools/patch_nobells.py from-bbs/ patched/
```

The script needs `petcat` (from VICE) for the BASIC modules. It checks every line and byte it changes against stock Image 3.0, and leaves a file alone if anything differs, saying what to merge by hand. Files it doesn't find are skipped, and running it twice is fine. Copy the patched files back and reboot.

It works alongside the other mods here. UltimateNet and UltimateRTC change different lines of `im`, so the order doesn't matter.

## What it changes

| File | Where | Change |
| --- | --- | --- |
| `ml 3.0` | $A426 | The `\b` text code (`\b1`, `\b3` ...) rings the caller's bell, and Image's prompts are full of them. Its handler, `LDA #$07 : JMP $A6C7`, becomes an `RTS`, so every `\b` is silent. |
| `im` | 3150 | No bell in the connect banner, shown during terminal detection |
| `im` | 4064 | No bell with "You Have New E-Mail Waiting" |
| `i/lo.new` | 4062 | No bell at a new user's "Press RETURN To Continue" |

The bell after an invalid login isn't here. It came from a security check that [StreamlinedLogin](../StreamlinedLogin) skips for logins that match no account.

## Test

```
python3 test/test_patch_nobells.py
```

It patches stand-ins for the three files (the stock lines and bytes the patch touches). It checks the result, that patching twice gives the same files, and that an `ml 3.0` of another version is refused while the BASIC files are still patched.
