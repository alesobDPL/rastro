import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

REPOSITORY = "alesobDPL/rastro"
REPOSITORY_PATH = f"/{REPOSITORY.lower()}/"
BLOB = f"https://github.com/{REPOSITORY}/blob/main/"
RAW = f"https://raw.githubusercontent.com/{REPOSITORY}/main/"
MARKDOWN_LINK = re.compile(
    r"(?P<image>!)?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\(\s*<?(?P<target>[^)\s<>]*)"
)


class HtmlLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        self.links.extend(
            (value or "", name == "src") for name, value in attrs if name in {"src", "href"}
        )


@pytest.fixture
def readme():
    return (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")


@pytest.fixture
def readme_prose(readme):
    return re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", readme, flags=re.M | re.S)


@pytest.fixture
def links(readme_prose):
    html = HtmlLinks()
    html.feed(readme_prose)
    return html.links + [
        (match["target"], bool(match["image"])) for match in MARKDOWN_LINK.finditer(readme_prose)
    ]


def section(readme, heading):
    _, found, content = readme.partition(f"\n## {heading}\n")
    assert found, f"Falta la sección «{heading}»."
    return content.split("\n## ", 1)[0]


def test_readme_uses_absolute_links(links):
    for target, image in links:
        url = urlsplit(target)
        is_https = url.scheme == "https" and url.hostname
        is_anchor = target.startswith("#") and url.fragment
        assert is_https or is_anchor, (
            f"El destino debe ser una URL HTTPS o un ancla: {target!r}"
        )
        assert not re.search(r"(?:^|/)docs/privado(?:/|$)", unquote(url.path)), (
            f"El enlace apunta a documentación privada: {target}"
        )
        if (
            url.hostname in {"github.com", "raw.githubusercontent.com"}
            and url.path.lower().startswith(REPOSITORY_PATH)
        ):
            assert target.startswith(RAW if image else BLOB), f"URL incorrecta del repo: {target}"


def test_readme_anchors_match_github_headings(readme_prose, links):
    anchors = set()
    for heading in re.findall(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", readme_prose, re.M):
        slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
        anchor = slug
        suffix = 0
        while anchor in anchors:
            suffix += 1
            anchor = f"{slug}-{suffix}"
        anchors.add(anchor)

    missing = {unquote(target[1:]) for target, _ in links if target.startswith("#")} - anchors
    assert not missing, f"Hay anclas sin título: {sorted(missing)}"


def test_readme_installs_from_pypi_first(readme):
    commands = re.findall(r"^pip install .+$", section(readme, "Instalación"), re.M)
    assert commands[:1] == ["pip install rastro-cl"]
    for extra in ("code", "mysql", "llm"):
        assert f'pip install "rastro-cl[{extra}]"' in commands


def test_readme_keeps_clone_setup_in_development(readme):
    development = section(readme, "Desarrollo")
    assert 'pip install -e ".[dev]"' in development
    commands = (r"\bpip[ \t]+install[ \t]+-e\b", r"\bdocker compose (?:--profile mysql )?up\b")
    outside_development = readme.replace(development, "", 1)
    for command in commands:
        assert not re.search(command, outside_development)
    assert "docker compose up -d db" in development
    assert "docker compose --profile mysql up -d" in development
    assert "localhost:54329" not in outside_development
    assert "localhost:33069" not in outside_development
    assert "RASTRO_DB_URL" in section(readme, "Instalación") + section(readme, "Uso")


def test_readme_documents_evaluation_from_clone(readme_prose):
    assert re.search(
        r"evaluación\s+\(`eval/`\)\s+solo\s+se\s+(?:puede\s+)?reproduc\w*\s+desde\s+un\s+clon",
        readme_prose,
    )


def test_readme_uses_current_package_name_and_cli_messages(readme):
    assert not re.search(r"\bpip[ \t]+install[ \t]+[\"']?rastro(?![\w-])|\brastro\[", readme)
    code_scan = section(readme, "Escaneo de código (extra `code`)")
    assert 'pip install "rastro-cl[code]"' in code_scan
    assert (
        'Para escanear código instala rastro-cl[code]: pip install "rastro-cl[code]".' in code_scan
    )
    assert (
        "La versión de Semgrep instalada es anterior a la mínima (1.188.0); "
        "reinstala rastro-cl[code]." in code_scan
    )
    assert 'pip install "rastro-cl[mysql]"' in section(readme, "MySQL")
    assert 'pip install "rastro-cl[llm]"' in section(readme, "Capa de IA (opcional)")
