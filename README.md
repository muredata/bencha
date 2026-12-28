# mure-bench

Tiny query engine benchmarks. Run TPC-H, TPC-DS and ClickBench on DuckDB, Polars and Spark with
one command.

```bash
git clone https://github.com/muredata/mure-bench && cd mure-bench
pip install -e ".[duckdb,polars]"

murebench run --platform duckdb --benchmark tpch --scale 1
murebench run --platform polars --benchmark tpch --scale 1
murebench results
murebench compare duckdb-tpch polars-tpch
```

For Spark, install the `spark` extra and Java 17 or later.

## Commands

| Command | What it does |
|---|---|
| `murebench run` | Creates the data if needed, runs the queries and saves a JSON result |
| `murebench generate` | Creates the data only |
| `murebench results` | Lists saved results |
| `murebench compare A B` | Compares two results, by id, start of an id, or file |

`run` options:

- `--platform`: `duckdb`, `polars` or `spark`
- `--benchmark`: `tpch`, `tpcds` or `clickbench`
- `--scale`: 1 is about 1 GB of raw data for TPC. ClickBench has one size, and a scale below 1
  uses that share of its 100 files, so 0.01 is 1 million rows.
- `--format`: `parquet`, `delta` or `iceberg`
- `--queries`: for example `1,3,6`
- `--iterations`: runs per query, 3 by default. The reported time is the median.

From Python:

```python
import murebench

result = murebench.run("duckdb", "tpch", scale=1, format="delta")
print(result.total_seconds)
```

## How it works

- **Data:** [tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs) generates TPC data, using
  Arrow in Rust. ClickBench data is downloaded, about 14 GB at scale 1, and its dates, times and
  text get their real types.
- **Formats:** Delta and Iceberg tables point at the same Parquet files, so every format reads the
  same data.
- **Queries:** they are downloaded from pinned versions of DuckDB and ClickBench, then translated to
  each engine with [SQLGlot](https://github.com/tobymao/sqlglot).
- **Timing:** a query time covers planning, execution and fetching the full answer. Generating data
  and registering tables is not included.

Files go to `~/.murebench`. Set `MUREBENCH_HOME` to use another folder. Iceberg metadata holds
absolute paths, so generate the data again if you move it. Set `MUREBENCH_SPARK_MEMORY` to change
Spark's memory from `4g`. The first Delta or Iceberg run downloads the DuckDB extension or the Spark
packages.

## Code layout

```
src/murebench/
  benchmarks/   one file per benchmark: its queries
  datagen/      creates the data: TPC, ClickBench, and the Delta and Iceberg metadata
  engines/      one file per engine: how to register a table and run a query
  queries.py    translates queries to each engine
  runner.py     runs a benchmark
  results.py    saves, loads and compares results
  cli.py        the murebench command
```

Each folder has a `base.py` with the class to subclass, and lists its implementations in
`__init__.py`. A new engine goes in `engines/`. A new benchmark goes in `benchmarks/` and `datagen/`.

## Licences and results

This repository contains no benchmark queries or data. ClickBench is published under
CC BY-NC-SA 4.0, and TPC-H and TPC-DS are trademarks of the
[TPC](https://www.tpc.org). Results from this tool are not audited TPC results and can't be compared
with them.

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest
```
