#!/usr/bin/env sh
# Entrypoint for the any2md docker image.
#
# Defaults:
#   - If `/input` is mounted and no args are given, recursively convert
#     `/input` -> `/output`.
#   - Otherwise fall through to the any2md CLI (e.g. `--help` or a URL).
#
# Pass any any2md flags as positional args; they are forwarded verbatim.
set -eu

if [ "$#" -eq 0 ] && [ -d /input ]; then
    set -- -r -o /output /input
fi

# Ensure the output directory exists if it was implied.
if [ "$#" -gt 0 ]; then
    # If -o is present, make sure the destination exists.
    : # any2md creates the output dir itself.
fi

exec any2md "$@"
