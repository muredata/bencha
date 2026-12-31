from .spark import Spark


class EmrSpark(Spark):
    """Spark in an Amazon EMR job, on the session that the job script opens."""

    managed = True
    recorded = (
        "spark.executor.cores",
        "spark.executor.memory",
        "spark.dynamicAllocation.maxExecutors",
    )

    def __init__(self, config: dict[str, str] | None = None):
        super().__init__(config)
        self.runtime_version = self.session.conf.get("spark.emr.releaseLabel", None)

    def start(self):
        raise ValueError("emr_spark has to run inside an EMR job, as in examples/spark_job.py")
