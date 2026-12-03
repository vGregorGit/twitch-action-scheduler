import unittest,tempfile,threading,requests,time
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import core,app
class HTTPTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.p=patch.object(core,'ROOT',Path(self.tmp.name)); self.p.start(); core.init(); self.server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler); self.t=threading.Thread(target=self.server.serve_forever,daemon=True); self.t.start(); self.url='http://127.0.0.1:'+str(self.server.server_port); self.h={'Host':'localhost:5000'}
 def tearDown(self): self.server.shutdown(); self.server.server_close(); self.t.join(); self.p.stop(); self.tmp.cleanup()
 def test_http(self):
  self.assertEqual(requests.get(self.url+'/',headers=self.h).status_code,200)
  s=requests.get(self.url+'/api/state',headers=self.h).json(); self.assertEqual(s['events'],[])
  self.assertEqual(requests.post(self.url+'/api/connect',json={},headers=self.h).status_code,403)
  self.h['X-CSRF-Token']=s['csrf']; self.assertEqual(requests.post(self.url+'/api/settings',json={'client_id':'abc','secret':'private','grace':30},headers=self.h).status_code,200)
  self.assertNotIn('private',requests.get(self.url+'/api/state',headers=self.h).text)
  self.assertEqual(requests.post(self.url+'/api/connect',json={},headers=self.h).status_code,200)
  self.assertEqual(requests.get(self.url+'/oauth/callback?state=bad&code=x',headers=self.h).status_code,400)
  with core.db() as c: core.put(c,'auth',core.seal({'user':'1','login':'test','access':'a','refresh':'r','validated':time.time()}))
  data={'kind':'message','value':'hello','when':core.format_local(time.time()+600)}
  self.assertEqual(requests.post(self.url+'/api/event',json=data,headers=self.h).status_code,200)
  event=requests.get(self.url+'/api/state',headers=self.h).json()['events'][0]; data.update(id=event['id'],value='edited')
  self.assertEqual(requests.post(self.url+'/api/event',json=data,headers=self.h).status_code,200)
  self.assertEqual(requests.get(self.url+'/api/state',headers=self.h).json()['events'][0]['value'],'edited')
  for action in ('cancel','delete'): self.assertEqual(requests.post(self.url+'/api/'+action,json={'id':event['id']},headers=self.h).status_code,200)
  self.assertEqual(requests.get(self.url+'/api/state',headers=self.h).json()['events'],[])
