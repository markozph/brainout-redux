import unittest
from types import SimpleNamespace
from unittest.mock import patch
import threading
from services.hub import Hub
from services.radio import Radio
from services.common import HttpError
from test_radio import Store

class PersonalRadioTests(unittest.TestCase):
    def setUp(self):
        self.store=Store()
        self.hub=Hub.__new__(Hub)
        self.hub.app=SimpleNamespace(storage=self.store)
        self.hub.secret='local-secret'
        self.hub.lock=threading.RLock()
        self.hub.in_lobby=lambda account: account=='home-guest'
        # Intentionally no master/server: personal playback must not enter shared routing.
    def request(self,account='guest',args=None,key='local-secret'):
        ctx=SimpleNamespace(headers={'X-Hub-Key':key},method='POST' if args else 'GET',args=args)
        with patch('services.hub.token_from',return_value={'account':account}):
            return self.hub.dispatch(ctx,'radio-personal')
    def test_unsynced_radio_reuses_home_playlist_and_saves_changes(self):
        home=Radio(self.store)
        home.command('host',True,dict(op='add',video='BaW_jenozKc',duration=200,title='Home'))
        self.hub.radio=home
        # A different host's queue must remain untouched.
        remote=Radio(Store())
        remote.command('remote',True,dict(op='add',video='BaW_jenozKc',duration=200,title='Remote'))
        self.assertEqual(self.request()['queue'][0]['title'],'Home')
        state=self.request(args=dict(op='add',video='BaW_jenozKc',duration=100,title='Added while visiting'))
        self.assertIs(self.hub.radio,home)
        self.assertEqual([t['title'] for t in state['queue']],['Home','Added while visiting'])
        self.assertFalse(state['queue'][1]['requester'])
        self.request(args=dict(op='seek',position=35))
        state=self.request(args=dict(op='pause'))
        self.assertTrue(home.paused)
        self.assertAlmostEqual(home.position(),35,delta=.1)
        self.assertEqual(remote.queue[0]['title'],'Remote')
        self.assertEqual(len(remote.queue),1)
        self.assertFalse(remote.paused)
        restored=Radio(self.store)
        self.assertEqual([t['title'] for t in restored.queue],['Home','Added while visiting'])
        self.assertTrue(restored.paused)
    def test_home_playlist_loaded_without_existing_radio_object(self):
        home=Radio(self.store)
        home.command('host',True,dict(op='add',video='BaW_jenozKc',duration=200,title='Saved home'))
        legacy=Radio(self.store,storage_key='personal:guest')
        legacy.command('host',True,dict(op='add',video='BaW_jenozKc',duration=200,title='Old separate playlist'))
        self.assertEqual(self.request()['queue'][0]['title'],'Saved home')
        self.assertEqual(len(self.request()['queue']),1)
    def test_remote_guest_cannot_access_local_personal_playlist(self):
        with self.assertRaises(HttpError):self.request(key='remote')

if __name__=='__main__':unittest.main()
