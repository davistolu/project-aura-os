"""Puts the end of a build log on the public page of a GitHub Actions run."""

import re
import sys
from pathlib import Path

log = Path(sys.argv[1])
text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else "There is no log."
text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
lines = [line[:400] for line in text.splitlines() if line.strip() and not re.match(r"(copying path|unpacking|downloading) ", line)]
# GitHub shows about ten notes per step and shortens long ones, so split the last part up.
tail = "\n".join(lines)[-16000:]
for start in range(0, len(tail), 4000):
    part = tail[start:start + 4000].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::error title=Log part {start // 4000 + 1}::{part}")
