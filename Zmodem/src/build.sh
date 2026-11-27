# Builds the modules into this folder (needs cc65: ca65 + ld65).
#   zmodem.prg      full build (upload + download), copy as "++ zmodem"
#   zmodem-net.prg  the same for Ultimate Net (Image on a C64 Ultimate with
#                   the network driver): sends from the REU, no SwiftLink
#                   code. Also copied as "++ zmodem"
#   zmodem-log.prg  test build (upload only, writes ZMLOG), same name
set -e
cd "$(dirname "$0")"
ca65 -o load.o load.s
ca65 -o zfull.o zmodem.s
ld65 -C zmf.cfg -o zmodem.prg -m zfull.map load.o zfull.o
ca65 -D NET -o znet.o zmodem.s
ld65 -C zmf.cfg -o zmodem-net.prg -m znet.map load.o znet.o
ca65 -D LOGB -o zlog.o zmodem.s
ld65 -C zm.cfg -o zmodem-log.prg -m zlog.map load.o zlog.o
grep -E '^(CODE|BSS) ' zfull.map znet.map zlog.map
