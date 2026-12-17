#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
test "$#" -eq 1 || { echo "Usage: sh run-asr.sh input/file.m4a" >&2; exit 2; }
test -f "$1" && test ! -L "$1" || exit 2
audio=$(realpath -- "$1")
test -d models && test -d output
run=$(mktemp -d "$PWD/output/run-XXXXXXXX")
echo "Output: $run"
sudo -n docker run --user "$(id -u):$(id -g)" --pull=never --rm --name pma-p0-asr --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges --cpus 3 --memory 4g \
  --mount "type=bind,src=$PWD/transcribe.py,dst=/app/transcribe.py,readonly" \
  --mount "type=bind,src=$audio,dst=/audio,readonly" \
  --mount "type=bind,src=$PWD/models,dst=/models,readonly" \
  --mount "type=bind,src=$run,dst=/output" \
  personal-memory-asr:p0
