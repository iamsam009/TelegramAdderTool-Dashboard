"""
Premium Auto-Add Members with Configurable Sleep Intervals
===========================================================
- Adds scraped members to target group using all configured accounts
- Configurable sleep interval between adds (default 10s / num_accounts)
- Real-time progress via callbacks (dashboard integration)
- Handles all Telegram error cases: FloodWait, privacy, bans, etc.
- Resumes from current_count.py state
- Supports both username and user-ID methods
"""

import asyncio
import json
import os
import time
from pathlib import Path
from datetime import datetime, timedelta

ROOT_DIR = Path(__file__).resolve().parent.parent


class PremiumAdder:
    """
    Auto-adds members from scraped JSON files to the target Telegram group
    using all configured accounts, with configurable sleep intervals.
    """

    def __init__(self, config: dict, log_callback=None, progress_callback=None):
        self.config = config
        self.accounts = config.get("accounts", [])
        self.group_source = int(str(-100) + str(config.get("group_source", "")))
        self.group_target = int(str(-100) + str(config.get("group_target", "")))
        self.log = log_callback or (lambda msg, level=None: None)
        self.on_progress = progress_callback or (lambda done, total: None)

        # Default wait time from config, fallback 10s
        self.base_wait_time = float(config.get("wait_time", 10))

        # Active status filter (same as original)
        self.activelist = [
            "UserStatus.RECENTLY",
            "UserStatus.LAST_MONTH",
            "UserStatus.LAST_WEEK",
            "UserStatus.OFFLINE",
            "UserStatus.RECENTLY",
            "UserStatus.ONLINE",
        ]

        # Stats
        self.stats = {
            "added": 0,
            "skipped": 0,
            "privacy": 0,
            "banned": 0,
            "bot": 0,
            "noname": 0,
            "mutual_contact_missing": 0,
            "too_many_channels": 0,
            "errors": 0,
            "start_time": None,
            "end_time": None,
        }

        # Resumable state
        self._counter = 0

    async def _log(self, msg: str, level: str = "info"):
        if asyncio.iscoroutinefunction(self.log):
            await self.log(msg, level)
        else:
            self.log(msg, level)

    # ------------------------------------------------------------------
    # Login all accounts
    # ------------------------------------------------------------------

    async def _login_accounts(self):
        """Login all configured accounts and return list of {phone, app}."""
        from pyrogram import Client

        applist = []
        for account in self.accounts:
            phone = account.get("phone", "unknown")
            api_id = int(account.get("api_id", 0))
            api_hash = account.get("api_hash", "")

            try:
                app = Client(
                    phone,
                    api_id=api_id,
                    api_hash=api_hash,
                    workdir=str(ROOT_DIR / "session"),
                )
                await app.start()
                me = await app.get_me()
                if me:
                    # Verify account is in source group
                    try:
                        await app.get_chat(self.group_source)
                        applist.append({"phone": phone, "app": app})
                        await self._log(f"{phone} - login success, ready to add")
                    except Exception:
                        await self._log(
                            f"{phone} - not in source group, skipping", "warn"
                        )
                else:
                    await self._log(f"{phone} - login failed", "warn")
            except Exception as e:
                await self._log(f"{phone} - login error: {e}", "error")

        await self._log(f"Logged in: {len(applist)}/{len(self.accounts)} accounts")
        return applist

    # ------------------------------------------------------------------
    # Load members and resume state
    # ------------------------------------------------------------------

    def _load_members(self, method: str = "username"):
        """Load scraped members from data files. Returns (members, start_index)."""
        members = []
        start_index = 0

        # Try primary file
        user_path = ROOT_DIR / "data" / "user.json"
        source_path = ROOT_DIR / "data" / "source_user.json"

        for p in [user_path, source_path]:
            if p.exists():
                with open(p, "r", encoding="utf-8") as f:
                    members = json.load(f)
                if members:
                    break

        if not members:
            raise FileNotFoundError(
                "No scraped members found. Run scrape first (data/user.json or data/source_user.json)"
            )

        # Try to resume from current_count
        count_path = ROOT_DIR / "current_count.py"
        if count_path.exists():
            try:
                with open(count_path, "r") as f:
                    data = f.read()
                state = eval(data)
                if isinstance(state, dict) and "counter" in state:
                    start_index = int(state.get("counter", 0))
                    self._counter = start_index
                    self.stats["added"] = int(state.get("added", 0))
                    self.stats["skipped"] = int(state.get("skipped", 0))
                    self.stats["privacy"] = int(state.get("privacy", 0))
                    self.stats["too_many_channels"] = int(
                        state.get("already in too many channel/group", 0)
                    )
            except Exception:
                pass

        return members, start_index

    def _save_count(self):
        """Save current progress to current_count.py for resuming."""
        remaining = len(self._members) - self._counter
        state = {
            "counter": self._counter,
            "left_to_add": max(0, remaining),
            "added": self.stats["added"],
            "skipped": self.stats["skipped"],
            "privacy": self.stats["privacy"],
            "already in too many channel/group": self.stats["too_many_channels"],
        }
        count_path = ROOT_DIR / "current_count.py"
        with open(count_path, "w", encoding="utf-8") as f:
            f.write(repr(state))

    # ------------------------------------------------------------------
    # Filter config
    # ------------------------------------------------------------------

    def _get_active_filter(self):
        """Build active-status whitelist based on config."""
        last_active = self.config.get("from_date_active", "UserStatus.RECENTLY")
        active = []
        found = False
        for x in self.activelist:
            if x == last_active:
                found = True
            if found:
                active.append(x)
        return active if active else self.activelist

    # ------------------------------------------------------------------
    # Main add loop
    # ------------------------------------------------------------------

    async def add_members(
        self,
        method: str = "username",
        sleep_interval: float = None,
        max_adds: int = 0,
        stop_on_limit: bool = False,
    ):
        """
        Add members to target group.

        Args:
            method: 'username' or 'id'
            sleep_interval: Seconds to sleep between adds. If None, uses
                            config wait_time / num_accounts.
            max_adds: Stop after this many successful adds (0 = unlimited)
            stop_on_limit: If True, also stop on 'too many channels' errors
        """
        from pyrogram.errors import (
            FloodWait, UserBannedInChannel, UsernameNotOccupied,
            UserDeactivatedBan, UserKicked, PhoneNumberBanned,
            PeerFlood, UserChannelsTooMuch, ChatAdminRequired,
            ChannelPrivate, UserRestricted, UserIdInvalid,
            UserNotMutualContact, PeerIdInvalid, UserPrivacyRestricted,
            RPCError,
        )

        self.stats["start_time"] = time.time()
        members, start = self._load_members(method)
        self._members = members
        self._counter = start

        active_filter = self._get_active_filter()
        usermethod = "username" if method[0] == "u" else "userid"

        # Login accounts
        applist = await self._login_accounts()
        if not applist:
            await self._log("No accounts logged in. Cannot add members.", "error")
            return self.stats

        num_accounts = len(applist)
        wait_per_add = sleep_interval or (self.base_wait_time / num_accounts)

        await self._log(f"Starting auto-add with {num_accounts} accounts")
        await self._log(f"Method: {usermethod}")
        await self._log(f"Sleep interval: {wait_per_add:.1f}s between adds")
        await self._log(f"Total members to process: {len(members)}")
        await self._log(f"Starting from index: {start}")
        await self._log(f"Active filter: {active_filter}")

        osr = 0  # OS error counter
        added_since_sleep = 0
        TWO_HOURS = 7200  # seconds

        while self._counter < len(members):
            # Check max_adds limit
            if max_adds > 0 and self.stats["added"] >= max_adds:
                await self._log(
                    f"Reached max adds limit ({max_adds}). Stopping.", "success"
                )
                break

            # 2-hour cooldown after 30 adds per account
            if added_since_sleep >= (30 * num_accounts):
                await self._log(
                    "Added 30 members per account. Sleeping 2 hours...", "warn"
                )
                await self._log(
                    f"Sleep from {datetime.now().strftime('%H:%M:%S')}"
                )
                # Sleep in 10-minute chunks with progress updates
                for chunk in range(12):
                    await self._log(
                        f"Cooldown: {120 - chunk*10} minutes remaining..."
                    )
                    await asyncio.sleep(600)
                added_since_sleep = 0
                await self._log("Cooldown complete, resuming...")

            # Save progress periodically
            self._save_count()

            # Round-robin through accounts
            for acc_data in list(applist):
                if self._counter >= len(members):
                    break

                # Skip unwanted members (bots, inactive, no-name)
                while (
                    self._counter < len(members)
                    and (
                        members[self._counter].get("bot") is True
                        or str(members[self._counter].get(usermethod, "")).lower()
                        in ("none", "")
                        or members[self._counter].get("status", "")
                        not in active_filter
                    )
                ):
                    member = members[self._counter]
                    if member.get("status", "") not in active_filter:
                        self.stats["skipped"] += 1
                    elif member.get("bot") is True:
                        self.stats["bot"] += 1
                    elif str(member.get(usermethod, "")).lower() in ("none", ""):
                        self.stats["noname"] += 1
                    self._counter += 1

                if self._counter >= len(members):
                    break

                phone = acc_data["phone"]
                app = acc_data["app"]
                current_member = members[self._counter]
                target = current_member.get(usermethod, "")
                userid = current_member.get("userid", "?")

                position = applist.index(acc_data) + 1
                await self._log(
                    f"[{self._counter+1}/{len(members)}] "
                    f"Adding {userid} via {phone} (acct {position}/{num_accounts})"
                )

                try:
                    await app.add_chat_members(
                        chat_id=self.group_target,
                        user_ids=target,
                    )
                    self._counter += 1
                    self.stats["added"] += 1
                    added_since_sleep += 1
                    await self._log(
                        f"  -> {userid} added successfully!", "success"
                    )

                except UserBannedInChannel:
                    await app.stop()
                    applist.remove(acc_data)
                    await self._log(f"  -> {phone} banned in channel, removed", "warn")

                except UsernameNotOccupied:
                    self._counter += 1
                    await self._log(f"  -> user no longer uses this username", "warn")

                except UserDeactivatedBan:
                    self._counter += 1
                    await self._log(f"  -> user removed from Telegram", "warn")

                except UserKicked:
                    self._counter += 1
                    await self._log(f"  -> user is banned", "warn")

                except PhoneNumberBanned:
                    await app.stop()
                    applist.remove(acc_data)
                    await self._log(f"  -> {phone} phone banned!", "error")

                except PeerFlood:
                    await app.stop()
                    applist.remove(acc_data)
                    self._counter += 1
                    await self._log(f"  -> {phone} flood-limited, removed", "warn")

                except UserChannelsTooMuch:
                    self._counter += 1
                    self.stats["too_many_channels"] += 1
                    if stop_on_limit:
                        await self._log("  -> Stop-on-limit triggered", "warn")
                        if self.stats["too_many_channels"] >= 5:
                            await self._log(
                                "Too many 'too many channels' errors. Stopping.", "warn"
                            )
                            break
                    await self._log(f"  -> user already in too many channels", "warn")

                except FloodWait as e:
                    wait = e.value
                    await app.stop()
                    applist.remove(acc_data)
                    await self._log(
                        f"  -> {phone} FloodWait {wait}s, account removed", "error"
                    )

                except (ChatAdminRequired, ChannelPrivate):
                    await app.stop()
                    applist.remove(acc_data)
                    await self._log(
                        f"  -> {phone} no admin rights / channel private", "error"
                    )

                except UserRestricted:
                    await app.stop()
                    applist.remove(acc_data)
                    await self._log(f"  -> {phone} restricted, removed", "warn")

                except UserIdInvalid:
                    self._counter += 1
                    await self._log(f"  -> invalid user ID", "warn")

                except UserNotMutualContact:
                    self._counter += 1
                    self.stats["mutual_contact_missing"] += 1
                    await self._log(f"  -> not mutual contact", "warn")

                except PeerIdInvalid:
                    self._counter += 1
                    await self._log(f"  -> peer ID invalid. Rerun scrape if persistent.", "warn")

                except UserPrivacyRestricted:
                    self._counter += 1
                    self.stats["privacy"] += 1
                    await self._log(f"  -> user privacy restricted", "warn")

                except RPCError as e:
                    self._counter += 1
                    await self._log(f"  -> RPC error: {e}", "error")

                except OSError:
                    osr += 1
                    self.stats["errors"] += 1
                    if osr >= 30:
                        await self._log(
                            "Too many OS errors (network issue). Stopping.", "error"
                        )
                        break

                except Exception as e:
                    self._counter += 1
                    self.stats["errors"] += 1
                    await self._log(f"  -> unexpected error: {e}", "error")

                # Progress callback
                self.on_progress(self._counter, len(members))

                # Check if we ran out of accounts
                if not applist:
                    await self._log("All accounts exhausted. Stopping.", "error")
                    break

                # Configurable sleep between adds
                await asyncio.sleep(wait_per_add)

            # End of round-robin loop
            if not applist:
                break

        # Final save
        self._save_count()
        self.stats["end_time"] = time.time()
        elapsed = self.stats["end_time"] - self.stats["start_time"]

        await self._log("=" * 50)
        await self._log(f"ADD COMPLETE - {elapsed:.0f}s", "success")
        await self._log(f"  Added:    {self.stats['added']}", "success")
        await self._log(f"  Skipped:  {self.stats['skipped']}")
        await self._log(f"  Privacy:  {self.stats['privacy']}")
        await self._log(f"  Bots:     {self.stats['bot']}")
        await self._log(f"  No-name:  {self.stats['noname']}")
        await self._log(f"  Errors:   {self.stats['errors']}")
        await self._log("=" * 50)

        return self.stats


# ------------------------------------------------------------------
# Dashboard entry point
# ------------------------------------------------------------------

async def run_premium_add(
    config: dict,
    log_callback=None,
    progress_callback=None,
    method: str = "username",
    sleep_interval: float = None,
    max_adds: int = 0,
    stop_on_limit: bool = False,
):
    """
    Entry point for dashboard auto-add.

    Args:
        config: config.json as dict
        log_callback: async/sync fn(msg, level)
        progress_callback: fn(done, total)
        method: 'username' or 'id'
        sleep_interval: seconds between adds (None = auto from config)
        max_adds: stop after N adds (0 = unlimited)
        stop_on_limit: stop on 'too many channels' errors

    Returns:
        stats dict
    """
    adder = PremiumAdder(config, log_callback, progress_callback)

    if log_callback:
        if asyncio.iscoroutinefunction(log_callback):
            await log_callback("Premium Auto-Add initializing...", "info")
        else:
            log_callback("Premium Auto-Add initializing...", "info")

    stats = await adder.add_members(
        method=method,
        sleep_interval=sleep_interval,
        max_adds=max_adds,
        stop_on_limit=stop_on_limit,
    )

    if log_callback:
        if asyncio.iscoroutinefunction(log_callback):
            await log_callback(
                f"Auto-add finished: {stats['added']} added, "
                f"{stats['skipped']} skipped, {stats['errors']} errors",
                "success",
            )
        else:
            log_callback(
                f"Auto-add finished: {stats['added']} added, "
                f"{stats['skipped']} skipped, {stats['errors']} errors",
                "success",
            )

    return stats


# ------------------------------------------------------------------
# CLI test
# ------------------------------------------------------------------

if __name__ == "__main__":
    async def main():
        config_path = ROOT_DIR / "config.json"
        if not config_path.exists():
            print("config.json not found.")
            return

        config = json.load(open(config_path, "r", encoding="utf-8"))

        def log(msg, level=None):
            print(f"[{level or 'INFO'}] {msg}")

        stats = await run_premium_add(
            config, log_callback=log, method="username", sleep_interval=3.0
        )
        print(f"\nDone! {stats['added']} members added.")

    asyncio.run(main())