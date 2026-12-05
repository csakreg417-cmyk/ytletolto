#!/bin/sh
# ytletöltő indítása Linuxon/Macen: dupla kattintás erre a fájlra, vagy terminálból ./indit.sh
# Sorrend: 1. "python" mappa a program mellett  2. a gépre telepített python3
cd "$(dirname "$0")" || exit 1
if [ -x python/bin/python3 ]; then
    PY=python/bin/python3
elif command -v python3 >/dev/null 2>&1; then
    PY=python3
else
    echo "HIBA: nincs python3 ezen a gépen. Arch/Omarchy: sudo pacman -S python" >&2
    echo "Részletek: OLVASSEL.txt" >&2
    # ha ablakból indult, maradjon látható az üzenet
    [ -t 0 ] || { command -v zenity >/dev/null && zenity --error --text="ytletöltő: nincs python3 ezen a gépen.\nRészletek: OLVASSEL.txt"; }
    exit 1
fi
exec "$PY" ytletolto_v-003.py "$@"
