import json
from pathlib import Path

from .results import RunResult


def load(benchmark: str, scale: float) -> dict[int, str]:
    """Return the digest of the right answer by query number, or nothing without a reference.

    All the benchmarks have one at scale 1, and TPC-H and TPC-DS also at 10 and 100. At scale 1 they
    come from DuckDB, for TPC-H at the others from DataFusion, and the other engines agree. For
    TPC-DS at 10 and 100 they are the answers that every engine gave.

    Some queries are missing because more than one answer is right: those of ClickBench with ties at
    their limit, and 78 of TPC-DS, where engines round halves differently. At scale 10 and 100,
    TPC-DS also lacks 65, with ties at its limit, and 49 and 98, where the rounding of a ratio
    changes a rank or a digit. At 100 it lacks 7, 26 and 54 too, where the engines don't agree.
    """
    file = Path(__file__).with_name("benchmarks") / "reference.json"
    name = benchmark if scale == 1 else f"{benchmark}-sf{scale:g}"
    digests = json.loads(file.read_text(encoding="utf-8")).get(name, {})
    return {int(number): digest for number, digest in digests.items()}


def from_result(result: RunResult, benchmark: str, scale: float) -> dict[int, str]:
    """Return the digest of the answers of another run by query number, for any scale."""
    if (result.benchmark, result.scale) != (benchmark, scale):
        raise ValueError(
            f"{result.id} can't validate {benchmark} at scale {scale:g}, "
            f"it is {result.benchmark} at scale {result.scale:g}"
        )
    return {q.query: q.digest for q in result.queries if q.error is None and q.digest}
