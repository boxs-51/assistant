"""Documentation-only generator: do not change historical checkpoints."""
from pathlib import Path
import re,os,subprocess
ROOT=Path(__file__).resolve().parents[2]
DOC=ROOT/'docs'
OUT=DOC/'checkpoints'/'tracks'
HEAD=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
BRANCH=subprocess.check_output(['git','branch','--show-current'],cwd=ROOT,text=True).strip()
ROAD=DOC/'AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md'
road=ROAD.read_text(encoding='utf-8-sig')
sections={}
ms=list(re.finditer(r'^# Phase R(\d{1,2})\s+[\u2014-]\s+(.+)$',road,re.M))
for j,m in enumerate(ms):
 n=int(m.group(1))
 if n<15:sections[n]=(m.group(2).strip(),road[m.end():ms[j+1].start() if j+1<len(ms) else len(road)])
def brief(s,n=160):
 s=re.sub(r'\s+',' ',s.strip()).replace('|',' / ')
 return s if len(s)<=n else s[:n-3]+'...'
def part(s,k):
 m=re.search(r'^## '+re.escape(k)+r'\s*$([\s\S]*?)(?=^## |^# |\Z)',s,re.M|re.I)
 return [v.strip() for v in m.group(1).splitlines() if v.strip() and not v.startswith(('---','```'))] if m else []
def sources(n):
 if n==0:return [DOC/'agent_execution_r0_r2/R0_CONTRACT_FREEZE.md',DOC/'agent_execution_r0_r2/IMPLEMENTATION_PLAN.md']
 if n==1:return [DOC/'agent_execution_r0_r2/R1_COMPLETION.md']
 if n==2:return [DOC/'agent_execution_r0_r2/R2_COMPLETION.md',DOC/'agent_execution_r2.1/R2.1_STABILIZATION_V1_PREAPPLY_REVIEW.md']
 return sorted((DOC/f'agent_execution_r{n}').glob('*.md'))
def kind(p):
 s=p.stem.upper()
 for k,v in [('COMPLETION','COMPLETION'),('EXIT','EXIT_GATE'),('CONTRACT','CONTRACT_FREEZE'),('AUDIT','AUDIT'),('REVIEW','REVIEW'),('PLAN','PLAN')]:
  if k in s:return v
 return 'OTHER_HISTORICAL'
STATUS=re.compile(r'^\s*(?:>\s*)?(?:\*\*Status:\*\*|\*\*Status\*\*\s*:|Status\s*:|Trạng thái\s*:|LEDGER_STATUS\s*=|R14_E_FINAL_EXIT\s*=|APPLY STATUS\s*:)',re.I)
TEST=re.compile(r'\b\d{1,5}\s+passed\b|Architecture\s*(?:#\d+|:).*GREEN|(?:Linux|Windows).*GREEN/GREEN',re.I)
def extract(p):
 ls=p.read_text(encoding='utf-8-sig',errors='replace').splitlines()
 st=[(i+1,brief(x,130)) for i,x in enumerate(ls) if STATUS.match(x)]
 pins=[]
 for i,x in enumerate(ls[:180]):
  if re.search(r'\b(baseline|head|reviewed_main|source_main_sha|claim|parent|sha|commit)\b',x,re.I):
   for sha in re.findall(r'\b[0-9a-f]{40}\b',x,re.I):
    if sha not in [v for _,v in pins]:pins.append((i+1,sha))
  if len(pins)>=2:break
 tests=[(i+1,brief(x,155)) for i,x in enumerate(ls) if TEST.search(x)][:2]
 return st,pins,tests
def link(p):
 return Path(os.path.relpath(p,OUT)).as_posix()
def render(n):
 ff=sources(n)
 if not ff or any(not p.is_file() for p in ff):raise RuntimeError(f'Missing phase R{n}')
 title,body=sections[n]
 goal=part(body,'Goal'); gate=part(body,'Exit Gate') or part(body,'Required suites') or part(body,'Tests')
 decision='HOLD / NOT_CERTIFIED' if n==14 else 'NOT_CERTIFIED / REVIEW_REQUIRED'
 L=[f'# Agent Execution R{n} — Evidence Reconciliation','',
 '## 0. Control and decision','','| Field | Value |','|---|---|',
 f'| Phase | AE-R{n}: {brief(title)} |',
 '| Purpose | Historical evidence index and requirement traceability |',
 f'| Inventory Git | {BRANCH}@{HEAD} |',
 '| Current-HEAD verification | NOT_REVALIDATED |',
 f'| Current exit decision | {decision} |',
 '| Production, merge, release | NOT_AUTHORIZED by this record |','',
 '## 1. Objective, scope and authority','',
 f'- Historical roadmap: [Agent Execution Roadmap v2]({link(ROAD)}).',
 f'- Goal: {brief(goal[0],220) if goal else "NOT_EXTRACTED"}',
 '- Scope: evidence inventory, historical source claims, phase requirements and handoff.',
 '- Excludes: production code, release approval, rerunning old tests and changes to old decisions.',
 '- Authorization: checkpoint maintenance and preparatory audit only.','',
 '## 2. Acceptance criteria / invariants','',
 '| ID | Historical roadmap criterion | Current proof |',
 '|---|---|---|']
 if not gate:gate=['Review exact exit criteria in phase owner contract']
 for k,v in enumerate([x for x in gate if len(x)<240][:8],1):
  L.append(f'| R{n}-G{k} | {brief(v,190)} | NOT_REVALIDATED |')
 obligations=[]
 for group in ['Tests','Required suites','Fault injection points']:
  vals=part(body,group)
  obligations.extend((group,v) for v in vals if not v.startswith('#'))
 if obligations:
  L+=['','## 2a. Historical test obligations (not executed here)','','| Group | Requirement | Current execution |','|---|---|---|']
  for group,v in obligations[:48]:
   L.append(f'| {group} | {brief(v,195)} | NOT_RUN in this pass |')
 L+=['','## 3. Historical artifact evidence','',
 'All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.','',
 '| Artifact | Type | Strict status field and line | Claimed historical SHA and line |',
 '|---|---|---|---|']
 rows=[]
 for p in ff:
  st,pins,tests=extract(p);rows.append((p,st,pins,tests))
  status=f'L{st[0][0]}: {st[0][1]}' if st else 'NOT_EXTRACTED (check original title/body)'
  sha=f'L{pins[0][0]}: {pins[0][1]}' if pins else 'NOT_EXTRACTED (inventory HEAD is NOT source baseline)'
  L.append(f'| [{p.name}]({link(p)}) | {kind(p)} | {status} | {sha} |')
 L+=['','## 4. Historical test/CI evidence','',
 '| Artifact | Source-reported test / run excerpt with line | Evidence classification |',
 '|---|---|---|']
 for p,st,pins,tests in rows:
  observation='; '.join(f'L{i}: {s}' for i,s in tests) if tests else 'NOT_EXTRACTED; read full source'
  cls='INHERITED_SOURCE_CLAIM; NOT_RERUN' if tests else 'NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN'
  L.append(f'| [{p.name}]({link(p)}) | {observation} | {cls} |')
 L+=['','## 5. Current gates and outstanding evidence','',
 '| Gate | State | Required proof |','|---|---|---|',
 '| Source inventory | INVENTORIED | Source links and line references above |',
 '| Contract-to-code parity | NOT_REVALIDATED | Trace current callers, models, migrations and APIs |',
 '| Focused RED-first tests | NOT_RUN | Exact selectors and assertions, recorded against current SHA |',
 '| Real-backend / restart / race | NOT_RUN | Applicable durable SQL, multiworker, transport |',
 '| Exact-HEAD Linux and Windows CI | NOT_RUN | Per-job run IDs, SHA and results |',
 '| Independent acceptance | NOT_RUN | External review and unresolved HOLDs |',
 '| Merge/release | NOT_AUTHORIZED | Explicit owner grant and applicable gates |','',
 f'**Decision: {decision}.** Historical GREEN or completion does not grant current PASS.','',
 '## 6. Risk and handoff','',
 '- A source status can describe a proposal, sub-slice, repair or final gate; inspect the exact claimed scope before reuse.',
 '- Missing SHA or test fields above mean NOT_EXTRACTED, not necessarily absent from historical source.',
 '- Next: reconcile each gate against current code, focused tests, real backend and approval.',
 '- 2026-11-16: regenerated evidence index, preserved original sources.','']
 if n<14:L.append(f'- Next: [R{n+1}](AE_R{n+1}.md).')
 if n>0:L.append(f'- Previous: [R{n-1}](AE_R{n-1}.md).')
 if n==14:L.append('- Current R14: [HOLD report](../current/AE_R14_HEAD_RECONCILIATION_858004FA.md).')
 L+=['- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).','']
 (OUT/f'AE_R{n}.md').write_text('\n'.join(L),encoding='utf-8',newline='\n')
 return len(ff),sum(bool(x[1]) for x in rows),sum(bool(x[3]) for x in rows)

if __name__=='__main__':
 counts=[(n,*render(n)) for n in range(14,-1,-1)]
 for n,files,status,tests in counts:
  print(f'R{n}: source={files} explicit_status={status} historical_test_excerpts={tests}')
 print('TOTAL_SOURCE=',sum(x[1] for x in counts))
