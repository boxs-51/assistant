# UAR-02A — GoalService detailed contract candidate

Date: 2026-12-11 (+07). Parent: `09bd5fa9dca4202def9812800a2b07a592d1c839`.
Status: DESIGN CANDIDATE, implementation and acceptance open. Authority: ADR-004 G01–G08 and GA01–GA04. UAR-01 and base UAR-02 remain prerequisites. ENFORCED OFF; release HOLD.

## 1. Existing integration boundaries

| Responsibility | Existing source and constraint |
| --- | --- |
| Trusted conversation ownership | `se/src/infrastructure/storage/models/sql/chat_data/session.py` defines `Session.user_id`, project and organization. `services/personal_memory_read.py:require_owned_session` joins active User. Reuse the ownership semantics through a shared scoped repository operation; the existing Memory read transaction is SQLite-specific. |
| HTTP entry | `se/src/transport/gateway/api/v1/session_router.py` gets authenticated identity and UoW from existing dependencies. A session-scoped Goal API must use those same dependencies. |
| Transaction | `se/src/infrastructure/storage/core/unit_of_work.py` owns the SQL session and transaction. Add repository registration there; service commands own one atomic UoW. |
| Turn evidence | `models/sql/chat_data/turn_receipt.py:ChatTurnReceipt` has composite Session/turn key, owner and durable state. Output receipts and their committed Message links are separate records. |
| Execution evidence | `models/sql/agent/execution.py:AgentExecutionRecord` has session, task, revision and terminal state; no owner column. Resolve trusted ownership and lineage before accepting any execution reference. |
| Invocation evidence | `models/sql/capability/invocation.py:CapabilityInvocationRecord` has owner, session, execution, turn, fingerprint, revision and outcome. Nullable historical attribution must not be guessed. |
| Asset evidence | `models/sql/assets/{file,blob,reference}.py` separates asset owner, blob and reference scope. Use existing asset authorization and verified committed reference/byte integrity, not an arbitrary filesystem path. |
| Context | `runtimes/agent/adapters/context.py:ContextBuilderAdapter.build` handles AUTO/EXPLICIT history, calls the assembler and returns a frozen `AgentContextSnapshot`. Runtime callers at `runtime.py:2370,3142` cover continuation and fresh loops. `main.py:1306` is the existing composition point. |
| Migration and restore | Existing migration `33e_personal_memory_state.py`; verify actual Alembic head before allocating a successor. `personal_bundle.py` includes SQL/CAS restore and revision inspection. |

## 2. Proposed durable representation

Keep Goal identity separate from Task and from mutable prompts. Use additive SQL tables registered with canonical metadata. Naming is provisional until the migration gate.

* `goals`: id, owner_user_id, session_id, title, objective, state, revision, requirements_revision, creator actor kind/id, timestamps. Optional task/execution links are evidence navigation only and require a scoped proof. No implicit execution creation.
* `goal_criteria`: goal_id, stable criterion_id, description, required, state; unique per Goal, tombstones for retired criteria. Store constraints as bounded structured values with stable identifiers and provenance.
* `goal_evidence`: immutable evidence ID, goal/criterion IDs, requirement revision, source kind/key, verified source revision or digest, verifier/actor provenance and recorded time. Keep superseded records. Evidence status is computed from current requirements and source availability.
* `goal_session_selection`: one row per owner/session, selected_goal_id (nullable), selection revision. Explicit selection; no arbitrary choice of active Goal by modification time. A selected Goal must be ACTIVE or VERIFYING. Concurrent selection and state changes use a single transaction.
* `goal_command_receipts`: scoped idempotency key, actor kind/id, operation, canonical command fingerprint, resulting revisions and stable response. Same key + different fingerprint conflicts. Exact replay returns original committed response without another mutation, subject to current authorization.

All identifiers and actor provenance come from trusted server identity and validated references. All mutable commands require expected Goal revision; selection changes also require expected selection revision. Initial create uses an idempotency key and generates stable IDs server-side. Revisions are monotonically increasing, and failed writes leave all rows and receipts unchanged.

## 3. Lifecycle and change authority

| Command | Transition or effect | Authority |
| --- | --- | --- |
| create | DRAFT, revision 0 | Owner or authorized Agent; Agent-created draft is marked as such |
| activate | DRAFT/PAUSED → ACTIVE | Owner or explicitly granted Agent; requirements must be nonempty |
| pause | ACTIVE → PAUSED | Owner or granted Agent; clear selection atomically if selected |
| begin verification | ACTIVE → VERIFYING | Owner or granted Agent |
| verification failure | VERIFYING → ACTIVE | Service based on failed criteria |
| complete | VERIFYING → COMPLETED | Owner or granted Agent only after service validates all required evidence |
| cancel | DRAFT/ACTIVE/PAUSED/VERIFYING → CANCELLED | Owner or explicitly granted Agent within approved scope |
| reopen | COMPLETED/CANCELLED → ACTIVE | Explicit Owner decision, fresh requirements revision; previous evidence remains historical |
| delete | any non-DELETED → DELETED | Owner or expressly granted Agent; soft delete, clear selection |

DELETED is terminal. No Goal command cancels, starts or resumes a Task. Owner-approved objective, required criteria and constraints cannot be weakened, removed or redefined by Agent commands. For initial implementation, only Owner edits those fields after activation; Agent submits a proposal that needs explicit Owner confirmation. Agent may add evidence, request verification and update progress within its granted scope. Reported progress never satisfies a required criterion by itself. Editing requirements increments requirements_revision and invalidates all affected proofs (initial conservative policy: invalidate all proofs on any requirement change). Metadata-only changes increment Goal revision and preserve requirements_revision. State transition and evidence recording use the same CAS discipline.

## 4. Evidence and transaction rules

Completion is a transactional service decision, based on current requirements and current admissible evidence. Evidence is a typed reference, not arbitrary model prose. A source being committed proves existence and provenance, not that its contents satisfy a semantic criterion. Automatic criterion verification is permitted only for a defined machine-checkable predicate with a versioned verifier; otherwise require authenticated Owner attestation bound to criterion and requirements revision. Owner attestation is recorded distinctly from machine verification. A failed or unavailable verifier keeps the criterion unverified.

* TURN: require current scoped durable receipt and committed output; record receipt identity plus output identity/digest. Failed/nonterminal receipts cannot satisfy successful-output predicates.
* INVOCATION: require owner/session match and committed terminal outcome appropriate for the criterion; bind invocation ID, revision and fingerprint. Unknown outcomes and incomplete historical attribution fail verification.
* EXECUTION: verify trusted owner/session lineage using existing execution/turn authority and terminal state; never infer ownership from a caller-supplied execution ID.
* ASSET: verify scoped asset and canonical reference with existing storage authorization; bind current immutable blob hash and asset identity. Recheck availability before completion.
* OWNER_ATTESTATION: authenticated Owner command, specific criterion/revision, recorded attestation. Agent cannot generate this record on behalf of Owner.

For writes, establish a real transaction before proof reads. Use SQLite writer serialization with a fresh transaction and PostgreSQL-compatible scoped locks/CAS; choose concrete implementation by inspecting existing repository patterns and testing both backends. Validate identity, current ownership, expected revisions and evidence in the transaction; apply changes and receipt atomically. SQL failures roll back. No external Provider or Tool calls inside the transaction. For sources requiring out-of-transaction byte inspection, bind immutable evidence and revalidate its database identity during commit. If current authorization, source state or revision cannot be proven, return a typed error and do not mark completion.

Proposed stable errors: GOAL_NOT_FOUND (including foreign scope), GOAL_REVISION_CONFLICT, GOAL_SELECTION_CONFLICT, GOAL_COMMAND_CONFLICT, GOAL_TRANSITION_INVALID, GOAL_CHANGE_REQUIRES_OWNER, GOAL_EVIDENCE_UNVERIFIED, GOAL_EVIDENCE_STALE, GOAL_REQUIREMENTS_INCOMPLETE. Unauthorized Agent capabilities remain governed by the existing capability policy.

## 5. Retention and ownership conflicts discovered in current source

`repositories/chat_data/sessions.py:delete_owned_session` currently deletes Message, Attachment and Session physically after a canonical Asset retention check. `session_router.py:delete_session` publishes the event after commit. `Session.project_id` and `organization_id` use cascade deletion. `repositories/chat_data/sessions.py:claim_by_user_id`, called by `transport/gateway/authentication/services/guest_session_service.py:66`, changes Session owner and organization. A naive cascading Goal FK would silently erase audit/evidence on Session deletion; a retained Goal without a scoped read gate could expose stale ownership. Existing repository row locking uses `with_for_update()` and `populate_existing=True`; reuse that behavior for current ownership checks where applicable.

Design decision proposed for review: preserve Goal audit rows and immutable verification receipts. Explicit Goal deletion is a tombstone; Session deletion with retained Goal history follows the existing explicit retention-conflict pattern, with a separate documented Owner-controlled retention disposition before any physical deletion. Until deletion, project/organization cascade and account/guest transfer policies are reconciled, do not enable Goal writes on those paths. Audit access after any approved archival/disposition must remain owner-scoped, and live projection must require an existing currently owned Session. Do not introduce a cascade or alter ordinary deletion behavior until these cases have acceptance tests. This is an unresolved integration dependency, not a completed behavior.

## 6. Service and context integration

Shared GoalService exposes scoped list/read/create/update/transition/select/evidence commands. HTTP and Agent capability adapters delegate to the same commands. Agent adapters derive actor identity and execution/session from the current authorized execution, never from tool arguments. Register capabilities only after the existing capability policy and consent review. No second runtime, background scheduler, datastore, or hidden execution loop.

Expose a bounded read-only Goal snapshot through the existing context assembly path. Proposed initial budget: selected active Goal only, max 16 criteria, 8 KiB serialized snapshot, bounded title/objective/constraint lengths. Reject oversized requirements on write or provide explicit truncation markers; do not silently omit required criteria from the completion verifier. Include Goal ID, revision, requirements_revision and selection revision; mark projected content as data, preserve trusted instruction priority, and never create tool grants from Goal text. Build a fresh snapshot each inference iteration/safe resume point, including EXPLICIT history. Keep it separate from canonical transcript and durable user messages; durable references are sufficient for audit. If a Goal changes during inference, the next mutation must use the supplied expected revision and fail stale. Test compaction, restart, Task and taskless loops. DIRECT compatibility and offline behavior need separate parity evidence before cutover.

## 7. RED-first implementation order and acceptance

Gate prerequisites: UAR-01/base UAR-02; resolve retention and ownership transfer contracts; confirm migration head, existing UoW/capability integration and isolated SQLite environment. Implement each slice only after its preceding gate is satisfied.

| Slice | Required falsifiable acceptance |
| --- | --- |
| A1 storage/service | GA02/03: create, read, scoped pagination, transition matrix, soft deletion, concurrent edits/selection, rollback, exact retry and mismatched retry; foreign Owner/Session returns same not-found response. Inspect database after each rejected command. |
| A2 evidence | GA04: forged/missing/foreign/nonterminal/unknown source, changed source or requirement revision, Agent attestation attempt, semantic-only evidence, race during completion; successful commit only when all required criteria have current verified evidence; no receipt on rejection. |
| A3 retention | GA02: retained history after soft delete, no orphan or silent cascade; Session, Project, Organization and guest ownership-transfer cases; old Owner and new Owner cannot read invalid scope. |
| A4 adapters/context | GA01–03: authenticated HTTP and authorized Agent share service; fresh and EXPLICIT history snapshots, taskless/Task, restart/compaction, bounded projection, stale mutation denial, goal text has no authority, no added inference or background task. |
| A5 compatibility | isolated migration on existing representative schema, SQLite reopen, PostgreSQL CAS/rollback parity, SQL/CAS bundle restore to new destination, regression, composed R06/R07 and independent review. |

UAR-02B remains separate and dependent on base context. Its confirmed User/Session restrictions must carry their own revision and provenance; a Goal constraint or Agent proposal cannot mutate those restrictions or silently override a confirmed User restriction. UAR-03 uses the resulting context/restriction projection only as advisory input and retains existing dispatch authority.

No tests or implementation executed for this contract. Current worktree inspection provides source integration evidence only. All GA01–GA04 remain UNVERIFIED.
