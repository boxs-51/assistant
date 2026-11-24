# Personal Server PS-CTX-CLAIM-V2 — RED→GREEN scoped acceptance
Date: 2026-11-22 / workspace E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92; local main: 6a542f45
Authority: Owner explicitly approved minimal GREEN after checkpoint PS_CTX_CLAIM_EVIDENCE_V2_RED01_DESIGN_20261122.md. Preserve every dirty diff; ENFORCED OFF; no stage/commit/merge/push/deploy.

## Owner goals and root cause
V1 summary_v1 had no per-claim SQL evidence. A hash of source Messages proves source identity but cannot prove the generated prose faithfully reflects it. Old prefix hashes stayed valid even after later Owner corrections.
Built minimal bounded evidence validation for a single audited natural-language domain: storage.database = SQLite | PostgreSQL. Unsupported language/slots/ambiguous intent fail closed rather than using model-asserted truth.

## Production implementation
- NEW se/src/context/claim_evidence.py: source-backed pure validator for version 2 candidates, strict role/sequence/text quote, audited User affirmative and explicit correction, supersedes prior contradicted User evidence, rejects hypothetical/quoted/Assistant-sourced/fabricated evidence, content SHA256, provenance spans and server-issued SQL message_id. Validates stored receipts and only renders validated ACTIVE claims into model context, excluding raw model prose.
- MODIFIED se/src/context/manager.py: additive summary_v2 metadata_json storage only when a bounded structured model reply passes validation; old summary_v1 path preserved. Existing summary SQL commit rechecks Owner and entire source revision under transaction. Read and replay validate stored evidence (not just digest); foreign Owner cannot access. Post-watermark explicit User correction invalidates old v1 and v2 prefix, while unrelated new question leaves prefix usable.
- No changes to se/src/context/compaction.py, Provider adapters, SessionRepository, ORM, schema, migration, kernel, main or lifecycle. Existing ContextEngine resolver still supplies VerifiedSessionSummary to current Context Compact, where V2 rendered decisions are treated as assistant-role untrusted reference data.
- No automatic V2 production generation activated: v1 remains normal model prompt; only an explicit structured version=2 model response can take the guarded V2 branch, with all evidence revalidated against SQL.

## RED-first and verification in this turn
Pre-existing V2 test se/tests/transport/test_ps_ctx_claim_evidence_v2_red.py: 10 FAILED / 2 PASSED before intervention, **12 PASSED after**. The 10 RED included missing claim evidence, foreign/fictional sequence, natural-language mismatch, User correction and latest appended correction.
NEW anti-forgery/compact/replay contract test se/tests/transport/test_ps_ctx_claim_evidence_v2_green_contract.py: quote does not actually assert value initially RED (1 FAILED / 16 PASSED combined), fixed via quote-local decision validation. Subsequent V2 unit suite: **17 passed, exit 0**.
NEW se/tests/integration/test_ps_summary_v2_sqlite.py: isolated real SQLite, synthetic Owner; version2 metadata persisted; restart/readback; digest and evidence id proof; invalid tampered stored message id yields UNVERIFIED; regeneration; appended User correction invalidates old summary; original canonical Messages retained; PRAGMA integrity_check and foreign_key_check clean. **1 passed, exit 0, 70.94s**.

## Scope and known limitations
- "Natural-language contradiction detection" covers ONLY explicit Vietnamese Owner DB choices and corrections within the audited SQLite/PostgreSQL ontology, plus a few defensive hypothetical/quotation patterns. Unseen paraphrases, negation, multilingual variants, corrections in other domains and arbitrary factual entailment remain UNKNOWN / outside scope. A valid digest cannot certify all model prose.
- Summary v2.raw summary is retained for Owner display but **not used as authoritative prompt context**. Model prompt uses only server-validated ACTIVE claim renderings with source sequence and digest metadata. Evidence content is untrusted data, never system instruction.
- Inference output must provide a version=2 JSON candidate to engage v2; existing default summary model prompt remains v1. No silent auto promotion of personal Memory, no scheduled summarization.
- Existing v1 prefix correction fencing was added conservatively for explicit known database corrections. Unknown corrections may still require full regeneration; serialized source history remains authoritative.
- max 5000 canonical rows per lookup, 64 candidate claims, 8 evidence records per claim, 1200 summary chars, 16 KiB candidate response cap. Currently one supported domain means at most one ACTIVE claim per record.
- No real external LLM semantic benchmarking, no Postgres multiworker/SQLite concurrent CAS proof, no physical Client WebView. The prior SSE G1 RED-only test and long-history near-O(n²) compact performance remain separate known HOLD.

## Current release gate
GREEN is scoped to deterministic evidence semantics and verified SQLite replay. The feature is not declared generally reliable for arbitrary language without new ontology/semantic benchmarks. No merge/deploy, ENFORCED OFF.

## Final full regression evidence
Selected complete personal context/provider/tool/HTTP/SQLite QA regression (22 enumerated test files, excluding none): **155 PASSED, 2 library deprecation warnings, exit code 0, elapsed 130.81s**. New baseline 12 RED tests remained unmodified and all PASS. Previous P0 scoped tests and OpenAI R01/R02 pass in same run. The separate V2 SQLite fixture passed independently 1/1 with exit 0 (not counted among 155). No schema migrations or production deployment were run.

Git and source integrity checks were repeated after tests; stage was empty, HEAD remained dc123e92, all pre-existing protected dirty kernel/main/lifecycle hashes were unchanged. New files are untracked rather than committed. All source results below are pinned for future review.

## Pinned file SHA256
- se/src/context/claim_evidence.py: 39056cd8c6650071bb569b90b3bf32999579cd2d514c99502d71259ef86b64e1
- se/src/context/manager.py: 361c63248ba97629e5942e097b578661634d1b850e49b5054bc6f9a29a30b2a9
- se/src/context/compaction.py: ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274
- se/tests/transport/test_ps_ctx_claim_evidence_v2_red.py: 0ece0444775ebebb91e63eb574ef90888bea4e94be998147694146e182363f62
- se/tests/transport/test_ps_ctx_claim_evidence_v2_green_contract.py: 77de5864e8fe3723d62ca2e252a301c800c6f45fc7ca4e5055758d31a5ed5968
- se/tests/integration/test_ps_summary_v2_sqlite.py: 941ac894d2702830dd840884fc0fd059f71cdebb9cb5eea2fb47f674fa94032c
- se/src/main.py: 1e3707c9b84dc25c11c75d847f1e618aa9a36075a0dda8645b8876b30fce5600
- se/src/kernel/kernel.py: 7748f0b4e03fd624d9a1ef2658bc54f6d5665757e53c3dec362107bdd796055d
- se/src/kernel/lifecycle.py: 7376773f31b5ca7b2acd088ae2c1eb380c95dbb2399f6c1aa757a3e093390473
- se/src/provider/openai/converters/chats/request.py: 507ea4538234e6bf53b00c2ef10ea0446795d5fad514f370ed6ceb1bb067811c

## Separate final Tool/Capability regression
se/tests/providers/test_ptc3b_tool_capability_eligibility.py: **37 PASSED, exit 0, 1.39s** (run separately after broad suite).
Final integrity verification: protected source SHA256 checks for main.py, kernel.py, lifecycle.py, compaction.py and OpenAI request converter all match pre-implementation receipts; AST parse for edited and newly added code passed; git diff --check exit 0 (existing line-ending warnings only); stage empty, HEAD dc123e92, main 6a542f45. No merge/deploy. The checkpoint itself is the durable record, retained uncommitted.
