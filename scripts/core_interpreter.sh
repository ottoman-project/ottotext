#!/bin/sh
# Neighboring tests often cost about the same. Deal them out in turn.
set -eu
compiler=$1
part=$2
parts=$3
shift 3

list=$("$compiler" --test --interpret --validation-cache=off -j2 --list "$@")
names=$(printf '%s\n' "$list" | awk -v part="$part" -v parts="$parts" '
    { for (i = 1; i <= NF; i++) if ($i ~ /^Main\./ && n++ % parts == part - 1) print $i }
')
if [ -z "$names" ]; then
    echo "No interpreter tests found for part $part/$parts" >&2
    exit 1
fi
set -f
for name in $names; do
    set -- --filter "$name" "$@"
done
exec "$compiler" --test --interpret --validation-cache=off -j2 --leaks=fail \
    --test-steps 200000000 --exact "$@"
