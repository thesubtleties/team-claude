#!/bin/bash
# Team Claude - Inbox Hook (Shell version)
#
# Checks for incoming messages from peers.
# Simpler than the TypeScript version, polls inbox on each invocation.

IPC_DIR="$HOME/.claude/team-ipc"
INBOX_PATH="$IPC_DIR/inbox.json"
LAST_READ_PATH="$IPC_DIR/.last_read"

# Read last processed ID
LAST_ID=""
if [ -f "$LAST_READ_PATH" ]; then
    LAST_ID=$(cat "$LAST_READ_PATH")
fi

# Check if inbox exists and has content
if [ ! -f "$INBOX_PATH" ]; then
    exit 0
fi

# Use Python to process the inbox (more reliable JSON handling)
python3 << 'PYTHON_SCRIPT'
import json
import sys
import os

ipc_dir = os.path.expanduser("~/.claude/team-ipc")
inbox_path = os.path.join(ipc_dir, "inbox.json")
last_read_path = os.path.join(ipc_dir, ".last_read")

# Read last ID
try:
    with open(last_read_path) as f:
        last_id = f.read().strip()
except:
    last_id = ""

# Read inbox
try:
    with open(inbox_path) as f:
        inbox = json.load(f)
except:
    sys.exit(0)

if not inbox:
    sys.exit(0)

# Find new items
new_items = []
found_last = (last_id == "")

for item in inbox:
    if found_last:
        new_items.append(item)
    elif item.get("_id") == last_id:
        found_last = True

# If last_id not found, treat all as new
if not found_last and last_id:
    new_items = inbox

if not new_items:
    sys.exit(0)

# Format messages
output_lines = []
for item in new_items:
    event = item.get("event", "")

    if event == "message":
        msg = item.get("message", {})
        msg_type = msg.get("type", "update")
        from_user = msg.get("from", "unknown")
        content = msg.get("content", "")

        if msg_type == "question":
            output_lines.append(f"**Question from {from_user}:** {content}")
        elif msg_type == "update":
            output_lines.append(f"**Update from {from_user}:** {content}")
        elif msg_type == "response":
            output_lines.append(f"**{from_user} responded:** {content}")
        else:
            output_lines.append(f"**Message from {from_user}:** {content}")

    elif event == "peer_connected":
        peer = item.get("peer", "unknown")
        output_lines.append(f"**{peer} connected.** You can now exchange messages.")

    elif event == "peer_disconnected":
        peer = item.get("peer", "unknown")
        output_lines.append(f"**{peer} disconnected.**")

# Update last read
if new_items:
    with open(last_read_path, "w") as f:
        f.write(new_items[-1].get("_id", ""))

# Output
if output_lines:
    result = "\n".join(output_lines)
    print(json.dumps({"result": f"<team-message>\n{result}\n</team-message>"}))
PYTHON_SCRIPT
