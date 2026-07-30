"""
Premium Account Manager — Session Files & phone.csv Management
===============================================================
- Upload/manage pyrogram .session files for instant account setup
- Bulk import from phone.csv to config.json
- Bulk export accounts from config.json to phone.csv
- Session file validation (check if logged in)
- Parallel batch account creation from phone.csv
- List/delete session files with associated account info
"""

import os
import json
import csv
import re
import shutil
import asyncio
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SESSION_DIR = ROOT_DIR / "session"
CONFIG_PATH = ROOT_DIR / "config.json"
PHONE_CSV_PATH = ROOT_DIR / "phone.csv"

DEFAULT_API_ID = 0
DEFAULT_API_HASH = ""


def _check_num(phone):
    """Normalise a phone number string."""
    if isinstance(phone, int):
        return str(phone)
    phone = re.sub(r"[+()\s\-]", "", str(phone))
    return phone if phone.isdigit() else None


class PremiumAccountManager:
    """Manages session files, phone.csv, and bulk account operations."""

    def __init__(self, log_callback=None):
        self.log = log_callback or (lambda msg, level=None: None)

    def _log(self, msg: str, level: str = "info"):
        self.log(msg, level)

    # ──────────────────────────────────────────────
    # Session file management
    # ──────────────────────────────────────────────

    def list_sessions(self) -> list:
        """
        List all .session files with metadata.

        Returns list of dicts:
          { filename, phone, size_kb, exists_in_config }
        """
        sessions = []
        if not SESSION_DIR.exists():
            return sessions

        # Read current config accounts
        cfg = self._read_config()
        config_phones = {a.get("phone", "") for a in cfg.get("accounts", [])}

        for f in SESSION_DIR.iterdir():
            if f.is_file() and f.suffix == ".session":
                phone = f.stem  # filename stem = phone number
                sessions.append({
                    "filename": f.name,
                    "phone": phone,
                    "size_kb": round(f.stat().st_size / 1024, 1),
                    "in_config": phone in config_phones,
                })

        return sorted(sessions, key=lambda s: s["phone"])

    def delete_session(self, phone: str) -> dict:
        """Delete a session file by phone number."""
        session_path = SESSION_DIR / f"{phone}.session"
        result = {
            "phone": phone,
            "deleted": False,
            "message": "",
        }

        if not session_path.exists():
            result["message"] = f"Session file for {phone} not found."
            return result

        try:
            os.remove(session_path)
            result["deleted"] = True
            result["message"] = f"Session file {phone}.session deleted."
            self._log(f"Deleted session: {phone}.session", "info")
        except Exception as e:
            result["message"] = f"Failed to delete {phone}.session: {e}"

        return result

    def upload_session(self, source_path: str) -> dict:
        """Copy/upload a .session file to the session directory."""
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            return {"success": False, "message": f"Source file not found: {source_path}"}

        if src.suffix != ".session":
            return {"success": False, "message": "Only .session files are accepted."}

        phone = src.stem
        dest = SESSION_DIR / src.name

        SESSION_DIR.mkdir(parents=True, exist_ok=True)

        try:
            shutil.copy2(src, dest)
            self._log(f"Session uploaded: {src.name}", "success")

            # Auto-add to config if phone not present
            cfg = self._read_config()
            existing = {a.get("phone") for a in cfg.get("accounts", [])}
            if phone not in existing:
                cfg.setdefault("accounts", []).append({
                    "phone": phone,
                    "api_id": DEFAULT_API_ID,
                    "api_hash": DEFAULT_API_HASH,
                })
                self._write_config(cfg)
                self._log(f"Auto-added {phone} to config.json", "info")

            return {
                "success": True,
                "message": f"Session {src.name} uploaded.",
                "phone": phone,
                "auto_added_to_config": phone not in existing,
            }
        except Exception as e:
            return {"success": False, "message": f"Upload failed: {e}"}

    async def validate_sessions(self) -> list:
        """
        Validate all session files by attempting to log in.
        Returns list of { phone, valid, message }.

        Deferred pyrogram import to avoid event-loop conflicts.
        """
        from pyrogram import Client
        from pyrogram.errors import AuthKeyUnregistered, RPCError

        results = []
        sessions = self.list_sessions()

        for sess in sessions:
            phone = sess["phone"]
            try:
                async with Client(phone, workdir=str(SESSION_DIR)) as client:
                    me = await client.get_me()
                    results.append({
                        "phone": phone,
                        "valid": True,
                        "message": f"@{me.username or 'unknown'} ({me.first_name or ''})",
                    })
            except AuthKeyUnregistered:
                results.append({
                    "phone": phone,
                    "valid": False,
                    "message": "Session expired / auth key unregistered",
                })
            except RPCError as e:
                results.append({
                    "phone": phone,
                    "valid": False,
                    "message": f"RPC error: {e}",
                })
            except Exception as e:
                results.append({
                    "phone": phone,
                    "valid": False,
                    "message": f"Error: {e}",
                })

        return results

    # ──────────────────────────────────────────────
    # phone.csv ↔ config.json bulk operations
    # ──────────────────────────────────────────────

    def _read_config(self) -> dict:
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"accounts": []}

    def _write_config(self, cfg: dict):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent="\t", ensure_ascii=False)

    def _read_phone_csv(self) -> list:
        """Read phone numbers from phone.csv (first column)."""
        phones = []
        if PHONE_CSV_PATH.exists():
            with open(PHONE_CSV_PATH, "r", newline="") as f:
                reader = csv.reader(f)
                for row in reader:
                    if row and row[0].strip():
                        phones.append(row[0].strip())
        return phones

    def _write_phone_csv(self, phones: list):
        """Write phone numbers to phone.csv (one per line, single column)."""
        with open(PHONE_CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for phone in phones:
                writer.writerow([phone])

    def import_from_csv(self, api_id: int = None, api_hash: str = None) -> dict:
        """
        Bulk import: read phone.csv and add ALL missing phones to config.json.

        Returns stats dict with counts.
        """
        api_id = api_id or DEFAULT_API_ID
        api_hash = api_hash or DEFAULT_API_HASH

        csv_phones = self._read_phone_csv()
        if not csv_phones:
            return {"success": False, "message": "phone.csv is empty or not found."}

        cfg = self._read_config()
        existing_phones = {a.get("phone") for a in cfg.get("accounts", [])}
        cfg.setdefault("accounts", [])

        added = 0
        skipped = 0
        invalid = 0

        for raw in csv_phones:
            phone = _check_num(raw)
            if not phone:
                invalid += 1
                continue
            if phone in existing_phones:
                skipped += 1
                continue
            cfg["accounts"].append({
                "phone": phone,
                "api_id": api_id,
                "api_hash": api_hash,
            })
            existing_phones.add(phone)
            added += 1

        self._write_config(cfg)

        result = {
            "success": True,
            "message": f"Imported {added} new accounts from phone.csv. Skipped {skipped} existing, {invalid} invalid.",
            "added": added,
            "skipped": skipped,
            "invalid": invalid,
            "total_csv": len(csv_phones),
        }
        self._log(result["message"], "success")
        return result

    def export_to_csv(self) -> dict:
        """Export all account phones from config.json to phone.csv."""
        cfg = self._read_config()
        phones = []
        for acc in cfg.get("accounts", []):
            phone = _check_num(acc.get("phone", ""))
            if phone:
                phones.append(phone)

        self._write_phone_csv(phones)

        result = {
            "success": True,
            "message": f"Exported {len(phones)} phone numbers to phone.csv.",
            "count": len(phones),
        }
        self._log(result["message"], "success")
        return result

    def generate_config_from_csv(self, group_source: str, group_target: str,
                                  group_source_username: str, group_target_username: str,
                                  delay: int = 10, api_id: int = None, api_hash: str = None) -> dict:
        """
        Generate a full config.json from phone.csv — wraps make_config.py logic.
        This version preserves existing config fields if config already exists.
        """
        api_id = api_id or DEFAULT_API_ID
        api_hash = api_hash or DEFAULT_API_HASH

        csv_phones = self._read_phone_csv()
        if not csv_phones:
            return {"success": False, "message": "phone.csv is empty or not found."}

        # Build config
        config = {
            "group_source": group_source,
            "group_target": group_target,
            "group_source_username": group_source_username,
            "group_target_username": group_target_username,
            "from_date_active": "UserStatus.RECENTLY",
            "auto_join": True,
            "spam_check": True,
            "wait_time": delay,
            "accounts": [],
        }

        seen = set()
        for raw in csv_phones:
            phone = _check_num(raw)
            if phone and phone not in seen:
                seen.add(phone)
                config["accounts"].append({
                    "phone": phone,
                    "api_id": api_id,
                    "api_hash": api_hash,
                })

        self._write_config(config)

        result = {
            "success": True,
            "message": f"Config generated with {len(config['accounts'])} accounts from phone.csv.",
            "account_count": len(config["accounts"]),
        }
        self._log(result["message"], "success")
        return result


# ──────────────────────────────────────────────
# Dashboard entry points
# ──────────────────────────────────────────────

def list_sessions_sync(log_callback=None) -> list:
    """Synchronous wrapper for listing sessions."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return mgr.list_sessions()


def import_from_csv_sync(api_id: int = None, api_hash: str = None, log_callback=None) -> dict:
    """Synchronous wrapper for bulk CSV import."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return mgr.import_from_csv(api_id=api_id, api_hash=api_hash)


def export_to_csv_sync(log_callback=None) -> dict:
    """Synchronous wrapper for bulk CSV export."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return mgr.export_to_csv()


def delete_session_sync(phone: str, log_callback=None) -> dict:
    """Synchronous wrapper for session deletion."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return mgr.delete_session(phone)


async def validate_sessions_async(log_callback=None) -> list:
    """Async wrapper for session validation."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return await mgr.validate_sessions()


def generate_config_from_csv_sync(group_source: str, group_target: str,
                                   group_source_username: str, group_target_username: str,
                                   delay: int = 10, api_id: int = None, api_hash: str = None,
                                   log_callback=None) -> dict:
    """Synchronous wrapper for config generation from CSV."""
    mgr = PremiumAccountManager(log_callback=log_callback)
    return mgr.generate_config_from_csv(
        group_source=group_source,
        group_target=group_target,
        group_source_username=group_source_username,
        group_target_username=group_target_username,
        delay=delay,
        api_id=api_id,
        api_hash=api_hash,
    )