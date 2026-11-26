"""Local Docker/real-PostgreSQL smoke test. No external cloud calls.
Requires a disposable TEST_DATABASE_URL reachable from Docker Desktop.
"""
import json
import os
import subprocess
import time
import uuid
from urllib.parse import parse_qsl,urlencode,urlsplit,urlunsplit

import httpx
import psycopg
from argon2 import PasswordHasher


def docker(*args,**kwargs):
    return subprocess.run(["docker",*args],check=True,capture_output=True,text=True,**kwargs).stdout.strip()


def main():
    url=os.environ['TEST_DATABASE_URL']
    suffix=uuid.uuid4().hex
    schema='orbit_smoke_'+suffix
    name='orbit-smoke-'+suffix
    with psycopg.connect(url,autocommit=True) as con:con.execute(f'CREATE SCHEMA {schema}')
    parsed=urlsplit(url.replace('127.0.0.1','host.docker.internal'))
    target=urlunsplit((parsed.scheme,parsed.netloc,parsed.path,urlencode(parse_qsl(parsed.query)+[('options','-csearch_path='+schema)]),''))
    env=os.environ.copy()
    env.update(DATABASE_URL=target,ORBIT_MODE='cloud',ORBIT_STORAGE='s3',ORBIT_PUBLIC_URL='https://orbit.test.invalid',
        ORBIT_ADMIN_USER='owner',ORBIT_ADMIN_PASSWORD_HASH=PasswordHasher().hash('container-test-password'),
        S3_ENDPOINT_URL='https://storage.test.invalid',S3_BUCKET='never-contacted',S3_ACCESS_KEY_ID='test-only',S3_SECRET_ACCESS_KEY='test-only')
    started=False
    try:
        invalid=subprocess.run(['docker','run','--rm','orbit-studio:phase1'],capture_output=True,text=True,timeout=30)
        assert invalid.returncode!=0 and 'Missing cloud settings' in invalid.stderr
        args=['run','-d','--name',name,'-p','127.0.0.1::8000']
        for key in ('DATABASE_URL','ORBIT_MODE','ORBIT_STORAGE','ORBIT_PUBLIC_URL','ORBIT_ADMIN_USER','ORBIT_ADMIN_PASSWORD_HASH','S3_ENDPOINT_URL','S3_BUCKET','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY'):
            args.extend(['-e',key])
        args.append('orbit-studio:phase1');docker(*args,env=env);started=True
        binding=docker('port',name,'8000/tcp');base='http://'+binding
        for _ in range(100):
            try:
                if httpx.get(base+'/healthz',timeout=2).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.2)
        else:raise AssertionError(docker('logs',name))
        headers={'Host':'orbit.test.invalid','Origin':'https://orbit.test.invalid'}
        assert httpx.get(base+'/api/products',headers=headers).status_code==401
        result=httpx.post(base+'/api/auth/login',headers=headers,json={'username':'owner','password':'container-test-password'})
        assert result.status_code==200,result.text
        assert 'Secure' in result.headers['set-cookie'] and 'HttpOnly' in result.headers['set-cookie']
        headers['Cookie']=result.headers['set-cookie'].split(';',1)[0]
        assert httpx.get(base+'/api/products',headers=headers).json()==[]
        assert docker('exec',name,'id','-u')=='10001'
        assert docker('exec',name,'sh','-c','test -f /app/deploy/backup.sh && echo ready')=='ready'
        print(json.dumps({'passed':7,'failed':0,'checks':['missing config fails closed','PostgreSQL healthcheck','unauthenticated API blocked','login + Secure/HttpOnly cookie','authenticated API','non-root UID 10001','backup entrypoint packaged'],'tls':'TLS termination not exercised; local loopback transport only'},indent=2))
    finally:
        if started:
            docker('stop',name)
            # Keep stopped test container for inspection; no user files are mounted.
        with psycopg.connect(url,autocommit=True) as con:con.execute(f'DROP SCHEMA {schema} CASCADE')

if __name__=='__main__':main()
