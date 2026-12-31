from .spark import Spark

NATIVE = "spark.native.enabled"  # the native execution engine


class FabricSpark(Spark):
    """Spark in Microsoft Fabric, on the session of the notebook or the Spark job."""

    managed = True
    recorded = (
        NATIVE,
        "spark.synapse.vegas.useCache",
        "spark.executor.cores",
        "spark.executor.memory",
        "spark.dynamicAllocation.maxExecutors",
        "spark.driver.cores",
        "spark.driver.memory",
    )
    # Fabric doesn't tell its runtime, but each one has its own Spark version.
    runtimes = {"3.5": "1.3", "4.1": "2.0"}
    lakehouse = "/lakehouse/default/"  # where Fabric mounts the default lakehouse

    def __init__(self, config: dict[str, str] | None = None):
        super().__init__(config)
        self.runtime_version = self.runtimes.get(".".join(self.version.split(".")[:2]))

    def _configure(self) -> None:
        super()._configure()
        # Spark also takes the setting where it does nothing.
        if self.config.get(NATIVE, "").lower() == "true":
            if "GlutenPlugin" not in (self.session.conf.get("spark.plugins", None) or ""):
                self.close()
                raise ValueError(f"{NATIVE} has no effect here, the session has no native engine")

    def start(self):
        raise ValueError("fabric_spark has to run inside Fabric, in a notebook or a Spark job")

    def register(self, name: str, location: str, format: str) -> None:
        # Python sees the lakehouse as a mounted folder. Spark takes paths relative to it and reads
        # OneLake directly. Iceberg metadata has full URLs to the mount, so that one stays.
        if format != "iceberg" and not location.startswith("abfss://"):
            if not location.startswith(self.lakehouse):
                raise ValueError(f"{location} is not abfss:// and not in {self.lakehouse}")
            location = location.removeprefix(self.lakehouse)
        super().register(name, location, format)
