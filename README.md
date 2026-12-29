# Bencha

<a href="https://github.com/muredata/bencha/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT"></a>
<a href="https://pypi.org/project/bencha/"><img src="https://img.shields.io/pypi/v/bencha.svg" alt="PyPI"></a>

A benchmarking toolbox for query engines.

| | [TPC-H](https://www.tpc.org/tpch/) | [TPC-DS](https://www.tpc.org/tpcds/) | [ClickBench](https://github.com/ClickHouse/ClickBench) |
|---|---|---|:---:|
| **OSS engines** | | | |
| [chDB](https://github.com/muredata/bencha/blob/main/src/bencha/engines/chdb.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [DataFusion](https://github.com/muredata/bencha/blob/main/src/bencha/engines/datafusion.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [DuckDB](https://github.com/muredata/bencha/blob/main/src/bencha/engines/duckdb.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Polars](https://github.com/muredata/bencha/blob/main/src/bencha/engines/polars.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Quixote](https://github.com/muredata/bencha/blob/main/src/bencha/engines/quixote.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Sail](https://github.com/muredata/bencha/blob/main/src/bencha/engines/sail.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Spark](https://github.com/muredata/bencha/blob/main/src/bencha/engines/spark.py) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| **Vendor engines** | | | |
| [Databricks Spark](https://github.com/muredata/bencha/blob/main/src/bencha/engines/databricks_spark.py) (no Photon) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [EMR Spark](https://github.com/muredata/bencha/blob/main/src/bencha/engines/emr_spark.py) (serverless) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Fabric Spark](https://github.com/muredata/bencha/blob/main/src/bencha/engines/fabric_spark.py) (no NEE) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| **Spark acceleration** | | | |
| [Comet](https://github.com/muredata/bencha/blob/main/src/bencha/engines/comet.py) | - | - | - |
| [Gluten/Velox](https://github.com/muredata/bencha/blob/main/src/bencha/engines/gluten_velox.py) | - | - | - |
| [Databricks Spark](https://docs.databricks.com/aws/en/compute/photon) (Photon) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |
| [Fabric Spark](https://learn.microsoft.com/en-us/fabric/data-engineering/native-execution-engine-overview) (NEE) | ✓ [sf10, 100] | ✓ [sf10, 100] | ✓ |

Notes:

- In `--platform`, use lowercase with underscores, such as `databricks_spark`.
- Tested with snappy Parquet on `abfss://` (`s3://` for EMR, a local disk for Quixote), TPC data from [tpcgen-rs](https://github.com/datafusion-contrib/tpcgen-rs). Pending: Delta, Iceberg, zstd, Spark accelerators and larger scales.

## Usage

```bash
# Create the data in a local folder, s3:// or abfss://, and run on it
bencha generate --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1
bencha run --platform duckdb --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1

# Run each query once for a quick check. The default is the median of 3 runs
bencha run --platform duckdb --benchmark tpch --scale 1 --iterations 1

# Change engine settings
bencha run --platform duckdb --benchmark tpch --scale 1 --config threads=4

# Check the answers against those of another run, at any scale
bencha run --platform polars --benchmark tpch --scale 10 --validation FIRST_ID

# List the results and compare two or more of them
bencha results
bencha compare FIRST_ID SECOND_ID
bencha compare ~/.bencha/results/*-tpch-sf100-*.json

# Draw the totals as bars for a screenshot, or write Markdown to paste
bencha compare FIRST_ID SECOND_ID --style bars
bencha compare FIRST_ID SECOND_ID --style markdown

# Tag the runs for a customer, then compare them all
bencha run --platform duckdb --benchmark tpch --scale 1 --tag acme
bencha compare --tag acme
```

See the [docs](https://github.com/muredata/bencha/blob/main/docs/reference.md) (WIP) for options, paths and credentials.

## Getting started

```bash
uv tool install bencha
bencha run --platform duckdb --benchmark tpch --scale 1
```

```
    1    0.091s  4 rows
    2    0.035s  100 rows
    ...
   22    0.051s  7 rows
total    1.819s  0 failed  (median of 3 runs, 5.5s in all)
22 of 22 answers match the reference
saved duckdb-tpch-sf1-parquet-20261228T174357-6b8b
```
