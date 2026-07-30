"""
Premium Account Manager (Feature 5) Dry-Run Tests
==================================================
Tests all code paths in helper/premium_account_manager.py
without making real Telegram API calls.
"""

import os
import sys
import json
import csv
import tempfile
import asyncio
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock, mock_open, ANY

# ──────────────────────────────────────────────
# Test helpers
# ──────────────────────────────────────────────

passed = 0
failed = 0


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))


def make_temp_dir():
    """Create a temporary directory with session/ subdir."""
    tmp = tempfile.mkdtemp(prefix="test_acct_mgr_")
    session_dir = Path(tmp) / "session"
    session_dir.mkdir(exist_ok=True)
    return tmp, session_dir


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for row in rows:
            writer.writerow(row)


# ──────────────────────────────────────────────
# Test 1: Constructor
# ──────────────────────────────────────────────

async def test_constructor():
    """Test PremiumAccountManager initialization."""
    print("\n[Test 1] Constructor")
    from helper.premium_account_manager import PremiumAccountManager

    # Default
    mgr = PremiumAccountManager()
    check("default log is callable", callable(mgr.log))
    check("_log method exists", hasattr(mgr, "_log"))

    # With callback
    log_msgs = []

    def cb(msg, level=None):
        log_msgs.append((msg, level))

    mgr2 = PremiumAccountManager(log_callback=cb)
    mgr2._log("test", "info")
    check("log_callback invoked", len(log_msgs) == 1)
    check("log message correct", log_msgs[0][0] == "test")
    check("log level correct", log_msgs[0][1] == "info")

    # No callback - should not raise
    mgr3 = PremiumAccountManager()
    try:
        mgr3._log("no cb", "info")
        check("no callback - no error", True)
    except Exception:
        check("no callback - no error", False)

    print(f"  Test 1 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 2: _check_num utility
# ──────────────────────────────────────────────

async def test_check_num():
    """Test phone number normalization."""
    print("\n[Test 2] _check_num utility")
    from helper.premium_account_manager import _check_num

    check("plain digits", _check_num("1234567890") == "1234567890")
    check("with +", _check_num("+1234567890") == "1234567890")
    check("with spaces", _check_num("123 456 7890") == "1234567890")
    check("with dashes", _check_num("123-456-7890") == "1234567890")
    check("with parens", _check_num("(123) 456-7890") == "1234567890")
    check("int input", _check_num(1234567890) == "1234567890")
    check("mixed format", _check_num("+1 (234) 567-890") == "1234567890")
    check("empty string", _check_num("") is None)
    check("non-digit", _check_num("abc") is None)
    check("None-like", _check_num("   ") is None)

    print(f"  Test 2 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 3: list_sessions
# ──────────────────────────────────────────────

async def test_list_sessions():
    """Test listing session files."""
    print("\n[Test 3] list_sessions")
    from helper.premium_account_manager import PremiumAccountManager

    # Empty directory
    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            mgr = PremiumAccountManager()
            result = mgr.list_sessions()
            check("empty dir returns empty list", result == [])

    # Directory doesn't exist
    with patch("helper.premium_account_manager.SESSION_DIR", Path("/nonexistent/path")):
        mgr = PremiumAccountManager()
        result = mgr.list_sessions()
        check("nonexistent dir returns empty list", result == [])

    # With session files
    (session_dir / "+911111111111.session").write_text("")
    (session_dir / "+911111111112.session").write_text("x" * 2048)  # 2KB
    (session_dir / "not_a_session.txt").write_text("")  # non-session file

    config_data = {"accounts": [{"phone": "+911111111111", "api_id": 1, "api_hash": "x"}]}
    write_json(config_path, config_data)

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            mgr = PremiumAccountManager()
            result = mgr.list_sessions()

            check("found 2 sessions", len(result) == 2)
            check("sorted by phone", result[0]["phone"] < result[1]["phone"])
            check("filename correct", result[0]["filename"].endswith(".session"))
            check("phone from filename", result[0]["phone"].startswith("+"))
            check("size_kb present", "size_kb" in result[0])
            check("in_config True for account 1", result[0]["in_config"] is True)
            check("in_config False for account 2", result[1]["in_config"] is False)

    # Cleanup
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 3 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 4: delete_session
# ──────────────────────────────────────────────

async def test_delete_session():
    """Test session file deletion."""
    print("\n[Test 4] delete_session")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    session_file = session_dir / "+911111111111.session"
    session_file.write_text("mock session data")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        mgr = PremiumAccountManager()

        # Delete non-existent session
        result = mgr.delete_session("+919999999999")
        check("not found - deleted False", result["deleted"] is False)
        check("not found message", "not found" in result["message"].lower())

        # Delete existing session
        result = mgr.delete_session("+911111111111")
        check("deleted True", result["deleted"] is True)
        check("file removed", not session_file.exists())

        # Delete again (already gone)
        result = mgr.delete_session("+911111111111")
        check("delete missing - deleted False", result["deleted"] is False)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 4 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 5: upload_session
# ──────────────────────────────────────────────

async def test_upload_session():
    """Test session file upload."""
    print("\n[Test 5] upload_session")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    # Create a source session file
    src_dir = Path(tmp) / "uploads"
    src_dir.mkdir()
    src_file = src_dir / "+919999999999.session"
    src_file.write_text("mock session")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            mgr = PremiumAccountManager()

            # Non-existent source
            result = mgr.upload_session(str(src_dir / "nonexistent.session"))
            check("nonexistent - success False", result["success"] is False)

            # Non-session file
            txt_file = src_dir / "test.txt"
            txt_file.write_text("not a session")
            result = mgr.upload_session(str(txt_file))
            check("non-session - success False", result["success"] is False)
            check("non-session message", "only .session" in result["message"].lower())

            # Successful upload
            result = mgr.upload_session(str(src_file))
            check("upload success True", result["success"] is True)
            check("upload message", "uploaded" in result["message"].lower())
            check("phone returned", result["phone"] == "+919999999999")

            # Check file was copied
            dest = session_dir / "+919999999999.session"
            check("file copied to session dir", dest.exists())

            # Check auto-added to config
            cfg = json.loads(config_path.read_text())
            config_phones = [a["phone"] for a in cfg["accounts"]]
            check("auto-added to config", "+919999999999" in config_phones)

            # Upload again (already exists, should update file)
            result = mgr.upload_session(str(src_file))
            check("re-upload still succeeds", result["success"] is True)
            check("not auto-added again", result["auto_added_to_config"] is False)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 5 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 6: import_from_csv
# ──────────────────────────────────────────────

async def test_import_from_csv():
    """Test bulk import from phone.csv to config.json."""
    print("\n[Test 6] import_from_csv")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, _ = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    csv_path = Path(tmp) / "phone.csv"

    # Empty CSV
    write_json(config_path, {"accounts": []})
    write_csv(csv_path, [])

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.import_from_csv()
            check("empty csv - success False", result["success"] is False)
            check("empty csv message", "empty" in result["message"].lower())

    # CSV with phones
    write_csv(csv_path, [
        ["+911111111111"],
        ["+911111111112"],
        ["+911111111113"],
    ])
    write_json(config_path, {"accounts": []})

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.import_from_csv(api_id=12345, api_hash="abc123")
            check("import success True", result["success"] is True)
            check("added 3", result["added"] == 3)
            check("skipped 0", result["skipped"] == 0)
            check("invalid 0", result["invalid"] == 0)
            check("total_csv 3", result["total_csv"] == 3)

            cfg = json.loads(config_path.read_text())
            check("config has 3 accounts", len(cfg["accounts"]) == 3)
            check("api_id stored", cfg["accounts"][0]["api_id"] == 12345)
            check("api_hash stored", cfg["accounts"][0]["api_hash"] == "abc123")

    # CSV with existing + invalid phones
    write_csv(csv_path, [
        ["+911111111111"],  # already in config
        ["+911111111112"],  # already in config
        ["+911111111113"],  # already in config
        ["+911111111114"],  # new
        ["invalid_phone"],  # invalid
        ["+911111111115"],  # new
    ])
    # Keep existing config with 3 accounts
    write_json(config_path, {"accounts": [
        {"phone": "911111111111", "api_id": 1, "api_hash": "x"},
        {"phone": "911111111112", "api_id": 1, "api_hash": "x"},
        {"phone": "911111111113", "api_id": 1, "api_hash": "x"},
    ]})

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.import_from_csv()
            check("import success True", result["success"] is True)
            check("added 2 new", result["added"] == 2)
            check("skipped 3 existing", result["skipped"] == 3)
            check("invalid 1", result["invalid"] == 1)
            check("total_csv 6", result["total_csv"] == 6)

            cfg = json.loads(config_path.read_text())
            check("config now has 5 accounts", len(cfg["accounts"]) == 5)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 6 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 7: export_to_csv
# ──────────────────────────────────────────────

async def test_export_to_csv():
    """Test bulk export from config.json to phone.csv."""
    print("\n[Test 7] export_to_csv")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, _ = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    csv_path = Path(tmp) / "phone.csv"

    # Empty config
    write_json(config_path, {"accounts": []})

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.export_to_csv()
            check("export success True", result["success"] is True)
            check("count 0", result["count"] == 0)
            check("csv file created", csv_path.exists())

    # Config with accounts
    write_json(config_path, {"accounts": [
        {"phone": "+911111111111", "api_id": 1, "api_hash": "x"},
        {"phone": "+911111111112", "api_id": 1, "api_hash": "x"},
        {"phone": "+911111111113", "api_id": 1, "api_hash": "x"},
    ]})

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.export_to_csv()
            check("export success True", result["success"] is True)
            check("count 3", result["count"] == 3)

            # Verify csv content
            with open(csv_path, "r", newline="") as f:
                reader = csv.reader(f)
                rows = list(reader)
            check("csv has 3 rows", len(rows) == 3)
            check("csv row 1", rows[0][0] == "911111111111")
            check("csv row 2", rows[1][0] == "911111111112")
            check("csv row 3", rows[2][0] == "911111111113")

    # Config with invalid phone
    write_json(config_path, {"accounts": [
        {"phone": "+911111111111", "api_id": 1, "api_hash": "x"},
        {"phone": "invalid", "api_id": 1, "api_hash": "x"},
        {"phone": "+911111111113", "api_id": 1, "api_hash": "x"},
    ]})

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.export_to_csv()
            check("export skips invalid", result["count"] == 2)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 7 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 8: generate_config_from_csv
# ──────────────────────────────────────────────

async def test_generate_config():
    """Test full config generation from phone.csv."""
    print("\n[Test 8] generate_config_from_csv")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, _ = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    csv_path = Path(tmp) / "phone.csv"

    # Empty CSV
    write_csv(csv_path, [])

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.generate_config_from_csv(
                group_source="123",
                group_target="456",
                group_source_username="@src",
                group_target_username="@tgt",
                delay=15,
            )
            check("empty csv - success False", result["success"] is False)

    # CSV with phones
    write_csv(csv_path, [
        ["+911111111111"],
        ["+911111111112"],
        ["+911111111113"],
    ])

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.generate_config_from_csv(
                group_source="123",
                group_target="456",
                group_source_username="@src",
                group_target_username="@tgt",
                delay=15,
                api_id=99999,
                api_hash="custom_hash",
            )
            check("generate success True", result["success"] is True)
            check("account_count 3", result["account_count"] == 3)

            cfg = json.loads(config_path.read_text())
            check("group_source set", cfg["group_source"] == "123")
            check("group_target set", cfg["group_target"] == "456")
            check("group_source_username set", cfg["group_source_username"] == "@src")
            check("group_target_username set", cfg["group_target_username"] == "@tgt")
            check("delay set", cfg["wait_time"] == 15)
            check("from_date_active set", cfg["from_date_active"] == "UserStatus.RECENTLY")
            check("auto_join True", cfg["auto_join"] is True)
            check("spam_check True", cfg["spam_check"] is True)
            check("api_id custom", cfg["accounts"][0]["api_id"] == 99999)

    # CSV with duplicate phones
    write_csv(csv_path, [
        ["+911111111111"],
        ["+911111111111"],  # duplicate
        ["+911111111112"],
    ])

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.generate_config_from_csv(
                group_source="123", group_target="456",
                group_source_username="@s", group_target_username="@t",
            )
            check("duplicates removed", result["account_count"] == 2)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 8 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 9: _read_config / _write_config
# ──────────────────────────────────────────────

async def test_config_io():
    """Test internal config read/write."""
    print("\n[Test 9] _read_config / _write_config")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, _ = make_temp_dir()
    config_path = Path(tmp) / "config.json"

    # Config doesn't exist
    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        mgr = PremiumAccountManager()
        cfg = mgr._read_config()
        check("no config returns default", cfg == {"accounts": []})

    # Write then read
    test_config = {"accounts": [{"phone": "123", "api_id": 1, "api_hash": "x"}]}
    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        mgr = PremiumAccountManager()
        mgr._write_config(test_config)
        check("config file written", config_path.exists())
        cfg = mgr._read_config()
        check("read back matches", cfg == test_config)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 9 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 10: _read_phone_csv / _write_phone_csv
# ──────────────────────────────────────────────

async def test_csv_io():
    """Test internal CSV read/write."""
    print("\n[Test 10] _read_phone_csv / _write_phone_csv")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, _ = make_temp_dir()
    csv_path = Path(tmp) / "phone.csv"

    # CSV doesn't exist
    with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
        mgr = PremiumAccountManager()
        phones = mgr._read_phone_csv()
        check("no csv returns empty list", phones == [])

    # Write then read
    with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
        mgr = PremiumAccountManager()
        mgr._write_phone_csv(["111", "222", "333"])
        check("csv file written", csv_path.exists())

        phones = mgr._read_phone_csv()
        check("read 3 phones", len(phones) == 3)
        check("phone 1", phones[0] == "111")
        check("phone 2", phones[1] == "222")
        check("phone 3", phones[2] == "333")

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 10 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 11: validate_sessions (async)
# ──────────────────────────────────────────────

async def test_validate_sessions():
    """Test async session validation."""
    print("\n[Test 11] validate_sessions")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    # Create mock session files
    (session_dir / "+911111111111.session").write_text("")
    (session_dir / "+911111111112.session").write_text("")
    (session_dir / "+911111111113.session").write_text("")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            with patch("pyrogram.Client") as MockClient:
                from pyrogram.errors import AuthKeyUnregistered, RPCError

                # Mock 3 different outcomes
                call_count = [0]

                def make_mock_client(phone):
                    mock = MagicMock()
                    mock.__aenter__ = AsyncMock(return_value=mock)
                    mock.__aexit__ = AsyncMock(return_value=False)

                    async def get_me():
                        call_count[0] += 1
                        if call_count[0] == 1:
                            # Valid
                            me = MagicMock()
                            me.username = "testuser"
                            me.first_name = "Test"
                            return me
                        elif call_count[0] == 2:
                            raise AuthKeyUnregistered()
                        else:
                            raise RPCError("Some RPC error")

                    mock.get_me = AsyncMock(side_effect=get_me)
                    return mock

                MockClient.side_effect = lambda phone, workdir=None: make_mock_client(phone)

                mgr = PremiumAccountManager()
                results = await mgr.validate_sessions()

                check("3 results", len(results) == 3)
                check("result 1 valid", results[0]["valid"] is True)
                check("result 1 username", "testuser" in results[0]["message"])
                check("result 2 invalid", results[1]["valid"] is False)
                check("result 2 expired", "expired" in results[1]["message"].lower() or "unregistered" in results[1]["message"].lower())
                check("result 3 invalid", results[2]["valid"] is False)
                check("result 3 rpc error", "RPC" in results[2]["message"])

    # Empty sessions
    empty_dir = Path(tmp) / "empty_sessions"
    empty_dir.mkdir()
    with patch("helper.premium_account_manager.SESSION_DIR", empty_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            mgr = PremiumAccountManager()
            results = await mgr.validate_sessions()
            check("empty sessions returns empty", results == [])

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 11 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 12: Sync wrappers
# ──────────────────────────────────────────────

async def test_sync_wrappers():
    """Test synchronous convenience wrappers."""
    print("\n[Test 12] Sync wrappers")
    from helper.premium_account_manager import (
        list_sessions_sync,
        import_from_csv_sync,
        export_to_csv_sync,
        delete_session_sync,
        generate_config_from_csv_sync,
    )

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    csv_path = Path(tmp) / "phone.csv"

    # list_sessions_sync
    write_json(config_path, {"accounts": []})
    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            result = list_sessions_sync()
            check("list_sessions_sync returns list", isinstance(result, list))

    # import_from_csv_sync
    write_csv(csv_path, [["+911111111111"]])
    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            result = import_from_csv_sync(api_id=1, api_hash="x")
            check("import_from_csv_sync success", result["success"] is True)
            check("import_from_csv_sync added 1", result["added"] == 1)

    # export_to_csv_sync
    write_json(config_path, {"accounts": [
        {"phone": "+911111111111", "api_id": 1, "api_hash": "x"},
    ]})
    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            result = export_to_csv_sync()
            check("export_to_csv_sync success", result["success"] is True)
            check("export_to_csv_sync count 1", result["count"] == 1)

    # delete_session_sync
    (session_dir / "+911111111111.session").write_text("")
    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        result = delete_session_sync("+911111111111")
        check("delete_session_sync deleted", result["deleted"] is True)

    # generate_config_from_csv_sync
    write_csv(csv_path, [["+911111111111"], ["+911111111112"]])
    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            result = generate_config_from_csv_sync(
                group_source="s", group_target="t",
                group_source_username="@s", group_target_username="@t",
            )
            check("generate_config_from_csv_sync success", result["success"] is True)
            check("generate_config_from_csv_sync count 2", result["account_count"] == 2)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 12 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 13: validate_sessions_async wrapper
# ──────────────────────────────────────────────

async def test_validate_async_wrapper():
    """Test the async validate_sessions_async wrapper."""
    print("\n[Test 13] validate_sessions_async wrapper")
    from helper.premium_account_manager import validate_sessions_async

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            with patch("pyrogram.Client") as MockClient:
                mock = MagicMock()
                mock.__aenter__ = AsyncMock(return_value=mock)
                mock.__aexit__ = AsyncMock(return_value=False)
                me = MagicMock()
                me.username = "test"
                me.first_name = "Test"
                mock.get_me = AsyncMock(return_value=me)
                MockClient.return_value = mock

                # Create a session file so the wrapper finds something
                (session_dir / "+919999999999.session").write_text("")

                result = await validate_sessions_async()
                check("validate_sessions_async returns list", isinstance(result, list))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 13 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 14: Dashboard integration
# ──────────────────────────────────────────────

async def test_dashboard_integration():
    """Test that dashboard routes are properly connected."""
    print("\n[Test 14] Dashboard integration")

    # Check that dashboard app imports the account manager functions
    sys.path.insert(0, str(Path(__file__).resolve().parent / "dashboard"))
    try:
        from app import (
            api_list_sessions,
            api_delete_session,
            api_validate_sessions,
            api_import_from_csv,
            api_export_to_csv,
            api_generate_config,
        )
        check("api_list_sessions imported", callable(api_list_sessions))
        check("api_delete_session imported", callable(api_delete_session))
        check("api_validate_sessions imported", callable(api_validate_sessions))
        check("api_import_from_csv imported", callable(api_import_from_csv))
        check("api_export_to_csv imported", callable(api_export_to_csv))
        check("api_generate_config imported", callable(api_generate_config))
    except Exception as e:
        check("dashboard imports", False, str(e))

    print(f"  Test 14 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 15: Default API credentials
# ──────────────────────────────────────────────

async def test_default_credentials():
    """Test that default API ID and hash are used when not provided."""
    print("\n[Test 15] Default API credentials")
    from helper.premium_account_manager import (
        DEFAULT_API_ID,
        DEFAULT_API_HASH,
        PremiumAccountManager,
    )

    check("DEFAULT_API_ID is int", isinstance(DEFAULT_API_ID, int))
    check("DEFAULT_API_HASH is str", isinstance(DEFAULT_API_HASH, str))
    check("DEFAULT_API_HASH not empty", len(DEFAULT_API_HASH) > 0)

    tmp, _ = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    csv_path = Path(tmp) / "phone.csv"
    write_json(config_path, {"accounts": []})
    write_csv(csv_path, [["+911111111111"]])

    with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
        with patch("helper.premium_account_manager.PHONE_CSV_PATH", csv_path):
            mgr = PremiumAccountManager()
            result = mgr.import_from_csv()  # No api_id/api_hash provided
            check("import uses defaults", result["success"] is True)

            cfg = json.loads(config_path.read_text())
            check("default api_id used", cfg["accounts"][0]["api_id"] == DEFAULT_API_ID)
            check("default api_hash used", cfg["accounts"][0]["api_hash"] == DEFAULT_API_HASH)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 15 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 16: delete_session error handling
# ──────────────────────────────────────────────

async def test_delete_session_error():
    """Test delete_session when os.remove fails."""
    print("\n[Test 16] delete_session error handling")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    session_file = session_dir / "+911111111111.session"
    session_file.write_text("data")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("os.remove", side_effect=PermissionError("Access denied")):
            mgr = PremiumAccountManager()
            result = mgr.delete_session("+911111111111")
            check("deleted False on error", result["deleted"] is False)
            check("error message present", "Failed" in result["message"])

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 16 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 17: upload_session error handling
# ──────────────────────────────────────────────

async def test_upload_session_error():
    """Test upload_session when copy fails."""
    print("\n[Test 17] upload_session error handling")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    src_dir = Path(tmp) / "uploads"
    src_dir.mkdir()
    src_file = src_dir / "+919999999999.session"
    src_file.write_text("mock")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            with patch("shutil.copy2", side_effect=IOError("Disk full")):
                mgr = PremiumAccountManager()
                result = mgr.upload_session(str(src_file))
                check("upload failed - success False", result["success"] is False)
                check("upload error message", "Upload failed" in result["message"])

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 17 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 18: validate_sessions generic exception
# ──────────────────────────────────────────────

async def test_validate_sessions_generic_error():
    """Test validate_sessions with a generic exception."""
    print("\n[Test 18] validate_sessions generic exception")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": []})

    (session_dir / "+911111111111.session").write_text("")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            with patch("pyrogram.Client") as MockClient:
                mock = MagicMock()
                mock.__aenter__ = AsyncMock(return_value=mock)
                mock.__aexit__ = AsyncMock(return_value=False)
                mock.get_me = AsyncMock(side_effect=RuntimeError("Unexpected"))
                MockClient.return_value = mock

                mgr = PremiumAccountManager()
                results = await mgr.validate_sessions()

                check("1 result", len(results) == 1)
                check("result invalid", results[0]["valid"] is False)
                check("generic error message", "Error" in results[0]["message"])

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 18 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 19: Upload session with pre-existing config
# ──────────────────────────────────────────────

async def test_upload_session_existing_config():
    """Test upload_session when phone already in config."""
    print("\n[Test 19] upload_session - phone already in config")
    from helper.premium_account_manager import PremiumAccountManager

    tmp, session_dir = make_temp_dir()
    config_path = Path(tmp) / "config.json"
    write_json(config_path, {"accounts": [
        {"phone": "+919999999999", "api_id": 1, "api_hash": "x"},
    ]})

    src_dir = Path(tmp) / "uploads"
    src_dir.mkdir()
    src_file = src_dir / "+919999999999.session"
    src_file.write_text("mock")

    with patch("helper.premium_account_manager.SESSION_DIR", session_dir):
        with patch("helper.premium_account_manager.CONFIG_PATH", config_path):
            mgr = PremiumAccountManager()
            result = mgr.upload_session(str(src_file))
            check("upload success", result["success"] is True)
            check("not auto-added", result["auto_added_to_config"] is False)

            # Config should still have only 1 account
            cfg = json.loads(config_path.read_text())
            check("config still has 1 account", len(cfg["accounts"]) == 1)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 19 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 20: log_callback with various levels
# ──────────────────────────────────────────────

async def test_log_levels():
    """Test that all log levels work correctly."""
    print("\n[Test 20] Log callback levels")
    from helper.premium_account_manager import PremiumAccountManager

    log_msgs = []

    def cb(msg, level=None):
        log_msgs.append((msg, level))

    mgr = PremiumAccountManager(log_callback=cb)

    mgr._log("info message", "info")
    mgr._log("success message", "success")
    mgr._log("warning message", "warning")
    mgr._log("error message", "error")

    check("4 log calls", len(log_msgs) == 4)
    check("info level", log_msgs[0][1] == "info")
    check("success level", log_msgs[1][1] == "success")
    check("warning level", log_msgs[2][1] == "warning")
    check("error level", log_msgs[3][1] == "error")

    print(f"  Test 20 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Run all tests
# ──────────────────────────────────────────────

async def run_all():
    print("=" * 60)
    print("Premium Account Manager (Feature 5) Dry-Run Tests")
    print("=" * 60)

    tests = [
        test_constructor,
        test_check_num,
        test_list_sessions,
        test_delete_session,
        test_upload_session,
        test_import_from_csv,
        test_export_to_csv,
        test_generate_config,
        test_config_io,
        test_csv_io,
        test_validate_sessions,
        test_sync_wrappers,
        test_validate_async_wrapper,
        test_dashboard_integration,
        test_default_credentials,
        test_delete_session_error,
        test_upload_session_error,
        test_validate_sessions_generic_error,
        test_upload_session_existing_config,
        test_log_levels,
    ]

    for test in tests:
        try:
            await test()
        except Exception as e:
            import traceback
            print(f"  [ERROR] {test.__name__} raised: {e}")
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"RESULTS: {passed} passed, {failed} failed out of {passed + failed}")
    print("=" * 60)

    if failed:
        print("\nFAILURES:")
        print("  Some checks failed. Review output above for [FAIL] markers.")

    return failed == 0


if __name__ == "__main__":
    success = asyncio.run(run_all())
    sys.exit(0 if success else 1)