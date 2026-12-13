"""Local persistent dataset registry and protected upload artifacts."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
STORAGE = ROOT / "data" / "private"
DB_PATH = STORAGE / "baisket.db"


def _connect():
    STORAGE.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS datasets (
            id INTEGER PRIMARY KEY,
            owner TEXT NOT NULL,
            business_key TEXT NOT NULL,
            dataset_type TEXT NOT NULL CHECK(dataset_type IN ('SALES','INVENTORY')),
            name TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('APPROVED','ARCHIVED')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dataset_versions (
            id INTEGER PRIMARY KEY,
            dataset_id INTEGER NOT NULL REFERENCES datasets(id),
            version INTEGER NOT NULL,
            source_name TEXT NOT NULL,
            source_path TEXT NOT NULL,
            cleaned_path TEXT NOT NULL,
            checksum TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(dataset_id, version)
        );
        CREATE TABLE IF NOT EXISTS compatibility_rules (
            id INTEGER PRIMARY KEY,
            owner TEXT NOT NULL,
            first_product TEXT NOT NULL,
            second_product TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('COMPATIBLE','INCOMPATIBLE')),
            rationale TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS accounts (
            email TEXT PRIMARY KEY,
            display_name TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Admin','User')),
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS system_datasets (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            dataset_type TEXT NOT NULL CHECK(dataset_type IN ('SALES','INVENTORY')),
            status TEXT NOT NULL,
            active_version INTEGER,
            user_guide INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS system_dataset_versions (
            id INTEGER PRIMARY KEY,
            dataset_id INTEGER NOT NULL REFERENCES system_datasets(id),
            version INTEGER NOT NULL,
            lifecycle TEXT NOT NULL,
            source_name TEXT NOT NULL,
            source_path TEXT NOT NULL,
            cleaned_path TEXT NOT NULL,
            checksum TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            review_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(dataset_id, version)
        );
        CREATE TABLE IF NOT EXISTS system_dataset_lifecycle_history (
            id INTEGER PRIMARY KEY,
            dataset_id INTEGER NOT NULL,
            version INTEGER NOT NULL,
            state TEXT NOT NULL,
            actor TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS model_configurations (
            name TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_model_preferences (
            owner TEXT NOT NULL REFERENCES accounts(email),
            name TEXT NOT NULL CHECK(name IN ('apriori','kmeans','dbscan')),
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner,name)
        );
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL,
            event TEXT NOT NULL,
            entity TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    account_columns = {row["name"] for row in connection.execute("PRAGMA table_info(accounts)")}
    if "display_name" not in account_columns:
        connection.execute("ALTER TABLE accounts ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
    system_columns = {row["name"] for row in connection.execute("PRAGMA table_info(system_datasets)")}
    if "user_guide" not in system_columns:
        connection.execute("ALTER TABLE system_datasets ADD COLUMN user_guide INTEGER NOT NULL DEFAULT 0")
    admin = connection.execute("SELECT email FROM accounts WHERE role='Admin'").fetchone()
    if admin is None:
        connection.execute(
            "INSERT INTO accounts(email,display_name,password_hash,role,active,created_at) VALUES(?,?,?,?,?,?)",
            ("admin@baisket.local", "Administrator", _hash_password("Admin123!"), "Admin", 1, datetime.now(timezone.utc).isoformat()),
        )
    user = connection.execute("SELECT email FROM accounts WHERE email='user@baisket.local'").fetchone()
    if user is None:
        connection.execute(
            "INSERT INTO accounts(email,display_name,password_hash,role,active,created_at) VALUES(?,?,?,?,?,?)",
            ("user@baisket.local", "Demo User", _hash_password("User123!"), "User", 1, datetime.now(timezone.utc).isoformat()),
        )
    source = ROOT / "data" / "olist_sales.csv"
    olist = connection.execute("SELECT id FROM system_datasets WHERE name='Olist Brazilian e-commerce dataset'").fetchone()
    if olist is None:
        now = datetime.now(timezone.utc).isoformat()
        cursor = connection.execute(
            "INSERT INTO system_datasets(name,dataset_type,status,active_version,created_at) VALUES(?,?,?,?,?)",
            ("Olist Brazilian e-commerce dataset", "SALES", "Active", 1, now),
        )
        system_id = cursor.lastrowid
        checksum = hashlib.sha256(source.read_bytes()).hexdigest() if source.exists() else ""
        connection.execute(
            "INSERT INTO system_dataset_versions(dataset_id,version,lifecycle,source_name,source_path,cleaned_path,checksum,validation_json,review_note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (system_id, 1, "Active", "olist_sales.csv", str(source), str(source), checksum, json.dumps({"source": "prepared Olist data"}), "System seed", now),
        )
    synthetic = connection.execute("SELECT id FROM system_datasets WHERE name='Built-in synthetic sample'").fetchone()
    synthetic_status = "Archived" if source.exists() else "Active"
    synthetic_active_version = None if source.exists() else 1
    if synthetic is None:
        synthetic_id = connection.execute(
            "INSERT INTO system_datasets(name,dataset_type,status,active_version,user_guide,created_at) VALUES(?,?,?,?,?,?)",
            ("Built-in synthetic sample", "SALES", synthetic_status, synthetic_active_version, 1, datetime.now(timezone.utc).isoformat()),
        ).lastrowid
    else:
        synthetic_id = synthetic["id"]
    synthetic_versions = connection.execute("SELECT COUNT(*) AS value FROM system_dataset_versions WHERE dataset_id=?", (synthetic_id,)).fetchone()["value"]
    if synthetic_versions == 0:
        from src.sample_data import load_sales
        sample = load_sales()
        folder = STORAGE / "system" / f"dataset_{synthetic_id}" / "version_1"
        folder.mkdir(parents=True, exist_ok=True)
        sample_path = folder / "synthetic_sample.csv"
        sample.to_csv(sample_path, index=False)
        sample_bytes = sample_path.read_bytes()
        checksum = hashlib.sha256(sample_bytes).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        connection.execute("UPDATE system_datasets SET user_guide=1 WHERE id=?", (synthetic_id,))
        connection.execute(
            "INSERT INTO system_dataset_versions(dataset_id,version,lifecycle,source_name,source_path,cleaned_path,checksum,validation_json,review_note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (synthetic_id, 1, synthetic_status, "synthetic_sample.csv", str(sample_path), str(sample_path), checksum, json.dumps({"source": "generated synthetic fixture", "input_rows": len(sample), "retained_rows": len(sample), "quality_score": 100}), "Built-in deterministic sample", now),
        )
        connection.execute("INSERT INTO system_dataset_lifecycle_history(dataset_id,version,state,actor,note,created_at) VALUES(?,?,?,?,?,?)", (synthetic_id, 1, synthetic_status, "system", "Built-in test fixture", now))
    return connection


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return secrets.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def authenticate_account(email: str, password: str):
    email = (email or "").strip().casefold()
    with _connect() as connection:
        row = connection.execute("SELECT email,display_name,password_hash,role,active FROM accounts WHERE email=?", (email,)).fetchone()
    if not row or not row["active"] or not _verify_password(password or "", row["password_hash"]):
        return None
    return {"email": row["email"], "display_name": row["display_name"] or row["email"], "role": row["role"]}


def account_authorization(email: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute("SELECT role,active FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
    return {"role": row["role"], "active": bool(row["active"])} if row else None


def create_user_account(email: str, password: str, actor: str = "admin") -> None:
    email = (email or "").strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address.")
    if len(password or "") < 8:
        raise ValueError("Password must be at least 8 characters.")
    with _connect() as connection:
        try:
            connection.execute(
                "INSERT INTO accounts(email,display_name,password_hash,role,active,created_at) VALUES(?,?,?,?,?,?)",
                (email, email.split("@")[0], _hash_password(password), "User", 1, datetime.now(timezone.utc).isoformat()),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("An account with that email already exists.") from error
    log_activity(actor, "account_created", email, {"role": "User"})


def list_accounts() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute("SELECT email,display_name,role,active,created_at FROM accounts ORDER BY role DESC,email").fetchall()
    return [dict(row) for row in rows]


def set_account_active(email: str, active: bool, actor: str = "admin") -> None:
    with _connect() as connection:
        row = connection.execute("SELECT role FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        if row["role"] == "Admin":
            raise ValueError("The sole Admin account cannot be deactivated.")
        connection.execute("UPDATE accounts SET active=? WHERE email=?", (int(active), (email or "").strip().casefold()))
    log_activity(actor, "account_activation" if active else "account_deactivation", (email or "").strip().casefold())


def set_account_role(email: str, role: str, actor: str = "admin") -> None:
    email = (email or "").strip().casefold()
    if role not in {"Admin", "User"}:
        raise ValueError("Unknown account role.")
    with _connect() as connection:
        row = connection.execute("SELECT role FROM accounts WHERE email=?", (email,)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        if row["role"] == "Admin" and role != "Admin":
            raise ValueError("The sole Admin account cannot be demoted.")
        if role == "Admin":
            other = connection.execute("SELECT email FROM accounts WHERE role='Admin' AND email<>?", (email,)).fetchone()
            if other:
                connection.execute("UPDATE accounts SET role='User' WHERE email=?", (other["email"],))
        connection.execute("UPDATE accounts SET role=? WHERE email=?", (role, email))
    log_activity(actor, "role_change", email, {"role": role})


def account_profile(email: str) -> dict:
    with _connect() as connection:
        row = connection.execute("SELECT email,display_name,role FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
    if not row:
        raise ValueError("Account not found.")
    return dict(row)


def update_display_name(email: str, display_name: str) -> None:
    display_name = " ".join((display_name or "").strip().split())
    if not display_name or len(display_name) > 80:
        raise ValueError("Display name must contain 1 to 80 characters.")
    with _connect() as connection:
        connection.execute("UPDATE accounts SET display_name=? WHERE email=?", (display_name, (email or "").strip().casefold()))
    log_activity((email or "").strip().casefold(), "profile_change", "account", {"field": "display_name"})


def change_password(email: str, current_password: str, new_password: str) -> None:
    if len(new_password or "") < 8:
        raise ValueError("New password must be at least 8 characters.")
    with _connect() as connection:
        row = connection.execute("SELECT password_hash FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
        if not row or not _verify_password(current_password or "", row["password_hash"]):
            raise ValueError("Current password is incorrect.")
        connection.execute("UPDATE accounts SET password_hash=? WHERE email=?", (_hash_password(new_password), (email or "").strip().casefold()))
    log_activity((email or "").strip().casefold(), "password_change", "account")


def delete_dataset_version(owner: str, dataset_id: int, version: int) -> None:
    owner = (owner or "").strip().casefold()
    with _connect() as connection:
        row = connection.execute(
            "SELECT v.source_path,v.cleaned_path FROM dataset_versions v JOIN datasets d ON d.id=v.dataset_id WHERE d.owner=? AND v.dataset_id=? AND v.version=?",
            (owner, int(dataset_id), int(version)),
        ).fetchone()
        if not row:
            raise ValueError("Dataset version not found.")
        paths = [Path(row["source_path"]).resolve(), Path(row["cleaned_path"]).resolve()]
        root = STORAGE.resolve()
        if any(root not in path.parents for path in paths):
            raise ValueError("Dataset artifact is outside protected storage.")
        folder = paths[0].parent
        connection.execute("DELETE FROM dataset_versions WHERE dataset_id=? AND version=?", (int(dataset_id), int(version)))
        remaining = connection.execute("SELECT COUNT(*) AS count FROM dataset_versions WHERE dataset_id=?", (int(dataset_id),)).fetchone()["count"]
        if not remaining:
            connection.execute("DELETE FROM datasets WHERE id=?", (int(dataset_id),))
    if folder.exists() and root in folder.resolve().parents:
        shutil.rmtree(folder)
    log_activity(owner, "dataset_deletion", f"dataset:{dataset_id}:v{version}")


def save_dataset_version(owner: str, dataset_type: str, name: str, source_bytes: bytes,
                         cleaned: pd.DataFrame, validation: dict) -> dict:
    """Persist an immutable source and cleaned version, returning safe metadata."""
    if dataset_type not in {"SALES", "INVENTORY"}:
        raise ValueError("Unknown dataset type.")
    owner = (owner or "anonymous").strip().casefold()
    business_key = owner
    checksum = hashlib.sha256(source_bytes).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with _connect() as connection:
        existing = connection.execute(
            "SELECT id FROM datasets WHERE owner=? AND business_key=? AND dataset_type=? AND name=?",
            (owner, business_key, dataset_type, name),
        ).fetchone()
        if existing:
            dataset_id = existing["id"]
            version = connection.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 AS next_version FROM dataset_versions WHERE dataset_id=?",
                (dataset_id,),
            ).fetchone()["next_version"]
        else:
            cursor = connection.execute(
                "INSERT INTO datasets(owner,business_key,dataset_type,name,status,created_at) VALUES(?,?,?,?,?,?)",
                (owner, business_key, dataset_type, name, "APPROVED", stamp),
            )
            dataset_id, version = cursor.lastrowid, 1
        folder = STORAGE / owner.replace("@", "_at_") / f"dataset_{dataset_id}" / f"version_{version}"
        folder.mkdir(parents=True, exist_ok=True)
        source_path = folder / "source.csv"
        cleaned_path = folder / "cleaned.csv"
        source_path.write_bytes(source_bytes)
        cleaned.to_csv(cleaned_path, index=False)
        connection.execute(
            "INSERT INTO dataset_versions(dataset_id,version,source_name,source_path,cleaned_path,checksum,validation_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (dataset_id, version, name, str(source_path), str(cleaned_path), checksum, json.dumps(validation), stamp),
        )
    log_activity(owner, "upload", f"dataset:{dataset_id}:v{version}", {"dataset_type": dataset_type, "checksum": checksum})
    return {"dataset_id": dataset_id, "version": version, "checksum": checksum, "status": "APPROVED"}


def list_dataset_versions(owner: str) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT d.id,d.name,d.dataset_type,d.status,v.version,v.source_name,v.checksum,v.validation_json,v.created_at "
            "FROM datasets d JOIN dataset_versions v ON v.dataset_id=d.id WHERE d.owner=? ORDER BY v.created_at DESC",
            ((owner or "").strip().casefold(),),
        ).fetchall()
    return [dict(row) for row in rows]


def save_compatibility_rule(owner: str, first_product: str, second_product: str,
                            decision: str, rationale: str) -> None:
    if decision not in {"COMPATIBLE", "INCOMPATIBLE"} or not rationale.strip():
        raise ValueError("A decision and rationale are required.")
    with _connect() as connection:
        connection.execute(
            "INSERT INTO compatibility_rules(owner,first_product,second_product,decision,rationale,created_at) VALUES(?,?,?,?,?,?)",
            ((owner or "").strip().casefold(), first_product, second_product, decision, rationale.strip(), datetime.now(timezone.utc).isoformat()),
        )
    log_activity(owner, "compatibility_rule_change", "compatibility", {"decision": decision, "product_pair": [first_product, second_product]})


def list_compatibility_rules(owner: str) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT first_product,second_product,decision,rationale,created_at FROM compatibility_rules WHERE owner=? ORDER BY created_at DESC",
            ((owner or "").strip().casefold(),),
        ).fetchall()
    return [dict(row) for row in rows]


def list_all_compatibility_rules() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute("SELECT owner,first_product,second_product,decision,rationale,created_at FROM compatibility_rules ORDER BY created_at DESC").fetchall()
    return [dict(row) for row in rows]


LIFECYCLE_STATES = ("Uploaded", "Processing", "Validation Failed", "Needs Review", "Ready for Approval", "Active", "Archived")


def log_activity(actor: str, event: str, entity: str, metadata: dict | None = None) -> None:
    safe = {key: value for key, value in (metadata or {}).items() if key not in {"password", "password_hash", "token", "transaction_data"}}
    with _connect() as connection:
        connection.execute(
            "INSERT INTO activity_logs(actor,event,entity,metadata_json,created_at) VALUES(?,?,?,?,?)",
            ((actor or "system"), event, entity, json.dumps(safe, default=str), datetime.now(timezone.utc).isoformat()),
        )


def system_overview() -> dict:
    with _connect() as connection:
        return {
            "users": connection.execute("SELECT COUNT(*) AS value FROM accounts").fetchone()["value"],
            "datasets": connection.execute("SELECT (SELECT COUNT(*) FROM system_datasets) + (SELECT COUNT(*) FROM datasets) AS value").fetchone()["value"],
            "versions": connection.execute("SELECT (SELECT COUNT(*) FROM system_dataset_versions) + (SELECT COUNT(*) FROM dataset_versions) AS value").fetchone()["value"],
            "system_datasets": connection.execute("SELECT COUNT(*) AS value FROM system_datasets").fetchone()["value"],
            "activity": connection.execute("SELECT COUNT(*) AS value FROM activity_logs").fetchone()["value"],
        }


def list_system_datasets() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT d.id,d.name,d.dataset_type,d.status,d.active_version,d.user_guide,d.created_at,v.version,v.lifecycle,v.source_name,v.source_path,v.cleaned_path,v.checksum,v.validation_json,v.review_note,v.created_at AS version_created_at "
            "FROM system_datasets d LEFT JOIN system_dataset_versions v ON v.dataset_id=d.id ORDER BY d.name,v.version DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def active_system_dataset(dataset_type: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT d.id,d.name,d.dataset_type,d.active_version,v.cleaned_path,v.source_path,v.checksum,v.lifecycle "
            "FROM system_datasets d JOIN system_dataset_versions v ON v.dataset_id=d.id AND v.version=d.active_version "
            "WHERE d.dataset_type=? AND d.status='Active' AND v.lifecycle='Active' ORDER BY d.id DESC LIMIT 1",
            (dataset_type,),
        ).fetchone()
    return dict(row) if row else None


def save_system_dataset_version(actor: str, dataset_name: str, dataset_type: str, source_name: str,
                                source_bytes: bytes, cleaned: pd.DataFrame, validation: dict, user_guide: bool = False) -> dict:
    if dataset_type not in {"SALES", "INVENTORY"}:
        raise ValueError("Unknown system dataset type.")
    if not dataset_name.strip():
        raise ValueError("Dataset name is required.")
    checksum = hashlib.sha256(source_bytes).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        row = connection.execute("SELECT id FROM system_datasets WHERE name=?", (dataset_name.strip(),)).fetchone()
        if row:
            dataset_id = row["id"]
            version = connection.execute("SELECT COALESCE(MAX(version),0)+1 AS value FROM system_dataset_versions WHERE dataset_id=?", (dataset_id,)).fetchone()["value"]
        else:
            dataset_id = connection.execute(
                "INSERT INTO system_datasets(name,dataset_type,status,active_version,user_guide,created_at) VALUES(?,?,?,?,?,?)",
                (dataset_name.strip(), dataset_type, "Needs Review", None, int(user_guide), now),
            ).lastrowid
            version = 1
        folder = STORAGE / "system" / f"dataset_{dataset_id}" / f"version_{version}"
        folder.mkdir(parents=True, exist_ok=True)
        source_path, cleaned_path = folder / "source.csv", folder / "cleaned.csv"
        source_path.write_bytes(source_bytes)
        cleaned.to_csv(cleaned_path, index=False)
        connection.execute(
            "INSERT INTO system_dataset_versions(dataset_id,version,lifecycle,source_name,source_path,cleaned_path,checksum,validation_json,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (dataset_id, version, "Needs Review", source_name, str(source_path), str(cleaned_path), checksum, json.dumps(validation, default=str), now),
        )
        connection.execute("UPDATE system_datasets SET status=CASE WHEN active_version IS NULL THEN 'Needs Review' ELSE status END,user_guide=? WHERE id=?", (int(user_guide), dataset_id))
        for state in ("Uploaded", "Processing", "Needs Review"):
            connection.execute("INSERT INTO system_dataset_lifecycle_history(dataset_id,version,state,actor,note,created_at) VALUES(?,?,?,?,?,?)", (dataset_id, version, state, actor, "", now))
    log_activity(actor, "upload", f"system_dataset:{dataset_id}", {"dataset_type": dataset_type, "version": version, "checksum": checksum})
    return {"dataset_id": dataset_id, "version": version, "checksum": checksum, "lifecycle": "Needs Review"}


def list_user_dataset_guides() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT d.name,d.dataset_type,d.active_version,v.source_name,v.cleaned_path,v.checksum,v.validation_json "
            "FROM system_datasets d JOIN system_dataset_versions v ON v.dataset_id=d.id AND v.version=d.active_version "
            "WHERE d.user_guide=1 AND d.status='Active' AND v.lifecycle='Active' ORDER BY d.name"
        ).fetchall()
    safe_root = (STORAGE / "system").resolve()
    result = []
    for row in rows:
        item = dict(row)
        file_path = Path(item["cleaned_path"]).resolve()
        if safe_root in file_path.parents and file_path.is_file():
            item["content"] = file_path.read_bytes()
            result.append(item)
    return result


def update_system_version_lifecycle(actor: str, dataset_id: int, version: int, lifecycle: str, note: str = "") -> None:
    if lifecycle not in LIFECYCLE_STATES:
        raise ValueError("Invalid dataset lifecycle state.")
    with _connect() as connection:
        row = connection.execute("SELECT id FROM system_dataset_versions WHERE dataset_id=? AND version=?", (dataset_id, version)).fetchone()
        if not row:
            raise ValueError("System dataset version not found.")
        connection.execute("UPDATE system_dataset_versions SET lifecycle=?,review_note=? WHERE dataset_id=? AND version=?", (lifecycle, note.strip(), dataset_id, version))
        connection.execute("INSERT INTO system_dataset_lifecycle_history(dataset_id,version,state,actor,note,created_at) VALUES(?,?,?,?,?,?)", (dataset_id, version, lifecycle, actor, note.strip(), datetime.now(timezone.utc).isoformat()))
        if lifecycle == "Active":
            dataset_type = connection.execute("SELECT dataset_type FROM system_datasets WHERE id=?", (dataset_id,)).fetchone()["dataset_type"]
            prior_active = connection.execute("SELECT dataset_id,version FROM system_dataset_versions WHERE lifecycle='Active' AND dataset_id IN (SELECT id FROM system_datasets WHERE dataset_type=?) AND NOT (dataset_id=? AND version=?)", (dataset_type, dataset_id, version)).fetchall()
            connection.execute("UPDATE system_dataset_versions SET lifecycle='Archived' WHERE lifecycle='Active' AND dataset_id IN (SELECT id FROM system_datasets WHERE dataset_type=?) AND NOT (dataset_id=? AND version=?)", (dataset_type, dataset_id, version))
            connection.execute("UPDATE system_datasets SET status='Archived' WHERE dataset_type=? AND id<>? AND status='Active'", (dataset_type, dataset_id))
            connection.execute("UPDATE system_datasets SET status='Active',active_version=? WHERE id=?", (version, dataset_id))
            connection.execute("UPDATE system_dataset_versions SET lifecycle='Archived' WHERE dataset_id=? AND version<>? AND lifecycle='Active'", (dataset_id, version))
            stamp = datetime.now(timezone.utc).isoformat()
            for previous in prior_active:
                connection.execute("INSERT INTO system_dataset_lifecycle_history(dataset_id,version,state,actor,note,created_at) VALUES(?,?,?,?,?,?)", (previous["dataset_id"], previous["version"], "Archived", actor, "Replaced by an activated version", stamp))
        elif lifecycle == "Archived":
            connection.execute("UPDATE system_datasets SET status='Archived' WHERE id=? AND active_version=?", (dataset_id, version))
    log_activity(actor, lifecycle.lower().replace(" ", "_"), f"system_dataset:{dataset_id}:v{version}", {"note": note})


def system_dataset_lifecycle_history(dataset_id: int, version: int) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute("SELECT state,actor,note,created_at FROM system_dataset_lifecycle_history WHERE dataset_id=? AND version=? ORDER BY id", (dataset_id, version)).fetchall()
    return [dict(row) for row in rows]


def get_model_configurations() -> dict:
    defaults = {
        "apriori": {"min_support": 0.05, "min_confidence": 0.30, "min_lift": 1.0, "max_itemset_length": 4},
        "kmeans": {"clusters": 3, "seed": 42},
        "dbscan": {"eps": 1.0, "min_samples": 2},
        "cleaning": {"duplicate_policy": "Remove exact duplicates", "financial_policy": "Gross (quantity × price)", "date_policy": "Keep missing dates as unknown", "required_fields": []},
        "compatibility": {"match_case_sensitive": False, "require_all_known": False, "attributes": ["connector_type", "voltage", "operating_system"]},
    }
    with _connect() as connection:
        rows = connection.execute("SELECT name,value_json FROM model_configurations").fetchall()
    for row in rows:
        defaults[row["name"]] = json.loads(row["value_json"])
    return defaults


def save_model_configuration(actor: str, name: str, value: dict) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO model_configurations(name,value_json,updated_by,updated_at) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET value_json=excluded.value_json,updated_by=excluded.updated_by,updated_at=excluded.updated_at",
            (name, json.dumps(value), actor, datetime.now(timezone.utc).isoformat()),
        )
    log_activity(actor, "configuration_change", f"model:{name}", {"keys": list(value)})


def get_user_model_preferences(owner: str) -> dict:
    owner = (owner or "").strip().casefold()
    result = {"apriori": {}, "kmeans": {}, "dbscan": {}}
    with _connect() as connection:
        rows = connection.execute("SELECT name,value_json FROM user_model_preferences WHERE owner=?", (owner,)).fetchall()
    for row in rows:
        result[row["name"]] = json.loads(row["value_json"])
    return result


def save_user_model_preferences(owner: str, name: str, value: dict | None) -> None:
    owner = (owner or "").strip().casefold()
    allowed = {
        "apriori": {"min_support", "min_confidence", "min_lift", "max_itemset_length"},
        "kmeans": {"clusters", "seed"},
        "dbscan": {"eps", "min_samples"},
    }
    if name not in allowed:
        raise ValueError("Unknown personal model settings group.")
    with _connect() as connection:
        if not connection.execute("SELECT 1 FROM accounts WHERE email=? AND active=1", (owner,)).fetchone():
            raise ValueError("Active account not found.")
        if value is None:
            connection.execute("DELETE FROM user_model_preferences WHERE owner=? AND name=?", (owner, name))
        else:
            if set(value) != allowed[name]:
                raise ValueError("Personal model settings are incomplete.")
            if name == "apriori" and not (0.01 <= float(value["min_support"]) <= 1 and 0.01 <= float(value["min_confidence"]) <= 1 and 1 <= float(value["min_lift"]) <= 100 and 2 <= int(value["max_itemset_length"]) <= 20):
                raise ValueError("Apriori settings are outside the allowed range.")
            if name == "kmeans" and not (2 <= int(value["clusters"]) <= 50 and 0 <= int(value["seed"]) <= 999999):
                raise ValueError("K-means settings are outside the allowed range.")
            if name == "dbscan" and not (0.01 <= float(value["eps"]) <= 100 and 1 <= int(value["min_samples"]) <= 100):
                raise ValueError("DBSCAN settings are outside the allowed range.")
            connection.execute(
                "INSERT INTO user_model_preferences(owner,name,value_json,updated_at) VALUES(?,?,?,?) ON CONFLICT(owner,name) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at",
                (owner, name, json.dumps(value), datetime.now(timezone.utc).isoformat()),
            )
    log_activity(owner, "personal_model_settings_reset" if value is None else "personal_model_settings_change", f"personal_model:{name}", {"keys": list(value) if value else []})


def list_activity(limit: int = 100) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute("SELECT actor,event,entity,metadata_json,created_at FROM activity_logs ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    return [dict(row) for row in rows]
