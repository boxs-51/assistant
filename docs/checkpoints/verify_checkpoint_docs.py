"""Read-only checkpoint audit. No network, no production modifications."""
from pathlib import Path
import re,hashlib,subprocess,sys,collections
sys.stdout.reconfigure(encoding='utf-8')
R=Path(__file__).resolve().parents[2]
DOC=R/'docs'; BASE=DOC/'checkpoints'; TRACK=BASE/'tracks'
HEAD=subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip()
fatal=[]; warnings=[]
pages=[TRACK/f'AE_R{n}.md' for n in range(15)]
for p in pages:
 if not p.exists():fatal.append(('missing_phase',p.as_posix()))
index=(TRACK/'AE_CHECKPOINT_INDEX.md').read_text(encoding='utf-8')
if sum(f'| R{n} |' in index for n in range(15))!=15:fatal.append(('index_rows','not_15'))
sources=[]
snapshot_shas=set()
for n,p in enumerate(pages):
 if not p.exists():continue
 s=p.read_text(encoding='utf-8')
 for heading in ['Control and decision','Objective, scope and authority','Acceptance criteria / invariants','Historical artifact evidence','Historical test/CI evidence','Current gates and outstanding evidence']:
  if heading not in s:fatal.append(('missing_section',p.name+':'+heading))
 record=re.search(r'(?m)^\| Inventory Git \| [^|]*@([0-9a-f]{40}) \|$',s)
 if record:snapshot_shas.add(record.group(1))
 else:fatal.append(('missing_pinned_inventory_sha',p.name))
 if n==14 and 'HOLD / NOT_CERTIFIED' not in s:fatal.append(('r14_must_hold',p.name))
 if re.search(r'(?m)^\|.*status_code.*\|',s):warnings.append(('status_code_in_any_table',p.name))
 for target in re.findall(r'\]\((\.\./\.\./agent_execution[^)]+\.md)\)',s):
  orig=(p.parent/target).resolve()
  if not orig.exists():fatal.append(('source_missing',str(orig)))
  else:sources.append(orig)
if len(snapshot_shas)!=1:
 fatal.append(('inconsistent_inventory_pins',sorted(snapshot_shas)))
else:
 pinned=next(iter(snapshot_shas))
 ancestor=subprocess.run(['git','merge-base','--is-ancestor',pinned,HEAD],cwd=R).returncode
 if ancestor!=0:fatal.append(('snapshot_not_ancestor',pinned,HEAD))
 protected=['se','cl','tools','ops','requirements.txt','requirements-runtime.txt','requirements-test.txt','.github','pytest.ini','Dockerfile','docker-compose.yml','alembic.ini']
 diff=subprocess.run(['git','diff','--quiet',pinned,HEAD,'--',*protected],cwd=R).returncode
 if diff!=0:fatal.append(('runtime_or_test_drift_since_inventory',pinned,HEAD))
actual=[p.resolve() for d in DOC.glob('agent_execution*') if d.is_dir() for p in d.glob('*.md')]
if set(sources)!=set(actual):fatal.append(('source_coverage',f'index={len(set(sources))} filesystem={len(set(actual))}'))
repeat=collections.Counter(sources)
if any(n!=2 for n in repeat.values()):fatal.append(('nonpaired_source_references',[(str(p),n) for p,n in repeat.items() if n!=2]))
checked=0; badlinks=[]; untracked=[]
for p in sorted(BASE.rglob('*.md'))+[R/'CHECK_POINT_ACTION.md',DOC/'PROJECT_DOCUMENTATION_INDEX.md']:
 if not p.exists():fatal.append(('missing_entry',str(p)));continue
 s=p.read_text(encoding='utf-8')
 for url in re.findall(r'(?<!!)\[[^\]]+\]\(([^)]+)\)',s):
  q=url.strip().split('#')[0].strip('<>')
  if not q or re.match(r'^[a-z][a-z0-9+.-]*:',q,re.I):continue
  checked+=1
  if not (p.parent/q).resolve().exists():badlinks.append((p.as_posix(),url))
 if any(line.rstrip()!=line for line in s.splitlines()):warnings.append(('trailing_spaces',p.as_posix()))
if badlinks:fatal.extend(('bad_link',x) for x in badlinks)
if len(set(sources))!=130:fatal.append(('expected_130_unique',len(set(sources))))
templ=(BASE/'CHECKPOINT_TEMPLATE.md').read_text(encoding='utf-8')
if '<TRACK>' in templ.replace(chr(96)+'<TRACK>'+chr(96),''):
 warnings.append(('unescaped_template_placeholder','TRACK'))
if '[current checkpoint index](checkpoints/tracks/AE_CHECKPOINT_INDEX.md)' not in (DOC/'PROJECT_DOCUMENTATION_INDEX.md').read_text(encoding='utf-8'):
 fatal.append(('project_navigation','missing phase index link'))
for p in [R/'CHECK_POINT_ACTION.md',BASE/'README.md',TRACK/'AE_R14.md']:
 cmd=subprocess.run(['git','ls-files','--error-unmatch',str(p.relative_to(R))],cwd=R,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 if cmd.returncode:untracked.append(str(p.relative_to(R)))
manifest=hashlib.sha256()
for p in sorted(x for x in BASE.rglob('*.md') if not x.name.startswith('DOCUMENTATION_REMEDIATION_AUDIT_'))+[R/'CHECK_POINT_ACTION.md']:
 manifest.update(p.relative_to(R).as_posix().encode())
 manifest.update(hashlib.sha256(p.read_bytes()).digest())
print('REPO_HEAD',HEAD)
print('SNAPSHOT_PINS',sorted(snapshot_shas))
print('PHASES',len(pages),'SOURCE_LINKS',len(sources),'UNIQUE_SOURCES',len(set(sources)))
print('MARKDOWN_LOCAL_LINKS',checked,'BROKEN_LINKS',len(badlinks))
print('DOCS_SHA256_COMBINED',manifest.hexdigest())
print('UNTRACKED_SAMPLES',untracked)
print('WARNINGS',warnings)
print('FATAL_ERRORS',fatal)
print('RESULT',('FAIL' if fatal else ('PASS_DOCS_SNAPSHOT_PINNED' if not untracked else 'PASS_LINKS_AND_STRUCTURE_WITH_GIT_HOLD')))
raise SystemExit(1 if fatal else 0)
