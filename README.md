# murebench

A tiny benchmarking toolbox for query engines.

### Benchmarks

- **[TPC-H](https://www.tpc.org/tpch/)**: 22 queries, data from [tpcgen-rs](https://github.com/datafusion-contrib/tpcgen-rs)
- **[TPC-DS](https://www.tpc.org/tpcds/)**: 99 queries, data from [tpcgen-rs](https://github.com/datafusion-contrib/tpcgen-rs)
- **[ClickBench](https://github.com/ClickHouse/ClickBench)**: 43 queries

### Engines

| Engine | TPC-H | TPC-DS | ClickBench |
|---|---|---|---|
| [`duckdb`](https://github.com/duckdb/duckdb) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`polars`](https://github.com/pola-rs/polars) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`spark`](https://github.com/apache/spark) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`sail`](https://github.com/lakehq/sail) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`fabric_spark`](https://learn.microsoft.com/en-us/fabric/data-engineering/runtime) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`databricks_spark`](https://docs.databricks.com/aws/en/release-notes/runtime/) | ✓ [sf10] | ✓ [sf10] | ✓ |
| [`emr_spark`](https://docs.aws.amazon.com/emr/latest/EMR-Serverless-UserGuide/emr-serverless.html) | ✓ [sf10] | ✓ [sf10] | ✓ |

Note: tested with snappy Parquet. Pending: Delta, Iceberg, zstd and larger scales.

### Usage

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
saved duckdb-tpch-sf1-parquet-20261228T174357-6b8b
```

## License

The code is under the [MIT license](https://github.com/muredata/murebench/blob/main/LICENSE). The TPC-H and TPC-DS queries are under the [TPC license](https://github.com/muredata/murebench/blob/main/src/murebench/benchmarks/sql/EULA.txt), see the [notice](https://github.com/muredata/murebench/blob/main/src/murebench/benchmarks/sql/NOTICE.txt).
