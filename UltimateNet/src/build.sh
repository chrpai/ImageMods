#!/bin/sh
# Builds ml.rs232.net (the Ultimate Net driver and its loader) into build/.
set -e
cd "$(dirname "$0")"
mkdir -p ../build
ca65 -t none -g -o ../build/netdrv.o netdrv.s -l ../build/netdrv.lst
ld65 -C netdrv.cfg -o netdrv.bin -m ../build/netdrv.map -Ln ../build/netdrv.lbl ../build/netdrv.o
ca65 -t none -o ../build/loader.o loader.s
ld65 -C loader.cfg -o ../build/ml.rs232.net.prg ../build/loader.o
rm -f netdrv.bin
ls -l ../build/ml.rs232.net.prg
