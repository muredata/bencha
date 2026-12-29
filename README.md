# murebench

<a href="https://github.com/muredata/murebench/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT"></a>

A tiny benchmarking toolbox for query engines.

| | [TPC-H](https://www.tpc.org/tpch/) | [TPC-DS](https://www.tpc.org/tpcds/) | [ClickBench](https://github.com/ClickHouse/ClickBench) |
|---|---|---|:---:|
| **OSS engines** | | | |
| [chDB](https://github.com/muredata/murebench/blob/main/src/murebench/engines/chdb.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [DataFusion](https://github.com/muredata/murebench/blob/main/src/murebench/engines/datafusion.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [DuckDB](https://github.com/muredata/murebench/blob/main/src/murebench/engines/duckdb.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Polars](https://github.com/muredata/murebench/blob/main/src/murebench/engines/polars.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Quixote](https://github.com/muredata/murebench/blob/main/src/murebench/engines/quixote.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Sail](https://github.com/muredata/murebench/blob/main/src/murebench/engines/sail.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Spark](https://github.com/muredata/murebench/blob/main/src/murebench/engines/spark.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| **Vendor engines** | | | |
| [Databricks Spark](https://github.com/muredata/murebench/blob/main/src/murebench/engines/databricks_spark.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [EMR Spark](https://github.com/muredata/murebench/blob/main/src/murebench/engines/emr_spark.py) (serverless) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [Fabric Spark](https://github.com/muredata/murebench/blob/main/src/murebench/engines/fabric_spark.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |

Notes:

- In `--platform`, use lowercase with underscores, such as `databricks_spark`.
- Tested with snappy Parquet on `abfss://` (`s3://` for EMR, a local disk for Quixote), TPC data from [tpcgen-rs](https://github.com/datafusion-contrib/tpcgen-rs). Pending: Delta, Iceberg, zstd, Spark accelerators and larger scales.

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

See the [docs](https://github.com/muredata/murebench/blob/main/docs/reference.md) (WIP) for options, paths and credentials.

## Getting started

```bash
pip install "murebench[duckdb] @ git+https://github.com/muredata/murebench"
murebench run --platform duckdb --benchmark tpch --scale 1
```

```
    1    0.091s  4 rows
    2    0.035s  100 rows
    ...
   22    0.051s  7 rows
total    1.819s  0 failed
22 of 22 answers match the reference
saved duckdb-tpch-sf1-parquet-20261228T174357-6b8b
```
