#!/usr/bin/env bash
set -euo pipefail
umask 077
python=${PYTHON:-python3}
if ! "$python" -I -c 'import sqlite3, ssl, sys; sys.exit(sys.version_info < (3, 9))'; then
    echo '需要 Python 3.9+（含 sqlite3 和 ssl），请先安装 Python 3。' >&2
    exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
repo=wxpusher/wxpusher-agent-notify-hook
file="$tmp/wxpusher_hook.py"
if [[ ${1:-} == --github ]]; then
    shift
    gh api --hostname github.com "repos/$repo/contents/wxpusher_hook.py?ref=main" -H 'Accept: application/vnd.github.raw+json' > "$file"
elif [[ -n ${BASH_SOURCE[0]:-} && -f ${BASH_SOURCE[0]} ]]; then
    cp "$(dirname "${BASH_SOURCE[0]}")/wxpusher_hook.py" "$file"
else
    curl -fsSL "https://raw.githubusercontent.com/$repo/main/wxpusher_hook.py" -o "$file"
fi
sha256=6f96fdd13ca74fca1bd7fc37f690387945690c4a29c5a46b3d23c24a4de39ba3
"$python" -I -c 'import hashlib, sys
if hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()!=sys.argv[2]:
    sys.exit("安装文件校验失败，请重新获取同一版本。")' "$file" "$sha256"
if [[ " $* " == *" --yes "* || -t 0 ]]; then
    "$python" -I "$file" install "$@"
else
    "$python" -I "$file" install "$@" </dev/tty
fi
