"""
Premium Mass DM (Direct Message) Sender
=======================================
- Sends custom messages to all scraped members via Telegram DM
- Uses all configured accounts in round-robin rotation
- Configurable sleep intervals to avoid rate limits
- Handles all Telegram errors: FloodWait, privacy, bans, etc.
- Resumes from a checkpoint file (dm_checkpoint.json)
- Real-time progress callbacks for dashboard integration
"""
import asyncio
import json
import os
import time
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent


class PremiumDM:
    """
    Sends direct messages to scraped members using all configured accounts
    in round-robin fashion with configurable delays.
    """

    def __init__(self, config: dict, log_callback=None, progress_callback=None):
        self.config = config
        self.accounts = config.get("accounts", [])
        self.on_log = log_callback
        self.on_progress = progress_callback
        self.stats = {
            "sent": 0,
            "failed": 0,
            "privacy": 0,
            "flood": 0,
            "banned": 0,
            "errors": 0,
            "start_time": 0,
            "end_time": 0,
            "total_members": 0,
        }
        self._counter = 0
        self.lock = asyncio.Lock()
        self.checkpoint_path = ROOT_DIR / "dm_checkpoint.json"

    async def _log(self, msg: str, level: str = "info"):
        if self.on_log:
            if asyncio.iscoroutinefunction(self.on_log):
                await self.on_log(msg, level)
            else:
                self.on_log(msg, level)

    # ------------------------------------------------------------------
    # Checkpoint (resume support)
    # ------------------------------------------------------------------

    def _load_checkpoint(self):
        if self.checkpoint_path.exists():
            try:
                return json.load(open(self.checkpoint_path, "r", encoding="utf-8"))
            except Exception:
                pass
        return {"last_index": 0}

    def _save_checkpoint(self, index: int):
        try:
            with open(self.checkpoint_path, "w", encoding="utf-8") as f:
                json.dump({"last_index": index, "updated": datetime.now().isoformat()}, f)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Member loading
    # ------------------------------------------------------------------

    async def _load_members(self, source: str = "auto"):
        """
        Load members from user.json (deduplicated scrape output).
        Falls back to source_user.json if user.json is missing.
        """
        data_dir = ROOT_DIR / "data"

        # Try user.json first (deduplicated list)
        json_path = data_dir / "user.json"
        if json_path.exists():
            with open(json_path, "r", encoding="utf-8") as f:
                members = json.load(f)
            await self._log(f"Loaded {len(members)} members from user.json")
            return members

        # Fallback: source_user.json
        json_path = data_dir / "source_user.json"
        if json_path.exists():
            with open(json_path, "r", encoding="utf-8") as f:
                members = json.load(f)
            await self._log(f"Loaded {len(members)} members from source_user.json")
            return members

        return []

    # ------------------------------------------------------------------
    # Main DM loop
    # ------------------------------------------------------------------

    async def send_messages(
        self,
        message: str,
        sleep_interval: float = None,
        max_dms: int = 0,
        skip_bots: bool = True,
    ):
        """
        Send direct messages to all loaded members.

        Args:
            message: The text message to send
            sleep_interval: Seconds between DMs (None = auto from num_accounts)
            max_dms: Stop after N successful sends (0 = unlimited)
            skip_bots: Skip members marked as bots
        """
        # Deferred imports — avoids event-loop issues in non-async threads
        from pyrogram import Client, enums
        from pyrogram.errors import (
            FloodWait, PeerIdInvalid, UserPrivacyRestricted,
            UserBannedInChannel, UserNotMutualContact, RPCError
        )

        if not self.accounts:
            await self._log("No accounts configured. Add accounts first.", "error")
            return self.stats

        if not message or not message.strip():
            await self._log("No message provided. Enter a message to send.", "error")
            return self.stats

        message = message.strip()

        # Load members
        members = await self._load_members()
        if not members:
            await self._log("No members found in data/user.json. Run premium scraper first.", "error")
            return self.stats

        # Filter bots
        if skip_bots:
            members = [m for m in members if not m.get("bot", False)]
            await self._log(f"After bot filter: {len(members)} members")

        # Resume from checkpoint
        checkpoint = self._load_checkpoint()
        start_idx = checkpoint.get("last_index", 0)
        if start_idx > 0:
            await self._log(f"Resuming from index {start_idx} (checkpoint)", "info")
            members = members[start_idx:]
        else:
            start_idx = 0

        self.stats["total_members"] = len(members)
        self.stats["start_time"] = time.time()

        # Sleep interval: auto-calculate based on account count
        if sleep_interval is None or sleep_interval <= 0:
            sleep_interval = max(1.0, 10.0 / len(self.accounts))
        await self._log(f"Sleep interval: {sleep_interval:.1f}s per DM", "info")

        # Login all accounts
        await self._log(f"Logging in {len(self.accounts)} accounts...", "info")
        sessions = []
        for acc in self.accounts:
            phone = acc["phone"]
            try:
                client = Client(
                    phone,
                    api_id=int(acc.get("api_id", 0)),
                    api_hash=acc.get("api_hash", ""),
                    workdir=str(ROOT_DIR / "session"),
                )
                await client.start()
                me = await client.get_me()
                sessions.append(client)
                await self._log(f"  {phone} logged in as @{me.username or me.first_name}")
            except Exception as e:
                await self._log(f"  {phone} login FAILED: {e}", "error")

        if not sessions:
            await self._log("No accounts could login. Aborting.", "error")
            return self.stats

        await self._log(f"{len(sessions)}/{len(self.accounts)} accounts ready", "success")
        await self._log(f"Sending to {len(members)} members...", "info")
        await self._log(f"Message: {message[:80]}{'...' if len(message) > 80 else ''}", "info")
        await self._log("=" * 50, "info")

        # Round-robin DM sending
        session_idx = 0
        num_sessions = len(sessions)
        successful_sends = 0

        for i, member in enumerate(members):
            user_id = member.get("userid")
            username = member.get("username", "")
            name = member.get("name", "Unknown")

            if not user_id:
                self._counter += 1
                self.stats["errors"] += 1
                await self._log(f"[{i+1}/{len(members)}] {name} — no user ID, skipped", "warn")
                self._save_checkpoint(start_idx + i + 1)
                self.on_progress(i + 1, len(members)) if self.on_progress else None
                continue

            # Round-robin account selection
            client = sessions[session_idx % num_sessions]
            session_idx += 1
            account_phone = self.accounts[session_idx % len(self.accounts)]["phone"]

            try:
                # Determine recipient: prefer user_id, fallback to username
                recipient = user_id
                if isinstance(recipient, str) and not recipient.isdigit():
                    recipient = username or user_id

                # Replace placeholders
                dm_text = message.replace("{name}", name).replace("{username}", username or name)
                await client.send_message(recipient, dm_text)

                self._counter += 1
                self.stats["sent"] += 1
                successful_sends += 1
                await self._log(
                    f"[{i+1}/{len(members)}] DM sent to {name} (@{username or 'N/A'}) "
                    f"via {account_phone}",
                    "success",
                )

            except FloodWait as e:
                self._counter += 1
                self.stats["flood"] += 1
                wait = e.value
                await self._log(
                    f"[{i+1}/{len(members)}] FloodWait {wait}s — pausing {account_phone}",
                    "warn",
                )
                await asyncio.sleep(min(wait, 300))
                # Rotate to next account
                continue

            except UserPrivacyRestricted:
                self._counter += 1
                self.stats["privacy"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] {name} — privacy restricted",
                    "warn",
                )

            except (PeerIdInvalid, UserNotMutualContact):
                self._counter += 1
                self.stats["privacy"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] {name} — cannot DM (peer invalid / not mutual)",
                    "warn",
                )

            except UserBannedInChannel:
                self._counter += 1
                self.stats["banned"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] {account_phone} banned — removing from rotation",
                    "error",
                )
                try:
                    await client.stop()
                except Exception:
                    pass
                sessions.remove(client)
                num_sessions = len(sessions)
                if not sessions:
                    await self._log("All accounts exhausted. Stopping.", "error")
                    break
                continue

            except RPCError as e:
                self._counter += 1
                self.stats["errors"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] RPC error for {name}: {e}",
                    "error",
                )

            except OSError:
                self._counter += 1
                self.stats["errors"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] Network error — will retry next account",
                    "warn",
                )

            except Exception as e:
                self._counter += 1
                self.stats["errors"] += 1
                await self._log(
                    f"[{i+1}/{len(members)}] Unexpected error for {name}: {e}",
                    "error",
                )

            # Progress
            if self.on_progress:
                self.on_progress(i + 1, len(members))

            # Checkpoint
            self._save_checkpoint(start_idx + i + 1)

            # Stop if max reached
            if max_dms > 0 and successful_sends >= max_dms:
                await self._log(f"Reached max DMs ({max_dms}). Stopping.", "success")
                break

            # Sleep between DMs
            await asyncio.sleep(sleep_interval)

        # Cleanup — stop all sessions
        for client in sessions:
            try:
                await client.stop()
            except Exception:
                pass

        # Final stats
        self.stats["end_time"] = time.time()
        elapsed = self.stats["end_time"] - self.stats["start_time"]

        await self._log("=" * 50)
        await self._log(f"MASS DM COMPLETE — {elapsed:.0f}s", "success")
        await self._log(f"  Sent:     {self.stats['sent']}", "success")
        await self._log(f"  Failed:   {self.stats['failed']}")
        await self._log(f"  Privacy:  {self.stats['privacy']}")
        await self._log(f"  Flood:    {self.stats['flood']}")
        await self._log(f"  Banned:   {self.stats['banned']}")
        await self._log(f"  Errors:   {self.stats['errors']}")
        await self._log("=" * 50)

        # Reset checkpoint on full completion
        if self._counter >= len(members):
            self._save_checkpoint(0)
            await self._log("Checkpoint reset — all members processed.", "info")

        return self.stats


# ------------------------------------------------------------------
# Dashboard entry point
# ------------------------------------------------------------------

async def run_premium_dm(
    config: dict,
    message: str,
    log_callback=None,
    progress_callback=None,
    sleep_interval: float = None,
    max_dms: int = 0,
    skip_bots: bool = True,
):
    """
    Entry point for dashboard mass DM.

    Args:
        config: config.json as dict
        message: Text message to send
        log_callback: async/sync fn(msg, level)
        progress_callback: fn(done, total)
        sleep_interval: seconds between DMs (None = auto)
        max_dms: stop after N sends (0 = unlimited)
        skip_bots: skip bot accounts

    Returns:
        stats dict
    """
    dm = PremiumDM(config, log_callback, progress_callback)

    if log_callback:
        if asyncio.iscoroutinefunction(log_callback):
            await log_callback("Mass DM initializing...", "info")
        else:
            log_callback("Mass DM initializing...", "info")

    stats = await dm.send_messages(
        message=message,
        sleep_interval=sleep_interval,
        max_dms=max_dms,
        skip_bots=skip_bots,
    )

    if log_callback:
        if asyncio.iscoroutinefunction(log_callback):
            await log_callback(
                f"Mass DM finished: {stats['sent']} sent, "
                f"{stats['privacy']} privacy-blocked, {stats['errors']} errors",
                "success",
            )
        else:
            log_callback(
                f"Mass DM finished: {stats['sent']} sent, "
                f"{stats['privacy']} privacy-blocked, {stats['errors']} errors",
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

        message = input("Enter message to send: ")
        stats = await run_premium_dm(
            config,
            message=message,
            log_callback=log,
            sleep_interval=3.0,
        )
        print(f"\nDone! {stats['sent']} messages sent.")

    asyncio.run(main())