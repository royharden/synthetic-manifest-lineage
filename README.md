# Synthetic Manifest Lineage
An offline Python CLI that checks a small, synthetic model dependency graph for missing parents and cycles. It accepts a model-only projection derived from the dbt manifest v12 format. It has no third-party dependencies and does not run dbt or connect to a warehouse.

## Try it
On Linux with Python 3, save this as `fixture.json` in the current directory.

```json
{
  "metadata": {"dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json"},
  "parent_map": {"model.demo.orders": ["model.demo.customers"], "model.demo.customers": []}
}
```

Run `python3 -I -S -B lineage.py fixture.json` from the checkout. The example returns `{"diagnostics":[],"status":"ok"}`. Exit codes are 0 for a clean graph, 1 for findings, and 2 for invalid input.

The input accepts only `metadata.dbt_schema_version` and `parent_map`. Map keys define the complete model universe and IDs must match `model.demo.[a-z][a-z0-9_]*`. The tool rejects duplicate keys and edges. It accepts up to 1 MiB, 1,000 nodes and 5,000 edges. Each cyclic strongly connected component is reported once, including self-loops. Output is sorted and deterministic.

Use only synthetic fixtures. Fixture paths must be relative, and the CLI requires directory-descriptor operations and no-follow opens. Native Windows does not support this file-reading mode. The projection cannot validate full manifests or assess cross-resource lineage.

## Tests
Run `sh ./run_checks.sh` from the checkout on a Linux host with Python 3, user and network namespaces, chroot, and standard system utilities. The launcher creates a disposable test root and checks outbound denial before running the synthetic tests.

## Provenance
The standalone study references [dbt Labs' October source snapshot](https://github.com/dbt-labs/dbt/tree/e9f2bf8c525808d5a82d908bf2ab87681aa5c58a) (Apache-2.0 upstream). It uses the independently hosted [v12 schema](https://schemas.getdbt.com/dbt/manifest/v12.json) and [artifact documentation](https://docs.getdbt.com/reference/artifacts/manifest-json) as format references. Those resources are independent of the pinned snapshot. This study includes original code and synthetic examples.
