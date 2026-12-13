"""Local persistent dataset registry and protected upload artifacts."""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps, UnidentifiedImageError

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
            picture_path TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Admin','User')),
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS businesses (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            owner_email TEXT NOT NULL REFERENCES accounts(email),
            picture_path TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','DELETE_PENDING','DELETED')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS business_memberships (
            business_id INTEGER NOT NULL REFERENCES businesses(id),
            email TEXT NOT NULL REFERENCES accounts(email),
            permissions_json TEXT NOT NULL,
            joined_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            invited_by TEXT NOT NULL,
            PRIMARY KEY(business_id,email)
        );
        CREATE TABLE IF NOT EXISTS business_requests (
            id INTEGER PRIMARY KEY,
            business_id INTEGER NOT NULL REFERENCES businesses(id),
            request_type TEXT NOT NULL CHECK(request_type IN ('DELETE','TRANSFER_OWNERSHIP')),
            requested_by TEXT NOT NULL,
            target_email TEXT,
            status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected')),
            created_at TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TEXT,
            review_note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS business_recovery_requests (
            id INTEGER PRIMARY KEY,
            business_id INTEGER NOT NULL REFERENCES businesses(id),
            requested_by TEXT NOT NULL,
            request_note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected','Expired')),
            created_at TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TEXT,
            review_note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS business_active_datasets (
            business_id INTEGER NOT NULL REFERENCES businesses(id),
            dataset_type TEXT NOT NULL CHECK(dataset_type IN ('SALES','INVENTORY')),
            dataset_id INTEGER NOT NULL REFERENCES datasets(id),
            version INTEGER NOT NULL,
            updated_by TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(business_id,dataset_type)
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
    if "picture_path" not in account_columns:
        connection.execute("ALTER TABLE accounts ADD COLUMN picture_path TEXT NOT NULL DEFAULT ''")
    business_columns = {row["name"] for row in connection.execute("PRAGMA table_info(businesses)")}
    if "picture_path" not in business_columns:
        connection.execute("ALTER TABLE businesses ADD COLUMN picture_path TEXT NOT NULL DEFAULT ''")
    if "deleted_at" not in business_columns:
        connection.execute("ALTER TABLE businesses ADD COLUMN deleted_at TEXT")
    if "purge_at" not in business_columns:
        connection.execute("ALTER TABLE businesses ADD COLUMN purge_at TEXT")
    system_columns = {row["name"] for row in connection.execute("PRAGMA table_info(system_datasets)")}
    if "user_guide" not in system_columns:
        connection.execute("ALTER TABLE system_datasets ADD COLUMN user_guide INTEGER NOT NULL DEFAULT 0")
    dataset_columns = {row["name"] for row in connection.execute("PRAGMA table_info(datasets)")}
    if "business_id" not in dataset_columns:
        connection.execute("ALTER TABLE datasets ADD COLUMN business_id INTEGER REFERENCES businesses(id)")
    rule_columns = {row["name"] for row in connection.execute("PRAGMA table_info(compatibility_rules)")}
    if "business_id" not in rule_columns:
        connection.execute("ALTER TABLE compatibility_rules ADD COLUMN business_id INTEGER REFERENCES businesses(id)")
    request_columns = {row["name"] for row in connection.execute("PRAGMA table_info(business_requests)")}
    if "request_note" not in request_columns:
        connection.execute("ALTER TABLE business_requests ADD COLUMN request_note TEXT NOT NULL DEFAULT ''")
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
    for account in connection.execute("SELECT email,display_name FROM accounts WHERE role='User'").fetchall():
        member = connection.execute("SELECT business_id FROM business_memberships WHERE email=? ORDER BY joined_at LIMIT 1", (account["email"],)).fetchone()
        if member is None:
            now = datetime.now(timezone.utc).isoformat()
            business_name = (account["display_name"] or account["email"].split("@")[0]).strip() + "'s business"
            business_id = connection.execute("INSERT INTO businesses(name,owner_email,created_at) VALUES(?,?,?)", (business_name, account["email"], now)).lastrowid
            connection.execute("INSERT INTO business_memberships(business_id,email,permissions_json,joined_at,active,invited_by) VALUES(?,?,?,?,1,?)", (business_id, account["email"], json.dumps({"view": True, "upload": True, "modify": True, "manage_members": True}), now, account["email"]))
            connection.execute("UPDATE datasets SET business_id=?,business_key=? WHERE owner=? AND business_id IS NULL", (business_id, str(business_id), account["email"]))
        else:
            business_id = member["business_id"]
        connection.execute("UPDATE compatibility_rules SET business_id=? WHERE owner=? AND business_id IS NULL", (business_id, account["email"]))
        for dataset in connection.execute(
            "SELECT d.id,d.dataset_type,(SELECT v.version FROM dataset_versions v WHERE v.dataset_id=d.id ORDER BY v.version DESC LIMIT 1) AS version "
            "FROM datasets d WHERE d.business_id=? AND NOT EXISTS "
            "(SELECT 1 FROM business_active_datasets a WHERE a.business_id=d.business_id AND a.dataset_type=d.dataset_type) "
            "AND d.id=(SELECT d2.id FROM datasets d2 WHERE d2.business_id=d.business_id AND d2.dataset_type=d.dataset_type ORDER BY d2.created_at DESC,d2.id DESC LIMIT 1)",
            (business_id,),
        ).fetchall():
            if dataset["version"] is not None:
                connection.execute("INSERT OR IGNORE INTO business_active_datasets(business_id,dataset_type,dataset_id,version,updated_by,updated_at) VALUES(?,?,?,?,?,?)", (business_id, dataset["dataset_type"], dataset["id"], dataset["version"], account["email"], datetime.now(timezone.utc).isoformat()))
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
    _purge_expired_businesses(connection)
    return connection


def _purge_expired_businesses(connection) -> None:
    """Permanently remove a deleted business and its private files after 30 days."""
    now = datetime.now(timezone.utc).isoformat()
    expired = connection.execute(
        "SELECT id,picture_path FROM businesses WHERE status='DELETED' AND purge_at IS NOT NULL AND purge_at<=?",
        (now,),
    ).fetchall()
    if not expired:
        return
    safe_root = STORAGE.resolve()
    folders: set[Path] = set()
    pictures: list[str] = []
    for business in expired:
        business_id = business["id"]
        paths = connection.execute(
            "SELECT v.source_path,v.cleaned_path FROM datasets d JOIN dataset_versions v ON v.dataset_id=d.id WHERE d.business_id=?",
            (business_id,),
        ).fetchall()
        for row in paths:
            for key in ("source_path", "cleaned_path"):
                path = Path(row[key]).resolve()
                folder = path.parent
                if safe_root in folder.parents:
                    folders.add(folder)
        if business["picture_path"]:
            pictures.append(business["picture_path"])
        connection.execute("DELETE FROM business_active_datasets WHERE business_id=?", (business_id,))
        connection.execute("DELETE FROM compatibility_rules WHERE business_id=?", (business_id,))
        connection.execute("DELETE FROM dataset_versions WHERE dataset_id IN (SELECT id FROM datasets WHERE business_id=?)", (business_id,))
        connection.execute("DELETE FROM datasets WHERE business_id=?", (business_id,))
        connection.execute(
            "UPDATE business_recovery_requests SET status='Expired',reviewed_at=?,review_note='Recovery period expired; business data was permanently removed.' WHERE business_id=? AND status='Pending'",
            (now, business_id),
        )
        connection.execute("UPDATE businesses SET picture_path='',purge_at=NULL WHERE id=?", (business_id,))
        connection.execute(
            "INSERT INTO activity_logs(actor,event,entity,metadata_json,created_at) VALUES(?,?,?,?,?)",
            ("system", "business_permanently_purged", f"business:{business_id}", "{}", now),
        )
    connection.commit()
    for folder in folders:
        if folder.exists():
            shutil.rmtree(folder)
    for picture in pictures:
        _remove_profile_picture(picture)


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


BUSINESS_PERMISSIONS = ("view", "upload", "modify", "manage_members")
OWNER_PERMISSIONS = {"view": True, "upload": True, "modify": True, "manage_members": True}


def list_user_businesses(email: str) -> list[dict]:
    email = (email or "").strip().casefold()
    with _connect() as connection:
        rows = connection.execute(
            "SELECT b.id,b.name,b.owner_email,b.picture_path,b.status,b.created_at,m.permissions_json,m.joined_at "
            "FROM businesses b JOIN business_memberships m ON m.business_id=b.id "
            "WHERE m.email=? AND m.active=1 AND b.status='ACTIVE' ORDER BY b.created_at,b.id",
            (email,),
        ).fetchall()
    return [dict(row) for row in rows]


def business_access(email: str, business_id: int) -> dict | None:
    email = (email or "").strip().casefold()
    with _connect() as connection:
        row = connection.execute(
            "SELECT b.id,b.name,b.owner_email,b.picture_path,b.status,b.created_at,m.permissions_json,m.joined_at "
            "FROM businesses b JOIN business_memberships m ON m.business_id=b.id "
            "WHERE b.id=? AND m.email=? AND m.active=1 AND b.status='ACTIVE'",
            (int(business_id), email),
        ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["is_owner"] = result["owner_email"] == email
    result["permissions"] = OWNER_PERMISSIONS.copy() if result["is_owner"] else {**{key: False for key in BUSINESS_PERMISSIONS}, **json.loads(result["permissions_json"])}
    return result


def _checked_business_id(connection, email: str, business_id: int | None, permission: str) -> int:
    email = (email or "").strip().casefold()
    if business_id is None:
        row = connection.execute("SELECT b.id FROM businesses b JOIN business_memberships m ON m.business_id=b.id WHERE m.email=? AND m.active=1 AND b.status='ACTIVE' ORDER BY b.created_at,b.id LIMIT 1", (email,)).fetchone()
        business_id = row["id"] if row else None
    if business_id is None:
        raise ValueError("Select an active business first.")
    row = connection.execute("SELECT b.owner_email,b.status,m.permissions_json FROM businesses b JOIN business_memberships m ON m.business_id=b.id WHERE b.id=? AND m.email=? AND m.active=1", (int(business_id), email)).fetchone()
    if not row or row["status"] != "ACTIVE":
        raise ValueError("You are not an active member of this business.")
    permissions = OWNER_PERMISSIONS if row["owner_email"] == email else json.loads(row["permissions_json"])
    if not permissions.get(permission, False):
        raise ValueError(f"This business has not granted you {permission.replace('_', ' ')} access.")
    return int(business_id)


def create_business(owner: str, name: str) -> int:
    owner = (owner or "").strip().casefold()
    name = " ".join((name or "").strip().split())
    if not name or len(name) > 100:
        raise ValueError("Business name must contain 1 to 100 characters.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (owner,)).fetchone()
        if not account or not account["active"] or account["role"] != "User":
            raise ValueError("An active User account is required to create a business.")
        business_id = connection.execute("INSERT INTO businesses(name,owner_email,created_at) VALUES(?,?,?)", (name, owner, now)).lastrowid
        connection.execute("INSERT INTO business_memberships(business_id,email,permissions_json,joined_at,active,invited_by) VALUES(?,?,?,?,1,?)", (business_id, owner, json.dumps(OWNER_PERMISSIONS), now, owner))
    log_activity(owner, "business_created", f"business:{business_id}", {"name": name})
    return business_id


def list_business_members(business_id: int, actor: str) -> list[dict]:
    actor = (actor or "").strip().casefold()
    with _connect() as connection:
        account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (actor,)).fetchone()
        membership = connection.execute("SELECT m.permissions_json,b.owner_email FROM business_memberships m JOIN businesses b ON b.id=m.business_id WHERE m.business_id=? AND m.email=? AND m.active=1 AND b.status='ACTIVE'", (int(business_id), actor)).fetchone()
        is_admin = bool(account and account["active"] and account["role"] == "Admin")
        can_view_roster = bool(membership and (membership["owner_email"] == actor or json.loads(membership["permissions_json"]).get("view")))
        if not is_admin and not can_view_roster:
            raise ValueError("You do not have permission to view this business's member list.")
        rows = connection.execute(
            "SELECT m.email,a.display_name,m.permissions_json,m.joined_at,m.active,m.invited_by "
            "FROM business_memberships m JOIN accounts a ON a.email=m.email WHERE m.business_id=? ORDER BY m.joined_at,m.email",
            (int(business_id),),
        ).fetchall()
    return [{**dict(row), "permissions": json.loads(row["permissions_json"])} for row in rows]


def invite_business_member(actor: str, business_id: int, email: str, permissions: dict) -> None:
    actor, email = (actor or "").strip().casefold(), (email or "").strip().casefold()
    clean_permissions = {key: bool(permissions.get(key, False)) for key in BUSINESS_PERMISSIONS}
    if not clean_permissions["view"] and any(clean_permissions[key] for key in BUSINESS_PERMISSIONS[1:]):
        raise ValueError("A member must have viewing access before other permissions can be granted.")
    with _connect() as connection:
        business = connection.execute("SELECT owner_email,status FROM businesses WHERE id=?", (int(business_id),)).fetchone()
        account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (email,)).fetchone()
        manager = connection.execute("SELECT permissions_json FROM business_memberships WHERE business_id=? AND email=? AND active=1", (int(business_id), actor)).fetchone()
        can_manage = bool(business and business["owner_email"] == actor) or bool(manager and json.loads(manager["permissions_json"]).get("manage_members"))
        if not business or business["status"] != "ACTIVE" or not can_manage:
            raise ValueError("You do not have permission to manage this business.")
        if not account or not account["active"] or account["role"] != "User":
            raise ValueError("The invited person must have an active User account first.")
        if email == business["owner_email"]:
            raise ValueError("The business owner already has full access.")
        now = datetime.now(timezone.utc).isoformat()
        try:
            connection.execute("INSERT INTO business_memberships(business_id,email,permissions_json,joined_at,active,invited_by) VALUES(?,?,?,?,1,?)", (int(business_id), email, json.dumps(clean_permissions), now, actor))
        except sqlite3.IntegrityError:
            connection.execute("UPDATE business_memberships SET permissions_json=?,joined_at=?,active=1,invited_by=? WHERE business_id=? AND email=?", (json.dumps(clean_permissions), now, actor, int(business_id), email))
    log_activity(actor, "business_member_added", f"business:{business_id}", {"member": email, "permissions": clean_permissions})


def update_business_member(actor: str, business_id: int, email: str, permissions: dict) -> None:
    actor, email = (actor or "").strip().casefold(), (email or "").strip().casefold()
    clean_permissions = {key: bool(permissions.get(key, False)) for key in BUSINESS_PERMISSIONS}
    if not clean_permissions["view"] and any(clean_permissions[key] for key in BUSINESS_PERMISSIONS[1:]):
        raise ValueError("A member must have viewing access before other permissions can be granted.")
    with _connect() as connection:
        business = connection.execute("SELECT owner_email,status FROM businesses WHERE id=?", (int(business_id),)).fetchone()
        manager = connection.execute("SELECT permissions_json FROM business_memberships WHERE business_id=? AND email=? AND active=1", (int(business_id), actor)).fetchone()
        member = connection.execute("SELECT 1 FROM business_memberships WHERE business_id=? AND email=? AND active=1", (int(business_id), email)).fetchone()
        can_manage = bool(business and business["owner_email"] == actor) or bool(manager and json.loads(manager["permissions_json"]).get("manage_members"))
        if not business or business["status"] != "ACTIVE" or not can_manage or not member:
            raise ValueError("You cannot change this business member.")
        if email == business["owner_email"]:
            raise ValueError("The owner always keeps full access.")
        connection.execute("UPDATE business_memberships SET permissions_json=? WHERE business_id=? AND email=?", (json.dumps(clean_permissions), int(business_id), email))
    log_activity(actor, "business_member_permissions_changed", f"business:{business_id}", {"member": email, "permissions": clean_permissions})


def remove_business_member(actor: str, business_id: int, email: str) -> None:
    actor, email = (actor or "").strip().casefold(), (email or "").strip().casefold()
    with _connect() as connection:
        business = connection.execute("SELECT owner_email FROM businesses WHERE id=? AND status='ACTIVE'", (int(business_id),)).fetchone()
        manager = connection.execute("SELECT permissions_json FROM business_memberships WHERE business_id=? AND email=? AND active=1", (int(business_id), actor)).fetchone()
        can_manage = bool(business and business["owner_email"] == actor) or bool(manager and json.loads(manager["permissions_json"]).get("manage_members"))
        if not business or not can_manage or business["owner_email"] == email:
            raise ValueError("The owner cannot be removed, or you lack permission.")
        connection.execute("UPDATE business_memberships SET active=0 WHERE business_id=? AND email=?", (int(business_id), email))
    log_activity(actor, "business_member_removed", f"business:{business_id}", {"member": email})


def delete_business(owner: str, business_id: int) -> None:
    owner = (owner or "").strip().casefold()
    with _connect() as connection:
        business = connection.execute("SELECT owner_email,status FROM businesses WHERE id=?", (int(business_id),)).fetchone()
        if not business or business["owner_email"] != owner or business["status"] != "ACTIVE":
            raise ValueError("Only the active business owner can delete this business.")
        now = datetime.now(timezone.utc)
        deleted_at = now.isoformat()
        purge_at = (now + timedelta(days=30)).isoformat()
        connection.execute("UPDATE business_requests SET status='Rejected',reviewed_by=?,reviewed_at=?,review_note='Business deleted by its owner.' WHERE business_id=? AND status='Pending'", (owner, deleted_at, int(business_id)))
        connection.execute("UPDATE businesses SET status='DELETED',deleted_at=?,purge_at=? WHERE id=?", (deleted_at, purge_at, int(business_id)))
    log_activity(owner, "business_deleted", f"business:{business_id}")


def list_recoverable_businesses(owner: str) -> list[dict]:
    owner = (owner or "").strip().casefold()
    now = datetime.now(timezone.utc)
    with _connect() as connection:
        rows = connection.execute(
            "SELECT b.id,b.name,b.deleted_at,b.purge_at,"
            "(SELECT r.status FROM business_recovery_requests r WHERE r.business_id=b.id ORDER BY r.created_at DESC,r.id DESC LIMIT 1) AS request_status,"
            "(SELECT r.request_note FROM business_recovery_requests r WHERE r.business_id=b.id ORDER BY r.created_at DESC,r.id DESC LIMIT 1) AS request_note,"
            "(SELECT r.created_at FROM business_recovery_requests r WHERE r.business_id=b.id ORDER BY r.created_at DESC,r.id DESC LIMIT 1) AS request_created_at "
            "FROM businesses b WHERE b.owner_email=? AND b.status='DELETED' AND b.purge_at IS NOT NULL AND b.purge_at>? ORDER BY b.purge_at",
            (owner, now.isoformat()),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        remaining = max(0, (datetime.fromisoformat(item["purge_at"]) - now).total_seconds())
        item["days_remaining"] = max(1, int((remaining + 86399) // 86400))
        result.append(item)
    return result


def request_business_recovery(owner: str, business_id: int, reason: str) -> None:
    owner = (owner or "").strip().casefold()
    reason = " ".join((reason or "").strip().split())
    if len(reason) < 5 or len(reason) > 1000:
        raise ValueError("Explain why you need the business restored (5 to 1,000 characters).")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (owner,)).fetchone()
        business = connection.execute("SELECT owner_email,status,purge_at FROM businesses WHERE id=?", (int(business_id),)).fetchone()
        if not account or not account["active"] or account["role"] != "User":
            raise ValueError("An active owner account is required to request business recovery.")
        if not business or business["owner_email"] != owner or business["status"] != "DELETED" or not business["purge_at"] or business["purge_at"] <= now:
            raise ValueError("This business is no longer eligible for recovery.")
        if connection.execute("SELECT 1 FROM business_recovery_requests WHERE business_id=? AND status='Pending'", (int(business_id),)).fetchone():
            raise ValueError("A recovery request is already waiting for Admin review.")
        connection.execute("INSERT INTO business_recovery_requests(business_id,requested_by,request_note,created_at) VALUES(?,?,?,?)", (int(business_id), owner, reason, now))
    log_activity(owner, "business_recovery_requested", f"business:{business_id}")


def list_business_recovery_requests(actor: str) -> list[dict]:
    actor = (actor or "").strip().casefold()
    with _connect() as connection:
        admin = connection.execute("SELECT role,active FROM accounts WHERE email=?", (actor,)).fetchone()
        if not admin or admin["role"] != "Admin" or not admin["active"]:
            raise ValueError("Administrator access is required.")
        rows = connection.execute(
            "SELECT r.id,r.business_id,b.name AS business_name,b.owner_email,r.requested_by,r.request_note,r.status,r.created_at,r.reviewed_by,r.reviewed_at,r.review_note,b.deleted_at,b.purge_at "
            "FROM business_recovery_requests r JOIN businesses b ON b.id=r.business_id "
            "ORDER BY CASE r.status WHEN 'Pending' THEN 0 ELSE 1 END,r.created_at DESC,r.id DESC"
        ).fetchall()
    result = []
    now = datetime.now(timezone.utc)
    for row in rows:
        item = dict(row)
        if item["purge_at"]:
            remaining = max(0, (datetime.fromisoformat(item["purge_at"]) - now).total_seconds())
            item["days_remaining"] = int((remaining + 86399) // 86400)
        else:
            item["days_remaining"] = 0
        result.append(item)
    return result


def resolve_business_recovery_request(actor: str, request_id: int, approve: bool, note: str = "") -> None:
    actor = (actor or "").strip().casefold()
    now = datetime.now(timezone.utc)
    now_text = now.isoformat()
    failure_message = ""
    with _connect() as connection:
        admin = connection.execute("SELECT role,active FROM accounts WHERE email=?", (actor,)).fetchone()
        request = connection.execute("SELECT * FROM business_recovery_requests WHERE id=? AND status='Pending'", (int(request_id),)).fetchone()
        if not admin or admin["role"] != "Admin" or not admin["active"]:
            raise ValueError("Administrator access is required.")
        if not request:
            raise ValueError("Pending recovery request not found.")
        business = connection.execute("SELECT owner_email,status,purge_at FROM businesses WHERE id=?", (request["business_id"],)).fetchone()
        if approve:
            owner_account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (request["requested_by"],)).fetchone()
            if (not business or business["owner_email"] != request["requested_by"] or business["status"] != "DELETED"
                    or not business["purge_at"] or business["purge_at"] <= now_text
                    or not owner_account or not owner_account["active"] or owner_account["role"] != "User"):
                connection.execute("UPDATE business_recovery_requests SET status='Expired',reviewed_by=?,reviewed_at=?,review_note='The business or owner is no longer eligible for recovery.' WHERE id=?", (actor, now_text, int(request_id)))
                failure_message = "This business can no longer be restored because its recovery period expired or the owner account is inactive."
            else:
                connection.execute("UPDATE businesses SET status='ACTIVE',deleted_at=NULL,purge_at=NULL WHERE id=?", (request["business_id"],))
                status = "Approved"
        else:
            status = "Rejected"
        if not failure_message:
            connection.execute("UPDATE business_recovery_requests SET status=?,reviewed_by=?,reviewed_at=?,review_note=? WHERE id=?", (status, actor, now_text, (note or "").strip(), int(request_id)))
    if failure_message:
        raise ValueError(failure_message)
    log_activity(actor, "business_recovery_approved" if approve else "business_recovery_rejected", f"business:{request['business_id']}", {"request_id": request_id})


def request_business_action(actor: str, business_id: int, request_type: str, target_email: str = "", reason: str = "") -> None:
    actor = (actor or "").strip().casefold()
    target_email = (target_email or "").strip().casefold() or None
    reason = " ".join((reason or "").strip().split())
    if request_type != "TRANSFER_OWNERSHIP":
        raise ValueError("Business deletion is completed directly by its owner. Only ownership transfer needs Admin review.")
    with _connect() as connection:
        business = connection.execute("SELECT owner_email,status FROM businesses WHERE id=?", (int(business_id),)).fetchone()
        if not business or business["owner_email"] != actor or business["status"] != "ACTIVE":
            raise ValueError("Only the active business owner can make this request.")
        if connection.execute("SELECT 1 FROM business_requests WHERE business_id=? AND status='Pending'", (int(business_id),)).fetchone():
            raise ValueError("This business already has a pending admin request.")
        if not target_email or target_email == actor or not connection.execute("SELECT 1 FROM business_memberships WHERE business_id=? AND email=? AND active=1", (int(business_id), target_email)).fetchone():
            raise ValueError("Choose another active member of this business as the new owner.")
        connection.execute("INSERT INTO business_requests(business_id,request_type,requested_by,target_email,request_note,created_at) VALUES(?,?,?,?,?,?)", (int(business_id), request_type, actor, target_email, reason, datetime.now(timezone.utc).isoformat()))
    log_activity(actor, "business_admin_request", f"business:{business_id}", {"request_type": request_type, "target_email": target_email})


def list_admin_businesses() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT b.id,b.name,b.owner_email,b.status,b.created_at,b.deleted_at,b.purge_at, "
            "(SELECT COUNT(*) FROM business_memberships m WHERE m.business_id=b.id AND m.active=1) AS member_count "
            "FROM businesses b ORDER BY b.created_at DESC,b.id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def list_business_requests(requested_by: str | None = None) -> list[dict]:
    with _connect() as connection:
        query = "SELECT r.id,r.business_id,b.name AS business_name,r.request_type,r.requested_by,r.target_email,r.request_note,r.status,r.created_at,r.reviewed_by,r.reviewed_at,r.review_note FROM business_requests r JOIN businesses b ON b.id=r.business_id"
        if requested_by:
            rows = connection.execute(query + " WHERE r.requested_by=? ORDER BY r.created_at DESC", ((requested_by or "").strip().casefold(),)).fetchall()
        else:
            rows = connection.execute(query + " ORDER BY CASE r.status WHEN 'Pending' THEN 0 ELSE 1 END,r.created_at DESC").fetchall()
    return [dict(row) for row in rows]


def resolve_business_request(actor: str, request_id: int, approve: bool, note: str = "") -> None:
    actor = (actor or "").strip().casefold()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        admin = connection.execute("SELECT role,active FROM accounts WHERE email=?", (actor,)).fetchone()
        request = connection.execute("SELECT * FROM business_requests WHERE id=? AND status='Pending'", (int(request_id),)).fetchone()
        if not admin or admin["role"] != "Admin" or not admin["active"]:
            raise ValueError("Administrator access is required.")
        if not request:
            raise ValueError("Pending business request not found.")
        business_id = request["business_id"]
        if approve and request["request_type"] == "TRANSFER_OWNERSHIP":
            old_owner, new_owner = request["requested_by"], request["target_email"]
            business = connection.execute("SELECT owner_email,status FROM businesses WHERE id=?", (business_id,)).fetchone()
            new_owner_membership = connection.execute("SELECT active FROM business_memberships WHERE business_id=? AND email=?", (business_id, new_owner)).fetchone()
            new_owner_account = connection.execute("SELECT role,active FROM accounts WHERE email=?", (new_owner,)).fetchone()
            if (not business or business["status"] != "ACTIVE" or business["owner_email"] != old_owner
                    or not new_owner_membership or not new_owner_membership["active"]
                    or not new_owner_account or not new_owner_account["active"] or new_owner_account["role"] != "User"):
                raise ValueError("Ownership transfer is no longer valid. The current owner or target member has changed.")
            connection.execute("UPDATE businesses SET owner_email=?,status='ACTIVE' WHERE id=?", (new_owner, business_id))
            connection.execute("UPDATE business_memberships SET permissions_json=? WHERE business_id=? AND email=?", (json.dumps({"view": True, "upload": False, "modify": False, "manage_members": False}), business_id, old_owner))
            connection.execute("UPDATE business_memberships SET permissions_json=? WHERE business_id=? AND email=?", (json.dumps(OWNER_PERMISSIONS), business_id, new_owner))
        elif approve and request["request_type"] == "DELETE":
            business = connection.execute("SELECT status FROM businesses WHERE id=?", (business_id,)).fetchone()
            if business and business["status"] == "ACTIVE":
                deleted_at = datetime.now(timezone.utc)
                connection.execute("UPDATE businesses SET status='DELETED',deleted_at=?,purge_at=? WHERE id=?", (deleted_at.isoformat(), (deleted_at + timedelta(days=30)).isoformat(), business_id))
        connection.execute("UPDATE business_requests SET status=?,reviewed_by=?,reviewed_at=?,review_note=? WHERE id=?", ("Approved" if approve else "Rejected", actor, now, note.strip(), int(request_id)))
    log_activity(actor, "business_request_approved" if approve else "business_request_rejected", f"business:{request['business_id']}", {"request_type": request["request_type"], "request_id": request_id, "note": note})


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
        now = datetime.now(timezone.utc).isoformat()
        business_name = email.split("@")[0] + "'s business"
        business_id = connection.execute("INSERT INTO businesses(name,owner_email,created_at) VALUES(?,?,?)", (business_name, email, now)).lastrowid
        connection.execute("INSERT INTO business_memberships(business_id,email,permissions_json,joined_at,active,invited_by) VALUES(?,?,?,?,1,?)", (business_id, email, json.dumps(OWNER_PERMISSIONS), now, email))
    log_activity(actor, "account_created", email, {"role": "User"})
    log_activity(email, "business_created", f"business:{business_id}", {"name": business_name})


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


def _store_profile_picture(raw: bytes, identity: str) -> str:
    if not raw or len(raw) > 5 * 1024 * 1024:
        raise ValueError("Choose an image smaller than 5 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 20_000_000:
                raise ValueError("Image dimensions are too large. Choose an image under 20 megapixels.")
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((640, 640))
            profile_dir = STORAGE / "profiles"
            profile_dir.mkdir(parents=True, exist_ok=True)
            filename = hashlib.sha256(identity.encode("utf-8")).hexdigest() + ".jpg"
            target = profile_dir / filename
            image.save(target, format="JPEG", quality=88, optimize=True)
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("Choose a valid JPG, PNG, or WebP image.") from error
    return str(target)


def _remove_profile_picture(path: str) -> None:
    if not path:
        return
    target = Path(path).resolve()
    profile_root = (STORAGE / "profiles").resolve()
    if profile_root in target.parents and target.is_file():
        target.unlink()


def account_profile(email: str) -> dict:
    with _connect() as connection:
        row = connection.execute("SELECT email,display_name,picture_path,role FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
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


def update_account_picture(email: str, image_bytes: bytes | None) -> None:
    email = (email or "").strip().casefold()
    with _connect() as connection:
        row = connection.execute("SELECT picture_path FROM accounts WHERE email=?", (email,)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        old_path = row["picture_path"]
        new_path = _store_profile_picture(image_bytes, f"account:{email}") if image_bytes else ""
        connection.execute("UPDATE accounts SET picture_path=? WHERE email=?", (new_path, email))
    if old_path and old_path != new_path:
        _remove_profile_picture(old_path)
    log_activity(email, "profile_change", "account", {"field": "picture" if new_path else "picture_removed"})


def update_business_name(owner: str, business_id: int, name: str) -> None:
    owner = (owner or "").strip().casefold()
    name = " ".join((name or "").strip().split())
    if not name or len(name) > 100:
        raise ValueError("Business name must contain 1 to 100 characters.")
    with _connect() as connection:
        result = connection.execute("UPDATE businesses SET name=? WHERE id=? AND owner_email=? AND status='ACTIVE'", (name, int(business_id), owner))
        if not result.rowcount:
            raise ValueError("Only the active business owner can change this business name.")
    log_activity(owner, "business_profile_change", f"business:{business_id}", {"field": "name"})


def update_business_picture(owner: str, business_id: int, image_bytes: bytes | None) -> None:
    owner = (owner or "").strip().casefold()
    with _connect() as connection:
        row = connection.execute("SELECT picture_path FROM businesses WHERE id=? AND owner_email=? AND status='ACTIVE'", (int(business_id), owner)).fetchone()
        if not row:
            raise ValueError("Only the active business owner can change this business picture.")
        old_path = row["picture_path"]
        new_path = _store_profile_picture(image_bytes, f"business:{business_id}") if image_bytes else ""
        connection.execute("UPDATE businesses SET picture_path=? WHERE id=?", (new_path, int(business_id)))
    if old_path and old_path != new_path:
        _remove_profile_picture(old_path)
    log_activity(owner, "business_profile_change", f"business:{business_id}", {"field": "picture" if new_path else "picture_removed"})


def change_password(email: str, current_password: str, new_password: str) -> None:
    if len(new_password or "") < 8:
        raise ValueError("New password must be at least 8 characters.")
    with _connect() as connection:
        row = connection.execute("SELECT password_hash FROM accounts WHERE email=?", ((email or "").strip().casefold(),)).fetchone()
        if not row or not _verify_password(current_password or "", row["password_hash"]):
            raise ValueError("Current password is incorrect.")
        connection.execute("UPDATE accounts SET password_hash=? WHERE email=?", (_hash_password(new_password), (email or "").strip().casefold()))
    log_activity((email or "").strip().casefold(), "password_change", "account")


def delete_dataset_version(owner: str, dataset_id: int, version: int, business_id: int | None = None) -> None:
    owner = (owner or "").strip().casefold()
    with _connect() as connection:
        if business_id is not None:
            business_id = _checked_business_id(connection, owner, business_id, "modify")
            row = connection.execute("SELECT v.source_path,v.cleaned_path,d.dataset_type FROM dataset_versions v JOIN datasets d ON d.id=v.dataset_id WHERE d.business_id=? AND d.id=? AND v.version=?", (business_id, int(dataset_id), int(version))).fetchone()
        else:
            row = connection.execute("SELECT v.source_path,v.cleaned_path,d.dataset_type FROM dataset_versions v JOIN datasets d ON d.id=v.dataset_id WHERE d.owner=? AND v.dataset_id=? AND v.version=?", (owner, int(dataset_id), int(version))).fetchone()
        if not row:
            raise ValueError("Dataset version not found.")
        paths = [Path(row["source_path"]).resolve(), Path(row["cleaned_path"]).resolve()]
        root = STORAGE.resolve()
        if any(root not in path.parents for path in paths):
            raise ValueError("Dataset artifact is outside protected storage.")
        folder = paths[0].parent
        was_active = bool(business_id is not None and connection.execute("SELECT 1 FROM business_active_datasets WHERE business_id=? AND dataset_id=? AND version=?", (business_id, int(dataset_id), int(version))).fetchone())
        if was_active:
            connection.execute("DELETE FROM business_active_datasets WHERE business_id=? AND dataset_type=?", (business_id, row["dataset_type"]))
        connection.execute("DELETE FROM dataset_versions WHERE dataset_id=? AND version=?", (int(dataset_id), int(version)))
        remaining = connection.execute("SELECT COUNT(*) AS count FROM dataset_versions WHERE dataset_id=?", (int(dataset_id),)).fetchone()["count"]
        if not remaining:
            connection.execute("DELETE FROM datasets WHERE id=?", (int(dataset_id),))
        if was_active:
            fallback = connection.execute("SELECT d.id,d.dataset_type,v.version FROM datasets d JOIN dataset_versions v ON v.dataset_id=d.id WHERE d.business_id=? AND d.dataset_type=? ORDER BY v.created_at DESC,d.id DESC,v.version DESC LIMIT 1", (business_id, row["dataset_type"])).fetchone()
            if fallback:
                connection.execute("INSERT INTO business_active_datasets(business_id,dataset_type,dataset_id,version,updated_by,updated_at) VALUES(?,?,?,?,?,?)", (business_id, fallback["dataset_type"], fallback["id"], fallback["version"], owner, datetime.now(timezone.utc).isoformat()))
    if folder.exists() and root in folder.resolve().parents:
        shutil.rmtree(folder)
    log_activity(owner, "dataset_deletion", f"dataset:{dataset_id}:v{version}")


def save_dataset_version(owner: str, dataset_type: str, name: str, source_bytes: bytes,
                         cleaned: pd.DataFrame, validation: dict, business_id: int | None = None) -> dict:
    """Persist an immutable source and cleaned version, returning safe metadata."""
    if dataset_type not in {"SALES", "INVENTORY"}:
        raise ValueError("Unknown dataset type.")
    owner = (owner or "anonymous").strip().casefold()
    checksum = hashlib.sha256(source_bytes).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with _connect() as connection:
        business_id = _checked_business_id(connection, owner, business_id, "upload")
        existing = connection.execute(
            "SELECT id FROM datasets WHERE business_id=? AND dataset_type=? AND name=?",
            (business_id, dataset_type, name),
        ).fetchone()
        if existing:
            dataset_id = existing["id"]
            version = connection.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 AS next_version FROM dataset_versions WHERE dataset_id=?",
                (dataset_id,),
            ).fetchone()["next_version"]
        else:
            cursor = connection.execute(
                "INSERT INTO datasets(owner,business_key,dataset_type,name,status,created_at,business_id) VALUES(?,?,?,?,?,?,?)",
                (owner, str(business_id), dataset_type, name, "APPROVED", stamp, business_id),
            )
            dataset_id, version = cursor.lastrowid, 1
        folder = STORAGE / f"business_{business_id}" / f"dataset_{dataset_id}" / f"version_{version}"
        folder.mkdir(parents=True, exist_ok=True)
        source_path = folder / "source.csv"
        cleaned_path = folder / "cleaned.csv"
        source_path.write_bytes(source_bytes)
        cleaned.to_csv(cleaned_path, index=False)
        connection.execute(
            "INSERT INTO dataset_versions(dataset_id,version,source_name,source_path,cleaned_path,checksum,validation_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (dataset_id, version, name, str(source_path), str(cleaned_path), checksum, json.dumps(validation), stamp),
        )
    log_activity(owner, "upload", f"business:{business_id}:dataset:{dataset_id}:v{version}", {"dataset_type": dataset_type, "checksum": checksum})
    return {"dataset_id": dataset_id, "version": version, "checksum": checksum, "status": "APPROVED", "business_id": business_id}


def list_dataset_versions(owner: str, business_id: int | None = None) -> list[dict]:
    owner = (owner or "").strip().casefold()
    with _connect() as connection:
        if business_id is not None:
            business_id = _checked_business_id(connection, owner, business_id, "view")
            rows = connection.execute("SELECT d.id,d.name,d.dataset_type,d.status,v.version,v.source_name,v.checksum,v.validation_json,v.created_at,CASE WHEN a.version=v.version THEN 1 ELSE 0 END AS is_active FROM datasets d JOIN dataset_versions v ON v.dataset_id=d.id LEFT JOIN business_active_datasets a ON a.business_id=d.business_id AND a.dataset_id=d.id WHERE d.business_id=? ORDER BY v.created_at DESC", (business_id,)).fetchall()
        else:
            rows = connection.execute("SELECT d.id,d.name,d.dataset_type,d.status,v.version,v.source_name,v.checksum,v.validation_json,v.created_at,0 AS is_active FROM datasets d JOIN dataset_versions v ON v.dataset_id=d.id WHERE d.owner=? ORDER BY v.created_at DESC", (owner,)).fetchall()
    return [dict(row) for row in rows]


def activate_business_dataset(actor: str, business_id: int, dataset_id: int, version: int) -> None:
    actor = (actor or "").strip().casefold()
    with _connect() as connection:
        business_id = _checked_business_id(connection, actor, business_id, "modify")
        dataset = connection.execute("SELECT dataset_type FROM datasets WHERE id=? AND business_id=?", (int(dataset_id), business_id)).fetchone()
        version_row = connection.execute("SELECT 1 FROM dataset_versions WHERE dataset_id=? AND version=?", (int(dataset_id), int(version))).fetchone()
        if not dataset or not version_row:
            raise ValueError("Only a saved version from this business can be activated.")
        connection.execute("INSERT INTO business_active_datasets(business_id,dataset_type,dataset_id,version,updated_by,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(business_id,dataset_type) DO UPDATE SET dataset_id=excluded.dataset_id,version=excluded.version,updated_by=excluded.updated_by,updated_at=excluded.updated_at", (business_id, dataset["dataset_type"], int(dataset_id), int(version), actor, datetime.now(timezone.utc).isoformat()))
    log_activity(actor, "business_dataset_activation", f"business:{business_id}:dataset:{dataset_id}:v{version}")


def active_business_dataset(business_id: int, dataset_type: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute("SELECT d.id,d.name,d.dataset_type,a.version,v.cleaned_path,v.source_name,v.checksum FROM business_active_datasets a JOIN datasets d ON d.id=a.dataset_id AND d.business_id=a.business_id JOIN dataset_versions v ON v.dataset_id=a.dataset_id AND v.version=a.version JOIN businesses b ON b.id=a.business_id WHERE a.business_id=? AND a.dataset_type=? AND b.status='ACTIVE'", (int(business_id), dataset_type)).fetchone()
    return dict(row) if row else None


def save_compatibility_rule(owner: str, first_product: str, second_product: str,
                            decision: str, rationale: str, business_id: int | None = None) -> None:
    if decision not in {"COMPATIBLE", "INCOMPATIBLE"} or not rationale.strip():
        raise ValueError("A decision and rationale are required.")
    with _connect() as connection:
        business_id = _checked_business_id(connection, owner, business_id, "modify")
        connection.execute(
            "INSERT INTO compatibility_rules(owner,first_product,second_product,decision,rationale,created_at,business_id) VALUES(?,?,?,?,?,?,?)",
            ((owner or "").strip().casefold(), first_product, second_product, decision, rationale.strip(), datetime.now(timezone.utc).isoformat(), business_id),
        )
    log_activity(owner, "compatibility_rule_change", f"business:{business_id}:compatibility", {"decision": decision, "product_pair": [first_product, second_product]})


def list_compatibility_rules(owner: str, business_id: int | None = None) -> list[dict]:
    with _connect() as connection:
        if business_id is not None:
            business_id = _checked_business_id(connection, owner, business_id, "view")
            rows = connection.execute("SELECT first_product,second_product,decision,rationale,created_at FROM compatibility_rules WHERE business_id=? ORDER BY created_at DESC", (business_id,)).fetchall()
        else:
            rows = connection.execute("SELECT first_product,second_product,decision,rationale,created_at FROM compatibility_rules WHERE owner=? ORDER BY created_at DESC", ((owner or "").strip().casefold(),)).fetchall()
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
            "businesses": connection.execute("SELECT COUNT(*) AS value FROM businesses WHERE status='ACTIVE'").fetchone()["value"],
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
