"""One-account real Steam lifecycle; never claims to test two internet peers."""
from pathlib import Path
import json
import logging
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
STAGE=ROOT/'build/server-browser/game'
sys.path.insert(0,str(STAGE/'backend'))
from services.common import Storage
from services.steam_hub import SteamHub


with tempfile.TemporaryDirectory() as temp:
    app=SimpleNamespace(storage=Storage(temp),lock=threading.RLock(),log=logging.getLogger('native-lobby'))
    app.hub=SimpleNamespace(app=app,lock=app.lock,name='Redux verification',visits={},
        info=lambda:dict(players=1,match=False,name='Redux verification',host_name='markozph',capacity=8,map='',mode='',preset=''))
    service=SteamHub(app,dll=STAGE/'python/steam_api64.dll')
    try:
        state=service.call('publish')
        time.sleep(.2)
        assert service.call('browse')['rooms']==[]
        assert service.steam.get_data(service.steam.mm,int(state['lobby']),b'capacity')==b'8'
        service.steam.probes([],True)
        process=service.steam.process
        service.call('leave')
        assert process.poll()==0 and service.steam is None
        (ROOT/'build/server-browser/native-pass.json').write_text(json.dumps(dict(real_steam=True,rooms_create_metadata_capacity_hide_self_close=True,
            two_internet_peers=False)),encoding='utf8')
        print('NATIVE_STEAM_CREATE_METADATA_CAPACITY_HIDE_SELF_CLOSE_PASS')
    finally:service.close()
