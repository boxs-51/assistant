"""Pinned MOD-00 source symbol ownership map; fails if a listed source method disappears.

This file is architecture evidence only and does not grant owner authority.
"""
from __future__ import annotations
import ast
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/checkpoints/current/MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv"

# kind | component | module path | qualified AST symbol | as-is authority | data/side effect | current status | decision
SPEC = """
CLIENT|UI Chat|cl/src/ui/bridge.py|UIBridge.submit_prompt|Client UI transport/compat routing|chat submission and local offline switch|AS_IS|Do not delete legacy path
CLIENT|Local Agent compatibility|cl/src/core/agent_engine.py|AgentEngine.run_agent_session|Legacy client Agent loop|local provider/tool decision|AS_IS_COMPAT|ADR-001 single-loop cutover requires approval
GATEWAY|Chat HTTP|se/src/transport/gateway/api/v1/chat_router.py|chat_completions_proxy|Gateway authenticated admission|request/response event stream|AS_IS|Preserve endpoint contract
GATEWAY|Agent Task create|se/src/transport/gateway/api/v1/multi_agent_router.py|create_agent_task|Gateway Task adapter|owner-scoped Task request|AS_IS|Preserve multi-agent API compatibility
GATEWAY|Agent Task start|se/src/transport/gateway/api/v1/multi_agent_router.py|start_agent_task|Gateway Task adapter|Agent Task start request|AS_IS|Owner/freshness confirmation before cutover
GATEWAY|Agent Task execute|se/src/transport/gateway/api/v1/multi_agent_router.py|execute_agent_task|Gateway Task adapter|task execution request|AS_IS|Coordinator controls task not second brain
GATEWAY|Capability HTTP execute|se/src/transport/gateway/api/v1/capability_router.py|execute_capability|Gateway Capability adapter|capability invocation request|AS_IS|Preserve policy and Identity fence
GATEWAY|WebSocket realtime|se/src/transport/gateway/api/v1/events_router.py|websocket_endpoint|Gateway/Connection adapter|transport and tool continuation|AS_IS|No independent inference authority
GATEWAY|Resume over WS|se/src/transport/gateway/api/v1/events_router.py|_resume_execution|Gateway/Connection adapter|resume claim request and fence|AS_IS|AE claim authority downstream
ASSEMBLY|Composition|se/src/main.py|bootstrap_runtime_kernel|Application composition root|dependency lifecycle and ports|AS_IS|No second container/runtime
WORKFLOW|Chat AGENT route|se/src/runtimes/workflow/runtime.py|WorkflowRuntime._execute_agent|Workflow routing adapter|route and dispatch to canonical Agent|AS_IS|Owner default Agent policy not approved
AGENT_SELECTION|Agent selection|se/src/runtimes/agent/resolver.py|AgentResolver.select|Agent resolution compatibility selector|requested agent identity|AS_IS|Untrusted default metadata vs server policy decision pending
AGENT_SELECTION|Agent resolve|se/src/runtimes/agent/resolver.py|AgentResolver.resolve|Agent registry resolution|AgentDefinition resolution|AS_IS|Owner approval and alias policy pending
AGENT_CONTROL|Create Task|se/src/runtimes/agent/coordinator.py|MultiAgentCoordinator.create_task_async|Agent Task control-plane|task creation via TaskBudget|AS_IS|Coordinator not an autonomous LLM loop
AGENT_CONTROL|Execute Task|se/src/runtimes/agent/coordinator.py|MultiAgentCoordinator.execute_task|Agent Task control-plane|task orchestration to AgentRuntime executor|AS_IS|Preserve API and owner affinity
AGENT_RUNTIME|Execute Agent|se/src/runtimes/agent/runtime.py|AgentRuntime.execute|AE canonical execution authority|execution lifecycle and results|AS_IS|ADR-001 convergence is PROPOSED
AGENT_RUNTIME|Inference/tool loop|se/src/runtimes/agent/runtime.py|AgentRuntime._execute_loop|AE canonical decision loop|LLM/tool iterate and checkpoint|AS_IS|Keep one server loop
AGENT_RUNTIME|Claimed resume|se/src/runtimes/agent/runtime.py|AgentRuntime.execute_claimed_resume|AE execution authority|claim-consumed resume continuation|AS_IS|R14 combined recovery still HOLD
AGENT_TOOL|Tool execution coordinator|se/src/runtimes/agent/tool_execution/coordinator.py|AgentToolExecutionCoordinator.execute|AE tool invocation adapter|deduplication and execution call|AS_IS|Do not duplicate dispatcher
AGENT_TOOL|Agent-capability port|se/src/runtimes/agent/adapters/tool.py|CapabilityToolExecutionAdapter.execute|AE-to-Capability adapter|visibility/argument/policy handoff|AS_IS|Capability retains final permission and physical dispatch
CAPABILITY|Capability execute|se/src/runtimes/capability/runtime.py|CapabilityRuntime.execute_capability|Capability invocation owner|target/driver/admission/reconciliation|AS_IS|No policy bypass on extraction
CAPABILITY|Invocation continuation|se/src/runtimes/capability/runtime.py|CapabilityRuntime.continue_invocation|Capability invocation owner|existing invocation continuation|AS_IS|No replay as new physical invocation
CAPABILITY|Invocation lifecycle|se/src/runtimes/capability/invocation.py|CapabilityInvocationLifecycle.create|Capability lifecycle authority|durable invocation record creation|AS_IS|Reuse canonical invocation store
CAPABILITY|Invocation attempt|se/src/runtimes/capability/invocation.py|CapabilityInvocationLifecycle.begin_initial_attempt|Capability lifecycle authority|attempt reserve/transition|AS_IS|CAS and dispatch ordering critical
CAPABILITY|Registered Agent driver|se/src/runtimes/capability/drivers/agent_driver.py|AgentCapabilityDriver.execute|Capability driver delegating to AE|child AgentExecutionContext|AS_IS|4 reverse imports, interface boundary design needed
CAPABILITY|Executable Skill driver|se/src/runtimes/capability/drivers/skill_driver.py|ExecutableSkillCapabilityDriver.execute|Capability driver via inference|Skill inference without new Agent Loop|AS_IS|Preserve quota provenance
BUDGET|Create task budget|se/src/runtimes/agent/task_budget.py|TaskBudgetService.create_task_with_budget|AE TaskBudget owner|task+budget within UoW|AS_IS|Not UBQ quota authority
BUDGET|Task execution activation|se/src/runtimes/agent/task_budget.py|TaskBudgetService.start_task_scoped_execution|AE TaskBudget owner|task execution admission/slot|AS_IS|No split UoW
BUDGET|Tool call reservation|se/src/runtimes/agent/task_budget.py|TaskBudgetService.reserve_tool_calls|AE TaskBudget owner|tool call reservation|AS_IS|Not a capability grant
BUDGET|Finish execution|se/src/runtimes/agent/task_budget.py|TaskBudgetService.finish_task_scoped_execution|AE TaskBudget owner|state/reconciliation|AS_IS|No double accounting
PERSISTENCE|Durable Task CAS|se/src/runtimes/agent/persistence.py|DurableAgentStore.compare_and_set_task|AE durable facade|Task revision CAS|AS_IS|Same SQL transaction when coupled
PERSISTENCE|Execution persistence|se/src/runtimes/agent/persistence.py|DurableAgentStore.save_execution|AE durable facade|execution state write|AS_IS|No shadow database
PERSISTENCE|Committed tool result|se/src/runtimes/agent/persistence.py|DurableAgentStore.save_tool_result|AE durable facade|tool result and invocation fence|AS_IS|Side effect replay safety
PERSISTENCE|Waiting checkpoint|se/src/runtimes/agent/persistence.py|DurableAgentStore.commit_waiting_checkpoint|AE durable facade|durable checkpoint/lease|AS_IS|Shared UoW and lock
PERSISTENCE|Create resume claim|se/src/runtimes/agent/persistence.py|DurableAgentStore.get_or_create_resume_claim|AE durable facade|claim create or idempotent replay|AS_IS|R14 acceptance differs from owner boundary design
PERSISTENCE|Consume resume claim|se/src/runtimes/agent/persistence.py|DurableAgentStore.consume_resume_claim|AE durable facade|single winner claim CAS|AS_IS|Do not open R14-COMP-02 A2 now
PERSISTENCE|Legacy Task terminalize|se/src/runtimes/agent/persistence.py|DurableAgentStore.terminalize_legacy_task_and_reject_resume_claims|AE durable facade|Task terminal + claim reject atomicity|AS_IS|No separate independent commit
SQL|Agent repository Task|se/src/infrastructure/storage/repositories/agent.py|AgentRepository.get_task|SQL AgentRepository owner|SQL Task row query|AS_IS|Not business decision owner
SQL|Capability invocation store|se/src/infrastructure/storage/repositories/capability_invocations.py|SqlCapabilityInvocationStore.begin_initial_attempt|SQL Capability invocation owner|CAS/attempt write|AS_IS|Same UoW factory as AE
SQL|Invocation lock|se/src/infrastructure/storage/repositories/capability_invocations.py|CapabilityInvocationRepository.lock_invocation_id_serialization_key|SQL Capability repo|postgres serialization/fence|AS_IS|Keep lock transaction coupling
SQL|Unit of Work enter|se/src/infrastructure/storage/core/unit_of_work.py|SqlAlchemyUnitOfWork.__aenter__|SQL shared UoW owner|single SQL session with Agents/Capability repos|AS_IS|Do not split atomic cross-repo transaction
SQL|Unit of Work commit|se/src/infrastructure/storage/core/unit_of_work.py|SqlAlchemyUnitOfWork.commit|SQL shared UoW owner|single session.commit|AS_IS|One transaction boundary
"""
FIELDS=["kind","entrypoint","path","symbol","as_is_owner","owned_operation_or_state","status","open_decision","line","source_sha256"]
def symbol_line(path: Path, symbol: str):
    t=ast.parse(path.read_text(encoding="utf-8"),filename=str(path))
    parts=symbol.split(".")
    top=next((n for n in t.body if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==parts[0]),None)
    if top is None:raise RuntimeError(f"Missing symbol {symbol} in {path}")
    if len(parts)>1:
        top=next((n for n in top.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==parts[1]),None)
        if top is None:raise RuntimeError(f"Missing method {symbol} in {path}")
    return top.lineno
def main():
    rows=[]
    for line in SPEC.strip().splitlines():
        cells=[x.strip() for x in line.split("|")]
        assert len(cells)==8,(line,cells)
        kind,entrypoint,path,name,owner,state,status,decision=cells
        target=ROOT/path
        assert target.is_file(),path
        rows.append(dict(zip(FIELDS,[kind,entrypoint,path,name,owner,state,status,decision,
            symbol_line(target,name),__import__("hashlib").sha256(target.read_bytes()).hexdigest()])))
    with OUT.open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("MOD00_ENTRYPOINT_OWNER_MATRIX",len(rows),"verified symbols",len({x["symbol"] for x in rows}))
if __name__=="__main__":
    main()
