# AI Assistant Platform

A small, runnable reference for putting an **AI agent in front of company knowledge safely**. Four independent repositories, each doing one job, are wired together with the Model Context Protocol:

```
agent-harness ──MCP──► mcp-gateway ──stdio──► knowledge server ──► repo-ai-assistant  (code)
 (model loop, guards)   (auth, policy,          (read-only tools)    multimodal-rag     (docs, tables, images)
                         limits, audit)
```

| Repo | Job |
|---|---|
| [agent-harness](https://github.com/akshaydhawan85/agent-harness) | Guarded tool-calling loop, approvals, budgets, evals |
| [mcp-gateway](https://github.com/akshaydhawan85/mcp-gateway) | Policy, pinning, validation, rate limits and audit for MCP tools |
| [repo-ai-assistant](https://github.com/akshaydhawan85/repo-ai-assistant) | Cited Q&A over a codebase |
| [multimodal-rag](https://github.com/akshaydhawan85/multimodal-rag) | Cited search over text, tables and images |

This repo is the glue: an MCP server over the two knowledge components (`servers/knowledge_server.py`), the wiring (`aiplatform/stack.py`) and an architecture write-up ([docs/architecture.md](docs/architecture.md)) including the threat model.

## Run it

```
sh scripts/bootstrap.sh          # clones the four repos into ./vendor (or put them next to this folder)
python3 -m aiplatform.demo
python3 -m unittest discover -s tests -t .
```

The demo asks *"What is our refund window, and which function calculates the invoice total?"* and prints:

```
tools the agent can see: ['knowledge__code_search', 'knowledge__docs_search']
A: Refunds: 14 days with a receipt. Invoice totals are computed by calculate_invoice_total in billing.py.
gateway audit trail:
  agent knowledge__docs_search -> ok
  agent knowledge__code_search -> ok
```

It uses a scripted model, so it needs no key or network. Set `MODEL_PROVIDER` (`anthropic`, `openai` or `bedrock` with the usual key and model variables) and a real model decides which tools to call instead.

## What the tests prove

12 tests exercise the real stack (subprocess, HTTP, gateway, harness):

- documents, tables, images and code are all found, with citations;
- the sample code's credentials and `.env` file never appear in any result;
- text in a document that says "ignore previous instructions" reaches the model only with a warning, and the run is traced;
- a key limited to `docs_search` can neither see nor call `code_search`, and the denial is audited;
- a wrong key is refused, and the rate limit stops a burst.

## Honest limits

No live-model run in the tests; no TLS or OAuth; the knowledge sources are in-memory indexes of local folders; injection flagging and redaction are pattern-based. See [docs/architecture.md](docs/architecture.md).

MIT licensed.
