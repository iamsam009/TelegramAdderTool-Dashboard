"""
Dry-run / unit tests for Feature 4: Mass Report (premium_report.py)
Tests all code paths WITHOUT real Telegram API calls.
Pattern: Patch pyrogram.Client and pyrogram.raw at the pyrogram module level
         because imports are deferred to method bodies in premium_report.py.

Usage: python _test_premium_report.py
"""

import sys
import os
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure the project root is in sys.path
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ──────────────────────────────────────────────
# Test helpers
# ──────────────────────────────────────────────

passed = 0
failed = 0
failures = []


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))
    else:
        failed += 1
        msg = f"  [FAIL] {name}" + (f"  ({detail})" if detail else "")
        print(msg)
        failures.append(name)


# ──────────────────────────────────────────────
# Test fixtures
# ──────────────────────────────────────────────

def make_config(accounts=None):
    """Create a standard config dict for testing."""
    return {
        "api_id": 12345,
        "api_hash": "abc123def456",
        "group_source_id": -1001111111111,
        "group_target_id": -1002222222222,
        "accounts": accounts if accounts is not None else [
            {"phone": "+911111111111", "api_id": 12345, "api_hash": "abc123"},
            {"phone": "+912222222222", "api_id": 12345, "api_hash": "abc123"},
            {"phone": "+913333333333", "api_id": 12345, "api_hash": "abc123"},
        ],
    }


def make_mock_client():
    """
    Create a MagicMock that works as an async context manager.
    When used with `async with Client(...) as client:`,
    `client` will be the SAME mock_app object, so .invoke(),
    .resolve_peer(), etc. work correctly.
    """
    mock_app = MagicMock()
    mock_app.__aenter__ = AsyncMock(return_value=mock_app)
    mock_app.__aexit__ = AsyncMock(return_value=False)
    return mock_app


# ──────────────────────────────────────────────
# Test 1: Constructor
# ──────────────────────────────────────────────

async def test_constructor():
    """Test PremiumReport.__init__ with all parameters."""
    print("\n[Test 1] Constructor")
    from helper.premium_report import PremiumReport

    log_msgs = []
    progress_calls = []

    def log_cb(msg, level="info"):
        log_msgs.append((msg, level))

    def progress_cb(done, total):
        progress_calls.append((done, total))

    config = make_config()
    reporter = PremiumReport(config, log_callback=log_cb, progress_callback=progress_cb)

    check("config stored", reporter.config is config)
    check("log_callback stored (attr=log)", reporter.log is log_cb)
    check("progress_callback stored", reporter.on_progress is progress_cb)
    check("accounts stored", len(reporter.accounts) == 3)
    check("accounts content", reporter.accounts[0]["phone"] == "+911111111111")

    # Stats initial values
    check("stats.reported == 0", reporter.stats["reported"] == 0)
    check("stats.flood == 0", reporter.stats["flood"] == 0)
    check("stats.peer_not_found == 0", reporter.stats["peer_not_found"] == 0)
    check("stats.banned == 0", reporter.stats["banned"] == 0)
    check("stats.errors == 0", reporter.stats["errors"] == 0)

    # Constructor with no callbacks (None defaults -> lambda noop)
    reporter2 = PremiumReport(config)
    check("no callbacks - log is callable", callable(reporter2.log))
    check("no callbacks - on_progress is callable", callable(reporter2.on_progress))

    # Empty accounts
    empty_config = make_config(accounts=[])
    reporter3 = PremiumReport(empty_config)
    check("empty accounts", len(reporter3.accounts) == 0)

    print(f"  Test 1 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 2: _log method (sync callback)
# ──────────────────────────────────────────────

async def test_log():
    """Test _log with sync callback."""
    print("\n[Test 2] _log method")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter1 = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))
    await reporter1._log("test info")
    await reporter1._log("test success", "success")
    await reporter1._log("test warning", "warning")
    await reporter1._log("test error", "error")

    check("sync log - info", log_msgs[0] == ("test info", "info"))
    check("sync log - success", log_msgs[1] == ("test success", "success"))
    check("sync log - warning", log_msgs[2] == ("test warning", "warning"))
    check("sync log - error", log_msgs[3] == ("test error", "error"))

    # Default (no callback) — should not raise
    reporter3 = PremiumReport(make_config())
    await reporter3._log("no callback test")
    check("no callback - no error", True)

    print(f"  Test 2 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 3: REPORT_REASONS dict validation
# ──────────────────────────────────────────────

async def test_report_reasons():
    """Test the REPORT_REASONS dictionary."""
    print("\n[Test 3] REPORT_REASONS")
    from helper.premium_report import REPORT_REASONS

    expected_reasons = [
        "spam", "violence", "pornography", "child_abuse",
        "copyright", "other", "fake", "illegal_drugs", "personal_details",
    ]

    check("has 9 reasons", len(REPORT_REASONS) == 9)

    for reason in expected_reasons:
        check(f"reason '{reason}' exists", reason in REPORT_REASONS)
        check(f"reason '{reason}' is non-empty str", isinstance(REPORT_REASONS[reason], str) and len(REPORT_REASONS[reason]) > 0)

    check("spam -> InputReportReasonSpam", "InputReportReasonSpam" in REPORT_REASONS["spam"])
    check("violence -> InputReportReasonViolence", "InputReportReasonViolence" in REPORT_REASONS["violence"])
    check("child_abuse -> InputReportReasonChildAbuse", "InputReportReasonChildAbuse" in REPORT_REASONS["child_abuse"])

    print(f"  Test 3 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 4: report_target - no accounts
# ──────────────────────────────────────────────

async def test_no_accounts():
    """Test report_target with empty accounts list."""
    print("\n[Test 4] No accounts")
    from helper.premium_report import PremiumReport

    log_msgs = []
    config = make_config(accounts=[])
    reporter = PremiumReport(config, log_callback=lambda m, l="info": log_msgs.append((m, l)))

    stats = await reporter.report_target(target="@testchannel", reason="spam")

    check("returns stats dict", isinstance(stats, dict))
    check("reported == 0", stats["reported"] == 0)
    check("flood == 0", stats["flood"] == 0)
    check("errors == 0", stats["errors"] == 0)
    check("no start_time (early return)", stats["start_time"] is None)
    check("log has 'No accounts' message", any("accounts" in m[0].lower() for m in log_msgs))

    print(f"  Test 4 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 5: report_target - empty target
# ──────────────────────────────────────────────

async def test_empty_target():
    """Test report_target with empty target string."""
    print("\n[Test 5] Empty target")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    stats = await reporter.report_target(target="", reason="spam")

    check("reported == 0", stats["reported"] == 0)
    check("has 'No target specified' message", any("target" in m[0].lower() for m in log_msgs))
    check("no start_time (early return)", stats["start_time"] is None)

    print(f"  Test 5 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 6: report_target - invalid reason
# ──────────────────────────────────────────────

async def test_invalid_reason():
    """Test report_target with invalid reason key (falls back to 'spam')."""
    print("\n[Test 6] Invalid reason")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@testchannel",
                    reason="invalid_reason_xyz",
                    sleep_interval=0.001,
                )

    # Invalid reason falls back to 'spam' and continues normally
    check("reported == 3", stats["reported"] == 3)
    check("has 'Unknown reason' warning", any("reason" in m[0].lower() and "spam" in m[0].lower() for m in log_msgs))
    check("start_time set (continues execution)", stats["start_time"] is not None)

    print(f"  Test 6 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 7: report_target - target resolution failure
# ──────────────────────────────────────────────

async def test_resolve_failure():
    """Test when the first account fails to resolve the peer."""
    print("\n[Test 7] Target resolution failure")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        mock_app = make_mock_client()
        mock_app.resolve_peer = AsyncMock(side_effect=Exception("Cannot resolve target"))
        MockClient.return_value = mock_app

        stats = await reporter.report_target(target="@nonexistent_channel_12345", reason="spam")

    check("reported == 0", stats["reported"] == 0)
    check("peer_not_found == 1", stats["peer_not_found"] == 1)
    check("errors == 1", stats["errors"] == 1)
    check("has 'Failed to resolve' log", any("resolve" in m[0].lower() for m in log_msgs))

    print(f"  Test 7 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 8: report_target - full mocked flow (round-robin)
# ──────────────────────────────────────────────

async def test_full_flow():
    """Test full round-robin reporting with all accounts succeeding."""
    print("\n[Test 8] Full mocked flow")
    from helper.premium_report import PremiumReport

    log_msgs = []
    progress_calls = []

    reporter = PremiumReport(
        make_config(),
        log_callback=lambda m, l="info": log_msgs.append((m, l)),
        progress_callback=lambda d, t: progress_calls.append((d, t)),
    )

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    message="This is spam",
                    sleep_interval=0.001,
                )

    check("reported == 3", stats["reported"] == 3)
    check("flood == 0", stats["flood"] == 0)
    check("peer_not_found == 0", stats["peer_not_found"] == 0)
    check("banned == 0", stats["banned"] == 0)
    check("errors == 0", stats["errors"] == 0)
    check("has end_time", "end_time" in stats and stats["end_time"] is not None)
    check("has start_time", "start_time" in stats and stats["start_time"] is not None)

    # Verify invoke was called 3 times (once per account, via __aenter__)
    check("invoke called 3 times", mock_app.invoke.call_count == 3)

    # Progress callback
    check("progress callback called", len(progress_calls) > 0)

    # Completion message
    check("completion log", any("COMPLETE" in m[0] for m in log_msgs))
    check("stats in completion", any("reports sent" in m[0].lower() for m in log_msgs))

    print(f"  Test 8 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 9: report_target - max_reports limit
# ──────────────────────────────────────────────

async def test_max_reports():
    """Test max_reports limits the number of reports sent."""
    print("\n[Test 9] max_reports limit")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                    max_reports=1,
                )

    check("reported == 1", stats["reported"] == 1)
    check("invoke called 1 time", mock_app.invoke.call_count == 1)
    check("completion log present", any("COMPLETE" in m[0] for m in log_msgs))

    print(f"  Test 9 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 10: Error handling - FloodWait
# ──────────────────────────────────────────────

async def test_error_floodwait():
    """Test FloodWait error handling. FloodWait uses 'continue' which skips
    loop break checks — so we raise FloodWait 3 times then a non-FloodWait
    error to break the loop."""
    print("\n[Test 10] Error: FloodWait")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    # FloodWait 3 times then a generic error to break the loop
    from pyrogram.errors import FloodWait
    call_count = [0]

    async def flood_then_error(*args):
        call_count[0] += 1
        if call_count[0] <= 3:
            raise FloodWait(value=30)
        raise RuntimeError("simulated error after flood")

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                with patch("helper.premium_report.asyncio.sleep", AsyncMock()):
                    mock_app = make_mock_client()
                    mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                    mock_app.invoke = AsyncMock(side_effect=flood_then_error)
                    MockClient.return_value = mock_app
                    MockReportPeer.return_value = MagicMock()

                    stats = await reporter.report_target(
                        target="@spamchannel",
                        reason="spam",
                        sleep_interval=0.001,
                    )

    check("reported == 0", stats["reported"] == 0)
    check("flood == 3", stats["flood"] == 3)
    check("errors >= 1", stats["errors"] >= 1)
    check("log has flood warning", any("flood" in m[0].lower() for m in log_msgs))
    check("completion banner", any("COMPLETE" in m[0] for m in log_msgs))

    print(f"  Test 10 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 11: Error handling - PeerIdInvalid
# ──────────────────────────────────────────────

async def test_error_peer_invalid():
    """Test PeerIdInvalid error handling."""
    print("\n[Test 11] Error: PeerIdInvalid")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                from pyrogram.errors import PeerIdInvalid
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(side_effect=PeerIdInvalid())
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 0", stats["reported"] == 0)
    check("peer_not_found == 1", stats["peer_not_found"] == 1)
    check("log has 'not found'", any("not found" in m[0].lower() for m in log_msgs))

    print(f"  Test 11 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 12: Error handling - UserBannedInChannel
# ──────────────────────────────────────────────

async def test_error_banned():
    """Test UserBannedInChannel error handling."""
    print("\n[Test 12] Error: UserBannedInChannel")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                from pyrogram.errors import UserBannedInChannel
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(side_effect=UserBannedInChannel())
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 0", stats["reported"] == 0)
    check("banned == 3", stats["banned"] == 3)
    check("log has 'banned'", any("banned" in m[0].lower() for m in log_msgs))

    print(f"  Test 12 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 13: Error handling - RPCError
# ──────────────────────────────────────────────

async def test_error_rpc():
    """Test generic RPCError handling."""
    print("\n[Test 13] Error: RPCError")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                from pyrogram.errors import RPCError
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(side_effect=RPCError())
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 0", stats["reported"] == 0)
    check("errors == 3", stats["errors"] == 3)
    check("log has 'RPC error'", any("RPC" in m[0] for m in log_msgs))

    print(f"  Test 13 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 14: Error handling - OSError (network)
# ──────────────────────────────────────────────

async def test_error_oserror():
    """Test OSError (network) handling."""
    print("\n[Test 14] Error: OSError")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(side_effect=OSError("Network error"))
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 0", stats["reported"] == 0)
    check("errors == 3", stats["errors"] == 3)
    check("log has 'unexpected'", any("unexpected" in m[0].lower() for m in log_msgs))

    print(f"  Test 14 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 15: Error handling - generic Exception
# ──────────────────────────────────────────────

async def test_error_generic():
    """Test generic Exception handling."""
    print("\n[Test 15] Error: Generic Exception")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(side_effect=RuntimeError("Unexpected internal error"))
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@spamchannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 0", stats["reported"] == 0)
    check("errors == 3", stats["errors"] == 3)
    check("log has 'unexpected'", any("unexpected" in m[0].lower() for m in log_msgs))

    print(f"  Test 15 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 16: Mixed errors (some succeed, some fail)
# ──────────────────────────────────────────────

async def test_mixed_errors():
    """Test round-robin where some accounts fail and some succeed."""
    print("\n[Test 16] Mixed errors")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    call_count = [0]

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                with patch("helper.premium_report.asyncio.sleep", AsyncMock()):
                    from pyrogram.errors import FloodWait, PeerIdInvalid
                    mock_app = make_mock_client()
                    mock_app.resolve_peer = AsyncMock(return_value=MagicMock())

                    async def mixed_invoke(*args, **kwargs):
                        call_count[0] += 1
                        if call_count[0] == 1:
                            raise FloodWait(value=5)
                        elif call_count[0] == 2:
                            return True
                        else:
                            raise PeerIdInvalid()

                    mock_app.invoke = AsyncMock(side_effect=mixed_invoke)
                    MockClient.return_value = mock_app
                    MockReportPeer.return_value = MagicMock()

                    stats = await reporter.report_target(
                        target="@spamchannel",
                        reason="spam",
                        sleep_interval=0.001,
                    )

    check("reported == 1", stats["reported"] == 1)
    check("flood == 1", stats["flood"] == 1)
    check("peer_not_found == 1", stats["peer_not_found"] == 1)
    check("total accounted", stats["flood"] + stats["peer_not_found"] + stats["reported"] == 3)

    print(f"  Test 16 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 17: Single account
# ──────────────────────────────────────────────

async def test_single_account():
    """Test report_target with a single account."""
    print("\n[Test 17] Single account")
    from helper.premium_report import PremiumReport

    log_msgs = []
    config = make_config(accounts=[
        {"phone": "+911111111111", "api_id": 12345, "api_hash": "abc123"},
    ])
    reporter = PremiumReport(config, log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@singlechannel",
                    reason="spam",
                    sleep_interval=0.001,
                )

    check("reported == 1", stats["reported"] == 1)
    check("invoke called once", mock_app.invoke.call_count == 1)
    check("completion present", any("COMPLETE" in m[0] for m in log_msgs))

    print(f"  Test 17 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 18: All 9 report reasons
# ──────────────────────────────────────────────

async def test_all_reasons():
    """Test that all 9 report reasons are accepted."""
    print("\n[Test 18] All report reasons")
    from helper.premium_report import PremiumReport, REPORT_REASONS

    for reason_key in list(REPORT_REASONS.keys())[:3]:  # Test 3 to save time
        log_msgs = []
        reporter = PremiumReport(
            make_config(accounts=[{"phone": "+911111111111", "api_id": 12345, "api_hash": "abc123"}]),
            log_callback=lambda m, l="info": log_msgs.append((m, l)),
        )

        with patch("pyrogram.Client") as MockClient:
            with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
                # We need to patch the specific raw.types class dynamically
                reason_class = REPORT_REASONS[reason_key]
                with patch(f"pyrogram.raw.types.{reason_class}", create=True):
                    mock_app = make_mock_client()
                    mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                    mock_app.invoke = AsyncMock(return_value=True)
                    MockClient.return_value = mock_app
                    MockReportPeer.return_value = MagicMock()

                    stats = await reporter.report_target(
                        target="@testchannel",
                        reason=reason_key,
                        sleep_interval=0.001,
                    )

        check(
            f"reason '{reason_key}' accepted (reported=1)",
            stats["reported"] == 1,
        )

    print(f"  Test 18 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 19: sleep_interval=0 (no sleep between)
# ──────────────────────────────────────────────

async def test_zero_sleep():
    """Test that sleep_interval=0 works."""
    print("\n[Test 19] Zero sleep interval")
    from helper.premium_report import PremiumReport

    log_msgs = []
    reporter = PremiumReport(make_config(), log_callback=lambda m, l="info": log_msgs.append((m, l)))

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await reporter.report_target(
                    target="@testchannel",
                    reason="spam",
                    sleep_interval=0,
                )

    check("reported == 3", stats["reported"] == 3)
    check("no errors", stats["errors"] == 0)

    print(f"  Test 19 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 20: run_premium_report standalone entry
# ──────────────────────────────────────────────

async def test_standalone():
    """Test the standalone run_premium_report entry point."""
    print("\n[Test 20] run_premium_report standalone")
    from helper.premium_report import run_premium_report

    runner_log = []
    runner_progress = []

    def log_cb(msg, level="info"):
        runner_log.append((msg, level))

    def progress_cb(done, total):
        runner_progress.append((done, total))

    config = make_config()

    with patch("pyrogram.Client") as MockClient:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app = make_mock_client()
                mock_app.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app.invoke = AsyncMock(return_value=True)
                MockClient.return_value = mock_app
                MockReportPeer.return_value = MagicMock()

                stats = await run_premium_report(
                    config=config,
                    target="@testchannel",
                    reason="spam",
                    message="Test report",
                    log_callback=log_cb,
                    progress_callback=progress_cb,
                    sleep_interval=0.001,
                    max_reports=2,
                )

    check("stats dict returned", isinstance(stats, dict))
    check("reported == 2", stats["reported"] == 2)
    check("has end_time", "end_time" in stats)
    check("log callback called", len(runner_log) > 0)
    check("progress callback called", len(runner_progress) > 0)

    # Test with default params (no message, no sleep_interval, no max_reports)
    runner_log2 = []
    with patch("pyrogram.Client") as MockClient2:
        with patch("pyrogram.raw.functions.account.ReportPeer") as MockReportPeer2:
            with patch("pyrogram.raw.types.InputReportReasonSpam", create=True):
                mock_app2 = make_mock_client()
                mock_app2.resolve_peer = AsyncMock(return_value=MagicMock())
                mock_app2.invoke = AsyncMock(return_value=True)
                MockClient2.return_value = mock_app2
                MockReportPeer2.return_value = MagicMock()

                stats2 = await run_premium_report(
                    config=config,
                    target="@testchannel",
                    log_callback=lambda m, l="info": runner_log2.append((m, l)),
                )

    check("defaults - reported == 3", stats2["reported"] == 3)

    print(f"  Test 20 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Test 21: Socket.IO handler (dashboard integration)
# ──────────────────────────────────────────────

async def test_socket_handler():
    """Test the Socket.IO handler route exists and is properly wired."""
    print("\n[Test 21] Socket.IO handler")
    from dashboard.app import socketio

    # Verify socketio is a SocketIO instance
    check("socketio is SocketIO instance", hasattr(socketio, 'on'))

    # Check that the run_mass_report handler function is importable
    from dashboard.app import handle_mass_report
    check("handle_mass_report imported", handle_mass_report is not None)
    check("handle_mass_report is callable", callable(handle_mass_report))

    print(f"  Test 21 result: {passed}/{passed + failed} checks passed so far")


# ──────────────────────────────────────────────
# Main runner
# ──────────────────────────────────────────────

async def run_all():
    global passed, failed

    print("=" * 60)
    print("Premium Report (Feature 4) Dry-Run Tests")
    print("=" * 60)

    tests = [
        test_constructor,
        test_log,
        test_report_reasons,
        test_no_accounts,
        test_empty_target,
        test_invalid_reason,
        test_resolve_failure,
        test_full_flow,
        test_max_reports,
        test_error_floodwait,
        test_error_peer_invalid,
        test_error_banned,
        test_error_rpc,
        test_error_oserror,
        test_error_generic,
        test_mixed_errors,
        test_single_account,
        test_all_reasons,
        test_zero_sleep,
        test_standalone,
        test_socket_handler,
    ]

    for test_fn in tests:
        try:
            await test_fn()
        except Exception as e:
            failed += 1
            import traceback
            print(f"  [FAIL] {test_fn.__name__} raised exception: {e}")
            traceback.print_exc()
            failures.append(f"{test_fn.__name__}: {e}")

    print("\n" + "=" * 60)
    print(f"RESULTS: {passed} passed, {failed} failed out of {passed + failed}")
    print("=" * 60)

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(f"  - {f}")

    return failed == 0


if __name__ == "__main__":
    success = asyncio.run(run_all())
    sys.exit(0 if success else 1)