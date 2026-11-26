"""Allowlisted local settings; provider-injected environment values take priority."""
import os
from .db import ROOT


def load_env():
    if os.getenv("ORBIT_IGNORE_DOTENV") == "1":
        return
    path = ROOT / ".env"
    if not path.is_file():
        return
    allowed = {"OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_IMAGE_MODEL", "DATABASE_URL",
        "ORBIT_DATA_DIR", "ORBIT_MODE", "ORBIT_PUBLIC_URL", "ORBIT_ADMIN_USER",
        "ORBIT_ADMIN_PASSWORD_HASH", "ORBIT_STORAGE", "S3_ENDPOINT_URL", "S3_REGION",
        "S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_BACKUP_BUCKET"}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() in allowed:
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
