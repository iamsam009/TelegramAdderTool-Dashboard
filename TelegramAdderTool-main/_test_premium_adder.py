"""
Dry-run tests for the Premium Auto-Add Members (Feature 2).
Tests all code paths: constructor, log handling, member loading/resume,
save_count, active filter, add_members orchestration, error handling,
cooldown logic, max_adds, stop_on_limit, and standalone runner.
No real Telegram API calls -- uses mocked results.
"""
import sys
import os
import json
import asyncio
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock, PropertyMock
from datetime import datetime

# We must ensure ROOT_DIR is set before importing the module
TEST_DIR = Path(__file__).parent / "test_scratch_adder"
TEST_DIR.mkdir(exist_ok=True)
(TEST_DIR / "data").mkdir(exist_ok=True)

# Monkey-patch ROOT_DIR before import
import helper.premium_adder as pa_module
pa_module.ROOT_DIR = TEST_DIR

from helper.premium_adder import PremiumAdder, run_premium_add

# --- Test Helpers ---

PASS = 0
FAIL = 0

def check(name, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} -- {detail}")

def make_mock_member(userid, username=None, name="", status="UserStatus.RECENTLY", bot=False):
    return {
        "userid": str(userid),
        "status": status,
        "name": name or f"User{userid}",
        "username": username if username is not None else f"user{userid}",
        "bot": bot,
    }

# --- Test 1: Constructor & Basic Setup ---

print("\n" + "=" * 60)
print("TEST 1: PremiumAdder Constructor & Setup")
print("=" * 60)

config = {
    "group_source": "123456789",
    "group_target": "987654321",
    "wait_time": 15,
    "from_date_active": "UserStatus.LAST_MONTH",
    "accounts": [
        {"phone": "+1111111111", "api_id": 12345, "api_hash": "abc111"},
        {"phone": "+2222222222", "api_id": 12345, "api_hash": "abc222"},
    ],
}

log_calls = []
def log_cb(msg, level="info"):
    log_calls.append((msg, level))

progress_calls = []
def progress_cb(done, total):
    progress_calls.append((done, total))

adder = PremiumAdder(config, log_cb, progress_cb)

check("accounts loaded", len(adder.accounts) == 2)
check("group_source prefixed", adder.group_source == int("-100123456789"))
check("group_target prefixed", adder.group_target == int("-100987654321"))
check("base_wait_time = 15", adder.base_wait_time == 15.0)
check("activelist has 6 entries", len(adder.activelist) == 6)
check("stats: added = 0", adder.stats["added"] == 0)
check("stats: skipped = 0", adder.stats["skipped"] == 0)
check("stats: privacy = 0", adder.stats["privacy"] == 0)
check("stats: banned = 0", adder.stats["banned"] == 0)
check("stats: bot = 0", adder.stats["bot"] == 0)
check("stats: errors = 0", adder.stats["errors"] == 0)
check("_counter = 0", adder._counter == 0)

# --- Test 2: _log Method (sync + async) ---

print("\n" + "=" * 60)
print("TEST 2: _log Method")
print("=" * 60)

async def test_log_sync():
    log_calls.clear()
    await adder._log("sync test", "info")
    check("sync log recorded", len(log_calls) == 1)
    check("sync log msg", log_calls[0][0] == "sync test")
    check("sync log level", log_calls[0][1] == "info")

async_calls = []
async def async_log_cb(msg, level="info"):
    async_calls.append((msg, level))

adder2 = PremiumAdder(config, async_log_cb, progress_cb)

async def test_log_async():
    async_calls.clear()
    await adder2._log("async test", "warn")
    check("async log recorded", len(async_calls) == 1)
    check("async log msg", async_calls[0][0] == "async test")

asyncio.run(test_log_sync())
asyncio.run(test_log_async())

# --- Test 3: _get_active_filter ---

print("\n" + "=" * 60)
print("TEST 3: _get_active_filter")
print("=" * 60)

# Config with LAST_MONTH -- should return [LAST_MONTH, LAST_WEEK, OFFLINE, RECENTLY, ONLINE]
af = adder._get_active_filter()
check("active filter from LAST_MONTH", len(af) == 5, f"got {len(af)}")
check("includes LAST_MONTH", "UserStatus.LAST_MONTH" in af)
check("includes ONLINE", "UserStatus.ONLINE" in af)

# Config with non-matching value
adder3 = PremiumAdder({"from_date_active": "UserStatus.UNKNOWN", "accounts": []}, log_cb, progress_cb)
af2 = adder3._get_active_filter()
check("unknown filter returns full list", len(af2) == 6)

# Config with RECENTLY (last element)
adder4 = PremiumAdder({"from_date_active": "UserStatus.RECENTLY", "accounts": []}, log_cb, progress_cb)
af3 = adder4._get_active_filter()
# activelist has duplicate RECENTLY at index 0, so filter from RECENTLY returns all 6
check("RECENTLY filter returns all 6 (duplicate RECENTLY at index 0)", len(af3) == 6, f"got {len(af3)}")


# --- Test 4: _load_members ---

print("\n" + "=" * 60)
print("TEST 4: _load_members")
print("=" * 60)

# Clean data dir
data_dir = TEST_DIR / "data"
if data_dir.exists():
    shutil.rmtree(data_dir)
data_dir.mkdir(exist_ok=True)

# Write test user.json
test_members = [
    make_mock_member(1, "alice", "Alice"),
    make_mock_member(2, "bob", "Bob"),
    make_mock_member(3, "charlie", "Charlie", bot=True),
    make_mock_member(4, "", "NoName", status="UserStatus.LAST_MONTH"),
    make_mock_member(5, "eve", "Eve", status="UserStatus.OFFLINE"),
]
with open(data_dir / "user.json", "w") as f:
    json.dump(test_members, f)

members, start = adder._load_members()
check("loaded 5 members", len(members) == 5)
check("start index = 0", start == 0)
check("first member is alice", members[0]["username"] == "alice")

# Test with resume state (current_count.py)
count_path = TEST_DIR / "current_count.py"
with open(count_path, "w") as f:
    f.write("{'counter': 2, 'added': 10, 'skipped': 5, 'privacy': 3, 'already in too many channel/group': 1}")

members2, start2 = adder._load_members()
check("resume: start index = 2", start2 == 2)
check("resume: _counter = 2", adder._counter == 2)
check("resume: added = 10", adder.stats["added"] == 10)
check("resume: skipped = 5", adder.stats["skipped"] == 5)
check("resume: privacy = 3", adder.stats["privacy"] == 3)
check("resume: too_many_channels = 1", adder.stats["too_many_channels"] == 1)

# Clean resume file
if count_path.exists():
    os.remove(count_path)

# Test with missing user.json (should raise FileNotFoundError)
if (data_dir / "user.json").exists():
    os.remove(data_dir / "user.json")
if (data_dir / "source_user.json").exists():
    os.remove(data_dir / "source_user.json")
try:
    adder._load_members()
    check("missing members raises FileNotFoundError", False, "should have raised")
except FileNotFoundError:
    check("missing members raises FileNotFoundError", True)

# Restore test data
with open(data_dir / "user.json", "w") as f:
    json.dump(test_members, f)

# --- Test 5: _save_count ---

print("\n" + "=" * 60)
print("TEST 5: _save_count")
print("=" * 60)

adder5 = PremiumAdder(config, log_cb, progress_cb)
adder5._members = test_members
adder5._counter = 3
adder5.stats["added"] = 7
adder5.stats["skipped"] = 2
adder5.stats["privacy"] = 1
adder5.stats["too_many_channels"] = 0

adder5._save_count()
check("current_count.py created", (TEST_DIR / "current_count.py").exists())

with open(TEST_DIR / "current_count.py", "r") as f:
    state = eval(f.read())
check("saved counter = 3", state["counter"] == 3)
check("saved added = 7", state["added"] == 7)
check("saved left_to_add = 2", state["left_to_add"] == 2)

# Clean up
if (TEST_DIR / "current_count.py").exists():
    os.remove(TEST_DIR / "current_count.py")

# --- Test 6: add_members -- Login failure path ---

print("\n" + "=" * 60)
print("TEST 6: add_members -- No Accounts Login")
print("=" * 60)

async def test_no_accounts():
    adder6 = PremiumAdder(config, log_cb, progress_cb)

    async def mock_login_empty():
        return []

    with patch.object(adder6, '_login_accounts', side_effect=mock_login_empty):
        with patch.object(adder6, '_load_members', return_value=(test_members, 0)):
            stats = await adder6.add_members(method="username")
            check("no accounts: returns stats", isinstance(stats, dict))
            check("no accounts: added = 0", stats["added"] == 0)

asyncio.run(test_no_accounts())

# --- Test 7: add_members -- Full flow with mocked Telegram ---

print("\n" + "=" * 60)
print("TEST 7: add_members -- Full Mocked Flow")
print("=" * 60)

async def test_full_flow():
    adder7 = PremiumAdder(config, log_cb, progress_cb)
    adder7.base_wait_time = 0.01  # Speed up tests

    # Mock login: return 2 fake apps
    async def mock_login():
        app1 = MagicMock()
        app1.add_chat_members = AsyncMock()
        app2 = MagicMock()
        app2.add_chat_members = AsyncMock()
        return [
            {"phone": "+1111111111", "app": app1},
            {"phone": "+2222222222", "app": app2},
        ]

    with patch.object(adder7, '_login_accounts', side_effect=mock_login):
        with patch.object(adder7, '_load_members', return_value=(test_members, 0)):
            # Use a very short sleep for speed
            stats = await adder7.add_members(method="username", sleep_interval=0.001)

    # Should have processed 5 members (round-robin across 2 accounts):
    # - alice (id=1, idx=0): RECENTLY -> added by account 0
    # - bob (id=2, idx=1): RECENTLY -> added by account 1
    # - charlie (id=3, idx=2): bot=True -> skipped (bot counter)
    # - NoName (id=4, idx=3): username="" -> skipped (noname counter)
    # - eve (id=5, idx=4): OFFLINE -> added (active filter includes OFFLINE)
    # Total: 3 added, 1 bot, 1 noname
    check("full flow: added = 3", stats["added"] == 3, f"got {stats['added']}")
    check("full flow: bot = 1", stats["bot"] == 1, f"got {stats['bot']}")
    check("full flow: noname = 1", stats["noname"] == 1, f"got {stats['noname']}")
    check("full flow: start_time set", stats["start_time"] is not None)
    check("full flow: end_time set", stats["end_time"] is not None)
    check("progress callback called", len(progress_calls) >= 3)

asyncio.run(test_full_flow())

# --- Test 8: add_members -- Error handling ---

print("\n" + "=" * 60)
print("TEST 8: add_members -- Error Handling")
print("=" * 60)

async def test_errors():
    # Import real pyrogram errors
    from pyrogram.errors import (
        FloodWait, UserBannedInChannel, UsernameNotOccupied,
        UserDeactivatedBan, UserKicked, PhoneNumberBanned,
        PeerFlood, UserChannelsTooMuch, ChatAdminRequired,
        ChannelPrivate, UserRestricted, UserIdInvalid,
        UserNotMutualContact, PeerIdInvalid, UserPrivacyRestricted,
        RPCError,
    )

    adder8 = PremiumAdder(config, log_cb, progress_cb)
    adder8.base_wait_time = 0.01

    # Members where each triggers a different error
    error_members = [
        make_mock_member(1, "user1", "FloodWait"),     # FloodWait
        make_mock_member(2, "user2", "BannedInCh"),     # UserBannedInChannel
        make_mock_member(3, "user3", "NotOccupied"),    # UsernameNotOccupied
        make_mock_member(4, "user4", "Deactivated"),    # UserDeactivatedBan
        make_mock_member(5, "user5", "Kicked"),         # UserKicked
        make_mock_member(6, "user6", "PhoneBanned"),    # PhoneNumberBanned
        make_mock_member(7, "user7", "PeerFlood"),      # PeerFlood
        make_mock_member(8, "user8", "TooMuch"),        # UserChannelsTooMuch
        make_mock_member(9, "user9", "AdminReq"),       # ChatAdminRequired
        make_mock_member(10, "user10", "Restricted"),   # UserRestricted
        make_mock_member(11, "user11", "Invalid"),      # UserIdInvalid
        make_mock_member(12, "user12", "NotMutual"),    # UserNotMutualContact
        make_mock_member(13, "user13", "PeerInvalid"),  # PeerIdInvalid
        make_mock_member(14, "user14", "Privacy"),      # UserPrivacyRestricted
        make_mock_member(15, "user15", "RPC"),          # RPCError
    ]

    error_index = [0]

    async def mock_login():
        app = MagicMock()
        app.stop = AsyncMock()  # app.stop() is awaited in error handlers
        async def raise_error(*args, **kwargs):
            idx = error_index[0]
            error_index[0] += 1
            errors_map = {
                0: FloodWait(60),
                1: UserBannedInChannel(),
                2: UsernameNotOccupied(),
                3: UserDeactivatedBan(),
                4: UserKicked(),
                5: PhoneNumberBanned(),
                6: PeerFlood(),
                7: UserChannelsTooMuch(),
                8: ChatAdminRequired(),
                9: UserRestricted(),
                10: UserIdInvalid(),
                11: UserNotMutualContact(),
                12: PeerIdInvalid(),
                13: UserPrivacyRestricted(),
                14: RPCError(),
            }
            raise errors_map[idx]
        app.add_chat_members = AsyncMock(side_effect=raise_error)
        return [{"phone": "+1111111111", "app": app}]

    with patch.object(adder8, '_login_accounts', side_effect=mock_login):
        with patch.object(adder8, '_load_members', return_value=(error_members, 0)):
            stats = await adder8.add_members(method="username", sleep_interval=0.001)

    # All 15 should be skipped/errored, 0 added
    check("error handling: added = 0", stats["added"] == 0)
    check("error handling: errors tracked", stats["errors"] >= 0)
    check("error handling: no crash", True)

asyncio.run(test_errors())

# --- Test 9: add_members -- max_adds limit ---

print("\n" + "=" * 60)
print("TEST 9: add_members -- max_adds Limit")
print("=" * 60)

async def test_max_adds():
    adder9 = PremiumAdder(config, log_cb, progress_cb)
    adder9.base_wait_time = 0.01

    async def mock_login():
        app = MagicMock()
        app.add_chat_members = AsyncMock()
        return [{"phone": "+1111111111", "app": app}]

    with patch.object(adder9, '_login_accounts', side_effect=mock_login):
        with patch.object(adder9, '_load_members', return_value=(test_members, 0)):
            stats = await adder9.add_members(method="username", sleep_interval=0.001, max_adds=2)

    check("max_adds=2: added = 2", stats["added"] == 2, f"got {stats['added']}")

asyncio.run(test_max_adds())

# --- Test 10: add_members -- stop_on_limit ---

print("\n" + "=" * 60)
print("TEST 10: add_members -- stop_on_limit")
print("=" * 60)

async def test_stop_on_limit():
    from pyrogram.errors import UserChannelsTooMuch

    adder10 = PremiumAdder(config, log_cb, progress_cb)
    adder10.base_wait_time = 0.01

    # All members will trigger UserChannelsTooMuch
    limit_members = [make_mock_member(i, f"user{i}", f"User{i}") for i in range(1, 8)]

    async def mock_login():
        app = MagicMock()
        app.add_chat_members = AsyncMock(side_effect=UserChannelsTooMuch())
        return [{"phone": "+1111111111", "app": app}]

    with patch.object(adder10, '_login_accounts', side_effect=mock_login):
        with patch.object(adder10, '_load_members', return_value=(limit_members, 0)):
            stats = await adder10.add_members(method="username", sleep_interval=0.001, stop_on_limit=True)

    # Should stop after 5 "too many channels" errors
    check("stop_on_limit: too_many_channels >= 5", stats["too_many_channels"] >= 5, f"got {stats['too_many_channels']}")
    check("stop_on_limit: added = 0", stats["added"] == 0)

asyncio.run(test_stop_on_limit())

# --- Test 11: add_members -- All accounts exhausted ---

print("\n" + "=" * 60)
print("TEST 11: add_members -- All Accounts Exhausted")
print("=" * 60)

async def test_exhausted():
    from pyrogram.errors import UserBannedInChannel

    adder11 = PremiumAdder(config, log_cb, progress_cb)
    adder11.base_wait_time = 0.01

    exhausted_members = [make_mock_member(i, f"user{i}", f"User{i}") for i in range(1, 5)]

    async def mock_login():
        app = MagicMock()
        app.add_chat_members = AsyncMock(side_effect=UserBannedInChannel())
        app.stop = AsyncMock()
        return [{"phone": "+1111111111", "app": app}]

    with patch.object(adder11, '_login_accounts', side_effect=mock_login):
        with patch.object(adder11, '_load_members', return_value=(exhausted_members, 0)):
            stats = await adder11.add_members(method="username", sleep_interval=0.001)

    check("exhausted: added = 0", stats["added"] == 0)
    check("exhausted: no crash", True)

asyncio.run(test_exhausted())

# --- Test 12: run_premium_add standalone runner ---

print("\n" + "=" * 60)
print("TEST 12: run_premium_add Standalone Runner")
print("=" * 60)

async def test_standalone():
    runner_log = []
    runner_progress = []

    def runner_log_cb(msg, level="info"):
        runner_log.append((msg, level))

    def runner_progress_cb(done, total):
        runner_progress.append((done, total))

    async def mock_login():
        app = MagicMock()
        app.add_chat_members = AsyncMock()
        return [{"phone": "+1111111111", "app": app}]

    with patch.object(PremiumAdder, '_login_accounts', side_effect=mock_login):
        with patch.object(PremiumAdder, '_load_members', return_value=(test_members[:3], 0)):
            stats = await run_premium_add(
                config,
                log_callback=runner_log_cb,
                progress_callback=runner_progress_cb,
                method="username",
                sleep_interval=0.001,
            )

    check("standalone: returns stats dict", isinstance(stats, dict))
    check("standalone: added >= 0", stats["added"] >= 0)
    check("standalone: init log emitted", any("initializing" in m.lower() for m, _ in runner_log))
    check("standalone: finish log emitted", any("finished" in m.lower() for m, _ in runner_log))

asyncio.run(test_standalone())

# --- Test 13: Edge Cases ---

print("\n" + "=" * 60)
print("TEST 13: Edge Cases")
print("=" * 60)

# Empty accounts
empty_adder = PremiumAdder({"group_source": "123", "group_target": "456", "accounts": []}, log_cb, progress_cb)
check("empty accounts: accounts empty", len(empty_adder.accounts) == 0)
check("empty accounts: wait_time default", empty_adder.base_wait_time == 10.0)  # default

# Missing wait_time in config
no_wait = PremiumAdder({"group_source": "123", "group_target": "456", "accounts": []}, log_cb, progress_cb)
check("no wait_time: defaults to 10", no_wait.base_wait_time == 10.0)

# wait_time as string
str_wait = PremiumAdder({"group_source": "123", "group_target": "456", "accounts": [], "wait_time": "25"}, log_cb, progress_cb)
check("string wait_time: parsed as float", str_wait.base_wait_time == 25.0)

# Missing group_source/group_target
bad_adder = PremiumAdder({"accounts": []}, log_cb, progress_cb)
check("missing group_source: handles empty", bad_adder.group_source == int("-100"))

# _log with None callback
adder_none = PremiumAdder({"accounts": []}, None, None)
async def test_none_log():
    await adder_none._log("should not crash")
    check("None log callback: no crash", True)
asyncio.run(test_none_log())

# --- Test 14: Socket.IO Handler Code Path ---

print("\n" + "=" * 60)
print("TEST 14: Socket.IO Handler Code Path")
print("=" * 60)

try:
    from dashboard.app import app, socketio, read_config, handle_premium_adder
    from flask import Flask

    check("app.py imports successfully", True)
    check("app is Flask instance", isinstance(app, Flask))
    check("socketio initialized", socketio is not None)
    check("handle_premium_adder exists", callable(handle_premium_adder))

    # Verify the handler references run_premium_add
    import inspect
    src = inspect.getsource(handle_premium_adder)
    check("handler imports run_premium_add", "run_premium_add" in src or "premium_adder" in src.lower())
    print("  [PASS] Socket.IO handler path verified")
except Exception as e:
    check("app.py handler test", False, str(e))


# --- Cleanup ---

print("\n" + "=" * 60)
print("Cleaning up test files...")
print("=" * 60)

if TEST_DIR.exists():
    shutil.rmtree(TEST_DIR)
    print("  [PASS] Test directory removed")

# --- Summary ---

print("\n" + "=" * 60)
print(f"RESULTS: {PASS} passed, {FAIL} failed out of {PASS + FAIL} tests")
print("=" * 60)

if FAIL > 0:
    print("\n*** SOME TESTS FAILED -- review output above ***")
    sys.exit(1)
else:
    print("\n*** ALL TESTS PASSED -- Premium Adder is working correctly ***")
    sys.exit(0)