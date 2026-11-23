"""Local launcher authorization, CSRF and bounded worker scheduling; model fixtures."""
import asyncio
import os
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.integration.local import LocalAccess, launch_code
from backend.integration.service import IntegrationService, IntegrationSettings
from backend.main import app


class LocalSecurityTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED":"0"}))
        self.origin = "https://localhost:8443"
        self.key = "private-fixture-"+"k"*32
        self.client = self.enterContext(TestClient(app, base_url=self.origin, client=("127.0.0.1",1234)))
        self.local = LocalAccess(self.origin,self.key)
        app.state.local_access = self.local
        self.calls=[]
        owner=self
        class IntegrationFixture:
            async def close(self):pass
            async def control(self,name,*args):
                owner.calls.append((name,args))
                if name == "create":
                    return {"id":str(uuid4()),"token":"t"*43,"protocol":"1.0","expires_at":"2026-11-15T00:00:00Z"}
                return {}
        app.state.integration = IntegrationFixture()
        self.headers={"Origin":self.origin,"X-WOL-Local":"1","Sec-Fetch-Site":"same-origin"}

    def bootstrap(self, **headers):
        return self.client.post('/local/bootstrap',headers={**self.headers,"Authorization":"Bearer "+launch_code(self.key,self.origin),**headers})

    def test_launch_auth_cookie_csrf_and_repeated_start_stop(self):
        self.assertEqual(self.client.get('/local/bootstrap',headers=self.headers).status_code,401)
        for _ in range(5):
            probe=self.bootstrap(**{'X-WOL-Check':'1'})
            self.assertEqual(probe.json(),{'ready':True})
            self.assertNotIn('set-cookie',probe.headers)
        self.assertEqual(len(self.local.cookies),0)
        reply=self.bootstrap()
        self.assertEqual(reply.status_code,200)
        self.assertNotIn(self.key,reply.text)
        cookie=reply.headers['set-cookie'].lower()
        for attribute in ('secure','httponly','samesite=strict','path=/local'):
            self.assertIn(attribute,cookie)
        headers={**self.headers,'X-WOL-CSRF':reply.json()['csrf']}
        self.assertEqual(self.client.post('/local/session',headers=self.headers,json={'consent':True}).status_code,403)
        self.assertEqual(self.client.post('/local/session',headers=headers,json={'consent':False}).status_code,422)
        first=self.client.post('/local/session',headers=headers,json={'consent':True}).json()
        second=self.client.post('/local/session',headers=headers,json={'consent':True}).json()
        self.assertEqual(first,second)
        self.assertEqual(sum(name=='create' for name,args in self.calls),1)
        self.assertEqual(self.client.delete('/local/session',headers=headers).status_code,204)
        self.assertEqual(self.client.delete('/local/session',headers=headers).status_code,204)
        self.assertEqual(sum(name=='delete' for name,args in self.calls),1)

    def test_missing_wrong_expired_launch_and_cross_origin_requests_fail(self):
        self.assertEqual(self.bootstrap(Authorization='Bearer wrong').status_code,401)
        with patch('backend.integration.local.time.time',return_value=100):
            stale=launch_code(self.key,self.origin)
        self.assertEqual(self.bootstrap(Authorization='Bearer '+stale).status_code,401)
        for bad in ({'Origin':'https://evil.example'},{'Origin':''},{'Sec-Fetch-Site':'same-site'},
                    {'X-WOL-Local':''},{'Host':'evil.example:8443'}):
            self.assertEqual(self.bootstrap(**bad).status_code,403)
        self.assertEqual(self.client.post('http://localhost:8443/local/bootstrap',headers=self.headers).status_code,400)

    def test_network_clients_cannot_use_local_bootstrap_and_disabled_is_not_public(self):
        remote=TestClient(app,base_url=self.origin,client=('192.0.2.1',4567))
        self.assertEqual(remote.post('/local/bootstrap',headers={**self.headers,'Authorization':'Bearer '+launch_code(self.key,self.origin)}).status_code,403)
        app.state.local_access=None
        self.assertEqual(self.bootstrap().status_code,404)

    def test_local_configuration_rejects_network_or_ambiguous_origins(self):
        for origin in ('https://0.0.0.0:8443','http://localhost:8443','https://localhost:8443/',
                       'https://localhost:8443@evil.example:8443','https://localhost:8443?x=1'):
            with self.assertRaises(ValueError):LocalAccess(origin,self.key)


class LanPairingTests(unittest.TestCase):
    """Opt-in phone access: private-network clients pair with a single-use code; loopback rules unchanged."""
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED":"0"}))
        self.origin, self.lan = "https://localhost:8443", "https://192.168.1.20:8443"
        self.key = "private-fixture-"+"k"*32
        self.now = [1000.0]
        self.messages = []
        # Entering a TestClient runs the lifespan (which resets app state): create clients first.
        self.phone = self.enterContext(TestClient(app, base_url=self.lan, client=("192.168.1.31", 5000)))
        self.laptop = self.enterContext(TestClient(app, base_url=self.origin, client=("127.0.0.1", 1234)))
        self.local = LocalAccess(self.origin, self.key, clock=lambda: self.now[0], lan_origin=self.lan,
                                 announce=self.messages.append)
        app.state.local_access = self.local
        class IntegrationFixture:
            async def close(self):pass
            async def control(self,name,*args):
                if name == "create":
                    return {"id":str(uuid4()),"token":"t"*43,"protocol":"1.0","expires_at":"2026-11-15T00:00:00Z"}
                if name == "events":
                    return [{"id":7,"frame_id":3,"first_seen":1.0e9,"last_seen":1.0e9+5,"kind":"room","text":"ROOM 204",
                             "confidence":0.91,"language":"en","details":{"door":"text_on_door","room_numbers":["204"]},
                             "vector":b"private-vector"}]
                return {}
        app.state.integration = IntegrationFixture()
        self.phone_headers = {"Origin": self.lan, "X-WOL-Local": "1", "Sec-Fetch-Site": "same-origin"}
        self.laptop_headers = {"Origin": self.origin, "X-WOL-Local": "1", "Sec-Fetch-Site": "same-origin"}

    def pair(self, code, client=None, **headers):
        return (client or self.phone).post('/local/bootstrap', headers={**self.phone_headers, "X-WOL-Pair": code, **headers})

    def test_phone_pairs_once_with_the_laptop_code_and_gets_its_own_session(self):
        code, _ = self.local.pairing_code()
        self.assertEqual(self.phone.get('/local/bootstrap', headers=self.phone_headers).status_code, 401)
        reply = self.pair(code)
        self.assertEqual(reply.status_code, 200)
        self.assertNotIn(self.key, reply.text)
        cookie = reply.headers['set-cookie'].lower()
        for attribute in ('secure', 'httponly', 'samesite=strict', 'path=/local'):
            self.assertIn(attribute, cookie)
        self.assertEqual(self.phone.get('/local/bootstrap', headers=self.phone_headers).json()["network"], "lan")
        csrf = {**self.phone_headers, 'X-WOL-CSRF': reply.json()['csrf']}
        self.assertEqual(self.phone.post('/local/session', headers=self.phone_headers, json={'consent': True}).status_code, 403)
        self.assertEqual(self.phone.post('/local/session', headers=csrf, json={'consent': True}).status_code, 201)
        # Single use: a second device cannot reuse the code.
        other = TestClient(app, base_url=self.lan, client=("192.168.1.32", 5000))
        self.assertEqual(self.pair(code, client=other).status_code, 401)

    def test_wrong_codes_lock_and_rotate_and_expired_codes_fail(self):
        code, _ = self.local.pairing_code()
        wrong = f"{(int(code)+1) % 10**6:06d}"
        for _ in range(5):
            self.assertEqual(self.pair(wrong).status_code, 401)
        self.assertEqual(self.pair(code).status_code, 429)          # paused, and the old code was replaced
        self.now[0] += 31
        self.assertEqual(self.pair(code).status_code, 401)
        self.assertTrue(any("New pairing code" in m for m in self.messages))
        fresh, _ = self.local.pairing_code()
        self.now[0] += 15*60 + 1
        self.assertEqual(self.pair(fresh).status_code, 401)
        for bad in ('', '12345', 'abcdef', '1234567'):
            self.assertEqual(self.pair(bad).status_code, 401)

    def test_lan_origin_rejects_public_clients_cross_origin_and_launcher_codes(self):
        code, _ = self.local.pairing_code()
        public = TestClient(app, base_url=self.lan, client=("203.0.113.9", 5000))
        self.assertEqual(self.pair(code, client=public).status_code, 403)
        self.assertEqual(self.pair(code, Origin='https://evil.example').status_code, 403)
        self.assertEqual(self.pair(code, **{'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        # A LAN client cannot use the loopback origin (Host spoofing) nor the launcher capability.
        spoof = TestClient(app, base_url=self.origin, client=("192.168.1.31", 5000))
        self.assertEqual(spoof.post('/local/bootstrap', headers={**self.laptop_headers,
            'Authorization': 'Bearer '+launch_code(self.key, self.origin, int(self.now[0]))}).status_code, 403)
        self.assertEqual(self.pair(code).status_code, 200)

    def test_pairing_code_is_shown_only_to_the_laptop_grant(self):
        self.assertEqual(self.phone.get('/local/pairing', headers=self.phone_headers).status_code, 403)
        self.assertEqual(self.laptop.get('/local/pairing', headers=self.laptop_headers).status_code, 401)
        grant = self.laptop.post('/local/bootstrap', headers={**self.laptop_headers,
            'Authorization': 'Bearer '+launch_code(self.key, self.origin, int(self.now[0]))})
        self.assertEqual(grant.status_code, 200)
        info = self.laptop.get('/local/pairing', headers=self.laptop_headers).json()
        self.assertEqual(info['url'], self.lan+'/dashboard/')
        self.assertRegex(info['code'], r'^\d{6}$')
        self.assertEqual(self.pair(info['code']).status_code, 200)

    def test_ca_route_serves_only_a_public_certificate_in_lan_mode(self):
        import tempfile, ssl
        from pathlib import Path
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual(self.phone.get('/local/ca.crt').status_code, 404)  # no CA configured
        pem = ssl.DER_cert_to_PEM_cert(b"0\x03\x02\x01\x00")
        (folder/"ca.pem").write_text(pem, encoding="ascii")
        self.local.ca_path = folder/"ca.pem"
        reply = self.phone.get('/local/ca.crt')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.headers['content-type'], 'application/x-x509-ca-cert')
        self.assertEqual(reply.content, b"0\x03\x02\x01\x00")
        (folder/"ca.pem").write_text(pem + "-----BEGIN PRIVATE KEY-----\nAA==\n-----END PRIVATE KEY-----\n", encoding="ascii")
        self.assertEqual(self.phone.get('/local/ca.crt').status_code, 404)
        public = TestClient(app, base_url=self.lan, client=("203.0.113.9", 5000))
        (folder/"ca.pem").write_text(pem, encoding="ascii")
        self.assertEqual(public.get('/local/ca.crt').status_code, 404)

    def test_lan_configuration_requires_a_private_ipv4_on_the_same_port(self):
        for lan in ('https://8.8.8.8:8443', 'https://192.168.1.20:9000', 'http://192.168.1.20:8443',
                    'https://127.0.0.1:8443', 'https://169.254.1.2:8443', 'https://0.0.0.0:8443',
                    'https://192.168.1.20:8443/', 'https://[fd00::1]:8443', 'https://laptop.local:8443'):
            with self.assertRaises(ValueError):
                LocalAccess(self.origin, self.key, lan_origin=lan)

    def test_sign_events_route_returns_memory_without_vectors(self):
        sid = str(uuid4())  # the fixture authorizes every token; the route itself is under test
        rows = self.phone.get(f'/sessions/{sid}/events', headers={'Authorization': 'Bearer '+'t'*43}).json()
        self.assertEqual(rows[0]['text'], 'ROOM 204')
        self.assertEqual(rows[0]['door'], 'text_on_door')
        self.assertEqual(rows[0]['room_numbers'], ['204'])
        self.assertNotIn('vector', rows[0])
        self.assertTrue(rows[0]['last_seen'].endswith('+00:00'))


class ControlSchedulingTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_capacity_rejection_is_not_retried(self):
        class Worker:
            calls=0
            def create(self):
                self.calls+=1
                raise HTTPException(429,'Capacity reached.')
            def close(self):pass
        service=IntegrationService(IntegrationSettings('k'*32));service.worker=Worker()
        try:
            with self.assertRaises(HTTPException) as caught:await service.control('create')
            self.assertEqual(caught.exception.status_code,429)
            self.assertEqual(service.worker.calls,1)
        finally:await service.close()

    async def test_control_waits_for_native_job_but_frames_remain_drop_on_busy(self):
        entered,release=threading.Event(),threading.Event()
        class Worker:
            def native(self):entered.set();release.wait(3)
            def read(self):return 'actual next job'
            def close(self):pass
        service=IntegrationService(IntegrationSettings('k'*32))
        service.worker=Worker()
        job=asyncio.create_task(service.call('native'))
        await asyncio.to_thread(entered.wait,1)
        control=asyncio.create_task(service.control('read'))
        await asyncio.sleep(0)
        with self.assertRaises(HTTPException) as caught:await service.call('read')
        self.assertEqual(caught.exception.status_code,429)
        self.assertFalse(control.done())
        release.set()
        self.assertEqual(await control,'actual next job')
        await job;await service.close()
        self.assertEqual(service.control_waiters,0)
