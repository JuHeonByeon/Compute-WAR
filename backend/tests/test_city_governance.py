"""Actual v4 CityStore governance regressions. All cities/roles are fictional game overlays."""
import unittest, uuid
from backend.city_game import CityStore
from backend.city_governance import GovError, DEMO_SECONDS, ACTIVE_WINDOW_SECONDS, TERM_SECONDS


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.time = 100_000.0
        self.store = CityStore(":memory:", clock=lambda: self.time)
        self.db = self.store.db

    def tearDown(self):
        self.db.close()

    def resident(self, city="wonju", platform="desktop"):
        s = self.store.create_session(city, platform)
        return self.store.session("Bearer " + s["token"])

    def action(self, s, typ, **payload):
        self.store.tick()
        return self.store.action(s, uuid.uuid4().hex, self.store.version(), typ, payload)["data"]

    def assert_code(self, code, fun):
        with self.assertRaises(GovError) as e:
            fun()
        self.assertEqual(e.exception.code, code)

    def elect(self, voters, winner=None):
        winner = winner or voters[0]
        e = self.action(voters[0], "ELECTION_OPEN", scope="city")["election_id"]
        self.action(winner, "ELECTION_NOMINATE", election_id=e)
        for v in voters:
            self.action(v, "ELECTION_VOTE", election_id=e, candidate_id=winner["player_id"])
        self.assertEqual(self.action(voters[0], "ELECTION_FINALIZE", election_id=e)["winner_id"], winner["player_id"])
        return e

    def proposal(self, voters, typ, target):
        p = self.action(voters[0], "PROPOSAL_OPEN", type=typ, target_id=target)["proposal_id"]
        for v in voters:
            self.action(v, "PROPOSAL_VOTE", proposal_id=p, approve=True)
        return self.action(voters[0], "PROPOSAL_FINALIZE", proposal_id=p)

    def state(self, s):
        return self.store.state(s)

    def test_snapshot_duplicate_eligibility_and_plurality(self):
        a, b, foreign = self.resident(), self.resident(), self.resident("chuncheon")
        e = self.action(a, "ELECTION_OPEN", scope="city")
        self.assertEqual(e["eligible_count"], 2)
        eid = e["election_id"]
        late = self.resident()
        self.assert_code("NOT_ELIGIBLE", lambda: self.action(late, "ELECTION_NOMINATE", election_id=eid))
        self.assert_code("NOT_ELIGIBLE", lambda: self.action(foreign, "ELECTION_NOMINATE", election_id=eid))
        self.action(a, "ELECTION_NOMINATE", election_id=eid)
        self.assert_code("DUPLICATE_NOMINATION", lambda: self.action(a,"ELECTION_NOMINATE",election_id=eid))
        self.action(a, "ELECTION_VOTE", election_id=eid, candidate_id=a["player_id"])
        self.assert_code("DUPLICATE_BALLOT", lambda: self.action(a, "ELECTION_VOTE", election_id=eid, candidate_id=a["player_id"]))
        self.assert_code("VOTING_OPEN", lambda: self.action(a, "ELECTION_FINALIZE", election_id=eid))
        self.action(b, "ELECTION_VOTE", election_id=eid, candidate_id=a["player_id"])
        result = self.action(b, "ELECTION_FINALIZE", election_id=eid)
        self.assertEqual(result["winner_id"], a["player_id"])
        mayors = self.state(a)["governance"]["city_mayors"]
        self.assertEqual(mayors[0]["mayor_id"], a["player_id"])

    def test_tie_no_result_and_inactive_snapshot(self):
        a, b = self.resident(), self.resident()
        self.time += ACTIVE_WINDOW_SECONDS + 1
        # An opener's current action is counted; recently inactive other player is not.
        e = self.action(a, "ELECTION_OPEN", scope="city")
        self.assertEqual(e["eligible_count"], 1)
        self.time += DEMO_SECONDS + 1
        self.assertEqual(self.action(a, "ELECTION_FINALIZE", election_id=e["election_id"])["status"], "rejected")
        # Make both active via meaningful core actions.
        for s in (a,b):
            self.action(s, "BUILD", region_id=self.state(s)["capital_id"])
        e = self.action(a, "ELECTION_OPEN", scope="city")["election_id"]
        for s in (a,b):
            self.action(s, "ELECTION_NOMINATE", election_id=e)
            self.action(s, "ELECTION_VOTE", election_id=e, candidate_id=s["player_id"])
        self.assertEqual(self.action(a, "ELECTION_FINALIZE", election_id=e)["status"], "rejected")
        self.assertEqual(self.state(a)["governance"]["city_mayors"], [])

    def test_ranked_council_and_alliance_representative(self):
        ss = [self.resident() for _ in range(5)]
        a,b,c,d,e = ss
        ident = self.action(a, "ELECTION_OPEN", scope="city")["election_id"]
        for x in (a,b,c):
            self.action(x, "ELECTION_NOMINATE", election_id=ident)
        for s, candidate in zip(ss,(a,a,a,b,c)):
            self.action(s,"ELECTION_VOTE",election_id=ident,candidate_id=candidate["player_id"])
        self.action(a,"ELECTION_FINALIZE",election_id=ident)
        self.assertEqual({r["player_id"] for r in self.state(a)["governance"]["council"]},
                         {b["player_id"],c["player_id"]})
        self.assert_code("MAYOR_REQUIRED", lambda: self.action(b,"ELECTION_OPEN",scope="alliance"))
        ident = self.action(a,"ELECTION_OPEN",scope="alliance")["election_id"]
        self.assert_code("NOT_ELIGIBLE",lambda: self.action(b,"ELECTION_NOMINATE",election_id=ident))
        self.action(a,"ELECTION_NOMINATE",election_id=ident)
        self.action(a,"ELECTION_VOTE",election_id=ident,candidate_id=a["player_id"])
        self.action(a,"ELECTION_FINALIZE",election_id=ident)
        self.assertEqual(self.state(a)["governance"]["alliance_representatives"][0]["representative_id"], a["player_id"])

    def test_majority_join_recolor_and_same_alliance_reject(self):
        a,b,c, outsider = self.resident(),self.resident(),self.resident(),self.resident("chuncheon")
        self.elect([a,b,c])
        self.assert_code("MAYOR_REQUIRED",lambda:self.action(b,"PROPOSAL_OPEN",type="JOIN_ALLIANCE",target_id="novaris"))
        p = self.action(a,"PROPOSAL_OPEN",type="JOIN_ALLIANCE",target_id="novaris")["proposal_id"]
        self.action(a,"PROPOSAL_VOTE",proposal_id=p,approve=True)
        self.assert_code("VOTING_OPEN",lambda:self.action(a,"PROPOSAL_FINALIZE",proposal_id=p))
        self.assert_code("NOT_ELIGIBLE",lambda:self.action(outsider,"PROPOSAL_VOTE",proposal_id=p,approve=True))
        self.assert_code("DUPLICATE_BALLOT",lambda:self.action(a,"PROPOSAL_VOTE",proposal_id=p,approve=False))
        self.action(b,"PROPOSAL_VOTE",proposal_id=p,approve=True)
        self.action(c,"PROPOSAL_VOTE",proposal_id=p,approve=False)
        self.assertEqual(self.action(b,"PROPOSAL_FINALIZE",proposal_id=p)["status"],"finalized")
        state=self.state(a)
        self.assertEqual(state["me"]["alliance_id"],"novaris")
        mine=[r for r in state["regions"] if r["owner_id"]==a["player_id"]]
        self.assertEqual(mine[0]["alliance_id"],"novaris")
        self.time+=31
        self.assert_code("SAME_ALLIANCE",lambda:self.action(a,"PROPOSAL_OPEN",type="CITY_CONTEST",target_id="chuncheon"))

    def test_contest_capture_preserves_personal_tiles_and_protection(self):
        a,b = self.resident(),self.resident("chuncheon","mobile")
        self.elect([a]);self.elect([b])
        self.store.update_capacity(a["player_id"],"DESKTOP_HIGH_DEMO",0.5)
        cap=self.state(b)["capital_id"]
        self.action(b,"BUILD",region_id=cap)
        before=[tuple(r) for r in self.db.execute("SELECT id,owner_id,level FROM regions ORDER BY id")]
        cid=self.proposal([a],"CITY_CONTEST","chuncheon")["contest_id"]
        self.assert_code("CITY_CONTEST_ACTIVE",lambda:self.action(b,"PROPOSAL_OPEN",type="LEAVE_ALLIANCE",target_id=""))
        self.action(a,"CONTEST_SUPPORT",contest_id=cid)
        self.assert_code("DUPLICATE_SUPPORT",lambda:self.action(a,"CONTEST_SUPPORT",contest_id=cid))
        self.assert_code("CONTEST_OPEN",lambda:self.action(a,"CONTEST_FINALIZE",contest_id=cid))
        self.action(b,"CONTEST_SUPPORT",contest_id=cid)
        result=self.action(b,"CONTEST_FINALIZE",contest_id=cid)
        self.assertEqual(result["winner_city_id"],"wonju")
        self.assertEqual(self.state(b)["me"]["alliance_id"],"aster")
        after=[tuple(r) for r in self.db.execute("SELECT id,owner_id,level FROM regions ORDER BY id")]
        self.assertEqual(before,after)
        mine=[r for r in self.state(b)["regions"] if r["owner_id"]==b["player_id"]]
        self.assertEqual(mine[0]["level"],2)
        self.assertEqual(mine[0]["alliance_id"],"aster")

    def test_contest_tie_defender_and_leave(self):
        a,b=self.resident(),self.resident("chuncheon")
        self.elect([a]);self.elect([b])
        cid=self.proposal([a],"CITY_CONTEST","chuncheon")["contest_id"]
        self.action(a,"CONTEST_SUPPORT",contest_id=cid)
        self.action(b,"CONTEST_SUPPORT",contest_id=cid)
        self.assertEqual(self.action(a,"CONTEST_FINALIZE",contest_id=cid)["winner_city_id"],"chuncheon")
        self.assertEqual(self.state(b)["me"]["alliance_id"],"novaris")
        self.assert_code("CITY_COOLDOWN",lambda:self.action(a,"PROPOSAL_OPEN",type="LEAVE_ALLIANCE",target_id=""))
        self.time+=31
        self.assertEqual(self.proposal([a],"LEAVE_ALLIANCE","")["status"],"finalized")
        self.assertEqual(self.state(a)["me"]["alliance_id"],"solo_wonju")

    def test_seven_day_term_expiry_and_reelection(self):
        a,b,c = self.resident(),self.resident(),self.resident()
        eid=self.action(a,"ELECTION_OPEN",scope="city")["election_id"]
        self.action(a,"ELECTION_NOMINATE",election_id=eid)
        self.action(b,"ELECTION_NOMINATE",election_id=eid)
        for voter,candidate in ((a,a),(b,b),(c,a)):
            self.action(voter,"ELECTION_VOTE",election_id=eid,candidate_id=candidate["player_id"])
        self.action(a,"ELECTION_FINALIZE",election_id=eid)
        term_start=self.time
        eid=self.action(a,"ELECTION_OPEN",scope="alliance")["election_id"]
        self.action(a,"ELECTION_NOMINATE",election_id=eid)
        self.action(a,"ELECTION_VOTE",election_id=eid,candidate_id=a["player_id"])
        self.action(a,"ELECTION_FINALIZE",election_id=eid)
        # The core store test uses existing authenticated session context to
        # isolate office lifetime from the local demo's 8h bearer expiration.
        self.time=term_start+TERM_SECONDS-1
        gov=self.state(a)["governance"]
        self.assertEqual(gov["city_mayors"][0]["term_ends_at"],term_start+TERM_SECONDS)
        self.assertEqual(len(gov["council"]),1)
        self.assertEqual(len(gov["alliance_representatives"]),1)
        self.time+=1
        gov=self.state(a)["governance"]
        self.assertEqual(gov["city_mayors"],[])
        self.assertEqual(gov["council"],[])
        self.assertEqual(gov["alliance_representatives"],[])
        self.assert_code("MAYOR_REQUIRED",lambda:self.action(a,"PROPOSAL_OPEN",type="JOIN_ALLIANCE",target_id="novaris"))
        self.assert_code("MAYOR_REQUIRED",lambda:self.action(a,"ELECTION_OPEN",scope="alliance"))
        # Expired office doesn't block a new city election; the current action
        # refreshes opener eligibility even after the inactivity window.
        fresh=self.action(b,"ELECTION_OPEN",scope="city")["election_id"]
        self.action(b,"ELECTION_NOMINATE",election_id=fresh)
        self.action(b,"ELECTION_VOTE",election_id=fresh,candidate_id=b["player_id"])
        self.assertEqual(self.action(b,"ELECTION_FINALIZE",election_id=fresh)["winner_id"],b["player_id"])
        self.assertEqual(self.state(b)["governance"]["city_mayors"][0]["mayor_id"],b["player_id"])
        self.assertEqual(self.action(b,"PROPOSAL_OPEN",type="JOIN_ALLIANCE",target_id="novaris")["eligible_count"],1)

    def test_negative_vote_and_timeout(self):
        a,b=self.resident(),self.resident()
        self.elect([a,b])
        p=self.action(a,"PROPOSAL_OPEN",type="JOIN_ALLIANCE",target_id="novaris")["proposal_id"]
        self.action(a,"PROPOSAL_VOTE",proposal_id=p,approve=False)
        s=self.state(a)
        self.assertIs(s["governance"]["proposals"][0]["my_vote"],False)
        self.time+=DEMO_SECONDS+1
        self.assert_code("GOV_EXPIRED",lambda:self.action(b,"PROPOSAL_VOTE",proposal_id=p,approve=True))
        self.assertEqual(self.action(a,"PROPOSAL_FINALIZE",proposal_id=p)["status"],"rejected")
        self.assertEqual(self.state(a)["me"]["alliance_id"],"aster")


if __name__=="__main__":
    unittest.main()
