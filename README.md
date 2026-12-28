# mure-bench

Tiny query engine benchmarks.

## Benchmarks

mure-bench supports these benchmarks:

- **TPC-H**: 22 queries
- **TPC-DS**: 99 queries
- **ClickBench**: 43 queries

Each one runs on Parquet, Delta and Iceberg.

## Data generation

TPC-H and TPC-DS data is generated with [tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs), written in Rust. ClickBench data is downloaded from ClickHouse, always in full, so `--scale` is ignored.

```bash
murebench generate --benchmark tpch --scale 1 --format parquet
murebench generate --benchmark tpcds --scale 1 --format delta
murebench generate --benchmark clickbench --format iceberg
```

`--data` takes a local or mounted folder:

```bash
# Local folder
murebench generate --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1

# Microsoft Fabric lakehouse, as tables
murebench generate --benchmark tpch --scale 1 --format delta --data /lakehouse/default/Tables/tpch_sf1

# Microsoft Fabric lakehouse, as files
murebench generate --benchmark tpch --scale 1 --format parquet --data /lakehouse/default/Files/tpch_sf1
```
