"""Independent API tests for fictional game-only unit economy with temporary DB."""
import os, sqlite3, tempfile, subprocess, json, unittest, sys, uuid, hashlib
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.city_main import app, store
import qa_play_android
Helpers=qa_play_android.PlayAndroidQA

class UnitsQA(unittest.TestCase):
    setUp=Helpers.setUp
    tearDown=Helpers.tearDown
    headers=Helpers.headers
    get=Helpers.get
    post=Helpers.post
    ok=Helpers.ok
    forbidden=Helpers.forbidden
    join=Helpers.join
    state=Helpers.state
    action_body=Helpers.action_body
    action=Helpers.action
    claim=Helpers.claim
    assert_android_denials=Helpers.assert_android_denials

    def unit_state(self,tok):
        return self.state(tok)['me']['units']
    def items(self,tok):
        return {u['id']:u for u in self.unit_state(tok)['items']}
    def catalog(self,tok):
        return {v['kind']:v for v in self.unit_state(tok)['catalog']}
    def advance(self,n):
        self.t[0]+=n
    def reject(self,tok,kind,payload):
        r=self.post('/actions',self.action_body(tok,kind,payload),tok)
        self.assertTrue(400<=r.status_code<500,r.text)
        return r.json()
    def produce(self,tok,kind='TANK'):
        before=self.items(tok)
        self.action(tok,'UNIT_PRODUCE',{'kind':kind})
        added=set(self.items(tok))-set(before)
        self.assertEqual(len(added),1)
        return next(iter(added))
    def elect(self,tok):
        a=self.action(tok,'ELECTION_OPEN',{'scope':'city'})['election_id']
        self.action(tok,'ELECTION_NOMINATE',{'election_id':a})
        self.action(tok,'ELECTION_VOTE',{'election_id':a,'candidate_id':self.state(tok)['me']['id']})
        self.action(tok,'ELECTION_FINALIZE',{'election_id':a})
    def contest(self,a,target):
        p=self.action(a,'PROPOSAL_OPEN',{'type':'CITY_CONTEST','target_id':target})['proposal_id']
        self.action(a,'PROPOSAL_VOTE',{'proposal_id':p,'approve':True})
        self.action(a,'PROPOSAL_FINALIZE',{'proposal_id':p})
        return self.state(a)['governance']['contests'][-1]['id']
    def restart(self):
        self.client.__exit__(None,None,None)
        self.client=TestClient(app);self.client.__enter__()
        store().clock=lambda:self.t[0]

    def test_01_catalog_timed_production_exact_resource_currency(self):
        a=self.join()['token'];s=self.state(a)['me'];us=s['units'];c=self.catalog(a)
        self.assertEqual(us['limit'],5)
        self.assertEqual(us['contribution_cap'],150)
        self.assertEqual(set(c),{'TANK','AIRCRAFT'})
        self.assertEqual(c['TANK']['production_seconds'],30)
        self.assertEqual(c['AIRCRAFT']['production_seconds'],60)
        self.assertEqual(c['TANK']['production_cost'],{'food':30,'materials':45,'energy':20})
        self.assertEqual(c['AIRCRAFT']['production_cost'],{'food':40,'materials':60,'energy':30})
        unit=self.produce(a,'TANK')
        m=self.state(a)['me']
        self.assertEqual(m['coins'],s['coins'])
        self.assertEqual(m['cp'],0)
        self.assertEqual(m['resources'],{k:s['resources'][k]-c['TANK']['production_cost'][k] for k in s['resources']})
        self.assertEqual(m['units']['ready_power'],0)
        self.assertEqual(self.items(a)[unit]['status'].lower(),'producing')
        self.advance(29);self.assertEqual(self.unit_state(a)['ready_power'],0)
        self.advance(1);self.assertEqual(self.unit_state(a)['ready_power'],25)
        self.assertEqual(self.items(a)[unit]['status'].lower(),'ready')

    def test_02_strict_payload_owner_insufficient_and_idempotence(self):
        a,b=self.join()['token'],self.join('chuncheon')['token']
        for payload in [{'kind':'TANK','power':9999},{'kind':'INVALID'},{'kind':'TANK','cost':0},{'kind':None},{'kind':[]},{'kind':{}}]:
            self.reject(a,'UNIT_PRODUCE',payload)
        self.assertEqual(self.items(a),{})
        body=self.action_body(a,'UNIT_PRODUCE',{'kind':'AIRCRAFT'})
        out=self.ok(self.post('/actions',body,a))
        before=self.state(a)['me']
        again=self.ok(self.post('/actions',body,a));self.assertEqual(out,again)
        self.assertEqual(before,self.state(a)['me'])
        unit=next(iter(self.items(a)))
        self.assertEqual(self.items(b),{})
        self.reject(b,'UNIT_REPAIR',{'unit_id':unit})
        self.reject(a,'UNIT_REPAIR',{'unit_id':unit})
        # 100 initial materials minus 60 = 40, insufficient even for TANK (45)
        self.reject(a,'UNIT_PRODUCE',{'kind':'TANK'})
        self.assertEqual(len(self.items(a)),1)
        self.reject(a,'UNIT_REPAIR',{'unit_id':unit,'cost':0})
        self.assert_android_denials(a,True);self.assert_android_denials(a,False)

    def test_03_cap_and_restart_no_free_units(self):
        a=self.join()['token'];self.advance(2400);self.state(a)
        for _ in range(5):self.produce(a,'AIRCRAFT')
        u=self.unit_state(a);self.assertEqual(u['occupied'],5);self.assertEqual(u['ready_power'],0)
        self.reject(a,'UNIT_PRODUCE',{'kind':'TANK'})
        self.advance(59)
        self.restart()
        self.assertEqual(self.unit_state(a)['ready_power'],0)
        self.assertEqual(set(self.items(a)),{i['id'] for i in u['items']})
        self.advance(1)
        self.assertEqual(self.unit_state(a)['ready_power'],150)
        self.assertEqual(len(self.items(a)),5)
        self.reject(a,'UNIT_PRODUCE',{'kind':'AIRCRAFT'})

    def test_04_contest_lock_snapshot_damage_cooldown_no_repeat(self):
        a,b=self.join('wonju')['token'],self.join('chuncheon')['token']
        self.elect(a);self.elect(b)
        self.advance(2400);self.state(a);self.state(b)
        # Reactivate elections if necessary; term is seven days, well within.
        A=[self.produce(a,'AIRCRAFT') for _ in range(5)]
        B=[self.produce(b,'TANK') for _ in range(4)]
        self.advance(60)
        self.assertEqual(self.unit_state(a)['ready_power'],150)
        self.assertEqual(self.unit_state(b)['ready_power'],100)
        cid=self.contest(a,'chuncheon')
        sa=self.action(a,'CONTEST_SUPPORT',{'contest_id':cid});self.assertEqual(sa['unit_points'],150)
        lockedA={i for i,u in self.items(a).items() if u['status']=='engaged'}
        self.assertTrue(lockedA)
        self.assertEqual(len(lockedA),4)
        self.assertEqual(sum(u['power'] for i,u in self.items(a).items() if i in lockedA),160)
        self.reject(a,'CONTEST_SUPPORT',{'contest_id':cid})
        for i in lockedA:self.reject(a,'UNIT_REPAIR',{'unit_id':i})
        # Defender supplies one more unit AFTER support; not in support snapshot.
        sb=self.action(b,'CONTEST_SUPPORT',{'contest_id':cid});self.assertEqual(sb['unit_points'],100)
        lockedB={i for i,u in self.items(b).items() if u['status']=='engaged'}
        self.assertTrue(lockedB)
        extra=self.produce(b,'TANK')
        self.assertNotIn(extra,lockedB)
        before_extra=self.items(b)[extra].copy()
        # Independent deterministic fixture: set a known seed ONLY in the temporary
        # private test DB, selecting one that damages at least one of the locked IDs.
        # Production API does not expose or accept any seed; verify that first.
        self.assertNotIn('seed',json.dumps(self.state(a)))
        with sqlite3.connect(self.db) as db:
            seed=db.execute('SELECT seed FROM unit_contest_seeds WHERE contest_id=?',(cid,)).fetchone()[0]
            def rolled(test_seed,i):
                return int.from_bytes(hashlib.sha256(f'{test_seed}:{cid}:{i}'.encode()).digest()[:8],'big')%100
            chosen=seed
            for k in range(100):
                if any(rolled(chosen,i)<30 for i in lockedA|lockedB):break
                chosen=hashlib.sha256(f'isolated-fixture-{k}'.encode()).hexdigest()
            expected={i for i in lockedA|lockedB if rolled(chosen,i)<30}
            self.assertTrue(expected)
            db.execute('UPDATE unit_contest_seeds SET seed=? WHERE contest_id=?',(chosen,cid))
        final=self.action_body(a,'CONTEST_FINALIZE',{'contest_id':cid})
        out=self.ok(self.post('/actions',final,a))
        afterA,afterB=self.items(a),self.items(b)
        self.assertEqual(before_extra,afterB[extra])
        self.assertTrue(all(afterA[i]['status'] in ('damaged','cooldown') for i in lockedA))
        self.assertTrue(all(afterB[i]['status'] in ('damaged','cooldown') for i in lockedB))
        for items,locked in [(afterA,lockedA),(afterB,lockedB)]:
            for i,u in items.items():
                if 'damage' in u['status'].lower():self.assertIn(i,locked)
        self.assertEqual(out,self.ok(self.post('/actions',final,a)))
        self.reject(a,'CONTEST_FINALIZE',{'contest_id':cid})
        self.restart()
        self.assertEqual(self.items(a),afterA);self.assertEqual(self.items(b),afterB)
        damaged=[(tok,i) for tok,items in [(a,afterA),(b,afterB)] for i,u in items.items() if 'damage' in u['status'].lower()]
        self.assertEqual({i for _,i in damaged},expected)
        print('CONTEST_QA_LOCKED',len(lockedA),len(lockedB),'DAMAGED',len(damaged),'isolated deterministic fixture',flush=True)
        # Cooldown blocks repairs; eligibility and exact cost validated for first damaged unit if sampled.
        if damaged:
            tok,i=damaged[0];self.reject(tok,'UNIT_REPAIR',{'unit_id':i})
            self.advance(60)
            m=self.state(tok)['me'];u=self.items(tok)[i];cost=u['repair_cost'];seconds=u['repair_seconds']
            self.action(tok,'UNIT_REPAIR',{'unit_id':i})
            self.assertEqual(self.state(tok)['me']['resources'],{k:m['resources'][k]-cost[k] for k in cost})
            self.assertIn('repair',self.items(tok)[i]['status'].lower())
            self.advance(seconds-1);self.assertIn('repair',self.items(tok)[i]['status'].lower())
            self.restart();self.assertIn('repair',self.items(tok)[i]['status'].lower())
            self.advance(1);self.assertEqual(self.items(tok)[i]['status'].lower(),'ready')
        else:
            print('REPAIR_NOT_SAMPLED: no damage this randomized fixture; cannot claim repair runtime verified',flush=True)

    def test_05_actual_prior_checkout_migration_and_persistence(self):
        old=Path(__file__).resolve().parents[2]/'compute-war-map-first'
        if not (old/'backend/city_main.py').exists():self.skipTest('prior source checkout unavailable')
        # Generate old-schema database via actual prior app, not a shortened schema.
        p=Path(self.tmp.name)/'old.sqlite3'
        env=os.environ.copy();env.update(CW_V4_DATABASE=str(p),PYTHONPATH=str(old/'.pydeps')+os.pathsep+str(old))
        script="""from fastapi.testclient import TestClient
from backend.city_main import app
import json
with TestClient(app) as c:
 r=c.post('/api/v4/session',json={'city_id':'wonju','platform':'mobile'},headers={'User-Agent':'ComputeWarAndroid/4.0'})
 r.raise_for_status();t=r.json()['token']
 s=c.get('/api/v4/state',headers={'Authorization':'Bearer '+t,'User-Agent':'ComputeWarAndroid/4.0'}).json()
 print(json.dumps({'t':t,'me':s['me'],'capital_id':s['capital_id']}))
"""
        q=subprocess.run([sys.executable,'-c',script],cwd=old,env=env,capture_output=True,text=True,timeout=20)
        self.assertEqual(q.returncode,0,q.stderr)
        oldstate=json.loads(q.stdout.splitlines()[-1])
        with sqlite3.connect(p) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='game_units'").fetchone())
        self.client.__exit__(None,None,None);os.environ['CW_V4_DATABASE']=str(p);self.db=str(p)
        self.client=TestClient(app);self.client.__enter__();self.t[0]=store().now();store().clock=lambda:self.t[0]
        a=oldstate['t'];new=self.state(a)
        self.assertEqual(new['capital_id'],oldstate['capital_id'])
        for k in ('id','owned_count','coins','client_scope','platform','resources'):
            self.assertEqual(new['me'][k],oldstate['me'][k])
        self.assertEqual(self.unit_state(a)['items'],[])
        u=self.produce(a)
        self.restart();self.assertIn(u,self.items(a))
        self.advance(30);self.assertEqual(self.items(a)[u]['status'],'ready')

if __name__=='__main__':
    unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(UnitsQA)).wasSuccessful() or sys.exit(1)
