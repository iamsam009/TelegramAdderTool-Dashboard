"""
Telegram Adder Tool - Web Dashboard
Flask + Socket.IO backend that wraps all existing functionality.
No existing code is modified.
"""

import sys
import os
import json
import subprocess
import threading
import asyncio
import csv
import re
from pathlib import Path
from datetime import datetime

# Add parent directory to path so we can import existing modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit

app = Flask(__name__)
app.config["SECRET_KEY"] = "telegram-adder-dashboard-secret"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
PHONE_CSV = ROOT_DIR / "phone.csv"
CURRENT_COUNT_PATH = ROOT_DIR / "current_count.py"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def read_config():
    """Read config.json, return defaults if missing."""
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "group_source": "",
        "group_target": "",
        "group_source_username": "",
        "group_target_username": "",
        "from_date_active": "UserStatus.RECENTLY",
        "auto_join": True,
        "spam_check": True,
        "wait_time": 30,
        "accounts": [],
    }


def write_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=4)


def read_current_count():
    if CURRENT_COUNT_PATH.exists():
        try:
            with open(CURRENT_COUNT_PATH, "r") as f:
                data = f.read().strip()
                if data:
                    return json.loads(data)
        except Exception:
            pass
    return {"counter": 0, "left_to_add": 0, "added": 0, "skipped": 0, "privacy": 0, "already in too many channel/group": 0}


def read_phone_csv():
    phones = []
    if PHONE_CSV.exists():
        with open(PHONE_CSV, "r") as f:
            for row in csv.reader(f):
                if row:
                    phones.append(row[0])
    return phones


def check_num(phone):
    if isinstance(phone, int):
        return str(phone)
    phone = re.sub(r"[+()\s-]", "", str(phone))
    if phone.isdigit():
        return phone
    return None


def emit_log(message, level="info"):
    """Emit a log line to all connected Socket.IO clients."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    socketio.emit("log", {
        "timestamp": timestamp,
        "message": str(message),
        "level": level,
    })


def run_script_async(script_name, args=None):
    """
    Run an existing Python script as a subprocess and stream output via Socket.IO.
    Runs in a background thread.
    """
    def target():
        cmd = [sys.executable, str(ROOT_DIR / script_name)]
        emit_log(f"Starting: python {script_name}", "info")
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.PIPE,
                text=True,
                cwd=str(ROOT_DIR),
                bufsize=1,
            )

            # If the script expects input, send answers from args
            if args:
                for inp in args:
                    try:
                        proc.stdin.write(inp + "\n")
                        proc.stdin.flush()
                    except Exception:
                        break

            # Read stdout line by line
            for line in iter(proc.stdout.readline, ""):
                if line:
                    emit_log(line.strip(), "info")
                else:
                    break

            proc.wait()
            if proc.returncode == 0:
                emit_log(f"{script_name} completed successfully.", "success")
            else:
                emit_log(f"{script_name} exited with code {proc.returncode}", "error")
        except Exception as e:
            emit_log(f"Error running {script_name}: {e}", "error")
        finally:
            emit_log(f"Finished: {script_name}", "info")

    t = threading.Thread(target=target, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/config", methods=["GET"])
def api_get_config():
    return jsonify(read_config())


@app.route("/api/config", methods=["POST"])
def api_save_config():
    data = request.get_json()
    if data:
        write_config(data)
        return jsonify({"status": "ok", "message": "Config saved."})
    return jsonify({"status": "error", "message": "No data provided."}), 400


@app.route("/api/count", methods=["GET"])
def api_get_count():
    return jsonify(read_current_count())


@app.route("/api/phones", methods=["GET"])
def api_get_phones():
    return jsonify(read_phone_csv())


@app.route("/api/phones", methods=["POST"])
def api_save_phones():
    """Save phone numbers to phone.csv."""
    data = request.get_json()
    phones_text = data.get("phones", "")
    phones = [p.strip() for p in phones_text.split("\n") if p.strip()]

    # Validate phone numbers
    valid_phones = []
    for p in phones:
        cleaned = check_num(p)
        if cleaned:
            valid_phones.append(cleaned)

    try:
        with open(PHONE_CSV, "w", newline="", encoding="utf-8") as f:
            for p in valid_phones:
                f.write(p + "\n")
        emit_log(f"Saved {len(valid_phones)} phone numbers to phone.csv.", "success")
        return jsonify({"status": "ok", "count": len(valid_phones)})
    except Exception as e:
        emit_log(f"Failed to save phone.csv: {e}", "error")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/accounts", methods=["GET"])
def api_get_accounts():
    cfg = read_config()
    return jsonify(cfg.get("accounts", []))


@app.route("/api/accounts", methods=["POST"])
def api_add_account():
    data = request.get_json()
    phone = check_num(data.get("phone", ""))
    api_id = data.get("api_id", 0)
    api_hash = data.get("api_hash", "")

    if not phone:
        return jsonify({"status": "error", "message": "Invalid phone number."}), 400

    cfg = read_config()
    cfg["accounts"].append({"phone": phone, "api_id": int(api_id), "api_hash": api_hash})
    write_config(cfg)
    return jsonify({"status": "ok", "message": f"Account {phone} added."})


@app.route("/api/accounts/<phone>", methods=["DELETE"])
def api_delete_account(phone):
    cfg = read_config()
    cfg["accounts"] = [a for a in cfg["accounts"] if a["phone"] != phone]
    write_config(cfg)
    return jsonify({"status": "ok", "message": f"Account {phone} removed."})


@app.route("/api/groupid", methods=["POST"])
def api_get_group_id():
    """Get group ID from username using pyrogram."""
    data = request.get_json()
    group_username = data.get("username", "").strip()

    if not group_username:
        return jsonify({"status": "error", "message": "No username provided."}), 400

    cfg = read_config()
    if not cfg.get("accounts"):
        return jsonify({"status": "error", "message": "No accounts in config. Add at least one account first."}), 400

    phone_data = cfg["accounts"][0]
    phone = phone_data["phone"]

    def target():
        emit_log(f"Fetching group ID for: {group_username}", "info")
        try:
            from pyrogram import Client
            with Client(phone, workdir=str(ROOT_DIR / "session")) as client:
                chat = client.get_chat(group_username)
                chat_id = str(chat.id).replace("-100", "")
                emit_log(f"Group ID: {chat_id}", "success")
                emit_log(f"Group Title: {chat.title}", "info")
                socketio.emit("groupid_result", {"id": chat_id, "title": chat.title})
        except Exception as e:
            emit_log(f"Error: {e}", "error")

    t = threading.Thread(target=target, daemon=True)
    t.start()
    return jsonify({"status": "ok", "message": "Fetching group ID..."})


# ---------------------------------------------------------------------------
# Premium Account Manager — Session & CSV APIs
# ---------------------------------------------------------------------------

@app.route("/api/sessions", methods=["GET"])
def api_list_sessions():
    """List all .session files with metadata."""
    from helper.premium_account_manager import list_sessions_sync
    sessions = list_sessions_sync()
    return jsonify(sessions)


@app.route("/api/sessions/<phone>", methods=["DELETE"])
def api_delete_session(phone):
    """Delete a session file and optionally remove from config."""
    from helper.premium_account_manager import delete_session_sync
    result = delete_session_sync(phone)
    # Also remove from config
    cfg = read_config()
    cfg["accounts"] = [a for a in cfg["accounts"] if a["phone"] != phone]
    write_config(cfg)
    return jsonify(result)


@app.route("/api/sessions/validate", methods=["POST"])
def api_validate_sessions():
    """Validate all session files by attempting login."""
    from helper.premium_account_manager import validate_sessions_async

    def target():
        import asyncio as _asyncio
        try:
            results = _asyncio.run(validate_sessions_async())
            socketio.emit("session_validation_result", {"results": results})
            emit_log(f"Validated {len(results)} sessions.", "success")
        except Exception as e:
            emit_log(f"Session validation failed: {e}", "error")
            import traceback
            traceback.print_exc()

    t = threading.Thread(target=target, daemon=True)
    t.start()
    return jsonify({"status": "ok", "message": "Validating sessions in background..."})


@app.route("/api/accounts/import-csv", methods=["POST"])
def api_import_from_csv():
    """Bulk import accounts from phone.csv to config.json."""
    from helper.premium_account_manager import import_from_csv_sync
    data = request.get_json() or {}
    api_id = data.get("api_id", None)
    api_hash = data.get("api_hash", None)
    result = import_from_csv_sync(api_id=api_id, api_hash=api_hash)
    if result.get("success"):
        emit_log(result["message"], "success")
    return jsonify(result)


@app.route("/api/accounts/export-csv", methods=["POST"])
def api_export_to_csv():
    """Export all account phones from config.json to phone.csv."""
    from helper.premium_account_manager import export_to_csv_sync
    result = export_to_csv_sync()
    if result.get("success"):
        emit_log(result["message"], "success")
    return jsonify(result)


@app.route("/api/accounts/generate-config", methods=["POST"])
def api_generate_config():
    """Generate full config.json from phone.csv."""
    from helper.premium_account_manager import generate_config_from_csv_sync
    data = request.get_json() or {}
    result = generate_config_from_csv_sync(
        group_source=data.get("group_source", ""),
        group_target=data.get("group_target", ""),
        group_source_username=data.get("group_source_username", ""),
        group_target_username=data.get("group_target_username", ""),
        delay=int(data.get("delay", 10)),
        api_id=data.get("api_id", None),
        api_hash=data.get("api_hash", None),
    )
    if result.get("success"):
        emit_log(result["message"], "success")
    return jsonify(result)


# ---------------------------------------------------------------------------
# Socket.IO - Run operations
# ---------------------------------------------------------------------------

@socketio.on("run_make_config")
def handle_make_config(data):
    """
    Build config.json from dashboard input, then offer to login.
    This creates config directly instead of running the interactive make_config.py.
    """
    try:
        group_source = data.get("group_source", "")
        group_target = data.get("group_target", "")
        group_source_username = data.get("group_source_username", "")
        group_target_username = data.get("group_target_username", "")
        from_date_active = data.get("from_date_active", "UserStatus.RECENTLY")
        auto_join = data.get("auto_join", True)
        spam_check = data.get("spam_check", True)
        wait_time = int(data.get("wait_time", 30))
        use_default_api = data.get("use_default_api", True)
        manual_accounts = data.get("manual_accounts", [])
        use_csv = data.get("use_csv", False)

        DEFAULT_API_ID = 0
        DEFAULT_API_HASH = ""

        config = {
            "group_source": group_source,
            "group_target": group_target,
            "group_source_username": group_source_username,
            "group_target_username": group_target_username,
            "from_date_active": from_date_active,
            "auto_join": auto_join,
            "spam_check": spam_check,
            "wait_time": wait_time,
            "accounts": [],
        }

        if use_csv:
            phones = read_phone_csv()
            for phone in phones:
                p = check_num(phone)
                if p:
                    config["accounts"].append({
                        "phone": p,
                        "api_id": DEFAULT_API_ID,
                        "api_hash": DEFAULT_API_HASH,
                    })
                    emit_log(f"Added from CSV: {p}", "info")

        for acc in manual_accounts:
            p = check_num(acc.get("phone", ""))
            if p:
                api_id = int(acc.get("api_id", DEFAULT_API_ID))
                api_hash = acc.get("api_hash", DEFAULT_API_HASH)
                config["accounts"].append({"phone": p, "api_id": api_id, "api_hash": api_hash})
                emit_log(f"Added manually: {p}", "info")

        write_config(config)
        emit_log(f"Config saved with {len(config['accounts'])} accounts.", "success")
        socketio.emit("operation_complete", {"operation": "make_config", "success": True})

    except Exception as e:
        emit_log(f"Error creating config: {e}", "error")


@socketio.on("run_login")
def handle_login(data):
    """Run login.py for all accounts."""
    emit_log("Starting login for all accounts...", "info")
    run_script_async("login.py", ["l"])


@socketio.on("run_signup")
def handle_signup(data):
    """Run login.py in signup/create mode."""
    emit_log("Starting signup for all accounts...", "info")
    run_script_async("login.py", ["s"])


@socketio.on("run_scrape")
def handle_scrape(data):
    """Run get_data.py to scrape members."""
    method = data.get("method", "username")
    emit_log(f"Scraping members using method: {method}", "info")
    run_script_async("get_data.py", [method])


@socketio.on("run_premium_scrape")
def handle_premium_scrape(data):
    """
    Premium parallel scraper: uses ALL accounts simultaneously.
    Options: hidden_mode, max_members, save_csv
    """
    from helper.premium_scraper import run_premium_scrape as premium_scrape

    config = read_config()
    if not config.get("accounts"):
        emit_log("No accounts in config. Add accounts first.", "error")
        socketio.emit("operation_complete", {"operation": "premium_scrape", "success": False})
        return

    hidden_mode = data.get("hidden_mode", False)
    max_members = int(data.get("max_members", 200000))

    emit_log("=" * 50, "info")
    emit_log("PREMIUM PARALLEL SCRAPER STARTING", "success")
    emit_log(f"Accounts: {len(config['accounts'])} | Hidden Mode: {hidden_mode} | Max Members: {max_members}", "info")
    emit_log("This uses ALL accounts simultaneously for maximum speed.", "info")
    emit_log("=" * 50, "info")

    def log_callback(msg, level="info"):
        emit_log(msg, level)

    def progress_callback(done, total):
        pct = min(100, round((done / max(total, 1)) * 100, 1))
        socketio.emit("premium_scrape_progress", {
            "done": done,
            "total": total,
            "percent": pct,
        })

    def target():
        import asyncio as _asyncio
        try:
            members, admins, stats, json_paths, csv_paths = _asyncio.run(
                premium_scrape(
                    config,
                    log_callback=log_callback,
                    progress_callback=progress_callback,
                    hidden_mode=hidden_mode,
                    max_members=max_members,
                )
            )
            emit_log("=" * 50, "success")
            emit_log(f"PREMIUM SCRAPE COMPLETE: {len(members)} members ready to add", "success")
            emit_log(f"Total scraped: {stats['total_scraped']} | Time: {stats['end_time'] - stats['start_time']:.1f}s", "success")
            emit_log(f"JSON saved: {json_paths[0]}", "success")
            emit_log(f"CSV saved: {csv_paths[0]}", "success")
            emit_log(f"Contacts CSV: {csv_paths[1]}", "success")
            emit_log("=" * 50, "success")
            socketio.emit("operation_complete", {
                "operation": "premium_scrape",
                "success": True,
                "members": len(members),
                "json_path": json_paths[0],
                "csv_path": csv_paths[0],
            })
        except Exception as e:
            emit_log(f"Premium scrape failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "premium_scrape", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


@socketio.on("run_premium_adder")
def handle_premium_adder(data):
    """
    Premium auto-add with configurable sleep intervals.
    Uses PremiumAdder class for round-robin adding across all accounts.
    """
    from helper.premium_adder import run_premium_add as premium_add

    config = read_config()
    if not config.get("accounts"):
        emit_log("No accounts in config. Add accounts first.", "error")
        socketio.emit("operation_complete", {"operation": "premium_adder", "success": False})
        return

    method = data.get("method", "username")
    sleep_interval = float(data.get("sleep_interval", 0) or 0)
    max_adds = int(data.get("max_adds", 0) or 0)
    stop_on_limit = data.get("stop_on_limit", False)

    if sleep_interval <= 0:
        sleep_interval = None  # use auto: 10s / num_accounts

    emit_log("=" * 50, "info")
    emit_log("PREMIUM AUTO-ADD STARTING", "success")
    emit_log(f"Method: {method} | Sleep: {sleep_interval or 'auto'}s | Max: {max_adds or 'unlimited'}", "info")
    emit_log(f"Stop on limit: {stop_on_limit}", "info")
    emit_log("=" * 50, "info")

    def log_callback(msg, level="info"):
        emit_log(msg, level)

    def progress_callback(done, total):
        pct = min(100, round((done / max(total, 1)) * 100, 1))
        socketio.emit("premium_adder_progress", {
            "done": done,
            "total": total,
            "percent": pct,
        })

    def target():
        import asyncio as _asyncio
        try:
            stats = _asyncio.run(
                premium_add(
                    config,
                    log_callback=log_callback,
                    progress_callback=progress_callback,
                    method=method,
                    sleep_interval=sleep_interval,
                    max_adds=max_adds,
                    stop_on_limit=stop_on_limit,
                )
            )
            emit_log("=" * 50, "success")
            emit_log(f"PREMIUM ADD COMPLETE: {stats['added']} added, {stats['skipped']} skipped", "success")
            emit_log(f"Privacy: {stats['privacy']} | Errors: {stats['errors']} | Bots: {stats['bot']}", "success")
            emit_log("=" * 50, "success")
            socketio.emit("operation_complete", {
                "operation": "premium_adder",
                "success": True,
                "added": stats["added"],
                "skipped": stats["skipped"],
                "privacy": stats["privacy"],
                "errors": stats["errors"],
            })
        except Exception as e:
            emit_log(f"Premium adder failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "premium_adder", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


@socketio.on("run_mass_dm")
def handle_mass_dm(data):
    """
    Premium mass DM: send messages to all scraped members.
    Uses all accounts in round-robin fashion.
    """
    from helper.premium_dm import run_premium_dm as premium_dm

    config = read_config()
    if not config.get("accounts"):
        emit_log("No accounts in config. Add accounts first.", "error")
        socketio.emit("operation_complete", {"operation": "mass_dm", "success": False})
        return

    message = data.get("message", "").strip()
    if not message:
        emit_log("No message provided. Enter a message to send.", "error")
        return

    sleep_interval = float(data.get("sleep_interval", 0) or 0)
    max_dms = int(data.get("max_dms", 0) or 0)
    skip_bots = data.get("skip_bots", True)

    if sleep_interval <= 0:
        sleep_interval = None  # auto: 10s / num_accounts

    emit_log("=" * 50, "info")
    emit_log("MASS DM STARTING", "success")
    emit_log(f"Message: {message[:80]}{'...' if len(message) > 80 else ''}", "info")
    emit_log(f"Sleep: {sleep_interval or 'auto'}s | Max: {max_dms or 'unlimited'} | Skip bots: {skip_bots}", "info")
    emit_log("=" * 50, "info")

    def log_callback(msg, level="info"):
        emit_log(msg, level)

    def progress_callback(done, total):
        pct = min(100, round((done / max(total, 1)) * 100, 1))
        socketio.emit("mass_dm_progress", {
            "done": done,
            "total": total,
            "percent": pct,
        })

    def target():
        import asyncio as _asyncio
        try:
            stats = _asyncio.run(
                premium_dm(
                    config,
                    message=message,
                    log_callback=log_callback,
                    progress_callback=progress_callback,
                    sleep_interval=sleep_interval,
                    max_dms=max_dms,
                    skip_bots=skip_bots,
                )
            )
            emit_log("=" * 50, "success")
            emit_log(f"MASS DM COMPLETE: {stats['sent']} sent, {stats['privacy']} privacy-blocked", "success")
            emit_log(f"Flood: {stats['flood']} | Banned: {stats['banned']} | Errors: {stats['errors']}", "success")
            emit_log("=" * 50, "success")
            socketio.emit("operation_complete", {
                "operation": "mass_dm",
                "success": True,
                "sent": stats["sent"],
                "privacy": stats["privacy"],
                "flood": stats["flood"],
                "errors": stats["errors"],
            })
        except Exception as e:
            emit_log(f"Mass DM failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "mass_dm", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


@socketio.on("run_mass_report")
def handle_mass_report(data):
    """
    Premium mass report: report a target channel/group/user using all accounts.
    Supports all Telegram report reason types.
    """
    from helper.premium_report import run_premium_report as premium_report

    config = read_config()
    if not config.get("accounts"):
        emit_log("No accounts in config. Add accounts first.", "error")
        socketio.emit("operation_complete", {"operation": "mass_report", "success": False})
        return

    target = data.get("target", "").strip()
    if not target:
        emit_log("No target specified. Enter a @username, t.me link, or numeric ID.", "error")
        return

    reason = data.get("reason", "spam").strip().lower()
    message = data.get("message", "").strip()
    sleep_interval = float(data.get("sleep_interval", 0) or 0)
    max_reports = int(data.get("max_reports", 0) or 0)

    if sleep_interval <= 0:
        sleep_interval = None  # auto: 10s / num_accounts

    emit_log("=" * 50, "info")
    emit_log("MASS REPORT STARTING", "success")
    emit_log(f"Target: {target} | Reason: {reason} | Sleep: {sleep_interval or 'auto'}s | Max: {max_reports or '1 per account'}", "info")
    emit_log("=" * 50, "info")

    def log_callback(msg, level="info"):
        emit_log(msg, level)

    def progress_callback(done, total):
        pct = min(100, round((done / max(total, 1)) * 100, 1))
        socketio.emit("mass_report_progress", {
            "done": done,
            "total": total,
            "percent": pct,
        })

    def target():
        import asyncio as _asyncio
        try:
            stats = _asyncio.run(
                premium_report(
                    config,
                    target=target,
                    reason=reason,
                    message=message,
                    log_callback=log_callback,
                    progress_callback=progress_callback,
                    sleep_interval=sleep_interval,
                    max_reports=max_reports,
                )
            )
            emit_log("=" * 50, "success")
            emit_log(f"MASS REPORT COMPLETE: {stats['reported']} reports sent", "success")
            emit_log(f"Flood: {stats['flood']} | Banned: {stats['banned']} | Errors: {stats['errors']}", "success")
            emit_log("=" * 50, "success")
            socketio.emit("operation_complete", {
                "operation": "mass_report",
                "success": True,
                "reported": stats["reported"],
                "flood": stats["flood"],
                "errors": stats["errors"],
            })
        except Exception as e:
            emit_log(f"Mass report failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "mass_report", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


# ─── Premium Group Actions (Feature 6) ──────────────────────────────────

@socketio.on("run_premium_join")
def handle_premium_join(data):
    """Join all accounts to a specified group."""
    group_id = data.get("group_id", "").strip()
    mode = data.get("mode", "single")  # single or both
    sleep_interval = float(data.get("sleep_interval", 0) or 0)

    if not group_id and mode == "single":
        emit_log("Group ID is required for join.", "error")
        return

    if mode == "both":
        group_source = data.get("group_source", "").strip() or group_id
        group_target = data.get("group_target", "").strip()
    else:
        group_source = group_id

    cfg = read_config()
    total = len(cfg.get("accounts", []))

    def progress_callback(done, total_count):
        pct = round((done / total_count) * 100) if total_count > 0 else 0
        socketio.emit("group_actions_progress", {
            "done": done,
            "total": total_count,
            "percent": pct,
            "action": "join",
        })

    def target():
        import asyncio as _asyncio
        try:
            from helper.premium_group_actions import (
                run_premium_join, run_premium_join_both
            )

            if mode == "both":
                if not group_target:
                    emit_log("Target group ID is required for 'both' mode.", "error")
                    socketio.emit("operation_complete", {"operation": "premium_join", "success": False})
                    return

                emit_log(f"Joining {total} accounts to SOURCE={group_source} and TARGET={group_target}...", "info")
                result = _asyncio.run(run_premium_join_both(
                    cfg, group_source, group_target, sleep_interval,
                    log_callback=emit_log, progress_callback=progress_callback,
                ))
                socketio.emit("operation_complete", {
                    "operation": "premium_join",
                    "success": result.get("success", False),
                    "source_joined": result.get("source_joined", 0),
                    "target_joined": result.get("target_joined", 0),
                })
            else:
                emit_log(f"Joining {total} accounts to group {group_source}...", "info")
                result = _asyncio.run(run_premium_join(
                    cfg, group_source, sleep_interval,
                    log_callback=emit_log, progress_callback=progress_callback,
                ))
                socketio.emit("operation_complete", {
                    "operation": "premium_join",
                    "success": result.get("success", False),
                    "joined": result.get("joined", 0),
                    "failed": result.get("failed", 0),
                })
        except Exception as e:
            emit_log(f"Premium join failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "premium_join", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


@socketio.on("run_premium_leave")
def handle_premium_leave(data):
    """Leave all accounts from a specified group."""
    group_id = data.get("group_id", "").strip()
    mode = data.get("mode", "single")  # single or both
    sleep_interval = float(data.get("sleep_interval", 0) or 0)

    if not group_id and mode == "single":
        emit_log("Group ID is required for leave.", "error")
        return

    if mode == "both":
        group_source = data.get("group_source", "").strip() or group_id
        group_target = data.get("group_target", "").strip()
    else:
        group_source = group_id

    cfg = read_config()
    total = len(cfg.get("accounts", []))

    def progress_callback(done, total_count):
        pct = round((done / total_count) * 100) if total_count > 0 else 0
        socketio.emit("group_actions_progress", {
            "done": done,
            "total": total_count,
            "percent": pct,
            "action": "leave",
        })

    def target():
        import asyncio as _asyncio
        try:
            from helper.premium_group_actions import (
                run_premium_leave, run_premium_leave_both
            )

            if mode == "both":
                if not group_target:
                    emit_log("Target group ID is required for 'both' mode.", "error")
                    socketio.emit("operation_complete", {"operation": "premium_leave", "success": False})
                    return

                emit_log(f"Leaving {total} accounts from SOURCE={group_source} and TARGET={group_target}...", "info")
                result = _asyncio.run(run_premium_leave_both(
                    cfg, group_source, group_target, sleep_interval,
                    log_callback=emit_log, progress_callback=progress_callback,
                ))
                socketio.emit("operation_complete", {
                    "operation": "premium_leave",
                    "success": result.get("success", False),
                    "source_left": result.get("source_left", 0),
                    "target_left": result.get("target_left", 0),
                })
            else:
                emit_log(f"Leaving {total} accounts from group {group_source}...", "info")
                result = _asyncio.run(run_premium_leave(
                    cfg, group_source, sleep_interval,
                    log_callback=emit_log, progress_callback=progress_callback,
                ))
                socketio.emit("operation_complete", {
                    "operation": "premium_leave",
                    "success": result.get("success", False),
                    "left": result.get("left", 0),
                    "failed": result.get("failed", 0),
                })
        except Exception as e:
            emit_log(f"Premium leave failed: {e}", "error")
            import traceback
            traceback.print_exc()
            socketio.emit("operation_complete", {"operation": "premium_leave", "success": False})

    t = threading.Thread(target=target, daemon=True)
    t.start()


@socketio.on("run_add_members")
def handle_add_members(data):
    """Run add_member.py."""
    method = data.get("method", "username")
    emit_log(f"Adding members using method: {method}", "info")
    run_script_async("add_member.py", [method])


@socketio.on("run_leave")
def handle_leave(data):
    """Run leave_group.py."""
    option = data.get("option", "1")
    emit_log(f"Leaving groups (option {option})...", "info")
    run_script_async("leave_group.py", [option])


@socketio.on("request_count_update")
def handle_count_request():
    """Push current count to client."""
    socketio.emit("count_update", read_current_count())


# ---------------------------------------------------------------------------
# Background count poller
# ---------------------------------------------------------------------------

def count_poller():
    """Periodically emit count updates to clients."""
    import time
    while True:
        time.sleep(2)
        try:
            socketio.emit("count_update", read_current_count())
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Start count poller in background
    poller_thread = threading.Thread(target=count_poller, daemon=True)
    poller_thread.start()

    print("\n" + "=" * 60)
    print("  Telegram Adder Tool - Web Dashboard")
    print("  Open http://127.0.0.1:5000 in your browser")
    print("=" * 60 + "\n")

    socketio.run(app, host="127.0.0.1", port=5000, debug=False, allow_unsafe_werkzeug=True)