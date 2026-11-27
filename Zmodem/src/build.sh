# Builds the modules into this folder (needs cc65: ca65 + ld65).
#   zmodem.prg      the loader stub, copy as "++ zmodem". It loads one of
#                   the next two over itself, by the RS232 driver in use
#   zmodem-sw.prg   full build (upload + download), copy as "++ zmodem.sw"
#   zmodem-net.prg  the same for Ultimate Net (Image on a C64 Ultimate with
#                   the network driver): sends from the REU, no SwiftLink
#                   code. Copy as "++ zmodem.net"
#   zmodem-log.prg  test build (upload only, writes ZMLOG), copy as "++ zmodem"
set -e
cd "$(dirname "$0")"
ca65 -o load.o load.s
ca65 -o zfull.o zmodem.s
ld65 -C zmf.cfg -o zmodem-sw.prg -m zfull.map load.o zfull.o
ca65 -D NET -o znet.o zmodem.s
ld65 -C zmf.cfg -o zmodem-net.prg -m znet.map load.o znet.o
ca65 -D LOGB -o zlog.o zmodem.s
ld65 -C zm.cfg -o zmodem-log.prg -m zlog.map load.o zlog.o
ca65 -o zstub.o zstub.s
ld65 -C zstub.cfg -o zmodem.prg -m zstub.map load.o zstub.o
grep -E '^(CODE|BSS|TRAMP) ' zfull.map znet.map zlog.map zstub.map
