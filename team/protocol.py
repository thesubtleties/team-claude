"""
Team Claude - Message Protocol

Defines message types and serialization for P2P communication.
All messages are encrypted end-to-end using keys derived from the session key.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Optional

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class MessageType(str, Enum):
    UPDATE = "update"
    QUESTION = "question"
    RESPONSE = "response"
    STATUS = "status"
    CONTEXT = "context"
    CONNECT = "connect"
    DISCONNECT = "disconnect"
    ACK = "ack"


@dataclass
class Context:
    """Shared context attached to messages."""
    diff: Optional[str] = None
    files: list[str] = field(default_factory=list)
    summary: Optional[str] = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v}


@dataclass
class Message:
    """A message between Claude instances."""
    type: MessageType
    from_user: str
    to_user: str
    content: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    context: Optional[Context] = None
    reply_to: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_json(self) -> str:
        data = {
            "id": self.id,
            "type": self.type.value,
            "from": self.from_user,
            "to": self.to_user,
            "content": self.content,
            "timestamp": self.timestamp,
        }
        if self.context:
            data["context"] = self.context.to_dict()
        if self.reply_to:
            data["reply_to"] = self.reply_to
        return json.dumps(data)

    @classmethod
    def from_json(cls, data: str) -> Message:
        obj = json.loads(data)
        context = None
        if "context" in obj:
            context = Context(**obj["context"])
        return cls(
            id=obj["id"],
            type=MessageType(obj["type"]),
            from_user=obj["from"],
            to_user=obj["to"],
            content=obj["content"],
            context=context,
            reply_to=obj.get("reply_to"),
            timestamp=obj["timestamp"],
        )


def generate_key(length: int = 8) -> str:
    """Generate a cryptographically secure one-time key."""
    return secrets.token_urlsafe(length)


def parse_connection_string(conn_str: str) -> tuple[str, str, int, str, bool]:
    """
    Parse a connection string like:
    - team://192.168.1.50:9876/x7k9mQ2p (plain, local only)
    - teams://192.168.1.50:9876/x7k9mQ2p (TLS + encrypted)
    - teams+ssh://user@host:9876/x7k9mQ2p (SSH tunnel + encrypted)

    Returns: (scheme, host, port, key, secure)
    """
    secure = True  # Default to secure

    if conn_str.startswith("teams+ssh://"):
        scheme = "ssh"
        rest = conn_str[12:]
        secure = True
    elif conn_str.startswith("team+ssh://"):
        scheme = "ssh"
        rest = conn_str[11:]
        secure = False
    elif conn_str.startswith("teams://"):
        scheme = "direct"
        rest = conn_str[8:]
        secure = True
    elif conn_str.startswith("team://"):
        scheme = "direct"
        rest = conn_str[7:]
        secure = False
    else:
        raise ValueError(f"Invalid connection string: {conn_str}")

    # Split host:port/key
    if "/" not in rest:
        raise ValueError(f"Missing key in connection string: {conn_str}")

    host_port, key = rest.rsplit("/", 1)

    if ":" not in host_port:
        raise ValueError(f"Missing port in connection string: {conn_str}")

    host, port_str = host_port.rsplit(":", 1)
    port = int(port_str)

    return scheme, host, port, key, secure


def build_connection_string(host: str, port: int, key: str, ssh_user: str = None, secure: bool = True) -> str:
    """Build a connection string from components."""
    if ssh_user:
        return f"teams+ssh://{ssh_user}@{host}:{port}/{key}"
    scheme = "teams" if secure else "team"  # teams = TLS, team = plain
    return f"{scheme}://{host}:{port}/{key}"


class MessageEncryption:
    """
    End-to-end encryption for messages using the session key.

    Even if TLS is compromised or ngrok is malicious, messages are unreadable
    without the one-time session key.
    """

    def __init__(self, session_key: str):
        """
        Initialize encryption with the session key.

        The session key (from the share link) is used to derive a Fernet key.
        """
        # Derive a proper encryption key from the session key
        # Using PBKDF2 with a fixed salt (both parties have the same key)
        salt = b"teamclaude_v1"  # Fixed salt - OK since key is already random
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100_000,
        )
        derived_key = base64.urlsafe_b64encode(kdf.derive(session_key.encode()))
        self.fernet = Fernet(derived_key)

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a message. Returns base64-encoded ciphertext."""
        ciphertext = self.fernet.encrypt(plaintext.encode())
        return base64.urlsafe_b64encode(ciphertext).decode()

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a message. Returns plaintext."""
        raw = base64.urlsafe_b64decode(ciphertext.encode())
        plaintext = self.fernet.decrypt(raw)
        return plaintext.decode()


@dataclass
class EncryptedMessage:
    """
    A message with encrypted content.

    The envelope (id, type, from, to, timestamp) is visible for routing,
    but content and context are encrypted.
    """
    id: str
    type: MessageType
    from_user: str
    to_user: str
    encrypted_payload: str  # Encrypted JSON of {content, context}
    timestamp: str

    def to_json(self) -> str:
        return json.dumps({
            "id": self.id,
            "type": self.type.value,
            "from": self.from_user,
            "to": self.to_user,
            "encrypted": self.encrypted_payload,
            "timestamp": self.timestamp,
        })

    @classmethod
    def from_json(cls, data: str) -> "EncryptedMessage":
        obj = json.loads(data)
        return cls(
            id=obj["id"],
            type=MessageType(obj["type"]),
            from_user=obj["from"],
            to_user=obj["to"],
            encrypted_payload=obj["encrypted"],
            timestamp=obj["timestamp"],
        )

    @classmethod
    def from_message(cls, msg: Message, encryption: MessageEncryption) -> "EncryptedMessage":
        """Create an encrypted message from a plaintext message."""
        payload = {
            "content": msg.content,
            "context": msg.context.to_dict() if msg.context else None,
            "reply_to": msg.reply_to,
        }
        encrypted = encryption.encrypt(json.dumps(payload))
        return cls(
            id=msg.id,
            type=msg.type,
            from_user=msg.from_user,
            to_user=msg.to_user,
            encrypted_payload=encrypted,
            timestamp=msg.timestamp,
        )

    def to_message(self, encryption: MessageEncryption) -> Message:
        """Decrypt and return the original message."""
        payload = json.loads(encryption.decrypt(self.encrypted_payload))
        context = None
        if payload.get("context"):
            context = Context(**payload["context"])
        return Message(
            id=self.id,
            type=self.type,
            from_user=self.from_user,
            to_user=self.to_user,
            content=payload["content"],
            context=context,
            reply_to=payload.get("reply_to"),
            timestamp=self.timestamp,
        )
