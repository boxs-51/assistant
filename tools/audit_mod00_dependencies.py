"""MOD-00 read-only import/owner evidence for Agent-Capability-Persistence.

Rebuild the two checked-in CSV inventories from tracked Python source.
Run at repository root with venv/Scripts/python.exe -B tools/audit_mod00_dependencies.py.
These are static import and ownership hypotheses, NOT runtime call or authority proof.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/checkpoints/current"
OUT_EDGES = DOC / "MOD00_AGENT_CAPABILITY_PERSISTENCE_EDGES_20261117.csv"
OUT_NODES = DOC / "MOD00_AGENT_CAPABILITY_PERSISTENCE_NODES_20261117.csv"


def owner(module: str) -> str:
    if module == "se.src.runtimes.agent":
        return "AE_AGENT_CORE"
    if module.startswith("se.src.runtimes.agent."):
        area = module.removeprefix("se.src.runtimes.agent.")
        if area.startswith("contracts."):
            return "AE_CONTRACTS"
        if area.startswith("adapters."):
            return "AE_ADAPTER"
        if area.startswith("tool_execution."):
            return "AE_TOOL_COORDINATOR"
        if area == "persistence":
            return "AE_DURABLE_STORE"
        if area == "task_budget":
            return "AE_TASK_BUDGET"
        if area in {"coordinator", "resolver", "selection"}:
            return "AE_CONTROL_SELECTION"
        return "AE_AGENT_CORE"
    if module.startswith("se.src.runtimes.capability."):
        area = module.removeprefix("se.src.runtimes.capability.")
        if area.startswith("contracts."):
            return "CAP_CONTRACTS"
        if area.startswith("drivers."):
            return "CAP_DRIVER"
        if area in {"invocation", "reconciliation", "runtime"}:
            return "CAP_INVOCATION"
        return "CAP_REGISTRY_POLICY"
    if module == "se.src.infrastructure.storage.repositories.agent":
        return "SQL_AGENT_REPOSITORY"
    if module == "se.src.infrastructure.storage.repositories.capability_invocations":
        return "SQL_CAPABILITY_REPOSITORY"
    if module == "se.src.infrastructure.storage.models.sql.agent":
        return "SQL_AGENT_MODELS"
    if module.startswith("se.src.infrastructure.storage.models.sql.agent."):
        return "SQL_AGENT_MODELS"
    if module.startswith("se.src.infrastructure.storage.models.sql.capability."):
        return "SQL_CAPABILITY_MODELS"
    if module.startswith("se.src.infrastructure.storage.core."):
        return "SQL_UOW_INFRA"
    if module.startswith("se.src.infrastructure.storage."):
        return "SQL_SHARED_INFRA"
    if module.startswith("se.src.transport.gateway."):
        return "GATEWAY_AUTH_TRANSPORT"
    if module.startswith("se.src.runtimes.workflow."):
        return "WORKFLOW_ROUTER"
    if module.startswith("se.src.provider.") or module.startswith("se.src.runtimes.provider."):
        return "PROVIDER_EXTERNAL_OWNER"
    if module.startswith("se.src.application.user_"):
        return "UBQ_EXTERNAL_OWNER"
    if module.startswith("se.src.context.") or module.startswith("se.src.runtimes.context."):
        return "CTX_EXTERNAL_OWNER"
    if module.startswith("cl.src."):
        return "CLIENT_EXTERNAL_OWNER"
    if module.startswith("se.src."):
        return "SERVER_OTHER"
    return "OTHER"


def is_core_scope(module: str) -> bool:
    return (
        (module == "se.src.runtimes.agent" or module.startswith(("se.src.runtimes.agent.", "se.src.runtimes.capability.")))
        or module in {
            "se.src.infrastructure.storage.repositories.agent",
            "se.src.infrastructure.storage.repositories.capability_invocations",
            "se.src.infrastructure.storage.core.unit_of_work",
            "se.src.infrastructure.storage.core.manager",
        }
        or module == "se.src.infrastructure.storage.models.sql.agent"
        or module.startswith(
            ("se.src.infrastructure.storage.models.sql.agent.",
             "se.src.infrastructure.storage.models.sql.capability.")
        )
    )


def module_for_path(path: Path) -> str:
    name = path.relative_to(ROOT).with_suffix("").as_posix().replace("/", ".")
    return name[:-9] if name.endswith(".__init__") else name


def import_targets(source: str, tree: ast.AST, known: set[str], packages: set[str]):
    package = source if source in packages else source.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in known:
                    yield node.lineno, alias.name, "import"
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                count = node.level - 1
                base = ".".join(parts[:len(parts) - count]) if count else package
                if node.module:
                    base += "." + node.module
            else:
                base = node.module or ""
            matches = set()
            for alias in node.names:
                candidate = base + "." + alias.name if base else alias.name
                if candidate in known:
                    matches.add(candidate)
                elif base in known:
                    matches.add(base)
            for matched in sorted(matches):
                yield node.lineno, matched, "from"


def collect():
    tracked = subprocess.check_output(
        ["git", "ls-files", "--", "se/src", "cl/src"], cwd=ROOT,
        text=True, encoding="utf-8",
    ).splitlines()
    paths = [
        ROOT / name for name in tracked
        if name.endswith(".py") and (ROOT / name).is_file()
    ]
    index = {module_for_path(path): path for path in paths}
    known = set(index)
    packages = {mod for mod, path in index.items() if path.name == "__init__.py"}
    core = {module for module in known if is_core_scope(module)}
    edges = []
    neighbours = set(core)
    parse_errors = []
    for source, path in sorted(index.items()):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeError) as exc:
            parse_errors.append((source, str(exc)))
            continue
        for lineno, target, syntax in import_targets(source, tree, known, packages):
            if source == target or not (source in core or target in core):
                continue
            from_owner, to_owner = owner(source), owner(target)
            edges.append({
                "from_module": source, "from_path": path.relative_to(ROOT).as_posix(),
                "line": lineno, "to_module": target,
                "to_path": index[target].relative_to(ROOT).as_posix(),
                "from_owner": from_owner, "to_owner": to_owner,
                "import_style": syntax,
                "boundary": "CROSS_OWNER" if from_owner != to_owner else "SAME_OWNER",
                "from_core_scope": str(source in core).lower(),
                "to_core_scope": str(target in core).lower(),
                "evidence": "AST_STATIC_IMPORT_NOT_RUNTIME_CALL",
            })
            neighbours.add(source)
            neighbours.add(target)
    if parse_errors:
        raise RuntimeError("Unparseable source modules: " + repr(parse_errors))
    nodes = [{
        "module": module,
        "path": index[module].relative_to(ROOT).as_posix(),
        "owner_as_is": owner(module),
        "graph_role": "TARGET_SCOPE" if module in core else "EXTERNAL_NEIGHBOUR",
        "sha256": hashlib.sha256(index[module].read_bytes()).hexdigest(),
        "loc": len(index[module].read_text(encoding="utf-8").splitlines()),
        "ownership_certification": "AS_IS_IMPLEMENTATION_PROJECTION_NOT_OWNER_SIGNOFF",
    } for module in sorted(neighbours)]
    return edges, nodes


def write_csv(path: Path, rows: list[dict], columns: list[str]):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    edges, nodes = collect()
    edges.sort(key=lambda x: (x["from_path"], x["line"], x["to_path"]))
    write_csv(OUT_EDGES, edges, list(edges[0]))
    write_csv(OUT_NODES, nodes, list(nodes[0]))
    print("MOD00_STATIC_GRAPH", {
        "nodes": len(nodes),
        "target_nodes": sum(x["graph_role"] == "TARGET_SCOPE" for x in nodes),
        "edges": len(edges),
        "cross_owner_edges": sum(x["boundary"] == "CROSS_OWNER" for x in edges),
        "by_owner": dict(Counter(x["owner_as_is"] for x in nodes)),
    })
    for path in (OUT_NODES, OUT_EDGES):
        print("EVIDENCE_CSV", path.relative_to(ROOT).as_posix(),
              "SHA256", hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
