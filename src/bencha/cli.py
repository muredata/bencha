import argparse
import sys

from .benchmarks import BENCHMARKS
from .comparison import compare
from .config import parse_config
from .datagen import COMPRESSIONS, FORMATS, generate
from .engines import ENGINES
from .results import QueryResult, RunResult, load_result, saved_results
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
    runs.set_defaults(command=_run)

    make = commands.add_parser("generate", parents=[data], help="create the data only")
    make.set_defaults(command=_generate)

    comparing = commands.add_parser("compare", help="compare two results")
    comparing.add_argument("first", help="result id, path or URL, or the start of one")
    comparing.add_argument("second")
    comparing.set_defaults(command=_compare)

    results = commands.add_parser("results", help="list saved results")
    results.add_argument("output", nargs="?", help="folder or URL given to run --output")
    results.set_defaults(command=_results)
    return parser


def _numbers(text: str) -> list[int]:
    return [int(part) for part in text.split(",")]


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
    if result.scale != 1:
        return "answers not checked, only scale 1 has a reference"
    checked = [q.correct for q in result.queries if q.correct is not None]
    text = f"{sum(checked)} of {len(checked)} answers match the reference"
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
    first, second = load_result(args.first), load_result(args.second)
    comparison = compare(first, second)
    print(f"A: {first.id}\nB: {second.id}\n")
    for name, (a, b) in comparison.versions.items():
        print(f"different {name.replace('_', ' ')}: A {a or 'unknown'}, B {b or 'unknown'}")
    for name, (a, b) in comparison.config.items():
        print(f"different {name}: A {a or 'default'}, B {b or 'default'}")
    if comparison.versions or comparison.config:
        print()
    print(f"{'query':>5} {'A':>9} {'B':>9}   faster")
    for row in comparison.queries:
        note = ""
        if row.same_rows is False:
            note = "  different row counts"
        elif row.same_values is False:
            note = "  different values"
        print(_line(row.query, row.first, row.second) + note)
    print(_line("total", comparison.first_total, comparison.second_total))
    print(f"\nThe total covers the {comparison.compared} queries that both runs finished.")
    if any(row.same_values is False for row in comparison.queries):
        print("Different values can be fine: engines round halves and pick tied rows differently.")
    if any(row.same_rows and row.same_values is None for row in comparison.queries):
        print("Some values were not compared, because an older result doesn't have them.")
    return 0


def _line(label, a: float | None, b: float | None) -> str:
    cells = [f"{s:>8.3f}s" if s is not None else f"{'failed':>9}" for s in (a, b)]
    return f"{label:>5} {cells[0]} {cells[1]}   {_faster(a, b)}"


def _faster(a: float | None, b: float | None) -> str:
    if not a or not b:
        return "-"
    factor = f"{max(a, b) / min(a, b):.2f}x"
    if factor == "1.00x":
        return "same"
    return f"{'A' if a < b else 'B'} {factor}"


def _results(args) -> int:
    for path in saved_results(args.output):
        try:
            result = load_result(path)
        except ValueError as error:
            print(f"bencha: {error}", file=sys.stderr)
            continue
        name = path if args.output else result.id
        print(f"{result.total_seconds:>9.3f}s  {result.failed:>2} failed  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
