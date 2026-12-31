#!/usr/bin/env bash
# Copy a completed native Yugo build. Only the local TOML needs the snapshot path.
set -euo pipefail
export LC_ALL=C

die() { echo "$*" >&2; exit 1; }
usage="Usage: $0 --source YUGO_CHECKOUT [--binaries build/release] --output DIRECTORY"
source_root=
binaries=build/release
output=
while (( $# )); do
    (( $# >= 2 )) || die "$usage"
    case $1 in
        --source) source_root=$2 ;;
        --binaries) binaries=$2 ;;
        --output) output=$2 ;;
        *) die "$usage" ;;
    esac
    shift 2
done
[[ -n $source_root && -n $output && -n $binaries ]] || die "$usage"
source_root=$(cd "$source_root" && pwd -P)
bin=$(cd "$source_root/$binaries" && pwd -P)
[[ -x $bin/yugoc && -x $bin/yugo-bindgen && -f $bin/libyugo_runtime.a ]] ||
    die "Expected yugoc, yugo-bindgen and libyugo_runtime.a in $bin"
[[ -f $source_root/tools/build/build/build.yugo ]] && compgen -G "$source_root/stdlib/core/*.yugo" >/dev/null ||
    die "Expected the Yugo standard library and build API in $source_root"
[[ ! -e $output && ! -L $output ]] || die "Output already exists: $output"
[[ $output != *[[:cntrl:]]* ]] || die "Invalid output path"
parent=$(dirname "$output")
ancestor=$parent
while [[ ! -d $ancestor ]]; do ancestor=$(dirname "$ancestor"); done
[[ $(cd "$ancestor" && pwd -P)/ != "$source_root/"* ]] || die "Snapshot must be outside the Yugo checkout"
mkdir -p "$parent"
parent=$(cd "$parent" && pwd -P)
[[ $parent/ != "$source_root/"* ]] || die "Snapshot must be outside the Yugo checkout"

sha=(sha256sum)
if ! command -v sha256sum >/dev/null; then sha=(shasum -a 256); fi

# Use the installed layout as the manifest keys. Include embedded data and the
# build API as well as sources. No checkout paths are written into snapshot.json.
inventory() (
    cd "$bin"
    "${sha[@]}" yugoc yugo-bindgen | sed 's|  |  bin/|'
    libs=(libyugo_runtime.a)
    for lib in libyugo_gpu_metal.a libyugo_runtime_instrumented.a libyugo_runtime_deterministic.a; do
        if [[ -f $lib ]]; then libs+=("$lib"); fi
    done
    "${sha[@]}" "${libs[@]}" | sed 's|  |  lib/|'
    cd "$source_root"
    find stdlib tools/build -name '.*' -prune -o -type f -print0 |
        xargs -0 "${sha[@]}" | sed 's|  stdlib/|  lib/yugo/|; s|  tools/build/|  lib/yugo-build/|' | sort -k2
)

tmp=$(mktemp -d "$parent/.snapshot.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
stage=$tmp/toolchain
inventory > "$tmp/before"
while read -r hash name; do
    [[ $name =~ ^[a-zA-Z0-9_./+-]+$ && $hash =~ ^[a-f0-9]{64}$ ]] ||
        die "Unexpected path or checksum in toolchain inventory: $name"
    case $name in
        lib/yugo/*) file=$source_root/stdlib/${name#lib/yugo/} ;;
        lib/yugo-build/*) file=$source_root/tools/build/${name#lib/yugo-build/} ;;
        *) file=$bin/${name##*/} ;;
    esac
    dir=$stage/${name%/*}
    [[ -d $dir ]] || mkdir -p "$dir"
    cp -p "$file" "$stage/$name"
done < "$tmp/before"
(cd "$stage" && "${sha[@]}" -c "$tmp/before" >/dev/null)
inventory > "$tmp/after"
cmp -s "$tmp/before" "$tmp/after" || die "Yugo changed during the copy. Retry after its build finishes."
awk 'BEGIN { print "{\"sha256\": {" }
     { printf "%s  \"%s\": \"%s\"", (NR == 1 ? "" : ",\n"), $2, $1 }
     END { print "\n}}" }' "$tmp/before" > "$stage/snapshot.json"
pin=$("${sha[@]}" < "$stage/snapshot.json")
[[ ! -e $output && ! -L $output ]] || die "Output already exists: $output"
mv "$stage" "$output"

printf '[options]\ntoolchain-mode = "snapshot"\n\n[toolchain.ottotext]\n'
path=${output//\\/\\\\}
printf 'path = "%s"\nsnapshot-sha256 = "%s"\n' "${path//\"/\\\"}" "${pin%% *}"
