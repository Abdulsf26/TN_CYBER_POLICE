#!/bin/sh
cd "$(dirname "$0")" || exit 1
for p in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then exec "$p" install.py "$@"; fi
done
echo "PYTHON 3.10 OR NEWER IS NEEDED"
echo "UBUNTU, DEBIAN:  sudo apt install python3 python3-venv python3-tk"
echo "FEDORA:          sudo dnf install python3 python3-tkinter"
echo "MAC:             https://www.python.org/downloads/"
exit 1
