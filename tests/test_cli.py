from typer.testing import CliRunner

from openfetch.cli.main import app


runner = CliRunner()


def test_fetch_help_exposes_source_specific_options():
    result = runner.invoke(app, ["fetch", "--help"])

    assert result.exit_code == 0
    assert "--satellite" in result.output
    assert "--product" in result.output
    assert "--latitude" in result.output
    assert "--longitude" in result.output
    assert "--radius-km" in result.output
    assert "--maxradiuskm" in result.output
