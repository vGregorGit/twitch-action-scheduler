import unittest,tempfile,time
from pathlib import Path
from unittest.mock import patch
import core,worker,twitch
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.p=patch.object(core,'ROOT',Path(self.tmp.name)); self.p.start(); core.init()
 def tearDown(self): self.p.stop(); self.tmp.cleanup()
 def add(self,kind='message',offset=-1):
  with core.db() as c:
   t=time.time()+offset; return c.execute('INSERT INTO events(kind,value,label,account,due,next,created) VALUES (?,?,?,?,?,?,?)',(kind,'test','test','1',t,t,t)).lastrowid
 def status(self,id):
  with core.db() as c: return c.execute('SELECT status FROM events WHERE id=?',(id,)).fetchone()[0]
 def test_once(self):
  i=self.add()
  with patch.object(worker,'execute',return_value=200) as m:
   self.assertTrue(worker.tick()); self.assertFalse(worker.tick()); m.assert_called_once()
  self.assertEqual(self.status(i),'Completed')
 def test_missed(self):
  i=self.add(offset=-100)
  with patch.object(worker,'execute') as m: worker.tick(); m.assert_not_called()
  self.assertEqual(self.status(i),'Failed')
 def test_uncertain(self):
  i=self.add()
  with patch.object(worker,'execute',side_effect=twitch.TwitchError('timeout',retry=True,ambiguous=True)): worker.tick()
  self.assertEqual(self.status(i),'Failed')
 def test_retry(self):
  i=self.add('title')
  with patch.object(worker,'execute',side_effect=twitch.TwitchError('HTTP 503',503,True,True)): worker.tick()
  self.assertEqual(self.status(i),'Scheduled')
 def test_recover(self):
  i=self.add(); j=self.add('title')
  with core.db() as c: c.execute("UPDATE events SET status='Running'")
  worker.recover(); self.assertEqual(self.status(i),'Failed'); self.assertEqual(self.status(j),'Scheduled')
 def test_dst(self):
  with self.assertRaises(ValueError): core.parse_local('2027-03-28T02:30:00')
  with self.assertRaises(ValueError): core.parse_local('2027-10-31T02:30:00')
  self.assertEqual(core.parse_local('2027-10-31T02:30:00',1)-core.parse_local('2027-10-31T02:30:00',0),3600)
 def test_encryption(self):
  s=core.seal({'secret':'hello'}); self.assertNotIn('hello',s); self.assertEqual(core.unseal(s),{'secret':'hello'})
 def test_exchange(self):
  with patch.object(twitch,'request',return_value=({'access_token':'a','refresh_token':'r'},200)),patch.object(twitch,'validate',return_value={'client_id':'c','user_id':'1','login':'test','scopes':list(core.SCOPES)}): self.assertEqual(twitch.exchange('code','c','s')['user'],'1')
 def test_refresh(self):
  a={'access':'old','refresh':'r','user':'1','login':'test','validated':0}
  with core.db() as c: core.put(c,'auth',core.seal(a)); core.put(c,'credentials',core.seal({'id':'c','secret':'s'}))
  with patch.object(twitch,'request',return_value=({'access_token':'new','refresh_token':'newr'},200)),patch.object(twitch,'validate',return_value={'client_id':'c','user_id':'1','scopes':list(core.SCOPES)}): self.assertEqual(twitch.refresh(a)['refresh'],'newr')
  with core.db() as c: self.assertEqual(core.unseal(core.get(c,'auth'))['access'],'new')
 def test_chat_declined(self):
  with patch.object(twitch,'helix',return_value=({'data':[{'is_sent':False}]},200)):
   with self.assertRaises(twitch.TwitchError): twitch.execute({'account':'1','kind':'message','value':'hello'})
if __name__=='__main__': unittest.main()
