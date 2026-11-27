# StreamlinedLogin

A shorter login for Image BBS 3.0: no "Press RETURN to Login" step and no "Login:" prompt. Callers go straight to "Enter Your Handle Or Login ID#".

## What changes

- **One prompt.** Image's login options are listed once, and typed at the handle prompt: `!` to log off, plus `*`, `M` and `X`, which do what they do in stock Image. A handle is 4-20 characters, so a single character is never one. ID numbers still work as before.
- **At the console,** `I` (instant login) is one of those options. F7 goes straight to the login instead of asking "Press RETURN For Normal Login or Press I For Instant Login".
- **Three tries.** After three failed logins the caller is logged off (stock allows five). A failed login asks again without listing the options again.
- **No pause for a login that matches no account.** Stock runs a security check on every failed login. It writes a log, mails the account's owner and updates stats, which is the long pause and the bell callers hear. For a handle or ID that matches no account there's no owner to tell, so that check is skipped. A wrong password for a real account still runs it.

## Install

Copy `i/lo.login` and `i.lo` off the BBS (on the Ultimate's file system, `i/lo.login` is stored as `I{2F}LO.LOGIN`), then:

```
python3 tools/patch_login.py from-bbs/ patched/
```

The script needs `petcat` (from VICE). It checks each line it changes against stock Image 3.0, and leaves a module alone if a line was changed by another mod, saying which line to merge by hand. Running it twice is fine. Copy the patched files back.

| Module | Lines |
| --- | --- |
| `i/lo.login` | 4052, 4105, 4111 (new), 4112-4118, 4150, 4170-4174 (4174 new), 4194 |
| `i.lo` | 3107 |

## Test

```
python3 test/test_patch_login.py
```

It patches stand-ins for both modules (the stock lines the patch changes). It checks every line, that patching twice gives the same files, and that a module changed by another mod is refused while the other is still patched.
