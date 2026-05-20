#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

# Resolve the absolute directory of this script
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo -e "\033[1;36mInitializing YouTube SABR Clip Extractor Environment...\033[0m"

# 1. Check and Rebuild Virtual Environment if broken/relocated
if [ -d ".venv" ]; then
    # Test if python, pip, and yt-dlp impersonation targets are operational
    if ! .venv/bin/python -c "import sys" &>/dev/null || ! .venv/bin/pip --version &>/dev/null || ! .venv/bin/yt-dlp --list-impersonate-targets 2>/dev/null | grep -q "Chrome-"; then
        echo -e "\033[1;31mDetected broken, relocated, or incompatible virtual environment. Rebuilding...\033[0m"
        rm -rf .venv
    fi
fi

if [ ! -d ".venv" ]; then
    echo -e "\033[1;33mCreating new Python virtual environment (.venv)...\033[0m"
    python3 -m venv .venv
fi

# 2. Check and Sync Dependencies
echo -e "\033[1;32mVerifying/updating dependencies...\033[0m"
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

# 3. Prepend Homebrew bin to PATH just in case
export PATH="/opt/homebrew/bin:$PATH"

# 4. Launch the application
echo -e "\033[1;32mLaunching application...\033[0m\n"
exec .venv/bin/python main.py "$@"
