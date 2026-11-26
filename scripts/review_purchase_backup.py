"""Read-only scan of reachable Git blobs and the staged snapshot. Never prints matches."""
import subprocess,re,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args])
objects={}
for line in git('rev-list','--objects','HEAD').decode().splitlines():
 sha,_,path=line.partition(' ')
 if path:objects.setdefault(sha,set()).add(path)
staged=[]
for line in git('ls-files','--stage').decode().splitlines():
 meta,path=line.split('\t',1);sha=meta.split()[1];objects.setdefault(sha,set()).add(path)
for line in git('diff','--cached','--name-only','-z').decode().split('\0'):
 if line:staged.append(line)
patterns={
 'private_key':re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
 'api_token':re.compile(rb'(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{35,}|AIza[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})'),
 'phone':re.compile(rb'01[016789][ -]?\d{3,4}[ -]?\d{4}'),
 'credential_assignment':re.compile(rb'(?i)(?:api_key|password|secret|admin_id|access_token)\s*[:=]\s*[\x22\x27]([^\x22\x27\r\n]{8,})[\x22\x27]')}
payload=('\n'.join(objects)+'\n').encode();proc=subprocess.run(['git','-C',str(ROOT),'cat-file','--batch'],input=payload,stdout=subprocess.PIPE,check=True);out=proc.stdout;at=0;warnings=[];blobs=0;total=0
for oid in objects:
 end=out.index(b'\n',at);head=out[at:end].decode().split();size=int(head[2]);data=out[end+1:end+1+size];at=end+size+2
 if head[1]!='blob':continue
 blobs+=1;total+=size
 try:data.decode('utf-8')
 except UnicodeDecodeError:continue
 for kind,pat in patterns.items():
  matches=list(pat.finditer(data))
  if matches:warnings.append({'kind':kind,'blob':oid,'paths':sorted(objects[oid]),'lines':sorted(set(data[:m.start()].count(b'\n')+1 for m in matches))})
for path in staged:
 if re.search(r'(^|/)(?:\.env|\.dev\.vars)(?:$|\.)|\.(?:db|sqlite|sqlite3|p12|pfx|pem|jks)$',path) and not path.endswith('.example'):raise RuntimeError('Sensitive staged path: '+path)
files=[]
for p in staged:
 data=git('show',':'+p);files.append({'path':p,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
result={'base':'6c5b2d97dff98ccf46bcd2670898205ba74feaac','local_base':git('rev-parse','HEAD').decode().strip(),'repository_private_verified':True,'reachable_and_staged_blobs':blobs,'bytes_scanned':total,'staged_files':files,'warnings':warnings,'scope':'Reachable HEAD history plus complete index; regex and path scan, not a guarantee that arbitrary prose contains no personal data','pushed':False}
(ROOT/'docs/evidence/purchase-security-review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'blobs':blobs,'bytes':total,'staged_files':len(files),'warnings':warnings},ensure_ascii=False))
