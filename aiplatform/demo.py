"""python -m aiplatform.demo : one question answered end to end through every layer.

With MODEL_PROVIDER unset a scripted model drives the agent (no key, no network). Set MODEL_PROVIDER (anthropic, openai or
bedrock plus the usual variables) to let a real model decide which tools to call.
"""
import json
import os
import sys

from .stack import start

QUESTION = "What is our refund window, and which function calculates the invoice total?"


def scripted_model():
    from harness.model import ScriptedModel

    def answer(messages):
        got = [b["toolResult"]["content"][0]["text"] for m in messages for b in m["content"] if "toolResult" in b]
        return {"text": "Refunds: " + ("14 days with a receipt" if "14 days" in got[0] else "see the handbook")
                        + ". Invoice totals are computed by calculate_invoice_total in billing.py."}
    return ScriptedModel([
        {"tool_calls": [{"name": "knowledge__docs_search", "input": {"question": "refund policy window"}},
                        {"name": "knowledge__code_search", "input": {"question": "where is the invoice total calculated"}}]},
        answer])


def main():
    stack = start()
    try:
        from harness.guard import Approvals
        from harness.loop import Agent
        from harness.mcp_client import McpClient
        from harness.model import ConverseModel
        from harness.tools import ToolRegistry
        provider = os.environ.get("MODEL_PROVIDER", "").lower()
        if provider in ("anthropic", "openai", "bedrock"):
            from harness.model_gateway import create_client
            model = ConverseModel(create_client(provider), os.environ.get("BEDROCK_MODEL_ID", ""))
        else:
            model = scripted_model()
        tools = McpClient(stack.url, stack.api_key).tools()
        print("tools the agent can see:", [t.name for t in tools])
        result = Agent(model, ToolRegistry(tools), approvals=Approvals()).run(QUESTION)
        print(f"\nQ: {QUESTION}\nA: {result.final}\n\n[stop={result.stop_reason} steps={result.steps} tool_calls={result.tool_calls}]")
        print("\ngateway audit trail:")
        for line in open(stack.audit_path):
            e = json.loads(line)
            if e.get("event") == "tools_call":
                print(f"  {e['client']} {e['tool']} -> {e['outcome']} ({e['duration_ms']} ms)")
    finally:
        stack.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
