#!/bin/sh
# Builds the &,3 hook (ansix.s) into build/. tools/patch_ansi.py carries
# this build; after a change here, run
#   python3 tools/patch_ansi.py --update
set -e
cd "$(dirname "$0")"
mkdir -p ../build
ca65 -t none -g -o ../build/ansix.o ansix.s
ld65 -C ansix.cfg -o ../build/ansix.bin -m ../build/ansix.map -Ln ../build/ansix.lbl ../build/ansix.o
ls -l ../build/ansix.bin
