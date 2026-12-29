import argparse
import sys
from collections import defaultdict
from collections.abc import Iterator
from itertools import islice
from string import ascii_uppercase

from .benchmarks import BENCHMARKS
from .comparison import QueryComparison, compare
from .config import parse_config
from .datagen import COMPRESSIONS, FORMATS, generate
from .engines import ENGINES
from .results import QueryResult, RunResult, is_folder, load_result, saved_results
from .runner import run


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.command(args)
    except (ValueError, ImportError, OSError) as error:
        hint = ""
        if isinstance(error, ImportError) and getattr(args, "platform", None):
            hint = f'\nTry: pip install "bencha[{args.platform}]"'
        print(f"bencha: {error}{hint}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bencha", description="Tiny query engine benchmarks")
    commands = parser.add_subparsers(required=True)

    data = argparse.ArgumentParser(add_help=False)
    data.add_argument("--benchmark", required=True, choices=BENCHMARKS)
    data.add_argument("--scale", type=float, default=1, help="TPC only, 1 is about 1 GB (default)")
    data.add_argument("--format", default="parquet", choices=FORMATS)
    data.add_argument("--data", help="folder or URL for the tables, such as s3://bucket/tpch")
    data.add_argument(
        "--row-group-mb", type=int, help="TPC only, Parquet row group size (default 128)"
    )
    data.add_argument("--files", type=int, help="TPC only, files per table (default by size)")
    data.add_argument("--compression", choices=COMPRESSIONS, help="TPC only (default snappy)")

    runs = commands.add_parser("run", parents=[data], help="run a benchmark")
    runs.add_argument("--platform", required=True, choices=ENGINES)
    runs.add_argument("--queries", type=_numbers, help="for example 1,3,6 (default all)")
    runs.add_argument(
        "--iterations", type=int, default=3, help="runs per query, the median counts (default 3)"
    )
    runs.add_argument("--output", help="folder or URL for the result, such as s3://bucket/results")
    runs.add_argument(
        "--config",
        action="append",
        default=[],
        help="engine setting as name=value, or a JSON file or URL with several, can be repeated",
    )
    runs.add_argument(
        "--validation",
        type=_validation,
        default=True,
        help="true checks the last answer of each query (default), false doesn't, and the id, path "
        "or URL of a result checks against that run",
    )
    _add_tag(runs, "label to find the run by, such as a customer, can be repeated")
    runs.set_defaults(command=_run)

    make = commands.add_parser("generate", parents=[data], help="create the data only")
    make.set_defaults(command=_generate)

    comparing = commands.add_parser("compare", help="compare two or more results")
    comparing.add_argument(
        "results",
        nargs="*",
        help="result id, path or URL, the start of one, or a folder of results",
    )
    _add_tag(comparing, "only runs with this tag, from all saved results if none are given")
    comparing.set_defaults(command=_compare)

    results = commands.add_parser("results", help="list saved results")
    results.add_argument("output", nargs="?", help="folder or URL given to run --output")
    _add_tag(results, "only runs with this tag, can be repeated to need several")
    results.set_defaults(command=_results)
    return parser


def _add_tag(parser: argparse.ArgumentParser, help: str) -> None:
    parser.add_argument("--tag", dest="tags", metavar="TAG", action="append", default=[], help=help)


def _numbers(text: str) -> list[int]:
    return [int(part) for part in text.split(",")]


def _validation(text: str) -> bool | str:
    return {"true": True, "false": False}.get(text.lower(), text)


def _run(args) -> int:
    def show(query: QueryResult) -> None:
        if query.error:
            print(f"{query.query:>5}    failed  {query.error.splitlines()[0][:100]}")
        else:
            note = "  different from the reference" if query.correct is False else ""
            print(f"{query.query:>5} {query.seconds:>8.3f}s  {query.rows} rows{note}")
        sys.stdout.flush()

    result = run(
        args.platform,
        args.benchmark,
        args.scale,
        args.format,
        args.queries,
        args.iterations,
        on_query=show,
        output=args.output,
        data=args.data,
        row_group_mb=args.row_group_mb,
        files=args.files,
        compression=args.compression,
        config=parse_config(args.config),
        validation=args.validation,
        tags=args.tags,
    )
    print(f"total {result.total_seconds:>8.3f}s  {result.failed} failed{_repeats(result)}")
    print(_answers(result))
    saved = f"{args.output.rstrip('/')}/{result.id}.json" if args.output else result.id
    print(f"saved {saved}")
    return 1 if result.failed else 0


def _repeats(result: RunResult) -> str:
    if result.iterations == 1:
        return ""
    # Like the total, without the failed queries.
    seconds = sum(sum(q.times) for q in result.queries if q.error is None)
    return f"  (median of {result.iterations} runs, {seconds:.1f}s in all)"


def _answers(result: RunResult) -> str:
    if not result.validation:
        return "answers not checked"
    other = isinstance(result.validation, str)
    if result.scale != 1 and not other:
        return "answers not checked, only scale 1 has a reference"
    checked = [q.correct for q in result.queries if q.correct is not None]
    source = result.validation if other else "the reference"
    text = f"{sum(checked)} of {len(checked)} answers match {source}"
    unchecked = len(result.queries) - result.failed - len(checked)
    return f"{text}, {unchecked} can't be checked" if unchecked else text


def _generate(args) -> int:
    tables = generate(
        args.benchmark,
        args.scale,
        args.format,
        args.data,
        args.row_group_mb,
        args.files,
        args.compression,
    )
    for name, location in tables.items():
        print(f"{name}\t{location}")
    return 0


def _compare(args) -> int:
    if args.tags and not args.results:
        runs = [run for _, run in _load_saved()]
    else:
        paths = []
        for name in args.results:
            paths += saved_results(name) if is_folder(name) else [name]
        runs = [load_result(path) for path in paths]
    runs = [run for run in runs if _has_tags(run, args.tags)]
    if len(runs) < 2:
        raise ValueError(f"compare needs two or more results, but found {len(runs)}")
    try:
        comparison = compare(*runs)
    except ValueError as error:
        hint = ". Add another --tag or give the results to choose from" if args.tags else ""
        raise ValueError(f"{error}{hint}") from error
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

    every = "both runs" if two else "every run"
    print(f"\nThe total covers the {comparison.compared} queries that {every} finished.")
    if any(row.same_values is False for row in comparison.queries):
        print("Different values can be fine: engines round halves and pick tied rows differently.")
    if any(row.same_rows and row.same_values is None for row in comparison.queries):
        print("Some values were not compared, because an older result doesn't have them.")
    return 0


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
    runs = defaultdict(list)
    for i, value in values.items():
        runs[value].append(names[i])
    return ", ".join(f"{' '.join(found)} {value or missing}" for value, found in runs.items())


def _note(row: QueryComparison, names: list[str]) -> str:
    if len(names) == 2:
        if row.same_rows is False:
            return "different row counts"
        return "different values" if row.same_values is False else ""
    notes = {"different row counts": row.other_rows, "different values": row.other_values}
    return ", ".join(
        f"{t}: {' '.join(names[i] for i in runs)}" for t, runs in notes.items() if runs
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


def _results(args) -> int:
    for path, result in _load_saved(args.output):
        if _has_tags(result, args.tags):
            name = path if args.output else result.id
            tags = f"  {', '.join(result.tags)}" if result.tags else ""
            print(f"{result.total_seconds:>9.3f}s  {result.failed:>2} failed  {name}{tags}")
    return 0


def _load_saved(output: str | None = None) -> Iterator[tuple[str, RunResult]]:
    for path in saved_results(output):
        try:
            yield path, load_result(path)
        except ValueError as error:
            print(f"bencha: {error}", file=sys.stderr)


def _has_tags(result: RunResult, tags: list[str]) -> bool:
    return set(tags) <= set(result.tags)


if __name__ == "__main__":
    sys.exit(main())
