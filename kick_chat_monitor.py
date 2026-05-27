#!/usr/bin/env python3
"""
Kick.com Chat Monitor
=====================
Monitors a Kick channel's chat in real-time via Pusher WebSocket.
No browser or authentication required for read-only monitoring.

Usage:
    1. Edit config.json with your chatroom ID and watchwords
    2. Run: python kick_chat_monitor.py

Finding your chatroom ID:
    - Go to kick.com/<channel_name> in your browser
    - Open DevTools (F12) → Network tab
    - Refresh the page
    - Look for request to api/v1/channels/<name> or api/v2/channels/<name>
    - In the JSON response, find "chatroom":{"id": XXXXXXX}
    - That number is your chatroom_id
"""

import asyncio
import json
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import websockets
except ImportError:
    print("Missing dependency. Install with:")
    print("  pip install websockets")
    sys.exit(1)


# ── ANSI Colors ──────────────────────────────────────────────────────────────

class Color:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    DIM     = "\033[2m"
    RED     = "\033[91m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    BLUE    = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN    = "\033[96m"
    WHITE   = "\033[97m"
    BG_RED  = "\033[41m"


# ── Configuration ────────────────────────────────────────────────────────────

DEFAULT_CONFIG = {
    "channel_name": "destiny",
    "chatroom_id": None,  # REQUIRED — see instructions above
    "pusher_app_key": "32cbd69e4b950bf97679",
    "pusher_url_template": "wss://ws-us2.pusher.com/app/{app_key}?protocol=7&client=js&version=8.4.0-rc2&flash=false",
    "watchwords": [
        "example_word"
    ],
    "case_sensitive": False,
    "show_all_messages": False,  # True = print every message; False = only matches
    "reconnect_delay_seconds": 5,
    "max_reconnect_attempts": 50,
    "logging": {
        "enabled": True,
        "log_dir": "logs",
        "log_matches": True,          # matches.jsonl — one JSON object per matched message
        "log_all_messages": False,     # all_messages.jsonl — every message (can get large!)
        "log_events": True,            # events.log — connection, errors, status in plain text
        "rotate_daily": True           # start new log files each day
    }
}

CONFIG_FILE = Path(__file__).parent / "config.json"


def load_config() -> dict:
    """Load config from file, or create a default one."""
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r") as f:
            user_cfg = json.load(f)
        # Merge with defaults (user values override)
        cfg = {**DEFAULT_CONFIG, **user_cfg}
    else:
        # Write default config for user to edit
        with open(CONFIG_FILE, "w") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"{Color.YELLOW}Created default config at: {CONFIG_FILE}{Color.RESET}")
        print(f"Please edit it with your chatroom_id and watchwords, then re-run.")
        sys.exit(0)

    # Validate
    if not cfg.get("chatroom_id"):
        print(f"{Color.RED}ERROR: chatroom_id is required in {CONFIG_FILE}{Color.RESET}")
        print(f"See the instructions at the top of this script to find it.")
        sys.exit(1)

    if not cfg.get("watchwords"):
        print(f"{Color.YELLOW}WARNING: No watchwords configured. Will show all messages.{Color.RESET}")
        cfg["show_all_messages"] = True

    return cfg


# ── File Logger ──────────────────────────────────────────────────────────────

class FileLogger:
    """Handles writing matches, messages, and events to log files."""

    def __init__(self, cfg: dict):
        log_cfg = cfg.get("logging", {})
        self.enabled = log_cfg.get("enabled", True)
        self.log_matches = log_cfg.get("log_matches", True)
        self.log_all_messages = log_cfg.get("log_all_messages", False)
        self.log_events = log_cfg.get("log_events", True)
        self.rotate_daily = log_cfg.get("rotate_daily", True)
        self.channel_name = cfg.get("channel_name", "unknown")

        if not self.enabled:
            return

        self.log_dir = Path(log_cfg.get("log_dir", "logs"))
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Open initial file handles
        self._current_date = self._today()
        self._open_files()

    def _today(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _filename(self, base: str, ext: str) -> Path:
        if self.rotate_daily:
            return self.log_dir / f"{base}_{self._current_date}{ext}"
        return self.log_dir / f"{base}{ext}"

    def _open_files(self):
        """Open (or reopen) file handles for the current day."""
        self._matches_fh = None
        self._all_msg_fh = None
        self._events_fh = None

        if self.log_matches:
            self._matches_fh = open(self._filename("matches", ".jsonl"), "a", encoding="utf-8")
        if self.log_all_messages:
            self._all_msg_fh = open(self._filename("all_messages", ".jsonl"), "a", encoding="utf-8")
        if self.log_events:
            self._events_fh = open(self._filename("events", ".log"), "a", encoding="utf-8")

    def _check_rotate(self):
        """If the date has changed and daily rotation is on, close and reopen files."""
        if not self.rotate_daily:
            return
        today = self._today()
        if today != self._current_date:
            self._current_date = today
            self.close()
            self._open_files()

    def log_match(self, msg: dict, matched_words: list[str]):
        """Write a matched message to matches.jsonl."""
        if not self.enabled or not self.log_matches or not self._matches_fh:
            return
        self._check_rotate()
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "channel": self.channel_name,
            "username": msg.get("username", ""),
            "content": msg.get("content", ""),
            "matched_words": matched_words,
            "message_id": msg.get("id", ""),
        }
        self._matches_fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._matches_fh.flush()

    def log_message(self, msg: dict):
        """Write any message to all_messages.jsonl."""
        if not self.enabled or not self.log_all_messages or not self._all_msg_fh:
            return
        self._check_rotate()
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "channel": self.channel_name,
            "username": msg.get("username", ""),
            "content": msg.get("content", ""),
            "message_id": msg.get("id", ""),
        }
        self._all_msg_fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._all_msg_fh.flush()

    def log_event(self, event_type: str, detail: str = ""):
        """Write a status/connection event to events.log."""
        if not self.enabled or not self.log_events or not self._events_fh:
            return
        self._check_rotate()
        ts = datetime.now(timezone.utc).isoformat()
        self._events_fh.write(f"[{ts}] {event_type}: {detail}\n")
        self._events_fh.flush()

    def close(self):
        """Flush and close all file handles."""
        for fh in (self._matches_fh, self._all_msg_fh, self._events_fh):
            if fh and not fh.closed:
                fh.flush()
                fh.close()

    def __del__(self):
        self.close()


# ── Message Parsing ──────────────────────────────────────────────────────────

def parse_chat_message(raw_data: str) -> dict | None:
    """Parse a Pusher event into a clean message dict, or None if not a chat message."""
    try:
        event = json.loads(raw_data)
    except json.JSONDecodeError:
        return None

    event_name = event.get("event", "")

    # We care about chat messages
    if event_name != "App\\Events\\ChatMessageEvent" and \
       event_name != "App\\Events\\ChatMessageSentEvent":
        return None

    try:
        data = json.loads(event.get("data", "{}"))
    except json.JSONDecodeError:
        return None

    # Handle both possible payload shapes
    # Shape 1: data has top-level id, content, sender
    # Shape 2: data has "message" and "user" keys
    if "id" in data and "content" in data:
        return {
            "id": data.get("id", ""),
            "content": data.get("content", ""),
            "username": data.get("sender", {}).get("username", "unknown"),
            "created_at": data.get("created_at", ""),
        }
    elif "message" in data:
        msg = data["message"] if isinstance(data["message"], dict) else {}
        user = data.get("user", data.get("sender", {}))
        return {
            "id": msg.get("id", data.get("id", "")),
            "content": msg.get("message", msg.get("content", "")),
            "username": user.get("username", "unknown"),
            "created_at": msg.get("created_at", ""),
        }

    return None


# ── Matching ─────────────────────────────────────────────────────────────────

def check_watchwords(content: str, watchwords: list[str], case_sensitive: bool) -> list[str]:
    """Return list of matched watchwords found in message content (substring match)."""
    if not case_sensitive:
        content_lower = content.lower()
        return [w for w in watchwords if w.lower() in content_lower]
    return [w for w in watchwords if w in content]


# ── Display ──────────────────────────────────────────────────────────────────

def print_banner(cfg: dict):
    print()
    print(f"{Color.CYAN}{Color.BOLD}╔══════════════════════════════════════════════╗{Color.RESET}")
    print(f"{Color.CYAN}{Color.BOLD}║       KICK CHAT MONITOR — LIVE              ║{Color.RESET}")
    print(f"{Color.CYAN}{Color.BOLD}╚══════════════════════════════════════════════╝{Color.RESET}")
    print(f"  Channel:    {Color.GREEN}{cfg['channel_name']}{Color.RESET}")
    print(f"  Chatroom:   {Color.GREEN}{cfg['chatroom_id']}{Color.RESET}")
    print(f"  Watchwords: {Color.YELLOW}{', '.join(cfg['watchwords'])}{Color.RESET}")
    print(f"  Mode:       {'All messages' if cfg['show_all_messages'] else 'Matches only'}")
    print(f"  Case:       {'Sensitive' if cfg['case_sensitive'] else 'Insensitive'}")
    log_cfg = cfg.get("logging", {})
    if log_cfg.get("enabled", False):
        log_dir = log_cfg.get("log_dir", "logs")
        parts = []
        if log_cfg.get("log_matches", True):
            parts.append("matches")
        if log_cfg.get("log_all_messages", False):
            parts.append("all messages")
        if log_cfg.get("log_events", True):
            parts.append("events")
        print(f"  Logging:    {Color.GREEN}{', '.join(parts)}{Color.RESET} → ./{log_dir}/")
    else:
        print(f"  Logging:    {Color.DIM}disabled{Color.RESET}")
    print(f"{Color.DIM}  Press Ctrl+C to stop{Color.RESET}")
    print()


def print_message(msg: dict, matched_words: list[str] | None = None):
    """Print a chat message to console with optional highlighting."""
    now = datetime.now().strftime("%H:%M:%S")

    if matched_words:
        # Highlighted match
        prefix = f"{Color.BG_RED}{Color.WHITE}{Color.BOLD} MATCH {Color.RESET}"
        words_str = f"{Color.RED}{', '.join(matched_words)}{Color.RESET}"
        print(f"{prefix} {Color.DIM}[{now}]{Color.RESET} "
              f"{Color.MAGENTA}{msg['username']}{Color.RESET}: "
              f"{Color.WHITE}{msg['content']}{Color.RESET}")
        print(f"         └─ Matched: {words_str}")
    else:
        # Normal message (only shown if show_all_messages is True)
        print(f"  {Color.DIM}[{now}]{Color.RESET} "
              f"{Color.BLUE}{msg['username']}{Color.RESET}: "
              f"{Color.DIM}{msg['content']}{Color.RESET}")


def print_status(text: str, color: str = Color.CYAN):
    now = datetime.now().strftime("%H:%M:%S")
    print(f"  {color}[{now}] ▸ {text}{Color.RESET}")


# ── WebSocket Client ─────────────────────────────────────────────────────────

class KickChatMonitor:
    def __init__(self, cfg: dict, logger: FileLogger):
        self.cfg = cfg
        self.logger = logger
        self.ws_url = cfg["pusher_url_template"].format(app_key=cfg["pusher_app_key"])
        self.channel = f"chatrooms.{cfg['chatroom_id']}"
        self.running = True
        self.message_count = 0
        self.match_count = 0

    async def connect_and_listen(self):
        """Main connection loop with auto-reconnect."""
        attempt = 0

        while self.running and attempt < self.cfg["max_reconnect_attempts"]:
            try:
                await self._session()
                attempt = 0  # Reset on clean disconnect
            except (websockets.ConnectionClosed, ConnectionError, OSError) as e:
                attempt += 1
                delay = self.cfg["reconnect_delay_seconds"]
                self.logger.log_event("DISCONNECT", f"{e} — reconnect attempt {attempt}")
                print_status(
                    f"Connection lost ({e}). Reconnecting in {delay}s... "
                    f"(attempt {attempt}/{self.cfg['max_reconnect_attempts']})",
                    Color.YELLOW
                )
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                self.running = False
                break

        if attempt >= self.cfg["max_reconnect_attempts"]:
            self.logger.log_event("FATAL", "Max reconnect attempts reached")
            print_status("Max reconnect attempts reached. Exiting.", Color.RED)

    async def _session(self):
        """Single WebSocket session."""
        print_status(f"Connecting to Pusher WebSocket...")

        async with websockets.connect(
            self.ws_url,
            ping_interval=30,
            ping_timeout=10,
            close_timeout=5
        ) as ws:
            # Wait for Pusher connection established event
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            event = json.loads(raw)
            if event.get("event") == "pusher:connection_established":
                print_status("Connected to Pusher!", Color.GREEN)
                self.logger.log_event("CONNECTED", "Pusher WebSocket established")
            else:
                print_status(f"Unexpected first event: {event.get('event')}", Color.YELLOW)
                self.logger.log_event("WARNING", f"Unexpected first event: {event.get('event')}")

            # Subscribe to the chatroom channel
            subscribe_msg = json.dumps({
                "event": "pusher:subscribe",
                "data": {"channel": self.channel}
            })
            await ws.send(subscribe_msg)
            self.logger.log_event("SUBSCRIBED", f"Channel: {self.channel}")
            print_status(f"Subscribed to {self.channel}", Color.GREEN)
            print_status("Listening for messages...", Color.GREEN)
            print()

            # Message loop
            async for raw_msg in ws:
                if not self.running:
                    break
                self._handle_message(raw_msg)

    def _handle_message(self, raw_msg: str):
        """Process a single raw WebSocket message."""
        # Handle Pusher internal events
        try:
            event = json.loads(raw_msg)
            event_name = event.get("event", "")
        except json.JSONDecodeError:
            return

        # Respond to Pusher pings to keep connection alive
        if event_name == "pusher:ping":
            # Note: pong is handled by the websockets library ping/pong,
            # but Pusher also sends application-level pings
            return

        if event_name == "pusher_internal:subscription_succeeded":
            return  # Already logged

        # Parse chat message
        msg = parse_chat_message(raw_msg)
        if not msg or not msg["content"]:
            return

        self.message_count += 1

        # Log every message if configured
        self.logger.log_message(msg)

        # Check for watchword matches
        matches = check_watchwords(
            msg["content"],
            self.cfg["watchwords"],
            self.cfg["case_sensitive"]
        )

        if matches:
            self.match_count += 1
            self.logger.log_match(msg, matches)
            print_message(msg, matches)
        elif self.cfg["show_all_messages"]:
            print_message(msg)

    def stop(self):
        self.running = False
        print()
        print_status(f"Shutting down. Messages seen: {self.message_count}, Matches: {self.match_count}")
        self.logger.log_event("SHUTDOWN", f"Messages: {self.message_count}, Matches: {self.match_count}")
        self.logger.close()


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    cfg = load_config()
    print_banner(cfg)

    logger = FileLogger(cfg)
    logger.log_event("STARTUP", f"Channel: {cfg['channel_name']}, Watchwords: {cfg['watchwords']}")

    monitor = KickChatMonitor(cfg, logger)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Handle Ctrl+C gracefully
    def shutdown(sig, frame):
        monitor.stop()
        loop.call_soon_threadsafe(loop.stop)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        loop.run_until_complete(monitor.connect_and_listen())
    except KeyboardInterrupt:
        monitor.stop()
    finally:
        loop.close()


if __name__ == "__main__":
    main()
