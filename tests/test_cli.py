import json

from typer.testing import CliRunner

from entity_matching.cli import app

runner = CliRunner()


def test_help_does_not_require_external_services():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "inspect-source" in result.output
    assert "serve-data" in result.output


def test_serve_data_cli_uses_explicit_root_and_port(monkeypatch, tmp_path):
    observed = []
    monkeypatch.setattr(
        "entity_matching.web.serve_data", lambda root, port: observed.append((root, port))
    )
    result = runner.invoke(app, ["serve-data", "--data-dir", str(tmp_path), "--port", "8789"])
    assert result.exit_code == 0
    assert observed == [(tmp_path, 8789)]


def test_serve_data_start_error_never_echoes_private_path(tmp_path):
    result = runner.invoke(
        app, ["serve-data", "--data-dir", str(tmp_path / "fabricated-private-root")]
    )
    assert result.exit_code == 1
    assert "fabricated-private-root" not in result.output


def test_validate_config(repository_root):
    result = runner.invoke(
        app,
        [
            "validate-config",
            "--source-config",
            str(repository_root / "configs/sources/tax_vthh.json"),
            "--domain-config",
            str(repository_root / "configs/domains/material_goods.json"),
        ],
    )
    assert result.exit_code == 0
    assert "provisional: True" in result.output


def test_inspect_fixtures_reports_counts_only(repository_root, fixture_paths):
    result = runner.invoke(
        app,
        [
            "inspect-source",
            "--rows",
            str(fixture_paths[0]),
            "--headers",
            str(fixture_paths[1]),
            "--source-config",
            str(repository_root / "configs/sources/tax_vthh.json"),
        ],
    )
    assert result.exit_code == 0
    output = json.loads(result.output)
    assert output["mode"] == "read_only_preflight"
    assert output["input_rows"] == output["valid_rows"] == 2
    assert "example:tenant-a" not in result.output
    assert "EX-027" not in result.output
    assert "FABRICATED PRIVATE" not in result.output


def test_blocked_rows_exit_nonzero(repository_root, fixture_paths, tmp_path):
    rows_path = tmp_path / "blocked.json"
    rows_path.write_text('[{"id":"row","saBillTaxID":"missing","description":"private"}]')
    result = runner.invoke(
        app,
        [
            "inspect-source",
            "--rows",
            str(rows_path),
            "--headers",
            str(fixture_paths[1]),
            "--source-config",
            str(repository_root / "configs/sources/tax_vthh.json"),
        ],
    )
    assert result.exit_code == 2
    assert json.loads(result.output)["reason_counts"] == {"HEADER_NOT_FOUND": 1}
    assert "private" not in result.output


def test_invalid_config_has_sanitized_cli_error(tmp_path):
    config_path = tmp_path / "bad.json"
    config_path.write_text('{"secret":"PRIVATE-CONFIG-VALUE"}')
    result = runner.invoke(app, ["validate-config", "--source-config", str(config_path)])
    assert result.exit_code == 1
    assert "PRIVATE-CONFIG-VALUE" not in result.output
