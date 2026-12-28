# murebench

Tiny query engine benchmarks.

## Benchmarks

- **TPC-H**: 22 queries
- **TPC-DS**: 99 queries
- **ClickBench**: 43 queries

Each one runs on Parquet, Delta and Iceberg, except Iceberg on Databricks.

## Engines

| Engine | TPC-H | TPC-DS | ClickBench |
|---|---|---|---|
| `duckdb` | ✓ [sf10] | | |
| `polars` | ✓ [sf10] | | |
| `spark` | ✓ [sf10] | | |
| `sail` | ✓ [sf10] | | |
| `fabric_spark` | ✓ [sf10] | | |
| `databricks_spark` | ✓ [sf10] | | |
| `emr_spark` | | | |

`fabric_spark` and `databricks_spark` run inside a notebook, and `emr_spark` inside [an EMR job](examples/emr_job.py).

## Usage

```bash
# Create the data in a local folder, s3:// or abfss://, and run on it
murebench generate --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1
murebench run --platform duckdb --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1

# Change engine settings
murebench run --platform duckdb --benchmark tpch --scale 1 --config threads=4

# List the results and compare two of them
murebench results
murebench compare FIRST_ID SECOND_ID
```

The [reference](docs/reference.md) has all the options, paths and credentials.

## Getting started

```bash
pip install "murebench[duckdb] @ git+https://github.com/muredata/murebench"
murebench run --platform duckdb --benchmark tpch --scale 1
```

The first run creates the data. Then it prints the time of each query and saves the result:

```
    1    0.091s  4 rows
    2    0.035s  100 rows
    ...
   22    0.051s  7 rows
total    1.819s  0 failed
saved duckdb-tpch-sf1-parquet-20261228T174357-6b8b
```
