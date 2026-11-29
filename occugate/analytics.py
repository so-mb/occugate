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
    events = pd.DataFrame(
        ((entry.outcome, entry.reason_code) for entry in entries),
        columns=["outcome", "reason_code"],
    )
    outcomes = [outcome.value for outcome in DecisionOutcome]
    outcome_counts = events["outcome"].value_counts().reindex(outcomes, fill_value=0)
    denied = events.loc[events["outcome"] == DecisionOutcome.DENY.value, "reason_code"]
    return AuditSummary(outcome_counts, denied.value_counts())


