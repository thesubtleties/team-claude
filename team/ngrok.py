"""
Team Claude - ngrok Integration

Auto-detect ngrok tunnels and generate share links.
"""
from __future__ import annotations

import json
import urllib.request
import urllib.error
from typing import Optional


NGROK_API = "http://127.0.0.1:4040/api/tunnels"


def get_ngrok_url() -> Optional[str]:
    """
    Get the public ngrok URL if ngrok is running.

    Returns the HTTPS URL like 'https://abc123.ngrok.io' or None.
    """
    try:
        with urllib.request.urlopen(NGROK_API, timeout=2) as resp:
            data = json.loads(resp.read().decode())

            # Find the HTTPS tunnel
            for tunnel in data.get("tunnels", []):
                public_url = tunnel.get("public_url", "")
                if public_url.startswith("https://"):
                    return public_url

            # Fall back to any tunnel
            for tunnel in data.get("tunnels", []):
                public_url = tunnel.get("public_url", "")
                if public_url:
                    # Convert http to https if needed
                    if public_url.startswith("http://"):
                        return public_url.replace("http://", "https://")
                    return public_url

    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        pass

    return None


def is_ngrok_running() -> bool:
    """Check if ngrok is running."""
    return get_ngrok_url() is not None


def parse_ngrok_url(url: str) -> tuple[str, int]:
    """
    Parse ngrok URL into host and port.

    'https://abc123.ngrok.io' -> ('abc123.ngrok.io', 443)
    'tcp://0.tcp.ngrok.io:12345' -> ('0.tcp.ngrok.io', 12345)
    """
    if url.startswith("https://"):
        host = url[8:].rstrip("/")
        return host, 443
    elif url.startswith("http://"):
        host = url[7:].rstrip("/")
        return host, 80
    elif url.startswith("tcp://"):
        rest = url[6:]
        if ":" in rest:
            host, port = rest.rsplit(":", 1)
            return host, int(port)

    raise ValueError(f"Cannot parse ngrok URL: {url}")


def build_share_link(ngrok_url: str, key: str) -> str:
    """
    Build a share link from ngrok URL and session key.

    Returns: teams://abc123.ngrok.io:443/x7k9mQ2p
    """
    host, port = parse_ngrok_url(ngrok_url)
    return f"teams://{host}:{port}/{key}"
