#!/bin/sh
# Recolor a pacman-contribution-graph (github-dark theme) SVG into the Matrix palette.
# usage: matrix-recolor.sh file.svg [file.svg ...]
for f in "$@"; do
  sed -i \
    -e 's/#0d1117/#000000/g' \
    -e 's/#161b22/#04170a/g' \
    -e 's/#0e4429/#0b4d1a/g' \
    -e 's/#006d32/#008f2a/g' \
    -e 's/#26a641/#00c933/g' \
    -e 's/#39d353/#00ff41/g' \
    -e 's/#8b949e/#4f9a62/g' \
    "$f"
done
