#!/bin/sh
# Fetch the four component repositories into ./vendor (shallow clones). Run once from the repo root: sh scripts/bootstrap.sh
set -e
mkdir -p vendor
for repo in repo-ai-assistant multimodal-rag mcp-gateway agent-harness; do
  if [ -d "vendor/$repo/.git" ]; then
    echo "updating $repo"; git -C "vendor/$repo" pull --ff-only --quiet
  else
    echo "cloning $repo"; git clone --depth 1 --quiet "https://github.com/akshaydhawan85/$repo.git" "vendor/$repo"
  fi
done
echo "done: now run  python3 -m aiplatform.demo"
