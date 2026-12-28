"""The script of an EMR job. It takes the same arguments as the murebench command.

Put murebench and its dependencies in an archive, for the Python and processor of the job:

    pip install --target deps --platform manylinux_2_28_aarch64 --python-version 3.11 \\
        --only-binary :all: s3fs murebench-*.whl
    tar -czf deps.tar.gz -C deps .

Upload the archive and this script to S3, and submit the job to EMR Serverless with:

    entryPoint             s3://bucket/emr_job.py
    entryPointArguments    run --platform emr_spark --benchmark tpch --data s3://bucket/tpch_sf1
                           --output s3://bucket/results
    sparkSubmitParameters  --conf spark.archives=s3://bucket/deps.tar.gz#deps

For Delta and Iceberg, add the jars that EMR has in /usr/share/aws to spark.jars.
"""

import sys

sys.path.insert(0, "deps")

from pyspark.sql import SparkSession  # noqa: E402

from murebench.cli import main  # noqa: E402

SparkSession.builder.getOrCreate()
if code := main():
    sys.exit(code)  # Databricks also takes sys.exit(0) as a failure.
