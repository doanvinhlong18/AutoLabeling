"""Retired execution APIs fail closed; current jobs and V5 review stay available."""

import json

import pytest
from typer.testing import CliRunner

from entity_matching.annotation.labeling_contracts import (
    parse_labeling_config,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_job_contracts import parse_labeling_job_config
from entity_matching.annotation.labeling_review import parse_work_review_packet
from entity_matching.cli import app


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_retired_labeler_configs_and_results_are_not_dispatched(version):
    with pytest.raises(ValueError, match="Only current V5"):
        parse_labeling_config(
            json.dumps({"schema_version": f"candidate_labeling_config.v{version}"})
        )
    with pytest.raises(ValueError, match="Only current V5"):
        parse_labeling_result(
            json.dumps({"schema_version": f"candidate_labeling_result.v{version}"})
        )
    with pytest.raises(ValueError, match="Only current V5"):
        parse_work_review_packet(
            json.dumps({"schema_version": f"candidate_review_packet.v{version}"})
        )


def test_retired_job_config_is_not_implicitly_upgraded():
    with pytest.raises(ValueError, match="Only current job"):
        parse_labeling_job_config('{"schema_version":"candidate_labeling_job_config.v1"}')


@pytest.mark.parametrize(
    "command",
    [
        "run-assisted",
        "prepare-assisted",
        "assisted-demo",
        "prepare-optimized40",
        "run-optimized40",
        "run-labeling",
    ],
)
def test_retired_paid_execution_commands_are_removed(command):
    result = CliRunner().invoke(app, [command, "--help"])
    assert result.exit_code == 2 and "No such command" in result.output


def test_current_job_command_and_source_bound_review_are_available():
    for command in ("run-labeling-job", "import-labeling-job-review", "pack-labeling-job-review"):
        result = CliRunner().invoke(app, [command, "--help"])
        assert result.exit_code == 0
