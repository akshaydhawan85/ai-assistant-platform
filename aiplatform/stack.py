"""Assemble the platform: knowledge server -> MCP gateway (policy, audit) -> agent harness."""
import os
import sys
import tempfile
import threading

from .repos import ROOT, add_to_path

SERVER = os.path.join(ROOT, "servers", "knowledge_server.py")
SAMPLES = os.path.join(ROOT, "samples")


class Stack:
    def __init__(self, gateway, server, api_key, url, audit_path):
        self.gateway, self.server, self.api_key, self.url, self.audit_path = gateway, server, api_key, url, audit_path

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        for u in self.gateway.upstreams.values():
            u.close()


def start(docs_dir=None, code_dir=None, allow=("knowledge__docs_search", "knowledge__code_search"), rate_per_minute=30, audit_path=None) -> Stack:
    """Start a gateway on an ephemeral local port in front of the knowledge server. Returns a Stack with the URL and API key."""
    repos = add_to_path()
    from mcpgw.config import build_gateway, new_key
    from mcpgw.server import make_server
    docs_dir = os.path.realpath(docs_dir or os.path.join(SAMPLES, "docs"))
    code_dir = os.path.realpath(code_dir or os.path.join(SAMPLES, "code"))
    audit_path = audit_path or os.path.join(tempfile.mkdtemp(prefix="platform-"), "audit.jsonl")
    key, digest = new_key()
    cfg = {
        "upstreams": {"knowledge": {"command": [sys.executable, SERVER], "timeout": 30,
                                    "env": {"PYTHONPATH": os.pathsep.join([ROOT, *repos.values()]),
                                            "KNOWLEDGE_DOCS_DIR": docs_dir, "KNOWLEDGE_CODE_DIR": code_dir}}},
        "clients": {"agent": {"key_sha256": digest, "allow": list(allow), "rate_per_minute": rate_per_minute}},
        "limits": {"call_timeout_seconds": 20, "max_output_bytes": 20000, "redact_output": True},
        "pin_tools": True, "audit_log": audit_path,
    }
    gateway = build_gateway(cfg, ROOT)
    server = make_server(gateway, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return Stack(gateway, server, key, f"http://127.0.0.1:{server.server_address[1]}/mcp", audit_path)
