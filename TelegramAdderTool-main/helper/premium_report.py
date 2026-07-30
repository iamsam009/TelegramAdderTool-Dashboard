"""
Premium Mass Report — Report Any Channel/Group
================================================
- Reports a target channel/group using ALL configured Telegram accounts
- Supports all Telegram report reasons (spam, violence, pornography, etc.)
- Round-robin account usage with configurable sleep intervals
- Real-time progress via callbacks (dashboard integration)
- Handles FloodWait, peer-not-found, and all error cases
- Deferred pyrogram imports to avoid event-loop conflicts in non-async threads
"""

import asyncio
import json
import os
import time
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent

# Report reason mappings — these match Telegram's server-side reason codes
REPORT_REASONS = {
    "spam": "InputReportReasonSpam",
    "violence": "InputReportReasonViolence",
    "pornography": "InputReportReasonPornography",
    "child_abuse": "InputReportReasonChildAbuse",
    "copyright": "InputReportReasonCopyright",
    "other": "InputReportReasonOther",
    "fake": "InputReportReasonFake",
    "illegal_drugs": "InputReportReasonIllegalDrugs",
    "personal_details": "InputReportReasonPersonalDetails",
}


class PremiumReport:
    """
    Mass-reports a target Telegram peer (channel, group, bot, or user)
    using every configured account in round-robin fashion.
    """

    def __init__(self, config: dict, log_callback=None, progress_callback=None):
        self.config = config
        self.accounts = config.get("accounts", [])
        self.log = log_callback or (lambda msg, level=None: None)
        self.on_progress = progress_callback or (lambda done, total: None)

        # Stats
        self.stats = {
            "reported": 0,
            "flood": 0,
            "peer_not_found": 0,
            "banned": 0,
            "errors": 0,
            "start_time": None,
            "end_time": None,
        }
        self._counter = 0

    async def _log(self, msg: str, level: str = "info"):
        self.log(msg, level)

    # ──────────────────────────────────────────────
    # Report implementation
    # ──────────────────────────────────────────────

    async def report_target(
        self,
        target: str,
        reason: str = "spam",
        message: str = "",
        sleep_interval: float = None,
        max_reports: int = 0,
    ):
        """
        Report a target using all accounts.

        Parameters
        ----------
        target : str
            Target peer — can be @username, t.me/joinchat/..., or numeric ID.
        reason : str
            One of the REPORT_REASONS keys (default "spam").
        message : str
            Optional additional message for the report.
        sleep_interval : float, optional
            Seconds to wait between reports. Default: 10 / num_accounts.
        max_reports : int, optional
            Maximum number of reports to send (0 = unlimited).
        """
        # Deferred pyrogram imports — MUST stay here to avoid
        # "no current event loop" errors in Socket.IO handler threads.
        from pyrogram import Client
        from pyrogram import raw
        from pyrogram.errors import (
            FloodWait,
            PeerIdInvalid,
            UserBannedInChannel,
            RPCError,
        )

        if not self.accounts:
            await self._log("No accounts configured.", "error")
            return self.stats

        if not target:
            await self._log("No target specified.", "error")
            return self.stats

        reason = reason.lower().strip()
        if reason not in REPORT_REASONS:
            await self._log(
                f"Unknown reason '{reason}'. Using 'spam'. Valid: {', '.join(REPORT_REASONS)}",
                "warning",
            )
            reason = "spam"

        # Build the report reason object dynamically
        reason_class_name = REPORT_REASONS[reason]
        reason_obj = getattr(raw.types, reason_class_name)()

        num_accounts = len(self.accounts)
        if sleep_interval is None:
            sleep_interval = max(1.0, 10.0 / num_accounts)

        self.stats["start_time"] = datetime.now()

        await self._log("=" * 50, "info")
        await self._log(f"MASS REPORT STARTING — Target: {target}", "success")
        await self._log(f"Reason: {reason} | Accounts: {num_accounts}", "info")
        await self._log(
            f"Sleep: {sleep_interval:.1f}s | Max: {max_reports or 'unlimited'}",
            "info",
        )
        await self._log("=" * 50, "info")

        # Resolve the target peer once with the first account
        try:
            phone = self.accounts[0].get("phone", "unknown")
            await self._log(f"Resolving target peer via {phone}...")
            async with Client(
                phone,
                workdir=str(ROOT_DIR / "session"),
            ) as client:
                resolved = await client.resolve_peer(target)
                await self._log(f"Target resolved: {target}", "success")
        except Exception as e:
            await self._log(f"Failed to resolve target '{target}': {e}", "error")
            self.stats["peer_not_found"] = 1
            self.stats["errors"] = 1
            return self.stats

        account_idx = 0
        while True:
            if max_reports > 0 and self._counter >= max_reports:
                await self._log(
                    f"Reached max report limit ({max_reports}). Stopping.", "info"
                )
                break

            account = self.accounts[account_idx % num_accounts]
            account_idx += 1
            phone = account.get("phone", "unknown")

            try:
                async with Client(
                    phone,
                    workdir=str(ROOT_DIR / "session"),
                ) as client:
                    # Send the report
                    await client.invoke(
                        raw.functions.account.ReportPeer(
                            peer=resolved,
                            reason=reason_obj,
                            message=message or f"Reported for {reason}",
                        )
                    )
                    self.stats["reported"] += 1
                    self._counter += 1
                    await self._log(
                        f"[{self._counter}] {phone} ✓ reported {target} ({reason})",
                        "success",
                    )

            except FloodWait as e:
                wait = e.value
                self.stats["flood"] += 1
                await self._log(
                    f"{phone} ⚠ FloodWait {wait}s — waiting...", "warning"
                )
                await asyncio.sleep(wait + 1)
                continue

            except PeerIdInvalid:
                self.stats["peer_not_found"] += 1
                await self._log(f"{phone} ✗ peer not found for {target}", "error")
                break  # No point continuing if peer can't be found

            except UserBannedInChannel:
                self.stats["banned"] += 1
                await self._log(f"{phone} ✗ banned from target", "warning")

            except RPCError as e:
                self.stats["errors"] += 1
                await self._log(f"{phone} ✗ RPC error: {e}", "error")

            except Exception as e:
                self.stats["errors"] += 1
                await self._log(f"{phone} ✗ unexpected: {e}", "error")

            # Progress
            total = max_reports if max_reports > 0 else num_accounts
            self.on_progress(min(self._counter, total), total)

            # Sleep between reports
            if max_reports == 0 or self._counter < max_reports:
                # Check if we still have more to do (round-robin)
                if self._counter < num_accounts or max_reports == 0 or self._counter < max_reports:
                    await asyncio.sleep(sleep_interval)

            # If we've cycled through all accounts at least once and no max set,
            # we've done one full round — stop (or continue if max_reports > num_accounts)
            if max_reports == 0 and account_idx >= num_accounts:
                break
            if max_reports > 0 and self._counter >= max_reports:
                break

        self.stats["end_time"] = datetime.now()
        duration = (self.stats["end_time"] - self.stats["start_time"]).total_seconds()

        await self._log("=" * 50, "success")
        await self._log(
            f"MASS REPORT COMPLETE: {self.stats['reported']} reports sent in {duration:.1f}s",
            "success",
        )
        await self._log(
            f"Flood: {self.stats['flood']} | Banned: {self.stats['banned']} | "
            f"Errors: {self.stats['errors']} | PeerNotFound: {self.stats['peer_not_found']}",
            "success",
        )
        await self._log("=" * 50, "success")

        return self.stats


# ──────────────────────────────────────────────
# Convenience entry point (called from dashboard)
# ──────────────────────────────────────────────

async def run_premium_report(
    config: dict,
    target: str,
    reason: str = "spam",
    message: str = "",
    log_callback=None,
    progress_callback=None,
    sleep_interval: float = None,
    max_reports: int = 0,
):
    """
    Entry point for running mass report from the dashboard.

    Parameters
    ----------
    config : dict
        Full tool config including accounts list.
    target : str
        Target to report (@username, join link, or numeric ID).
    reason : str
        Report reason key (see REPORT_REASONS).
    message : str
        Optional additional report message.
    log_callback : callable
        Called with (message: str, level: str) for each log line.
    progress_callback : callable
        Called with (done: int, total: int) for progress updates.
    sleep_interval : float, optional
        Seconds between reports (default: auto 10s / num_accounts).
    max_reports : int, optional
        Max reports to send (0 = one per account).

    Returns
    -------
    dict
        Stats dict with keys: reported, flood, peer_not_found, banned, errors.
    """
    reporter = PremiumReport(
        config,
        log_callback=log_callback,
        progress_callback=progress_callback,
    )
    stats = await reporter.report_target(
        target=target,
        reason=reason,
        message=message,
        sleep_interval=sleep_interval,
        max_reports=max_reports,
    )
    return stats


# ──────────────────────────────────────────────
# Standalone test (python -m helper.premium_report)
# ──────────────────────────────────────────────

async def main():
    """Standalone entry for testing."""
    config_path = ROOT_DIR / "config.json"
    if not config_path.exists():
        print("config.json not found.")
        return

    with open(config_path, "r") as f:
        config = json.load(f)

    def log(msg, level="info"):
        tag = {"info": "[i]", "success": "[+]", "warning": "[!]", "error": "[x]"}.get(
            level, "[ ]"
        )
        print(f"{tag} {msg}")

    def progress(done, total):
        print(f"  Progress: {done}/{total}")

    target = input("Enter target (@username or ID): ").strip()
    reason = input(f"Reason [{', '.join(REPORT_REASONS)}] (default=spam): ").strip() or "spam"

    await run_premium_report(
        config,
        target=target,
        reason=reason,
        log_callback=log,
        progress_callback=progress,
    )


if __name__ == "__main__":
    asyncio.run(main())