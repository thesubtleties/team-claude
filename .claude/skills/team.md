# /team - P2P Claude-to-Claude Communication

Real-time messaging between Claude Code instances on your team.

## Commands

### Share Session
```
/team share <name>
```
Generate a one-time connection link for a teammate. They paste this into their Claude to connect.

### Connect
```
/team connect <connection-string>
```
Connect using a link shared by a teammate. The link looks like `team://192.168.1.50:9876/abc123`.

### Send Message
```
/team tell <name> <message>
# or
tell <name> about <topic>
update <name> about <changes>
```
Send an update to a connected peer. Automatically includes relevant context (recent git diff, file pointers).

### Ask Question
```
/team ask <name> <question>
# or
ask <name> if <question>
```
Send a question and wait for their response. They'll see it with response options.

### Check Status
```
/team status
# or
what's <name> working on?
```
See connected peers and what they're working on.

### Disconnect
```
/team disconnect
```
End the current session sharing.

## How It Works

1. **Daemon**: A small Python server runs in the background handling connections
2. **One-time keys**: Each session requires explicit sharing - no persistent connections
3. **File-based IPC**: Messages pass through JSON files the daemon and Claude both read/write
4. **Context pointers**: Large content (diffs, files) sent as references, expanded on demand

## Setup

First time setup:
```bash
# Install dependencies
pip install websockets aiofiles

# Create config
echo '{"name": "your-name", "port": 9876}' > .claude/team.json

# Start daemon (in another terminal or background)
python -m team.cli start --name your-name
```

## Implementation

When the user invokes `/team` or uses natural language patterns (tell X, ask X, share with X), execute the appropriate action:

### /team share <name>
```bash
# Generate share link
python -c "
import sys
sys.path.insert(0, '.')
from team.protocol import generate_key, build_connection_string
from team.ipc import sync_read_status
import json
from pathlib import Path

ipc_dir = Path.home() / '.claude' / 'team-ipc'
status = sync_read_status(str(ipc_dir))
if not status:
    print('ERROR: Daemon not running. Start it with: python -m team.cli start --name <name>')
    sys.exit(1)

key = generate_key()
conn = build_connection_string(status['ip'], status['port'], key)

# Save pending key
pending_path = ipc_dir / 'pending_keys.json'
try:
    with open(pending_path) as f:
        pending = json.load(f)
except:
    pending = {}
pending[key] = {'for_user': '$NAME'}
with open(pending_path, 'w') as f:
    json.dump(pending, f)

print(conn)
"
```
Then output the connection string for the user to share.

### /team connect <url>
```bash
# Write connect request
python -c "
from team.ipc import sync_write_outbox
from pathlib import Path
sync_write_outbox(str(Path.home() / '.claude' / 'team-ipc'), {
    'action': 'connect',
    'connection_string': '$URL'
})
print('Connecting...')
"
```

### /team tell <name> <message>
```bash
# Get recent git context if available
git diff --stat HEAD~1 2>/dev/null || echo "no git context"

# Send message
python -c "
from team.ipc import sync_write_outbox
from pathlib import Path
sync_write_outbox(str(Path.home() / '.claude' / 'team-ipc'), {
    'to': '$NAME',
    'type': 'update',
    'content': '$MESSAGE',
    'context': {
        'diff': '''$DIFF''',
        'summary': '$SUMMARY'
    }
})
print('Sent')
"
```

### /team ask <name> <question>
```bash
python -c "
from team.ipc import sync_write_outbox
from pathlib import Path
sync_write_outbox(str(Path.home() / '.claude' / 'team-ipc'), {
    'to': '$NAME',
    'type': 'question',
    'content': '$QUESTION'
})
"
```
Then monitor inbox for response.

### /team status
```bash
python -c "
from team.ipc import sync_read_status, sync_read_inbox
from pathlib import Path
import json
status = sync_read_status(str(Path.home() / '.claude' / 'team-ipc'))
print(json.dumps(status, indent=2))
"
```

### Checking inbox
```bash
python -c "
from team.ipc import sync_read_inbox
from pathlib import Path
import json
inbox = sync_read_inbox(str(Path.home() / '.claude' / 'team-ipc'), clear=False)
for item in inbox:
    print(json.dumps(item))
"
```

## Natural Language Patterns

Recognize these patterns and map to commands:

| Pattern | Action |
|---------|--------|
| "share this session with josh" | `/team share josh` |
| "tell josh about X" | `/team tell josh <compose message about X>` |
| "update josh on the auth feature" | `/team tell josh <compose update about auth>` |
| "ask josh if he wants X" | `/team ask josh "Do you want X?"` |
| "what's josh working on" | `/team status` (query josh specifically) |
| `team://...` (pasted URL) | `/team connect <url>` |

## Context Sharing

When sending updates, automatically gather relevant context:
1. Recent git diff (`git diff HEAD~1`)
2. Files you've edited this session
3. AI-generated summary of changes

Send as pointers in the message. Recipient can expand on demand.
