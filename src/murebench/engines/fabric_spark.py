from .spark import Spark


class FabricSpark(Spark):
    """Spark in a Microsoft Fabric notebook, on the session that Fabric starts."""

    recorded = (
        "spark.native.enabled",
        "spark.synapse.vegas.useCache",
        "spark.executor.cores",
        "spark.executor.memory",
    )
    lakehouse = "/lakehouse/default/"  # where Fabric mounts the default lakehouse

    def start(self):
        raise ValueError("fabric_spark has to run inside a Fabric notebook, with murebench.run")

    def register(self, name: str, location: str, format: str) -> None:
        # Python sees the lakehouse as a mounted folder. Spark takes paths relative to it and reads
        # OneLake directly. Iceberg metadata has full URLs to the mount, so that one stays.
        if format != "iceberg" and not location.startswith("abfss://"):
            if not location.startswith(self.lakehouse):
                raise ValueError(f"{location} is not abfss:// and not in {self.lakehouse}")
            location = location.removeprefix(self.lakehouse)
        super().register(name, location, format)
