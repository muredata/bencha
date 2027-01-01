import os
import re

from .spark import Spark

JAVA = "spark.driver.extraJavaOptions"


class DatabricksSpark(Spark):
    """Spark in Databricks, on the session of the notebook or the job.

    The data has to be in a volume. Its path, /Volumes/..., is the same for Python and Spark.
    """

    managed = True
    recorded = (
        "spark.databricks.clusterUsageTags.runtimeEngine",  # PHOTON or STANDARD
        "spark.databricks.workerNodeTypeId",
        "spark.databricks.clusterUsageTags.clusterWorkers",
    )

    def __init__(self, config: dict[str, str] | None = None):
        # Such as 18.0, or client.6.10 on serverless, which has no cluster settings to record.
        runtime = os.environ.get("DATABRICKS_RUNTIME_VERSION", "")
        if runtime.startswith("client."):
            self.recorded = ()
        super().__init__(config)
        self.runtime_version = runtime or None
        if self.recorded:
            # Spark adds a long list of its own. These are the ones that can change the times, such
            # as ReservedCodeCacheSize. Without Photon, a long run fills the default code cache.
            options = re.findall(r"-XX:\S+", self.session.conf.get(JAVA, None) or "")
            own = "-XX:+IgnoreUnrecognizedVMOptions"
            self.settings[JAVA] = " ".join(o for o in options if o != own) or None

    def reader(self, format: str) -> str | None:
        # Databricks has its own Delta, tied to the runtime, but reports it as delta-spark 1.1.0.
        return None

    def start(self):
        raise ValueError("databricks_spark has to run inside Databricks, in a notebook or a job")
