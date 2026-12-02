import json
import logging
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'mock-backend'))

from services.common import Storage, HttpError
from services.server_lobby import ServerLobby
from services.steam_hub import SteamHub
from services.steam_gateway import control
from fake_steam import World


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        app = self.app = SimpleNamespace(storage=Storage(self.temp.name), lock=threading.RLock(),
            interface=threading.local(), log=logging.getLogger("lobby-test"), server_dir=self.temp.name)
        Path(self.temp.name, "server-settings.json").write_text(json.dumps({"presets": {"knife-only": {}}}))
        self.hub = app.hub = SimpleNamespace(app=app, lock=app.lock, name="Host", owner="1", seen={"1":time.monotonic(),"2":time.monotonic()},
            maps={"factory":["domination"],"mall":["deathmatch"]}, match=None, visits={}, members={"1","2"}, pending={}, room=lambda a: None)
        for account, name in (("1", "Host"),("2", "Guest")):
            app.storage.put("profiles", account, dict(name=name))
        self.lobby = self.hub.server_lobby = ServerLobby(self.hub)

    def tearDown(self): self.temp.cleanup()

    def test_guest_cannot_change_host_settings_or_moderate(self):
        for op in (dict(op="configure",settings={"bots":0}),dict(op="ban",account="1"),dict(op="balance"),dict(op="team",account="1",team="team-green")):
            with self.assertRaises(HttpError): self.lobby.command("2",False,op)
        self.lobby.command("2",False,dict(op="team",team="team-blue"))
        self.assertEqual(self.lobby.teams["2"],"team-blue")
        self.lobby.command("1",True,dict(op="configure",settings={"team_switch":False}))
        with self.assertRaises(HttpError): self.lobby.command("2",False,dict(op="team",team="team-green"))

    def test_ban_is_persistent_and_peer_cannot_auth_or_reuse_token(self):
        result = control(self.app,42,"POST","/login/auth",{},"")
        account=str(result["account"])
        self.app.storage.put("profiles",account,dict(name="SteamGuest"))
        # Account counter starts at 1 in an isolated store; use a distinct owner.
        self.hub.owner="host"
        self.lobby.command("host",True,dict(op="ban",account=account))
        restored=ServerLobby(self.hub)
        self.assertTrue(restored.blocked(account))
        for path,token in (("/login/auth",""),("/hub/state",result["token"])):
            with self.assertRaises(HttpError): control(self.app,42,"POST",path,{},token)
        self.lobby.command("host",True,dict(op="unban",account=account))
        self.assertFalse(ServerLobby(self.hub).blocked(account))

    def test_invalid_configuration_is_atomic_and_capacity_enforced(self):
        before=dict(self.lobby.settings)
        for settings in (dict(map="factory",mode="deathmatch"),dict(preset="bogus"),dict(capacity=True),dict(bots=31),dict(capacity=1),dict(name="")):
            with self.assertRaises(HttpError): self.lobby.configure(settings)
            self.assertEqual(self.lobby.settings,before)
        self.lobby.configure(dict(capacity=2,bots=0,map="factory",mode="domination",preset="knife-only"))
        with self.assertRaises(HttpError): self.lobby.check_join("3")
        self.lobby.check_join("2")

    def test_kick_expires_but_cannot_target_host(self):
        with self.assertRaises(HttpError): self.lobby.command("1",True,dict(op="kick",account="1"))
        self.lobby.command("1",True,dict(op="kick",account="2"))
        self.assertTrue(self.lobby.blocked("2"))
        self.lobby.kicked["2"]=time.monotonic()-1
        self.assertFalse(self.lobby.blocked("2"))

    def test_running_room_advertises_actual_capacity(self):
        from services.hub import Hub
        self.hub.match=SimpleNamespace(id="duel",capacity=2,settings=dict(map="duel",mode="duel"),alive=lambda:True)
        self.assertEqual(Hub.server_info(self.hub,True)["capacity"],2)

    def test_bots_cannot_occupy_human_slots_and_reduction_clamps(self):
        self.lobby.configure(dict(capacity=4,bots=2)) # Host + guest + two bots.
        with self.assertRaises(HttpError): self.lobby.configure(dict(bots=3))
        self.lobby.configure(dict(capacity=2))
        self.assertEqual(self.lobby.settings["bots"],0)
        self.assertEqual(self.lobby.snapshot("1",True)["bot_limit"],0)
        self.hub.seen.pop("2")
        self.lobby.configure(dict(bots=1))
        with self.assertRaises(HttpError): self.lobby.configure(dict(bots=2))

    def test_preset_explanation_comes_from_actual_rules(self):
        from services.server_lobby import preset_description
        description=preset_description(dict(defines=dict(primary="disabled",friendlyFire="true",minimapEnabled="false")))
        self.assertIn("Без основного оружия",description)
        self.assertIn("Урон союзникам",description)
        self.assertIn("Без миникарты",description)

    def test_connection_watchdog_is_local_and_requires_local_key(self):
        from services.hub import Hub
        from unittest.mock import patch
        self.hub.secret="local-only"
        self.hub.visits["2"]=SimpleNamespace(steam=SimpleNamespace(mode="idle",error="Хозяин закрыл сервер"),request=lambda *a: self.fail("Watchdog contacted remote host"))
        ctx=SimpleNamespace(method="GET",headers={"X-Hub-Key":"local-only"})
        with patch('services.hub.token_from',return_value={"account":"2"}):
            self.assertTrue(Hub.dispatch(self.hub,ctx,"connection")["disconnected"])
            ctx.headers={}
            with self.assertRaises(HttpError):Hub.dispatch(self.hub,ctx,"connection")

    def test_browser_hides_self_metadata_and_measures_roundtrip(self):
        world=World()
        def make(identity):
            app=SimpleNamespace(storage=self.app.storage,lock=threading.RLock(), log=logging.getLogger("browse"))
            app.hub=SimpleNamespace(app=app,lock=app.lock,name="Host"+str(identity),visits={},
                info=lambda:dict(players=2,match=True,name="Custom server",host_name="Host",capacity=12,map="factory",mode="domination",preset="knife-only"))
            return SteamHub(app,factory=world.factory(identity))
        host,guest=make(101),make(102)
        try:
            host.call("publish")
            self.assertEqual(host.call("browse")["rooms"],[])
            rooms=guest.call("browse")["rooms"]
            self.assertEqual(len(rooms),1)
            until=time.monotonic()+3
            while time.monotonic()<until:
                rooms=guest.call("browse")["rooms"]
                if rooms[0]["ping"]>=0:break
                time.sleep(.02)
            self.assertGreaterEqual(rooms[0]["ping"],1)
            self.assertEqual(rooms[0]["mode"],"domination")
            self.assertEqual(rooms[0]["host_name"],"Host")
            self.assertEqual(rooms[0]["capacity"],"12")
            self.assertEqual(host.steam.members(),{101}) # Browsing never joins the lobby.
        finally:
            guest.close();host.close()


if __name__ == "__main__": unittest.main()
