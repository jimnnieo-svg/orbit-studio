"""Read-only Git/working-source review. Emits locations/categories, never matched values."""
import hashlib,io,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args])
patterns={
 'private_key':re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
 'provider_token':re.compile(r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{25,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16})\b'),
 'credential_url':re.compile(r'https?://[^\s/:@]+:[^\s/@]{8,}@'),
 'secret_literal':re.compile(r'''(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|secret[_-]?key)\s*[:=]\s*["']([^"'\r\n]{12,})["']'''),
 'korean_resident_id':re.compile(r'(?<!\d)\d{6}-[1-4]\d{6}(?!\d)'),
 'mobile_number':re.compile(r'(?<!\d)010[- ]\d{4}[- ]\d{4}(?!\d)')}
findings=[];binary=[];text_count=0;scanned=set()
def scan(name,data,source):
 global text_count
 h=hashlib.sha256(data).hexdigest()
 if h in scanned:return
 scanned.add(h)
 if b'\x00' in data[:8000]:binary.append({'path':name,'bytes':len(data),'sha256':h});return
 try:s=data.decode('utf-8-sig')
 except UnicodeDecodeError:binary.append({'path':name,'bytes':len(data),'sha256':h});return
 text_count+=1
 for category,rx in patterns.items():
  for m in rx.finditer(s):findings.append({'path':name,'source':source,'category':category,'line':s.count('\n',0,m.start())+1,'fingerprint':hashlib.sha256(m.group().encode()).hexdigest()[:12]})
objects=[row.partition(' ') for row in git('rev-list','--objects','HEAD').decode().splitlines() if ' ' in row]
raw=subprocess.check_output(['git','-C',str(ROOT),'cat-file','--batch'],input=('\n'.join(sha for sha,_,name in objects)+'\n').encode())
stream=io.BytesIO(raw)
for sha,_,name in objects:
 header=stream.readline().split();data=stream.read(int(header[2]));stream.read(1)
 if header[1]==b'blob':scan(name,data,'history')
scan('COMMIT_MESSAGES',git('log','--format=%B','HEAD'),'history')
files=git('ls-files','--cached','--others','--exclude-standard','-z').decode().split('\0')
for name in files:
 if not name or name=='docs/evidence/security-review.json':continue
 p=ROOT/name
 if p.is_file():scan(name,p.read_bytes(),'working')
report={'scope_head':git('rev-parse','HEAD').decode().strip(),'text_blobs':text_count,'binary_blobs':binary,'findings':findings,'limitations':['Pattern scan is not proof that all secrets/PII are absent. Review warnings and binary evidence manually.','Untracked ignored DB/photos/env/runtime files are excluded from source, not deleted.']}
(ROOT/'docs/evidence/security-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'text_blobs':text_count,'binary_blobs':len(binary),'findings':findings},ensure_ascii=False,indent=2))
