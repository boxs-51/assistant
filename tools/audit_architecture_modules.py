"""Read-only module audit generator. Run from repo root in project venv. Output is a static source/test-import matrix, not functional certification."""
from __future__ import annotations
import ast,csv,collections,hashlib,re,subprocess
from pathlib import Path

files=subprocess.check_output(["git","ls-files"],text=True,encoding="utf-8").splitlines()
sources=[Path(p) for p in files if ((p.startswith(("se/src/","cl/src/","tools/v1/","ops/")) and p.endswith(".py") and "/test/" not in p and "/tests/" not in p and "/live/" not in p) or p.startswith("cl/src/ui/web/js/") and p.endswith(".js"))]
tests=[Path(p) for p in files if p.endswith(".py") and (p.startswith(("se/tests/","cl/tests/","tools/v1/test/")))]
module_by_path={p.as_posix().removesuffix(".py").replace("/","."):p for p in sources if p.suffix==".py"}
def owner(path):
 s=path.as_posix()
 if s.startswith("se/src/"):
  v=s.split("/")
  return "server/" + v[2] + ("/"+v[3] if v[2] in ("runtimes","infrastructure","transport","provider","context") and len(v)>4 else "")
 if s.startswith("cl/src/"):
  v=s.split("/")
  return "client/" + v[2] + ("/"+v[3] if v[2]=="game_automation" and len(v)>4 else "")
 if s.startswith("tools/v1/"):return "tools/v1"
 if s.startswith("ops/"):return "operations"
 return "other"
def imports(tree,mod):
 out=set()
 for node in ast.walk(tree):
  if isinstance(node,ast.Import):out.update(x.name for x in node.names)
  elif isinstance(node,ast.ImportFrom):
   if node.level:
    parts=mod.split(".")
    base=".".join(parts[:-node.level]+([node.module] if node.module else []))
   else:base=node.module or ""
   out.add(base)
   out.update(base+"."+x.name for x in node.names)
 return out
def module_refs(names):
 return {name for name in names if name in module_by_path}

test_refs=collections.defaultdict(set)
for p in tests:
 try:
  m=p.as_posix().removesuffix(".py").replace("/",".")
  node=ast.parse(p.read_text(encoding="utf-8",errors="replace"))
  for key in module_refs(imports(node,m)):test_refs[key].add(p.as_posix())
 except (SyntaxError,UnicodeError):continue
reverse=collections.defaultdict(set)
for mod,p in module_by_path.items():
 try:
  node=ast.parse(p.read_text(encoding="utf-8",errors="replace"))
  for k in module_refs(imports(node,mod)):
   if k!=mod:reverse[k].add(mod)
 except SyntaxError:continue

rows=[];clone_signals=collections.defaultdict(list)
for p in sources:
 src=p.read_text(encoding="utf-8",errors="replace")
 m=p.as_posix().removesuffix(p.suffix).replace("/",".")
 lines=len(src.splitlines())
 if p.suffix==".js":
  symbols=re.findall(r"\b(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$]\w*)",src)
  symbols+=re.findall(r"\bclass\s+([A-Za-z_$]\w*)",src)
  evidence="JS_SOURCE_PRESENT_NOT_RUNTIME_VERIFIED"
  risk="review if UI logic overlaps Python bridge"
  stub=0
  todo=len(re.findall(r"\b(?:TODO|FIXME)\b",src))
  classes=[]
 else:
  tree=ast.parse(src,filename=str(p))
  classes=[n for n in tree.body if isinstance(n,ast.ClassDef)]
  functions=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
  symbols=[n.name for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))]
  abstract=("/interfaces/" in p.as_posix() or "/contracts/" in p.as_posix() or
            (any(b in src for b in ("ABC","Protocol","@abstractmethod")) or any(c.name.startswith(("Base","Abstract")) for c in classes)))
  stub=sum(isinstance(n,ast.Raise) and isinstance(n.exc,(ast.Name,ast.Call)) and
           (n.exc.id if isinstance(n.exc,ast.Name) else getattr(n.exc.func,"id",""))=="NotImplementedError"
           for n in ast.walk(tree))
  todo=len(re.findall(r"\b(?:TODO|FIXME)\b",src))
  has_executable=bool(functions or classes)
  if "/migrations/" in p.as_posix():evidence="SCHEMA_MIGRATION_SOURCE"
  elif abstract and stub:evidence="ABSTRACT_INTERFACE_STUB_EXPECTED"
  elif stub:evidence="EXPLICIT_NOT_IMPLEMENTED_OPERATION_REVIEW"
  elif p.name=="__init__.py" and lines<10:evidence="PACKAGE_MARKER"
  elif not has_executable:evidence="CONFIG_CONSTANTS_OR_IMPORTS_ONLY"
  else:evidence="IMPLEMENTATION_SOURCE_PRESENT_NOT_CERTIFIED"
  risk="verify runtime caller/behavior; source is not release proof"
  for n in functions:
   try:
    body=[x for x in n.body if not (isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and isinstance(x.value.value,str))]
    if len(body)<2:continue
    dumped=ast.dump(ast.Module(body=body,type_ignores=[]),include_attributes=False)
    if len(dumped)<300:continue
    clone_signals[hashlib.sha256(dumped.encode()).hexdigest()].append((p.as_posix(),n.name,n.lineno))
   except Exception:continue
 direct=sorted(test_refs[m])
 rows.append({
  "path":p.as_posix(),"owner_group":owner(p),"language":p.suffix.lstrip("."),"loc":lines,
  "classes":len(classes),"top_level_symbols":len(symbols),"symbol_examples":"; ".join(symbols[:6]),
  "direct_source_importers":len(reverse[m]),"direct_test_importers":len(direct),
  "test_reference_examples":"; ".join(direct[:3]),
  "source_evidence":evidence,"notimplemented_raises":stub,"todo_fixme_mentions":todo,
  "functional_certification":"NOT_EVALUATED_PER_MODULE","reuse_or_duplication":"REVIEW_BOUNDARIES_NOT_ASSUMED",
  "notes":risk
 })
out=Path("docs/checkpoints/current/ARCHITECTURE_MODULE_INVENTORY_20261117.csv")
with out.open("w",encoding="utf-8-sig",newline="") as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]))
 w.writeheader();w.writerows(sorted(rows,key=lambda x:x["path"]))
print("INVENTORY",str(out),"ROWS",len(rows),"TEST_MODULES",len(tests),"IMPORTABLE_PY",len(module_by_path))
print("SOURCE_EVIDENCE",dict(collections.Counter(x["source_evidence"] for x in rows)))
print("GROUPS",dict(collections.Counter(x["owner_group"] for x in rows)))
print("TEST_DIRECT_COUNT_BUCKETS",dict(collections.Counter("0" if x["direct_test_importers"]==0 else "1" if x["direct_test_importers"]==1 else "2+" for x in rows)))
print("HIGH_UNIMPLEMENTED",[(x["path"],x["notimplemented_raises"]) for x in rows if x["notimplemented_raises"] and x["source_evidence"]=="EXPLICIT_NOT_IMPLEMENTED_OPERATION_REVIEW"][:50])
clone_groups=[v for v in clone_signals.values() if len(set(p for p,_,_ in v))>=2]
print("EXACT_AST_BODY_DUPLICATE_GROUPS",len(clone_groups))
for group in sorted(clone_groups,key=len,reverse=True)[:15]:print("CLONE",group[:10])
print("TOP_COMPLEX",sorted([(x["loc"],x["path"],x["direct_test_importers"]) for x in rows],reverse=True)[:25])

# Enrichment: clone body equivalence and review queue.
from pathlib import Path
import ast,csv,collections,hashlib
p=Path("docs/checkpoints/current/ARCHITECTURE_MODULE_INVENTORY_20261117.csv")
with p.open(encoding="utf-8-sig",newline="") as f:
 rows=list(csv.DictReader(f))
clones=collections.defaultdict(list)
for row in rows:
 if row["language"]!="py":continue
 path=Path(row["path"])
 tree=ast.parse(path.read_text(encoding="utf-8",errors="replace"))
 for node in ast.walk(tree):
  if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) or node.name.startswith("__"):continue
  body=[x for x in node.body if not(isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and isinstance(x.value.value,str))]
  if len(body)<2:continue
  rep=ast.dump(ast.Module(body=body,type_ignores=[]),include_attributes=False)
  if len(rep)<300:continue
  clones[hashlib.sha256(rep.encode()).hexdigest()].append((row["path"],node.name,node.lineno))
clone_index=collections.defaultdict(list)
for vs in clones.values():
 if len(set(x[0] for x in vs))<2:continue
 for path,name,line in vs:
  others=[x for x in vs if x[0]!=path][:3]
  clone_index[path].append(name+":"+str(line)+"~"+",".join(Path(x[0]).stem for x in others))
p1={
"se/src/runtimes/agent/runtime.py",
"se/src/runtimes/agent/persistence.py",
"se/src/runtimes/agent/task_budget.py",
"se/src/infrastructure/storage/repositories/agent.py",
"se/src/runtimes/capability/runtime.py",
"se/src/runtimes/agent/resolver.py",
"se/src/runtimes/workflow/runtime.py",
"se/src/runtimes/chat/direct.py",
"se/src/main.py",
"se/src/application/container.py",
"cl/src/core/agent_engine.py",
"cl/src/core/client_runtime.py",
"cl/src/ui/bridge.py",
"se/src/runtimes/capability/drivers/agent_driver.py",
"se/src/runtimes/agent/adapters/tool.py"
}
for row in rows:
 path=row["path"]
 if path=="se/src/infrastructure/storage/core/registry.py":
  row["notes"]="BaseDriver.connect/disconnect are intentional interface requirements; DriverRegistry has concrete implementation"
 row["source_sha256_12"]=hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
 row["exact_body_clone_candidates"]=" | ".join(clone_index[path][:5])
 test_n=int(row["direct_test_importers"])
 row["direct_test_traceability"]="DIRECT_IMPORT_IN_TEST_PRESENT" if test_n else "NO_DIRECT_IMPORT_FOUND_NOT_UNTESTED"
 if path in p1:level="P1_BOUNDARY_AND_OWNERSHIP_REVIEW"
 elif row["source_evidence"]=="EXPLICIT_NOT_IMPLEMENTED_OPERATION_REVIEW":level="P2_PROVIDER_OR_INTERFACE_GAP_REVIEW"
 elif row["exact_body_clone_candidates"]:level="P2_DUPLICATE_HELPER_REVIEW"
 elif int(row["loc"])>=350 and test_n==0:level="P2_CALLER_TEST_TRACE_REVIEW"
 elif row["language"]=="js" and int(row["loc"])>=250:level="P2_UI_API_CONTRACT_REVIEW"
 else:level="P3_STATIC_INVENTORY_ONLY"
 row["review_queue"]=level
 if path.startswith(("cl/src/schemas/","se/src/domain/schemas/")) and row["exact_body_clone_candidates"]:
  row["reuse_or_duplication"]="SCHEMA_PARITY_ACROSS_DEPLOYMENT_BOUNDARY"
 elif row["exact_body_clone_candidates"]:
  row["reuse_or_duplication"]="EXACT_AST_HELPER_CLONE_CANDIDATE"
 else:
  row["reuse_or_duplication"]="NO_NONTRIVIAL_EXACT_AST_CLONE_IDENTIFIED"
 row["functional_certification"]="STATIC_SOURCE_AND_TEST_IMPORT_ONLY_NO_RUNTIME_CERTIFICATION"
row_keys=list(rows[0])
with p.open("w",encoding="utf-8-sig",newline="") as f:
 w=csv.DictWriter(f,fieldnames=row_keys,lineterminator="\n")
 w.writeheader()
 w.writerows(rows)
print("ROWS",len(rows),"FIELDS",len(row_keys))
print("REVIEW_QUEUE",dict(collections.Counter(r["review_queue"] for r in rows)))
print("CLONE_FILE_COUNT",sum(bool(r["exact_body_clone_candidates"]) for r in rows))
print("NONTRIVIAL_CLONE_FUNCTION_HASHES",sum(len(set(v[0] for v in vs))>1 for vs in clones.values()))
print("BYTES",p.stat().st_size)
