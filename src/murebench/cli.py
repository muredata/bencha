import argparse
import sys

from . import runner
from .benchmarks import BENCHMARKS
from .datagen import FORMATS, generate
from .engines import ENGINES
from .paths import home


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.command(args)
    except (ValueError, ImportError) as error:
        hint = ""
        if isinstance(error, ImportError) and getattr(args, "platform", None):
            hint = f'\nTry: pip install "murebench[{args.platform}]"'
        print(f"murebench: {error}{hint}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="murebench", description="Tiny query engine benchmarks")
    commands = parser.add_subparsers(required=True)

    data = argparse.ArgumentParser(add_help=False)
    data.add_argument("--benchmark", required=True, choices=BENCHMARKS)
    data.add_argument("--scale", type=float, default=1, help="1 is about 1 GB for TPC (default 1)")
    data.add_argument("--format", default="parquet", choices=FORMATS)

    run = commands.add_parser("run", parents=[data], help="run a benchmark")
    run.add_argument("--platform", required=True, choices=ENGINES)
    run.add_argument("--queries", type=_numbers, help="for example 1,3,6 (default all)")
    run.add_argument("--iterations", type=int, default=3, help="runs per query (default 3)")
    run.set_defaults(command=_run)

    make = commands.add_parser("generate", parents=[data], help="create the data only")
    make.set_defaults(command=_generate)

    compare = commands.add_parser("compare", help="compare two results")
    compare.add_argument("first", help="result id, the start of one, or a file")
    compare.add_argument("second")
    compare.set_defaults(command=_compare)

    results = commands.add_parser("results", help="list saved results")
    results.set_defaults(command=_results)
    return parser


def _numbers(text: str) -> list[int]:
    return [int(part) for part in text.split(",")]


def _run(args) -> int:
    def show(query: dict) -> None:
        if query["error"]:
            print(f"{query['query']:>5}    failed  {query['error'].splitlines()[0][:100]}")
        else:
            print(f"{query['query']:>5} {query['seconds']:>8.3f}s  {query['rows']} rows")
        sys.stdout.flush()

    result = runner.run(
        args.platform,
        args.benchmark,
        args.scale,
        args.format,
        args.queries,
        args.iterations,
        on_query=show,
    )
    print(f"total {result['total_seconds']:>8.3f}s  {result['failed']} failed")
    print(f"saved {result['id']}")
    return 1 if result["failed"] else 0


def _generate(args) -> int:
    for name, location in generate(args.benchmark, args.scale, args.format).items():
        print(f"{name}\t{location}")
    return 0


def _compare(args) -> int:
    first, second = runner.load_result(args.first), runner.load_result(args.second)
    comparison = runner.compare(first, second)
    print(f"A: {first['id']}\nB: {second['id']}\n")
    print(f"{'query':>5} {'A':>9} {'B':>9} {'B/A':>7}")
    for row in comparison["queries"]:
        note = "  different row counts" if row["same_rows"] is False else ""
        print(_line(row["query"], *row["seconds"]) + note)
    print(_line("total", *comparison["total_seconds"]))
    print(f"\nThe total covers the {comparison['compared']} queries that both runs finished.")
    return 0


def _line(label, a: float | None, b: float | None) -> str:
    cells = [f"{s:>8.3f}s" if s is not None else f"{'failed':>9}" for s in (a, b)]
    ratio = f"{b / a:>6.2f}x" if a and b is not None else f"{'-':>7}"
    return f"{label:>5} {cells[0]} {cells[1]} {ratio}"


def _results(args) -> int:
    for path in sorted((home() / "results").glob("*.json"), key=lambda p: p.stat().st_mtime):
        result = runner.load_result(str(path))
        print(f"{result['total_seconds']:>9.3f}s  {result['failed']:>2} failed  {result['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
