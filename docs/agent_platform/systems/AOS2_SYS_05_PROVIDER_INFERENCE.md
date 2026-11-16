# SYS-05 — Provider Adapters, Inference, Streaming & Tool Schema (AOS-2 integration design)

| Field | Value |
| --- | --- |
| Artifact | AOS2-SYS-05-001 |
| Version / date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN** — no implementation or release permission |
| Evidence | Source and owner-document inspection on local `main@858004fae17732f3b388383c28146c12b36ecdb9`; E2E not rerun |
| Owner | Provider runtime / model adapter / PTC and Structured Output owners |
| Parent | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) · [Cross-system gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) · [ADR-001](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) · [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) |

## 1. AS-IS source evidence

- `se/src/runtimes/provider/runtime.py:ProviderRuntime` handles chat, embeddings, model/file operations, lifecycle and provider failure projection. It is invoked through event/runtime architecture rather than owning Session or Agent Task state.
- `se/src/provider/{openai,gemini,ollama,mock}/` contains concrete adapter families; `se/src/provider/registry.py`, `discovery.py`, `factory.py`, `executor.py`, `policies/` provide selection and retry/transport support.
- `se/src/runtimes/workflow/runtime.py` orchestrates provider/direct and Agent paths. `se/src/provider/asset_projection.py` bridges provider asset references to CAS-owned canonical sources where separately released.
- `docs/provider_tool_contract/PTC_1_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md` describes provider-side tool name/schema lowering; `docs/provider_output/STRUCTURED_OUTPUT_V1_CONTRACT_BA894FD7.md` records a **track-specific** structured-output contract and historic issue/gate evidence.
- Existing Provider retry/fallback, cancellation and streaming implementations are **not** a justification to introduce another agent reasoning loop.

## 2. Boundary / data and decision ownership

| Object / decision | Correct owner | Never do |
| --- | --- | --- |
| Model catalog, credentials, adapter invocation | Provider / infrastructure config | Expose secret key or select unauthorized provider from prompt |
| Provider request/tool schema lowering | PTC + Provider adapter | Replace canonical `capability_id` with provider alias |
| Agent tool choice and iteration | **AgentRuntime** | Let Provider adapter decide autonomous tool execution |
| Session history and transcript | Session/CTX | Write an untracked parallel transcript in Provider |
| Media / attachments | CAS canonical blob/file/bindings | Treat provider-side file handle as universal permanent asset owner |
| Rate/usage evidence | UBQ and Provider billing counters as defined by owners | Treat model's claimed token count as an unverified quota settlement |

A provider response, model argument or tool-call name has **no authority** to mutate owner, grant, Connection ID or allowed Tool list.

## 3. Interfaces and integration sequence

- Input from Agent: selected model/provider per server policy, bounded messages/authorized context, structured tool schemas filtered by Capability; no raw long-lived Auth tokens or private unrelated sessions.
- Output to Agent: normalized stream chunks/final content/tool-call candidates, structured output validation outcome, provider usage/timeout and typed failures.
- `PTC` mapping: request-local reversible canonical `capability_id` ↔ provider-compatible tool alias; collision handling fail-closed. Recover the canonical ID **before** Capability authorization/dispatch.
- Side channels: asset projection maps provider media to existing CAS records where activated; embeddings remain context/search dependencies, not evidence of personal Memory promotion.
- Provider failures must be attributable to provider/model/attempt without a new user-owner scope or a second Task budget.

## 4. TARGET contract (proposed only)

~~~mermaid
sequenceDiagram
  participant A as AgentRuntime
  participant C as Capability Catalog
  participant P as Provider Adapter
  participant K as Provider Policy
  A->>C: request owner-allowed tool schemas
  C-->>A: canonical capability IDs
  A->>K: inference request and budget/deadline
  K->>P: provider- and model-specific schema lowering
  P-->>A: streamed response or tool-call candidate
  A->>C: resolve canonical name + authorize
  Note over A,C: Only AgentRuntime decides subsequent tool dispatch
~~~

Target requirements:
1. **Exactly one model/tool iteration owner** in product Agent path. Provider generates candidates; a parsed tool call is never an executable permission.
2. Canonical IDs and capability schema remain stable across providers; provider aliases scoped to one request/version, invalid/colliding names reject.
3. Streaming events identify prompt/turn/attempt/correlation and progress; final output or error is terminal exactly once at Gateway.
4. Deadline and retry/fallback operate under AE/UBQ budget/replay constraints. Provider timeout does not authorize a duplicate physical tool.
5. Asset and structured output parsing remain delegated to released Provider/CAS contracts. No direct memory promotion or storage migration here.

## 5. Security, failures, rollback and compatibility

- Invalid provider credentials/network timeout/unsupported model/tool schema: typed failure; no silent loop moved to client.
- Streaming disconnect after partial model response: do not project partial content as final committed assistant message without Session writer rules.
- Provider retry/circuit breaker: enforce global budget and log attempt; no unbounded fallback storm, no surprise new tool dispatch.
- Structured output invalid: respect provider-neutral validation contract and task-specific policy, not self-declared success.
- Tool schema alias collision or malicious name: reject before Capability lookup; provider output cannot select an unauthorized Agent.
- Rollback by provider adapter config/version and compatible schema mapping; do not rewrite AE records, memory scopes or CAS ownership.

## 6. Verification / negative oracles

| ID | Target oracle |
| --- | --- |
| PR-01 | OpenAI/Gemini/Ollama/mock schema lowering preserves logical IDs and fails on collision |
| PR-02 | Provider outputs unauthorized/unknown Tool candidate -> Agent/Capability denies before Tool |
| PR-03 | Stream chunks, completion, error and timeout result in one correct Gateway terminal state |
| PR-04 | Rate limit, fallback, circuit breaker and cancellation honor AE+UBQ/Provider budgets |
| PR-05 | Provider failure after partial text does not create falsely committed Session/Task state |
| PR-06 | Provider media/file handle resolves through CAS authorized projection, no cross-owner leak |
| PR-07 | Structured output schema wrong type/extra claims leads defined typed validation outcome |
| PR-08 | Non-Agent DIRECT compatibility has no silent second tool-planning path in target product Agent mode |

Use mocks for cost/network-free unit lanes; external provider E2E requires separate authorization/billing controls and explicit owner approval.

## 7. Dependencies, open decisions and release gate

- **No Provider redesign** is authorized: reference PTC and structured output owners and current ProviderRuntime, add only AOS-2 integration adapters when independently approved.
- **Dependency:** AgentRuntime single loop, Capability logical ID registry, UBQ user consumption, Session transcript writer, CAS binding.
- **Proof:** exact-head Provider parity/stream-negative tests, tool schema contracts, timeout/cost envelope and rollback. No live paid-model calls for documentation tests.

## 8. Source and existing-owner contracts

- Code: `se/src/runtimes/provider/runtime.py`; `se/src/provider/registry.py`; `factory.py`; `executor.py`; `policies/`; `asset_projection.py`; `openai/`; `gemini/`; `ollama/`.
- Docs: [PTC-1](../../provider_tool_contract/PTC_1_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md), [Structured Output V1](../../provider_output/STRUCTURED_OUTPUT_V1_CONTRACT_BA894FD7.md), [AOS-2 source authority](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md).

**Delivery status:** design draft only. A positive document review never equals source implementation, verified runtime behavior, operator approval or production release.
