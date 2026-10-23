#!/usr/bin/env bash
# Linux / macOS / servers:  ./install.sh   (or ./install.sh server | desktop | node)
cd "$(dirname "$0")" && chmod +x scripts/install.sh && exec ./scripts/install.sh "$@"
