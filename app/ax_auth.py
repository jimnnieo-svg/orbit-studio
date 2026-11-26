"""Department sessions scoped to AX routes; never grant legacy administrator access."""
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from . import auth
from .db import connect, now
from .ax_db import transaction

COOKIE = 'orbit_ax_session'


def users():
    value = json.loads(os.getenv('ORBIT_AX_USERS_JSON', '{}'))
    if os.getenv('ORBIT_ADMIN_PASSWORD_HASH'):
        value[os.getenv('ORBIT_ADMIN_USER', 'admin')] = {'password_hash': os.environ['ORBIT_ADMIN_PASSWORD_HASH'], 'role':'admin'}
    return value


def validate_users():
    if os.getenv('ORBIT_AX_USERS_JSON') and not os.getenv('ORBIT_ADMIN_PASSWORD_HASH'):
        raise RuntimeError('Department access requires ORBIT_ADMIN_PASSWORD_HASH to protect legacy administrator APIs')
    from argon2 import extract_parameters, Type
    for name, entry in users().items():
        if not name or entry.get('role') not in ('admin','md','marketing','cs'):
            raise RuntimeError('Invalid AX user role')
        p = extract_parameters(entry['password_hash'])
        if p.type != Type.ID or p.memory_cost < 19456 or p.time_cost < 2:
            raise RuntimeError('AX users require Argon2id password hashes')


def version(entry):
    return hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()


def origin(request):
    public = os.getenv('ORBIT_PUBLIC_URL', str(request.base_url)).rstrip('/')
    if request.method not in ('GET','HEAD') and request.headers.get('origin','').rstrip('/') != public:
        raise HTTPException(403,'허용되지 않은 요청 출처입니다.')


def principal(request: Request):
    origin(request)
    if auth.enabled() and auth.session(request):
        return {'username':os.getenv('ORBIT_ADMIN_USER','admin'), 'role':'admin'}
    digest = hashlib.sha256(request.cookies.get(COOKIE,'').encode()).hexdigest()
    with connect() as con:
        row = con.execute('SELECT * FROM ax_sessions WHERE id=?',(digest,)).fetchone()
    if row and row['expires_at'] > now():
        entry = users().get(row['username'])
        if entry and secrets.compare_digest(version(entry),row['credential_version']):
            return {'username':row['username'],'role':entry['role']}
    raise HTTPException(401,'업무 계정으로 로그인해 주세요.')


def require(*roles):
    def dependency(user=Depends(principal)):
        if user['role'] not in roles:
            raise HTTPException(403,'이 업무에 접근할 권한이 없습니다.')
        return user
    return dependency


class Login(BaseModel):
    username: str = Field(min_length=1,max_length=100)
    password: str = Field(min_length=1,max_length=256)


def login(body, request, response):
    origin(request)
    from argon2 import PasswordHasher
    from argon2.exceptions import VerificationError, InvalidHashError
    with connect() as con:
        transaction(con)
        con.execute("INSERT OR IGNORE INTO ax_guard(id) VALUES('login')")
        guard=con.execute("SELECT * FROM ax_guard WHERE id='login'").fetchone()
        if guard['locked_until'] > now(): raise HTTPException(429,'로그인 시도가 많습니다. 잠시 후 다시 시도해 주세요.')
        entry=users().get(body.username)
        try: verified=bool(entry and PasswordHasher().verify(entry['password_hash'],body.password))
        except (VerificationError,InvalidHashError): verified=False
        if not verified:
            failures=guard['failures']+1 if not guard['locked_until'] else 1
            until=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat(timespec='seconds') if failures>=5 else ''
            con.execute("UPDATE ax_guard SET failures=?,locked_until=? WHERE id='login'",(failures,until));con.commit()
            raise HTTPException(401,'계정 또는 비밀번호를 확인해 주세요.')
        token=secrets.token_urlsafe(32)
        con.execute('INSERT INTO ax_sessions(id,username,role,credential_version,expires_at) VALUES(?,?,?,?,?)',
                    (hashlib.sha256(token.encode()).hexdigest(),body.username,entry['role'],version(entry),(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat(timespec='seconds')))
        con.execute("UPDATE ax_guard SET failures=0,locked_until='' WHERE id='login'");con.commit()
    response.set_cookie(COOKIE,token,httponly=True,secure=auth.cloud(),samesite='strict',max_age=28800)
    return {'username':body.username,'role':entry['role']}
