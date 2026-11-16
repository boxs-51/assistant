# SYS-07 — Skills, Manifest Loading & Capability Publication

| Field | Value |
| --- | --- |
| ID | AOS2-SYS-07 / v0.1 / 2026-10-29 |
| Status | PROPOSED / NOT FROZEN; document design only |
| Owner | Skill V2, publication authority, Capability/DCS owners |
| Source HEAD | 858004fae17732f3b388383c28146c12b36ecdb9 |
| Upstream | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) and [Cross-System Gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) |

## 1. Existing evidence

The existing LocalSupportLoader (se/src/runtimes/capability/local_support_loader.py) discovers manifests, lazy-loads Skills/Agents and lists Agent summaries. CapabilityRuntime (se/src/runtimes/capability/runtime.py) supports publication, caller namespace reservation and revocation; capability_router.py exposes registration/listing. The client UIBridge exposes Skill activation/deactivation. These are **existing mechanisms**, not permission for Skills to create autonomous Agent Loops.

The [Skill V2 contract](../../skill_v2/SKILL_CONTRACT_V2.md) defines semantics and denies implied production/merge authority. [PTC-1](../../provider_tool_contract/PTC_1_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md) controls provider-visible aliases.

## 2. Owner and state model

| Object | Canonical owner | AOS-2 restriction |
| --- | --- | --- |
| Manifest, instruction and version | Skill/publisher track | Untrusted instructions cannot be security policy |
| Publication identity/namespace | Existing publication authority | Derived from authenticated publisher, not model text |
| CapabilityDefinition/registry and Tool implementation | Capability/DCS | Publication does not grant execution |
| Product AgentDefinition | Agent owner / ADR-001 | One approved server Agent default, Skills are additions |
| Client Skill preference | Client UI | Activation does not become privilege |
| Provider-facing tool alias | PTC/Provider | Request-local, never replaces canonical logical ID |

**Target lifecycle (conceptual):** draft → validate manifest/publisher/namespace → publish eligible definition → selection under owner/visibility → revoke or retire. Do not infer these exact states exist in a current schema.

## 3. Proposed integration contract

1. Accept only versioned, integrity-checked and publisher-authorized manifests; reject path traversal, name collision and reserved namespace theft.
2. Server AgentRuntime may select **permitted** Skill instructions and canonical Capability IDs, but Skill selection cannot introduce another ReAct loop, change Auth principal, or grant memory/asset/sandbox access.
3. Resolve the selected Tool against current capability visibility and authorization at dispatch; any model-provided tool alias is mapped to canonical ID under the owner PTC schema.
4. Revocation stops **new selection/authorization** without invalidating already committed Task history. Any fresh physical effect obeys proposed CR-02 admission ordering in [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md).
5. Keep legacy Skill loading and existing external registration APIs until compatibility inventory and owner approval; prefer adapter-level rollback over destructive manifest cleanup.

## 4. Failure and security contract

Malformed manifest, missing publisher binding, invalid alias, namespace collision, revoked Skill and unsupported version produce typed failures with **no Tool dispatch**. Prompt injection or a Skill trying to alter user_id, owner scope or Tool authorization must be treated as untrusted content. Lazy-load failure must not silently fall back to arbitrary client file paths.

## 5. Verification matrix

| ID | Acceptance |
| --- | --- |
| SK-01 | Manifest schema/namespace/publisher negative cases fail before publication |
| SK-02 | Lazy loading is repeatable, idempotent and rejects incompatible versions |
| SK-03 | Selecting multiple Skills never creates a second autonomous Agent loop |
| SK-04 | Hidden or unauthorized referenced Tool produces zero physical effects |
| SK-05 | UI Skill activation/deactivation never changes effective permissions |
| SK-06 | PTC aliases round-trip canonical IDs; collision fails closed |
| SK-07 | Revoked publication is unavailable for new calls; historical Task result stable |
| SK-08 | No implicit CTX Memory, CAS, sandbox, MCP or provider billing authorization |

Test anchors: cl/tests/test_skill_lazy_loading.py, se/tests/architecture/test_builtin_agent_support.py, test_capability_visibility.py (not executed during this document task).

## 6. Dependencies and exit gate

Depends on server Agent default authorization, Skill V2 owner, Capability registry/publication, PTC provider schema and client migration. **Owner review, exact HEAD, negative tests and compatibility inventory are mandatory before freeze**. No new Skill engine, schema migration, private Memory scope, or removal of old client Skill APIs is approved.
