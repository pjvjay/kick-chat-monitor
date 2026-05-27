# kick-chat-monitor

**Real-time Kick.com chat monitor with watchword filtering and structured logging.**

Connects directly to Kick's Pusher WebSocket — no browser, no authentication, no scraping. Monitors any public channel's live chat and alerts when configurable watchwords appear.

## Features

- **Zero-auth connection** — uses Kick's public Pusher WebSocket endpoint
- **Watchword filtering** — highlight and log messages containing keywords you care about
- **Structured logging** — JSONL match logs and plain-text event logs with daily file rotation
- **Auto-reconnect** — configurable retry logic with exponential-safe delays
- **Colour-coded terminal output** — matched messages stand out visually

## Requirements

- Python 3.10+

## Quick Start

```bash
# 1. Clone and set up
git clone https://github.com/pjvjay/kick-chat-monitor
cd kick-chat-monitor
./setup.sh

# 2. Edit config.json with your channel and watchwords
#    (config.json is auto-created on first run with defaults)

# 3. Run
./setup.sh run
# or
python kick_mon.py
```

## Configuration

On first run, `config.json` is created automatically. Edit it before re-running:

```json
{
  "channel_name": "yourchannel",
  "chatroom_id": 1234567,
  "watchwords": ["keyword1", "keyword2"],
  "case_sensitive": false,
  "show_all_messages": false,
  "reconnect_delay_seconds": 5,
  "max_reconnect_attempts": 50,
  "logging": {
    "enabled": true,
    "log_dir": "logs",
    "log_matches": true,
    "log_all_messages": false,
    "log_events": true,
    "rotate_daily": true
  }
}
```

### Finding your chatroom ID

1. Go to `kick.com/<channel_name>` in your browser
2. Open DevTools → Network tab → refresh the page
3. Find the request to `api/v1/channels/<name>` or `api/v2/channels/<name>`
4. In the JSON response, look for `"chatroom": {"id": XXXXXXX}`

## Output

**Terminal** — matched messages are highlighted in red with the matched words shown below:

```
╔══════════════════════════════════════════════╗
║       KICK CHAT MONITOR — LIVE              ║
╚══════════════════════════════════════════════╝
  Channel:    destiny
  Watchwords: lol, pog, gg

 MATCH  [14:32:07] xQc: poggers that was insane
         └─ Matched: pog
```

**Log files** (in `./logs/`):

| File | Contents |
|---|---|
| `matches_YYYY-MM-DD.jsonl` | One JSON record per matched message |
| `events_YYYY-MM-DD.log` | Connection events, reconnects, shutdowns |
| `all_messages_YYYY-MM-DD.jsonl` | Every message (opt-in, can be large) |

Each match record:
```json
{
  "timestamp": "2026-03-01T14:32:07Z",
  "channel": "destiny",
  "username": "xQc",
  "content": "poggers that was insane",
  "matched_words": ["pog"],
  "message_id": "12345678"
}
```

## Project Structure

```
kick-chat-monitor/
├── kick_mon.py        # Main monitor script
├── config.json        # Your config (gitignored)
├── config.json.example
├── requirements.txt   # websockets only
├── setup.sh           # Setup + run helper
└── logs/              # Output logs (gitignored)
```

## How It Works

Kick.com uses [Pusher](https://pusher.com/) for real-time chat. This tool connects to the same WebSocket endpoint the Kick web app uses, subscribes to the `chatrooms.<id>` channel, and processes `ChatMessageEvent` frames as they arrive — all without needing a Kick account or API key.

```
Kick Pusher WSS  →  subscribe chatrooms.<id>  →  parse ChatMessageEvent
      ↓
  watchword check  →  match? → print + log to JSONL
                  ↘  no match? → log all_messages (if enabled)
```
