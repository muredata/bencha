from .spark import Spark


class Comet(Spark):
    """Placeholder for Spark with Apache DataFusion Comet. It isn't in ENGINES yet.

    https://github.com/apache/datafusion-comet
    """

    def __init__(self, config: dict[str, str] | None = None):
        # Without this it would run plain Spark under the name of Comet.
        raise NotImplementedError("comet is not implemented yet")
