#!/bin/bash
#
# Team Claude Installer
#
# Sets up P2P communication between Claude Code instances.
# Works on macOS and Linux.
# This is NOT auto-start - you manually run the daemon when needed.
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="$SCRIPT_DIR/.claude/team.json"

# Detect OS
OS="$(uname -s)"
case "$OS" in
    Linux*)  PLATFORM="linux";;
    Darwin*) PLATFORM="mac";;
    *)       PLATFORM="unknown";;
esac

echo ""
echo "  Team Claude - P2P Communication Setup"
echo "  ======================================"
echo "  Platform: $PLATFORM"
echo ""

# Check Python
echo "  Checking Python..."
if ! command -v python3 &> /dev/null; then
    echo "  ❌ Python 3 is required but not installed."
    if [ "$PLATFORM" = "mac" ]; then
        echo "     Install with: brew install python3"
    else
        echo "     Install with: sudo apt install python3 python3-pip"
    fi
    exit 1
fi
echo "  ✓ Python 3 found"

# Install Python dependencies
echo ""
echo "  Installing Python dependencies..."
pip3 install websockets aiofiles cryptography --quiet 2>/dev/null || \
    pip install websockets aiofiles cryptography --quiet
echo "  ✓ Dependencies installed"

# Check ngrok
echo ""
echo "  Checking ngrok..."
if command -v ngrok &> /dev/null; then
    echo "  ✓ ngrok found"
    NGROK_INSTALLED=true
else
    echo "  ⚠ ngrok not found"
    NGROK_INSTALLED=false

    echo ""
    echo "  ngrok is needed to share sessions remotely."
    echo "  (Only the person SHARING needs ngrok - not everyone)"
    echo ""
    read -p "  Install ngrok now? (y/N): " install_ngrok

    if [ "$install_ngrok" = "y" ] || [ "$install_ngrok" = "Y" ]; then
        echo ""
        if [ "$PLATFORM" = "mac" ]; then
            if command -v brew &> /dev/null; then
                echo "  Installing via Homebrew..."
                brew install ngrok/ngrok/ngrok
                NGROK_INSTALLED=true
            else
                echo "  Homebrew not found. Install ngrok manually:"
                echo "    brew install ngrok/ngrok/ngrok"
                echo "  Or download from: https://ngrok.com/download"
            fi
        elif [ "$PLATFORM" = "linux" ]; then
            if command -v snap &> /dev/null; then
                echo "  Installing via snap (may need sudo)..."
                sudo snap install ngrok || {
                    echo "  Snap install failed. Try manually:"
                    echo "    sudo snap install ngrok"
                    echo "  Or download from: https://ngrok.com/download"
                }
                NGROK_INSTALLED=true
            elif command -v apt &> /dev/null; then
                echo "  Installing via apt..."
                curl -s https://ngrok-agent.s3.amazonaws.com/ngrok.asc | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
                echo "deb https://ngrok-agent.s3.amazonaws.com buster main" | sudo tee /etc/apt/sources.list.d/ngrok.list
                sudo apt update && sudo apt install ngrok
                NGROK_INSTALLED=true
            else
                echo "  Could not auto-install. Download from:"
                echo "    https://ngrok.com/download"
            fi
        fi
    else
        echo "  Skipping ngrok install."
        echo "  You can install it later from: https://ngrok.com/download"
    fi
fi

# Check ngrok auth
if [ "$NGROK_INSTALLED" = true ]; then
    echo ""
    if ngrok config check &>/dev/null; then
        echo "  ✓ ngrok is configured"
    else
        echo "  ⚠ ngrok needs authentication"
        echo ""
        echo "  1. Sign up (free): https://dashboard.ngrok.com/signup"
        echo "  2. Get your token: https://dashboard.ngrok.com/get-started/your-authtoken"
        echo "  3. Run: ngrok config add-authtoken YOUR_TOKEN"
        echo ""
        read -p "  Press Enter after you've done this (or skip for now): " _
    fi
fi

# Create config
echo ""
if [ -f "$CONFIG_FILE" ]; then
    echo "  Config already exists at $CONFIG_FILE"
    read -p "  Overwrite? (y/N): " overwrite
    if [ "$overwrite" = "y" ] || [ "$overwrite" = "Y" ]; then
        rm "$CONFIG_FILE"
    fi
fi

if [ ! -f "$CONFIG_FILE" ]; then
    echo ""
    echo "  What name should teammates see when you message them?"
    read -p "  Your name: " username

    if [ -z "$username" ]; then
        echo "  Error: Name is required."
        exit 1
    fi

    mkdir -p "$SCRIPT_DIR/.claude"
    cat > "$CONFIG_FILE" << EOF
{
  "name": "$username",
  "port": 9876
}
EOF
    echo "  ✓ Config created"
fi

# Done!
USERNAME=$(cat "$CONFIG_FILE" | grep '"name"' | cut -d'"' -f4)

echo ""
echo "  ======================================"
echo "  ✓ Setup complete!"
echo "  ======================================"
echo ""
echo "  IMPORTANT: Nothing auto-starts. You run it manually."
echo ""
echo "  To start a session:"
echo ""
echo "    Terminal 1 - Start daemon:"
echo "      cd $SCRIPT_DIR"
echo "      python3 -m team.cli start --name $USERNAME"
echo ""
echo "    Terminal 2 - Start ngrok:"
echo "      ngrok http 9876"
echo ""
echo "    Then share with a teammate:"
echo "      python3 -m team.cli share <their-name>"
echo ""
echo "  Your teammate connects with:"
echo "      python3 -m team.cli connect <the-link-you-shared>"
echo ""
