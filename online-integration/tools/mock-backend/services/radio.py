"""Authoritative hub radio. Call under Hub.lock; no network or media work here."""
import math
import random
import re
import secrets
import time
from .common import HttpError


class Radio:
    REQUEST_TTL = 180.0

    def __init__(self, storage, clock=time.monotonic, storage_key="playlist"):
        self.storage, self.clock = storage, clock
        self.storage_key = storage_key
        saved = storage.get('hub-radio', self.storage_key, {}) if storage else {}
        self.queue = saved.get('queue', [])
        self.requests = []
        self.shuffle = saved.get('shuffle', False)
        self.repeat_one = saved.get('repeat_one', False)
        self.history = []
        restored = next((t for t in self.queue if t['id'] == saved.get('current')), None)
        self.current = restored['id'] if restored else self.queue[0]['id'] if self.queue else ''
        self.started = clock()
        self.offset = max(0, min(float(saved.get('position', 0)), restored['duration'])) if restored else 0.0
        self.paused = bool(saved.get('paused', True)) or not bool(self.queue)
        self.revision = 0

    def save(self):
        if self.storage:
            self.storage.put('hub-radio', self.storage_key, {
                'queue': [t for t in self.queue if not t.get('requester')], 'shuffle': self.shuffle,
                'repeat_one': self.repeat_one, 'paused': self.paused,
                'current': self.current, 'position': self.position()})

    def track(self):
        return next((t for t in self.queue if t['id'] == self.current), None)

    def position(self):
        return self.offset + (0 if self.paused else self.clock() - self.started)

    def select(self, track, keep_paused=False, remember=True):
        was_paused = self.paused
        if remember and track and self.current and track['id'] != self.current:
            self.history = (self.history + [self.current])[-100:]
        self.current = track['id'] if track else ''
        self.offset, self.started = 0.0, self.clock()
        self.paused = not bool(track) or (keep_paused and was_paused)
        self.revision += 1

    def advance(self, automatic=False):
        if not self.queue:
            self.select(None)
            return
        if automatic and self.repeat_one and self.track():
            self.select(self.track())
            return
        idx = next((i for i, t in enumerate(self.queue) if t['id'] == self.current), -1)
        choices = [t for t in self.queue if t['id'] != self.current]
        self.select(random.choice(choices) if self.shuffle and choices else self.queue[(idx + 1) % len(self.queue)], keep_paused=True)

    def previous(self):
        while self.history:
            previous = self.history.pop()
            track = next((t for t in self.queue if t['id'] == previous), None)
            if track:
                self.select(track, keep_paused=True, remember=False)
                return
        if self.queue:
            idx = next((i for i, t in enumerate(self.queue) if t['id'] == self.current), 0)
            self.select(self.queue[(idx - 1) % len(self.queue)], keep_paused=True, remember=False)

    def expire_requests(self):
        now = self.clock()
        kept = [t for t in self.requests if t['_expires'] > now]
        if len(kept) != len(self.requests):
            self.requests = kept
            self.revision += 1

    def requester_name(self, account):
        profile = self.storage.get('profiles', account, {}) if self.storage else {}
        return str((profile or {}).get('name') or account)[:80]

    def snapshot(self, present):
        self.expire_requests()
        waiting = [t for t in self.requests if present(t['requester'])]
        if len(waiting) != len(self.requests):
            self.requests = waiting
            self.revision += 1
        old = len(self.queue)
        self.queue = [t for t in self.queue if not t.get('requester') or present(t['requester'])]
        if len(self.queue) != old:
            self.revision += 1
        if not self.track() and self.queue:
            self.select(self.queue[0], keep_paused=True)
        elif not self.queue and self.current:
            self.select(None)
        track = self.track()
        if track and not self.paused and self.position() >= track['duration']:
            self.advance(automatic=True)
            self.save()
        return {'queue': [dict(t) for t in self.queue],
                'requests': [dict({k: v for k, v in t.items() if k != '_expires'},
                                  expires_in=max(0, t['_expires'] - self.clock())) for t in self.requests],
                'current': self.current,
                'position': self.position(), 'paused': self.paused,
                'shuffle': self.shuffle, 'repeat_one': self.repeat_one, 'revision': self.revision}

    def command(self, account, owner, args):
        self.expire_requests()
        op = args.get('op')
        if not owner and op != 'add':
            raise HttpError(403, {'error': 'Управление радио доступно хозяину хаба.'})
        if op == 'add':
            video = str(args.get('video', ''))
            try:
                duration = float(args.get('duration', 0))
            except (ValueError, TypeError):
                duration = 0
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video) or not math.isfinite(duration) or not 1 <= duration <= 3600:
                raise HttpError(400, {'error': 'Нужен ролик YouTube продолжительностью до часа.'})
            if len(self.queue) + len(self.requests) >= 100 or (not owner and sum(t.get('requester') == account for t in self.queue + self.requests) >= 10):
                raise HttpError(409, {'error': 'Очередь заполнена.'})
            track = {'id': secrets.token_hex(8), 'video': video, 'duration': duration,
                     'title': str(args.get('title', video))[:180],
                     'requester': '' if owner else account,
                     'requester_name': '' if owner else self.requester_name(account)}
            if owner:
                self.queue.append(track)
                if not self.current:
                    self.select(track)
            else:
                track['_expires'] = self.clock() + self.REQUEST_TTL
                self.requests.append(track)
        elif op == 'accept':
            track = next((t for t in self.requests if t['id'] == args.get('id')), None)
            if not track:
                raise HttpError(404, {'error': 'Заявка уже удалена или истекла.'})
            self.requests.remove(track)
            track.pop('_expires')
            self.queue.append(track)
            if not self.current:
                self.select(track)
        elif op == 'next':
            self.advance()
        elif op == 'previous':
            self.previous()
        elif op == 'repeat':
            self.repeat_one = not self.repeat_one
        elif op == 'pause':
            self.offset, self.started = self.position(), self.clock()
            self.paused = not self.paused
        elif op == 'shuffle':
            self.shuffle = not self.shuffle
        elif op in ('play', 'remove', 'move'):
            candidates = self.queue + self.requests if op == 'remove' else self.queue
            track = next((t for t in candidates if t['id'] == args.get('id')), None)
            if not track:
                raise HttpError(404)
            if op == 'play':
                self.select(track)
            elif op == 'remove' and track in self.requests:
                self.requests.remove(track)
            elif op == 'remove':
                idx = self.queue.index(track)
                self.queue.remove(track)
                if track['id'] == self.current:
                    self.select(self.queue[idx % len(self.queue)] if self.queue else None, keep_paused=True)
            else:
                try:
                    target = int(args.get('index'))
                except (ValueError, TypeError):
                    raise HttpError(400)
                self.queue.remove(track)
                self.queue.insert(max(0, min(len(self.queue), target)), track)
        elif op == 'seek':
            try:
                position = float(args.get('position'))
            except (ValueError, TypeError):
                raise HttpError(400)
            if not math.isfinite(position) or not self.track():
                raise HttpError(400)
            self.offset = max(0, min(position, self.track()['duration']))
            self.started = self.clock()
        else:
            raise HttpError(400)
        self.revision += 1
        self.save()
        return {'ok': True}
