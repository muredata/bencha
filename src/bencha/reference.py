import json
from pathlib import Path

from .results import RunResult


def load(benchmark: str, scale: float) -> dict[int, str]:
    """Return the digest of the right answer by query number, which only scale 1 has.

    They come from DuckDB, and the other engines agree. Some queries are missing because more than
    one answer is right: those of ClickBench with ties at their limit, and 78 of TPC-DS, where
    engines round halves differently.
    """
    if scale != 1:
        return {}
    file = Path(__file__).with_name("benchmarks") / "reference.json"
    digests = json.loads(file.read_text(encoding="utf-8"))[benchmark]
    return {int(number): digest for number, digest in digests.items()}


def from_result(result: RunResult, benchmark: str, scale: float) -> dict[int, str]:
    """Return the digest of the answers of another run by query number, for any scale."""
    if (result.benchmark, result.scale) != (benchmark, scale):
        raise ValueError(
            f"{result.id} can't validate {benchmark} at scale {scale:g}, "
            f"it is {result.benchmark} at scale {result.scale:g}"
        )
    return {q.query: q.digest for q in result.queries if q.error is None and q.digest}
