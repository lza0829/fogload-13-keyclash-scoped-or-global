#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/bin"
CC="${CC:-cc}"
"$CC" -O0 -g -o "$ROOT/bin/sample_alpha" "$ROOT/src/sample_alpha.c"
"$CC" -O0 -g -o "$ROOT/bin/sample_beta" "$ROOT/src/sample_beta.c"
"$CC" -O0 -g -o "$ROOT/bin/sample_clash_a" "$ROOT/src/sample_clash_a.c"
"$CC" -O0 -g -o "$ROOT/bin/sample_clash_b" "$ROOT/src/sample_clash_b.c"
chmod +x "$ROOT/bin/sample_clash_a" "$ROOT/bin/sample_clash_b" 2>/dev/null || true
echo "built alpha beta clash_a clash_b"
