#!/bin/sh
# Builds the Punter additions (punterx.s) into build/. tools/patch_punter.py
# carries this build; after a change here, run
#   python3 tools/patch_punter.py --update
set -e
cd "$(dirname "$0")"
mkdir -p ../build
ca65 -t none -g -o ../build/punterx.o punterx.s
ld65 -C punterx.cfg -o ../build/punterx.bin -m ../build/punterx.map -Ln ../build/punterx.lbl ../build/punterx.o
ls -l ../build/punterx.bin
