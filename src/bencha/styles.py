"""How compare prints its result."""

import os
import sys
from collections import defaultdict
from itertools import islice
from string import ascii_uppercase

from .comparison import Comparison, QueryComparison
from .results import RunResult

ORANGE = "\033[38;5;202m"  # The closest to the brand in 256 colors, which more terminals have.
RESET = "\033[0m"
BAR_WIDTH = 20


def _table(runs: list[RunResult], comparison: Comparison) -> None:
    two = len(runs) == 2
    names = _names(len(runs))
    print(f"A: {runs[0].id}\nB: {runs[1].id}\n" if two else f"{_legend(names, runs)}\n")
    for name, values in comparison.version_runs.items():
        print(f"different {name.replace('_', ' ')}: {_by_value(names, values, 'unknown')}")
    for name, values in comparison.config_runs.items():
        print(f"different {name}: {_by_value(names, values, 'default')}")
    if comparison.version_runs or comparison.config_runs:
        print()

    winner = _faster if two else _fastest
    print(_line("query", [f"{n:>9}" for n in names], "faster" if two else "fastest"))
    for row in comparison.queries:
        note = _note(row, names)
        won = winner(row.seconds, names)
        print(_line(row.query, _times(row.seconds), f"{won:<{0 if two else 7}}  {note}".rstrip()))
    totals = comparison.totals
    print(_line("total", _times(totals), winner(totals, names)))
    if not two and min(totals):
        print(_line("", [f"{total / min(totals):>8.2f}x" for total in totals]))

    print()
    _print_notes(comparison, len(runs))


def _bars(runs: list[RunResult], comparison: Comparison) -> None:
    labels = _labels(runs)
    totals = comparison.totals
    best, worst = min(totals), max(totals)
    times = [f"{total:.3f}s" for total in totals]
    label_width, time_width = max(map(len, labels)), max(map(len, times))
    block, color = _block(), _has_color()
    print(f"{_title(runs)}\n")
    for i in sorted(range(len(runs)), key=totals.__getitem__):
        # Without a query that all finished, there is no total to draw.
        factor = f"{totals[i] / best:.2f}x" if best else "-"
        bar = block * max(1, round(totals[i] / worst * BAR_WIDTH)) if best else ""
        bar = f"{bar:<{BAR_WIDTH}}"
        if color and factor == "1.00x":
            bar = f"{ORANGE}{bar}{RESET}"
        line = f"{labels[i]:<{label_width}}  {bar}  {times[i]:>{time_width}}  {factor:>5}"
        print(f"{line}  {_problems(i, comparison)}".rstrip())
    print()
    for line in _differences(labels, runs, comparison):
        print(line)
    different = [str(row.query) for row in comparison.queries if _is_different(row)]
    if different:
        print(f"different answers in queries: {', '.join(different)}")
    _print_notes(comparison, len(runs))


def _markdown(runs: list[RunResult], comparison: Comparison) -> None:
    labels = _labels(runs, version=True)
    notes = [_note(row, labels, ", ") for row in comparison.queries]
    end = [""] if any(notes) else []
    print(f"**{_title(runs)}**\n")
    print(_markdown_row(["query", *labels, *end]))
    print(_markdown_row(["---:"] * (len(runs) + 1) + ["---"] * len(end)))
    for row, note in zip(comparison.queries, notes, strict=True):
        print(
            _markdown_row([str(row.query), *_bold_fastest(row.seconds), *([note] if end else [])])
        )
    totals = comparison.totals
    print(_markdown_row(["total", *_bold_fastest(totals), *end]))
    if min(totals):
        print(_markdown_row(["", *(f"{total / min(totals):.2f}x" for total in totals), *end]))
    print()
    differences = _differences(labels, runs, comparison)
    for line in differences:
        print(f"- {line}")
    if differences:
        print()
    _print_notes(comparison, len(runs))


STYLES = {"table": _table, "bars": _bars, "markdown": _markdown}


def _print_notes(comparison: Comparison, count: int) -> None:
    every = "both runs" if count == 2 else "every run"
    print(f"The total covers the {comparison.compared} queries that {every} finished.")
    if any(row.same_values is False for row in comparison.queries):
        print("Different values can be fine: engines round halves and pick tied rows differently.")
    if any(row.same_rows and row.same_values is None for row in comparison.queries):
        print("Some values were not compared, because an older result doesn't have them.")


def _title(runs: list[RunResult]) -> str:
    title = f"{runs[0].benchmark} sf{runs[0].scale:g}"
    return title if _formats_differ(runs) else f"{title} {runs[0].format}"


def _formats_differ(runs: list[RunResult]) -> bool:
    return len({run.format for run in runs}) > 1


def _labels(runs: list[RunResult], version: bool = False) -> list[str]:
    """Name each run by its engine and as little else as tells them apart."""
    labels = [run.platform for run in runs]
    if version:
        labels = [f"{label} {run.engine_version}" for label, run in zip(labels, runs, strict=True)]
    if _formats_differ(runs):
        labels = [f"{label} {run.format}" for label, run in zip(labels, runs, strict=True)]
    if len(set(labels)) == len(labels):
        return labels
    return [run.id for run in runs] if version else _labels(runs, version=True)


def _differences(labels: list[str], runs: list[RunResult], comparison: Comparison) -> list[str]:
    by_id = labels == [run.id for run in runs]
    found = [
        (name.replace("_", " "), values, "unknown")
        for name, values in comparison.version_runs.items()
        if by_id or name != "engine_version"  # The other labels have it.
    ]
    found += [(name, values, "default") for name, values in comparison.config_runs.items()]
    lines = []
    for name, values, missing in found:
        groups = _group(labels, values).items()
        text = ", ".join(f"{value or missing} ({', '.join(who)})" for value, who in groups)
        lines.append(f"different {name}: {text}")
    return lines


def _is_different(row: QueryComparison) -> bool:
    return row.same_rows is False or row.same_values is False


def _problems(run: int, comparison: Comparison) -> str:
    failed = sum(row.seconds[run] is None for row in comparison.queries)
    different = sum(run in row.other_rows + row.other_values for row in comparison.queries)
    problems = [f"{failed} failed"] if failed else []
    # With two runs, nothing tells which of them is the odd one.
    if different and len(comparison.totals) > 2:
        problems.append(f"{different} different")
    return ", ".join(problems)


def _block() -> str:
    try:
        "█".encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:  # Such as a pipe on Windows.
        return "#"
    return "█"


def _has_color() -> bool:
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    # The old Windows console prints the codes instead.
    return sys.stdout.isatty() and (os.name != "nt" or "WT_SESSION" in os.environ)


def _markdown_row(cells: list[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _bold_fastest(seconds: list[float | None]) -> list[str]:
    fastest = _fastest(seconds, [str(i) for i in range(len(seconds))]).split()
    cells = [cell.strip() for cell in _times(seconds)]
    return [f"**{cell}**" if str(i) in fastest else cell for i, cell in enumerate(cells)]


def _names(count: int) -> list[str]:
    """Name the runs like the columns of a spreadsheet: A to Z, then AA, AB and so on."""
    pairs = (a + b for a in ["", *ascii_uppercase] for b in ascii_uppercase)
    return list(islice(pairs, count))


def _legend(names: list[str], runs: list[RunResult]) -> str:
    platform = max(len(run.platform) for run in runs)
    version = max(len(run.engine_version) for run in runs)
    lines = [
        f"{run.platform:<{platform}}  {run.engine_version:<{version}}"
        f"   {run.benchmark} sf{run.scale:g} {run.format}"
        for run in runs
    ]
    if len(set(lines)) < len(lines):  # Only the id tells those runs apart.
        lines = [f"{line}   {run.id}" for line, run in zip(lines, runs, strict=True)]
    return "\n".join(
        f"{name:<{len(names[-1])}}  {line}" for name, line in zip(names, lines, strict=True)
    )


def _by_value(names: list[str], values: dict[int, object], missing: str) -> str:
    groups = _group(names, values)
    return ", ".join(f"{' '.join(found)} {value or missing}" for value, found in groups.items())


def _group(names: list[str], values: dict[int, object]) -> dict[object, list[str]]:
    runs = defaultdict(list)
    for i, value in values.items():
        runs[value].append(names[i])
    return runs


def _note(row: QueryComparison, names: list[str], separator: str = " ") -> str:
    if len(names) == 2:
        if row.same_rows is False:
            return "different row counts"
        return "different values" if row.same_values is False else ""
    notes = {"different row counts": row.other_rows, "different values": row.other_values}
    return ", ".join(
        f"{t}: {separator.join(names[i] for i in runs)}" for t, runs in notes.items() if runs
    )


def _line(label, cells: list[str], end: str = "") -> str:
    return f"{label:>5} {' '.join(cells)}   {end}".rstrip()


def _times(seconds: list[float | None]) -> list[str]:
    return [f"{s:>8.3f}s" if s is not None else f"{'failed':>9}" for s in seconds]


def _faster(seconds: list[float | None], names: list[str]) -> str:
    fastest = _fastest(seconds, names)
    if fastest == "-":
        return "-"
    return "same" if " " in fastest else f"{fastest} {max(seconds) / min(seconds):.2f}x"


def _fastest(seconds: list[float | None], names: list[str]) -> str:
    """Name the fastest run, or all that are as fast to two decimals of the factor."""
    if not all(seconds):
        return "-"
    best = min(seconds)
    return " ".join(n for n, s in zip(names, seconds, strict=True) if f"{s / best:.2f}" == "1.00")
