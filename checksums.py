"""Refresh both checksums before releasing a changed Python entry point."""
import hashlib
from pathlib import Path
import re

root = Path(__file__).resolve().parent
digest = hashlib.sha256((root / "wxpusher_hook.py").read_bytes()).hexdigest()
(root / "SHA256SUMS").write_text(digest + "  wxpusher_hook.py\n")
path = root / "install.sh"
path.write_text(re.sub("^sha256=.*$", "sha256=" + digest, path.read_text(), flags=re.M))
