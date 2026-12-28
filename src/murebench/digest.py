import hashlib
from decimal import Decimal


def digest(answers: list[list[tuple]]) -> str:
    """Summarise the rows of each answer, so that engines with the same values get the same text.

    The order of the rows doesn't count, because engines can return ties in any order.
    """
    plain = [sorted(str([_plain(value) for value in row]) for row in rows) for rows in answers]
    return hashlib.sha256(str(plain).encode()).hexdigest()[:16]


def _plain(value) -> str:
    # Engines return decimals or floats for the same column, and some cut averages and ratios after
    # a few decimals. With 5 digits and at most 2 decimals, those differences are gone.
    if isinstance(value, float | Decimal):
        return f"{round(float(value), 2) + 0.0:.5g}"  # Adding zero turns -0.0 into 0.0.
    return str(value)
