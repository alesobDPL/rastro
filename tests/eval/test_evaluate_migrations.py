import json
from pathlib import Path

import pytest

from eval import evaluate_migrations as evaluation
from eval.dataset.build import ColumnSpec, Dataset, Label, SchemaSpec, TableSpec, write_labels
from rastro.migrations.models import FileStatus


def _schema(name, split, columns):
    return SchemaSpec(
        name,
        split,
        [TableSpec(
            "datos",
            [
                ColumnSpec(column, sql_type, Label(personal, sensitive, None, ""))
                for column, sql_type, personal, sensitive in columns
            ],
            [("valor_sintetico",) * len(columns)],
        )],
    )


@pytest.fixture
def toy_dataset(tmp_path, monkeypatch):
    dataset = Dataset([
        _schema("demo", "dev", [
            ("diagnostico", "text", True, True),
            ("correo", "text", False, False),
            ("comentario", "text", True, True),
            ("notas", "text", False, False),
            ("cantidad", "integer", False, False),
        ]),
        _schema("reserva_privada", "holdout", [
            ("email", "text", False, False),
            ("entrada_privada", "integer", True, False),
        ]),
        _schema("esquema_sellado", "sealed", [("columna_sellada", "text", True, True)]),
    ])
    labels = tmp_path / "labels.csv"
    write_labels(dataset, labels)
    with labels.open("a", encoding="utf-8", newline="") as stream:
        stream.write("demo,datos,diagnostico,sealed,false,false,,\n")
    seeds = []

    def build_dataset(seed):
        seeds.append(seed)
        return dataset

    monkeypatch.setattr(evaluation, "build_dataset", build_dataset)
    return labels, seeds


def test_schema_ddl_preserves_dataset_types():
    schema = _schema("demo", "dev", [
        ("cantidad", "integer", False, False),
        ("importe", "numeric(8, 2)", False, False),
    ])
    assert evaluation._schema_ddl(schema) == (
        "CREATE TABLE demo.datos (cantidad integer, importe numeric(8, 2));\n"
    )


def test_metrics_and_private_splits(toy_dataset, monkeypatch, capsys):
    labels, seeds = toy_dataset
    collect_files = evaluation.collect_files
    build_check = evaluation.build_check
    roots = []

    def inspect_files(paths, *, root, **kwargs):
        roots.append(root)
        assert len(paths) == 2
        assert {root / path for path in paths} == set(root.iterdir())
        assert all(Path(path).suffix == ".sql" for path in paths)
        ddl = [(root / path).read_text(encoding="utf-8") for path in paths]
        assert sum("CREATE TABLE demo.datos" in text for text in ddl) == 1
        assert sum("CREATE TABLE reserva_privada.datos" in text for text in ddl) == 1
        assert all("sellad" not in text and "valor_sintetico" not in text for text in ddl)
        return collect_files(paths, root=root, **kwargs)

    def inspect_check(files, **kwargs):
        assert kwargs["compare_with_base"] is False
        assert kwargs["config"] is kwargs["base_config"] is None
        return build_check(files, **kwargs)

    monkeypatch.setattr(evaluation, "collect_files", inspect_files)
    monkeypatch.setattr(evaluation, "build_check", inspect_check)

    assert evaluation.main([str(labels), "--seed", "42"]) == 0
    assert seeds == [42]
    assert len(roots) == 1 and not roots[0].exists()

    output = capsys.readouterr()
    assert output.err == ""
    for private_name in ("sealed", "sellad", "reserva_privada", "email", "entrada_privada"):
        assert private_name not in output.out
    splits = json.loads(output.out)["splits"]
    assert splits == {
        "dev": {
            "tp": 1, "fp": 1, "fn": 1, "tn": 2,
            "precision": 0.5, "recall": 0.5, "sensitive_recall": 0.5,
            "ambiguous": 2, "ambiguous_personal": 1,
            "false_positives": ["demo.datos.correo"],
            "false_negatives": ["demo.datos.comentario"],
        },
        "holdout": {
            "tp": 0, "fp": 1, "fn": 1, "tn": 0,
            "precision": 0.0, "recall": 0.0, "sensitive_recall": None,
            "ambiguous": 0, "ambiguous_personal": 0,
        },
    }


@pytest.mark.parametrize("failure", ["columns", "unreadable", "missing"])
def test_incomplete_check_cleans_up_and_emits_no_metrics(
    failure, toy_dataset, tmp_path, monkeypatch, capsys,
):
    labels, _ = toy_dataset
    collect_files = evaluation.collect_files
    build_check = evaluation.build_check
    roots = []

    def track_root(paths, *, root, **kwargs):
        roots.append(root)
        return collect_files(paths, root=root, **kwargs)

    def incomplete_check(files, **kwargs):
        report = build_check(files, **kwargs)
        if failure == "columns":
            report.summary.columns_seen -= 1
        elif failure == "unreadable":
            report.files[0].status = FileStatus.UNREADABLE
            report.summary.analyzed_files -= 1
        else:
            report.files.pop()
            report.summary.analyzed_files -= 1
            report.summary.files -= 1
        return report

    monkeypatch.setattr(evaluation, "collect_files", track_root)
    monkeypatch.setattr(evaluation, "build_check", incomplete_check)
    output_path = tmp_path / "metrics.json"

    assert evaluation.main([str(labels), "-o", str(output_path)]) == 1
    assert len(roots) == 1 and not roots[0].exists()
    assert not output_path.exists()
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("El análisis de las migraciones quedó incompleto.")


def test_json_output_file(toy_dataset, tmp_path, capsys):
    labels, _ = toy_dataset
    output_path = tmp_path / "metrics.json"

    assert evaluation.main([str(labels), "-o", str(output_path)]) == 0
    assert json.loads(output_path.read_text(encoding="utf-8"))["splits"]["dev"]["tp"] == 1
    assert capsys.readouterr() == ("", "")


def test_invalid_seed_exits_with_spanish_message(capsys):
    with pytest.raises(SystemExit) as error:
        evaluation.main(["labels.csv", "--seed", "invalida"])

    assert error.value.code == 2
    assert capsys.readouterr().err == "Los argumentos no son válidos. Consulte --help.\n"


def test_read_error(tmp_path, capsys):
    assert evaluation.main([str(tmp_path / "missing.csv")]) == 1
    assert capsys.readouterr() == ("", "No se pudo leer el archivo de etiquetas.\n")


def test_write_error(toy_dataset, tmp_path, capsys):
    labels, _ = toy_dataset
    assert evaluation.main([str(labels), "-o", str(tmp_path)]) == 1
    assert capsys.readouterr() == ("", "No se pudo guardar el archivo de métricas.\n")
