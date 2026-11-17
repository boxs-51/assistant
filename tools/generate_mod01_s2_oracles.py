"""Rebuild the MOD-01 S2 design-only acceptance oracle CSV.

Run from the project venv: python -B tools/generate_mod01_s2_oracles.py
No runtime, network, database, Agent execution or test cases are invoked.
Rows are design assertions with execution_status=NOT_RUN_DESIGN_ORACLE.
"""
from pathlib import Path
import csv
rows = """
S2-01|LEGACY|AGENT missing selectors|DIRECT with AGENT_FALLBACK|LEGACY_NOTICE|AGENT_FALLBACK|Existing S1 behavior retained until explicit ENFORCED gate|Compatibility
S2-02|LEGACY|AGENT invalid explicit selector|NONE|400|AGENT_INVALID_SELECTOR|Neither Direct nor Agent invoked|S1
S2-03|LEGACY|AGENT missing AgentRuntime|NONE|503|AGENT_RUNTIME_UNAVAILABLE|No provider direct downgrade|S1
S2-04|ENFORCED|AGENT no selector|agent-coordinator|SUCCESS|NONE|Exactly one AgentRuntime path; no direct|S2
S2-05|ENFORCED|AGENT explicit null|agent-coordinator|SUCCESS|NONE|Null equivalent to omission, not literal None|S2
S2-06|ENFORCED|AGENT explicit canonical|agent-coordinator|SUCCESS|NONE|Authorized canonical only|S2
S2-07|ENFORCED|AGENT metadata default canonical|agent-coordinator|SUCCESS|NONE|Metadata not authoritative; it matches server policy|S2
S2-08|ENFORCED|AGENT both selectors canonical|agent-coordinator|SUCCESS|NONE|Explicit provenance; one execution only|S2
S2-09|ENFORCED|AGENT explicit canonical plus conflicting default|NONE|403|AGENT_SELECTOR_NOT_APPROVED|Both supplied selectors validated; no execution|S2
S2-10|ENFORCED|AGENT explicit blank or nonstring|NONE|400|AGENT_INVALID_SELECTOR|No registry loading or Direct fallback|S2
S2-11|ENFORCED|AGENT metadata default blank or nonstring|NONE|400|AGENT_INVALID_SELECTOR|No registry loading or Direct fallback|S2
S2-12|ENFORCED|AGENT malformed metadata.routing object|NONE|400|AGENT_INVALID_SELECTOR|Reject malformed envelope; no silent omission|S2
S2-13|ENFORCED|AGENT unknown valid selector|NONE|403|AGENT_SELECTOR_NOT_APPROVED|No target existence oracle or lazy load|S2
S2-14|ENFORCED|AGENT selects specialist agent-web-researcher|NONE|403|AGENT_SELECTOR_NOT_APPROVED|Do not silently promote specialist into product default|S2
S2-15|ENFORCED|AGENT uses unregistered alias with empty v1 allowlist|NONE|403|AGENT_SELECTOR_NOT_APPROVED|No alias guess or name fallback|S2
S2-16|ENFORCED_FUTURE|Approved versioned alias maps directly to canonical|agent-coordinator|SUCCESS|NONE|Same definition and same grant checks, no second Agent|S2_ALIAS_CHANGE
S2-17|ENFORCED_PREFLIGHT|Alias points to specialist definition|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|Policy rejected before any request served|S2_CONFIG
S2-18|ENFORCED_PREFLIGHT|Alias shadows existing different Agent ID|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|Do not replace registered definition|S2_CONFIG
S2-19|ENFORCED_PREFLIGHT|Alias chain, cycle or wildcard|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|Reject all non direct aliases atomically|S2_CONFIG
S2-20|ENFORCED_PREFLIGHT|Approved manifest SHA mismatches|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|No legacy auto fallback when enabled|S2_CONFIG
S2-21|ENFORCED_PREFLIGHT|Approved instruction SHA mismatches|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|Changed instruction is not same signed off policy|S2_CONFIG
S2-22|ENFORCED|Key-only validated Identity.user_id absent|NONE|403|AGENT_OWNER_REQUIRED|Before context or lazy-load; no org owner inference|AUTH_OWNER
S2-23|ENFORCED|User requests foreign conversation session|NONE|404|OWNER_SCOPE_DENIED|Nonleaking addressed foreign resource, zero inference|SESSION_OWNER
S2-24|ENFORCED|Canonical catalog definition not permitted|NONE|403|AGENT_NOT_PERMITTED|Authorization before registry.get|CAP_AUTH
S2-25|ENFORCED|Canonical catalog definition absent or disabled|NONE|503|AGENT_DEFAULT_UNAVAILABLE|No legacy registry auth bypass|CAP_CATALOG
S2-26|ENFORCED|AgentRuntime not initialized|NONE|503|AGENT_RUNTIME_UNAVAILABLE|No provider direct execution|S1
S2-27|ENFORCED_HTTP|Owner/selector denied before response|NONE|403|AGENT_SELECTOR_NOT_APPROVED|Typed nonstream terminal failure, no body leak|GW_OWNER
S2-28|ENFORCED_SSE|Owner/selector denied after stream started|NONE|TERMINAL_SSE|AGENT_SELECTOR_NOT_APPROVED|One correlated failure and DONE, no silent timeout|GW_OWNER
S2-29|DIRECT|agent_enabled false|DIRECT|SUCCESS|NONE|No default Agent selection; direct tool policy separate|COMPAT
S2-30|PUBLIC_MULTI_AGENT|Explicit specialist Task creation|UNCHANGED|UNCHANGED|NONE|Specialist remains subject to existing Task API and authorization|COMPAT
S2-31|CLIENT_UI|User chooses No agent selected in ENFORCED UI|agent-coordinator|SUCCESS|NONE|UI labels server default; does not hardcode grant|CLIENT_GATE
S2-32|LOCAL_OFFLINE|Legacy explicit LOCAL_OFFLINE path|UNCHANGED|UNCHANGED|NONE|No removal before caller inventory and approval|COMPAT
S2-33|ENFORCED|Client metadata forges owner_user_id and foreign session|NONE|404|OWNER_SCOPE_DENIED|Trusted server owner used; no foreign session access|AUTH_OWNER
S2-34|ENFORCED|Policy generation changes during existing execution|PINNED_EXECUTION|CONTINUE_EXISTING|NONE|No remap or duplicate Tool side effect|AE_OWNER
S2-35|ENFORCED_PREFLIGHT|Invalid config while enforcement selected|NONE|STARTUP_FAIL|AGENT_POLICY_INVALID|Never auto downgrade to LEGACY|S2_CONFIG
S2-36|ENFORCED|Caller-defined registry entry shadows system canonical|NONE|503|AGENT_DEFAULT_UNAVAILABLE|System provenance bound before load|S2_CONFIG
S2-37|ENFORCED|Coordinator advertises terminal/file write tools|agent-coordinator|NO_GRANT_CHANGE|NONE|Tool admission/Capability/HITL still authoritative|CAP_AUTH
S2-38|ENFORCED|Two users select same canonical definition|TWO_OWNER_SCOPED_EXECUTIONS|SUCCESS|NONE|Distinct sessions, context and Task ownership|AE_OWNER
S2-39|ENFORCED|Request metadata forges policy version|agent-coordinator|SUCCESS|NONE|Server-approved policy generation cannot be replaced by client|S2_CONFIG
S2-40|ENFORCED|Explicit canonical but metadata default malformed|NONE|400|AGENT_INVALID_SELECTOR|Both selectors validated before any dispatch|S2
S2-41|ENFORCED|Policy becomes unavailable after startup|NONE|503|AGENT_DEFAULT_UNAVAILABLE|Fail closed without live legacy re-entry|S2_CONFIG
""".strip().splitlines()
out=Path(__file__).resolve().parents[1] / "docs/checkpoints/current/MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv"
fields=["case_id","mode","scenario","target_route","expected_transport","error_code","acceptance_oracle","owner_gate","execution_status"]
with out.open("w",encoding="utf-8",newline="") as f:
 writer=csv.writer(f,lineterminator="\n")
 writer.writerow(fields)
 for item in rows:
  values=item.split("|")
  assert len(values)==8,(item,len(values))
  writer.writerow(values+["NOT_RUN_DESIGN_ORACLE"])
print("S2_ORACLE_MATRIX_ROWS",len(rows),"COLUMNS",len(fields),"BYTES",out.stat().st_size)
