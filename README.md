# AI Assistant Platform

[![ci](https://github.com/akshaydhawan85/ai-assistant-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/akshaydhawan85/ai-assistant-platform/actions/workflows/ci.yml)

**A small, runnable reference for putting an AI agent in front of company knowledge safely.**

Four independent repositories, each doing one job, wired together with the [Model Context Protocol](https://modelcontextprotocol.io) (MCP):

```mermaid
flowchart LR
    U["User question"] --> H
    subgraph AG["Agent process"]
      H["agent-harness<br/>model loop, budgets, approvals,<br/>loop guard, injection flag, trace"] --> M[("LLM provider<br/>Anthropic, OpenAI, Bedrock<br/>or a scripted model")]
    end
    H -->|"MCP over HTTP<br/>Bearer API key"| G
    subgraph GWY["Gateway process"]
      G["mcp-gateway<br/>auth, allow/deny, pinning,<br/>schema check, rate limit, audit"]
    end
    G -->|"stdio, minimal environment"| K
    subgraph KS["Knowledge server, read-only"]
      K["servers/knowledge_server.py"] --> C["repo-ai-assistant<br/>code search"]
      K --> D["multimodal-rag<br/>docs, tables, images"]
    end
    C --> SRC[("Source code")]
    D --> DOCS[("Documents")]
```

| Repo | Job |
|---|---|
| [agent-harness](https://github.com/akshaydhawan85/agent-harness) | The guarded tool-calling loop: budgets, approvals, loop detection, evals |
| [mcp-gateway](https://github.com/akshaydhawan85/mcp-gateway) | The single door to tools: auth, per-client policy, tool pinning, validation, rate limits, audit |
| [repo-ai-assistant](https://github.com/akshaydhawan85/repo-ai-assistant) | Cited question answering over a codebase |
| [multimodal-rag](https://github.com/akshaydhawan85/multimodal-rag) | Cited hybrid search over text, tables and images |

**This repo is the glue:** an MCP server over the two knowledge components ([`servers/knowledge_server.py`](servers/knowledge_server.py)), the wiring that starts a gateway in front of it ([`aiplatform/stack.py`](aiplatform/stack.py)), an end-to-end demo, integration tests, and the architecture and threat model ([`docs/architecture.md`](docs/architecture.md)).

---

## Table of contents

1. [Why this exists](#why-this-exists)
2. [Run it](#run-it)
3. [What happens to one question](#what-happens-to-one-question)
4. [The knowledge server](#the-knowledge-server)
5. [Defence in depth](#defence-in-depth)
6. [What the tests prove](#what-the-tests-prove)
7. [Using a real model](#using-a-real-model)
8. [Adapting it](#adapting-it)
9. [Project layout](#project-layout)
10. [Troubleshooting](#troubleshooting)
11. [Honest limits](#honest-limits)

---

## Why this exists

Connecting an AI agent to internal knowledge raises the same questions every time: who is allowed to ask for what, what stops the agent from being tricked by text it reads, where do secrets go, how do we limit and audit usage, and how do we know any of it works? Each concern is easy to say and easy to get wrong when scattered through one application.

This project separates them into layers that each do one thing, speak a standard protocol to each other, and can be tested on their own. It is a worked example of the architecture, not a product.

---

## Run it

Requirements: Python 3.10+ and `git`. Nothing to `pip install`.

```bash
git clone https://github.com/akshaydhawan85/ai-assistant-platform.git
cd ai-assistant-platform
sh scripts/bootstrap.sh              # clones the four component repos into ./vendor
python3 -m aiplatform.demo           # one question, end to end
python3 -m unittest discover -s tests -t .
```

(If the four repos already sit next to each other in one folder, `bootstrap.sh` is not needed. Lookup order: `$PLATFORM_REPOS_DIR`, `./vendor`, the folder beside this one.)

The demo asks *"What is our refund window, and which function calculates the invoice total?"* and prints:

```text
tools the agent can see: ['knowledge__code_search', 'knowledge__docs_search']

Q: What is our refund window, and which function calculates the invoice total?
A: Refunds: 14 days with a receipt. Invoice totals are computed by calculate_invoice_total in billing.py.

[stop=done steps=2 tool_calls=2]

gateway audit trail:
  agent knowledge__docs_search -> ok
  agent knowledge__code_search -> ok
```

By default a **scripted model** plays the agent, so the demo needs no key and no network. It exercises every real layer: HTTP, the gateway, a subprocess MCP server, both search engines and the harness.

---

## What happens to one question

```mermaid
sequenceDiagram
    participant H as Agent harness
    participant G as MCP gateway
    participant K as Knowledge server
    participant D as multimodal-rag
    participant C as repo-ai-assistant
    H->>G: tools/list, Bearer key
    G-->>H: knowledge__docs_search, knowledge__code_search, filtered for this client
    H->>G: tools/call knowledge__docs_search "refund policy window"
    G->>G: auth, allow/deny, pin, schema, rate limit
    G->>K: tools/call docs_search over stdio, deadline
    K->>D: ask with citations
    D-->>K: handbook.md lines 9-14 ...
    K-->>G: cited excerpts, secrets already redacted
    G->>G: redact again, cap size, audit
    G-->>H: result
    H->>H: redact, flag instruction-like text, treat as data
    H->>G: tools/call knowledge__code_search "where is the invoice total calculated"
    G->>K: code_search
    K->>C: ask
    C-->>K: billing.py:9-12 calculate_invoice_total ...
    K-->>G: excerpt
    G-->>H: result
    H->>H: model writes the final answer from the evidence
```

---

## The knowledge server

`servers/knowledge_server.py` is a read-only MCP server over **stdio** (about 100 lines). It starts two indexes at launch and exposes two tools:

| Tool | Backed by | Arguments | Returns |
|---|---|---|---|
| `docs_search` | multimodal-rag | `question` (3 to 500 characters), optional `kinds` from `text`, `table`, `image` | Up to 4 cited excerpts: modality, path, location, snippet |
| `code_search` | repo-ai-assistant | `question` (3 to 500 characters) | Up to 4 cited code excerpts with `path:start-end` and symbol names |

Both indexes **redact secrets and skip secret files** (`.env`, keys) before anything is searchable, so credentials cannot leave through this server whatever the agent asks. The server is configured by `KNOWLEDGE_DOCS_DIR` and `KNOWLEDGE_CODE_DIR`; the sample data lives in `samples/`.

Because it is a standard MCP server, you can replace it with any other (a database, a ticketing system) without touching the gateway or the agent.

---

## Defence in depth

Every layer enforces what it can, so each is useful alone and the layers back each other up.

| Threat | First line | Second line |
|---|---|---|
| Prompt injection hidden in a document or code comment | Harness flags instruction-like text and warns the model; its system prompt says tool output is data | The agent only has read tools; anything riskier needs approval |
| A tool's description is changed after you approved it | Gateway pins definitions and hides changed tools | Harness validates calls against the schema it was given |
| Secret leakage | Indexes skip secret files and redact patterns | Gateway and harness redact again; the audit log masks arguments |
| An agent with too much access | Gateway per-client allow/deny; denied tools look non-existent | Knowledge server is read-only and confined to configured folders |
| Runaway agent or abuse | Harness step, tool, time and token budgets, loop detection | Gateway rate limit and per-call timeout |
| Malformed arguments | Harness schema check | Gateway schema check; the knowledge server turns any remaining bad input into a safe error result |
| Stolen API key | Per-client hashed keys, rate-limited, revocable by editing config | Audit trail identifies the client |

The full threat model and design rationale are in [`docs/architecture.md`](docs/architecture.md). Redaction and flagging are pattern based: they reduce risk but do not replace least-privilege credentials.

---

## What the tests prove

12 integration tests exercise the **real stack** (subprocess, HTTP, gateway, harness):

- documents, tables, images and code are all found, with citations;
- the sample code's credentials and its `.env` file never appear in any result;
- text in a document that says "ignore previous instructions" reaches the model only with a warning, and the run is traced;
- a key limited to `docs_search` can neither **see** nor **call** `code_search`, and the denial appears in the audit log;
- arguments that violate the schema are rejected;
- a wrong key is refused, and the rate limit stops a burst.

```bash
python3 -m unittest discover -s tests -t .
```

Each component repo also has its own test suite (43, 39, 44 and 32 tests).

---

## Using a real model

```bash
export MODEL_PROVIDER=anthropic ANTHROPIC_API_KEY=... ANTHROPIC_MODEL=<model-id>   # or openai / bedrock
python3 -m aiplatform.demo
```

A real model then decides for itself which tools to call. The harness, gateway and indexes behave exactly as before; only the decision-maker changes.

---

## Adapting it

- **Your own documents and code:** `aiplatform.stack.start(docs_dir="...", code_dir="...")`.
- **Different permissions:** pass `allow=("knowledge__docs_search",)` to give a client docs only, and change `rate_per_minute`.
- **A different knowledge source:** write another MCP server, add it under `upstreams` in the gateway config in `stack.py`.
- **Several agents or users:** add more entries under `clients`, each with its own key, allow/deny list and rate.
- **Measure model behaviour:** run the [harness evals](https://github.com/akshaydhawan85/agent-harness#evals) against the same tools with a real model.

---

## Project layout

```text
aiplatform/
  repos.py        finds the four component repos and puts them on sys.path
  stack.py        starts a gateway (ephemeral port, fresh API key) in front of the knowledge server
  demo.py         the end-to-end demo (scripted model, or a real one via MODEL_PROVIDER)
servers/
  knowledge_server.py   read-only MCP server over docs and code search
samples/
  docs/           handbook, a sales table, a chart and a photo with captions, and a document containing an injection attempt
  code/           a small shop codebase with a fake credential and a .env file
scripts/
  bootstrap.sh    clone the four component repos into ./vendor
docs/
  architecture.md components, request flow, threat table, design decisions
tests/            12 integration tests
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `missing component repos: ...` | Run `sh scripts/bootstrap.sh`, or set `PLATFORM_REPOS_DIR` to a folder containing the four repos. |
| The demo hangs at startup | The knowledge server indexes on launch; very large folders take longer. Point `KNOWLEDGE_*_DIR` at smaller folders. |
| `server returned HTTP 401` | The client's API key does not match any `key_sha256` in the gateway config. `stack.start()` creates a fresh key per run. |
| A tool is missing from the list | The client's `allow` list does not include it, or the tool's definition changed and was pinned out. |

---

## Honest limits

- The demo and tests use a scripted model; there is **no live-model run** in CI.
- No TLS, OAuth or multi-tenant isolation (put a proxy in front for TLS).
- The knowledge sources are in-memory indexes of local folders.
- Injection flagging and redaction are pattern based.
- Tested against the bundled sample data, not against production-scale corpora.

MIT licensed.
