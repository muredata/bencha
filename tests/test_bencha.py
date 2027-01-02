import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal
from functools import partial
from importlib.metadata import version
from pathlib import Path
from platform import python_version
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bencha import (
    BENCHMARKS,
    ENGINES,
    FORMATS,
    QueryResult,
    RunResult,
    compare,
    generate,
    load_result,
    machine,
    queries,
    reference,
    run,
    storage,
)
from bencha.cli import main
from bencha.config import hide_location, hide_secrets, load_config, parse_config
from bencha.datagen import GENERATE, GENERATORS, UPLOADS, DataGenerator, clickbench
from bencha.datagen.formats import add_iceberg
from bencha.digest import digest
from bencha.engines import Engine
from bencha.engines.spark import _default_memory
from bencha.results import saved_results
from bencha.storage import filesystem

SCALE = 0.01


@pytest.fixture(scope="module", autouse=True)
def bencha_home(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BENCHA_HOME", str(tmp_path_factory.mktemp("home")))
        yield


def result(seconds, scale=1):
    rows = [
        QueryResult(n, s, [], 1, None if s is not None else "Error: no")
        for n, s in enumerate(seconds, 1)
    ]
    return RunResult("id", "duckdb", "1", "tpch", scale, "parquet", 1, "", "", {}, 0, 0, rows)


def test_compare_totals_only_cover_queries_both_runs_finished():
    comparison = compare(result([1, 2, 3]), result([2, None, 6]))
    assert comparison.compared == 2
    assert comparison.totals == [4, 8]
    assert comparison.queries[1].seconds == [2, None]


def test_compare_when_nothing_finished_in_both():
    assert compare(result([None]), result([1])).totals == [0, 0]


def test_compare_refuses_different_scales():
    with pytest.raises(ValueError, match="differ in scale"):
        compare(result([1]), result([1], scale=10))


def test_compare_tells_the_versions_that_differ():
    old = result([1])
    new = replace(old, engine_version="2", format="delta", format_version="1", reader="lib 1")
    assert compare(old, old).version_runs == {}
    assert compare(old, new).version_runs == {"engine_version": {0: "1", 1: "2"}}
    other = replace(new, format_version="2", reader=None)
    assert compare(new, other).version_runs == {
        "format_version": {0: "1", 1: "2"},
        "reader": {0: "lib 1", 1: None},
    }
    other = replace(new, platform="polars", engine_version="3", reader="other 1")
    assert compare(new, other).version_runs == {}
    assert compare(old, replace(old, files=4)).version_runs == {"files": {0: None, 1: 4}}


def test_the_digest_ignores_types_rounding_and_row_order():
    first = digest([[(1, "a", Decimal("0.049985"), None), (2, "b", 1234.56, date(1995, 1, 1))]])
    second = digest([[(2, "b", 1234.5600001, date(1995, 1, 1)), (1, "a", 0.0499853, None)]])
    assert first == second
    assert digest([[(-0.001,)]]) == digest([[(Decimal(0),)]])


def test_the_digest_sees_different_values():
    assert digest([[(1234.5,)]]) != digest([[(1235.5,)]])
    assert digest([[(1234567,)]]) != digest([[(1234568,)]])
    assert digest([[(1, 2)]]) != digest([[(2, 1)]])
    assert digest([[(1,)], []]) != digest([[], [(1,)]])


def test_compare_warns_about_different_values(tmp_path, capsys):
    def compared(first, second):
        for name, value in (("a", first), ("b", second)):
            run = result([1])
            run.queries[0].digest = value
            (tmp_path / f"{name}.json").write_text(json.dumps(asdict(run)))
        assert main(["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json")]) == 0
        return capsys.readouterr().out

    assert "same  different values\n" in compared("x", "y")
    assert "values" not in compared("x", "x")
    assert "Some values were not compared" in compared("x", None)


def test_compare_tells_the_faster_run(tmp_path, capsys):
    files = [tmp_path / name for name in ("a.json", "b.json")]
    for file, seconds in zip(files, ([0.04, 0.02, 1, None], [0.05, 0.005, 1.001, 1]), strict=True):
        file.write_text(json.dumps(asdict(result(seconds))))
    assert main(["compare", *map(str, files)]) == 0
    assert capsys.readouterr().out.split("\n\n")[1].splitlines() == [
        "query         A         B   faster",
        "    1    0.040s    0.050s   A 1.25x",
        "    2    0.020s    0.005s   B 4.00x",
        "    3    1.000s    1.001s   same",
        "    4    failed    1.000s   -",
        "total    1.060s    1.056s   same",
    ]


def save_runs(folder, *runs):
    for name, saved in zip("abcdefghij", runs, strict=False):
        (folder / f"{name}.json").write_text(json.dumps(asdict(saved)))


def test_compare_shows_many_runs_in_one_table(tmp_path, capsys):
    a = result([2, 1, 1, None])
    b = replace(result([1, 1, 2, 1]), platform="polars", engine_version="2.10")
    c = result([4, 1.001, 3, 1])
    a.config = {"threads": "4"}
    for one, digests in ((a, "xxxx"), (b, "xyxx"), (c, "xxxx")):
        for query, value in zip(one.queries, digests, strict=True):
            query.digest = value
    c.queries[2].rows = 7
    save_runs(tmp_path, a, b, c)
    assert main(["compare", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "A  duckdb  1      tpch sf1 parquet   id",
        "B  polars  2.10   tpch sf1 parquet   id",
        "C  duckdb  1      tpch sf1 parquet   id",
        "",
        "different threads: A 4, B C default",
        "",
        "query         A         B         C   fastest",
        "    1    2.000s    1.000s    4.000s   B",
        "    2    1.000s    1.000s    1.001s   A B C    different values: B",
        "    3    1.000s    2.000s    3.000s   A        different row counts: C",
        "    4    failed    1.000s    1.000s   -",
        "total    4.000s    4.000s    8.001s   A B",
        "          1.00x     1.00x     2.00x",
        "",
        "The total covers the 3 queries that every run finished.",
        "Different values can be fine: engines round halves and pick tied rows differently.",
    ]


def styled(style, folder, capsys):
    assert main(["compare", str(folder), "--style", style]) == 0
    return capsys.readouterr().out.splitlines()


def test_compare_draws_bars_from_the_fastest(tmp_path, monkeypatch, capsys):
    a = result([2, 1, 4, None])
    b = replace(result([1, 1, 2, 1]), platform="polars", engine_version="2.10")
    c = replace(result([1, 2, 2, 1]), platform="chdb")
    c.queries[2].rows = 7
    save_runs(tmp_path, a, b, c)
    expected = [
        "tpch sf1 parquet",
        "",
        "polars  ███████████           4.000s  1.00x",
        "chdb    ██████████████        5.000s  1.25x  1 different",
        "duckdb  ████████████████████  7.000s  1.75x  1 failed",
        "",
        "different answers in queries: 3",
        "The total covers the 3 queries that every run finished.",
        "Some values were not compared, because an older result doesn't have them.",
    ]
    assert styled("bars", tmp_path, capsys) == expected

    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("WT_SESSION", "1")
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    orange = [line for line in styled("bars", tmp_path, capsys) if "\033" in line]
    assert orange == [f"polars  \033[38;5;202m{'█' * 11}{' ' * 9}\033[0m  4.000s  1.00x"]
    monkeypatch.setenv("NO_COLOR", "1")
    assert styled("bars", tmp_path, capsys) == expected


def test_compare_draws_bars_without_a_common_query(tmp_path, capsys):
    save_runs(tmp_path, result([None]), replace(result([1]), platform="polars"))
    lines = styled("bars", tmp_path, capsys)
    assert lines[2].split() == ["duckdb", "0.000s", "-", "1", "failed"]
    assert lines[3].split() == ["polars", "0.000s", "-"]


def test_compare_draws_bars_where_the_encoding_has_no_blocks(tmp_path):
    save_runs(tmp_path, result([1]), replace(result([2]), platform="polars"))
    command = [sys.executable, "-m", "bencha.cli", "compare", tmp_path, "--style", "bars"]
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    output = subprocess.run(command, env=env, check=True, capture_output=True, text=True).stdout
    assert f"polars  {'#' * 20}  2.000s  2.00x" in output


def test_compare_writes_markdown(tmp_path, capsys):
    a = result([2, 1, None])
    b = replace(result([1, 1, 1]), platform="polars", engine_version="2.10")
    a.config = {"threads": "4"}
    for one, digests in ((a, "xxx"), (b, "yxx")):
        for query, value in zip(one.queries, digests, strict=True):
            query.digest = value
    save_runs(tmp_path, a, b)
    assert styled("markdown", tmp_path, capsys) == [
        "**tpch sf1 parquet**",
        "",
        "| query | duckdb 1 | polars 2.10 |  |",
        "| ---: | ---: | ---: | --- |",
        "| 1 | 2.000s | **1.000s** | different values |",
        "| 2 | **1.000s** | **1.000s** |  |",
        "| 3 | failed | 1.000s |  |",
        "| total | 3.000s | **2.000s** |  |",
        "|  | 1.50x | 1.00x |  |",
        "",
        "- different threads: 4 (duckdb 1), default (polars 2.10)",
        "",
        "The total covers the 2 queries that both runs finished.",
        "Different values can be fine: engines round halves and pick tied rows differently.",
    ]


@pytest.mark.parametrize(
    ("changes", "labels"),
    [
        ({"platform": "polars"}, ["duckdb", "polars"]),
        ({"engine_version": "2"}, ["duckdb 1", "duckdb 2"]),
        ({"format": "delta"}, ["duckdb parquet", "duckdb delta"]),
        ({"id": "other"}, ["id", "other"]),
    ],
)
def test_compare_names_the_bars_by_what_differs(tmp_path, capsys, changes, labels):
    save_runs(tmp_path, result([1]), replace(result([2]), **changes))
    bars = styled("bars", tmp_path, capsys)[2:4]
    assert [bar.split("  ")[0] for bar in bars] == labels


def test_compare_only_tells_the_versions_of_runs_that_share_an_engine():
    old = result([1])
    other = replace(old, platform="polars", engine_version="3")
    comparison = compare(old, other, replace(old, engine_version="2"))
    assert comparison.version_runs == {"engine_version": {0: "1", 2: "2"}}


def test_compare_checks_the_scale_of_every_run():
    with pytest.raises(ValueError, match="differ in scale: 1, 10$"):
        compare(result([1]), result([1]), result([1], scale=10))


def test_compare_needs_two_results_in_a_folder(tmp_path, capsys):
    save_runs(tmp_path, result([1]))
    assert main(["compare", str(tmp_path)]) == 2
    assert "two or more results, but found 1" in capsys.readouterr().err
    (tmp_path / "other.json").write_text("{}")
    assert main(["compare", str(tmp_path)]) == 2
    assert "other.json is not a Bencha result" in capsys.readouterr().err


def test_tags_are_saved_in_the_result_but_not_in_its_name(tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT 1"]})
    command = f"run --platform duckdb --benchmark tpch --scale {SCALE} --output {tmp_path}"
    assert main([*command.split(), "--tag", "acme", "--tag", "no-photon"]) == 0
    [file] = tmp_path.iterdir()
    assert load_result(file).tags == ["acme", "no-photon"]
    assert "acme" not in file.name
    assert run("duckdb", "tpch", SCALE, output=tmp_path, tags="acme").tags == ["acme"]


def test_results_and_compare_filter_by_tag(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BENCHA_HOME", str(tmp_path))
    folder = tmp_path / "results"
    folder.mkdir()
    runs = [
        replace(result([1]), id="first", tags=["acme", "small"]),
        replace(result([2]), id="second", tags=["acme", "small"]),
        replace(result([3], scale=10), id="large", tags=["acme"]),
        replace(result([4]), id="untagged"),
    ]
    save_runs(folder, *runs)
    (folder / "other.json").write_text("{}")

    def printed(command, code=0):
        assert main(command.split()) == code
        return capsys.readouterr()

    lines = printed("results").out.splitlines()
    assert [line.split("failed  ")[1] for line in lines] == [
        "first  acme, small",
        "second  acme, small",
        "large  acme",
        "untagged",
    ]
    assert len(printed("results --tag acme").out.splitlines()) == 3
    assert len(printed("results --tag acme --tag small").out.splitlines()) == 2

    assert "A: first\nB: second\n" in printed("compare --tag small").out
    some = f"{folder}/a.json {folder}/b.json {folder}/d.json"
    assert "A: first\nB: second\n" in printed(f"compare --tag acme {some}").out
    assert "differ in scale: 1, 10. Add another --tag" in printed("compare --tag acme", 2).err
    assert "but found 0" in printed("compare --tag nobody", 2).err
    assert "but found 0" in printed("compare", 2).err


def test_a_result_from_before_the_versions_still_loads(tmp_path):
    old = asdict(result([1]))
    for name in (
        "engine_settings",
        "runtime_version",
        "format_version",
        "reader",
        "row_group_mb",
        "files",
        "compression",
        "config",
        "validation",
        "tags",
        "data",
        "python_version",
        "java_version",
        "cores",
        "drop_cache",
    ):
        del old[name]
    del old["queries"][0]["digest"]
    file = tmp_path / "old.json"
    file.write_text(json.dumps(old))
    assert load_result(file) == result([1])


def test_config_joins_settings_and_files_in_order(tmp_path):
    file = tmp_path / "a=b.json"
    file.write_text('{"threads": 4, "spark.sql.ansi.enabled": true}')
    assert load_config(file) == {"threads": "4", "spark.sql.ansi.enabled": "true"}
    config = parse_config(["threads=1", str(file), "spark.sql.ansi.enabled=x=y"])
    assert config == {"threads": "4", "spark.sql.ansi.enabled": "x=y"}


@pytest.mark.parametrize("content", ["nope", "[1]", '{"a": {"b": 1}}', '{"a": null}'])
def test_a_bad_config_file_is_refused(tmp_path, content):
    file = tmp_path / "config.json"
    file.write_text(content)
    with pytest.raises(ValueError, match="JSON file|value of a"):
        load_config(file)


def test_secrets_are_hidden():
    secrets = {
        "fs.azure.account.key.mine": "a",
        "spark.hadoop.fs.s3a.access.key": "a",
        "spark.ssl.keyPassword": "a",
        "fs.azure.sas.fixed.TOKEN": "a",
        "spark.driver.extraJavaOptions": "-Dpassword=a",
        "url": "jdbc:x://me:a@host/db",
    }
    assert set(hide_secrets(secrets).values()) == {"(hidden)"}
    plain = {"threads": "4", "spark.sql.warehouse.dir": "abfss://box@mine.dfs.core.windows.net/a"}
    assert hide_secrets(plain) == plain


@pytest.mark.parametrize(
    "location, hidden",
    [
        ("/mnt/tpch", "/mnt/tpch"),
        (str(Path.home() / "tpch"), "~/tpch"),
        ("s3://mine/data/tpch", "s3://(hidden)/data/tpch"),
        (
            "abfss://box@mine.dfs.core.windows.net/tpch?sig=a",
            "abfss://(hidden)@(hidden).dfs.core.windows.net/tpch",
        ),
        (
            "abfss://mine@onelake.dfs.fabric.microsoft.com/a.Lakehouse/Files/tpch",
            "abfss://(hidden)@onelake.dfs.fabric.microsoft.com/a.Lakehouse/Files/tpch",
        ),
    ],
)
def test_the_owner_of_a_folder_is_hidden(location, hidden):
    assert hide_location(location) == hidden


def test_compare_tells_the_config_that_differs(tmp_path, capsys):
    files = [tmp_path / name for name in ("a.json", "b.json")]
    for file, config in zip(files, ({}, {"threads": "4"}), strict=True):
        file.write_text(json.dumps(asdict(replace(result([1]), config=config))))
    assert main(["compare", *map(str, files)]) == 0
    assert "different threads: A default, B 4" in capsys.readouterr().out


@pytest.mark.parametrize(
    "platform, config, error",
    [
        ("duckdb", "thrads=2", "DuckDB refused.*thrads"),
        ("duckdb", "threads=many", "DuckDB refused.*many"),
        ("chdb", "thrads=2", "chDB refused.*thrads"),
        ("polars", "threads=2", "polars takes no config"),
        ("datafusion", "threads=2", "DataFusion refused threads"),
        ("sail", "spark.executor.memory=9g", "Sail refused.*executor"),
        ("quixote", "threads=2", "Quixote refused"),
        ("quixote", "memory_limit=8GB", "Quixote refused.*GiB"),
    ],
)
def test_a_bad_config_fails_before_the_data(monkeypatch, platform, config, error):
    pytest.importorskip("pysail" if platform == "sail" else platform)
    monkeypatch.setattr("bencha.runner.generate", lambda *_: pytest.fail("generated the data"))
    with pytest.raises(ValueError, match=error):
        run(platform, "tpch", config=parse_config([config]))


def test_duckdb_config(monkeypatch):
    pytest.importorskip("duckdb")
    statement = "SELECT 1 FROM range(current_setting('threads'))"
    monkeypatch.setattr(queries, "load", lambda *_: {1: [statement]})
    outcome = run("duckdb", "tpch", SCALE, iterations=1, config={"threads": 3})
    assert (outcome.queries[0].rows, outcome.config) == (3, {"threads": "3"})


def test_sail_config():
    pytest.importorskip("pysail")
    plans = []
    for config in ({"execution.default_parallelism": "3"}, None):
        engine = ENGINES["sail"](config)
        engine.session.range(9).createOrReplaceTempView("t")
        plans.append(str(engine.query("EXPLAIN SELECT id, count(*) FROM t GROUP BY id")))
        engine.close()
    assert "], 3)" in plans[0]
    assert plans[0] != plans[1]
    assert "SAIL_EXECUTION__DEFAULT_PARALLELISM" not in os.environ


def test_datafusion_config():
    pytest.importorskip("datafusion")
    setting = "datafusion.execution.target_partitions"
    engine = ENGINES["datafusion"]({setting: "3"})
    assert engine.rows(engine.query(f"SHOW {setting}")) == [(setting, "3")]


def test_tpch_query_11_fraction_follows_the_scale():
    assert "* 0.0000100000" in queries.load("tpch", 10, "duckdb", [11])[11][0]


def test_regular_expression_groups_follow_the_engine():
    assert "'$1'" in queries.load("clickbench", 1, "spark", [29])[29][0]
    assert r"'\1'" in queries.load("clickbench", 1, "postgres", [29])[29][0]


def test_regular_expressions_match_the_same_in_java():
    [query] = queries.load("clickbench", 1, "spark", [29])[29]
    pattern = query.split("'")[1].replace("\\\\", "\\")
    assert pattern == r"^https?://(?:www\.)?([^/]+)/[^\n]*\z"
    # Python writes the same pattern with a capital Z.
    pattern = pattern.replace(r"\z", r"\Z")
    assert re.sub(pattern, r"\1", "http://a.com/x\ry") == "a.com"
    assert re.sub(pattern, r"\1", "http://a.com/x\n") == "http://a.com/x\n"


@pytest.mark.parametrize("platform", ["duckdb", "polars", "datafusion", "chdb", "quixote", "sail"])
def test_the_result_tells_the_cores(platform):
    pytest.importorskip({"quixote": "quixote", "sail": "pysail"}.get(platform, platform))
    assert run(platform, "tpch", SCALE, only=[6], iterations=1).cores == os.cpu_count()


def test_the_cores_follow_the_config():
    pytest.importorskip("duckdb")
    outcome = run("duckdb", "tpch", SCALE, only=[6], iterations=1, config={"threads": 1})
    assert outcome.cores == 1


def test_a_failed_download_stops_the_others(monkeypatch, tmp_path):
    started = []

    def download(url, target):
        started.append(url)
        raise OSError("no network")

    monkeypatch.setattr(clickbench, "download", download)
    with pytest.raises(OSError, match="no network"):
        generate("clickbench", data=tmp_path)
    assert len(started) < clickbench.FILES


def test_queries_keep_their_meaning_in_clickhouse():
    def load(benchmark, number):
        return queries.load(benchmark, 1, "clickhouse", [number])[number][0]

    assert "BETWEEN 0.05 AND 0.07" in load("tpch", 6)
    assert "AVG(CAST(UserID AS Nullable(Float64)))" in load("clickbench", 4)
    assert "Float64" not in load("tpch", 1)
    assert "isNaN(" in load("tpcds", 17)
    assert "(?-s)^https" in load("clickbench", 29)
    assert "v1.d_year AS d_year" in load("tpcds", 47)
    assert "SUM(x.jan_sales) AS jan_sales" in load("tpcds", 66)
    assert "COALESCE(cr_return_amount, 0)" in load("tpcds", 75)


@pytest.mark.parametrize("base", [Engine, DataGenerator])
def test_a_class_with_missing_methods_cannot_be_created(base):
    with pytest.raises(TypeError, match="abstract"):
        type("Incomplete", (base,), {})()


def test_every_benchmark_has_data():
    assert GENERATORS.keys() == BENCHMARKS.keys()


def test_some_tpcds_queries_have_two_statements():
    loaded = queries.load("tpcds", 1, "spark")
    assert [n for n, parts in loaded.items() if len(parts) == 2] == [14, 23, 24, 39]
    assert sum(len(parts) for parts in loaded.values()) == 103


def test_unknown_query_number():
    with pytest.raises(ValueError, match="1 to 22"):
        queries.load("tpch", 1, "duckdb", [23])


@pytest.mark.parametrize("benchmark", BENCHMARKS)
def test_every_query_translates_to_spark_and_postgres(benchmark):
    for dialect in ("spark", "postgres"):
        assert len(queries.load(benchmark, 1, dialect)) == BENCHMARKS[benchmark].query_count


@pytest.mark.parametrize("scale", [0, -1])
def test_scale_must_be_positive(scale):
    with pytest.raises(ValueError, match="Scale"):
        generate("tpch", scale)


def test_clickbench_ignores_the_scale_with_a_warning(monkeypatch, tmp_path):
    def download(url, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table({"EventDate": pa.array([15901], pa.uint16())}), target)
        return target

    pytest.importorskip("duckdb")
    monkeypatch.setattr(clickbench, "FILES", 2)
    monkeypatch.setattr(clickbench, "download", download)
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT EventDate FROM hits"]})
    with pytest.warns(UserWarning, match="using the full dataset") as caught:
        outcome = run("duckdb", "clickbench", SCALE, iterations=1, data=tmp_path)
    assert [w.filename for w in caught] == [__file__]
    assert (outcome.scale, outcome.queries[0].rows) == (1, 2)
    with pytest.warns(UserWarning, match="Ignoring files"):
        generate("clickbench", data=tmp_path, files=4)


@pytest.mark.parametrize("format", FORMATS)
def test_clickbench_sums_do_not_overflow(monkeypatch, tmp_path, format):
    def download(url, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        widths = pa.array([30_000] * 100_000, pa.int16())  # They add up to more than 32 bits.
        pq.write_table(pa.table({"ResolutionWidth": widths}), target)
        return target

    pytest.importorskip("duckdb")
    pytest.importorskip("polars")
    monkeypatch.setattr(clickbench, "FILES", 1)
    monkeypatch.setattr(clickbench, "download", download)
    first, second = (
        run(p, "clickbench", 1, format, [30], iterations=1, data=tmp_path)
        for p in ("duckdb", "polars")
    )
    assert pq.read_schema(tmp_path / "hits" / "hits_0.parquet").types == [pa.int16()]
    assert compare(first, second).queries[0].same_values


def test_iceberg_metadata_is_built_once():
    first = generate("tpch", SCALE, "iceberg")
    assert generate("tpch", SCALE, "iceberg") == first


@pytest.mark.parametrize("format", FORMATS)
@pytest.mark.parametrize("platform", ["duckdb", "polars"])
@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_run(platform, benchmark, format):
    pytest.importorskip(platform)
    outcome = run(platform, benchmark, SCALE, format, iterations=1)
    assert [q.error for q in outcome.queries if q.error] == []
    assert load_result(outcome.id) == outcome

    versions = {"parquet": None, "delta": "reader 1, writer 2", "iceberg": "2"}
    assert outcome.format_version == versions[format]
    assert (outcome.reader is None) == (format == "parquet")


def test_engines_agree_on_the_values_of_tpch():
    pytest.importorskip("duckdb")
    pytest.importorskip("polars")
    first, second = (run(p, "tpch", SCALE, iterations=1) for p in ("duckdb", "polars"))
    assert all(query.same_values for query in compare(first, second).queries)


@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_run_datafusion(benchmark):
    pytest.importorskip("datafusion")
    pytest.importorskip("duckdb")
    first, second = (run(p, benchmark, SCALE, iterations=1) for p in ("duckdb", "datafusion"))
    assert [q.error for q in second.queries if q.error] == []
    assert [q.query for q in compare(first, second).queries if not q.same_values] == []


def test_datafusion_keeps_columns_with_the_same_name_and_refuses_other_formats():
    pytest.importorskip("datafusion")
    engine = ENGINES["datafusion"]()
    answer = engine.query("SELECT a.x, b.x FROM (SELECT 1 x) a, (SELECT 2 x) b")
    assert engine.rows(answer) == [(1, 2)]
    with pytest.raises(ValueError, match="only reads parquet"):
        engine.register("t", "/t", "delta")


def test_datafusion_renews_the_keys_of_s3(monkeypatch):
    pytest.importorskip("datafusion")
    from botocore.credentials import ReadOnlyCredentials

    from bencha.engines import datafusion

    credentials = MagicMock()
    credentials.get_frozen_credentials.return_value = ReadOnlyCredentials("a", "b", "old")
    monkeypatch.setattr(datafusion, "aws_credentials", lambda: credentials)
    engine = ENGINES["datafusion"]()
    engine.context = MagicMock()
    engine.register("orders", "s3://bucket/orders", "parquet")
    engine.query("SELECT 1")
    assert engine.context.register_object_store.call_count == 1
    credentials.get_frozen_credentials.return_value = ReadOnlyCredentials("a", "b", "new")
    engine.query("SELECT 1")
    engine.query("SELECT 1")
    assert engine.context.register_object_store.call_count == 2


@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_run_chdb(benchmark):
    pytest.importorskip("chdb")
    pytest.importorskip("duckdb")
    first, second = (run(p, benchmark, SCALE, iterations=1) for p in ("duckdb", "chdb"))
    assert [q.error for q in second.queries if q.error] == []
    # In TPC-DS query 47, an average that ends in 5 is rounded the other way.
    expected = [47] if benchmark == "tpcds" else []
    assert [q.query for q in compare(first, second).queries if not q.same_values] == expected


def test_chdb_renews_the_keys_of_s3(monkeypatch):
    pytest.importorskip("chdb")
    from botocore.credentials import ReadOnlyCredentials

    from bencha.engines import chdb

    credentials = MagicMock()
    credentials.get_frozen_credentials.return_value = ReadOnlyCredentials("a", "b", "old")
    monkeypatch.setattr(chdb, "aws_credentials", lambda: credentials)
    engine = ENGINES["chdb"]()
    real, engine.session = engine.session, MagicMock()
    engine.register("orders", "s3://bucket/orders", "parquet")
    engine.query("SELECT 1")
    credentials.get_frozen_credentials.return_value = ReadOnlyCredentials("a", "b", "new")
    engine.query("SELECT 1")
    engine.query("SELECT 1")
    views = [c.args[0] for c in engine.session.query.call_args_list if "VIEW" in c.args[0]]
    assert ["'new'" in view for view in views] == [False, True]
    real.close()


def test_chdb_returns_times_without_a_zone():
    pytest.importorskip("chdb")
    engine = ENGINES["chdb"]()
    answer = engine.query("SELECT toDateTime64('2013-07-14 20:38:47', 0) AS a, 1 AS b")
    assert str(engine.rows(answer)[0][0]) == "2013-07-14 20:38:47"
    engine.close()


def test_chdb_tells_the_versions_of_its_two_packages(monkeypatch):
    chdb = pytest.importorskip("chdb")
    monkeypatch.setattr(chdb, "__version__", "0")  # It can be the one of either package.
    engine = ENGINES["chdb"]()
    assert engine.version == version("chdb")
    assert engine.settings["chdb_core"] == version("chdb-core")
    engine.close()


def test_chdb_only_reads_parquet():
    pytest.importorskip("chdb")
    with pytest.raises(ValueError, match="only reads Parquet"):
        run("chdb", "tpch", SCALE, "delta", iterations=1)


def test_chdb_writes_its_temporary_files_to_tmp_path(tmp_path, monkeypatch):
    pytest.importorskip("chdb")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    folder = tmp_path / "new" / "spill"
    # Sorting goes to disk above 10 MB.
    config = {"tmp_path": folder, "max_bytes_before_external_sort": 10**7}
    config["max_bytes_ratio_before_external_sort"] = 0
    engine = ENGINES["chdb"]({name: str(value) for name, value in config.items()})
    assert engine.settings["tmp_path"] == str(folder)
    assert os.environ["TMPDIR"] == str(tmp_path)
    engine.query("SELECT number FROM numbers(5000000) ORDER BY sipHash64(number) LIMIT 4000000, 1")
    written = "SELECT value FROM system.events WHERE event = 'ExternalSortWritePart'"
    assert engine.rows(engine.query(written))[0][0] > 0
    with pytest.raises(ValueError, match="already runs with tmp_path"):
        ENGINES["chdb"]({"tmp_path": str(tmp_path / "other")})
    engine.close()

    engine = ENGINES["chdb"]()
    assert engine.settings["tmp_path"] == str(tmp_path)
    engine.close()
    (tmp_path / "file").touch()
    with pytest.raises(ValueError, match="can't write to the tmp_path"):
        ENGINES["chdb"]({"tmp_path": str(tmp_path / "file")})


@pytest.mark.parametrize("format", FORMATS)
@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_run_sail(benchmark, format):
    pytest.importorskip("pysail")
    outcome = run("sail", benchmark, SCALE, format, iterations=1)
    # At this scale, TPC-DS query 12 divides by zero. Spark refuses that too.
    expected = [12] if benchmark == "tpcds" else []
    assert [q.query for q in outcome.queries if q.error] == expected


@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_quixote_agrees_with_duckdb(benchmark):
    pytest.importorskip("duckdb")
    pytest.importorskip("quixote")
    first, second = (run(p, benchmark, SCALE, iterations=1) for p in ("duckdb", "quixote"))
    assert all(query.same_values for query in compare(first, second).queries)


def test_quixote_only_reads_local_parquet():
    pytest.importorskip("quixote")
    engine = ENGINES["quixote"]({"cpu_threads": "2", "query_memory_limit": "1GiB"})
    assert (engine.runtime.cpu_threads, engine.session.query_memory_limit) == (2, 1 << 30)
    with pytest.raises(ValueError, match="only reads parquet"):
        engine.register("t", "/data/t", "delta")
    with pytest.raises(ValueError, match="mounted folders"):
        engine.register("t", "s3://bucket/t", "parquet")
    engine.close()


@pytest.mark.java
@pytest.mark.skipif(not shutil.which("java"), reason="Spark needs Java")
@pytest.mark.parametrize("format", FORMATS)
def test_run_spark(format):
    pytest.importorskip("pyspark")
    outcome = run("spark", "tpch", SCALE, format, only=[1, 3, 6], iterations=1)
    assert outcome.failed == 0
    readers = {"parquet": None, "delta": "delta-spark 4.5.0", "iceberg": "iceberg-spark 1.12.0"}
    assert outcome.reader == readers[format]
    assert outcome.java_version[0].isdigit()


@pytest.mark.java
@pytest.mark.skipif(not shutil.which("java"), reason="Spark needs Java")
def test_spark_config():
    sql = pytest.importorskip("pyspark.sql")
    partitions, memory = "spark.sql.shuffle.partitions", "spark.driver.memory"
    engine = ENGINES["spark"]({partitions: "3", "spark.memory.fraction": "0.5"})
    java = engine.settings[memory]
    assert engine.session.conf.get(partitions) == "3"
    assert engine.session.conf.get("spark.memory.fraction") == "0.5"
    engine.close()
    with pytest.raises(ValueError, match=f"already runs with {memory}={java}"):
        ENGINES["spark"]({memory: "3g"})

    session = sql.SparkSession.builder.config(partitions, "5").getOrCreate()
    engine = ENGINES["spark"]({partitions: "3"})
    assert session.conf.get(partitions) == "3"
    engine.close()
    assert session.conf.get(partitions) == "5"
    with pytest.raises(ValueError, match="refused spark.executor.memory.*fixed at startup"):
        ENGINES["spark"]({partitions: "3", "spark.executor.memory": "9g"})
    assert session.conf.get(partitions) == "5"
    session.stop()


@pytest.mark.parametrize("machine, memory", [(2, "4g"), (16, "9g"), (256, "31g")])
def test_spark_memory_follows_the_machine(monkeypatch, machine, memory):
    sizes = {"SC_PHYS_PAGES": machine * 2**18, "SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(os, "sysconf", sizes.get, raising=False)
    assert _default_memory() == memory


@pytest.mark.java
@pytest.mark.skipif(not shutil.which("java"), reason="Spark needs Java")
def test_a_spark_crash_keeps_the_finished_queries(tmp_path):
    pytest.importorskip("pyspark")
    # In another process, because this one can't start Java again.
    script = f"""
from pyspark import SparkContext
from bencha import run

def crash(query):
    if query.query == 1:
        SparkContext._gateway.proc.kill()

output = {str(tmp_path)!r}
run("spark", "tpch", {SCALE}, only=[1, 3, 6], iterations=1, on_query=crash, output=output)
"""
    subprocess.run([sys.executable, "-c", script], check=True)
    [file] = tmp_path.iterdir()
    first, *others = load_result(file).queries
    assert first.error is None
    assert ["Java stopped" in query.error for query in others] == [True, True]


def test_spark_without_jvm_access_has_an_unknown_reader(platform_session):
    del platform_session._jvm
    assert ENGINES["spark"]().reader("delta") is None


@pytest.fixture
def platform_session(monkeypatch):
    sql = pytest.importorskip("pyspark.sql")
    session = MagicMock(version="4.1.1.5.5")
    photon = "spark.databricks.clusterUsageTags.runtimeEngine"
    session.conf.get = {"spark.native.enabled": "true", photon: "PHOTON"}.get
    monkeypatch.setattr(sql.SparkSession, "getActiveSession", lambda: session)
    return session


def test_fabric_spark_reads_the_lakehouse_and_records_its_settings(platform_session):
    engine = ENGINES["fabric_spark"]()
    assert engine.runtime_version == "2.0"
    assert engine.settings["spark.native.enabled"] == "true"
    assert engine.settings["spark.executor.cores"] is None

    load = platform_session.read.format.return_value.load
    engine.register("orders", "/lakehouse/default/Tables/tpch_sf1/orders", "delta")
    load.assert_called_with("Tables/tpch_sf1/orders")
    engine.register("orders", "file:///lakehouse/default/Files/a.metadata.json", "iceberg")
    load.assert_called_with("file:///lakehouse/default/Files/a.metadata.json")
    with pytest.raises(ValueError, match="not in /lakehouse/default/"):
        engine.register("orders", "/home/me/orders", "parquet")

    engine.close()
    platform_session.stop.assert_not_called()


def test_fabric_spark_only_turns_on_a_native_engine_that_is_there(platform_session):
    conf = {"spark.native.enabled": "false", "spark.plugins": "a,org.apache.gluten.GlutenPlugin"}
    platform_session.conf.get, platform_session.conf.set = conf.get, conf.__setitem__
    engine = ENGINES["fabric_spark"]({"spark.native.enabled": "true"})
    assert engine.settings["spark.native.enabled"] == "true"
    engine.close()
    assert conf["spark.native.enabled"] == "false"

    del conf["spark.plugins"]
    ENGINES["fabric_spark"]({"spark.native.enabled": "false"}).close()
    with pytest.raises(ValueError, match="has no native engine"):
        ENGINES["fabric_spark"]({"spark.native.enabled": "true"})
    assert conf["spark.native.enabled"] == "false"


@pytest.mark.parametrize("option", ["data", "output"])
def test_a_lakehouse_that_is_not_mounted_is_refused(option):
    with pytest.raises(ValueError, match="only mounts it in notebooks"):
        run("duckdb", "tpch", SCALE, **{option: "/lakehouse/default/Files/bench"})


def test_databricks_spark_reads_volumes_and_records_its_settings(platform_session, monkeypatch):
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "18.0")
    engine = ENGINES["databricks_spark"]()
    assert (engine.version, engine.runtime_version) == ("4.1.1.5.5", "18.0")
    assert "PHOTON" in engine.settings.values()
    java = "spark.driver.extraJavaOptions"
    assert engine.settings[java] is None
    cache = "-XX:ReservedCodeCacheSize=1g"
    options = f"-Da=b -XX:+IgnoreUnrecognizedVMOptions --add-modules=c {cache}"
    with monkeypatch.context() as patch:
        patch.setattr(platform_session.conf, "get", {java: options}.get)
        assert ENGINES["databricks_spark"]().settings[java] == cache
    platform_session._jvm.io.delta.package.VERSION.return_value = "1.1.0"
    assert engine.reader("delta") is None
    engine.register("orders", "/Volumes/main/bench/tpch/orders", "delta")
    load = platform_session.read.format.return_value.load
    load.assert_called_with("/Volumes/main/bench/tpch/orders")


def test_emr_spark_reads_s3_and_records_its_release(platform_session):
    platform_session.conf.get = {"spark.emr.releaseLabel": "emr-spark-8.2.0"}.get
    engine = ENGINES["emr_spark"]()
    assert engine.runtime_version == "emr-spark-8.2.0"
    engine.register("orders", "s3://bucket/tpch/orders", "delta")
    load = platform_session.read.format.return_value.load
    load.assert_called_with("s3://bucket/tpch/orders")


def test_databricks_serverless_has_no_cluster_settings(platform_session, monkeypatch):
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "client.6.10")
    platform_session.conf.get = lambda *_: pytest.fail("serverless refuses to read them")
    assert ENGINES["databricks_spark"]().settings == {}


@pytest.mark.parametrize("platform", ["fabric_spark", "databricks_spark", "emr_spark"])
def test_a_platform_engine_never_starts_its_own_spark(monkeypatch, platform):
    sql = pytest.importorskip("pyspark.sql")
    monkeypatch.setattr(sql.SparkSession, "getActiveSession", lambda: None)
    with pytest.raises(ValueError, match="has to run inside"):
        ENGINES[platform]()


def test_a_failed_query_is_recorded_and_sets_the_exit_code(monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT nope"], 2: ["SELECT 1"]})
    assert main("run --platform duckdb --benchmark tpch --scale 0.01".split()) == 1
    assert "1 failed" in capsys.readouterr().out


def test_the_total_tells_how_often_the_queries_ran(monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT 1"], 2: ["SELECT nope"]})
    command = f"run --platform duckdb --benchmark tpch --scale {SCALE}".split()
    main(command)
    assert "1 failed  (median of 3 runs, 0.0s in all)\n" in capsys.readouterr().out
    main([*command, "--iterations", "1"])
    assert "1 failed\n" in capsys.readouterr().out


def test_the_command_starts_without_the_slow_libraries():
    script = """
import sys
import bencha.cli
slow = {"fsspec", "pyarrow", "pyiceberg", "sqlglot"}
assert not slow & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-c", script], check=True)


@pytest.mark.parametrize("platform", ["chdb", "datafusion", "duckdb", "polars", "quixote"])
def test_the_first_query_loads_no_libraries(platform):
    # In another process, because this one has already loaded them.
    script = f"""
import sys
import pyarrow  # like run
from bencha import ENGINES
engine = ENGINES[{platform!r}]()
before = set(sys.modules)
engine.query("SELECT 1 AS a")
engine.close()
assert not set(sys.modules) - before
"""
    subprocess.run([sys.executable, "-c", script], check=True)


def test_cli_reports_bad_input_without_a_traceback(capsys):
    assert main(["compare", "missing", "missing"]) == 2
    assert "0 results match 'missing'" in capsys.readouterr().err


def test_output_chooses_where_the_result_goes(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT 1"]})
    folder = tmp_path / "new" / "results"
    output = str(folder)
    command = f"run --platform duckdb --benchmark tpch --scale {SCALE} --output {output}"
    assert main(command.split()) == 0
    [file] = folder.iterdir()
    saved = f"{output}/{file.name}"
    assert f"saved {saved}" in capsys.readouterr().out
    assert saved not in saved_results()

    assert load_result(saved) == load_result(f"{output}/duckdb") == load_result(file)
    assert main(["compare", saved, f"{output}/duckdb"]) == 0
    capsys.readouterr()

    (folder / "other.json").write_text("{}")
    assert main(["results", output]) == 0
    printed = capsys.readouterr()
    assert printed.out.endswith(f"{saved}\n")
    assert "other.json is not a Bencha result" in printed.err


def test_a_bad_output_fails_before_the_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("bencha.runner.generate", lambda *_: pytest.fail("the run started"))
    file = tmp_path / "file"
    file.touch()
    for output in (file, "nope://bucket/results"):
        command = f"run --platform duckdb --benchmark tpch --output {output}"
        assert main(command.split()) == 2
        assert "bencha: " in capsys.readouterr().err


@pytest.mark.parametrize("format", FORMATS)
def test_data_chooses_where_the_tables_go(tmp_path, monkeypatch, format):
    folder = tmp_path / "it's my data" / "tpch"
    command = f"--benchmark tpch --scale {SCALE} --format {format} --data".split()
    assert main(["generate", *command, str(folder)]) == 0
    tables = {p.name for p in folder.iterdir() if p.is_dir() and p.name[0] != "_"}
    assert len(tables) == 8
    assert all((folder / t / "_delta_log").is_dir() == (format == "delta") for t in tables)
    assert (folder / "_iceberg").is_dir() == (format == "iceberg")

    monkeypatch.setattr(GENERATORS["tpch"], "create", lambda *_: pytest.fail("generated again"))
    for platform in ("duckdb", "polars"):
        pytest.importorskip(platform)
        outcome = run(platform, "tpch", SCALE, format, iterations=1, data=folder)
        assert (outcome.failed, outcome.data) == (0, str(folder))
        assert outcome.python_version == python_version()
        assert outcome.java_version is None


def test_data_of_another_benchmark_or_scale_is_refused(tmp_path):
    generate("tpch", SCALE, data=tmp_path)
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpch", 1, data=tmp_path)
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpcds", SCALE, data=tmp_path)
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpch", SCALE, data=tmp_path, files=2)


def test_data_from_before_the_layout_options_is_refused(tmp_path):
    (tmp_path / "_bencha.json").write_text(json.dumps({"benchmark": "tpch", "scale": SCALE}))
    with pytest.raises(ValueError, match="'row_group_mb': 128, 'files': 'auto'"):
        generate("tpch", SCALE, data=tmp_path)


@pytest.mark.parametrize("format", FORMATS)
@pytest.mark.parametrize(
    "benchmark, table", [("tpch", "lineitem"), ("tpcds", "customer_demographics")]
)
def test_the_layout_options_shape_the_files(tmp_path, benchmark, table, format):
    pytest.importorskip("duckdb")
    options = f"--benchmark {benchmark} --scale {SCALE} --format {format}"
    options += " --row-group-mb 1 --files 2 --compression zstd"
    assert main(["generate", *options.split(), "--data", str(tmp_path)]) == 0
    files = [pq.ParquetFile(file) for file in (tmp_path / table).glob("*.parquet")]
    assert len(files) == 2
    assert all(file.num_row_groups > 1 for file in files)
    assert files[0].metadata.row_group(0).column(0).compression == "ZSTD"

    engine = ENGINES["duckdb"]()
    location = generate(benchmark, SCALE, format, tmp_path, 1, 2, "zstd")[table]
    engine.register(table, location, format)
    [rows] = engine.connection.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert rows == sum(file.metadata.num_rows for file in files)


@pytest.mark.parametrize(
    "benchmark, table, files", [("tpch", "lineitem", 18), ("tpcds", "item", 1)]
)
def test_the_number_of_files_follows_the_table_size(benchmark, table, files):
    generator = GENERATORS[benchmark]()
    assert table in generator.tables_by_files(10, "auto")[files]
    assert list(generator.tables_by_files(SCALE, "auto")) == [1]
    assert list(generator.tables_by_files(10, 4)) == [4]


def test_data_from_before_the_compression_option_is_snappy(tmp_path):
    tables = generate("tpch", SCALE, data=tmp_path)
    marker = tmp_path / "_bencha.json"
    content = json.loads(marker.read_text())
    assert content.pop("compression") == "snappy"
    marker.write_text(json.dumps(content))
    assert generate("tpch", SCALE, data=tmp_path) == tables
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpch", SCALE, data=tmp_path, compression="zstd")


def test_data_and_results_from_before_the_rename_still_work(tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT 1"]})
    data, output = tmp_path / "data", tmp_path / "results"
    result = run("duckdb", "tpch", SCALE, iterations=1, data=data, output=output)
    [file] = output.iterdir()
    file.write_text(file.read_text().replace("bencha_version", "murebench_version"))
    assert load_result(file) == result

    (data / "_bencha.json").rename(data / "_murebench.json")
    monkeypatch.setattr(GENERATORS["tpch"], "create", lambda *_: pytest.fail("generated again"))
    assert len(generate("tpch", SCALE, data=data)) == 8
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpch", 1, data=data)


def test_unknown_compression():
    with pytest.raises(ValueError, match="snappy, zstd"):
        generate("tpch", SCALE, compression="lzo")


@pytest.mark.parametrize("option", ["row_group_mb", "files"])
def test_layout_options_must_be_positive(option):
    with pytest.raises(ValueError, match="at least 1"):
        generate("tpch", SCALE, **{option: 0})


def test_a_folder_with_other_files_is_left_alone(tmp_path, capsys):
    (tmp_path / "mine.txt").write_text("keep")
    assert main(["generate", "--benchmark", "tpch", "--data", str(tmp_path)]) == 2
    assert "has other files" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["mine.txt"]


def test_an_interrupted_run_never_looks_complete(tmp_path, monkeypatch):
    def interrupted(self, root, scale, **layout):
        (root / "orders").mkdir()
        raise KeyboardInterrupt

    monkeypatch.setattr(GENERATORS["tpch"], "create", interrupted)
    with pytest.raises(KeyboardInterrupt):
        generate("tpch", SCALE, data=tmp_path)
    with pytest.raises(ValueError, match="not finished"):
        generate("tpch", SCALE, data=tmp_path)


def test_duckdb_renews_the_keys_of_aws_login(monkeypatch):
    pytest.importorskip("duckdb")
    keys = iter("abc")
    monkeypatch.setattr(
        "bencha.engines.duckdb.aws_login",
        lambda location: {"id": next(keys), "secret": "secret", "token": "token"},
    )
    engine = ENGINES["duckdb"]()
    engine._sign_in("s3://bucket/orders")
    engine.query("SELECT 1")
    secrets = "SELECT secret_string FROM duckdb_secrets() WHERE provider = 'config'"
    assert "key_id=b" in engine.connection.execute(secrets).fetchone()[0]


@pytest.fixture(scope="module")
def bucket():
    server = pytest.importorskip("moto.server").ThreadedMotoServer("localhost", 0, verbose=False)
    server.start()
    host = "{}:{}".format(*server.get_host_and_port())

    # DuckDB does not read AWS_ENDPOINT_URL.
    def sign_in(self, location):
        endpoint = f"ENDPOINT '{host}', URL_STYLE 'path', USE_SSL false"
        secret = f"TYPE s3, PROVIDER credential_chain, {endpoint}"
        self.connection.execute(f"CREATE OR REPLACE SECRET ({secret})")

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AWS_ACCESS_KEY_ID", "test")
        patch.setenv("AWS_SECRET_ACCESS_KEY", "test")
        patch.setenv("AWS_REGION", "us-east-1")
        patch.setenv("AWS_ENDPOINT_URL", f"http://{host}")
        patch.setenv("AWS_ALLOW_HTTP", "true")
        patch.setattr(ENGINES["duckdb"], "_sign_in", sign_in)
        storage.filesystem("s3://bencha").mkdir("bencha")
        yield "s3://bencha"
    server.stop()


@pytest.mark.parametrize("format", FORMATS)
def test_data_can_go_to_s3(bucket, monkeypatch, format):
    data = f"{bucket}/data/{format}"
    tables = generate("tpch", SCALE, format, data)
    assert len(tables) == 8
    assert all(location.startswith(f"{data}/") for location in tables.values())

    monkeypatch.setattr(GENERATORS["tpch"], "write", lambda *_: pytest.fail("generated again"))
    for platform in ("duckdb", "polars", "sail", "chdb"):
        if platform == "chdb" and format != "parquet":
            continue
        pytest.importorskip("pysail" if platform == "sail" else platform)
        outcome = run(platform, "tpch", SCALE, format, iterations=1, data=data)
        assert [q.error for q in outcome.queries if q.error] == []
    with pytest.raises(ValueError, match="already has other data"):
        generate("tpcds", SCALE, format, data)


def test_files_on_their_way_to_s3_are_limited(bucket, monkeypatch, tmp_path):
    from s3fs import S3FileSystem

    upload = S3FileSystem._put_file
    count = 3 * (GENERATE + UPLOADS)
    running, most_running, most_on_disk = 0, 0, 0

    async def slow_upload(*args, **kwargs):
        nonlocal running, most_running, most_on_disk
        running += 1
        await asyncio.sleep(0.3)
        most_running = max(most_running, running)
        most_on_disk = max(most_on_disk, len(list(tmp_path.rglob("*.parquet"))))
        await upload(*args, **kwargs)
        running -= 1

    def write(number, root):
        (root / "region").mkdir()
        (root / "region" / f"{number}.parquet").write_bytes(b"data")

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(S3FileSystem, "_put_file", slow_upload)
    steps = [partial(write, number) for number in range(count)]
    monkeypatch.setattr(GENERATORS["tpch"], "steps", lambda *_, **__: steps)
    tables = generate("tpch", SCALE, data=f"{bucket}/many")
    assert len(storage.filesystem(bucket).ls(tables["region"])) == count
    assert 1 < most_running <= UPLOADS
    assert 1 < most_on_disk <= GENERATE + UPLOADS
    assert list(tmp_path.iterdir()) == []


def test_a_failed_upload_stops_and_never_looks_complete(bucket, monkeypatch, capsys):
    from s3fs import S3FileSystem

    written = []

    async def fail(*args, **kwargs):
        raise PermissionError("Access Denied")

    write = GENERATORS["tpch"].write
    monkeypatch.setattr(
        GENERATORS["tpch"], "write", lambda *a, **k: (written.append(1), write(*a, **k))
    )
    data = f"{bucket}/failed"
    with monkeypatch.context() as patch:
        patch.setattr(S3FileSystem, "_put_file", fail)
        arguments = ["generate", "--benchmark", "tpch", "--scale", str(SCALE), "--files", "20"]
        assert main([*arguments, "--data", data]) == 2
    assert "Access Denied" in capsys.readouterr().err
    assert len(written) < 8 * 20
    assert not storage.filesystem(bucket).exists(f"{data}/_bencha.json")


@pytest.mark.parametrize("benchmark", ["tpch", "tpcds"])
def test_the_steps_write_the_same_files_as_one_run(tmp_path, benchmark):
    generator = GENERATORS[benchmark]()
    layout = {"row_group_mb": 128, "files": 3, "compression": "snappy"}
    (tmp_path / "whole").mkdir()
    (tmp_path / "steps").mkdir()
    generator.create(tmp_path / "whole", SCALE, **layout)
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda step: step(tmp_path / "steps"), generator.steps(SCALE, **layout)))
    whole, steps = (
        {f.relative_to(tmp_path / name): f.read_bytes() for f in (tmp_path / name).rglob("*.*")}
        for name in ("whole", "steps")
    )
    assert whole == steps


@pytest.mark.java
@pytest.mark.skipif(not shutil.which("java"), reason="Spark needs Java")
@pytest.mark.parametrize("format", FORMATS)
def test_spark_reads_s3(bucket, monkeypatch, format):
    pytest.importorskip("pyspark")
    start = ENGINES["spark"].start

    # Spark's Java keeps the environment of its start, which can be before the server.
    def start_with_endpoint(self):
        session = start(self)
        session.conf.set("fs.s3a.endpoint", os.environ["AWS_ENDPOINT_URL"])
        session.conf.set("fs.s3a.path.style.access", "true")
        return session

    monkeypatch.setattr(ENGINES["spark"], "start", start_with_endpoint)
    data = f"{bucket}/data/{format}"
    outcome = run("spark", "tpch", SCALE, format, only=[1, 3, 6], iterations=1, data=data)
    assert [q.error for q in outcome.queries if q.error] == []


def test_datafusion_reads_s3(bucket):
    pytest.importorskip("datafusion")
    outcome = run("datafusion", "tpch", SCALE, iterations=1, data=f"{bucket}/data/parquet")
    assert [q.error for q in outcome.queries if q.error] == []


def test_compare_reads_a_folder_in_s3(bucket, capsys):
    files = storage.filesystem(bucket)
    for name in "abc":
        files.pipe_file(f"{bucket}/runs/{name}.json", json.dumps(asdict(result([1]))).encode())
    assert main(["compare", f"{bucket}/runs/"]) == 0
    assert "A B C" in capsys.readouterr().out


def test_output_and_config_can_go_to_s3(bucket, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: ["SELECT 1"]})
    storage.filesystem(bucket).pipe(f"{bucket}/config.json", b'{"threads": 2}')
    options = {"output": f"{bucket}/results", "config": f"{bucket}/config.json"}
    outcome = run("duckdb", "tpch", SCALE, iterations=1, **options)
    assert outcome.config == {"threads": "2"}
    assert load_result(f"{bucket}/results/{outcome.id}.json") == outcome
    assert saved_results(f"{bucket}/results") == [f"{bucket}/results/{outcome.id}.json"]
    with pytest.raises(ValueError, match="no bucket misspelled"):
        run("duckdb", "tpch", SCALE, output="s3://misspelled/results")
    assert not storage.filesystem(bucket).exists("misspelled")


def test_data_refuses_other_urls():
    with pytest.raises(ValueError, match="folder, s3:// or abfss://"):
        generate("tpch", SCALE, data="gs://bucket/tpch")


def test_the_azure_key_is_only_used_for_its_own_account(monkeypatch):
    monkeypatch.setattr(storage, "azure_token", lambda: "token")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_NAME", "mine")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_KEY", "secret")
    mine, other = (f"abfss://box@{name}.dfs.core.windows.net/tpch" for name in ("mine", "other"))
    assert storage.options(mine) == {"account_key": "secret"}
    assert storage.options(other) == {"bearer_token": "token"}
    assert storage.iceberg_options(mine)["adls.account-key"] == "secret"
    assert storage.iceberg_options(other)["adls.token"] == "token"


def test_spark_gets_the_keys_for_storage_paths(platform_session, monkeypatch):
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_NAME", "mine")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_KEY", "secret")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "id")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "key")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    engine = ENGINES["spark"]()
    engine.register("a", "abfss://box@mine.dfs.core.windows.net/a", "delta")
    engine.register("b", "abfss://box@other.dfs.core.windows.net/b", "delta")
    engine.register("c", "s3://bucket/c", "delta")
    assert [call.args for call in platform_session.conf.set.call_args_list] == [
        ("fs.azure.account.key.mine.dfs.core.windows.net", "secret"),
        ("fs.s3a.access.key", "id"),
        ("fs.s3a.secret.key", "key"),
    ]


@pytest.fixture
def local_session(platform_session, monkeypatch):
    """A session that Bencha starts itself, instead of finding it on the platform."""
    monkeypatch.setattr("pyspark.sql.SparkSession.getActiveSession", lambda: None)
    monkeypatch.setattr(ENGINES["spark"], "start", lambda self: platform_session)
    return platform_session


def test_local_spark_gets_azure_tokens(local_session, monkeypatch):
    monkeypatch.setattr("bencha.spark_storage.azure_token", lambda: "token")
    engine = ENGINES["spark"]()
    engine.register("a", "abfss://box@mine.dfs.core.windows.net/a", "parquet")
    engine.register("b", "abfss://box@mine.dfs.core.windows.net/b", "parquet")
    local_session.sql.assert_called_once()  # the download of the connector
    settings = dict(call.args for call in local_session.conf.set.call_args_list)
    url = settings["fs.azure.account.oauth2.msi.endpoint.mine.dfs.core.windows.net"]
    with urlopen(f"{url}?resource=storage") as answer:
        assert json.load(answer)["access_token"] == "token"
    with pytest.raises(HTTPError, match="404"):
        urlopen(url.rpartition("/")[0])
    engine.close()
    with pytest.raises(URLError):
        urlopen(url)


def test_local_spark_renews_the_aws_keys(local_session, monkeypatch):
    signed_in = MagicMock()
    monkeypatch.setattr("bencha.spark_storage.aws_credentials", lambda: signed_in)
    engine = ENGINES["spark"]()
    engine.register("a", "s3://bucket/a", "parquet")
    signed_in.get_frozen_credentials.return_value = MagicMock(access_key="new")
    engine.query("SELECT 1")
    local_session._jvm.java.lang.System.setProperty.assert_any_call("aws.accessKeyId", "new")


def test_an_interrupted_delta_conversion_is_finished(tmp_path):
    tables = generate("tpch", SCALE, data=tmp_path)
    log = tmp_path / "customer" / "_delta_log"
    log.mkdir()
    assert generate("tpch", SCALE, "delta", data=tmp_path) == tables
    assert list(log.glob("*.json"))


def test_the_answers_match_the_reference(capsys):
    options = ["--platform", "duckdb", "--iterations", "1"]
    assert main(["run", *options, "--benchmark", "tpch"]) == 0
    assert "22 of 22 answers match the reference\n" in capsys.readouterr().out
    assert main(["run", *options, "--benchmark", "tpch", "--scale", str(SCALE)]) == 0
    assert "answers not checked, there is no reference for scale 0.01" in capsys.readouterr().out


def test_tpc_has_a_reference_at_the_usual_scales():
    assert [len(reference.load("tpch", scale)) for scale in (1, 10.0, 100, 30)] == [22, 22, 22, 0]
    assert reference.load("tpch", 10) != reference.load("tpch", 100)
    assert [len(reference.load("tpcds", scale)) for scale in (1, 10, 100, 30)] == [98, 95, 92, 0]
    assert reference.load("tpcds", 10) != reference.load("tpcds", 100)


def test_an_azure_vm_tells_its_size_and_image(monkeypatch):
    image = {"publisher": "Canonical", "offer": "ubuntu", "sku": "server", "version": "24.04.1"}
    compute = {"vmSize": "Standard_E8ads_v5", "location": "westeurope", "subscriptionId": "mine"}
    compute["storageProfile"] = {"imageReference": image}
    opener = MagicMock()
    opener.return_value.open.return_value.__enter__.side_effect = lambda: io.StringIO(
        json.dumps(compute)
    )
    monkeypatch.setattr(machine, "build_opener", opener)
    monkeypatch.setattr(machine.Path, "read_text", lambda _: "another machine")
    assert machine._azure() == {}
    opener.assert_not_called()

    monkeypatch.setattr(machine.Path, "read_text", lambda _: machine.AZURE + "\n")
    found = {"size": "Standard_E8ads_v5", "region": "westeurope"}
    assert machine._azure() == found | {"image": "Canonical:ubuntu:server:24.04.1"}
    compute["storageProfile"]["imageReference"] = {"id": "/subscriptions/mine/images/a"}
    assert machine._azure() == found | {"image": None}
    opener.return_value.open.side_effect = TimeoutError
    assert machine._azure() == {}


def test_the_cache_is_dropped_after_the_data_and_before_the_queries(monkeypatch, capsys):
    steps = []
    monkeypatch.setattr(machine, "drop_cache", lambda: steps.append("drop"))
    monkeypatch.setattr(
        "bencha.runner.generate", lambda *a, **b: steps.append("data") or make(*a, **b)
    )
    options = ["run", "--platform", "duckdb", "--benchmark", "tpch", "--iterations", "1"]
    options += ["--scale", str(SCALE), "--queries", "1"]
    make = generate
    assert main([*options, "--drop-cache"]) == 0
    assert steps == ["drop", "data", "drop"]
    assert load_result(capsys.readouterr().out.split()[-1]).drop_cache is True
    with pytest.raises(ValueError, match="can't drop the file cache"):
        run("fabric_spark", "tpch", drop_cache=True)


def test_dropping_the_cache_without_permission_fails(monkeypatch):
    monkeypatch.setattr(machine.platform, "system", lambda: "Linux")
    monkeypatch.setattr(machine.os, "geteuid", lambda: 1000)
    refused = subprocess.CalledProcessError(1, "sudo", stderr=b"a password is required")
    monkeypatch.setattr(machine.subprocess, "run", MagicMock(side_effect=refused))
    with pytest.raises(ValueError, match="needs root.*a password is required"):
        machine.drop_cache()
    assert machine.subprocess.run.call_args.args[0][:2] == ["sudo", "-n"]
    monkeypatch.setattr(machine.platform, "system", lambda: "Darwin")
    with pytest.raises(ValueError, match="Only Linux"):
        machine.drop_cache()


def test_validation_can_be_off(capsys):
    options = ["--platform", "duckdb", "--iterations", "1", "--queries", "1"]
    assert main(["run", *options, "--benchmark", "tpch", "--validation", "false"]) == 0
    printed = capsys.readouterr().out
    assert "answers not checked\n" in printed
    saved = load_result(printed.split()[-1])
    assert saved.validation is False
    assert saved.queries[0].correct is None
    assert saved.queries[0].digest  # compare still needs it


def test_another_run_can_be_the_reference(capsys):
    first = run("duckdb", "tpch", SCALE, only=[1, 6, 14, 22], iterations=1)
    first.queries[0].digest = "other"
    first.queries[1].digest = None  # like an older result
    first.queries[2].error = "Error: no"
    path = f"{os.environ['BENCHA_HOME']}/results/{first.id}.json"
    with open(path, "w") as file:
        json.dump(asdict(first), file)
    options = ["run", "--platform", "duckdb", "--benchmark", "tpch", "--iterations", "1"]
    options += ["--scale", str(SCALE), "--queries", "1,6,14,22"]
    for name in (first.id, path):
        assert main([*options, "--validation", name]) == 0
        printed = capsys.readouterr().out
        assert f"1 of 2 answers match {first.id}, 2 can't be checked\n" in printed
        assert load_result(printed.split()[-1]).validation == first.id


def test_a_reference_that_does_not_fit_fails_before_the_run(monkeypatch, tmp_path):
    monkeypatch.setattr("bencha.runner.generate", lambda *_, **__: pytest.fail("made data"))
    file = tmp_path / "other.json"
    file.write_text(json.dumps(asdict(result([1]))))
    with pytest.raises(ValueError, match="0 results match 'missing'"):
        run("duckdb", "tpch", validation="missing")
    with pytest.raises(ValueError, match="can't validate tpch at scale 10"):
        run("duckdb", "tpch", 10, validation=file)
    with pytest.raises(ValueError, match="can't validate tpcds at scale 1"):
        run("duckdb", "tpcds", validation=file)


def test_a_different_answer_is_reported(monkeypatch, capsys):
    monkeypatch.setattr("bencha.reference.load", lambda *_: {1: "other"})
    options = ["--platform", "duckdb", "--iterations", "1", "--queries", "1,6"]
    assert main(["run", *options, "--benchmark", "tpch"]) == 0
    printed = capsys.readouterr().out
    assert "4 rows  different from the reference\n" in printed
    assert "0 of 1 answers match the reference, 1 can't be checked\n" in printed


def test_without_pyiceberg(monkeypatch, tmp_path):
    for module in ("pyiceberg.io.fsspec", "pyiceberg.catalog.sql"):
        monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ValueError, match="Python 3.14 or earlier"):
        filesystem("s3://bucket/data")
    with pytest.raises(ValueError, match="Python 3.14 or earlier"):
        add_iceberg(str(tmp_path), {})
