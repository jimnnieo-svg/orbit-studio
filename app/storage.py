"""Private object storage with a disposable local working cache.

Objects have immutable, content-hash or UUID names. An upload must finish before
its database reference is committed. No object deletion occurs in this module.
"""
import hashlib
import mimetypes
import os
import uuid
from pathlib import Path, PurePosixPath

from .db import data_root


def enabled():
    return os.getenv("ORBIT_STORAGE", "local") == "s3"


def key_for(relative):
    key = str(relative).replace("\\", "/")
    parts = PurePosixPath(key).parts
    if len(parts) != 2 or parts[0] not in ("originals", "cutouts", "renders", "exports") or any(p in (".", "..") for p in parts) or ":" in key:
        raise ValueError("Invalid media key")
    return "/".join(parts)


def client():
    import boto3
    from botocore.config import Config
    return boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
        region_name=os.getenv("S3_REGION", "auto"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY"),
        config=Config(signature_version="s3v4", connect_timeout=10, read_timeout=60,
                      retries={"max_attempts": 3, "mode": "standard"}))


def publish(path):
    path = Path(path)
    key = key_for(path.relative_to(data_root()).as_posix())
    if enabled():
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        # A unique key is never reused by an editor. Original content uses its SHA key.
        with path.open("rb") as stream:
            client().put_object(Bucket=os.environ["S3_BUCKET"], Key=key, Body=stream,
                ContentType=mimetypes.guess_type(key)[0] or "application/octet-stream",
                Metadata={"sha256": digest})
    return key


def local_file(relative):
    key = key_for(relative)
    path = data_root() / key
    if not path.is_file() and enabled():
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".part")
        try:
            client().download_file(os.environ["S3_BUCKET"], key, str(temp))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return path


def read_url(relative):
    return client().generate_presigned_url("get_object", Params={
        "Bucket": os.environ["S3_BUCKET"], "Key": key_for(relative)}, ExpiresIn=60)


def verify_original(photo):
    path = local_file(photo["original_path"])
    if not path.is_file():
        raise ValueError("원본 사진을 찾을 수 없습니다. 백업을 확인해 주세요.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != photo["original_sha256"]:
        raise ValueError("원본 사진의 SHA-256이 일치하지 않아 작업을 중단했습니다.")
    return path
