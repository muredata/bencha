"""Runs murebench as a Spark job. It takes the same arguments as the murebench command.

Fabric: create an environment with the Spark pool to use, add this library as YAML and publish it:

    dependencies:
      - pip:
        - murebench[cloud] @ git+https://github.com/muredata/murebench

Then create a Spark Job Definition with this file, a lakehouse, the environment and the arguments.
A job doesn't mount the lakehouse, so use its URL, abfss://...@onelake.dfs.fabric.microsoft.com/...:

    run --platform fabric_spark --benchmark tpch --data abfss://.../tpch_sf1
        --output abfss://.../results

Parquet works there. Delta doesn't yet, because delta-rs refuses the certificate of OneLake.

Databricks: create a job with a Python script task on a cluster:

    Source              Git provider, https://github.com/muredata/murebench, branch main
    Path                examples/spark_job.py
    Dependent library   PyPI, git+https://github.com/muredata/murebench
    Parameters          ["run", "--platform", "databricks_spark", "--benchmark", "tpch",
                         "--data", "/Volumes/main/bench/tpch_sf1",
                         "--output", "/Volumes/main/bench/results"]

EMR: put murebench and its dependencies in an archive, for the Python and processor of the job:

    pip install --target deps --platform manylinux_2_28_aarch64 --python-version 3.11 \\
        --only-binary :all: s3fs murebench-*.whl
    tar -czf deps.tar.gz -C deps .

Upload the archive and this script to S3, and submit the job to EMR Serverless with:

    entryPoint             s3://bucket/spark_job.py
    entryPointArguments    run --platform emr_spark --benchmark tpch --data s3://bucket/tpch_sf1
                           --output s3://bucket/results
    sparkSubmitParameters  --conf spark.archives=s3://bucket/deps.tar.gz#deps

For Delta and Iceberg, add the jars that EMR has in /usr/share/aws to spark.jars.
"""

import sys

sys.path.insert(0, "deps")  # the EMR archive

from pyspark.sql import SparkSession  # noqa: E402

from murebench.cli import main  # noqa: E402

SparkSession.builder.getOrCreate()
if code := main():
    sys.exit(code)  # Databricks also takes sys.exit(0) as a failure.
