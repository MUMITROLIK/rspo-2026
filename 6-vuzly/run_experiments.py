import subprocess as s, time,json,socket,sys,os
from pathlib import Path
env=dict(os.environ,PYTHONIOENCODING="utf-8",PYTHONUNBUFFERED="1",PYTHONDONTWRITEBYTECODE="1")
out=Path("evidence");out.mkdir(exist_ok=True)
def cmd(file,*args):return [sys.executable,file,*args]
def run(tag,file,*args):
 p=s.run(cmd(file,*args),env=env,capture_output=True,timeout=60)
 (out/(tag+'.txt')).write_bytes(p.stdout+p.stderr)
 return p.stdout.decode("utf-8",errors="replace")
for port in (50030,50090):
 with socket.socket() as sock:sock.bind(("127.0.0.1",port))
run('frame','perevirka_ramky.py')
run('reference','koordynator.py','--poslidovno')
base=json.loads(Path('stend.json').read_text(encoding='utf-8'))
delayed=json.loads(json.dumps(base))
delayed['vuzly'][0]['komanda']+=['--merezha-ms','5']
Path('stend-delay5.json').write_text(json.dumps(delayed,indent=2),encoding='utf-8')
def suite(conf, cases):
 with (out/(conf+'.log')).open("wb") as file:
  p=s.Popen(cmd('zapuskach.py','up','--konfig',conf),env=env,stdout=file,stderr=s.STDOUT)
  try:
   time.sleep(2)
   run(conf+'-status','zapuskach.py','stan')
   for tag,chunk,action in cases:
    with (out/(tag+'.txt')).open('wb') as f:
     c=s.Popen(cmd('koordynator.py','--shmatok',str(chunk),'--taimaut','10','--bez-postupu'),env=env,stdout=f,stderr=s.STDOUT)
     try:
      if action:
       time.sleep(1.7)
       assert c.poll() is None
       run(tag+'-action','zapuskach.py',*action)
      c.wait(50)
     finally:
      if c.poll() is None:c.kill();c.wait()
    if action and action[0]=='pauza':time.sleep(5)
    if action==('stop','broker'):time.sleep(3)
  finally:
   run(conf+'-down','zapuskach.py','down')
   p.wait(8)
suite('stend.json',[('normal',10,None),('stop-p2',10,('stop','P2')),('pause5',10,('pauza','P2','5')),('pause15',10,('pauza','P2','15')),('stop-broker',10,('stop','broker')),('fresh-after-broker',10,None),('net0-1',1,None),('net0-100',100,None)])
suite('stend-delay5.json',[('net5-'+str(n),n,None) for n in (1,10,100)])
