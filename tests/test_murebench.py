import shutil

import pytest

from murebench import (
    BENCHMARKS,
    FORMATS,
    QueryResult,
    RunResult,
    compare,
    generate,
    load_result,
    queries,
    run,
)
from murebench.benchmarks import Benchmark
from murebench.cli import main
from murebench.datagen import GENERATORS, DataGenerator
from murebench.engines import Engine

SCALE = 0.01


@pytest.fixture(scope="module", autouse=True)
def murebench_home(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MUREBENCH_HOME", str(tmp_path_factory.mktemp("home")))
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
    assert (comparison.first_total, comparison.second_total) == (4, 8)
    assert comparison.queries[1].second is None


def test_compare_when_nothing_finished_in_both():
    assert compare(result([None]), result([1])).first_total == 0


def test_compare_refuses_different_scales():
    with pytest.raises(ValueError, match="differ in scale"):
        compare(result([1]), result([1], scale=10))


def test_tpch_query_11_fraction_follows_the_scale():
    assert "* 0.0000100000" in queries.load("tpch", 10, "duckdb", [11])[11]


def test_regular_expression_groups_follow_the_engine():
    assert "'$1'" in queries.load("clickbench", 1, "spark", [29])[29]
    assert r"'\1'" in queries.load("clickbench", 1, "postgres", [29])[29]


@pytest.mark.parametrize("base", [Engine, Benchmark, DataGenerator])
def test_a_class_with_missing_methods_cannot_be_created(base):
    with pytest.raises(TypeError, match="abstract"):
        type("Incomplete", (base,), {})()


def test_every_benchmark_has_data():
    assert GENERATORS.keys() == BENCHMARKS.keys()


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


def test_clickbench_has_no_scale_above_1():
    with pytest.raises(ValueError, match="at most 1"):
        generate("clickbench", 2)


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


@pytest.mark.skipif(not shutil.which("java"), reason="Spark needs Java")
@pytest.mark.parametrize("format", FORMATS)
def test_run_spark(format):
    pytest.importorskip("pyspark")
    outcome = run("spark", "tpch", SCALE, format, only=[1, 3, 6], iterations=1)
    assert outcome.failed == 0


def test_a_failed_query_is_recorded_and_sets_the_exit_code(monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.setattr(queries, "load", lambda *_: {1: "SELECT nope", 2: "SELECT 1"})
    assert main("run --platform duckdb --benchmark tpch --scale 0.01".split()) == 1
    assert "1 failed" in capsys.readouterr().out


def test_cli_reports_bad_input_without_a_traceback(capsys):
    assert main(["compare", "missing", "missing"]) == 2
    assert "0 results match 'missing'" in capsys.readouterr().err
