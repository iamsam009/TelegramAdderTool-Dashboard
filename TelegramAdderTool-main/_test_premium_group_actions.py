"""
Premium Group Actions (Feature 6) Dry-Run Tests
================================================
Tests all code paths in helper/premium_group_actions.py
without making real Telegram API calls.
"""

import os
import sys
import json
import asyncio
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock, ANY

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
        print(f"  [FAIL] {name}" + (f" -- {detail}" if detail else ""))


def make_config(accounts=None):
    if accounts is None:
        accounts = [
            {"phone": "+911111111111", "api_id": 123, "api_hash": "abc"},
            {"phone": "+911111111112", "api_id": 456, "api_hash": "def"},
            {"phone": "+911111111113", "api_id": 789, "api_hash": "ghi"},
        ]
    return {"accounts": accounts}


def make_mock_client(get_me_result=True, join_side_effect=None, leave_side_effect=None):
    """Create a mock Client that works as async context manager."""
    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(return_value=mock_app)
    mock_app.__aexit__ = AsyncMock(return_value=False)
    mock_app.get_me = AsyncMock(return_value=get_me_result)

    if join_side_effect:
        mock_app.join_chat = AsyncMock(side_effect=join_side_effect)
    else:
        mock_app.join_chat = AsyncMock(return_value=None)

    if leave_side_effect:
        mock_app.leave_chat = AsyncMock(side_effect=leave_side_effect)
    else:
        mock_app.leave_chat = AsyncMock(return_value=None)

    return mock_app


# ──────────────────────────────────────────────
# Test 1: Constructor
# ──────────────────────────────────────────────

async def test_constructor():
    """Test PremiumGroupActions initialization."""
    print("\n[Test 1] Constructor")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    pga = PremiumGroupActions(config)
    check("accounts set", len(pga.accounts) == 3)
    check("_counter is 0", pga._counter == 0)
    check("_total is 3", pga._total == 3)
    check("semaphore created", pga.semaphore is not None)
    check("log_callback is None", pga.log_callback is None)
    check("progress_callback is None", pga.progress_callback is None)

    # With callbacks
    log_msgs = []

    def log_cb(msg, level=None):
        log_msgs.append((msg, level))

    progress = []

    def progress_cb(done, total):
        progress.append((done, total))

    pga2 = PremiumGroupActions(config, log_cb, progress_cb)
    check("log_callback set", pga2.log_callback is log_cb)
    check("progress_callback set", pga2.progress_callback is progress_cb)

    await pga2._log("hello", "info")
    check("log_callback invoked", len(log_msgs) == 1)
    check("log message", log_msgs[0][0] == "hello")
    check("log level", log_msgs[0][1] == "info")

    # No config passed (loads from file or default)
    with patch("helper.premium_group_actions.CONFIG_PATH", Path("/nonexistent")):
        pga3 = PremiumGroupActions()
        check("default accounts empty", pga3.accounts == [])

    print(f"  Test 1 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 2: _load_config
# ──────────────────────────────────────────────

async def test_load_config():
    """Test _load_config behavior."""
    print("\n[Test 2] _load_config")
    from helper.premium_group_actions import PremiumGroupActions
    import tempfile

    # File doesn't exist
    with patch("helper.premium_group_actions.CONFIG_PATH", Path("/nonexistent")):
        pga = PremiumGroupActions.__new__(PremiumGroupActions)
        cfg = pga._load_config()
        check("no config returns default", cfg == {"accounts": []})

    # File exists with data
    tmp = tempfile.mkdtemp(prefix="test_ga_")
    cfg_path = Path(tmp) / "config.json"
    cfg_path.write_text(json.dumps({"accounts": [{"phone": "1"}], "group_source": "test"}))

    with patch("helper.premium_group_actions.CONFIG_PATH", cfg_path):
        pga2 = PremiumGroupActions.__new__(PremiumGroupActions)
        cfg2 = pga2._load_config()
        check("loaded accounts", len(cfg2["accounts"]) == 1)
        check("loaded group_source", cfg2["group_source"] == "test")

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 2 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 3: _load_device
# ──────────────────────────────────────────────

async def test_load_device():
    """Test _load_device behavior."""
    print("\n[Test 3] _load_device")
    from helper.premium_group_actions import PremiumGroupActions
    import tempfile

    pga = PremiumGroupActions.__new__(PremiumGroupActions)

    # No device file
    with patch("helper.premium_group_actions.DEVICE_PATH", Path("/nonexistent")):
        model, ver = pga._load_device()
        check("default model", model == "iPhone 15")
        check("default version", ver == "iOS 17.0")

    # Device file with data
    tmp = tempfile.mkdtemp(prefix="test_ga_")
    dev_path = Path(tmp) / "device.json"
    dev_path.write_text(json.dumps([
        {"device_model": "Samsung S24", "system_version": "Android 14"},
        {"device_model": "Pixel 8", "system_version": "Android 14"},
    ]))

    with patch("helper.premium_group_actions.DEVICE_PATH", dev_path):
        model2, ver2 = pga._load_device()
        check("device loaded", model2 in ("Samsung S24", "Pixel 8"))
        check("version loaded", ver2 == "Android 14")

    # Empty device list
    dev_path.write_text(json.dumps([]))
    with patch("helper.premium_group_actions.DEVICE_PATH", dev_path):
        model3, ver3 = pga._load_device()
        check("empty list defaults", model3 == "iPhone 15")

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"  Test 3 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 4: _join_with_account — success
# ──────────────────────────────────────────────

async def test_join_success():
    """Test join success path."""
    print("\n[Test 4] _join_with_account - success")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []
    progress = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)),
                              progress_callback=lambda d, t: progress.append((d, t)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status joined", result["status"] == "joined")
    check("phone correct", result["phone"] == "+911111111111")
    check("index is 1", result["index"] == 1)
    check("counter incremented", pga._counter == 1)
    check("progress called", len(progress) == 1)
    check("progress values", progress[0] == (1, 3))
    check("success log", any("joined" in m[0] for m in log_msgs))

    print(f"  Test 4 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 5: _join_with_account — already participant
# ──────────────────────────────────────────────

async def test_join_already_participant():
    """Test join when user is already a participant."""
    print("\n[Test 5] _join_with_account - already participant")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import UserAlreadyParticipant

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(join_side_effect=UserAlreadyParticipant())
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status already_participant", result["status"] == "already_participant")
    check("log contains already", any("already" in m[0].lower() for m in log_msgs))

    print(f"  Test 5 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 6: _join_with_account — FloodWait
# ──────────────────────────────────────────────

async def test_join_floodwait():
    """Test join FloodWait handling."""
    print("\n[Test 6] _join_with_account - FloodWait")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import FloodWait

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(join_side_effect=FloodWait(30))
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch("asyncio.sleep", AsyncMock()):
            result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status flood_wait", result["status"] == "flood_wait")
    check("error present", len(result.get("error", "")) > 0)
    check("log contains flood", any("flood" in m[0].lower() for m in log_msgs))

    print(f"  Test 6 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 7: _join_with_account — PeerIdInvalid
# ──────────────────────────────────────────────

async def test_join_invalid_peer():
    """Test join with invalid group ID."""
    print("\n[Test 7] _join_with_account - PeerIdInvalid")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import PeerIdInvalid

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(join_side_effect=PeerIdInvalid())
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status invalid_id", result["status"] == "invalid_id")
    check("log contains invalid", any("invalid" in m[0].lower() for m in log_msgs))

    print(f"  Test 7 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 8: _join_with_account — UserBannedInChannel
# ──────────────────────────────────────────────

async def test_join_banned():
    """Test join when user is banned."""
    print("\n[Test 8] _join_with_account - banned")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import UserBannedInChannel

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(join_side_effect=UserBannedInChannel())
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status banned_or_private", result["status"] == "banned_or_private")
    check("log contains banned", any("banned" in m[0].lower() for m in log_msgs))

    print(f"  Test 8 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 9: _join_with_account — ChannelPrivate
# ──────────────────────────────────────────────

async def test_join_private():
    """Test join when channel is private."""
    print("\n[Test 9] _join_with_account - ChannelPrivate")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import ChannelPrivate

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(join_side_effect=ChannelPrivate())
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status banned_or_private", result["status"] == "banned_or_private")
    check("log contains private", any(("private" in m[0].lower() or "banned" in m[0].lower()) for m in log_msgs))

    print(f"  Test 9 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 10: _join_with_account — RPCError (outer)
# ──────────────────────────────────────────────

async def test_join_rpc_error():
    """Test join RPCError at session level."""
    print("\n[Test 10] _join_with_account - RPCError")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import RPCError

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(side_effect=RPCError("RPC failed"))
    mock_app.__aexit__ = AsyncMock(return_value=False)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = mock_app.__aenter__
        MockClient.return_value.__aexit__ = mock_app.__aexit__

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status error", result["status"] == "error")
    check("error present", "RPC" in result.get("error", ""))
    check("log error level", any("RPC" in m[0] for m in log_msgs))

    print(f"  Test 10 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 11: _join_with_account — generic Exception
# ──────────────────────────────────────────────

async def test_join_generic_exception():
    """Test join with a generic Exception."""
    print("\n[Test 11] _join_with_account - generic Exception")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(side_effect=ValueError("something broke"))
    mock_app.__aexit__ = AsyncMock(return_value=False)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = mock_app.__aenter__
        MockClient.return_value.__aexit__ = mock_app.__aexit__

        result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)

    check("status error", result["status"] == "error")
    check("error msg", "something broke" in result.get("error", ""))
    check("log has error", any("something broke" in m[0] for m in log_msgs))

    print(f"  Test 11 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 12: _leave_with_account — success
# ──────────────────────────────────────────────

async def test_leave_success():
    """Test leave success path."""
    print("\n[Test 12] _leave_with_account - success")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []
    progress = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)),
                              progress_callback=lambda d, t: progress.append((d, t)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._leave_with_account(pga.accounts[0], -1001234567890, 1)

    check("status left", result["status"] == "left")
    check("phone correct", result["phone"] == "+911111111111")
    check("index is 1", result["index"] == 1)
    check("progress called", len(progress) == 1)
    check("success log", any("left" in m[0] for m in log_msgs))

    print(f"  Test 12 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 13: _leave_with_account — FloodWait
# ──────────────────────────────────────────────

async def test_leave_floodwait():
    """Test leave FloodWait handling."""
    print("\n[Test 13] _leave_with_account - FloodWait")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import FloodWait

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(leave_side_effect=FloodWait(60))
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch("asyncio.sleep", AsyncMock()):
            result = await pga._leave_with_account(pga.accounts[0], -1001234567890, 1)

    check("status flood_wait", result["status"] == "flood_wait")
    check("error present", len(result.get("error", "")) > 0)
    check("log contains flood", any("flood" in m[0].lower() for m in log_msgs))

    print(f"  Test 13 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 14: _leave_with_account — PeerIdInvalid
# ──────────────────────────────────────────────

async def test_leave_invalid_peer():
    """Test leave with invalid group ID."""
    print("\n[Test 14] _leave_with_account - PeerIdInvalid")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import PeerIdInvalid

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client(leave_side_effect=PeerIdInvalid())
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga._leave_with_account(pga.accounts[0], -1001234567890, 1)

    check("status invalid_id", result["status"] == "invalid_id")
    check("log contains invalid", any("invalid" in m[0].lower() for m in log_msgs))

    print(f"  Test 14 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 15: _leave_with_account — RPCError (outer)
# ──────────────────────────────────────────────

async def test_leave_rpc_error():
    """Test leave RPCError at session level."""
    print("\n[Test 15] _leave_with_account - RPCError")
    from helper.premium_group_actions import PremiumGroupActions
    from pyrogram.errors import RPCError

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(side_effect=RPCError("RPC died"))
    mock_app.__aexit__ = AsyncMock(return_value=False)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = mock_app.__aenter__
        MockClient.return_value.__aexit__ = mock_app.__aexit__

        result = await pga._leave_with_account(pga.accounts[0], -1001234567890, 1)

    check("status error", result["status"] == "error")
    check("error present", "RPC" in result.get("error", ""))
    check("log has error", any("RPC" in m[0] for m in log_msgs))

    print(f"  Test 15 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 16: _leave_with_account — generic Exception
# ──────────────────────────────────────────────

async def test_leave_generic_exception():
    """Test leave with a generic Exception."""
    print("\n[Test 16] _leave_with_account - generic Exception")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(side_effect=OSError("network down"))
    mock_app.__aexit__ = AsyncMock(return_value=False)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = mock_app.__aenter__
        MockClient.return_value.__aexit__ = mock_app.__aexit__

        result = await pga._leave_with_account(pga.accounts[0], -1001234567890, 1)

    check("status error", result["status"] == "error")
    check("error msg", "network down" in result.get("error", ""))
    check("log has error", any("network down" in m[0] for m in log_msgs))

    print(f"  Test 16 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 17: join_group — empty accounts
# ──────────────────────────────────────────────

async def test_join_group_empty():
    """Test join_group with no accounts."""
    print("\n[Test 17] join_group - empty accounts")
    from helper.premium_group_actions import PremiumGroupActions

    log_msgs = []
    pga = PremiumGroupActions({"accounts": []}, log_callback=lambda m, l: log_msgs.append((m, l)))

    result = await pga.join_group(-1001234567890)
    check("success False", result["success"] is False)
    check("message present", "No accounts" in result["message"])
    check("log has error", any("No accounts" in m[0] for m in log_msgs))

    print(f"  Test 17 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 18: join_group — full flow
# ──────────────────────────────────────────────

async def test_join_group_full():
    """Test join_group with accounts succeeding."""
    print("\n[Test 18] join_group - full flow")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []
    progress = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)),
                              progress_callback=lambda d, t: progress.append((d, t)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga.join_group(-1001234567890)

    check("success True", result["success"] is True)
    check("joined 3", result["joined"] == 3)
    check("failed 0", result["failed"] == 0)
    check("3 results", len(result["results"]) == 3)
    check("all joined", all(r["status"] == "joined" for r in result["results"]))
    check("complete log", any("complete" in m[0].lower() or "Join complete" in m[0] for m in log_msgs))

    print(f"  Test 18 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 19: leave_group — empty accounts
# ──────────────────────────────────────────────

async def test_leave_group_empty():
    """Test leave_group with no accounts."""
    print("\n[Test 19] leave_group - empty accounts")
    from helper.premium_group_actions import PremiumGroupActions

    log_msgs = []
    pga = PremiumGroupActions({"accounts": []}, log_callback=lambda m, l: log_msgs.append((m, l)))

    result = await pga.leave_group(-1001234567890)
    check("success False", result["success"] is False)
    check("message present", "No accounts" in result["message"])

    print(f"  Test 19 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 20: leave_group — full flow
# ──────────────────────────────────────────────

async def test_leave_group_full():
    """Test leave_group with accounts succeeding."""
    print("\n[Test 20] leave_group - full flow")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []
    progress = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)),
                              progress_callback=lambda d, t: progress.append((d, t)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga.leave_group(-1001234567890)

    check("success True", result["success"] is True)
    check("left 3", result["left"] == 3)
    check("failed 0", result["failed"] == 0)
    check("3 results", len(result["results"]) == 3)
    check("all left", all(r["status"] == "left" for r in result["results"]))
    check("complete log", any("Leave complete" in m[0] for m in log_msgs))

    print(f"  Test 20 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 21: join_both — empty accounts
# ──────────────────────────────────────────────

async def test_join_both_empty():
    """Test join_both with no accounts."""
    print("\n[Test 21] join_both - empty accounts")
    from helper.premium_group_actions import PremiumGroupActions

    log_msgs = []
    pga = PremiumGroupActions({"accounts": []}, log_callback=lambda m, l: log_msgs.append((m, l)))

    result = await pga.join_both(-1001111111111, -1002222222222)
    check("success False", result["success"] is False)
    check("message present", "No accounts" in result["message"])

    print(f"  Test 21 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 22: join_both — full flow
# ──────────────────────────────────────────────

async def test_join_both_full():
    """Test join_both with accounts succeeding."""
    print("\n[Test 22] join_both - full flow")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga.join_both(-1001111111111, -1002222222222)

    check("success True", result["success"] is True)
    check("source_joined 3", result["source_joined"] == 3)
    check("target_joined 3", result["target_joined"] == 3)
    check("source_results 3", len(result["source_results"]) == 3)
    check("target_results 3", len(result["target_results"]) == 3)
    check("both groups log", any("Both groups" in m[0] for m in log_msgs))

    print(f"  Test 22 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 23: leave_both — empty accounts
# ──────────────────────────────────────────────

async def test_leave_both_empty():
    """Test leave_both with no accounts."""
    print("\n[Test 23] leave_both - empty accounts")
    from helper.premium_group_actions import PremiumGroupActions

    log_msgs = []
    pga = PremiumGroupActions({"accounts": []}, log_callback=lambda m, l: log_msgs.append((m, l)))

    result = await pga.leave_both(-1001111111111, -1002222222222)
    check("success False", result["success"] is False)
    check("message present", "No accounts" in result["message"])

    print(f"  Test 23 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 24: leave_both — full flow
# ──────────────────────────────────────────────

async def test_leave_both_full():
    """Test leave_both with accounts succeeding."""
    print("\n[Test 24] leave_both - full flow")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga.leave_both(-1001111111111, -1002222222222)

    check("success True", result["success"] is True)
    check("source_left 3", result["source_left"] == 3)
    check("target_left 3", result["target_left"] == 3)
    check("source_results 3", len(result["source_results"]) == 3)
    check("target_results 3", len(result["target_results"]) == 3)
    check("both groups log", any("Both groups" in m[0] for m in log_msgs))

    print(f"  Test 24 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 25: join_group — mixed results
# ──────────────────────────────────────────────

async def test_join_group_mixed():
    """Test join_group with mix of success, already_participant, and failures."""
    print("\n[Test 25] join_group - mixed results")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    async def mock_join(account, group_id, index):
        # Index 1 = success, 2 = already_participant, 3 = invalid_id
        if index == 1:
            return {"phone": account.get("phone"), "status": "joined", "index": index}
        elif index == 2:
            return {"phone": account.get("phone"), "status": "already_participant", "index": index}
        else:
            return {"phone": account.get("phone"), "status": "invalid_id", "index": index,
                    "error": "PeerIdInvalid"}

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch.object(pga, '_join_with_account', side_effect=mock_join):
            result = await pga.join_group(-1001234567890)

    check("success True", result["success"] is True)
    # "joined" and "already_participant" both count as joined
    check("joined 2", result["joined"] == 2)
    check("failed 1", result["failed"] == 1)
    check("3 results", len(result["results"]) == 3)

    statuses = [r["status"] for r in result["results"]]
    check("has joined", "joined" in statuses)
    check("has already_participant", "already_participant" in statuses)
    check("has invalid_id", "invalid_id" in statuses)

    # Verify expected order: index 1 joined, 2 already_participant, 3 invalid_id
    check("result[0] joined", result["results"][0]["status"] == "joined")
    check("result[1] already", result["results"][1]["status"] == "already_participant")
    check("result[2] invalid", result["results"][2]["status"] == "invalid_id")

    print(f"  Test 25 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 26: leave_group — mixed results
# ──────────────────────────────────────────────

async def test_leave_group_mixed():
    """Test leave_group with mix of success and failures."""
    print("\n[Test 26] leave_group - mixed results")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    async def mock_leave(account, group_id, index):
        # Index 1 = success, 2 = flood_wait, 3 = success
        if index == 1:
            return {"phone": account.get("phone"), "status": "left", "index": index}
        elif index == 2:
            return {"phone": account.get("phone"), "status": "flood_wait", "index": index,
                    "error": "A wait of 15 seconds is required"}
        else:
            return {"phone": account.get("phone"), "status": "left", "index": index}

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch.object(pga, '_leave_with_account', side_effect=mock_leave):
            result = await pga.leave_group(-1001234567890)

    check("success True", result["success"] is True)
    check("left 2", result["left"] == 2)
    check("failed 1", result["failed"] == 1)
    check("3 results", len(result["results"]) == 3)

    statuses = [r["status"] for r in result["results"]]
    check("has left", "left" in statuses)
    check("has flood_wait", "flood_wait" in statuses)

    # Verify expected order: index 1 left, 2 flood_wait, 3 left
    check("result[0] left", result["results"][0]["status"] == "left")
    check("result[1] flood_wait", result["results"][1]["status"] == "flood_wait")
    check("result[2] left", result["results"][2]["status"] == "left")

    print(f"  Test 26 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 27: join_group — sleep_interval
# ──────────────────────────────────────────────

async def test_join_group_sleep_interval():
    """Test join_group with sleep_interval > 0."""
    print("\n[Test 27] join_group - sleep_interval")
    from helper.premium_group_actions import PremiumGroupActions

    # Need enough accounts to have 2 batches (batch_size=10, so 2 batches needs 11+ accounts)
    many_accounts = [{"phone": f"+9111111111{i}", "api_id": 123, "api_hash": "x"} for i in range(15)]
    config = {"accounts": many_accounts}
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    sleep_calls = []

    async def mock_sleep(val):
        sleep_calls.append(val)

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch("asyncio.sleep", mock_sleep):
            result = await pga.join_group(-1001234567890, sleep_interval=2.0)

    check("success True", result["success"] is True)
    check("joined 15", result["joined"] == 15)
    check("sleep called", len(sleep_calls) >= 1)
    check("sleep val 2.0", sleep_calls[0] == 2.0)

    print(f"  Test 27 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 28: join_both — sleep_interval
# ──────────────────────────────────────────────

async def test_join_both_sleep_interval():
    """Test join_both with sleep_interval > 0."""
    print("\n[Test 28] join_both - sleep_interval")
    from helper.premium_group_actions import PremiumGroupActions

    sleep_calls = []

    async def mock_sleep(val):
        sleep_calls.append(val)

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch("asyncio.sleep", mock_sleep):
            result = await pga.join_both(-1001111111111, -1002222222222, sleep_interval=1.5)

    check("success True", result["success"] is True)
    check("source_joined 3", result["source_joined"] == 3)
    check("target_joined 3", result["target_joined"] == 3)
    check("sleep called", len(sleep_calls) >= 1)
    check("sleep val 1.5", sleep_calls[0] == 1.5)

    print(f"  Test 28 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 29: leave_both — sleep_interval
# ──────────────────────────────────────────────

async def test_leave_both_sleep_interval():
    """Test leave_both with sleep_interval > 0."""
    print("\n[Test 29] leave_both - sleep_interval")
    from helper.premium_group_actions import PremiumGroupActions

    sleep_calls = []

    async def mock_sleep(val):
        sleep_calls.append(val)

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)
        with patch("asyncio.sleep", mock_sleep):
            result = await pga.leave_both(-1001111111111, -1002222222222, sleep_interval=3.0)

    check("success True", result["success"] is True)
    check("source_left 3", result["source_left"] == 3)
    check("target_left 3", result["target_left"] == 3)
    check("sleep called", len(sleep_calls) >= 1)
    check("sleep val 3.0", sleep_calls[0] == 3.0)

    print(f"  Test 29 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 30: Entry points
# ──────────────────────────────────────────────

async def test_entry_points():
    """Test standalone entry point functions."""
    print("\n[Test 30] Entry points")
    from helper.premium_group_actions import (
        run_premium_join, run_premium_leave,
        run_premium_join_both, run_premium_leave_both,
    )

    config = make_config()
    mock_app = make_mock_client()

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        # run_premium_join
        result = await run_premium_join(config, -1001111111111)
        check("run_premium_join success", result["success"] is True)
        check("run_premium_join joined 3", result["joined"] == 3)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        # run_premium_leave
        result = await run_premium_leave(config, -1001111111111)
        check("run_premium_leave success", result["success"] is True)
        check("run_premium_leave left 3", result["left"] == 3)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        # run_premium_join_both
        result = await run_premium_join_both(config, -1001111111111, -1002222222222)
        check("run_premium_join_both success", result["success"] is True)
        check("run_premium_join_both source 3", result["source_joined"] == 3)

    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        # run_premium_leave_both
        result = await run_premium_leave_both(config, -1001111111111, -1002222222222)
        check("run_premium_leave_both success", result["success"] is True)
        check("run_premium_leave_both source 3", result["source_left"] == 3)

    print(f"  Test 30 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 31: Dashboard integration
# ──────────────────────────────────────────────

async def test_dashboard_integration():
    """Test dashboard app imports and handlers."""
    print("\n[Test 31] Dashboard integration")
    # Verify the module imports cleanly
    from helper.premium_group_actions import PremiumGroupActions
    check("PremiumGroupActions importable", True)

    # Check dashboard imports
    try:
        from dashboard.app import app, socketio
        check("dashboard app imported", True)
        check("dashboard socketio imported", True)
    except Exception as e:
        check("dashboard app imported", False, str(e))
        check("dashboard socketio imported", False, str(e))

    # Check socket handlers exist
    from dashboard.app import handle_premium_join, handle_premium_leave
    check("handle_premium_join importable", callable(handle_premium_join))
    check("handle_premium_leave importable", callable(handle_premium_leave))

    print(f"  Test 31 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 32: join_group — single account
# ──────────────────────────────────────────────

async def test_join_group_single():
    """Test join_group with exactly 1 account (edge case for batching)."""
    print("\n[Test 32] join_group - single account")
    from helper.premium_group_actions import PremiumGroupActions

    config = {"accounts": [{"phone": "+911111111111", "api_id": 123, "api_hash": "abc"}]}
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await pga.join_group(-1001234567890)

    check("success True", result["success"] is True)
    check("joined 1", result["joined"] == 1)
    check("failed 0", result["failed"] == 0)
    check("1 result", len(result["results"]) == 1)

    print(f"  Test 32 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 33: exception in gather
# ──────────────────────────────────────────────

async def test_join_group_exception_in_gather():
    """Test join_group when asyncio.gather captures an exception."""
    print("\n[Test 33] join_group - exception in gather")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    log_msgs = []

    pga = PremiumGroupActions(config, log_callback=lambda m, l: log_msgs.append((m, l)))

    # Mock the inner method to raise a TypeError directly (not a pyrogram error)
    async def raise_exception(account, group_id, index):
        raise RuntimeError("unexpected crash")

    with patch.object(pga, "_join_with_account", raise_exception):
        result = await pga.join_group(-1001234567890)

    check("success True", result["success"] is True)
    # All 3 crashed, so joined=0, failed=3
    check("joined 0", result["joined"] == 0)
    check("failed 3", result["failed"] == 3)
    check("3 results", len(result["results"]) == 3)
    check("all exception status", all(r["status"] == "exception" for r in result["results"]))

    print(f"  Test 33 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 34: _log with no callback
# ──────────────────────────────────────────────

async def test_log_no_callback():
    """Test _log when log_callback is None."""
    print("\n[Test 34] _log - no callback")
    from helper.premium_group_actions import PremiumGroupActions

    pga = PremiumGroupActions.__new__(PremiumGroupActions)
    pga.log_callback = None

    try:
        await pga._log("test message", "info")
        check("no error on log without callback", True)
    except Exception:
        check("no error on log without callback", False)

    print(f"  Test 34 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 35: progress callback not set
# ──────────────────────────────────────────────

async def test_progress_no_callback():
    """Test that no error occurs when progress_callback is None."""
    print("\n[Test 35] progress - no callback")
    from helper.premium_group_actions import PremiumGroupActions

    config = make_config()
    pga = PremiumGroupActions(config)  # No progress_callback

    mock_app = make_mock_client()
    with patch("pyrogram.Client") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_app)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        try:
            result = await pga._join_with_account(pga.accounts[0], -1001234567890, 1)
            check("no error without progress callback", True)
        except Exception:
            check("no error without progress callback", False)

    print(f"  Test 35 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Run all tests
# ──────────────────────────────────────────────

async def run_all():
    global passed, failed

    print("=" * 60)
    print("Premium Group Actions (Feature 6) Dry-Run Tests")
    print("=" * 60)

    tests = [
        test_constructor,
        test_load_config,
        test_load_device,
        test_join_success,
        test_join_already_participant,
        test_join_floodwait,
        test_join_invalid_peer,
        test_join_banned,
        test_join_private,
        test_join_rpc_error,
        test_join_generic_exception,
        test_leave_success,
        test_leave_floodwait,
        test_leave_invalid_peer,
        test_leave_rpc_error,
        test_leave_generic_exception,
        test_join_group_empty,
        test_join_group_full,
        test_leave_group_empty,
        test_leave_group_full,
        test_join_both_empty,
        test_join_both_full,
        test_leave_both_empty,
        test_leave_both_full,
        test_join_group_mixed,
        test_leave_group_mixed,
        test_join_group_sleep_interval,
        test_join_both_sleep_interval,
        test_leave_both_sleep_interval,
        test_entry_points,
        test_dashboard_integration,
        test_join_group_single,
        test_join_group_exception_in_gather,
        test_log_no_callback,
        test_progress_no_callback,
    ]

    for test in tests:
        try:
            await test()
        except Exception as e:
            failed += 1
            print(f"  [FAIL] {test.__name__} raised {type(e).__name__}: {e}")

    print("\n" + "=" * 60)
    print(f"RESULTS: {passed} passed, {failed} failed out of {passed + failed}")
    print("=" * 60)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    exit_code = asyncio.run(run_all())
    sys.exit(exit_code)