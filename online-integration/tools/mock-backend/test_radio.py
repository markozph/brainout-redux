"""Deterministic radio clock, permissions, persistence, requests and URL tests."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from services.radio import Radio
from services.radio_media import video_id
from services.common import HttpError


class Store:
    def __init__(self): self.data = {}
    def get(self, c, k, default=None): return self.data.get((c, k), default)
    def put(self, c, k, v): self.data[c, k] = v


class RadioTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.store = Store()
        self.radio = Radio(self.store, lambda: self.now)
        self.present = {'owner', 'guest'}

    def state(self): return self.radio.snapshot(lambda a: a in self.present)
    def command(self, op, owner=True, **args):
        return self.radio.command('owner' if owner else 'guest', owner, dict(op=op, **args))
    def add(self, owner=True):
        self.command('add', owner, video='BaW_jenozKc', duration=20, title='Test')
        return (self.radio.queue if owner else self.radio.requests)[-1]['id']

    def test_clock_seek_pause_and_late_join(self):
        first = self.add()
        self.now += 5
        self.assertEqual(self.state()['position'], 5)
        self.command('pause')
        self.now += 7
        self.assertEqual(self.state()['position'], 5)
        self.command('seek', position=13)
        self.assertEqual(self.state()['position'], 13)
        self.command('pause')
        self.now += 2
        self.assertEqual(self.state()['position'], 15)
        self.assertEqual(self.state()['current'], first)

    def test_order_repeat_shuffle_and_removal(self):
        a, b, c = self.add(), self.add(), self.add()
        self.command('move', id=c, index=1)
        self.now += 21
        self.assertEqual(self.state()['current'], c)
        self.command('next')
        self.assertEqual(self.state()['current'], b)
        self.command('next')
        self.assertEqual(self.state()['current'], a)
        self.command('shuffle')
        self.command('next')
        self.assertNotEqual(self.state()['current'], a)
        self.command('remove', id=self.state()['current'])
        self.assertIn(self.state()['current'], [t['id'] for t in self.state()['queue']])

    def test_guest_lifetime_and_persistence(self):
        a, guest = self.add(), self.add(False)
        self.command('accept', id=guest)
        self.command('play', id=guest)
        self.present.remove('guest')
        self.assertEqual(self.state()['current'], a)
        self.assertEqual(len(self.state()['queue']), 1)
        self.add(False)
        restored = Radio(self.store)
        self.assertEqual([t['id'] for t in restored.queue], [a])

    def test_guest_cannot_control(self):
        a = self.add()
        for op in ('next', 'pause', 'seek', 'play', 'remove', 'move', 'shuffle', 'accept', 'previous', 'repeat'):
            with self.assertRaises(HttpError) as cm:
                self.command(op, False, id=a, position=5, index=0)
            self.assertEqual(cm.exception.status, 403)

    def test_empty_queue_and_invalid_values(self):
        a = self.add()
        self.command('remove', id=a)
        self.assertEqual(self.state()['current'], '')
        self.assertTrue(self.state()['paused'])
        for duration in (float('nan'), float('inf'), -1, 999999, 'bad'):
            with self.assertRaises(HttpError):
                self.command('add', video='BaW_jenozKc', duration=duration)

    def test_request_requires_acceptance_and_records_profile_name(self):
        self.store.put('profiles', 'guest', {'name': 'GuestNick'})
        request = self.add(False)
        state = self.state()
        self.assertEqual(state['queue'], [])
        self.assertEqual(state['current'], '')
        self.assertTrue(state['paused'])
        self.assertEqual(state['requests'][0]['requester_name'], 'GuestNick')
        self.assertEqual(state['requests'][0]['expires_in'], 180)
        for op in ('play', 'move'):
            with self.assertRaises(HttpError): self.command(op, id=request, index=0)
        self.command('next')
        self.assertEqual(self.state()['current'], '')
        self.command('accept', id=request)
        self.assertEqual(self.state()['current'], request)
        self.assertEqual(self.state()['requests'], [])
        self.assertEqual(self.state()['queue'][0]['requester_name'], 'GuestNick')
        self.now += 181
        self.assertEqual(len(self.state()['queue']), 1)
        self.assertEqual(Radio(self.store).queue, [])

    def test_requests_expire_at_three_minutes_not_before(self):
        request = self.add(False)
        self.now += 179.9
        self.assertEqual(len(self.state()['requests']), 1)
        self.assertAlmostEqual(self.state()['requests'][0]['expires_in'], .1)
        revision = self.radio.revision
        self.now += .1
        self.assertEqual(self.state()['requests'], [])
        self.assertGreater(self.radio.revision, revision)
        with self.assertRaises(HttpError): self.command('accept', id=request)

    def test_late_accept_without_polling_and_manual_reject(self):
        request = self.add(False)
        self.now += 180
        with self.assertRaises(HttpError): self.command('accept', id=request)
        request = self.add(False)
        self.command('remove', id=request)
        self.assertEqual(self.state()['requests'], [])
        self.assertEqual(self.state()['queue'], [])

    def test_accept_appends_without_interrupting_and_skips_pending(self):
        own = self.add()
        request = self.add(False)
        self.command('shuffle')
        self.command('next')
        self.assertEqual(self.state()['current'], own)
        self.now += 4
        self.command('accept', id=request)
        self.assertEqual(self.state()['current'], own)
        self.assertEqual(self.state()['position'], 4)
        self.assertEqual([t['id'] for t in self.state()['queue']], [own, request])

    def test_request_leaves_with_guest_and_cannot_spoof_name(self):
        self.store.put('profiles', 'guest', {'name': 'RealGuest'})
        self.command('add', False, video='BaW_jenozKc', duration=20, requester_name='Owner', title='Test')
        self.assertEqual(self.state()['requests'][0]['requester_name'], 'RealGuest')
        self.present.remove('guest')
        self.assertEqual(self.state()['requests'], [])

    def test_pending_requests_count_toward_guest_limit(self):
        for _ in range(10): self.add(False)
        with self.assertRaises(HttpError): self.add(False)
        self.command('remove', id=self.radio.requests[0]['id'])
        self.add(False)
        self.assertEqual(len(self.state()['requests']), 10)

    def test_repeat_one_only_applies_to_natural_completion(self):
        first, second = self.add(), self.add()
        self.command('repeat')
        self.now += 21
        self.assertEqual(self.state()['current'], first)
        self.assertEqual(self.state()['position'], 0)
        self.command('next')
        self.assertEqual(self.state()['current'], second)
        self.command('previous')
        self.assertEqual(self.state()['current'], first)
        self.assertTrue(Radio(self.store).repeat_one)

    def test_previous_uses_shuffle_history_and_wraps(self):
        a, b, c = self.add(), self.add(), self.add()
        self.command('previous')
        self.assertEqual(self.state()['current'], c)
        self.command('play', id=a)
        self.command('shuffle')
        self.command('next')
        self.assertNotEqual(self.state()['current'], a)
        self.command('previous')
        self.assertEqual(self.state()['current'], a)

    def test_pause_and_position_survive_restart(self):
        a, b = self.add(), self.add()
        self.command('play', id=b)
        self.now += 7
        self.command('pause')
        self.now += 500
        restored = Radio(self.store, lambda: self.now)
        state = restored.snapshot(lambda _: True)
        self.assertTrue(state['paused'])
        self.assertEqual(state['current'], b)
        self.assertEqual(state['position'], 7)
        self.now += 500
        self.assertEqual(restored.snapshot(lambda _: True)['position'], 7)
        restored.command('owner', True, {'op': 'pause'})
        self.now += 2
        self.assertEqual(restored.position(), 9)

    def test_paused_navigation_and_guest_departure_do_not_autoplay(self):
        a, b = self.add(), self.add()
        self.command('pause')
        self.command('next')
        self.assertTrue(self.state()['paused'])
        self.command('previous')
        self.assertTrue(self.state()['paused'])
        request = self.add(False)
        self.command('accept', id=request)
        self.command('play', id=request)
        self.command('pause')
        self.present.remove('guest')
        self.assertTrue(self.state()['paused'])
        self.assertIn(self.state()['current'], (a, b))

    def test_url_restrictions(self):
        for url in ('https://youtu.be/BaW_jenozKc?t=3', 'https://www.youtube.com/watch?v=BaW_jenozKc',
                    'https://www.youtube.com/shorts/BaW_jenozKc'):
            self.assertEqual(video_id(url), 'BaW_jenozKc')
        for url in ('file:///secret', 'http://localhost/watch?v=BaW_jenozKc',
                    'https://youtube.com.evil/watch?v=BaW_jenozKc', '--exec calc.exe',
                    'https://youtube.com/playlist?list=test'):
            with self.assertRaises(HttpError): video_id(url)


if __name__ == '__main__': unittest.main()
