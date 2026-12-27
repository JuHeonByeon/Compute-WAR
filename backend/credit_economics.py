"""Offline illustrative game-credit valuation, not a wallet or runtime mint.

Amounts are integer USD cents representing settled cash accounting inputs.
The caller must independently establish their truth. This module has no network,
no storage, no settlement verifier, no player IDs and no game connection.
A quote is not a balance, a promise of redemption or proof of payment/work.
"""
from dataclasses import dataclass

BPS = 10_000
MAX_INPUT_CENTS = 100_000_000  # bound the planning calculation


def _int(value: int, name: str, maximum: int = MAX_INPUT_CENTS) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f'{name} must be a whole number from 0 to {maximum}')
    return value


@dataclass(frozen=True)
class CreditQuote:
    gross_cents: int
    deductions_cents: int
    eligible_cents: int
    allocation_bps: int
    hypothetical_game_credits: int
    unallocated_cents: int
    live_grant: bool = False
    redeemable: bool = False


def quote_compute_credits(*, settled_cents: int, direct_cost_cents: int,
                          reserve_cents: int, accepted: bool,
                          settlement_final: bool, allocation_bps: int) -> CreditQuote:
    """Model one accepted, settled work result; one credit models one eligible cent.

    Direct costs and a reserve are deducted once. A bounded, disclosed allocation
    rate is then applied. When the result is not accepted or cash is not settled,
    the quote is zero. Only an illustrative value is returned--never issued credits.
    """
    gross = _int(settled_cents, 'settled_cents')
    cost = _int(direct_cost_cents, 'direct_cost_cents')
    reserve = _int(reserve_cents, 'reserve_cents')
    share = _int(allocation_bps, 'allocation_bps', BPS)
    if type(accepted) is not bool or type(settlement_final) is not bool:
        raise ValueError('accepted and settlement_final must be booleans')
    deductions = cost + reserve
    net = max(0, gross - deductions) if accepted and settlement_final else 0
    model_credits = net * share // BPS
    return CreditQuote(gross, deductions, net, share, model_credits, net-model_credits)


def quote_purchased_credits(*, settled_cents: int, deductions_cents: int,
                            settlement_final: bool, allocation_bps: int) -> CreditQuote:
    """Model a future authorized purchase, not a payment or entitlement.

    Deductions may represent actual store fees, tax, refunds or other reserved
    obligations. No mock purchase is enabled by this pure calculation.
    """
    return quote_compute_credits(settled_cents=settled_cents,
                                 direct_cost_cents=deductions_cents, reserve_cents=0,
                                 accepted=True, settlement_final=settlement_final,
                                 allocation_bps=allocation_bps)
