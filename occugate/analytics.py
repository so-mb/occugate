"""Summarize audit events with pandas and plot their counts with Matplotlib."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd

from .models import DecisionOutcome

if TYPE_CHECKING:
    from .simulation import AuditEntry



@dataclass(frozen=True)
class AuditSummary:
    """Outcome counts and denial counts indexed by reason code.

    Outcome counts include both ALLOW and DENY, even when either is zero.
    Denial counts include only reasons observed in the audit history.
    """

    outcome_counts: pd.Series
    denial_counts: pd.Series

    @property
    def total_requests(self) -> int:
        """Return the number of submitted requests across both outcomes."""
        return int(self.outcome_counts.sum())

    @property
    def denial_labels(self) -> list[str]:
        """Format the reason codes for display in the order of the denial counts."""
        return [
            reason.replace("_", " ").capitalize() for reason in self.denial_counts.index
        ]


def summarize_audit(entries: Iterable["AuditEntry"]) -> AuditSummary:
    """Count decisions and group denied requests by reason code."""
    rows = list(entries)
    outcomes = pd.Series([row.outcome for row in rows], dtype=str)
    reasons = pd.Series(
        [row.reason_code for row in rows if row.outcome == DecisionOutcome.DENY.value],
        dtype=str,
    )
    labels = [result.value for result in DecisionOutcome]
    counts = outcomes.value_counts().reindex(labels, fill_value=0)
    return AuditSummary(counts, reasons.value_counts())
