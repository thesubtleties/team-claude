"""
Team Claude - File-based IPC

Handles communication between the daemon and Claude via JSON files.
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import aiofiles
import aiofiles.os


class IPCManager:
    """
    File-based IPC for daemon <-> Claude communication.

    Files:
    - inbox.json: Messages FROM peers TO Claude (daemon writes, Claude reads)
    - outbox.json: Messages FROM Claude TO peers (Claude writes, daemon reads)
    - status.json: Daemon status (daemon writes, Claude reads)
    """

    def __init__(self, ipc_dir: Path):
        self.ipc_dir = ipc_dir
        self.inbox_path = ipc_dir / "inbox.json"
        self.outbox_path = ipc_dir / "outbox.json"
        self.status_path = ipc_dir / "status.json"
        self._lock = asyncio.Lock()

    async def initialize(self):
        """Initialize IPC files."""
        self.ipc_dir.mkdir(parents=True, exist_ok=True)

        # Initialize with empty arrays/objects
        await self._write_json(self.inbox_path, [])
        await self._write_json(self.outbox_path, [])
        await self._write_json(self.status_path, {"status": "starting"})

    async def cleanup(self):
        """Clean up IPC files on shutdown."""
        for path in [self.inbox_path, self.outbox_path, self.status_path]:
            try:
                await aiofiles.os.remove(path)
            except FileNotFoundError:
                pass

    async def _write_json(self, path: Path, data: Any):
        """Atomically write JSON to a file."""
        tmp_path = path.with_suffix(".tmp")
        async with aiofiles.open(tmp_path, "w") as f:
            await f.write(json.dumps(data, indent=2))
        os.replace(tmp_path, path)

    async def _read_json(self, path: Path) -> Any:
        """Read JSON from a file."""
        try:
            async with aiofiles.open(path, "r") as f:
                content = await f.read()
                return json.loads(content) if content else None
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    async def write_inbox(self, item: dict):
        """
        Append an item to the inbox for Claude to read.

        Items are timestamped and have an ID.
        """
        async with self._lock:
            inbox = await self._read_json(self.inbox_path) or []
            item["_ts"] = datetime.utcnow().isoformat()
            item["_id"] = f"{len(inbox)}"
            inbox.append(item)
            await self._write_json(self.inbox_path, inbox)

    async def read_inbox(self, clear: bool = False) -> list[dict]:
        """
        Read all items from the inbox.

        If clear=True, empties the inbox after reading.
        """
        async with self._lock:
            inbox = await self._read_json(self.inbox_path) or []
            if clear and inbox:
                await self._write_json(self.inbox_path, [])
            return inbox

    async def read_outbox(self, clear: bool = True) -> list[dict]:
        """
        Read and clear items from the outbox (messages from Claude).

        Default clears after reading since we're processing them.
        """
        async with self._lock:
            outbox = await self._read_json(self.outbox_path) or []
            if clear and outbox:
                await self._write_json(self.outbox_path, [])
            return outbox

    async def write_outbox(self, item: dict):
        """
        Append an item to the outbox (for Claude to write, daemon to read).

        This is called by Claude via the skill.
        """
        async with self._lock:
            outbox = await self._read_json(self.outbox_path) or []
            item["_ts"] = datetime.utcnow().isoformat()
            outbox.append(item)
            await self._write_json(self.outbox_path, outbox)

    async def write_status(self, status: dict):
        """Update the daemon status file."""
        status["_updated"] = datetime.utcnow().isoformat()
        await self._write_json(self.status_path, status)

    async def read_status(self) -> dict:
        """Read the daemon status."""
        return await self._read_json(self.status_path) or {}


# Synchronous helpers for Claude to use via subprocess
def sync_read_inbox(ipc_dir: str, clear: bool = False) -> list[dict]:
    """Synchronous inbox read for use by Claude."""
    import json
    path = Path(ipc_dir) / "inbox.json"
    try:
        with open(path) as f:
            inbox = json.load(f)
        if clear and inbox:
            with open(path, "w") as f:
                json.dump([], f)
        return inbox
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def sync_write_outbox(ipc_dir: str, item: dict):
    """Synchronous outbox write for use by Claude."""
    import json
    from datetime import datetime
    path = Path(ipc_dir) / "outbox.json"
    try:
        with open(path) as f:
            outbox = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        outbox = []
    item["_ts"] = datetime.utcnow().isoformat()
    outbox.append(item)
    with open(path, "w") as f:
        json.dump(outbox, f)


def sync_read_status(ipc_dir: str) -> dict:
    """Synchronous status read for use by Claude."""
    import json
    path = Path(ipc_dir) / "status.json"
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
