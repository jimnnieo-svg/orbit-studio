"""Portable consistent backup and empty-target restoration. Never overwrite a live DB.

python -m app.operations --help
No remote action runs on import. Cloud credentials are only used on explicit commands.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import zipfile
from pathlib import Path

from .config import load_env
from .db import connect, data_root, init_db, now
from . import storage

TABLES = ("template", "products", "photos", "sales", "stock_movements", "design_messages", "drafts", "posters")
SERIAL_TABLES = TABLES[1:]
AX_TABLES = ("ax_mappings", "ax_batches", "ax_files", "ax_rows", "ax_orders", "ax_events")


def snapshot(con):
    if isinstance(con, sqlite3.Connection) or not os.getenv("DATABASE_URL"):
        available = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    else:
        available = {row[0] for row in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema()")}
    tables = TABLES + tuple(t for t in AX_TABLES if t in available)
    if any(t in available for t in AX_TABLES) and not all(t in available for t in AX_TABLES):
        raise ValueError("Incomplete AX schema; initialize the application before backup")
    return {table: [dict(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY id")] for table in tables}


def referenced_files(data):
    keys = set()
    for photo in data["photos"]:
        keys.add(storage.key_for(photo["original_path"]))
        if photo.get("cutout_path"):
            keys.add(storage.key_for(photo["cutout_path"]))
    keys.update(storage.key_for(p["path"]) for p in data["posters"])
    for template in data["template"]:
        background = json.loads(template["settings"]).get("background_path")
        if background:
            keys.add(storage.key_for(background))
    return keys


def write_bundle(output, data, files):
    output = Path(output)
    if output.exists():
        raise ValueError("Backup output already exists; choose a new filename")
    expected = {storage.key_for(p["original_path"]): p["original_sha256"] for p in data["photos"]}
    hashes = {}
    for key, path in files.items():
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if key in expected and expected[key] != digest:
            raise ValueError("Original hash mismatch: " + key)
        hashes[key] = digest
    manifest = {"format": 2 if "ax_orders" in data else 1, "created_at": now(), "tables": data, "files": hashes}
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("database.json", json.dumps(manifest, ensure_ascii=False))
        for key, path in files.items():
            archive.write(path, key)
    return {"tables": {k: len(v) for k, v in data.items()}, "files": len(files), "path": str(output)}


def export_sqlite(source, output):
    source = Path(source).resolve()
    # mode=ro prevents accidental source modification or creation.
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Source SQLite integrity check failed")
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Source SQLite foreign keys are invalid")
        data = snapshot(con)
    keys = referenced_files(data)
    for bucket in ("originals", "cutouts", "renders"):
        folder = source.parent / bucket
        if folder.is_dir():
            keys.update(f"{bucket}/{p.name}" for p in folder.iterdir() if p.is_file())
    files = {key: source.parent / key for key in keys}
    return write_bundle(output, data, files)


def backup(output, upload=False):
    with connect() as con:
        con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY" if os.getenv("DATABASE_URL") else "BEGIN IMMEDIATE")
        data = snapshot(con)
        con.commit()
    keys = referenced_files(data)
    if storage.enabled():
        for bucket in ("originals", "cutouts", "renders"):
            for page in storage.client().get_paginator("list_objects_v2").paginate(Bucket=os.environ["S3_BUCKET"], Prefix=bucket+"/"):
                keys.update(storage.key_for(obj["Key"]) for obj in page.get("Contents", []) if not obj["Key"].endswith("/"))
    else:
        for bucket in ("originals", "cutouts", "renders"):
            folder = data_root()/bucket
            if folder.is_dir():
                keys.update(f"{bucket}/{p.name}" for p in folder.iterdir() if p.is_file())
    report = write_bundle(output, data, {key: storage.local_file(key) for key in keys})
    if upload:
        bucket = os.environ["S3_BACKUP_BUCKET"]
        if bucket == os.environ.get("S3_BUCKET"):
            raise ValueError("Use a separate private backup bucket")
        storage.client().upload_file(str(output), bucket, "backups/"+Path(output).name)
        report["uploaded"] = True
    return report


def inspect_bundle(source):
    with zipfile.ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) != len({i.filename for i in entries}):
            raise ValueError("Duplicate archive paths")
        if sum(i.file_size for i in entries) > 10 * 1024**3:
            raise ValueError("Backup exceeds 10 GiB restore limit; use provider recovery")
        if archive.getinfo("database.json").file_size > 100 * 1024**2:
            raise ValueError("Database manifest too large")
        manifest = json.loads(archive.read("database.json"))
        expected_tables = TABLES + AX_TABLES if manifest.get("format") == 2 else TABLES
        if manifest.get("format") not in (1, 2) or set(manifest["tables"]) != set(expected_tables):
            raise ValueError("Unsupported backup format")
        files = manifest["files"]
        if set(i.filename for i in entries) != {"database.json", *files}:
            raise ValueError("Unlisted archive contents")
        for key, digest in files.items():
            if storage.key_for(key) != key or not key.startswith(("originals/", "cutouts/", "renders/")):
                raise ValueError("Invalid archive path")
            with archive.open(key) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Backup file hash mismatch: " + key)
        if not referenced_files(manifest["tables"]).issubset(files):
            raise ValueError("Backup is missing referenced media")
        for photo in manifest["tables"]["photos"]:
            if files[storage.key_for(photo["original_path"])] != photo["original_sha256"]:
                raise ValueError("Source photo hash mismatch")
        return manifest


def restore(source, apply=False):
    manifest = inspect_bundle(source)
    report = {"validated": True, "tables": {k: len(v) for k,v in manifest["tables"].items()}, "files": len(manifest["files"])}
    if not apply:
        return report
    if storage.enabled() and storage.client().list_objects_v2(Bucket=os.environ['S3_BUCKET'], MaxKeys=1).get('KeyCount',0):
        raise ValueError('Restore requires a new empty object bucket')
    init_db()
    from .ax_db import init_ax_db
    init_ax_db()
    tables = TABLES + AX_TABLES
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if os.getenv("DATABASE_URL"):
            con.execute("LOCK TABLE " + ",".join(tables) + " IN ACCESS EXCLUSIVE MODE")
        for table in tables[1:]:
            if con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]:
                raise ValueError("Target is not empty. Restore into a NEW database and NEW media location.")
        template = dict(con.execute("SELECT * FROM template WHERE id=1").fetchone())
        if template["version"] != 1 or template["locked"]:
            raise ValueError("Target template has been edited; use a new database")
        # Validate columns before any copy. Names come from the actual target schema.
        columns = {}
        for table in tables:
            if os.getenv("DATABASE_URL"):
                columns[table] = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=?", (table,))}
            else:
                columns[table] = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
            if any(not set(row).issubset(columns[table]) for row in manifest["tables"].get(table, [])):
                raise ValueError("Unsupported database columns")
        with zipfile.ZipFile(source) as archive:
            for key, digest in manifest["files"].items():
                path = data_root()/key
                if path.exists():
                    with path.open("rb") as stream:
                        if hashlib.file_digest(stream,"sha256").hexdigest() != digest:
                            raise ValueError("Existing target file differs; refusing overwrite")
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(key) as src, path.open("xb") as dst:
                        import shutil
                        shutil.copyfileobj(src,dst)
                storage.publish(path)
        con.execute("DELETE FROM template")  # Only the untouched default row in an empty target.
        for table in tables:
            for row in manifest["tables"].get(table, []):
                names = list(row)
                con.execute(f"INSERT INTO {table} ({','.join(names)}) VALUES ({','.join('?' for _ in names)})", list(row.values()))
            restored = [dict(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY id")]
            expected = sorted(manifest["tables"].get(table, []), key=lambda row:row["id"])
            if len(restored) != len(expected) or any(any(actual[key]!=value for key,value in saved.items()) for actual,saved in zip(restored,expected)):
                raise ValueError("Restored row verification failed: "+table)
        if os.getenv("DATABASE_URL"):
            for table in SERIAL_TABLES:
                con.execute(f"SELECT setval(pg_get_serial_sequence(?, 'id'), COALESCE(MAX(id),1), COUNT(*)>0) FROM {table}", (table,))
        con.commit()
    report["restored"] = True
    return report


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command",required=True)
    ex=commands.add_parser("export-sqlite");ex.add_argument("--source",required=True);ex.add_argument("--output",required=True)
    ba=commands.add_parser("backup");ba.add_argument("--output",required=True);ba.add_argument("--upload",action="store_true")
    re=commands.add_parser("restore");re.add_argument("--source",required=True);re.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    if args.command=="export-sqlite": result=export_sqlite(args.source,args.output)
    elif args.command=="backup": result=backup(args.output,args.upload)
    else: result=restore(args.source,args.apply)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
