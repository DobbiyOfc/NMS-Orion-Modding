"""Ed25519 package signing and verification commands (keygen, sign, verify)."""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

from sdk.cli import ed25519


def _canonical_package_digest(entries: dict[str, bytes], manifest: dict) -> bytes:
    """Compute canonical SHA-256 digest over manifest (excluding signature fields) + all archive entries."""
    clean_manifest = {k: v for k, v in manifest.items() if k not in ("signature", "publisher_pubkey")}
    h = hashlib.sha256()
    h.update(json.dumps(clean_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    for name in sorted(entries.keys()):
        if name == "manifest.json":
            continue
        h.update(b"\x00")
        h.update(name.encode("utf-8"))
        h.update(b"\x00")
        h.update(hashlib.sha256(entries[name]).digest())
    return h.digest()


def _read_orionmod(pkg_path: Path) -> tuple[dict[str, bytes], dict]:
    if not pkg_path.exists():
        raise FileNotFoundError(f"Package not found: {pkg_path}")
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(pkg_path, "r") as zf:
        for info in zf.infolist():
            entries[info.filename] = zf.read(info.filename)
    if "manifest.json" not in entries:
        raise ValueError(f"Package missing manifest.json: {pkg_path}")
    manifest = json.loads(entries["manifest.json"].decode("utf-8"))
    return entries, manifest


def cmd_keygen(args) -> int:
    out_prefix = Path(args.out)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    priv_path = Path(f"{out_prefix}.key")
    pub_path = Path(f"{out_prefix}.pub")

    sk, pk = ed25519.generate_keypair()
    priv_path.write_text(
        json.dumps({"algorithm": "ed25519", "private_seed_hex": sk.hex(), "public_key_hex": pk.hex()}, indent=2) + "\n",
        encoding="utf-8",
    )
    pub_path.write_text(
        json.dumps({"algorithm": "ed25519", "public_key_hex": pk.hex()}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[orion keygen] Private key: {priv_path}")
    print(f"[orion keygen] Public key:  {pub_path}")
    return 0


def cmd_sign(args) -> int:
    pkg_path = Path(args.package)
    key_path = Path(args.key)
    try:
        key_data = json.loads(key_path.read_text(encoding="utf-8"))
        sk = bytes.fromhex(key_data["private_seed_hex"])
        pk = ed25519.public_key_from_seed(sk)
        entries, manifest = _read_orionmod(pkg_path)
    except Exception as exc:
        print(f"[orion sign] ERROR: {exc}", file=sys.stderr)
        return 1

    digest = _canonical_package_digest(entries, manifest)
    sig = ed25519.sign(sk, digest)

    manifest["publisher_pubkey"] = pk.hex()
    manifest["signature"] = sig.hex()
    entries["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")

    with zipfile.ZipFile(pkg_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(entries.keys()):
            zf.writestr(name, entries[name])

    print(f"[orion sign] Signed {pkg_path.name} (pubkey={pk.hex()[:16]}...)")
    return 0


def cmd_verify(args) -> int:
    pkg_path = Path(args.package)
    try:
        entries, manifest = _read_orionmod(pkg_path)
    except Exception as exc:
        print(f"[orion verify] ERROR: {exc}", file=sys.stderr)
        return 1

    pub_hex = manifest.get("publisher_pubkey")
    sig_hex = manifest.get("signature")
    if not isinstance(pub_hex, str) or not isinstance(sig_hex, str):
        print(f"[orion verify] UNSIGNED: {pkg_path.name} has no Ed25519 signature", file=sys.stderr)
        return 2

    # Check sha256_tree if present
    sha_tree = manifest.get("sha256_tree")
    if isinstance(sha_tree, dict):
        for rel, expected_hex in sha_tree.items():
            if rel not in entries:
                print(f"[orion verify] TAMPERED: missing entry '{rel}'", file=sys.stderr)
                return 3
            actual_hex = hashlib.sha256(entries[rel]).hexdigest()
            if actual_hex.lower() != str(expected_hex).lower():
                print(f"[orion verify] TAMPERED: SHA-256 mismatch for '{rel}'", file=sys.stderr)
                return 3

    try:
        pk = bytes.fromhex(pub_hex)
        sig = bytes.fromhex(sig_hex)
    except ValueError:
        print(f"[orion verify] INVALID: malformed hex signature/pubkey", file=sys.stderr)
        return 3

    if args.pubkey:
        expected_pub = Path(args.pubkey)
        if expected_pub.exists():
            expected_hex = json.loads(expected_pub.read_text(encoding="utf-8")).get("public_key_hex", "")
        else:
            expected_hex = args.pubkey
        if pub_hex.lower() != expected_hex.lower():
            print(f"[orion verify] UNTRUSTED: publisher key mismatch", file=sys.stderr)
            return 4

    digest = _canonical_package_digest(entries, manifest)
    if not ed25519.verify(pk, digest, sig):
        print(f"[orion verify] TAMPERED: Ed25519 signature verification failed for {pkg_path.name}", file=sys.stderr)
        return 3

    print(f"[orion verify] VERIFIED: {pkg_path.name} (publisher={pub_hex[:16]}...)")
    return 0
