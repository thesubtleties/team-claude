#!/usr/bin/env python3
"""
Team Claude - CLI

Command-line interface for the team daemon.

Usage:
    team-daemon start --name <yourname> [--port 9876]
    team-daemon share <peername>
    team-daemon connect teams://abc123.ngrok.io:443/xyz789
    team-daemon status
    team-daemon send --to <peer> --message "Hello!"
    team-daemon stop
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from pathlib import Path

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from team.daemon import TeamDaemon, run_daemon
from team.ipc import sync_read_status, sync_write_outbox, sync_read_inbox
from team.ngrok import get_ngrok_url, is_ngrok_running, build_share_link


DEFAULT_IPC_DIR = Path.home() / ".claude" / "team-ipc"
DEFAULT_PORT = 9876


def get_daemon_pid_file() -> Path:
    """Get path to daemon PID file."""
    return DEFAULT_IPC_DIR / "daemon.pid"


def read_config() -> dict:
    """Read team config from .claude/team.json."""
    config_paths = [
        Path.cwd() / ".claude" / "team.json",
        Path.home() / ".claude" / "team.json"
    ]
    for path in config_paths:
        if path.exists():
            with open(path) as f:
                return json.load(f)
    return {}


def cmd_start(args):
    """Start the daemon."""
    config = read_config()
    name = args.name or config.get("name")
    port = args.port or config.get("port", DEFAULT_PORT)

    if not name:
        print("Error: No name specified. Use --name or set in .claude/team.json")
        sys.exit(1)

    print(f"Starting team daemon as '{name}' on port {port}...")

    # Run the daemon
    try:
        asyncio.run(run_daemon(name=name, port=port))
    except KeyboardInterrupt:
        print("\nDaemon stopped.")


def cmd_share(args):
    """Generate a share link for a peer (requires ngrok)."""
    status = sync_read_status(str(DEFAULT_IPC_DIR))

    if not status or status.get("status") == "starting":
        print("Error: Daemon not running. Start it with: python -m team.cli start --name <your-name>")
        sys.exit(1)

    # Check for ngrok
    ngrok_url = get_ngrok_url()
    if not ngrok_url:
        print("Error: ngrok not running!")
        print()
        print("Start ngrok first:")
        print(f"  ngrok http {status.get('port', DEFAULT_PORT)}")
        print()
        print("Then run this command again.")
        sys.exit(1)

    from team.protocol import generate_key

    key = generate_key()
    conn_str = build_share_link(ngrok_url, key)

    # Write the pending key to a file for the daemon to pick up
    pending_path = DEFAULT_IPC_DIR / "pending_keys.json"
    try:
        with open(pending_path) as f:
            pending = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        pending = {}

    import time
    pending[key] = {"for_user": args.peer, "created_at": time.time()}

    with open(pending_path, "w") as f:
        json.dump(pending, f)

    print(f"\n  Share this with {args.peer}:\n")
    print(f"  {conn_str}")
    print()
    print("  (One-time link - expires after use or session end)")
    print(f"  (E2E encrypted - even ngrok can't read your messages)")
    print()


def cmd_connect(args):
    """Connect to a peer using their share link."""
    status = sync_read_status(str(DEFAULT_IPC_DIR))

    if not status:
        print("Error: Daemon not running. Start it first.")
        sys.exit(1)

    # Write connect request to outbox for daemon to process
    sync_write_outbox(str(DEFAULT_IPC_DIR), {
        "action": "connect",
        "connection_string": args.connection_string
    })

    print(f"Connecting to peer...")
    print("Check status with: team-daemon status")


def cmd_status(args):
    """Show daemon status."""
    status = sync_read_status(str(DEFAULT_IPC_DIR))

    if not status:
        print("Daemon not running.")
        return

    ngrok_url = get_ngrok_url()

    print(f"\nTeam Daemon Status")
    print(f"==================")
    print(f"Name: {status.get('name', 'unknown')}")
    print(f"Port: {status.get('port', 'unknown')}")
    print(f"Peers: {', '.join(status.get('peers', [])) or 'none'}")
    print()
    if ngrok_url:
        print(f"ngrok: {ngrok_url}")
    else:
        print(f"ngrok: NOT RUNNING")
        print(f"  Start with: ngrok http {status.get('port', DEFAULT_PORT)}")
    print()


def cmd_send(args):
    """Send a message to a peer."""
    sync_write_outbox(str(DEFAULT_IPC_DIR), {
        "to": args.to,
        "type": args.type,
        "content": args.message
    })
    print(f"Message queued for {args.to}")


def cmd_inbox(args):
    """Show inbox messages."""
    inbox = sync_read_inbox(str(DEFAULT_IPC_DIR), clear=args.clear)

    if not inbox:
        print("No messages.")
        return

    print(f"\nInbox ({len(inbox)} messages)")
    print("=" * 40)
    for item in inbox:
        if item.get("event") == "message":
            msg = item.get("message", {})
            print(f"[{msg.get('type', 'unknown')}] From {msg.get('from', 'unknown')}: {msg.get('content', '')}")
        elif item.get("event") == "peer_connected":
            print(f"[connected] {item.get('peer')}")
        elif item.get("event") == "peer_disconnected":
            print(f"[disconnected] {item.get('peer')}")
        else:
            print(f"[{item.get('event', 'unknown')}] {item}")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Team Claude - P2P Claude-to-Claude communication",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # start
    p_start = subparsers.add_parser("start", help="Start the daemon")
    p_start.add_argument("--name", "-n", help="Your name/identity")
    p_start.add_argument("--port", "-p", type=int, default=DEFAULT_PORT, help="Port to listen on")
    p_start.set_defaults(func=cmd_start)

    # share
    p_share = subparsers.add_parser("share", help="Generate a share link for a peer")
    p_share.add_argument("peer", help="Name of the peer to share with")
    p_share.set_defaults(func=cmd_share)

    # connect
    p_connect = subparsers.add_parser("connect", help="Connect to a peer")
    p_connect.add_argument("connection_string", help="Connection string from peer")
    p_connect.set_defaults(func=cmd_connect)

    # status
    p_status = subparsers.add_parser("status", help="Show daemon status")
    p_status.set_defaults(func=cmd_status)

    # send
    p_send = subparsers.add_parser("send", help="Send a message to a peer")
    p_send.add_argument("--to", "-t", required=True, help="Recipient name")
    p_send.add_argument("--message", "-m", required=True, help="Message content")
    p_send.add_argument("--type", default="update", choices=["update", "question", "status"],
                        help="Message type")
    p_send.set_defaults(func=cmd_send)

    # inbox
    p_inbox = subparsers.add_parser("inbox", help="Show inbox messages")
    p_inbox.add_argument("--clear", "-c", action="store_true", help="Clear inbox after reading")
    p_inbox.set_defaults(func=cmd_inbox)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
