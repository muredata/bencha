# Reference

## Install

Extras: `duckdb`, `polars`, `spark`, `sail`, `cloud` (for `s3://` and `abfss://`) or `all`. Combine them with commas:

```bash
pip install "murebench[duckdb,cloud] @ git+https://github.com/muredata/murebench"
```

## Data

[tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs), written in Rust, generates TPC-H and TPC-DS. ClickBench is downloaded from ClickHouse, always in full.

`--data` chooses where the tables go, and later runs reuse them:

| Where | Path |
|---|---|
| Local | `./data/tpch_sf1` |
| Microsoft Fabric | `/lakehouse/default/Tables/tpch_sf1` or `/lakehouse/default/Files/tpch_sf1` |
| Databricks | `/Volumes/main/bench/tpch_sf1` |
| Azure or OneLake | `abfss://container@account.dfs.core.windows.net/tpch_sf1` |
| Amazon S3 | `s3://bucket/tpch_sf1` |

TPC-H and TPC-DS have options for the Parquet files. Give `run` the same ones to use that data:

| Option | Meaning | Default |
|---|---|---|
| `--row-group-mb` | Size of the row groups before compression | 128 |
| `--files` | Files per table | Files of about 128 MB |
| `--compression` | `snappy` or `zstd` | `snappy` |

```bash
murebench generate --benchmark tpch --scale 100 --row-group-mb 256 --files 16 --compression zstd
```

## Engine settings

`--config` takes `name=value`, or a JSON file or URL. Repeat it to add more. The last value wins:

```bash
murebench run --platform duckdb --benchmark tpch --config threads=4 --config memory_limit=8GB
murebench run --platform spark --benchmark tpch --config spark.json --config spark.driver.memory=28g
```

In a notebook, it is a dictionary or the path of the file:

```python
murebench.run("fabric_spark", "tpch", config={"spark.sql.shuffle.partitions": 16})
```

- **DuckDB**: its [configuration options](https://duckdb.org/docs/stable/configuration/overview)
- **Spark**: any Spark setting. `spark` gets 60% of the machine's memory by default, between 4 and 31 GB.
- **Fabric, Databricks and EMR**: only what a running session can change, and it is put back after the run. Set the rest, such as executor memory, where the session starts.
- **Sail**: its own settings, such as `execution.batch_size`, not those of Spark
- **Polars**: none

Spark and Sail can ignore a misspelled name without an error.

## Results

Each run saves a JSON file with the times, versions and settings, without the values that look like secrets. It goes to `~/.murebench/results`, or to the folder, `s3://` or `abfss://` path in `--output`:

```bash
murebench run --platform duckdb --benchmark tpch --output ./results
murebench results ./results
```

`compare` takes the id, path or URL of two results, or the start of one if only one result matches. It shows:

- the times of each query
- the versions and settings that differ
- the queries that returned different row counts or values

Different values mean that two engines disagree, not which one is right. Values are compared with 5 digits and at most 2 decimals, and whole numbers in full.

## Credentials

For `s3://` and `abfss://`, murebench uses `aws configure`, `aws login`, `az login` or environment variables:

- **S3**: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`
- **Azure**: `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`

On an Azure VM, it also uses the managed identity.

`spark` downloads the Hadoop connector for `s3://` (about 600 MB) or `abfss://` the first time.
