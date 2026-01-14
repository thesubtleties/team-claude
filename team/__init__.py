"""
Team Claude - P2P Claude-to-Claude Communication

A lightweight system for real-time communication between Claude Code instances.
"""
from .protocol import Message, MessageType, Context, generate_key
from .daemon import TeamDaemon, run_daemon
from .ipc import IPCManager

__all__ = [
    "Message",
    "MessageType",
    "Context",
    "generate_key",
    "TeamDaemon",
    "run_daemon",
    "IPCManager",
]
