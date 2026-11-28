import csv
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from eval.evaluate import LabelRow, evaluate, load_labels, load_scan, main
from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.models import (
    Column,
    Detector,
    Finding,
    LLMOutcome,
    LLMReview,
    LLMSettings,
    LLMSummary,
    Scan,
    Status,
    Suppression,
    Table,
)

LABEL_HEADER = ("schema", "table", "column", "split", "personal", "sensitive", "category", "note")


def _column(
    name: str,
    status: Status = Status.NOT_PERSONAL,
    *,
    sensitive: bool = False,
    findings: Sequence[Finding] = (),
    suppressed: Sequence[Suppression] = (),
) -> Column:
    return Column(
        name=name,
        data_type="text",
        nullable=True,
        null_ratio=None,
        status=status,
        sensitive=sensitive,
        categories=[],
        masked_samples=[],
        findings=list(findings),
        suppressed=list(suppressed),
    )


def _table(*columns: Column, schema: str = "sandbox", name: str = "records") -> Table:
    return Table(
        schema_name=schema, name=name, estimated_rows=None, sampled_rows=0,
        error=None, columns=list(columns),
    )


def _scan(*tables: Table) -> Scan:
    columns = [column for table in tables for column in table.columns]
    return Scan.model_validate({
        "rastro_version": "0.0.0",
        "started_at": "2026-11-27T00:00:00Z",
        "finished_at": "2026-11-27T00:00:00Z",
        "source": {
            "engine": "postgresql", "host": None, "port": None,
            "database": "sample", "user": "tester",
        },
        "settings": {"sample_size": 0, "schemas": [], "excluded_tables": [], "layers": []},
        "summary": {
            "tables": len(tables),
            "columns": len(columns),
            "personal": sum(column.status == Status.PERSONAL for column in columns),
            "sensitive": sum(column.sensitive for column in columns),
            "ambiguous": sum(column.status == Status.AMBIGUOUS for column in columns),
            "failed_tables": 0,
        },
        "tables": list(tables),
    })


def _label(
    column: str,
    *,
    personal: bool,
    sensitive: bool = False,
    split: str = "dev",
    schema: str = "sandbox",
    table: str = "records",
) -> LabelRow:
    category = "sensitive" if sensitive else "identifier" if personal else ""
    return LabelRow(schema, table, column, split, personal, sensitive, category, "")


def _finding(detector: Detector, confidence: float = CONFIDENCE_THRESHOLD) -> Finding:
    return Finding(
        category="identifier", sensitivity="medium", confidence=confidence,
        detector=detector, rule_id="sample_rule", evidence="***",
    )


def _cli_args(tmp_path: Path, scan: Scan, labels: Sequence[LabelRow]) -> list[str]:
    scan_path = tmp_path / "scan.json"
    scan_path.write_text(scan.to_json(), encoding="utf-8")
    labels_path = tmp_path / "labels.csv"
    with labels_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(LABEL_HEADER)
        for label in labels:
            writer.writerow((
                label.schema, label.table, label.column, label.split,
                str(label.personal).lower(), str(label.sensitive).lower(),
                label.category, label.note,
            ))
    return [str(scan_path), str(labels_path), "--results-dir", str(tmp_path / "results")]


def test_confusion_and_scores():
    scan = _scan(_table(
        _column("detected", Status.PERSONAL),
        _column("uncertain", Status.AMBIGUOUS),
        _column("mistaken", Status.PERSONAL),
        _column("ordinary"),
    ))
    labels = [
        _label("detected", personal=True),
        _label("uncertain", personal=True),
        _label("mistaken", personal=False),
        _label("ordinary", personal=False),
    ]

    dev = evaluate(scan, labels).splits["dev"]

    assert dev.split == "dev"
    assert dev.labeled == 4
    assert (dev.tp, dev.fn, dev.fp, dev.tn) == (1, 1, 1, 1)
    assert dev.precision == dev.recall == dev.f1 == 0.5
    assert dev.false_positives == ["sandbox.records.mistaken"]
    assert dev.false_negatives == ["sandbox.records.uncertain"]


def test_missing_labeled_column_is_fn():
    metrics = evaluate(_scan(), [_label("missing", personal=True, sensitive=True)])

    dev = metrics.splits["dev"]
    assert (dev.labeled, dev.fn, dev.sensitive_recall) == (1, 1, 0.0)
    assert dev.false_negatives == ["sandbox.records.missing"]


def test_unlabeled_column_ignored():
    scan = _scan(_table(
        _column("last", Status.PERSONAL), _column("labeled"), _column("first", Status.PERSONAL),
    ))

    metrics = evaluate(scan, [_label("labeled", personal=False)])

    dev = metrics.splits["dev"]
    assert (dev.labeled, dev.tp, dev.fn, dev.fp, dev.tn) == (1, 0, 0, 0, 1)
    assert metrics.unlabeled == ["sandbox.records.first", "sandbox.records.last"]


def test_sensitive_recall_and_ambiguous():
    scan = _scan(_table(
        _column("sensitive", Status.AMBIGUOUS, sensitive=True),
        _column("missed", Status.PERSONAL),
        _column("ordinary", Status.AMBIGUOUS, sensitive=True),
    ))
    labels = [
        _label("sensitive", personal=True, sensitive=True),
        _label("missed", personal=True, sensitive=True),
        _label("ordinary", personal=False),
    ]

    dev = evaluate(scan, labels).splits["dev"]

    assert dev.sensitive_recall == 0.5
    assert (dev.ambiguous, dev.ambiguous_personal) == (2, 1)


def test_by_layer():
    name = _finding(Detector.NAME)
    pattern = _finding(Detector.PATTERN)
    below_threshold = _finding(Detector.PATTERN, CONFIDENCE_THRESHOLD / 2)
    scan = _scan(_table(
        _column("by_name", Status.PERSONAL, findings=[name, name, below_threshold]),
        _column("by_pattern", Status.PERSONAL, findings=[pattern]),
        _column("by_both", Status.PERSONAL, findings=[name, pattern]),
        _column("weak", Status.PERSONAL, findings=[below_threshold]),
        _column("mistaken", Status.PERSONAL, findings=[name, pattern]),
    ))
    labels = [
        _label(column.name, personal=column.name != "mistaken")
        for column in scan.tables[0].columns
    ]

    dev = evaluate(scan, labels).splits["dev"]

    assert dev.tp == 4
    assert dev.by_layer == {"name_only": 1, "pattern_only": 1, "both": 1}


def test_suppressions_counted():
    suppression = Suppression(rule_id="sample", context="metadata", detector=Detector.NAME)
    scan = _scan(_table(
        _column("first", suppressed=[suppression]),
        _column("second", suppressed=[suppression]),
        _column("unlabeled", suppressed=[suppression]),
    ))
    labels = [_label("first", personal=False), _label("second", personal=False)]

    assert evaluate(scan, labels).splits["dev"].suppressions == {"sample|metadata": 2}


def test_holdout_hides_errors(tmp_path, capsys):
    suppression = Suppression(
        rule_id="sealed_rule", context="sealed_context", detector=Detector.NAME,
    )
    scan = _scan(
        _table(_column("known"), _column("visible_unlabeled")),
        _table(
            _column("sealed_fp", Status.PERSONAL, suppressed=[suppression]),
            _column("sealed_unlabeled"),
            schema="sealed_schema", name="sealed_table",
        ),
        _table(_column("sealed_mixed_unlabeled"), name="sealed_mixed_table"),
    )
    labels = [
        _label("known", personal=False),
        _label(
            "sealed_fp", personal=False, split="holdout",
            schema="sealed_schema", table="sealed_table",
        ),
        _label(
            "sealed_fn", personal=True, split="holdout",
            schema="sealed_schema", table="sealed_table",
        ),
        _label("sealed_missing", personal=False, split="holdout", table="sealed_mixed_table"),
    ]

    metrics = evaluate(scan, labels)
    holdout = metrics.splits["holdout"]
    assert (holdout.labeled, holdout.fp, holdout.fn, holdout.tn) == (3, 1, 1, 1)
    assert holdout.false_positives is holdout.false_negatives is None
    assert holdout.suppressions == {"total": 1}
    assert metrics.unlabeled == ["sandbox.records.visible_unlabeled"]

    assert main(_cli_args(tmp_path, scan, labels)) == 0

    captured = capsys.readouterr()
    files = list((tmp_path / "results").iterdir())
    assert len(files) == 1
    assert re.fullmatch(r"metrics-\d{8}-\d{6}\.json", files[0].name)
    saved_text = files[0].read_text(encoding="utf-8")
    for output in (captured.out, captured.err, saved_text, repr(metrics)):
        assert "sealed_" not in output
    assert "3 columnas sin etiqueta" in captured.err
    assert "sandbox.records.visible_unlabeled" in captured.err
    saved = json.loads(saved_text)
    assert saved["unlabeled"] == metrics.unlabeled
    assert saved["splits"]["holdout"]["false_positives"] is None
    assert saved["splits"]["holdout"]["false_negatives"] is None
    assert saved["splits"]["holdout"]["suppressions"] == {"total": 1}


def test_division_by_zero(tmp_path, capsys):
    scan = _scan(_table(_column("ordinary")))
    labels = [_label("ordinary", personal=False)]

    metrics = evaluate(scan, labels)

    assert set(metrics.splits) == {"dev", "holdout"}
    assert metrics.splits["holdout"].labeled == 0
    dev = metrics.splits["dev"]
    assert dev.precision is dev.recall is dev.f1 is dev.sensitive_recall is None
    assert main(_cli_args(tmp_path, scan, labels)) == 0
    assert "Precisión n/a" in capsys.readouterr().out


def test_load_labels_preserves_utf8_and_quoted_note(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text(
        ",".join(LABEL_HEADER)
        + '\npublic,términos,año,dev,true,false,identifier,"nota, con coma"\n',
        encoding="utf-8",
    )

    assert load_labels(path) == [
        LabelRow("public", "términos", "año", "dev", True, False, "identifier", "nota, con coma"),
    ]


@pytest.mark.parametrize(
    ("header", "row", "error"),
    [
        (LABEL_HEADER[::-1], "", "encabezado"),
        (LABEL_HEADER, "s,t,c,prueba,true,false,,", "partición"),
        (LABEL_HEADER, "s,t,c,dev,True,false,,", "booleano"),
        (LABEL_HEADER, "s,t,c,dev,true,0,,", "booleano"),
        (LABEL_HEADER, "s,t,c,dev,true,false,", "fila"),
    ],
)
def test_load_labels_rejects_invalid_data(tmp_path, header, row, error):
    path = tmp_path / "labels.csv"
    path.write_text(",".join(header) + "\n" + row, encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        load_labels(path)


@pytest.mark.parametrize(
    ("argument", "content", "message"),
    [
        (0, None, "No se pudo leer el archivo de escaneo."),
        (0, '{"sealed_bad_input":', "El JSON del escaneo no es válido."),
        (0, '{"sealed_bad_input": 1}', "El JSON del escaneo no es válido."),
        (1, None, "No se pudo leer el archivo de etiquetas."),
        (1, "sealed_bad_input", "El archivo de etiquetas no es válido."),
    ],
)
def test_main_reports_input_errors_without_details(tmp_path, capsys, argument, content, message):
    args = _cli_args(tmp_path, _scan(), [])
    path = Path(args[argument])
    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf-8")

    assert main(args) == 1

    captured = capsys.readouterr()
    assert captured.err == message + "\n"
    assert captured.out == ""
    assert not (tmp_path / "results").exists()


def test_main_invalid_arguments_exit_with_code_two(capsys):
    with pytest.raises(SystemExit) as error:
        main(["scan.json", "labels.csv", "--sealed_bad_argument"])

    assert error.value.code == 2
    assert capsys.readouterr().err == "Los argumentos no son válidos. Consulte --help.\n"


@pytest.fixture
def legacy_scan():
    return {
        "schema_version": "1", "rastro_version": "0.0.0",
        "started_at": "2026-11-27T00:00:00Z", "finished_at": "2026-11-27T00:00:00Z",
        "source": {
            "engine": "postgresql", "database": "prueba", "user": "lector",
            "host": None, "port": None,
        },
        "settings": {"sample_size": 1, "schemas": [], "excluded_tables": [], "layers": ["name"]},
        "summary": {
            "tables": 1, "columns": 1, "personal": 1, "sensitive": 0,
            "ambiguous": 0, "failed_tables": 0,
        },
        "tables": [{
            "schema": "orbita", "name": "bitacora_lunar", "estimated_rows": 1,
            "sampled_rows": 1, "error": None, "columns": [{
                "name": "firma_orbital", "data_type": "text", "nullable": True,
                "null_ratio": 0.0, "status": "personal", "sensitive": False,
                "categories": ["identifier"], "masked_samples": [],
                "findings": [{
                    "category": "identifier", "sensitivity": "low", "confidence": 1.0,
                    "detector": "name", "rule_id": "firma", "evidence": "firma",
                }],
                "suppressed": [{"detector": "name", "rule_id": "codigo", "context": "lunar"}],
            }],
        }],
    }


def test_reads_v1_json(legacy_scan, tmp_path):
    text = json.dumps(legacy_scan)
    migrated = load_scan(text)
    current = Scan.model_validate({**legacy_scan, "schema_version": "2"})
    assert migrated == load_scan(current.to_json()) == current
    labels = [_label("firma_orbital", personal=True, schema="orbita", table="bitacora_lunar")]
    assert evaluate(migrated, labels) == evaluate(current, labels)
    assert evaluate(migrated, labels).splits["dev"].tp == 1
    args = _cli_args(tmp_path, current, labels)
    Path(args[0]).write_text(text, encoding="utf-8")
    assert main(args) == 0


@pytest.mark.parametrize("field", [
    "settings", "summary", "llm_review", "layers", "findings", "suppressed", "schema_version",
])
def test_rejects_v2_fields_in_v1_and_unknown_version(legacy_scan, tmp_path, capsys, field):
    column = legacy_scan["tables"][0]["columns"][0]
    if field in ("settings", "summary"):
        legacy_scan[field]["llm"] = None
    elif field == "llm_review":
        column[field] = None
    elif field == "layers":
        legacy_scan["settings"][field].append("llm")
    elif field == "schema_version":
        legacy_scan[field] = "3"
    else:
        column[field][0]["detector"] = "llm"

    text = json.dumps(legacy_scan)
    with pytest.raises(ValueError):
        load_scan(text)
    args = _cli_args(tmp_path, _scan(), [])
    Path(args[0]).write_text(text, encoding="utf-8")
    assert main(args) == 1
    captured = capsys.readouterr()
    assert captured.err == "El JSON del escaneo no es válido.\n"
    assert captured.out == ""


def test_sealed_split_is_private(tmp_path, capsys):
    suppression = Suppression(rule_id="lacre_regla", context="lacre_contexto", detector="pattern")
    scan = _scan(
        _table(_column("visible")),
        _table(
            _column("lacre_fp", Status.PERSONAL, suppressed=[suppression]),
            _column("lacre_sin_etiqueta"), schema="lacre_esquema", name="lacre_tabla",
        ),
        _table(_column("lacre_vecina"), schema="lacre_esquema", name="lacre_anexo"),
        _table(_column("lacre_otra"), name="lacre_compartida"),
    )
    labels = [
        _label("visible", personal=False), _label("reservada", split="holdout", personal=False),
        _label(
            "lacre_fp", split="sealed", personal=False, schema="lacre_esquema", table="lacre_tabla",
        ),
        _label("lacre_fn", split="sealed", personal=True, table="lacre_compartida"),
    ]
    metrics = evaluate(scan, labels)
    assert list(metrics.splits) == ["dev", "holdout", "sealed"]
    sealed = metrics.splits["sealed"]
    assert (sealed.labeled, sealed.fp, sealed.fn, sealed.tp, sealed.tn) == (2, 1, 1, 0, 0)
    assert sealed.false_positives is sealed.false_negatives is None
    assert sealed.suppressions == {"total": 1}
    assert metrics.unlabeled == []
    args = _cli_args(tmp_path, scan, labels)
    assert load_labels(Path(args[1])) == labels
    assert main(args) == 0
    captured = capsys.readouterr()
    saved = next((tmp_path / "results").glob("metrics-*.json")).read_text(encoding="utf-8")
    for output in (captured.out, captured.err, saved):
        assert "lacre_" not in output
    assert "Partición sealed" in captured.out
    assert "3 columnas sin etiqueta" in captured.err


def _reviewed(name, outcome, *, sensitive=False):
    upgraded = outcome == LLMOutcome.UPGRADED
    reason = "table_context" if upgraded else None
    findings = [Finding(
        detector=Detector.LLM, category="identifier", sensitivity="medium",
        confidence=CONFIDENCE_THRESHOLD, rule_id="llm", evidence=reason,
    )] if upgraded else []
    column = _column(
        name, Status.PERSONAL if upgraded else Status.AMBIGUOUS,
        findings=findings, sensitive=sensitive,
    )
    column.llm_review = LLMReview(outcome=outcome, reason=reason)
    return column


def _llm_scan(*tables, model="modelo-lunar", effort="low", cost=0.03):
    scan = _scan(*tables)
    scan.settings.layers = ["name", "pattern", "llm"]
    scan.settings.llm = LLMSettings(
        provider="openai", model=model, effort=effort, max_usd=1.0, max_columns=200,
        prompt_version="prueba", prices_verified_at="2026-11-27", dry_run=False,
    )
    outcomes = [
        col.llm_review.outcome for table in tables for col in table.columns if col.llm_review
    ]
    skipped_budget = outcomes.count(LLMOutcome.SKIPPED_BUDGET)
    skipped_limit = outcomes.count(LLMOutcome.SKIPPED_LIMIT)
    scan.summary.llm = LLMSummary(
        candidate_columns=len(outcomes),
        sent_columns=len(outcomes) - skipped_budget - skipped_limit,
        upgraded_columns=outcomes.count(LLMOutcome.UPGRADED), skipped_budget=skipped_budget,
        skipped_limit=skipped_limit, calls=4, failed_calls=1, invalid_items=2, input_tokens=120,
        cached_input_tokens=40, output_tokens=33, reasoning_tokens=11, cost_usd=cost,
        stopped_by_budget=False, duration_s=2.5,
    )
    return scan


def _several_args(tmp_path, scans, labels):
    args = _cli_args(tmp_path, scans[0], labels)
    extra_paths = []
    for index, scan in enumerate(scans[1:], start=2):
        path = tmp_path / f"scan-{index}.json"
        path.write_text(scan.to_json(), encoding="utf-8")
        extra_paths.append(str(path))
    return [args[0], *extra_paths, *args[1:]]


def _saved(tmp_path):
    path, = (tmp_path / "results").glob("metrics-*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_ablation_removes_only_upgrades():
    scan = _llm_scan(_table(
        _reviewed("bruma", "upgraded", sensitive=True),
        _column("nube", Status.PERSONAL),
        _column("vapor", Status.AMBIGUOUS, sensitive=True),
    ))
    labels = [_label(name, personal=True, sensitive=name != "nube") for name in
              ("bruma", "nube", "vapor")]
    ablation = evaluate(scan, labels).splits["dev"].ablation
    assert ablation["rules_llm"] == {
        "tp": 2, "fp": 0, "fn": 1, "tn": 0, "precision": 1, "recall": 2/3,
        "f1": 0.8, "sensitive_recall": 1,
    }
    assert ablation["rules_only"] == {
        "tp": 1, "fp": 0, "fn": 2, "tn": 0, "precision": 1, "recall": 1/3,
        "f1": 0.5, "sensitive_recall": 0,
    }
    assert ablation["delta"] == pytest.approx({
        "precision": 0, "recall": 1/3, "f1": 0.3, "sensitive_recall": 1,
    })


def test_no_llm_preserves_scores_in_every_split():
    scan = _scan(_table(_column("estela", Status.AMBIGUOUS, sensitive=True)))
    metrics = evaluate(scan, [
        _label("estela", personal=True, sensitive=True),
        _label("ausente", personal=False, split="sealed"),
    ])
    assert metrics.usage is None
    for split in metrics.splits.values():
        assert split.layer is None
        ablation = split.ablation
        assert ablation["rules_only"] == ablation["rules_llm"]
        for name in ("precision", "recall", "f1", "sensitive_recall"):
            assert ablation["delta"][name] == (None if getattr(split, name) is None else 0.0)


def test_layer_counts_only_labeled_candidates_and_distinguishes_unsent():
    outcomes = ("upgraded", "upgraded", "unchanged", "error", "skipped_budget", "skipped_limit")
    scan = _llm_scan(_table(
        *(_reviewed(f"onda{i}", outcome) for i, outcome in enumerate(outcomes)),
        _column("plana"), _reviewed("extra", "upgraded"),
    ))
    labels = [_label(f"onda{i}", personal=i in (0, 2, 3, 4)) for i in range(len(outcomes))]
    labels.append(_label("plana", personal=False))
    metrics = evaluate(scan, labels)
    assert metrics.splits["dev"].layer == {
        "candidates": 6, "sent": 4, "sent_ratio": 4/7,
        "upgraded": 2, "upgraded_personal": 1, "precision": 0.5,
        "candidates_personal": 4, "recovered": 1, "recall": 0.25,
        "false_positives": ["sandbox.records.onda1"],
        "false_negatives": [f"sandbox.records.onda{i}" for i in (2, 3, 4)],
    }
    empty = metrics.splits["holdout"].layer
    assert empty["precision"] is empty["recall"] is empty["sent_ratio"] is None


def test_layer_lists_sorted_dev_errors():
    scan = _llm_scan(_table(
        _reviewed("zeta", "upgraded"), _reviewed("omega", "error"),
        _reviewed("alfa", "upgraded"), _reviewed("beta", "skipped_budget"),
    ))
    labels = [_label(col.name, personal=col.name in ("omega", "beta"))
              for col in scan.tables[0].columns]
    layer = evaluate(scan, labels).splits["dev"].layer
    assert layer["false_positives"] == ["sandbox.records.alfa", "sandbox.records.zeta"]
    assert layer["false_negatives"] == ["sandbox.records.beta", "sandbox.records.omega"]


@pytest.mark.parametrize(("columns", "normalized"), [(200, 0.015), (0, None)])
def test_usage_from_scan_summary(columns, normalized):
    scan = _llm_scan()
    scan.summary.columns = columns
    assert evaluate(scan, []).usage == {
        "calls": 4, "failed_calls": 1, "invalid_items": 2, "input_tokens": 120,
        "cached_input_tokens": 40, "output_tokens": 33, "reasoning_tokens": 11,
        "cost_usd": 0.03, "cost_per_100_columns": normalized, "duration_s": 2.5,
    }


def test_three_runs_aggregate_optional_scores_and_unlabeled_union(tmp_path, capsys):
    scans = [
        _llm_scan(_table(
            *(_reviewed(name, "upgraded") for name in ("iris", "halo")[:count]),
            _column("compartida"), _column(f"extra{index}"),
        ), cost=cost)
        for index, (count, cost) in enumerate([(2, 0.05), (0, 0.02), (1, 0.02)])
    ]
    labels = [_label(name, personal=True) for name in ("iris", "halo")]
    assert main(_several_args(tmp_path, scans, labels)) == 0
    saved = _saved(tmp_path)
    assert [run["splits"]["dev"]["tp"] for run in saved["runs"]] == [2, 0, 1]
    assert saved["unlabeled"] == [f"sandbox.records.{name}" for name in
                                  ("compartida", "extra0", "extra1", "extra2")]
    assert set(saved["aggregate"]) == {"splits", "usage"}
    dev = saved["aggregate"]["splits"]["dev"]
    assert dev["ablation"]["rules_llm"]["recall"] == {"mean": 0.5, "min": 0, "max": 1}
    assert dev["layer"]["upgraded"] == {"mean": 1, "min": 0, "max": 2}
    assert dev["layer"]["precision"] == {"mean": 1, "min": 1, "max": 1}
    assert dev["sensitive_recall"] == dict.fromkeys(("mean", "min", "max"))
    usage = saved["aggregate"]["usage"]
    assert usage["cost_usd"] == pytest.approx({"mean": 0.03, "min": 0.02, "max": 0.05})
    assert "stopped_by_budget" not in usage
    for split in saved["aggregate"]["splits"].values():
        assert "split" not in split
        for group in (split, split["layer"]):
            assert "false_positives" not in group and "false_negatives" not in group
    out, err = capsys.readouterr()
    assert "Corridas 3" in out and all(word in out for word in ("media", "mín.", "máx."))
    assert "sandbox.records" not in out
    assert "4 columnas sin etiqueta" in err and err.count("sandbox.records.compartida") == 1


@pytest.mark.parametrize("difference", ["model", "effort", "disabled"])
def test_incomparable_runs_fail_without_metrics(tmp_path, capsys, difference):
    other = _scan() if difference == "disabled" else _llm_scan(**{difference: "diferente"})
    assert main(_several_args(tmp_path, [_llm_scan(), other], [])) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err == "Los escaneos no son comparables: deben usar el mismo modelo y esfuerzo de IA.\n"
    assert not (tmp_path / "results").exists()


@pytest.mark.parametrize("count", [1, 2])
def test_private_layer_errors_never_expose_names(tmp_path, capsys, count):
    tables, labels = [], []
    for split in ("holdout", "sealed"):
        schema, table = f"oculto_s_{split}", f"oculto_t_{split}"
        tables.append(_table(
            _reviewed("oculto_fp", "upgraded"), _reviewed("oculto_fn", "unchanged"),
            _column("oculto_extra"), schema=schema, name=table,
        ))
        for name, personal in [("oculto_fp", False), ("oculto_fn", True)]:
            labels.append(_label(name, personal=personal, split=split, schema=schema, table=table))
    assert main(_several_args(tmp_path, [_llm_scan(*tables)] * count, labels)) == 0
    saved = _saved(tmp_path)
    out, err = capsys.readouterr()
    assert "oculto_" not in out + err + json.dumps(saved)
    assert "2 columnas sin etiqueta" in err
    for run in saved.get("runs", [saved]):
        for split in ("holdout", "sealed"):
            layer = run["splits"][split]["layer"]
            assert layer["false_positives"] is layer["false_negatives"] is None


def test_single_v1_report_keeps_flat_structure(legacy_scan, tmp_path, capsys):
    labels = [_label("firma_orbital", personal=True, schema="orbita", table="bitacora_lunar")]
    args = _cli_args(tmp_path, _scan(), labels)
    Path(args[0]).write_text(json.dumps(legacy_scan), encoding="utf-8")
    assert main(args) == 0
    saved = _saved(tmp_path)
    assert set(saved) == {"splits", "unlabeled", "usage"}
    dev = saved["splits"]["dev"]
    assert saved["unlabeled"] == [] and dev["tp"] == dev["ablation"]["rules_llm"]["tp"] == 1
    out = capsys.readouterr().out
    assert all(label in out for label in ("Solo reglas:", "Reglas + IA:", "Diferencia:"))


def test_repeating_same_path_gives_identical_statistics(tmp_path):
    args = _cli_args(tmp_path, _scan(_table(_column("eco"))), [_label("eco", personal=False)])
    assert main([args[0], *args]) == 0
    saved = _saved(tmp_path)
    assert saved["runs"][0] == saved["runs"][1]
    assert saved["aggregate"]["usage"] is None
    dev = saved["aggregate"]["splits"]["dev"]
    assert dev["layer"] is None
    assert dev["ablation"]["rules_llm"]["tn"] == {"min": 1, "max": 1, "mean": 1}
