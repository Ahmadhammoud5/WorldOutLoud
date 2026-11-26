"""Native capability and existing browser boundary regression tests; no real models."""
import os, unittest
from unittest.mock import patch
from uuid import uuid4
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend.main import app
from backend.integration.local import LocalAccess, launch_code

class NativePairingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED":"0"}))
        self.origin='https://192.168.1.20:8443';self.now=[1000.0]
        self.client=self.enterContext(TestClient(app,base_url=self.origin,client=('192.168.1.30',1234)))
        self.local=LocalAccess('https://localhost:8443','k'*40,clock=lambda:self.now[0],lan_origin=self.origin,announce=lambda _:None)
        app.state.local_access=self.local
        self.rows={};owner=self
        class Integration:
            async def close(self):pass
            async def control(self,name,*args):
                if name=='create':
                    value={'id':str(uuid4()),'token':str(uuid4()),'protocol':'1.0','expires_at':'2026-12-01T12:00:00Z'}
                    owner.rows[value['id']]=value;return value
                if name=='authorize':
                    value=owner.rows.get(args[0])
                    if not value or args[1]!=value['token']:raise HTTPException(401,'Expired')
                    return value
                if name=='delete':owner.rows.pop(args[0],None)
            call=control
        app.state.integration=Integration();app.state.gpu_budget=None;app.state.transcriber=None;app.state.assistant=None
        self.headers={'X-WOL-Native':'1'}
    def pair(self):
        code,_=self.local.pairing_code();return self.client.post('/native/pair',headers=self.headers,json={'code':code})
    def auth(self,token):return {**self.headers,'Authorization':'Bearer '+token}
    def test_pair_single_use_no_cookie_and_no_operator_secret(self):
        code,_=self.local.pairing_code();response=self.pair()
        self.assertEqual(response.status_code,200);self.assertNotIn('set-cookie',response.headers)
        self.assertNotIn('k'*40,response.text);self.assertEqual(response.json()['expires_in'],28800)
        self.assertEqual(self.client.post('/native/pair',headers=self.headers,json={'code':code}).status_code,401)
    def test_wrong_expired_malformed_and_shared_lockout(self):
        code,_=self.local.pairing_code();self.now[0]+=901
        self.assertEqual(self.client.post('/native/pair',headers=self.headers,json={'code':code}).status_code,401)
        self.assertEqual(self.client.post('/native/pair',headers=self.headers,json={'code':'１２３４５６'}).status_code,422)
        for _ in range(4):self.client.post('/native/pair',headers=self.headers,json={'code':'badbad'})
        # Schema rejections do not redeem or bypass shared counter. Valid ASCII wrong codes do.
        wrong='000000' if self.local.pairing['code']!='000000' else '111111'
        for _ in range(4):self.client.post('/native/pair',headers=self.headers,json={'code':wrong})
        self.assertEqual(self.pair().status_code,429)
        self.now[0]+=31;self.assertEqual(self.pair().status_code,200)
    def test_private_exact_origin_tls_and_browser_headers(self):
        for extra in ({'Origin':self.origin},{'Sec-Fetch-Site':'same-origin'},{'X-WOL-Native':''},{'Host':'evil.example:8443'}):
            code,_=self.local.pairing_code()
            self.assertEqual(self.client.post('/native/pair',headers={**self.headers,**extra},json={'code':code}).status_code,403)
        code,_=self.local.pairing_code()
        public=TestClient(app,base_url=self.origin,client=('203.0.113.3',1))
        self.assertEqual(public.post('/native/pair',headers=self.headers,json={'code':code}).status_code,403)
        self.assertEqual(self.client.post('http://192.168.1.20:8443/native/pair',headers=self.headers,json={'code':code}).status_code,400)
        loop=TestClient(app,base_url='https://localhost:8443',client=('127.0.0.1',1))
        self.assertEqual(loop.post('/native/pair',headers=self.headers,json={'code':code}).status_code,403)
    def test_lifecycle_consent_isolation_idempotence_revocation(self):
        a=self.pair().json()['token'];b=self.pair().json()['token']
        create=lambda token,consent=True:self.client.post('/native/session',headers=self.auth(token),json={'consent':consent,'language':'fr'})
        self.assertEqual(create(a,False).status_code,422)
        first=create(a);self.assertEqual(first.status_code,201);self.assertEqual(first.json(),create(a).json())
        second=create(b).json();self.assertNotEqual(first.json()['id'],second['id'])
        self.assertEqual(self.client.delete('/native/session',headers=self.auth(a)).status_code,204)
        self.assertNotIn(first.json()['id'],self.rows);self.assertIn(second['id'],self.rows)
        self.assertEqual(self.client.delete('/native/grant',headers=self.auth(a)).status_code,204)
        self.assertEqual(create(a).status_code,401)
        self.assertEqual(self.client.post('/sessions/'+second['id']+'/frames',files={'image':('x.jpg',b'x','image/jpeg')},data={'sequence':1,'sampled_at':1}).status_code,401)
        self.assertEqual(self.client.post('/sessions/'+second['id']+'/assistant/ask',files={'audio':('x.wav',b'x','audio/wav')}).status_code,401)
    def test_shared_grant_budget_and_expiration_restart(self):
        for _ in range(4):self.assertEqual(self.pair().status_code,200)
        self.assertEqual(self.pair().status_code,429)
        token=next(iter(self.local.cookies));self.now[0]+=28801
        self.assertEqual(self.client.delete('/native/session',headers=self.auth(token)).status_code,401)
        self.assertEqual(self.pair().status_code,200)
        self.local.cookies.clear()
        self.assertEqual(self.client.delete('/native/session',headers=self.auth(token)).status_code,401)
    def test_web_cookie_cannot_authorize_native_and_browser_security_unchanged(self):
        response=self.client.post('/local/bootstrap',headers={'X-WOL-Local':'1','Origin':self.origin,'X-WOL-Pair':self.local.pairing_code()[0]})
        self.assertEqual(response.status_code,200);cookie=self.client.cookies.get('wol_local')
        self.assertEqual(self.client.post('/native/session',headers=self.auth(cookie),json={'consent':True}).status_code,401)
        self.assertEqual(self.client.post('/local/session',headers={'X-WOL-Local':'1','Origin':self.origin},json={'consent':True}).status_code,403)
        self.assertEqual(self.client.post('/local/session',headers={'X-WOL-Local':'1','X-WOL-CSRF':response.json()['csrf']},json={'consent':True}).status_code,403)

    def test_concurrent_start_is_idempotent_and_disconnect_cannot_recreate_session(self):
        import asyncio
        from starlette.requests import Request
        from backend.integration.native import session, disconnect
        from backend.integration.routes import Consent
        token=self.pair().json()['token']
        def request(method):
            return Request({'type':'http','scheme':'https','server':('192.168.1.20',8443),
                'client':('192.168.1.30',1234),'root_path':'','path':'/native/session',
                'query_string':b'','method':method,'app':app,
                'headers':[(b'host',b'192.168.1.20:8443'),(b'x-wol-native',b'1'),
                           (b'authorization',('Bearer '+token).encode())]})
        original=app.state.integration.control
        async def slow(name,*args):
            if name=='create':await asyncio.sleep(0.02)
            return await original(name,*args)
        app.state.integration.control=slow
        async def check():
            a,b=await asyncio.gather(session(request('POST'),Consent(consent=True)),session(request('POST'),Consent(consent=True)))
            self.assertEqual(a,b);self.assertEqual(len(self.rows),1)
            await disconnect(request('DELETE'))
            with self.assertRaises(HTTPException):await session(request('POST'),Consent(consent=True))
            self.assertFalse(self.rows)
        asyncio.run(check())

    def test_explicit_local_hostname_is_native_only_and_not_a_wildcard(self):
        from backend.integration.native import configure_origin
        configure_origin(self.local,'https://mac-fixture.local:8443')
        alias=TestClient(app,base_url='https://mac-fixture.local:8443',client=('192.168.1.30',1))
        code,_=self.local.pairing_code()
        self.assertEqual(alias.post('/native/pair',headers=self.headers,json={'code':code}).status_code,200)
        self.assertEqual(alias.post('/local/bootstrap',headers={'X-WOL-Local':'1','Origin':'https://mac-fixture.local:8443','X-WOL-Pair':code}).status_code,403)
        for bad in ['https://evil.example:8443','https://mac.local:443','https://mac.local:8443/','https://*.local:8443','http://mac.local:8443']:
            with self.assertRaises(ValueError):configure_origin(self.local,bad)
