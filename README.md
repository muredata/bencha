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
| `spark` | | | |
| `sail` | ✓ [sf10] | | |
| `fabric_spark` | ✓ [sf10] | | |
| `databricks_spark` | | | |
| `emr_spark` | | | |

`fabric_spark`, `databricks_spark` and `emr_spark` run inside their platform, as a job with [spark_job.py](examples/spark_job.py). The first two also run in a notebook.

## Data generation

[tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs), written in Rust, generates TPC-H and TPC-DS. ClickBench is downloaded from ClickHouse, always in full.

```bash
murebench generate --benchmark tpch --scale 1 --format parquet
murebench generate --benchmark tpcds --scale 1 --format delta --data ./data/tpcds_sf1
murebench generate --benchmark clickbench --format iceberg
murebench generate --benchmark tpch --scale 100 --row-group-mb 256 --files 16 --compression zstd
```

These options are for TPC-H and TPC-DS. Give `run` the same ones to use that data:

- `--row-group-mb`: size of the Parquet row groups before compression (default 128)
- `--files`: files per table (by default, each table is split into files of about 128 MB)
- `--compression`: `snappy` (default) or `zstd`

`--data` chooses where the tables go, and later runs reuse them:

- **Local**: `./data/tpch_sf1`
- **Microsoft Fabric**: `/lakehouse/default/Tables/tpch_sf1` or `/lakehouse/default/Files/tpch_sf1` in a notebook, and the OneLake URL in a job
- **Databricks**: `/Volumes/main/bench/tpch_sf1`
- **Azure**: `abfss://container@account.dfs.core.windows.net/tpch_sf1`
- **OneLake**: `abfss://workspace@onelake.dfs.fabric.microsoft.com/name.Lakehouse/Files/tpch_sf1`
- **Amazon S3**: `s3://bucket/tpch_sf1`

## Engine settings

`--config` passes settings to the engine. Repeat it to add more, as `name=value` or as a JSON file or URL. The last value wins:

```bash
murebench run --platform duckdb --benchmark tpch --config threads=4 --config memory_limit=8GB
murebench run --platform spark --benchmark tpch --config spark.json --config spark.driver.memory=28g
```

In Python, it is a dictionary or the path of the file:

```python
murebench.run("fabric_spark", "tpch", config={"spark.sql.shuffle.partitions": 16})
```

- **DuckDB**: its [configuration options](https://duckdb.org/docs/stable/configuration/overview)
- **Spark**: any Spark setting. `spark` gets 60% of the machine's memory by default, between 4 and 31 GB.
- **Fabric, Databricks and EMR**: only what a running session can change, and it is put back after the run. Set the rest, such as executor memory, where the session starts.
- **Sail**: its own settings, such as `execution.batch_size`, not those of Spark
- **Polars**: none

The result keeps the settings, without the values that look like secrets, and `compare` tells which ones differ. Spark and Sail can ignore a misspelled name without an error.

## Output

Each run prints the time of every query and saves a JSON file with the times and versions. It goes to `~/.murebench/results`, or to the folder, `s3://` or `abfss://` path in `--output`.

```bash
murebench run --platform duckdb --benchmark tpch --scale 1 --output ./results
murebench results ./results
murebench compare ./results/first.json ./results/second.json
```

`compare` also tells which queries returned different row counts or values. It shows that two engines disagree, not which one is right. Values are compared with 5 digits and at most 2 decimals, and whole numbers in full.

## Credentials

For `s3://` and `abfss://`, murebench uses `aws configure`, `aws login`, `az login` or environment variables:

- **S3**: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`
- **Azure**: `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`

On an Azure VM, it also uses the managed identity.

`spark` downloads the Hadoop connector for `s3://` (about 600 MB) or `abfss://` the first time.

## Getting started

```bash
pip install "murebench[duckdb] @ git+https://github.com/muredata/murebench"
murebench run --platform duckdb --benchmark tpch --scale 1
```

The first run creates the data. Extras: `duckdb`, `polars`, `spark`, `sail`, `cloud` (for `s3://` and `abfss://`) or `all`.
