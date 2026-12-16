import re

import pytest
from typer.testing import CliRunner

from rastro import __version__
from rastro.cli import app

runner = CliRunner()


@pytest.mark.parametrize("args", [[], ["comando-inexistente"]])
def test_version_exits_before_checking_the_command(args):
    result = runner.invoke(app, ["--version", *args], prog_name="rastro")

    assert result.exit_code == 0
    assert result.stdout == f"rastro {__version__}\n"
    assert result.stderr == ""


def test_no_arguments_still_requires_a_command():
    result = runner.invoke(app, [], prog_name="rastro")

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Missing command." in result.stderr


@pytest.mark.parametrize("command", ["scan", "scan-code", "report", "check-migrations"])
def test_subcommand_help_keeps_its_own_options(command):
    result = runner.invoke(app, [command, "--help"], prog_name="rastro", terminal_width=120)

    assert result.exit_code == 0
    assert result.stderr == ""
    help_text = re.sub(r"\x1b\[[\d;]*m", "", result.stdout)
    assert f"rastro {command} " in help_text
    assert "--help" in help_text
    assert "--version" not in help_text
