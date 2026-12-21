"""Offline key initialization. The service only needs config.json, never the bearer files."""

import argparse
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from jwcrypto import jwk

from app.config import settings


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Keys:
    storage: Fernet
    transport: jwk.JWK
    admin_hash: str
    provision_hash: str


@lru_cache(maxsize=1)
def load_keys(path: Path) -> Keys:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Keys(
        Fernet(data["storage"]), jwk.JWK(**data["transport"]), data["admin_hash"], data["provision_hash"]
    )


def initialize(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    admin = secrets.token_urlsafe(32)
    provision = secrets.token_urlsafe(32)
    files = {
        path.with_name("admin.token"): admin,
        path.with_name("provision.token"): provision,
        path: json.dumps(
            {
                "storage": Fernet.generate_key().decode(),
                "transport": jwk.JWK.generate(kty="RSA", size=3072).export(as_dict=True),
                "admin_hash": digest(admin),
                "provision_hash": digest(provision),
            }
        ),
    }
    if len(files) != 3 or any(f.exists() for f in files):
        raise SystemExit("密钥或令牌文件已存在，拒绝覆盖")
    for dest, content in files.items():
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(content + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "migrate-legacy"])
    args = parser.parse_args()
    path = settings.config_key_file.resolve()
    if path.is_relative_to(settings.storage_path):
        raise SystemExit("密钥不能保存在公开的 STORAGE_DIR 下")
    if args.command == "init":
        initialize(path)
        print(f"已在 {path.parent} 创建密钥及 admin.token、provision.token")
    else:
        from app.database import Base, SessionLocal, engine
        from app.services.variables import migrate_legacy

        Base.metadata.create_all(engine)
        with SessionLocal.begin() as db:
            count = migrate_legacy(db, load_keys(path).storage)
        print(f"已加密迁移 {count} 条旧变量")
