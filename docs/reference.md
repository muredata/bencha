# Reference

## Install

DuckDB is included. Extras for the rest: `chdb`, `datafusion`, `polars`, `spark`, `sail`, `quixote`, `cloud` (for `s3://` and `abfss://`) or `all`. Combine them with commas:

```bash
uv tool install "bencha[polars,cloud]"
```

`s3://`, `abfss://` and Iceberg need Python 3.14 or earlier, because PyIceberg has no package for 3.15 yet. For them, add `--python 3.14` to the command.

## Engines

`fabric_spark`, `databricks_spark` and `emr_spark` run on their platform, as a Spark job. [spark_job.py](../examples/spark_job.py) is the script for all three and explains how to submit it. `fabric_spark` and `databricks_spark` also run in a notebook.

## Data

`--format` is `parquet` (default), `delta` or `iceberg`. `databricks_spark` doesn't read `iceberg`. `datafusion` only reads `parquet`, and `quixote` only reads `parquet`, from a local or mounted folder.

[tpcgen-cli](https://github.com/datafusion-contrib/tpcgen-rs) generates TPC-H and TPC-DS at any `--scale`. ClickBench is downloaded from ClickHouse in full.

`--data` chooses where the tables go, and later runs reuse them:

| Where | Path |
|---|---|
| Local | `./data/tpch_sf1` |
| Fabric notebook | `/lakehouse/default/Tables/tpch_sf1` or `/lakehouse/default/Files/tpch_sf1` |
| Fabric notebook or job | `abfss://workspace@onelake.dfs.fabric.microsoft.com/name.Lakehouse/Files/tpch_sf1` |
| Databricks | `/Volumes/main/bench/tpch_sf1` |
| Azure | `abfss://container@account.dfs.core.windows.net/tpch_sf1` |
| Amazon S3 | `s3://bucket/tpch_sf1` |

TPC-H and TPC-DS have options for the Parquet files. Give `run` the same ones to use that data:

| Option | Meaning | Default |
|---|---|---|
| `--row-group-mb` | Size of the row groups before compression | 128 |
| `--files` | Files per table | Files of about 128 MB |
| `--compression` | `snappy` or `zstd` | `snappy` |

```bash
bencha generate --benchmark tpch --scale 100 --row-group-mb 256 --files 16 --compression zstd
```

## Engine settings

`--config` takes `name=value`, or a JSON file or URL. Repeat it to add more. The last value wins:

```bash
bencha run --platform duckdb --benchmark tpch --config threads=4 --config memory_limit=8GB
bencha run --platform spark --benchmark tpch --config spark.json --config spark.driver.memory=28g
```

In a notebook, it is a dictionary or the path of the file:

```python
bencha.run("fabric_spark", "tpch", config={"spark.sql.shuffle.partitions": 16})
```

- **DuckDB**: its [configuration options](https://duckdb.org/docs/stable/configuration/overview)
- **chDB**: the [settings of a ClickHouse session](https://clickhouse.com/docs/operations/settings/settings), and `tmp_path` for the folder of its temporary files, such as `tmp_path=/mnt/tmp`. The default is the temporary folder of the system, which can be a small disk. chDB only reads Parquet for now, and `abfss://` needs an account key or the managed identity of an Azure VM.
- **Spark**: any Spark setting. `spark` gets 60% of the machine's memory by default, between 4 and 31 GB.
- **Fabric, Databricks and EMR**: only what a running session can change, and it is put back after the run. Set the rest, such as executor memory, where the session starts. In Fabric, `spark.native.enabled=true` or `false` turns the native execution engine on or off, whatever the environment has. Databricks sets Photon in the cluster, so it can't be a setting here.
- **Sail**: its own settings, such as `execution.batch_size`, not those of Spark
- **DataFusion**: its [settings](https://datafusion.apache.org/user-guide/configs.html) by their full name, such as `datafusion.execution.target_partitions` or `datafusion.runtime.memory_limit`
- **Quixote**: `cpu_threads`, `memory_limit`, `query_memory_limit` and the other options of its `Runtime`. Sizes are in `MiB` or `GiB`. A query gets three quarters of `memory_limit` by default.
- **Polars**: none

## Results

Each query runs 3 times, and its time is the median. The total adds up those medians, so the run itself takes about three times as long. `--iterations` changes the number of runs, such as `--iterations 1` for a quick check.

The first iteration can be slower, because it reads the data from the disk and the others find it in memory. Data that was just generated is in memory too. `--drop-cache` empties that cache once before the first query. It needs Linux, and root or `sudo` without a password. It isn't for Fabric, Databricks and EMR.

Each run saves a JSON file with the times, versions and settings, without the values that look like secrets. It also has the folder of the data, without the name of the bucket or the storage account, and the processor and memory of the machine. On an Azure VM, it has its size, region and image. It goes to `~/.bencha/results`, or to the folder, `s3://` or `abfss://` path in `--output`:

```bash
bencha run --platform duckdb --benchmark tpch --output ./results
bencha results ./results
```

`--tag` labels a run, for example with the name of a customer. The tags are only inside the JSON file, not in its name. `results` and `compare` take `--tag` to use only those runs. Repeat it to need several tags:

```bash
bencha run --platform duckdb --benchmark tpch --tag acme --tag no-photon
bencha results --tag acme
bencha compare --tag acme --tag no-photon
```

At scale 1, and for TPC-H also at 10 and 100, `run` checks the answers of the last iteration against a [reference](../src/bencha/benchmarks/reference.json) and marks the queries that differ. It can't check 78 of TPC-DS, where engines round differently, or 9 queries of ClickBench, where ties allow several right answers. `--validation false` skips the check.

At other scales, give `--validation` the id, path or URL of another result, or the start of one, to check against the answers of that run:

```bash
bencha run --platform polars --benchmark tpch --scale 100 --validation duckdb-tpch-sf100
```

Queries that failed in that run can't be checked. A difference doesn't tell which engine is right, and in some queries of TPC-DS and ClickBench both can be.

`compare` takes the id, path or URL of two or more results of the same benchmark and scale, or the start of one if only one result matches. It also takes a folder, `s3://` and `abfss://` included, and compares every result in it:

```bash
bencha compare FIRST_ID SECOND_ID
bencha compare ~/.bencha/results/*-tpch-sf100-*.json
bencha compare ./results/tpch_sf100/
```

It shows:

- the times of each query, and which run was faster and by how much
- the versions and settings that differ
- the queries that returned different row counts or values

With three or more results, each one is a column:

```
A  duckdb      1.5.0    tpch sf100 parquet
B  polars      2.2.0    tpch sf100 parquet
C  datafusion  56.0.0   tpch sf100 parquet

query         A         B         C   fastest
    1    2.100s    3.400s    8.900s   A
    2    0.800s    0.600s    2.700s   B        different values: C
total    2.900s    4.000s   11.600s   A
          1.00x     1.38x     4.00x
```

- `fastest` names several runs if they tie, and none if the query failed in any run.
- The last row is how many times slower each total is than the best.
- After a query, the note names the runs whose row count or values are unlike most of the others.

`--style` changes how it looks:

- `table`: the default, above.
- `bars`: only the totals, the fastest first and in orange. It fits in a screenshot.
- `markdown`: the whole table, to paste in a pull request or a post.

```bash
bencha compare ./results/ --style bars
```

```
tpch sf0.1 parquet

polars      █████████████         0.493s  1.00x
duckdb      ████████████████      0.607s  1.23x
datafusion  ████████████████████  0.743s  1.51x

The total covers the 22 queries that every run finished.
```

A run with failed queries, or with answers unlike most of the others, says how many after its bar. Without a terminal, or with `NO_COLOR` set, there is no color.

## Credentials

For `s3://` and `abfss://`, Bencha uses `aws configure`, `aws login`, `az login`, the managed identity of an Azure VM or environment variables:

- **S3**: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`
- **Azure**: `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`
