"""Summarize audit events with pandas and plot their counts with Matplotlib."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .models import DecisionOutcome

if TYPE_CHECKING:
    from .simulation import AuditEntry


ALLOW_COLOR = "#26704a"
DENY_COLOR = "#aa382e"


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


def plot_audit_summary(summary: AuditSummary) -> Figure:
    """Return one figure with the outcome and denial-reason charts side by side."""
    height = max(4, 1.5 + 0.35 * len(summary.denial_counts))
    figure = Figure(figsize=(10, height), layout="constrained")
    outcomes, denials = figure.subplots(1, 2)
    _draw_outcomes(outcomes, summary)
    _draw_denials(denials, summary)
    return figure


def plot_audit_charts(summary: AuditSummary) -> tuple[Figure, Figure]:
    """Return separate figures for outcomes and denial reasons, in that order."""
    height = max(4, 1.5 + 0.35 * len(summary.denial_counts))
    outcomes = Figure(figsize=(5.5, height), layout="constrained")
    denials = Figure(figsize=(5.5, height), layout="constrained")
    _draw_outcomes(outcomes.subplots(), summary)
    _draw_denials(denials.subplots(), summary)
    return outcomes, denials


def _show_empty_chart(axis: Axes, message: str) -> None:
    """Replace the chart axes with a centered empty-state message."""
    axis.text(0.5, 0.5, message, ha="center", va="center")
    axis.set_axis_off()


def _draw_outcomes(axis: Axes, summary: AuditSummary) -> None:
    """Draw the allow and deny counts or explain that the audit is empty."""
    axis.set_title("Access decisions")
    if summary.total_requests == 0:
        _show_empty_chart(axis, "No requests submitted yet")
        return

    counts = summary.outcome_counts
    axis.bar(counts.index, counts, color=[ALLOW_COLOR, DENY_COLOR])
    axis.set_ylabel("Requests")
    axis.yaxis.set_major_locator(MaxNLocator(integer=True))


def _draw_denials(axis: Axes, summary: AuditSummary) -> None:
    """Draw denial counts by reason and distinguish the two empty states."""
    axis.set_title("Denial reasons")
    if summary.denial_counts.empty:
        message = (
            "No denied requests"
            if summary.total_requests
            else "No requests submitted yet"
        )
        _show_empty_chart(axis, message)
        return

    axis.barh(summary.denial_labels, summary.denial_counts, color=DENY_COLOR)
    axis.invert_yaxis()
    axis.set_xlabel("Requests")
    axis.xaxis.set_major_locator(MaxNLocator(integer=True))
