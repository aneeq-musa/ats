"""Check staged bytes against locally configured secrets without printing values."""

import subprocess
from pathlib import Path

values = []
for file in (Path("phase0/.env"), Path(".env")):
    if not file.exists():
        continue
    for line in file.read_text().splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if any(word in key for word in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(value) > 8:
            values.append(value.encode())
files = (
    subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"]).decode().split("\0")
)
failed = [
    file
    for file in files
    if file and Path(file).is_file() and any(v in Path(file).read_bytes() for v in values)
]
print("Staged secret scan:", "FAIL" if failed else "PASS")
if failed:
    print("Affected file paths:", ", ".join(failed))
raise SystemExit(bool(failed))
