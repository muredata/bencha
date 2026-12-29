from .spark import Spark


class GlutenVelox(Spark):
    """Placeholder for Spark with Apache Gluten on Velox. It isn't in ENGINES yet.

    https://github.com/apache/gluten
    """

    def __init__(self, config: dict[str, str] | None = None):
        # Without this it would run plain Spark under the name of Gluten.
        raise NotImplementedError("gluten_velox is not implemented yet")
