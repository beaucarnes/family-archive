#!/usr/bin/env python3
"""
Pull or push a single family's isolated archive data to/from Firebase Storage.
Uses ONLY Python's standard library (zero pip installs required).

Credentials are loaded from `.env` in the repo root (or environment variables):
  FAMILY_SLUG=nielda
  FAMILY_EMAIL=nielda@family.carnes.cc
  FAMILY_PASSWORD=<your-password>

Server-side Firebase Storage Security Rules enforce that each account can ONLY
write inside `families/<slug>/**` (and read `families/<slug>/**` even when
read-password protection is enabled for that family).

Usage:
  python3 sync_family.py pull    # Download your family's live data locally into public/families/<slug>/
  python3 sync_family.py push    # Upload your local public/families/<slug>/ data live to family.carnes.cc/<slug>
"""
import argparse
import concurrent.futures
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_API_KEY = "AIzaSyAfSl6LS4N70B1-Sihi5uwQAfdGcMiZDsI"
DEFAULT_BUCKET = "personal-crm-632ec.firebasestorage.app"


def load_env(env_path: Path):
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


def sign_in(api_key: str, email: str, password: str) -> str:
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={api_key}"
    payload = json.dumps({"email": email, "password": password, "returnSecureToken": True}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode())
            return data["idToken"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Firebase Auth sign-in failed ({e.code}): {e.read().decode()}")


def list_remote_objects(bucket: str, prefix: str, id_token: str | None = None) -> dict:
    """Returns {object_name: size_int} for all objects under prefix."""
    out = {}
    page_token = None
    headers = {"Authorization": f"Bearer {id_token}"} if id_token else {}
    while True:
        qs = {"prefix": prefix}
        if page_token:
            qs["pageToken"] = page_token
        url = f"https://firebasestorage.googleapis.com/v0/b/{bucket}/o?{urllib.parse.urlencode(qs)}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode())
        for item in data.get("items", []):
            out[item["name"]] = int(item.get("size", -1))
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return out


def upload_file(bucket: str, id_token: str, obj_name: str, local_path: Path, content_type: str):
    encoded = urllib.parse.quote(obj_name, safe="")
    url = f"https://firebasestorage.googleapis.com/v0/b/{bucket}/o?uploadType=media&name={encoded}"
    data = local_path.read_bytes()
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {id_token}",
            "Content-Type": content_type,
        },
    )
    with urllib.request.urlopen(req) as resp:
        return resp.status


def download_file(bucket: str, obj_name: str, local_path: Path, id_token: str | None = None):
    encoded = urllib.parse.quote(obj_name, safe="")
    url = f"https://firebasestorage.googleapis.com/v0/b/{bucket}/o/{encoded}?alt=media"
    headers = {"Authorization": f"Bearer {id_token}"} if id_token else {}
    req = urllib.request.Request(url, headers=headers)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req) as resp:
        local_path.write_bytes(resp.read())


def cmd_pull(slug: str, bucket: str, api_key: str, email: str = "", password: str = ""):
    token = None
    if email and password:
        print(f"Signing in as {email} ...")
        token = sign_in(api_key, email, password)
    prefix = f"families/{slug}/"
    local_dir = ROOT / "public" / "families" / slug
    local_dir.mkdir(parents=True, exist_ok=True)
    try:
        remote = list_remote_objects(bucket, prefix, id_token=token)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) and not token:
            raise SystemExit(
                f"Archive '{slug}' is password-protected ({e.code}). "
                "Set FAMILY_EMAIL and FAMILY_PASSWORD in .env (or pass --email/--password) to pull."
            )
        raise
    if not remote:
        print(f"No remote files found under {prefix}")
        return
    tasks = []
    for name, rsize in remote.items():
        rel = name[len(prefix):]
        dst = local_dir / rel
        if rel.startswith("Archive/") and dst.exists() and dst.stat().st_size == rsize:
            continue
        tasks.append((name, dst))
    print(f"Pulling {len(tasks)} of {len(remote)} files for '{slug}' -> {local_dir} ...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(download_file, bucket, name, dst, token) for name, dst in tasks]
        for f in concurrent.futures.as_completed(futs):
            f.result()
    print(f"Done! Preview locally with: python3 serve_local.py  ->  http://localhost:8765/{slug}")


def cmd_push(slug: str, bucket: str, api_key: str, email: str, password: str, force: bool = False):
    local_dir = ROOT / "public" / "families" / slug
    if not (local_dir / "config.json").exists() or not (local_dir / "family.sqlite").exists():
        raise SystemExit(f"Missing config.json or family.sqlite in {local_dir}")

    print(f"Signing in as {email} ...")
    token = sign_in(api_key, email, password)
    prefix = f"families/{slug}/"
    remote = {} if force else list_remote_objects(bucket, prefix, id_token=token)

    to_upload = [
        (prefix + "config.json", local_dir / "config.json", "application/json"),
        (prefix + "family.sqlite", local_dir / "family.sqlite", "application/octet-stream"),
    ]
    arch_dir = local_dir / "Archive"
    skipped = 0
    if arch_dir.exists():
        for f in sorted(arch_dir.glob("*")):
            if not f.is_file():
                continue
            obj = prefix + "Archive/" + f.name
            if not force and remote.get(obj) == f.stat().st_size:
                skipped += 1
                continue
            ct = "image/jpeg" if f.suffix.lower() in (".jpg", ".jpeg") else "image/png" if f.suffix.lower() == ".png" else "application/octet-stream"
            to_upload.append((obj, f, ct))

    print(f"Uploading {len(to_upload)} file(s) for '{slug}' ({skipped} unchanged images skipped) ...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(upload_file, bucket, token, obj, lp, ct): obj for obj, lp, ct in to_upload}
        for fut in concurrent.futures.as_completed(futs):
            obj = futs[fut]
            try:
                fut.result()
            except urllib.error.HTTPError as e:
                raise SystemExit(f"Upload failed for {obj} ({e.code}): {e.read().decode()}")

    print(f"Live! Visit https://family.carnes.cc/{slug}")


def main():
    load_env(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Pull/push a single family archive to Firebase Storage.")
    ap.add_argument("action", choices=["pull", "push"])
    ap.add_argument("--slug", default=os.environ.get("FAMILY_SLUG", ""))
    ap.add_argument("--email", default=os.environ.get("FAMILY_EMAIL", ""))
    ap.add_argument("--password", default=os.environ.get("FAMILY_PASSWORD", ""))
    ap.add_argument("--force", action="store_true", help="Re-upload all Archive images even if size matches")
    args = ap.parse_args()

    slug = args.slug.strip().lower()
    if not slug:
        raise SystemExit("Set FAMILY_SLUG in .env or pass --slug <name>")

    bucket = os.environ.get("FIREBASE_BUCKET", DEFAULT_BUCKET)
    api_key = os.environ.get("FIREBASE_API_KEY", DEFAULT_API_KEY)

    if args.action == "pull":
        cmd_pull(slug, bucket, api_key, email=args.email, password=args.password)
    else:
        if not args.email or not args.password:
            raise SystemExit("Set FAMILY_EMAIL and FAMILY_PASSWORD in .env (or pass --email/--password)")
        cmd_push(slug, bucket, api_key, args.email, args.password, force=args.force)


if __name__ == "__main__":
    main()
