"""
Premium Group Actions — Bulk Join/Leave Channels & Groups
==========================================================
- Join all accounts to a specified group/channel
- Leave all accounts from a specified group/channel
- Parallel execution with asyncio.gather
- Progress tracking with callbacks
- Intelligent error handling (already participant, banned, etc.)
- Supports both manual group IDs and config-based groups
"""

import asyncio
import json
import random
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
DEVICE_PATH = ROOT_DIR / "helper" / "device.json"


class PremiumGroupActions:
    """Bulk join/leave group operations for all accounts in config."""

    def __init__(self, config: dict = None, log_callback=None, progress_callback=None):
        if config is None:
            config = self._load_config()
        self.config = config
        self.accounts = config.get("accounts", [])
        self.log_callback = log_callback
        self.progress_callback = progress_callback
        self._counter = 0
        self._total = len(self.accounts)
        self.semaphore = asyncio.Semaphore(10)  # Max 10 concurrent connections

    def _load_config(self):
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"accounts": []}

    def _load_device(self):
        if DEVICE_PATH.exists():
            with open(DEVICE_PATH, "r", encoding="utf-8") as f:
                devices = json.load(f)
                if devices:
                    d = random.choice(devices)
                    return d.get("device_model", "iPhone 15"), d.get("system_version", "iOS 17.0")
        return "iPhone 15", "iOS 17.0"

    async def _log(self, msg: str, level: str = "info"):
        if self.log_callback:
            self.log_callback(msg, level)

    async def _join_with_account(self, account: dict, group_id, index: int):
        """Join a single account to a group."""
        from pyrogram import Client
        from pyrogram.errors import (
            UserAlreadyParticipant, FloodWait, PeerIdInvalid,
            UserBannedInChannel, ChannelPrivate, RPCError,
        )

        phone = account.get("phone", "unknown")
        api_id = account.get("api_id", 0)
        api_hash = account.get("api_hash", "")
        device_model, system_version = self._load_device()

        async with self.semaphore:
            try:
                async with Client(
                    phone,
                    api_id,
                    api_hash,
                    workdir=str(ROOT_DIR / "session"),
                    app_version="7.9.2",
                    device_model=device_model,
                    system_version=system_version,
                    lang_code="en",
                ) as app:
                    await app.get_me()
                    try:
                        await app.join_chat(group_id)
                        await self._log(f"[{index}/{self._total}] {phone} ✅ joined group {group_id}", "success")
                        return {"phone": phone, "status": "joined", "index": index}
                    except UserAlreadyParticipant:
                        await self._log(f"[{index}/{self._total}] {phone} ⏭️ already in group", "info")
                        return {"phone": phone, "status": "already_participant", "index": index}
                    except FloodWait as e:
                        await self._log(f"[{index}/{self._total}] {phone} ⏳ flood wait {e.value}s", "warn")
                        await asyncio.sleep(e.value)
                        return {"phone": phone, "status": "flood_wait", "error": str(e), "index": index}
                    except (UserBannedInChannel, ChannelPrivate) as e:
                        await self._log(f"[{index}/{self._total}] {phone} ❌ banned/private: {e}", "error")
                        return {"phone": phone, "status": "banned_or_private", "error": str(e), "index": index}
                    except PeerIdInvalid:
                        await self._log(f"[{index}/{self._total}] {phone} ❌ invalid group ID", "error")
                        return {"phone": phone, "status": "invalid_id", "index": index}
            except RPCError as e:
                await self._log(f"[{index}/{self._total}] {phone} ❌ RPC error: {e}", "error")
                return {"phone": phone, "status": "error", "error": str(e), "index": index}
            except Exception as e:
                await self._log(f"[{index}/{self._total}] {phone} ❌ {e}", "error")
                return {"phone": phone, "status": "error", "error": str(e), "index": index}
            finally:
                self._counter += 1
                if self.progress_callback:
                    self.progress_callback(self._counter, self._total)

    async def _leave_with_account(self, account: dict, group_id, index: int):
        """Leave a single account from a group."""
        from pyrogram import Client
        from pyrogram.errors import (
            FloodWait, PeerIdInvalid, RPCError,
        )

        phone = account.get("phone", "unknown")
        api_id = account.get("api_id", 0)
        api_hash = account.get("api_hash", "")
        device_model, system_version = self._load_device()

        async with self.semaphore:
            try:
                async with Client(
                    phone,
                    api_id,
                    api_hash,
                    workdir=str(ROOT_DIR / "session"),
                    app_version="7.9.2",
                    device_model=device_model,
                    system_version=system_version,
                    lang_code="en",
                ) as app:
                    await app.get_me()
                    try:
                        await app.leave_chat(group_id)
                        await self._log(f"[{index}/{self._total}] {phone} ✅ left group {group_id}", "success")
                        return {"phone": phone, "status": "left", "index": index}
                    except FloodWait as e:
                        await self._log(f"[{index}/{self._total}] {phone} ⏳ flood wait {e.value}s", "warn")
                        await asyncio.sleep(e.value)
                        return {"phone": phone, "status": "flood_wait", "error": str(e), "index": index}
                    except PeerIdInvalid:
                        await self._log(f"[{index}/{self._total}] {phone} ❌ invalid group ID", "error")
                        return {"phone": phone, "status": "invalid_id", "index": index}
            except RPCError as e:
                await self._log(f"[{index}/{self._total}] {phone} ❌ RPC error: {e}", "error")
                return {"phone": phone, "status": "error", "error": str(e), "index": index}
            except Exception as e:
                await self._log(f"[{index}/{self._total}] {phone} ❌ {e}", "error")
                return {"phone": phone, "status": "error", "error": str(e), "index": index}
            finally:
                self._counter += 1
                if self.progress_callback:
                    self.progress_callback(self._counter, self._total)

    async def join_group(self, group_id, sleep_interval: float = 0):
        """Join all accounts to a group in parallel."""
        if not self.accounts:
            await self._log("No accounts in config.", "error")
            return {"success": False, "message": "No accounts in config.", "results": []}

        await self._log(f"Joining {self._total} accounts to group {group_id}...", "info")
        self._counter = 0

        tasks = [
            self._join_with_account(acc, group_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]

        results = []
        # Run in batches to avoid overwhelming the network
        batch_size = 10
        for i in range(0, len(tasks), batch_size):
            batch = tasks[i:i + batch_size]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            for r in batch_results:
                if isinstance(r, Exception):
                    results.append({"status": "exception", "error": str(r)})
                else:
                    results.append(r)
            if sleep_interval > 0 and i + batch_size < len(tasks):
                await asyncio.sleep(sleep_interval)

        joined = sum(1 for r in results if r.get("status") in ("joined", "already_participant"))
        failed = len(results) - joined
        await self._log(f"Join complete: {joined} succeeded, {failed} failed", "success")
        return {"success": True, "joined": joined, "failed": failed, "results": results}

    async def leave_group(self, group_id, sleep_interval: float = 0):
        """Leave all accounts from a group in parallel."""
        if not self.accounts:
            await self._log("No accounts in config.", "error")
            return {"success": False, "message": "No accounts in config.", "results": []}

        await self._log(f"Leaving {self._total} accounts from group {group_id}...", "info")
        self._counter = 0

        tasks = [
            self._leave_with_account(acc, group_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]

        results = []
        batch_size = 10
        for i in range(0, len(tasks), batch_size):
            batch = tasks[i:i + batch_size]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            for r in batch_results:
                if isinstance(r, Exception):
                    results.append({"status": "exception", "error": str(r)})
                else:
                    results.append(r)
            if sleep_interval > 0 and i + batch_size < len(tasks):
                await asyncio.sleep(sleep_interval)

        left = sum(1 for r in results if r.get("status") == "left")
        failed = len(results) - left
        await self._log(f"Leave complete: {left} left, {failed} failed", "success")
        return {"success": True, "left": left, "failed": failed, "results": results}

    async def join_both(self, source_id, target_id, sleep_interval: float = 0):
        """Join all accounts to both source and target groups."""
        if not self.accounts:
            await self._log("No accounts in config.", "error")
            return {"success": False, "message": "No accounts in config."}

        self._counter = 0
        self._total = len(self.accounts) * 2  # Two groups

        await self._log(f"Joining {len(self.accounts)} accounts to SOURCE {source_id} and TARGET {target_id}...", "info")

        # First join source
        src_tasks = [
            self._join_with_account(acc, source_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]
        src_results = []
        for i in range(0, len(src_tasks), 10):
            batch = src_tasks[i:i + 10]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            src_results.extend([r if not isinstance(r, Exception) else {"status": "exception", "error": str(r)} for r in batch_results])

        if sleep_interval > 0:
            await asyncio.sleep(sleep_interval)

        # Then join target
        tgt_tasks = [
            self._join_with_account(acc, target_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]
        tgt_results = []
        for i in range(0, len(tgt_tasks), 10):
            batch = tgt_tasks[i:i + 10]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            tgt_results.extend([r if not isinstance(r, Exception) else {"status": "exception", "error": str(r)} for r in batch_results])

        src_joined = sum(1 for r in src_results if r.get("status") in ("joined", "already_participant"))
        tgt_joined = sum(1 for r in tgt_results if r.get("status") in ("joined", "already_participant"))

        await self._log(f"Both groups: source={src_joined}, target={tgt_joined}", "success")
        return {
            "success": True,
            "source_joined": src_joined,
            "target_joined": tgt_joined,
            "source_results": src_results,
            "target_results": tgt_results,
        }

    async def leave_both(self, source_id, target_id, sleep_interval: float = 0):
        """Leave all accounts from both source and target groups."""
        if not self.accounts:
            await self._log("No accounts in config.", "error")
            return {"success": False, "message": "No accounts in config."}

        self._counter = 0
        self._total = len(self.accounts) * 2

        await self._log(f"Leaving {len(self.accounts)} accounts from SOURCE {source_id} and TARGET {target_id}...", "info")

        src_tasks = [
            self._leave_with_account(acc, source_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]
        src_results = []
        for i in range(0, len(src_tasks), 10):
            batch = src_tasks[i:i + 10]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            src_results.extend([r if not isinstance(r, Exception) else {"status": "exception", "error": str(r)} for r in batch_results])

        if sleep_interval > 0:
            await asyncio.sleep(sleep_interval)

        tgt_tasks = [
            self._leave_with_account(acc, target_id, i + 1)
            for i, acc in enumerate(self.accounts)
        ]
        tgt_results = []
        for i in range(0, len(tgt_tasks), 10):
            batch = tgt_tasks[i:i + 10]
            batch_results = await asyncio.gather(*batch, return_exceptions=True)
            tgt_results.extend([r if not isinstance(r, Exception) else {"status": "exception", "error": str(r)} for r in batch_results])

        src_left = sum(1 for r in src_results if r.get("status") == "left")
        tgt_left = sum(1 for r in tgt_results if r.get("status") == "left")

        await self._log(f"Both groups: source={src_left}, target={tgt_left} left", "success")
        return {
            "success": True,
            "source_left": src_left,
            "target_left": tgt_left,
            "source_results": src_results,
            "target_results": tgt_results,
        }


# ─── Entry points for dashboard integration ─────────────────────────────

async def run_premium_join(config: dict, group_id, sleep_interval: float = 0,
                           log_callback=None, progress_callback=None) -> dict:
    """Async entry point: join all accounts to a group."""
    actions = PremiumGroupActions(config, log_callback, progress_callback)
    return await actions.join_group(group_id, sleep_interval)


async def run_premium_leave(config: dict, group_id, sleep_interval: float = 0,
                            log_callback=None, progress_callback=None) -> dict:
    """Async entry point: leave all accounts from a group."""
    actions = PremiumGroupActions(config, log_callback, progress_callback)
    return await actions.leave_group(group_id, sleep_interval)


async def run_premium_join_both(config: dict, source_id, target_id, sleep_interval: float = 0,
                                log_callback=None, progress_callback=None) -> dict:
    """Async entry point: join all accounts to both groups."""
    actions = PremiumGroupActions(config, log_callback, progress_callback)
    return await actions.join_both(source_id, target_id, sleep_interval)


async def run_premium_leave_both(config: dict, source_id, target_id, sleep_interval: float = 0,
                                 log_callback=None, progress_callback=None) -> dict:
    """Async entry point: leave all accounts from both groups."""
    actions = PremiumGroupActions(config, log_callback, progress_callback)
    return await actions.leave_both(source_id, target_id, sleep_interval)