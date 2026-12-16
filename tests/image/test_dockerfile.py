import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def check_base(lines):
    bases = [line for line in lines if re.match(r"FROM\b", line, re.I)]
    assert len(bases) == 1
    assert re.fullmatch(r"FROM python:3\.12-slim@sha256:[0-9a-f]{64}", bases[0])
    assert "# python:3.12-slim (3.12.16-slim-trixie), linux/amd64, resuelto el 2026-12-16" in lines
    assert not any(re.match(r"#\s*syntax\s*=", line, re.I) for line in lines)


def check_ignore(content):
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    rules = [line for line in lines if not line.startswith("#")]
    assert rules[0] == "*"
    exceptions = {"!dist", "!requirements/image.lock", "!docker/image", "!LICENSE", "!NOTICE"}
    assert sorted(line for line in rules if line.startswith("!")) == sorted(exceptions)
    assert set(rules[1:]) <= exceptions | {"**/__pycache__", "**/*.pyc"}


def test_image_definition():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    lines = [line.strip() for line in re.sub(r"[ \t]*\\\n[ \t]*", " ", content).splitlines()]
    check_base(lines)
    install = "python -I -m pip install --no-cache-dir"
    notices = "python -I docker/image/third_party_notices.py"
    output = "/usr/share/doc/rastro/THIRD_PARTY_NOTICES.txt"
    mount = "RUN --mount=type=bind,target=/tmp/rastro-build cd /tmp/rastro-build && "
    lock = mount + install + " --require-hashes --no-deps -r requirements/image.lock"
    wheel = (
        mount
        + 'WHEEL="$(python -I docker/image/verify_wheel.py dist)" && '
        + install
        + ' --no-deps "$WHEEL"'
    )
    copy = "COPY LICENSE NOTICE /usr/share/doc/rastro/"
    generate = mount + f"{notices} --licenses-dir docker/image/licenses > {output}"
    assert [line for line in lines if re.match(r"(COPY|ADD)\b", line, re.I)] == [copy]
    assert len([line for line in lines if "pip install" in line]) == 2
    assert all(";" not in line for line in lines if line.startswith("RUN "))
    required = [
        "ARG VERSION",
        'LABEL org.opencontainers.image.source="https://github.com/alesobDPL/rastro"',
        'LABEL org.opencontainers.image.version="$VERSION"',
        'LABEL org.opencontainers.image.licenses="Apache-2.0 AND CC-BY-4.0"',
        lock,
        wheel,
        copy,
        generate + f" && {notices} --check {output}",
        "ENV HOME=/home/rastro",
        "USER 10001",
        "WORKDIR /work",
        'ENTRYPOINT ["rastro"]',
    ]
    positions = [lines.index(instruction) for instruction in required]
    assert positions == sorted(positions)


def test_dockerignore():
    check_ignore((ROOT / ".dockerignore").read_text(encoding="utf-8"))


def test_unpinned_base_rejected():
    content = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        check_base(re.sub(r"@sha256:[0-9a-f]{64}", "", content).splitlines())


def test_extra_exception_rejected():
    content = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        check_ignore(content + "\n!docs\n")
