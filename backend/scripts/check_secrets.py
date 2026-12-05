"""Check staged bytes against locally configured secrets without printing values."""

import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[2]
values = []
for file in (root / ".env", root / "backend/phase0/.env", root / "phase0/.env"):
    if not file.exists():
        continue
    for line in file.read_text().splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if any(word in key for word in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(value) > 8:
            values.append(value.encode())
staged = ["git", "diff", "--cached", "--name-only", "-z"]
files = subprocess.check_output(staged, cwd=root).decode().split("\0")
failed = [
    file
    for file in files
    if file and (root / file).is_file() and any(v in (root / file).read_bytes() for v in values)
]
print("Staged secret scan:", "FAIL" if failed else "PASS")
if failed:
    print("Affected file paths:", ", ".join(failed))
raise SystemExit(bool(failed))
