import re
from pathlib import Path

import pytest


@pytest.fixture
def readme():
    return (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")


def section(readme, heading):
    _, found, content = readme.partition(f"\n{heading}\n")
    assert found, f"Falta la sección «{heading}»."
    return re.split(r"\n#{1,3} ", content, maxsplit=1)[0]


def test_readme_measured_metrics(readme):
    sections = {
        "#resultados-2026-11-27": (
            "### Resultados (2026-11-27)", "2026-11-27", "`holdout`"
        ),
        "#resultados-con-la-capa-de-ia-2026-11-30": (
            "### Resultados con la capa de IA (2026-11-30)", "2026-11-30", "`sealed`"
        ),
        "#resultados-del-escaneo-de-código-2026-12-10": (
            "### Resultados del escaneo de código (2026-12-10)", "2026-12-10", "`holdout`"
        ),
        "#medición-frente-a-rastro-scan": (
            "### Medición frente a rastro scan", "2026-12-14", "`holdout`"
        ),
    }
    table = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section(readme, "## Métricas medidas").splitlines()
        if line.startswith("|")
    ]
    header, _, *rows = table
    assert header == [
        "Medición", "Fecha", "Versión", "Partición", "Precisión", "Exhaustividad",
        "Exhaustividad en sensibles",
    ]
    assert len(rows) == 4
    seen = set()
    for row in rows:
        assert len(row) == len(header)
        measurement, date, version, partition, *metrics = row
        link = re.fullmatch(r"\[.+\]\((#[^)]+)\)", measurement)
        assert link, f"Falta el enlace de la medición: {measurement}"
        anchor = link[1]
        assert anchor in sections, f"Sección de resultados inesperada: {anchor}"
        heading, expected_date, expected_partition = sections[anchor]
        assert (date, version, partition) == (expected_date, "0.1.0", expected_partition)
        reported_metrics = re.findall(r"\d+,\d+", section(readme, heading))
        for metric in metrics:
            assert metric in reported_metrics, f"La cifra {metric} no aparece en {heading}."
        seen.add(anchor)
    assert seen == sections.keys()


def test_readme_privacy_ci_demo(readme):
    introduction = section(readme, "## Privacy CI")
    gif = "https://raw.githubusercontent.com/alesobDPL/rastro/main/.github/assets/check-migrations.gif"
    assert re.search(r"!\[[^\]\n]+\]\(" + re.escape(gif) + r"\)", introduction)
    assert "https://github.com/alesobDPL/rastro-demo/pull/1" in introduction


def test_readme_docker(readme):
    docker = section(readme, "## Docker")
    assert "ghcr.io/alesobdpl/rastro" in docker
    assert "/usr/share/doc/rastro/" in docker
    assert "digest" in docker
    assert "docker compose up" not in docker
    assert "pip install -e" not in docker


def test_readme_action_hashes(readme):
    action = section(readme, "### Usar la action en un pull request")
    assert "https://github.com/alesobDPL/rastro/blob/main/requirements/action.lock" in action
    assert "--require-hashes" in action
