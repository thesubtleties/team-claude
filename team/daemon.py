"""
Team Claude - P2P Daemon

WebSocket server that handles peer connections and message routing.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    import websockets
    from websockets.server import WebSocketServerProtocol
    from websockets.client import WebSocketClientProtocol
except ImportError:
    print("Install websockets: pip install websockets")
    raise

from .protocol import (
    Message, MessageType, Context,
    generate_key, parse_connection_string, build_connection_string,
    MessageEncryption, EncryptedMessage
)
from .ipc import IPCManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("team-daemon")


@dataclass
class PendingKey:
    """A one-time key waiting for connection."""
    key: str
    for_user: str
    created_at: float


@dataclass
class Peer:
    """A connected peer."""
    name: str
    websocket: WebSocketServerProtocol | WebSocketClientProtocol
    encryption: MessageEncryption  # End-to-end encryption using session key
    status: str = "connected"
    working_on: str = ""


class TeamDaemon:
    """
    P2P daemon for Claude-to-Claude communication.

    Handles:
    - WebSocket server for incoming connections
    - One-time key generation and validation
    - Peer connection management
    - Message routing
    - File-based IPC with Claude
    """

    def __init__(
        self,
        name: str,
        port: int = 9876,
        ipc_dir: Optional[Path] = None
    ):
        self.name = name
        self.port = port
        self.ipc_dir = ipc_dir or Path.home() / ".claude" / "team-ipc"

        # State
        self.pending_keys: dict[str, PendingKey] = {}  # key -> PendingKey
        self.peers: dict[str, Peer] = {}  # name -> Peer
        self.server: Optional[websockets.WebSocketServer] = None
        self.ipc: Optional[IPCManager] = None

        # For clean shutdown
        self._shutdown_event = asyncio.Event()

    def get_local_ip(self) -> str:
        """Get the local IP address for connection strings."""
        try:
            # Connect to an external address to determine local IP
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def generate_share_link(self, for_user: str) -> str:
        """
        Generate a one-time connection string for a peer.

        Returns something like: team://192.168.1.50:9876/x7k9mQ2p
        """
        key = generate_key()
        self.pending_keys[key] = PendingKey(
            key=key,
            for_user=for_user,
            created_at=asyncio.get_event_loop().time()
        )
        ip = self.get_local_ip()
        return build_connection_string(ip, self.port, key)

    def validate_and_consume_key(self, key: str) -> Optional[tuple[str, MessageEncryption]]:
        """
        Validate a key and consume it (one-time use).

        Returns (expected_user_name, encryption) if valid, None otherwise.
        The encryption object is created from the session key for E2E encryption.
        """
        # Check in-memory keys first
        if key in self.pending_keys:
            pending = self.pending_keys.pop(key)
            encryption = MessageEncryption(key)
            return pending.for_user, encryption

        # Check file-based keys (written by CLI)
        pending_path = self.ipc_dir / "pending_keys.json"
        try:
            import json
            with open(pending_path) as f:
                file_keys = json.load(f)
            if key in file_keys:
                pending = file_keys.pop(key)
                # Update file
                with open(pending_path, "w") as f:
                    json.dump(file_keys, f)
                encryption = MessageEncryption(key)
                return pending.get("for_user", "unknown"), encryption
        except (FileNotFoundError, json.JSONDecodeError):
            pass

        return None

    async def handle_connection(self, websocket: WebSocketServerProtocol):
        """Handle an incoming WebSocket connection."""
        peer_name = None
        encryption = None
        try:
            # First message must be a CONNECT with the key
            raw = await asyncio.wait_for(websocket.recv(), timeout=30.0)
            msg = Message.from_json(raw)

            if msg.type != MessageType.CONNECT:
                await websocket.close(1002, "Expected CONNECT message")
                return

            # Validate key (sent in content field)
            key = msg.content
            result = self.validate_and_consume_key(key)

            if result is None:
                await websocket.close(1002, "Invalid or expired key")
                logger.warning(f"Connection rejected: invalid key")
                return

            expected_user, encryption = result
            peer_name = msg.from_user
            logger.info(f"Peer connected: {peer_name} (E2E encrypted)")

            # Register peer with encryption
            self.peers[peer_name] = Peer(name=peer_name, websocket=websocket, encryption=encryption)

            # Send ACK
            ack = Message(
                type=MessageType.ACK,
                from_user=self.name,
                to_user=peer_name,
                content="connected"
            )
            await websocket.send(ack.to_json())

            # Write to IPC inbox
            if self.ipc:
                await self.ipc.write_inbox({
                    "event": "peer_connected",
                    "peer": peer_name,
                    "encrypted": True
                })

            # Message loop - all messages after handshake are encrypted
            async for raw in websocket:
                try:
                    enc_msg = EncryptedMessage.from_json(raw)
                    msg = enc_msg.to_message(encryption)  # Decrypt
                    await self.handle_message(msg, websocket)
                except json.JSONDecodeError:
                    logger.error(f"Invalid JSON from {peer_name}")
                except Exception as e:
                    logger.error(f"Error handling message: {e}")

        except asyncio.TimeoutError:
            logger.warning("Connection timed out waiting for CONNECT")
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Peer disconnected: {peer_name or 'unknown'}")
        finally:
            if peer_name and peer_name in self.peers:
                del self.peers[peer_name]
                if self.ipc:
                    await self.ipc.write_inbox({
                        "event": "peer_disconnected",
                        "peer": peer_name
                    })

    async def handle_message(self, msg: Message, websocket):
        """Handle an incoming message."""
        logger.info(f"Message from {msg.from_user}: {msg.type.value}")

        # Write to IPC inbox for Claude to see
        if self.ipc:
            await self.ipc.write_inbox({
                "event": "message",
                "message": json.loads(msg.to_json())
            })

    async def connect_to_peer(self, connection_string: str) -> bool:
        """
        Connect to a peer using their share link.

        Returns True on success.
        """
        try:
            scheme, host, port, key, secure = parse_connection_string(connection_string)

            if scheme == "ssh":
                # TODO: Implement SSH tunneling
                logger.error("SSH tunneling not yet implemented")
                return False

            # Use WSS for secure connections, WS for local/testing
            proto = "wss" if secure else "ws"
            uri = f"{proto}://{host}:{port}"
            logger.info(f"Connecting to {uri} (secure={secure})...")

            websocket = await websockets.connect(uri)

            # Send CONNECT message with key
            connect_msg = Message(
                type=MessageType.CONNECT,
                from_user=self.name,
                to_user="",  # Don't know their name yet
                content=key
            )
            await websocket.send(connect_msg.to_json())

            # Wait for ACK
            raw = await asyncio.wait_for(websocket.recv(), timeout=10.0)
            ack = Message.from_json(raw)

            if ack.type != MessageType.ACK:
                logger.error(f"Expected ACK, got {ack.type}")
                await websocket.close()
                return False

            peer_name = ack.from_user

            # Create encryption from the session key
            encryption = MessageEncryption(key)
            logger.info(f"Connected to {peer_name} (E2E encrypted)")

            # Register peer with encryption
            self.peers[peer_name] = Peer(name=peer_name, websocket=websocket, encryption=encryption)

            # Start receive loop in background
            asyncio.create_task(self._peer_receive_loop(peer_name, websocket, encryption))

            # Write to IPC
            if self.ipc:
                await self.ipc.write_inbox({
                    "event": "peer_connected",
                    "peer": peer_name,
                    "encrypted": True
                })

            return True

        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            return False

    async def _peer_receive_loop(self, peer_name: str, websocket, encryption: MessageEncryption):
        """Receive messages from a peer we connected to."""
        try:
            async for raw in websocket:
                try:
                    enc_msg = EncryptedMessage.from_json(raw)
                    msg = enc_msg.to_message(encryption)  # Decrypt
                    await self.handle_message(msg, websocket)
                except Exception as e:
                    logger.error(f"Error handling message: {e}")
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Peer disconnected: {peer_name}")
        finally:
            if peer_name in self.peers:
                del self.peers[peer_name]
                if self.ipc:
                    await self.ipc.write_inbox({
                        "event": "peer_disconnected",
                        "peer": peer_name
                    })

    async def send_message(self, to_user: str, msg: Message) -> bool:
        """Send an encrypted message to a connected peer."""
        if to_user not in self.peers:
            logger.error(f"Peer not connected: {to_user}")
            return False

        peer = self.peers[to_user]
        try:
            # Encrypt the message before sending
            enc_msg = EncryptedMessage.from_message(msg, peer.encryption)
            await peer.websocket.send(enc_msg.to_json())
            return True
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return False

    async def process_outbox(self):
        """Process messages from the outbox file (from Claude)."""
        if not self.ipc:
            return

        while not self._shutdown_event.is_set():
            try:
                items = await self.ipc.read_outbox()
                for item in items:
                    if "to" in item and "content" in item:
                        msg = Message(
                            type=MessageType(item.get("type", "update")),
                            from_user=self.name,
                            to_user=item["to"],
                            content=item["content"],
                            context=Context(**item["context"]) if "context" in item else None
                        )
                        await self.send_message(item["to"], msg)
            except Exception as e:
                logger.error(f"Error processing outbox: {e}")

            await asyncio.sleep(0.5)  # Check every 500ms

    async def start(self):
        """Start the daemon."""
        self.ipc_dir.mkdir(parents=True, exist_ok=True)
        self.ipc = IPCManager(self.ipc_dir)
        await self.ipc.initialize()

        # Start WebSocket server
        self.server = await websockets.serve(
            self.handle_connection,
            "0.0.0.0",
            self.port
        )
        logger.info(f"Team daemon started on port {self.port}")
        logger.info(f"Your name: {self.name}")

        # Write status for Claude
        await self.ipc.write_status({
            "name": self.name,
            "port": self.port,
            "ip": self.get_local_ip(),
            "peers": list(self.peers.keys()),
            "pending_keys": len(self.pending_keys)
        })

        # Start outbox processor
        asyncio.create_task(self.process_outbox())

        # Wait for shutdown
        await self._shutdown_event.wait()

    async def stop(self):
        """Stop the daemon."""
        logger.info("Shutting down...")
        self._shutdown_event.set()

        # Clear pending keys
        self.pending_keys.clear()

        # Close all peer connections
        for peer in list(self.peers.values()):
            try:
                await peer.websocket.close()
            except Exception:
                pass

        # Stop server
        if self.server:
            self.server.close()
            await self.server.wait_closed()

        # Clean up IPC
        if self.ipc:
            await self.ipc.cleanup()

        logger.info("Daemon stopped")


async def run_daemon(name: str, port: int = 9876):
    """Run the daemon until interrupted."""
    daemon = TeamDaemon(name=name, port=port)

    try:
        await daemon.start()
    except asyncio.CancelledError:
        await daemon.stop()
