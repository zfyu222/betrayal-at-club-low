"""Install verified Club Low payloads and keep exact local backups."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid

PROJECT = Path(__file__).resolve().parent
GAME = (PROJECT / "Game").resolve()
DATA = "Betrayal At Club Low_Data"

def digest(path):
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def read_payload(payload, game):
    files = sorted(payload.rglob("*"))
    entries = []
    for source in files:
        if not source.is_file():
            continue
        relative = source.relative_to(payload)
        if relative.parts[0] != DATA or len(relative.parts) not in (2, 3):
            raise ValueError(f"Unexpected payload path: {relative}")
        if len(relative.parts) == 3 and relative.parts[1] != "Managed":
            raise ValueError(f"Unexpected payload path: {relative}")
        destination = game / relative
        if not source.resolve().is_relative_to(payload) or not destination.resolve().is_relative_to(game):
            raise ValueError(f"Payload path escapes root: {relative}")
        if not destination.parent.is_dir():
            raise ValueError(f"Missing game directory: {destination.parent}")
        entries.append({"path": relative.as_posix(), "before": digest(destination), "after": digest(source)})
    if not entries:
        raise ValueError("No installable files")
    return entries

def copy_checked(source, target, expected):
    shutil.copy2(source, target)
    if digest(target) != expected:
        raise ValueError(f"Copy hash mismatch: {target}")

def apply(payload, game, receipt_dir):
    if not (game / "Betrayal At Club Low.exe").is_file():
        raise ValueError("Club Low installation not found")
    manifest = read_payload(payload, game)
    receipt_dir.mkdir(parents=True, exist_ok=False)
    backups = receipt_dir / "originals"
    write_json(receipt_dir / "manifest.json", manifest)
    prepared = {}
    swapped = []
    try:
        for entry in manifest:
            relative = Path(entry["path"])
            destination = game / relative
            source = payload / relative
            if digest(destination) != entry["before"]:
                raise ValueError(f"Destination changed before backup: {relative}")
            if entry["before"] is not None:
                backup = backups / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                copy_checked(destination, backup, entry["before"])
            pending = destination.with_name(f".{destination.name}.club-low-{uuid.uuid4().hex}.tmp")
            prepared[relative] = pending
            copy_checked(source, pending, entry["after"])
        for entry in manifest:
            relative = Path(entry["path"])
            destination = game / relative
            if digest(destination) != entry["before"]:
                raise ValueError(f"Destination changed before install: {relative}")
            os.replace(prepared[relative], destination)
            swapped.append(entry)
        for entry in manifest:
            if digest(game / entry["path"]) != entry["after"]:
                raise ValueError(f"Installed file hash mismatch: {entry['path']}")
        write_json(receipt_dir / "installed.json", {"game": str(game), "verified_files": len(manifest)})
    except BaseException:
        for entry in reversed(swapped):
            destination = game / entry["path"]
            if digest(destination) != entry["after"]:
                raise RuntimeError(f"File changed during rollback: {destination}. Originals: {backups}")
            if entry["before"] is None:
                destination.unlink()
            else:
                restore = prepared[Path(entry["path"])]
                copy_checked(backups / entry["path"], restore, entry["before"])
                os.replace(restore, destination)
        raise
    finally:
        for path in prepared.values():
            path.unlink(missing_ok=True)
    print(f"Installed and verified {len(manifest)} files. Originals: {backups}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--game", type=Path, default=GAME)
    args = parser.parse_args()
    apply(args.payload.resolve(), args.game.resolve(), args.receipt.resolve())

