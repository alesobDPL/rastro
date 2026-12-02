from pathlib import Path

import pytest
from typer.testing import CliRunner

from eval.compare import main as compare_scans
from eval.dataset.build import DEFAULT_SEED, build_dataset
from eval.dataset.load import load_dataset
from rastro.cli import app

pytestmark = [pytest.mark.integration, pytest.mark.mysql]


def test_scan_postgres_mysql_equivalent(pg_url, mysql_url, tmp_path, monkeypatch, capsys):
    repository = Path(__file__).resolve().parents[2]
    load_dataset(pg_url, DEFAULT_SEED)
    load_dataset(mysql_url, DEFAULT_SEED)
    dataset = build_dataset(DEFAULT_SEED)

    scan_options = ["--no-config", "--sample-size", "200"]
    for schema in dataset.schemas:
        scan_options.extend(["--schema", schema.name])

    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    pg_scan = tmp_path / "pg.json"
    mysql_scan = tmp_path / "mysql.json"
    for url, destination in ((pg_url, pg_scan), (mysql_url, mysql_scan)):
        result = runner.invoke(app, ["scan", url, *scan_options, "-o", destination.name])
        if result.exit_code != 0:
            pytest.fail(f"Falló el escaneo de {destination.name}.", pytrace=False)

    monkeypatch.chdir(repository)
    capsys.readouterr()
    exit_code = compare_scans([str(pg_scan), str(mysql_scan)])
    output = capsys.readouterr()
    assert exit_code == 0, output.out + output.err
    assert "equivalentes" in output.out, output.out + output.err
