"""Offline Telegram pickup and trip controls with real drive planning."""
import unittest
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).parent / 'src'))
import drives
from drive_chat import respond, offers


class Chat(unittest.TestCase):
    def setUp(self):
        s, _ = drives.new_drive(dict(name='Run',coordinator='Desk',coordinatorContact='Call',simulated=True))
        self.s = s
        s['broadcast'] = True
        drives.place(s,dict(name='Hub',location='Gate 1',contact='Team A',quantity=20,
                            latitude=28.6,longitude=77.2),True)
        drives.place(s,dict(name='Shelter',location='Gate 2',contact='Team B',quantity=20,
                            latitude=28.7,longitude=77.3,priority='HIGH',minimumLoad=6,confirmed=True,
                            receivingUntil=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
                            confirmedBy='Desk'),False)
        for user in ['A','B']:
            s['people'].append(dict(id=drives.uid(),telegram=True,telegramId=user,
                                    name=user,capacity=16,available=True))

    def send(self, action, user='A', changed=False):
        before = deepcopy(self.s)
        text, buttons, result = respond(self.s,user,action,user)
        self.assertEqual(changed,result,text)
        if not changed:
            self.assertEqual(before,self.s)
        for _, data in buttons:
            self.assertTrue(data.startswith('br:'))
            self.assertLessEqual(len(data.encode()),64)
        return text, dict(buttons)

    def offer(self, user='A'):
        data = next(iter(self.send('/offers',user)[1].values()))
        text, actions = self.send(data,user)
        self.assertNotIn('Team A',text)
        return actions['Claim · arrive in 15 min']

    def test_claim_collect_deliver(self):
        claim, competing = self.offer(), self.offer('B')
        text, buttons = self.send(claim,changed=True)
        self.assertIn('Team A',text)
        self.assertIn('Team B',text)
        self.assertIn('google.com/maps',text)
        self.assertIn('Practice only',text)
        self.assertEqual(self.s['points'][0]['inventory'],6)
        self.send(claim)
        self.send(competing,'B')
        self.send(buttons['Picked up'],'B')
        _, ready = self.send(buttons['Picked up'],changed=True)
        self.send(buttons['Picked up'])
        self.assertNotIn('Release pickup',ready)
        self.send(ready['Delivered'],changed=True)
        self.send(ready['Delivered'])
        self.assertEqual(self.s['trips'][0]['status'],'DELIVERED')
        self.assertEqual(self.s['trips'][0]['received'],0)

    def test_paused_and_stale(self):
        claim = self.offer()
        self.send(claim.rsplit(':',1)[0]+':120')
        self.s['broadcast']=False
        self.send(claim)
        self.assertEqual(offers(self.s,self.s['people'][0]),[])
        self.s['broadcast']=True
        _, actions = self.send(claim,changed=True)
        _, pending = self.send(actions['Request help'],changed=True)
        self.assertTrue(self.s['trips'][0]['problem'])
        self.send(pending['Release pickup'],changed=True)
        self.assertEqual(self.s['points'][0]['inventory'],20)
        self.send(claim)

    def test_direct(self):
        drives.assign(self.s,dict(offers(self.s,self.s['people'][0])[0],personId=self.s['people'][0]['id']))
        self.s['broadcast']=False
        data = next(iter(self.send('/mine')[1].values()))
        actions = self.send(data)[1]
        accept = actions['Claim · arrive in 15 min']
        self.send(accept,'B')
        self.send(accept,changed=True)
        self.assertEqual(self.s['trips'][0]['status'],'CLAIMED')
        self.assertFalse(self.send('/mine','stranger')[1])


if __name__=='__main__':
    unittest.main()
