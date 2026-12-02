"""Synthetic model-only manifest projection preflight; no dbt dependency."""
import json
import os
from pathlib import Path
import re
import stat
import sys

VERSION = "https://schemas.getdbt.com/dbt/manifest/v12.json"
ID = re.compile(r"model\.demo\.[a-z][a-z0-9_]*\Z")
LIMIT = 1024 * 1024


def invalid():
    raise ValueError("invalid_input")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            invalid()
        result[key] = value
    return result


def read_fixture(name):
    # Traverse using directory descriptors: no symlink following or TOCTOU gap.
    path = Path(name)
    if (not name or path.is_absolute() or "\\" in name or ":" in name
            or any(p in ("", ".", "..") for p in name.split("/"))):
        invalid()
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        invalid()  # Fail closed on platforms without safe descriptor traversal.
    directory = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(path.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                invalid()
            raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            invalid()
        return raw
    finally:
        os.close(directory)


def analyze(raw):
    if len(raw) > LIMIT:
        invalid()
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: invalid())
    if not isinstance(data, dict) or set(data) != {"metadata", "parent_map"}:
        invalid()
    metadata = data["metadata"]
    if (not isinstance(metadata, dict) or set(metadata) != {"dbt_schema_version"}
            or metadata["dbt_schema_version"] != VERSION):
        invalid()
    graph = data["parent_map"]
    if not isinstance(graph, dict) or len(graph) > 1000:
        invalid()
    edges = 0
    for node, parents in graph.items():
        if not ID.fullmatch(node) or not isinstance(parents, list):
            invalid()
        if any(not isinstance(p, str) or not ID.fullmatch(p) for p in parents):
            invalid()
        if len(parents) != len(set(parents)):
            invalid()
        edges += len(parents)
        if edges > 5000:
            invalid()
    diagnostics = [{"code": "missing_parent", "node": n, "parent": p}
                   for n, parents in graph.items() for p in parents if p not in graph]
    # Iterative Kosaraju: supports the full 1000-node limit without recursion.
    adjacency = {n: sorted(p for p in parents if p in graph)
                 for n, parents in graph.items()}
    reverse = {n: [] for n in graph}
    for node, parents in adjacency.items():
        for parent in parents:
            reverse[parent].append(node)
    seen, order = set(), []
    for node in sorted(graph):
        if node in seen:
            continue
        seen.add(node)
        stack = [(node, iter(adjacency[node]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                order.append(current)
                stack.pop()
            elif child not in seen:
                seen.add(child)
                stack.append((child, iter(adjacency[child])))
    seen.clear()
    for node in reversed(order):
        if node in seen:
            continue
        component, pending = [], [node]
        seen.add(node)
        while pending:
            current = pending.pop()
            component.append(current)
            for child in reverse[current]:
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
        if len(component) > 1 or node in adjacency[node]:
            diagnostics.append({"code": "cycle", "nodes": sorted(component)})
    diagnostics.sort(key=lambda d: (d["code"], d.get("node", ""),
                                    d.get("parent", ""), tuple(d.get("nodes", []))))
    return {"diagnostics": diagnostics, "status": "findings" if diagnostics else "ok"}


def main(args):
    try:
        if len(args) != 1:
            invalid()
        result = analyze(read_fixture(args[0]))
        code = int(bool(result["diagnostics"]))
    except (ValueError, OSError, UnicodeError, RecursionError, OverflowError):
        result, code = {"error": "invalid_input", "status": "error"}, 2
    sys.stdout.buffer.write((json.dumps(result, sort_keys=True, separators=(",", ":"))
                             + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
