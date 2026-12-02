"""Real Java clients and servers over the production mux; fake Steam wire only.
No input focus, no user's save files. Native mode checks the live Steam browser.
"""
import argparse
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT.parent
backend_path = ROOT / "tools/mock-backend"
if "--distribution" in sys.argv:
    backend_path = Path(sys.argv[sys.argv.index("--distribution")+1])/"backend"
sys.path.insert(0, str(backend_path))
from backend import App, Handler, Storage, ThreadingHTTPServer
from services import game, hub
from services.steam_hub import SteamHub
from services.login import resolve_token
from fake_steam import World


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def wait(predicate, label, timeout=100):
    end = time.monotonic()+timeout
    while time.monotonic() < end:
        if predicate():
            print(label, flush=True)
            return
        time.sleep(.2)
    raise AssertionError("Timeout: "+label)


def link_copy(source, target):
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["steam", "lan", "native"], default="steam")
    parser.add_argument("--distribution", type=Path)
    parser.add_argument("--check-radio", action="store_true")
    parser.add_argument("--classes", type=Path)
    parser.add_argument("--check-server", action="store_true")
    parser.add_argument("--ui-only", action="store_true")
    parser.add_argument("--check-actions", action="store_true")
    args = parser.parse_args()
    lab = ROOT / "build/steam-game-lab" / (args.mode+"-"+time.strftime("%H%M%S"))
    lab.mkdir(parents=True)
    logging.basicConfig(filename=lab/"backend.log", level=logging.INFO)
    java = WORK / "tools/jdk-17.0.21+9/bin/java.exe"
    classes = ROOT / "build/steam-game-lab/classes"
    distribution = args.distribution or WORK/"BrainOut-dev"
    if args.distribution:
        classes = ROOT / "build/release-v0.2/harness"
    if args.classes:
        classes = args.classes.resolve()
    world = World()
    clients = []
    server = lab/"server"
    shutil.copytree(distribution/"server", server, copy_function=link_copy,
                    ignore=shutil.ignore_patterns("profiles", "*.log", "*.tmp"))
    hub.PORT = 0
    def launch(name, identity):
        folder = lab/name
        folder.mkdir()
        client = folder/"client"
        shutil.copytree(distribution/"client", client, copy_function=shutil.copy2,
                        ignore=shutil.ignore_patterns("*.log", "settings.json", "*.radio-update"))
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        endpoint = "127.0.0.1:%s" % http.server_port
        app = App("http://"+endpoint, Storage(folder/"profile"), java=str(java),
                  server_dir=str(server), logs_dir=str(folder/"server-logs"))
        app.hub_port = http.server_port
        app.hub = hub.Hub(app, name, "local-lab-key")
        if args.check_radio:
            from services.radio import Radio
            app.hub.radio = Radio(app.storage)
            app.hub.radio.command(name, True, dict(op="add", video="BaW_jenozKc", duration=200, title=name))
            app.hub.radio.paused = True
            app.hub.radio.save()
        http.app = app
        if args.mode == "native":
            app.steam_hub = SteamHub(app, dll=(distribution/"python/steam_api64.dll") if args.distribution else WORK/"BrainOut-Steam-Test-20261202/steam_api64.dll")
        else:
            app.steam_hub = SteamHub(app, factory=world.factory(identity))
        threading.Thread(target=http.serve_forever, daemon=True).start()
        env = dict(os.environ, DESKTOP_PROFILE_NAME=name, BRAINOUT_HUB_ENDPOINT=endpoint,
                   BRAINOUT_HUB_ID=app.hub.uid, BRAINOUT_OWNER_KEY="local-lab-key", STEAM_GAME_LAB=str(folder))
        log = (folder/"client.log").open("w", encoding="utf8")
        proc = subprocess.Popen([str(java), "-cp", str(classes)+";"+str(client/"brainout-desktop.jar"),
            "SteamGameSmoke", "--unsafe", "--auto-continue", "--name", name,
            "--env", "http://"+endpoint+"/environment"], cwd=client, env=env,
            stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        item = SimpleClient(folder, app, http, proc, log, endpoint)
        clients.append(item)
        def loaded():
            if proc.poll() is not None:
                raise AssertionError(name+" exited; see "+str(folder/"client.log"))
            return item.state().get("player") and item.state().get("lobby")
        wait(loaded, name+"_HOME_READY")
        return item
    try:
        host = launch("SteamLabHost", 101)
        if args.check_actions:
            host.command("action-fixes")
        if args.check_server:
            from services.server_lobby import get as lobby_for, room_request
            server_lobby = lobby_for(host.app.hub)
            server_lobby.configure(dict(name="Draft server",map="factory",mode="domination",preset="knife-only",
                                        bots=2,capacity=8,autobalance=False,team_switch=True))
            host.command("server-ui")
            time.sleep(1)
            host.command("shot",name="server-lobby-host")
            host.command("server-settings")
            host.command("server-ui-check")
            host.command("server-save",name="Redux test server")
            wait(lambda: server_lobby.settings["name"]=="Redux test server","UI_SETTINGS_SAVED")
            time.sleep(1)
            host.command("shot",name="server-settings")
            host.command("server-preset-preview",preset="super-hard")
            time.sleep(.5)
            host.command("shot",name="server-hard-rules")
            host.command("server-maps")
            time.sleep(.5)
            host.command("shot",name="server-map-gallery")
            host.command("pop")
            host.command("pop")
            if args.ui_only:
                print("COMPACT_UI_VISUAL_PASS",flush=True)
                return
        host.command("shot", name="home-menu")
        if args.check_radio:
            host.command("radio-check")
            host.command("radio-ui")
            time.sleep(1)
            host.command("shot", name="radio-host")
            host.command("pop")
        host.command("lan-ui")
        time.sleep(1)
        host.command("shot", name="lan-browser")
        host.command("pop")
        if args.mode != "lan":
            host.command("steam-ui")
            time.sleep(2)
            host.command("shot", name="steam-browser-closed")
            host.command("publish")
            wait(lambda: host.app.steam_hub.mode == "host", "STEAM_PUBLISHED")
            room = host.app.steam_hub.call("state")["lobby"]
            host.command("pop")
            host.command("steam-ui")
            time.sleep(2)
            host.command("shot", name="steam-browser-open")
            host.command("pop")
        if args.mode == "native":
            process = host.app.steam_hub.steam.process
            host.command("steam-ui")
            time.sleep(2)
            host.command("close-steam")
            wait(lambda: host.app.steam_hub.steam is None, "STEAM_API_AND_PROCESS_CLOSED")
            assert process.poll() == 0
            assert host.proc.poll() is None
            time.sleep(2)
            assert host.app.steam_hub.steam is None, "UI refreshed and reopened Steam"
            host.command("shot", name="steam-browser-disconnected")
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam_path = Path(winreg.QueryValueEx(key, "SteamPath")[0])
            def no_longer_playing():
                log = (steam_path/"logs/gameprocess_log.txt").read_text(encoding="utf8", errors="replace")
                tail = log[log.rfind("no longer tracking PID "+str(process.pid)):]
                return "Remove 578310 from running list" in tail
            wait(no_longer_playing, "STEAM_REMOVED_GAME_FROM_RUNNING_LIST", 45)
            host.command("publish")
            wait(lambda: host.app.steam_hub.mode == "host", "STEAM_REOPENED_WITHOUT_GAME_RESTART")
            assert host.app.steam_hub.steam.process.pid != process.pid
            host.command("close-steam")
            wait(lambda: host.app.steam_hub.steam is None, "STEAM_CLOSED_AGAIN")
            print("REAL_STEAM_GAME_UI_PASS", flush=True)
            return
        guest = launch("SteamLabGuest", 202)
        if args.check_server and args.mode == "steam":
            assert host.app.steam_hub.call("browse")["rooms"] == []
            guest.command("steam-ui")
            time.sleep(6)
            guest.command("browser-sort-check")
            listings = guest.app.steam_hub.call("browse")["rooms"]
            assert len(listings) == 1 and listings[0]["ping"] > 0
            assert listings[0]["name"] == "Redux test server"
            guest.command("browser-select-first")
            guest.command("shot",name="browser-populated")
            guest.command("pop")
        own_port = guest.state()["tcp"]
        endpoint = "steam:"+room if args.mode == "steam" else host.endpoint
        guest.command("join", endpoint=endpoint)
        wait(lambda: guest.state().get("player") and guest.state().get("lobby") and not guest.state().get("owner"), "GUEST_REMOTE_HUB_READY")
        assert guest.state().get("steam") == (args.mode == "steam")
        guest.command("shot", name="remote-hub")
        if args.check_server:
            visit = next(iter(guest.app.hub.visits.values()))
            remote_account = str(resolve_token(host.app,visit.token)["account"])
            owner_account = host.app.hub.owner
            server_lobby.command(owner_account,True,dict(op="team",account=owner_account,team="team-blue"))
            visit.request("/hub/server",dict(op="team",team="team-green"))
            try:
                visit.request("/hub/server",dict(op="configure",settings={"bots":20}))
                raise AssertionError("Guest changed host settings")
            except Exception as exc:
                from services.common import HttpError
                assert isinstance(exc,HttpError) and exc.status == 403
            guest.command("server-ui")
            time.sleep(1)
            guest.command("shot",name="server-lobby-guest")
            guest.command("pop")
        if args.check_radio:
            guest.command("radio-sync", enabled=True)
            wait(lambda: guest.state().get("radioTitle") == "SteamLabHost", "GUEST_HEARS_HOST_PLAYLIST")
            guest.command("radio-ui")
            time.sleep(1)
            guest.command("shot", name="radio-guest-synchronized")
            guest.command("pop")
            guest.command("radio-sync", enabled=False)
            wait(lambda: guest.state().get("radioTitle") == "SteamLabGuest", "GUEST_REUSES_HOME_PLAYLIST")
            guest.command("radio-seek")
            wait(lambda: abs(guest.app.hub.radio.position()-35)<.1, "PERSONAL_RADIO_COMMAND_APPLIED")
            assert abs(host.app.hub.radio.position()) < .1
            guest.command("radio-ui")
            time.sleep(1)
            guest.command("shot", name="radio-guest-personal")
            guest.command("pop")
            guest.command("radio-sync", enabled=True)
            wait(lambda: guest.state().get("radioTitle") == "SteamLabHost", "GUEST_RESTORED_HOST_PLAYLIST")
            print("LATEST_RADIO_AND_LADDER_FIX_PASS", flush=True)
        if args.mode == "steam":
            time.sleep(3)
            assert guest.app.steam_hub.call("state")["stats"]["udp_packets"] > 0
        host.command("match")
        wait(lambda: host.state().get("ready") and not host.state().get("lobby"), "HOST_MATCH_READY")
        wait(lambda: guest.state().get("ready") and not guest.state().get("lobby"), "GUEST_MATCH_READY")
        time.sleep(3)
        if args.check_server:
            room = host.app.hub.match
            state = room_request(room,dict(op="state"))
            assert sum(p["bot"] for p in state["players"]) == 2, state
            assert {str(p["account"]):p["team"] for p in state["players"] if p.get("account")}[remote_account] == "team-green", state
            assert room.settings["preset"] == "knife-only"
            # Confirm the live game defines, rather than only the launch arguments.
            assert state["defines"]["primary"] == "disabled" and state["defines"]["secondary"] == "disabled", state
            server_lobby.command(owner_account,True,dict(op="configure",settings={"bots":4,"autobalance":True,"team_switch":False}))
            state = room_request(room,dict(op="state"))
            assert sum(p["bot"] for p in state["players"]) == 4 and state["autobalance"], state
            try:
                visit.request("/hub/server",dict(op="team",team="team-blue"))
                raise AssertionError("Guest switched locked team")
            except Exception as exc:
                assert isinstance(exc,HttpError) and exc.status==403
            server_lobby.command(owner_account,True,dict(op="balance"))
            server_lobby.command(owner_account,True,dict(op="configure",settings={"bots":0}))
            assert not any(p["bot"] for p in room_request(room,dict(op="state"))["players"])
            host.command("server-ui")
            time.sleep(1)
            host.command("shot",name="server-lobby-match")
            host.command("pop")
            print("LIVE_ROSTER_TEAMS_PRESET_BOTS_BALANCE_PERMISSION_PASS",flush=True)
        guest.command("shot", name="remote-match")
        host.command("return")
        wait(lambda: host.state().get("lobby") and host.state().get("player"), "HOST_RETURNED_TO_HUB")
        wait(lambda: guest.state().get("lobby") and guest.state().get("player") and not guest.state().get("owner"), "GUEST_RETURNED_TO_HUB")
        visit = next(iter(guest.app.hub.visits.values()))
        remote_account = resolve_token(host.app, visit.token)["account"]
        with host.app.lock:
            remote = host.app.storage.get("profiles", remote_account)
            remote.setdefault("stats", {})["steam-integration-check"] = 1
            host.app.storage.put("profiles", remote_account, remote)
        visit.sync()
        assert guest.app.storage.get("profiles", visit.account)["stats"]["steam-integration-check"] == 1
        print("PROFILE_CHECKPOINT_SYNC_PASS", flush=True)
        if args.check_server:
            server_lobby.command(owner_account,True,dict(op="kick",account=remote_account))
            wait(lambda: guest.state().get("owner") and guest.state().get("lobby") and guest.state().get("player"), "KICK_RETURNED_GUEST_HOME",30)
            server_lobby.kicked[remote_account]=0
            guest.command("join",endpoint=endpoint)
            wait(lambda: guest.state().get("player") and guest.state().get("lobby") and not guest.state().get("owner"),"GUEST_REJOINED_AFTER_KICK")
            server_lobby.command(owner_account,True,dict(op="ban",account=remote_account))
            wait(lambda: guest.state().get("owner") and guest.state().get("lobby") and guest.state().get("player"),"BAN_RETURNED_GUEST_HOME",30)
            from services.server_lobby import ServerLobby
            assert ServerLobby(host.app.hub).blocked(remote_account)
            server_lobby.command(owner_account,True,dict(op="unban",account=remote_account))
            assert not ServerLobby(host.app.hub).blocked(remote_account)
            print("LIVE_KICK_BAN_UNBAN_PASS",flush=True)
            if args.mode == "steam":
                guest.command("join",endpoint=endpoint)
                wait(lambda: guest.state().get("player") and guest.state().get("lobby") and not guest.state().get("owner"),"GUEST_REJOINED_FOR_HOST_CLOSE")
                host.command("close-steam")
                wait(lambda: host.app.steam_hub.mode=="idle","HOST_CLOSED_SERVER",10)
                wait(lambda: guest.state().get("owner") and guest.state().get("lobby") and guest.state().get("player") and guest.state().get("tcp")==own_port,"HOST_CLOSE_RETURNED_GUEST_HOME_WITHOUT_RECONNECT_LOOP",12)
                guest.command("server-ui")
                time.sleep(.5)
                guest.command("shot",name="server-closed-guest-home")
                guest.command("pop")
                print("HOST_CLOSE_GUEST_INPUT_RESPONSIVE_PASS",flush=True)
        guest.command("home")
        wait(lambda: guest.state().get("owner") and guest.state().get("lobby") and guest.state().get("player") and guest.state().get("tcp") == own_port, "GUEST_RETURNED_HOME")
        assert not guest.state().get("steam")
        print("REAL_GAME_"+args.mode.upper()+"_FLOW_PASS", flush=True)
    finally:
        for item in reversed(clients):
            try:
                if item.proc.poll() is None:
                    item.command("quit")
                item.proc.wait(timeout=10)
            except Exception:
                item.proc.terminate()
                item.proc.wait(timeout=10)
            item.log.close()
            item.app.steam_hub.close()
            game._master(item.app).shutdown()
            item.http.shutdown()
            item.http.server_close()
            item.app.hub.listener.close()
        print("LAB", lab, flush=True)


class SimpleClient:
    def __init__(self, folder, app, http, proc, log, endpoint):
        self.folder, self.app, self.http, self.proc, self.log, self.endpoint = folder, app, http, proc, log, endpoint

    def state(self):
        return read(self.folder/"state.json")

    def command(self, action, **kwargs):
        ident = str(time.time_ns())
        tmp = self.folder/"command.tmp"
        tmp.write_text(json.dumps(dict(id=ident, action=action, **kwargs)), encoding="utf8")
        tmp.replace(self.folder/"command.json")
        wait(lambda: read(self.folder/"ack.json").get("id") == ident, action+"_ACK", 10)


if __name__ == "__main__":
    main()
