#!/bin/sh
# Run from this folder (use: sh push.sh). The GitHub repo (empty, public) must already exist.
git remote add origin https://github.com/akshaydhawan85/ai-assistant-platform.git 2>/dev/null || git remote set-url origin https://github.com/akshaydhawan85/ai-assistant-platform.git
git push -u origin main
