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
    assert len(rows) == 5
    anchors = []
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
        anchors.append(anchor)
    ai, rules, code, migrations = (
        "#resultados-con-la-capa-de-ia-2026-11-30",
        "#resultados-2026-11-27",
        "#resultados-del-escaneo-de-código-2026-12-10",
        "#medición-frente-a-rastro-scan",
    )
    assert anchors == [ai, ai, rules, code, migrations]
    assert rows[0][0].startswith("[Solo reglas (`rastro scan`)]")
    assert rows[0][3:] == ["`sealed`", "0,500", "0,327", "0,000"]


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


def test_readme_sealed_is_the_best_estimate(readme):
    for heading in ("## Métricas medidas", "### Resultados (2026-11-27)"):
        content = section(readme, heading)
        sentences = [s for s in re.split(r"(?<=\.)\s|\n", content) if "mejor estim" in s]
        assert sentences, f"Falta la mejor estimación en {heading}."
        for sentence in sentences:
            assert "holdout" not in sentence
            assert "sealed" in sentence or "sellado" in sentence
        assert re.search(r"ninguna columna sensible", content)


@pytest.mark.parametrize(
    ("heading", "keywords"),
    [
        (
            "## Capa de IA (opcional)",
            ("credencial", "camelCase", "JSON", "pperez", "OPENAI_BASE_URL"),
        ),
        (
            "## Capa de IA (opcional)",
            ("código 0", "3 llamadas", "failed_calls", "skipped_budget", "stderr", "cortada"),
        ),
        (
            "## Reportes y rastro.yml",
            ("forma", "verificador", "host", "puerto", "dato interno", "rastro report"),
        ),
        (
            "### Límites de Privacy CI",
            (
                "`DO`", "SELECT … INTO", "CREATE TYPE", "PREPARE", "/*!",
                "ALTER TABLE t * ADD COLUMN", "a mano", "sin aviso",
            ),
        ),
        (
            "## Límites conocidos de esta versión",
            ("`jsonb`", "no personal", "5 valores no nulos"),
        ),
        (
            "### Qué no detecta",
            (
                "user.email.lower()", "rut.strip()", "JSON.stringify(user)", "vars(user)",
                'f"{user}"', "{...user}",
            ),
        ),
    ],
)
def test_readme_describes_behaviour(readme, heading, keywords):
    content = section(readme, heading)
    missing = [keyword for keyword in keywords if keyword not in content]
    assert not missing, f"Faltan en «{heading}»: {missing}"


def test_readme_says_samples_are_stored_masked(readme):
    introduction = readme.split("\n## ", 1)[0]
    assert "nunca se guardan" not in introduction
    assert re.search(r"enmascarad\w* en el JSON", introduction)


def test_readme_docker_current_version_and_host_database(readme):
    docker = section(readme, "## Docker")
    assert "ghcr.io/alesobdpl/rastro:0.1.1" in docker
    assert "0.1.0" not in docker
    assert '--user "$(id -u):$(id -g)"' in docker
    assert "10001" in docker
    assert "-e RASTRO_DB_URL " in docker
    assert "--add-host=host.docker.internal:host-gateway" in docker
    assert not re.search(r"://[^\s/]*:[^\s/]*@", docker)


def test_readme_introduction_states_the_ai_exception(readme):
    introduction = readme.split("\n## ", 1)[0]
    keywords = ("salvo", "`--llm`", "OpenAI", "(#capa-de-ia-opcional)", "ya enmascaradas")
    missing = [keyword for keyword in keywords if keyword not in introduction]
    assert not missing, f"Faltan en la introducción: {missing}"


def test_readme_docker_host_database_listening_only_on_loopback(readme):
    docker = section(readme, "## Docker")
    keywords = ("`127.0.0.1`", "escuchar", "interfaz que usa Docker", "todas las redes")
    missing = [keyword for keyword in keywords if keyword not in docker]
    assert not missing, f"Faltan en «## Docker»: {missing}"
