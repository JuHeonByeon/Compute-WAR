import unittest
from backend.credit_economics import quote_compute_credits, quote_purchased_credits


class OfflineCreditEconomics(unittest.TestCase):
    def quote(self, **kwargs):
        fields = dict(settled_cents=100, direct_cost_cents=30, reserve_cents=20,
                      accepted=True, settlement_final=True, allocation_bps=10000)
        fields.update(kwargs)
        return quote_compute_credits(**fields)

    def test_accepted_settled_net(self):
        q = self.quote()
        self.assertEqual((q.eligible_cents, q.hypothetical_game_credits), (50, 50))
        self.assertFalse(q.live_grant)
        self.assertFalse(q.redeemable)

    def test_pending_failed_or_unprofitable_work(self):
        for fields in [dict(accepted=False), dict(settlement_final=False), dict(direct_cost_cents=101)]:
            self.assertEqual(self.quote(**fields).hypothetical_game_credits, 0)

    def test_allocation_rounds_down_without_overissue(self):
        q = self.quote(settled_cents=101, allocation_bps=5000)
        self.assertEqual((q.eligible_cents, q.hypothetical_game_credits, q.unallocated_cents), (51, 25, 26))

    def test_purchased_illustration_only(self):
        q = quote_purchased_credits(settled_cents=100, deductions_cents=20,
                                    settlement_final=True, allocation_bps=10000)
        self.assertEqual(q.hypothetical_game_credits, 80)
        self.assertFalse(q.live_grant)
        self.assertEqual(quote_purchased_credits(settled_cents=100, deductions_cents=20,
            settlement_final=False, allocation_bps=10000).hypothetical_game_credits, 0)

    def test_bad_types_and_bounds(self):
        for fields in [dict(settled_cents=True), dict(settled_cents=-1), dict(settled_cents=1.2),
                       dict(allocation_bps=10001), dict(accepted=1), dict(settlement_final='yes')]:
            with self.assertRaises(ValueError): self.quote(**fields)
