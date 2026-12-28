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

Storage paths need `pip install "murebench[cloud]"`. Keys never go in the command. murebench uses the credentials of the environment:

- **S3**: the usual AWS ones, such as `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, or a profile.
- **Azure**: `AZURE_STORAGE_ACCOUNT_NAME` and `AZURE_STORAGE_ACCOUNT_KEY` if they are set for that account. Otherwise the identity of the Fabric notebook, or `az login`.
