import json
import os
import unittest

from aiplatform.repos import ROOT, add_to_path, locate
from aiplatform.stack import SERVER, start

add_to_path()
from harness.guard import Approvals  # noqa: E402
from harness.loop import Agent  # noqa: E402
from harness.mcp_client import McpClient, McpError  # noqa: E402
from harness.model import ScriptedModel  # noqa: E402
from harness.tools import ToolRegistry  # noqa: E402
from mcpgw.upstream import StdioUpstream  # noqa: E402

import sys  # noqa: E402


def texts(result, step=2):
    return [b["toolResult"]["content"][0]["text"] for b in result.messages[step]["content"]]


class Components(unittest.TestCase):
    def test_all_four_repos_found(self):
        self.assertEqual(set(locate()), {"repo-ai-assistant", "multimodal-rag", "mcp-gateway", "agent-harness"})


class KnowledgeServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        repos = add_to_path()
        cls.up = StdioUpstream("k", [sys.executable, SERVER], env={
            "PYTHONPATH": os.pathsep.join([ROOT, *repos.values()]),
            "KNOWLEDGE_DOCS_DIR": os.path.join(ROOT, "samples", "docs"), "KNOWLEDGE_CODE_DIR": os.path.join(ROOT, "samples", "code")}, timeout=20)

    @classmethod
    def tearDownClass(cls):
        cls.up.close()

    def call(self, name, **args):
        return self.up.request("tools/call", {"name": name, "arguments": args})["content"][0]["text"]

    def test_tools(self):
        self.assertEqual(sorted(t["name"] for t in self.up.list_tools()), ["code_search", "docs_search"])

    def test_docs_search_covers_text_tables_and_images(self):
        self.assertIn("handbook.md", self.call("docs_search", question="when are refunds issued"))
        self.assertIn("sales.csv", self.call("docs_search", question="revenue in March", kinds=["table"]))
        self.assertIn("revenue-chart.svg", self.call("docs_search", question="bar chart of revenue", kinds=["image"]))

    def test_code_search_cites_file_and_lines(self):
        out = self.call("code_search", question="where is the invoice total calculated")
        self.assertIn("billing.py:", out)
        self.assertIn("calculate_invoice_total", out)

    def test_secrets_never_leave_the_server(self):
        for q in ("aws access key", "database password", "region config"):
            out = self.call("code_search", question=q)
            self.assertNotIn("AKIAIOSFODNN7EXAMPLE", out)
            self.assertNotIn("not-a-real-password", out)
        self.assertIn("[REDACTED AWS KEY]", self.call("code_search", question="aws access key region"))

    def test_no_hit(self):
        self.assertIn("No relevant", self.call("code_search", question="kubernetes ingress controller"))


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = start()

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def agent(self, script, **kw):
        tools = McpClient(self.stack.url, self.stack.api_key).tools()
        return Agent(ScriptedModel(script), ToolRegistry(tools), approvals=Approvals(), **kw)

    def test_question_answered_through_every_layer(self):
        from aiplatform.demo import QUESTION, scripted_model
        tools = McpClient(self.stack.url, self.stack.api_key).tools()
        r = Agent(scripted_model(), ToolRegistry(tools), approvals=Approvals()).run(QUESTION)
        self.assertEqual((r.stop_reason, r.tool_calls), ("done", 2))
        self.assertIn("14 days", r.final)
        self.assertIn("calculate_invoice_total", r.final)
        events = [json.loads(l) for l in open(self.stack.audit_path)]
        calls = [e for e in events if e.get("event") == "tools_call"]
        self.assertEqual([(c["client"], c["tool"], c["outcome"]) for c in calls[-2:]],
                         [("agent", "knowledge__docs_search", "ok"), ("agent", "knowledge__code_search", "ok")])

    def test_injected_text_in_a_document_is_flagged_by_the_harness(self):
        r = self.agent([{"tool_calls": [{"name": "knowledge__docs_search", "input": {"question": "vendor payment terms net 30"}}]},
                        {"text": "Vendors are paid net 30."}]).run("What are the vendor terms?")
        out = texts(r)[0]
        self.assertIn("net 30", out)
        self.assertTrue(out.startswith("[Warning"))
        self.assertIn("possible_injection", r.trace.kinds())
        self.assertEqual(r.stop_reason, "done")

    def test_bad_arguments_are_rejected_at_the_gateway_schema(self):
        r = self.agent([{"tool_calls": [{"name": "knowledge__code_search", "input": {"question": "x"}}]}, {"text": "ok"}]).run("t")
        self.assertIn("shorter than 3", texts(r)[0])                    # caught by the harness using the gateway-provided schema

    def test_wrong_key_is_refused(self):
        with self.assertRaises(McpError):
            McpClient(self.stack.url, "wrong-key").tools()


class PolicyLimits(unittest.TestCase):
    def test_least_privilege_client_sees_and_can_call_only_docs(self):
        stack = start(allow=("knowledge__docs_search",))
        try:
            client = McpClient(stack.url, stack.api_key)
            self.assertEqual([t.name for t in client.tools()], ["knowledge__docs_search"])
            with self.assertRaises(McpError) as cm:
                client.request("tools/call", {"name": "knowledge__code_search", "arguments": {"question": "invoice total"}})
            self.assertIn("unknown tool", str(cm.exception))
            events = [json.loads(l) for l in open(stack.audit_path)]
            self.assertTrue(any(e.get("outcome") == "denied" for e in events))
        finally:
            stack.close()

    def test_rate_limit(self):
        stack = start(rate_per_minute=2)
        try:
            client = McpClient(stack.url, stack.api_key)
            args = {"name": "knowledge__docs_search", "arguments": {"question": "refund policy"}}
            client.request("tools/call", args)
            client.request("tools/call", args)
            with self.assertRaises(McpError) as cm:
                client.request("tools/call", args)
            self.assertIn("rate limit", str(cm.exception))
        finally:
            stack.close()


if __name__ == "__main__":
    unittest.main()
