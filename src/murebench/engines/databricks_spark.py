import os

from .spark import Spark


class DatabricksSpark(Spark):
    """Spark in a Databricks notebook, on the session that Databricks starts.

    The data has to be in a volume. Its path, /Volumes/..., is the same for Python and Spark.
    """

    recorded = (
        "spark.databricks.clusterUsageTags.runtimeEngine",  # PHOTON or STANDARD
        "spark.databricks.workerNodeTypeId",
        "spark.databricks.clusterUsageTags.clusterWorkers",
    )

    def __init__(self):
        # Such as 18.0, or client.6.10 on serverless, which has no cluster settings to record.
        runtime = os.environ.get("DATABRICKS_RUNTIME_VERSION", "")
        if runtime.startswith("client."):
            self.recorded = ()
        super().__init__()
        self.version = f"{self.version} (runtime {runtime})"

    def start(self):
        raise ValueError("databricks_spark has to run inside a Databricks notebook")
