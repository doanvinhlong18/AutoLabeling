import sqlite3

import pytest

from entity_matching.annotation.labeling_contracts import SourceLabelingConfig
from entity_matching.annotation.labeling_decision_policy import DECISION_POLICY_PIN
from entity_matching.annotation.labeling_diagnostics import safe_finish_reason, safe_stop_reason
from entity_matching.annotation.labeling_runtime import CallLedger


def test_legacy_rows_do_not_acquire_fabricated_stop_reasons():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE calls(seq INTEGER PRIMARY KEY,code TEXT)")
    db.execute("INSERT INTO calls VALUES(1,'accepted')")
    CallLedger(
        db, SourceLabelingConfig(provider="fixture", decision_policy_sha256=DECISION_POLICY_PIN)
    )
    assert db.execute("SELECT stop_reason,finish_reason,turn_attempt FROM calls").fetchone() == (
        None,
        None,
        None,
    )


@pytest.mark.parametrize("value", ["FABRICATED-PRIVATE", [], {}])
def test_finish_diagnostics_allowlist_untrusted_values(value):
    assert safe_finish_reason(value) == "other" and safe_stop_reason(value) == "other"
