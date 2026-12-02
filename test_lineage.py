"""All data synthetic; execute only through run_checks.sh."""
import errno
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest

ROOT = Path("/work")
ERROR = b'{"error":"invalid_input","status":"error"}\n'
OK = b'{"diagnostics":[],"status":"ok"}\n'
V = "https://schemas.getdbt.com/dbt/manifest/v12.json"
A, B, C, D = ["model.demo." + n for n in "abcd"]


def guard_canary():
    # Numeric address avoids DNS. Only explicit OS denial counts, never timeout.
    with socket.socket() as sock:
        sock.settimeout(1)
        try:
            sock.connect(("192.0.2.1", 443))
        except OSError as exc:
            if exc.errno not in (errno.ENETUNREACH, errno.EACCES, errno.EPERM):
                raise RuntimeError("outbound denial unproven") from exc
            print("OS outbound canary: denied errno=" + str(exc.errno), flush=True)
        else:
            raise RuntimeError("network guard failed")


def projection(graph):
    return {"metadata": {"dbt_schema_version": V}, "parent_map": graph}


class Checks(unittest.TestCase):
    def invoke(self, raw=None, path="fixture.json"):
        if raw is not None:
            (ROOT / "fixture.json").write_bytes(raw)
        result = subprocess.run([sys.executable, "-I", "-S", "-B", "/work/lineage.py", path],
                                cwd=ROOT, capture_output=True, timeout=5)
        self.assertEqual(result.stderr, b"")
        return result.returncode, result.stdout

    def check(self, graph, diagnostics=()):
        expected = {"diagnostics": list(diagnostics),
                    "status": "findings" if diagnostics else "ok"}
        raw = json.dumps(projection(graph)).encode()
        output = (json.dumps(expected, sort_keys=True, separators=(",", ":")) + "\n").encode()
        self.assertEqual(self.invoke(raw), (int(bool(diagnostics)), output))

    def test_acceptance(self):
        self.check({A: [B], B: []})
        self.check({A: [B]}, [{"code": "missing_parent", "node": A, "parent": B}])
        self.check({A: [B], B: [A]}, [{"code": "cycle", "nodes": [A, B]}])

    def test_components_and_order(self):
        findings = [{"code": "cycle", "nodes": [A, B]},
                    {"code": "cycle", "nodes": [C]},
                    {"code": "missing_parent", "node": A, "parent": D},
                    {"code": "missing_parent", "node": B, "parent": D}]
        self.check({C: [C], B: [A, D], A: [D, B]}, findings)
        one = self.invoke(json.dumps(projection({C: [C], B: [A, D], A: [D, B]})).encode())
        two = self.invoke(json.dumps(projection({A: [B, D], B: [D, A], C: [C]})).encode())
        self.assertEqual(one, two)
        self.check({B: [D], A: [C]}, [
            {"code": "missing_parent", "node": A, "parent": C},
            {"code": "missing_parent", "node": B, "parent": D}])

    def test_invalid(self):
        cases = [b"{", b"\xff", b"[]", b"NaN", b"1e999",
                 b'{"metadata":{},"metadata":{},"parent_map":{}}',
                 b'{"metadata":{"dbt_schema_version":"x","dbt_schema_version":"x"},"parent_map":{}}']
        for graph in (None, [], {A: None}, {A: "x"}, {A: [1]}, {A: [B, B]},
                      {A: ["source.demo.x"]}, {"model.other.x": []},
                      {"model.demo.X": []}, {A: ["https://example.invalid"]}):
            cases.append(json.dumps(projection(graph)).encode())
        cases += [json.dumps({"metadata": {"dbt_schema_version": "v11"}, "parent_map": {}}).encode(),
                  json.dumps({"metadata": None, "parent_map": {}}).encode(),
                  b'{"metadata":{"dbt_schema_version":"' + V.encode() +
                  b'"},"parent_map":{"model.demo.a":[],"model.demo.a":[]}}',
                  b"[" * 2000 + b"]" * 2000]
        for raw in cases:
            with self.subTest(raw=raw[:80]):
                self.assertEqual(self.invoke(raw), (2, ERROR))

    def test_limits(self):
        nodes = ["model.demo.n" + str(i) for i in range(1001)]
        self.check({n: [nodes[i + 1]] if i < 999 else []
                    for i, n in enumerate(nodes[:1000])})
        for graph in ({n: [] for n in nodes},
                      {n: nodes[:6] for n in nodes[:834]}):
            self.assertEqual(self.invoke(json.dumps(projection(graph)).encode()), (2, ERROR))
        # Exactly 5000 edges accepted, including large SCC; 5001 rejected.
        graph = {n: nodes[:5] for n in nodes[:1000]}
        raw = json.dumps(projection(graph)).encode()
        self.check(graph, [{"code": "cycle", "nodes": nodes[:5]}])
        graph[nodes[-2]].append(nodes[6])
        self.assertEqual(self.invoke(json.dumps(projection(graph)).encode()), (2, ERROR))
        raw = json.dumps(projection({})).encode()
        self.assertEqual(self.invoke(raw + b" " * (1048576 - len(raw))), (0, OK))
        self.assertEqual(self.invoke(raw + b" " * (1048577 - len(raw))), (2, ERROR))

    def test_paths(self):
        self.assertEqual(self.invoke(json.dumps(projection({})).encode()), (0, OK))
        (ROOT / "link").symlink_to("/work/fixture.json")
        (ROOT / "dirlink").symlink_to("/work", target_is_directory=True)
        for name in ("../work/fixture.json", "/work/fixture.json", "link",
                     "dirlink/fixture.json", "a/../fixture.json", "C:\\x", "missing"):
            self.assertEqual(self.invoke(path=name), (2, ERROR))
        (ROOT / "nested").mkdir()
        (ROOT / "nested/input.json").write_bytes(json.dumps(projection({})).encode())
        self.assertEqual(self.invoke(path="nested/input.json"), (0, OK))
        os.mkfifo(ROOT / "pipe")
        self.assertEqual(self.invoke(path="pipe"), (2, ERROR))


if __name__ == "__main__":
    os.chdir(ROOT)
    if os.environ != {"PATH": "/usr/bin:/bin", "HOME": "/work/home",
                      "TMPDIR": "/work/tmp", "TEMP": "/work/tmp", "TMP": "/work/tmp",
                      "LC_ALL": "C.UTF-8"}:
        raise RuntimeError("unexpected test environment")
    guard_canary()
    # Verify the namespace boundary in a child as well, before tests.
    child = subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                           "import runpy; runpy.run_path('/work/test_lineage.py')['guard_canary']()"],
                          capture_output=True, timeout=5)
    if child.returncode or b"OS outbound canary: denied" not in child.stdout:
        raise RuntimeError("child network denial unproven")
    print("Child OS outbound canary: denied; chroot confines writes to disposable root", flush=True)
    unittest.main(verbosity=2)
