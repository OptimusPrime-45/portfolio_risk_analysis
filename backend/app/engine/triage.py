"""
Triage ranking - ordering an advisor's book by RECOVERABLE GOAL RISK.

This is the product's whole point in one function. Today's queue ranks by
`severity x affected_amount`, which answers "what breached?". This answers
"whose objective is slipping, how much of it can I get back, and how much is at
stake?"

THREE COMPONENTS
----------------
    goal_risk    = 1 - P(goal)                     how far off track
    recoverable  = best eligible delta-P, normalised   how much is fixable
    value        = portfolio value, normalised      how much is at stake

    triage_score = 100 * (w_risk*goal_risk + w_recover*recoverable + w_value*value)

A fourth dimension - time since last contact - is in the architecture but NOT
implemented: nothing in the schema records when an advisor last spoke to a
client. Inventing it from insight timestamps would be a proxy for activity, not
contact, and a ranking that quietly measures the wrong thing is worse than one
that measures less.

WHY UNRECOVERABLE CLIENTS STILL RANK HIGH
-----------------------------------------
A client who is badly off track with no eligible move scores 0 on
`recoverable` but full marks on `goal_risk`. They surface near the top, which is
right: they need a conversation about the goal itself - extend the horizon,
raise contributions, lower the target - not a trade. That is a partial answer to
PRD open question Q4, and it is a default rather than a settled decision.

Pure: no ORM, no I/O, no session.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional, Sequence


SCORE_QUANTIZE = Decimal("0.01")
COMPONENT_QUANTIZE = Decimal("0.0001")

#: Weights are GUESSES until spike S1 produces real data (flagged as an open
#: question in the architecture doc). Goal risk leads because being off track is
#: the thing the product exists to surface; recoverability outranks portfolio
#: size so the queue does not simply re-sort into an AUM ranking.
WEIGHT_GOAL_RISK = Decimal("0.50")
WEIGHT_RECOVERABLE = Decimal("0.30")
WEIGHT_VALUE = Decimal("0.20")

#: A recovered probability of this much or more counts as a full-marks fix.
#: 10 percentage points is a large, clearly worth-a-call improvement.
DELTA_NORMALISATION = Decimal("0.10")

#: Fallback when scoring_settings supplies no cap.
DEFAULT_VALUE_CAP = Decimal("10000000")


@dataclass(frozen=True)
class TriageInput:
    """One client's inputs to the ranking, already resolved from the database."""
    investor_id: str
    client_code: str
    full_name: str
    risk_category: str
    portfolio_value: Decimal
    probability: Optional[Decimal] = None
    best_delta_probability: Optional[Decimal] = None
    has_eligible_move: bool = False
    unranked_reason: Optional[str] = None


@dataclass
class TriageScore:
    """A client's position in the queue, with the components that produced it."""
    investor_id: str
    triage_score: Optional[Decimal]
    goal_risk: Optional[Decimal]
    recoverable: Optional[Decimal]
    value_at_stake: Optional[Decimal]
    is_ranked: bool
    unranked_reason: Optional[str] = None


def score_client(
    client: TriageInput,
    value_cap: Decimal = DEFAULT_VALUE_CAP,
    weight_goal_risk: Decimal = WEIGHT_GOAL_RISK,
    weight_recoverable: Decimal = WEIGHT_RECOVERABLE,
    weight_value: Decimal = WEIGHT_VALUE,
    delta_normalisation: Decimal = DELTA_NORMALISATION,
) -> TriageScore:
    """
    Score one client, or mark them explicitly unranked.

    A client with no probability is NOT scored zero and sorted to the bottom -
    that would read as "on track" when it means "we have no idea". They come back
    with is_ranked = False and the reason, so the UI can show them separately
    (PRD metric M6).
    """
    if client.probability is None:
        return TriageScore(
            investor_id=client.investor_id,
            triage_score=None,
            goal_risk=None,
            recoverable=None,
            value_at_stake=None,
            is_ranked=False,
            unranked_reason=client.unranked_reason or "No goal projection for this client.",
        )

    goal_risk = _clamp(Decimal("1") - client.probability)

    delta = client.best_delta_probability or Decimal("0")
    if delta <= Decimal("0") or not client.has_eligible_move:
        recoverable = Decimal("0")
    else:
        recoverable = _clamp(delta / delta_normalisation)

    if value_cap <= Decimal("0"):
        value_at_stake = Decimal("0")
    else:
        value_at_stake = _clamp(client.portfolio_value / value_cap)

    score = Decimal("100") * (
        (weight_goal_risk * goal_risk)
        + (weight_recoverable * recoverable)
        + (weight_value * value_at_stake)
    )

    return TriageScore(
        investor_id=client.investor_id,
        triage_score=score.quantize(SCORE_QUANTIZE, rounding=ROUND_HALF_UP),
        goal_risk=goal_risk.quantize(COMPONENT_QUANTIZE, rounding=ROUND_HALF_UP),
        recoverable=recoverable.quantize(COMPONENT_QUANTIZE, rounding=ROUND_HALF_UP),
        value_at_stake=value_at_stake.quantize(COMPONENT_QUANTIZE, rounding=ROUND_HALF_UP),
        is_ranked=True,
    )


def rank_clients(
    clients: Sequence[TriageInput],
    value_cap: Decimal = DEFAULT_VALUE_CAP,
) -> List[TriageScore]:
    """
    Score and order a book, highest triage score first.

    Ties break on goal risk, so between two clients with the same score the one
    further from their objective is called first.

    Unranked clients are returned too, at the end, flagged - never dropped. An
    advisor needs to know a client cannot be assessed just as much as they need
    the ranking itself.
    """
    scored = [score_client(client, value_cap=value_cap) for client in clients]

    ranked = [s for s in scored if s.is_ranked]
    unranked = [s for s in scored if not s.is_ranked]

    ranked.sort(
        key=lambda s: (s.triage_score or Decimal("0"), s.goal_risk or Decimal("0")),
        reverse=True,
    )

    return ranked + unranked


def _clamp(value: Decimal) -> Decimal:
    if value <= Decimal("0"):
        return Decimal("0")
    if value >= Decimal("1"):
        return Decimal("1")
    return value
