# Team Claude

P2P real-time communication between Claude Code instances.

Say "tell josh about the auth feature" and your Claude talks to Josh's Claude. E2E encrypted, one-time session keys, nothing auto-starts.

## Quick Start

```bash
# Clone and install
git clone <this-repo>
cd team-claude
./install.sh  # Prompts for your name, installs deps

# Start a session (manual - nothing auto-runs)
python -m team.cli start --name yourname  # Terminal 1
ngrok http 9876                            # Terminal 2

# Share with teammate
python -m team.cli share teammate-name
# → teams://abc123.ngrok.io:443/xyz789
```

## Your Teammate

They clone the repo, run `./install.sh`, then:

```bash
python -m team.cli start --name theirname
python -m team.cli connect teams://abc123.ngrok.io:443/xyz789
```

Done. You can now message each other.

## Usage

Once connected, in Claude Code:

```
"tell josh about the changes I just made"
"ask josh if he wants me to handle the error states"
"what's josh working on?"
```

Or use explicit commands:

```
/team tell josh <message>
/team ask josh <question>
/team status
```

## Security

- **TLS on wire**: ngrok handles HTTPS
- **E2E encrypted**: Even ngrok can't read your messages
- **One-time keys**: Session key burns after use
- **Manual start**: Nothing runs until you start it

## Requirements

- Python 3.8+
- ngrok account (free) - only the person sharing needs this
- Claude Code

## How It Works

1. You run a local daemon (WebSocket server)
2. ngrok exposes it publicly
3. You generate a one-time share link
4. Teammate connects using that link
5. Messages are E2E encrypted using the session key
6. Connection is bidirectional once established

## Files

```
team/
├── daemon.py      # WebSocket server
├── protocol.py    # Messages + encryption
├── ipc.py         # Claude ↔ daemon communication
├── cli.py         # Command line interface
└── ngrok.py       # ngrok auto-detection

.claude/
├── skills/team.md # /team skill for Claude
├── hooks/         # Message injection hook
└── settings.json  # Hook registration
```

## License

MIT
