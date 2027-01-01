import tempfile
import unittest
from pathlib import Path
from .team import issue,assign
from .service import Service,Problem,uid
from .operator import provision

class Team(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Service(Path(tmp.name)/'db',uid())
        provision(self.s,'task','alpha','agent','organization',5000)
        assign(self.s,'alpha','user','observer')

    def test_roles(self):
        s=self.s
        with self.assertRaisesRegex(Problem,'TASK'):
            issue(s,'alpha','user','demo-task','a')
        key=issue(s,'alpha','user','task','a')
        self.assertEqual(s.request('GET','/v1/system',key['token'])[1]['project'],'alpha')
        with self.assertRaisesRegex(Problem,'SCOPE'):
            s.request('POST','/v1/sandboxes',key['token'],key=uid())
        with self.assertRaisesRegex(Problem,'TEAM_KEY'):
            s.request('POST','/v1/keys/'+key['id']+'/rotate',s.owner,key=uid())
        assign(s,'alpha','user','developer')
        with self.assertRaisesRegex(Problem,'AUTH'):
            s.request('GET','/v1/system',key['token'])
        current=issue(s,'alpha','user','task','b')
        assign(s,'alpha','user','disabled')
        with self.assertRaisesRegex(Problem,'AUTH'):
            s.request('GET','/v1/system',current['token'])
        with self.assertRaisesRegex(Problem,'MEMBERSHIP'):
            issue(s,'alpha','user','task','c')

    def test_loss(self):
        key=issue(self.s,'alpha','user','task','lost')
        self.assertEqual(issue(self.s,'alpha','user','task','lost'),dict(revoked=key['id']))
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.s.request('GET','/v1/system',key['token'])
