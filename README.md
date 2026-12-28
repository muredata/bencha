# murebench

Tiny query engine benchmarks.

## Benchmarks

murebench supports these benchmarks:

- **TPC-H**: 22 queries
- **TPC-DS**: 99 queries
- **ClickBench**: 43 queries

Each one runs on Parquet, Delta and Iceberg.

## Engines

| Engine | TPC-H | TPC-DS | ClickBench |
|---|---|---|---|
| `duckdb` | | | |
| `polars` | | | |
| `spark` | | | |
| `sail` | | | |
| `fabric_spark` | | | |
| `databricks_spark` | | | |
| `emr_spark` | | | |

## Data generation

TPC-H and TPC-DS data is generated with [tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs), written in Rust. ClickBench data is downloaded from ClickHouse, always in full, so `--scale` is ignored.

```bash
murebench generate --benchmark tpch --scale 1 --format parquet
murebench generate --benchmark tpcds --scale 1 --format delta
murebench generate --benchmark clickbench --format iceberg
```

`--data` takes a folder, local or mounted, or a storage path. Later runs with the same `--data` reuse the tables.

```bash
# Local folder
murebench generate --benchmark tpch --scale 1 --format delta --data ./data/tpch_sf1

# Microsoft Fabric lakehouse, as tables
murebench generate --benchmark tpch --scale 1 --format delta --data /lakehouse/default/Tables/tpch_sf1

# Microsoft Fabric lakehouse, as files
murebench generate --benchmark tpch --scale 1 --format parquet --data /lakehouse/default/Files/tpch_sf1

# Azure Data Lake Storage or OneLake
murebench generate --benchmark tpch --scale 1 --format delta --data abfss://container@account.dfs.core.windows.net/tpch_sf1

# Amazon S3
murebench generate --benchmark tpch --scale 1 --format delta --data s3://bucket/tpch_sf1
```

## Credentials

For `s3://` and `abfss://`, murebench uses `aws configure`, `aws login`, `az login` or environment variables.

Supported environment variables:

- **S3**: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`
- **Azure**: `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`

## Output

Each run prints the time of every query and saves a JSON file in `~/.murebench/results`. `--output` saves it in another folder, or in an `s3://` or `abfss://` path.

The JSON also has the versions of the engine, its platform (such as the Fabric runtime), the table format and the library that reads it. `compare` says which ones differ.

```bash
murebench run --platform duckdb --benchmark tpch --scale 1 --output ./results

# List the results and compare two of them
murebench results ./results
murebench compare ./results/first.json ./results/second.json
```

## Getting started

```bash
pip install "murebench[duckdb] @ git+https://github.com/muredata/murebench"
murebench run --platform duckdb --benchmark tpch --scale 1
```

The first run creates the data. Extras: `duckdb`, `polars`, `spark`, `sail`, `cloud` (for `s3://` and `abfss://`) or `all`.
