# runs rz, but after the sender's ZEOF hex header stops passing rz's replies
# (mimics SyncTERM, which sends no ZRINIT when the ZFILE size was 0)
import subprocess, sys, threading, os
p = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
mute = [False]; tail = [b'']
def up():
    while True:
        b = os.read(0, 4096)
        if not b: break
        t = tail[0] + b
        if b"\x18B0b" in t and not mute[0]: mute[0] = True; sys.stderr.write("MUTED\n")
        tail[0] = t[-8:]
        try: p.stdin.write(b)
        except Exception: break
    try: p.stdin.close()
    except Exception: pass
threading.Thread(target=up, daemon=True).start()
while True:
    b = p.stdout.read(4096) if False else os.read(p.stdout.fileno(), 4096)
    if not b: break
    if not mute[0]: os.write(1, b)
