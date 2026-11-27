#!/bin/sh
# Builds the autoboot code (autoboot.s) into build/. tools/patch_autoboot.py
# carries this build; after a change here, run
#   python3 tools/patch_autoboot.py --update
set -e
cd "$(dirname "$0")"
mkdir -p ../build
ca65 -t none -g -o ../build/autoboot.o autoboot.s
ld65 -C autoboot.cfg -o ../build/autoboot.bin -m ../build/autoboot.map -Ln ../build/autoboot.lbl ../build/autoboot.o
ls -l ../build/autoboot.bin
