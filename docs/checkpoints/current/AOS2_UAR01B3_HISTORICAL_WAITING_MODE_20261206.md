# UAR-01B3 - Historical WAITING publication authority
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 3d8bdb9d; historical baseline 1fda1e6f (189/189 PASS). Source: 6d88ea44.

## Contract
ResumeClaim -> Task Budget -> AgentRepository.resume_renewable_task_execution -> generation/claim CAS. WAITING retains historical admission seed, clears active claim; terminal release retires both. Principal-free resume requires explicit SQL_ONLY mode, null principal, matching generation/revision and well-formed digest. Missing mode fails closed. Digest shape is checked, not recomputed from mutated WAITING state. No migration.

## Evidence
- RED 8fe0131f552450f4b2bf600d1d414fc9: 2 failed, 52.47s, exit 1; HEAD agent.py loaded in process, disk source unchanged. Missing seed permitted SQL-only resume and SQL-only seed was retired.
- GREEN bd51012e42b993c97f75922db8de6cf1: 2 passed, 48.47s, exit 0. Rejection preserves claim/budget/execution; prepared principal and SQL-only successor generation verified.
- Regression ed299a77930f8831307c3aaa777f8732: 5 passed, 157.17s, exit 0 (descendant WAITING 4, seed rotation 1).
- R9-C restart d6e36d566614ade970bc3af5884c7f3c: 3 passed, 160.21s, exit 0.
- R9-C race/cancel f5d9c2f4e29aacac9421f08d8de3fd77: 3 passed, 119.79s, exit 0. Supplemental R9-C 6/6 PASS, canonical bootstrap, no fixture/source change.
- Root ResumeClaim 4 + runtime WAITING downgrade 1, 61beacb2371e0ed8faa6fb71c651cd25: 5 passed, 101.88s, exit 0.
- Initial three bootstrap attempts failed before collection; corrected SqlAlchemyUnitOfWork import. Not behavioral RED. Windows venv, isolated SQLite, anyio rewrite warning; git diff --check PASS.

## Remaining
Historical WAITING scoped GREEN. Current source 2 new + 10 baseline + 6 supplemental PASS. Historical 189/189 retained, not fresh proof. Supplemental R9-C scoped PASS. Remaining frozen-source regression: 179/191 NOT_RUN; 12/191 verified. Post-commit transport/revocation and isolated PostgreSQL remain open. No pending jobs. No activation, migration, external provider, push/merge/deploy.
