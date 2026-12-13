import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from rastro.code.models import CodeFindingKind, Sink

ROOT = Path(__file__).resolve().parents[3]
RULES = ROOT / "src/rastro/code/rules"
EXPECTED_SINKS = {
    "python": {
        "rastro.python.logging": Sink.LOGGING,
        "rastro.python.print": Sink.PRINT,
        "rastro.python.segment": Sink.SEGMENT,
        "rastro.python.mixpanel": Sink.MIXPANEL,
        "rastro.python.posthog": Sink.POSTHOG,
        "rastro.python.sentry": Sink.SENTRY,
    },
    "javascript": {
        "rastro.js.console": Sink.CONSOLE,
        "rastro.js.logger": Sink.LOGGING,
        "rastro.js.segment": Sink.SEGMENT,
        "rastro.js.mixpanel": Sink.MIXPANEL,
        "rastro.js.posthog": Sink.POSTHOG,
        "rastro.js.sentry": Sink.SENTRY,
        "rastro.js.amplitude": Sink.AMPLITUDE,
        "rastro.js.gtag": Sink.GTAG,
        "rastro.js.meta_pixel": Sink.META_PIXEL,
        "rastro.js.data_layer": Sink.DATA_LAYER,
    },
}
LOG_SINKS = {Sink.LOGGING, Sink.PRINT, Sink.CONSOLE}
ARGUMENT = "(..., $ARG, ...)"
KEYWORD_ARGUMENT = "(..., $K=$ARG, ...)"


@pytest.fixture(params=tuple(EXPECTED_SINKS))
def rules_config(request):
    language = request.param
    config = RULES / f"{language}.yml"
    return language, yaml.safe_load(config.read_text(encoding="utf-8"))["rules"]


def test_rules_have_expected_ids_and_metadata(rules_config):
    language, rules = rules_config
    expected_sinks = EXPECTED_SINKS[language]
    python = language == "python"

    assert sorted(rule["id"] for rule in rules) == sorted(expected_sinks)
    for rule in rules:
        sink = expected_sinks[rule["id"]]
        category = (
            CodeFindingKind.PII_IN_LOGS
            if sink in LOG_SINKS
            else CodeFindingKind.PII_TO_THIRD_PARTY
        )
        assert rule["languages"] == (["python"] if python else ["javascript", "typescript"])
        assert rule["severity"] == "INFO"
        assert rule["metadata"] == {
            "rastro_category": category,
            "sink": sink,
            "rastro_message": "key_arg" if python else "arg",
        }
        assert rule["message"] == ("$K|$ARG" if python else "$ARG")


def test_rules_bind_each_argument(rules_config):
    language, rules = rules_config
    for rule in rules:
        clauses = rule.get("patterns", [rule])
        pattern_either = next(
            (clause["pattern-either"] for clause in clauses if "pattern-either" in clause),
            None,
        )
        alternatives = pattern_either if pattern_either is not None else clauses
        patterns = {clause["pattern"] for clause in alternatives if "pattern" in clause}
        assert patterns, rule["id"]

        if language == "python":
            assert pattern_either, rule["id"]
            positional = {
                pattern.removesuffix(ARGUMENT)
                for pattern in patterns
                if pattern.endswith(ARGUMENT)
            }
            assert positional, rule["id"]
            assert patterns == {
                callee + suffix
                for callee in positional
                for suffix in (ARGUMENT, KEYWORD_ARGUMENT)
            }, rule["id"]
        else:
            assert all(pattern.endswith(ARGUMENT) for pattern in patterns), rule["id"]


def test_rules_declare_exclusions_for_overlapping_receivers(rules_config):
    language, rules = rules_config
    if language == "python":
        rule_id = "rastro.python.mixpanel"
        expected_exclusions = {"analytics.$METHOD(...)", "posthog.$METHOD(...)"}
    else:
        rule_id = "rastro.js.logger"
        expected_exclusions = {
            "console.$LEVEL(...)",
            "console?.$LEVEL(...)",
            "window.console.$LEVEL(...)",
            "window.console?.$LEVEL(...)",
            "window?.console.$LEVEL(...)",
            "window?.console?.$LEVEL(...)",
            "globalThis.console.$LEVEL(...)",
            "globalThis.console?.$LEVEL(...)",
            "globalThis?.console.$LEVEL(...)",
            "globalThis?.console?.$LEVEL(...)",
        }
    rule = next(rule for rule in rules if rule["id"] == rule_id)

    assert {part["pattern-not"] for part in rule["patterns"] if "pattern-not" in part} == (
        expected_exclusions
    )


@pytest.mark.parametrize("language", EXPECTED_SINKS)
def test_rules_in_wheel_sources(language):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git no está disponible para verificar los archivos ignorados.")
    config = RULES / f"{language}.yml"
    relative = config.relative_to(ROOT).as_posix()
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = settings["tool"]["hatch"]["build"]["targets"]["wheel"]

    assert config.is_file(), f"Falta el archivo de reglas {relative}."
    assert any(config.is_relative_to(ROOT / package) for package in wheel["packages"])
    result = subprocess.run(
        [git, "check-ignore", "-q", "--", relative],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1, f"Git no pudo confirmar la inclusión de {relative}."
