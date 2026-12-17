"""Locate the four component repositories and put them on sys.path.

Search order: $PLATFORM_REPOS_DIR, ./vendor (filled by scripts/bootstrap.sh), then the folder next to this one.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENTS = {"repo-ai-assistant": "assistant", "multimodal-rag": "mmrag", "mcp-gateway": "mcpgw", "agent-harness": "harness"}


def _bases():
    env = os.environ.get("PLATFORM_REPOS_DIR")
    return ([env] if env else []) + [os.path.join(ROOT, "vendor"), os.path.dirname(ROOT)]


def locate() -> dict:
    found, missing = {}, []
    for repo, package in COMPONENTS.items():
        for base in _bases():
            candidate = os.path.join(base, repo)
            if os.path.isdir(os.path.join(candidate, package)):
                found[repo] = candidate
                break
        else:
            missing.append(repo)
    if missing:
        raise RuntimeError("missing component repos: " + ", ".join(missing) + ". Run scripts/bootstrap.sh or set PLATFORM_REPOS_DIR.")
    return found


def add_to_path() -> dict:
    found = locate()
    for path in found.values():
        if path not in sys.path:
            sys.path.insert(0, path)
    return found
