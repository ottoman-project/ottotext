#!/bin/sh
# Generate the inspector's Metal source, host ABI and reflection together.
set -eu
compiler=$1
source=$2
out=$3
mkdir -p "$out"

emit() {
    "$compiler" --target=arm64-macos --gpu-target=metal3.1 --validation-cache=off \
        "$1" "$source" -o "$out/$2"
}
emit --emit-msl atlas.metal
emit --emit-gpu-header atlas_abi.h
emit --emit-gpu-reflection atlas.json

{
    printf '%s\n' 'static const char *const ot_source ='
    LC_ALL=C sed 's/\\/\\\\/g; s/"/\\"/g; s/^/"/; s/$/\\n"/' "$out/atlas.metal"
    printf ';\n'
} > "$out/atlas_source.h"
