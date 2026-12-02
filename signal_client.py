"""Automatic HTTPS signaling; the data channels remain direct and encrypted."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from direct_probe import Probe, read_signal, write_json, BUILD


class Server:
    def __init__(self, endpoint):
        parsed=urlparse(endpoint)
        if (parsed.scheme!="https" and not (parsed.scheme=="http" and parsed.hostname=="127.0.0.1")) or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Нужен HTTPS-адрес сервера подключения")
        self.endpoint=endpoint.rstrip("/")
        self.room=self.token=None

    def request(self, suffix="", method="GET", body=None):
        path="/v1/rooms"+("/"+self.room if self.room else "")+suffix
        headers={"User-Agent":"BrainOut-Redux-Direct-Test/3", "Accept":"application/json"}
        if self.token:headers["Authorization"]="Bearer "+self.token
        if body is not None:headers["Content-Type"]="application/json"
        request=Request(self.endpoint+path, data=None if body is None else json.dumps(body).encode(),method=method,headers=headers)
        try:
            with urlopen(request,timeout=12) as response:
                data=response.read(150000)
                if len(data)>=150000:raise ValueError("Слишком большой ответ сервера")
                return json.loads(data)
        except HTTPError as exc:
            raise ConnectionError({403:"Нет доступа к комнате",404:"Комната не найдена или устарела",409:"Комната уже занята или сеанс изменился",429:"Сервер занят, попробуйте позже"}.get(exc.code,"Сервер подключения вернул ошибку")) from None
        except (URLError, OSError):
            raise ConnectionError("Нет связи с сервером подключения. Проверьте доступ через Sota VPN") from None

    async def call(self,*args,**kwargs):
        return await asyncio.to_thread(self.request,*args,**kwargs)

    async def wait(self,field,timeout=600):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            state=await self.call()
            if state.get(field):return state[field]
            await asyncio.sleep(1)
        raise TimeoutError("Не дождались второго игрока или данных подключения")


async def run_online(args):
    server=Server(args.server)
    probe=Probe(args.no_stun,"vpn")
    report=dict(passed=False,connected=False,scope="connectivity-only-not-gameplay",signaling="https-room")
    folder=Path(args.report).parent
    stage="room_create" if args.role=="host" else "room_join"
    try:
        if args.role=="host":
            created=await server.call(method="POST",body={})
            server.room,server.token=created["room"],created["token"]
            # Local test harness can consume this non-secret invitation without console scraping.
            write_json(folder/"room.json",dict(room=server.room))
            print("КОД КОМНАТЫ:",server.room[:8]+"-"+server.room[8:],flush=True)
            print("Отправь другу только этот код. Ждём подключения…",flush=True)
            stage="waiting_guest"
            await server.wait("joined")
            import secrets
            session=secrets.token_hex(16)
            probe.attach(probe.pc.createDataChannel("reliable",ordered=True))
            probe.attach(probe.pc.createDataChannel("realtime",ordered=False,maxRetransmits=0))
            await probe.description("offer",session,folder/"offer.json")
            stage="offer_upload"
            await server.call("/offer","POST",dict(signal=read_signal(folder/"offer.json","offer",test_mode="vpn")))
            stage="waiting_answer"
            answer=await server.wait("answer",120)
            write_json(folder/"answer.json",answer)
            await probe.remote(read_signal(folder/"answer.json","answer",session,"vpn"))
        else:
            code=re.sub(r"[\s-]","",args.room).lower()
            if not re.fullmatch(r"[a-f0-9]{16}",code):raise ValueError("Неверный код комнаты")
            server.room=code
            joined=await server.call("/join","POST",{})
            server.token=joined["token"]
            stage="waiting_offer"
            offer=await server.wait("offer",120)
            write_json(folder/"offer.json",offer)
            signal=read_signal(folder/"offer.json","offer",test_mode="vpn")
            await probe.remote(signal)
            await probe.description("answer",signal["session"],folder/"answer.json")
            stage="answer_upload"
            await server.call("/answer","POST",dict(signal=read_signal(folder/"answer.json","answer",signal["session"],"vpn")))
        stage="direct_connection"
        report.update(await probe.run())
        print("ТЕСТ ПРОЙДЕН" if report["passed"] else "Связь установлена, но тестовые данные прошли не полностью",flush=True)
    except (TimeoutError,ValueError,OSError,ConnectionError) as exc:
        report.update(connected=probe.was_connected,error=str(exc))
        print("ТЕСТ НЕ ПРОЙДЕН:",str(exc),flush=True)
    finally:
        report["diagnostics"]=probe.diagnostics()
        report.update(build=BUILD,signaling_stage=stage,test_mode="vpn",role=args.role,
                      network_mode_source="user-selected-not-automatically-verified")
        await probe.close()
        write_json(args.report,report)
        if args.role=="host" and server.token:
            try:await asyncio.wait_for(server.call(method="DELETE"),4)
            except Exception:pass  # Expiry also prevents future access to abandoned rooms.
    return 0 if report["passed"] else 1


if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser()
    parser.add_argument("role",choices=("host","join"))
    parser.add_argument("--server",required=True)
    parser.add_argument("--room",default="")
    parser.add_argument("--report",required=True)
    parser.add_argument("--no-stun",action="store_true")
    sys.exit(asyncio.run(run_online(parser.parse_args())))
