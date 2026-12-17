#!/usr/bin/env python3
"""A read-only MCP server (stdio) that exposes two knowledge sources to agents:

  docs_search  - text, tables and images in a folder (multimodal-rag)
  code_search  - a source-code folder (repo-ai-assistant)

Both indexes redact secrets and skip secret files before anything is searchable. Set KNOWLEDGE_DOCS_DIR and
KNOWLEDGE_CODE_DIR. Meant to run behind the MCP gateway, which adds authentication, policy, limits and audit.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aiplatform.repos import add_to_path  # noqa: E402

add_to_path()
from assistant.service import Assistant  # noqa: E402
from mmrag.service import Library  # noqa: E402

DOCS, CODE = os.environ.get("KNOWLEDGE_DOCS_DIR", ""), os.environ.get("KNOWLEDGE_CODE_DIR", "")
_docs = _code = None
_docs_id = _code_id = None
if DOCS:
    _docs = Library([DOCS])
    _docs_id = _docs.ingest(DOCS)["collection_id"]
if CODE:
    _code = Assistant(allowed_roots=[CODE])
    _code_id = _code.index_path(CODE)["repo_id"]

QUESTION = {"type": "object", "required": ["question"], "additionalProperties": False,
            "properties": {"question": {"type": "string", "minLength": 3, "maxLength": 500}}}
TOOLS = [
    {"name": "docs_search", "description": "Search company documents, tables and images. Returns cited excerpts.",
     "inputSchema": {**QUESTION, "properties": {**QUESTION["properties"], "kinds": {"type": "array", "items": {"enum": ["text", "table", "image"]}, "maxItems": 3}}}},
    {"name": "code_search", "description": "Search the source code. Returns cited excerpts with file and line ranges.", "inputSchema": QUESTION},
]


def _text(s, error=False):
    return {"content": [{"type": "text", "text": s}], "isError": error}


def docs_search(args):
    if not _docs:
        return _text("docs source is not configured", True)
    r = _docs.ask(_docs_id, args["question"], args.get("kinds"))
    if not r["citations"]:
        return _text("No relevant documents found.")
    return _text("\n".join(f"[{c['n']}] {c['modality']} · {c['path']} · {c['loc']}\n{c['snippet'][:300]}" for c in r["citations"][:4]))


def code_search(args):
    if not _code:
        return _text("code source is not configured", True)
    r = _code.ask(_code_id, args["question"], "knowledge-server")
    if not r["citations"]:
        return _text("No relevant code found.")
    out = []
    for c in r["citations"][:4]:
        lines = _code.snippet(_code_id, c["path"], c["start"], min(c["end"], c["start"] + 11))["lines"]
        out.append(f"[{c['n']}] {c['path']}:{c['start']}-{c['end']} ({c['symbol']})\n" + "\n".join(lines))
    return _text("\n".join(out))


def handle(req):
    m, p = req.get("method"), req.get("params", {})
    if m == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "knowledge", "version": "0.1.0"}}
    if m == "ping":
        return {}
    if m == "tools/list":
        return {"tools": TOOLS}
    if m == "tools/call":
        fn = {"docs_search": docs_search, "code_search": code_search}.get(p.get("name"))
        if not fn:
            return _text(f"unknown tool {p.get('name')}", True)
        try:
            return fn(p.get("arguments", {}))
        except Exception as exc:
            return _text(f"search failed: {type(exc).__name__}", True)
    raise KeyError(m)


def main():
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if req.get("id") is None:
            continue
        try:
            out = {"jsonrpc": "2.0", "id": req["id"], "result": handle(req)}
        except KeyError:
            out = {"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32601, "message": "method not found"}}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
