"""Exercise the actual Worker SQL logic + two real peers via automatic signaling."""
from pathlib import Path
import subprocess,sys,time,json,shutil
root=Path(__file__).resolve().parent
folder=Path(sys.argv[1]).resolve();folder.mkdir(parents=True,exist_ok=False)
procs=[];logs=[]
try:
 log=(folder/'server.log').open('w',encoding='utf8');logs.append(log)
 procs.append(subprocess.Popen([shutil.which('node'),str(root/'signaling/dev_server.mjs'),str(folder/'port')],stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
 deadline=time.monotonic()+15
 while not (folder/'port').exists():
  if procs[0].poll() is not None or time.monotonic()>deadline:raise RuntimeError('No signaling server')
  time.sleep(.1)
 url='http://127.0.0.1:'+(folder/'port').read_text()
 for role in ['host','join']:
  rolefolder=folder/role;rolefolder.mkdir()
  args=[sys.executable,str(root/'signal_client.py'),role,'--server',url,'--report',str(rolefolder/'report.json'),'--no-stun']
  if role=='join':
   deadline=time.monotonic()+15
   while not (folder/'host/room.json').exists():
    if procs[1].poll() is not None or time.monotonic()>deadline:raise RuntimeError('No room')
    time.sleep(.1)
   args+=['--room',json.loads((folder/'host/room.json').read_text())['room']]
  log=(rolefolder/'client.log').open('w',encoding='utf8');logs.append(log)
  procs.append(subprocess.Popen(args,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
 for proc in procs[1:]:assert proc.wait(timeout=60)==0,'Client failed; inspect logs'
 for role in ['host','join']:
  data=json.loads((folder/role/'report.json').read_text(encoding='utf8'))
  assert data['passed'] and data['signaling']=='https-room',data
  assert data['reliable']['received']==80,data
  print(role,'AUTO_SIGNALING_PASS',data['reliable']['rtt_median_ms'])
finally:
 for proc in procs:
  if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
 for log in logs:log.close()
