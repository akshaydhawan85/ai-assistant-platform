# Architecture

## Components

| Layer | Repo | Responsibility |
|---|---|---|
| Agent | [agent-harness](https://github.com/akshaydhawan85/agent-harness) | The model/tool loop: budgets, approvals, loop detection, injection flagging, redaction, trace, evals |
| Gateway | [mcp-gateway](https://github.com/akshaydhawan85/mcp-gateway) | The single door to tools: API-key auth, per-client allow/deny, tool pinning, schema validation, rate limits, output redaction, audit |
| Knowledge: code | [repo-ai-assistant](https://github.com/akshaydhawan85/repo-ai-assistant) | Cited search over source code with secret redaction and path safety |
| Knowledge: documents | [multimodal-rag](https://github.com/akshaydhawan85/multimodal-rag) | Cited hybrid search over text, tables and images |
| Glue | this repo | `servers/knowledge_server.py` (an MCP server over the two knowledge components) and `aiplatform/stack.py` (wiring) |

```mermaid
flowchart LR
    U[User task] --> H
    subgraph Agent process
      H[Agent harness<br/>budgets · approvals · loop guard<br/>injection flag · redaction · trace] --> M[(LLM provider<br/>Anthropic / OpenAI / Bedrock)]
    end
    H -- "MCP over HTTP<br/>Bearer API key" --> G
    subgraph Gateway
      G[MCP gateway<br/>auth · allow/deny · pinning<br/>schema check · rate limit · audit]
    end
    G -- stdio, minimal env --> K
    subgraph Knowledge server
      K[knowledge_server.py<br/>read-only tools] --> C[repo-ai-assistant<br/>code search]
      K --> D[multimodal-rag<br/>docs · tables · images]
    end
    C --> SRC[(source code)]
    D --> DOCS[(documents)]
```

## One request, step by step

1. The harness sends the task to the model with the tool list it got from the gateway (`knowledge__docs_search`, `knowledge__code_search`).
2. The model asks for a tool. The harness validates the arguments against the tool's schema, checks the risk level and repeat count, then calls the gateway.
3. The gateway authenticates the key, applies the client's allow/deny list, checks the tool definition still matches its pin, validates arguments again, applies the rate limit, forwards over stdio with a deadline, redacts and caps the output, and writes an audit line.
4. The knowledge server answers from indexes that were redacted at build time (secret files never indexed).
5. The harness redacts again, flags instruction-like text in the result, and feeds it to the model as data.
6. The loop ends on an answer or on a budget, with a `stop_reason` and a trace.

## Threats and where each is handled

| Threat | First line | Second line |
|---|---|---|
| Prompt injection inside a document or code comment | Harness flags and warns; system prompt says tool output is data | Agent only has read tools; anything riskier needs approval |
| Tool definition changes after approval (tool poisoning, "rug pull") | Gateway pins definitions and hides changed tools | Harness validates against the schema it was given |
| Secret leakage | Indexes skip secret files and redact patterns before storing | Gateway and harness redact outputs again; audit log masks arguments |
| Over-broad access | Gateway per-client allow/deny; denied tools look non-existent | Knowledge server is read-only and confined to configured folders |
| Runaway agent or abuse | Harness step/tool/time/token budgets and loop detection | Gateway rate limit and per-call timeout |
| Malformed or malicious arguments | Harness schema check | Gateway schema check; the knowledge server turns any remaining bad input into a safe error result |
| Stolen API key | Per-client keys, stored hashed, rate-limited, revocable by editing config | Audit trail identifies the client |

Redaction and flagging are pattern-based. They reduce risk; they are not a substitute for least-privilege credentials.

## Design decisions

- **Everything speaks MCP between layers.** The agent never links to knowledge code; swapping the knowledge server for any other MCP server changes nothing else.
- **Defence in depth with duplicated checks.** Each layer is useful alone, so each re-checks what it can. The cost is a little repeated work.
- **Standard library only.** Every component runs from a fresh clone with `python3`; only the model provider needs a key.
- **Scripted model for CI.** Behavioural guarantees (refusals, budgets, redaction) are tested deterministically. Model quality is measured separately with the harness evals.

## What this does not include

TLS (put a proxy in front), OAuth, multi-tenant isolation, streaming, a vector database or learned embeddings, and any live-model test in CI.
