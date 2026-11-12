"""Create local config without displaying or embedding credentials."""

import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = root / ".env"
if not env.exists():
    source = root / "phase0/.env"
    env.write_bytes(
        source.read_bytes() if source.exists() else (root / ".env.example").read_bytes()
    )
text = env.read_text()
if not any(
    line.startswith("ATS_API_KEY=") and line.split("=", 1)[1].strip() for line in text.splitlines()
):
    text = "\n".join(line for line in text.splitlines() if not line.startswith("ATS_API_KEY="))
    env.write_text(text + "\nATS_API_KEY=" + secrets.token_urlsafe(32) + "\n")

for name, value in [("LOCAL_UID", os.getuid()), ("LOCAL_GID", os.getgid())]:
    if not any(line.startswith(name + "=") for line in env.read_text().splitlines()):
        with env.open("a") as stream:
            stream.write(name + "=" + str(value) + "\n")
env.chmod(0o600)
(root / "data/parquet").mkdir(parents=True, exist_ok=True)
print("Local configuration ready. Credentials were not displayed.")
