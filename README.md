# mure-bench

Tiny query engine benchmarks.

## Benchmarks

mure-bench supports these benchmarks:

- **TPC-H**: 22 queries
- **TPC-DS**: 99 queries
- **ClickBench**: 43 queries

Each one runs on Parquet, Delta and Iceberg.

## Data generation

TPC-H and TPC-DS data is generated with [tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs), written in Rust. ClickBench data is downloaded from ClickHouse.

```python
from murebench import generate

for benchmark in ["tpch", "tpcds", "clickbench"]:
    for format in ["parquet", "delta", "iceberg"]:
        generate(benchmark, scale=0.01, format=format)
```

The data goes to `~/.murebench/data`.
