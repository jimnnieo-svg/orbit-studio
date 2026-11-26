import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
os.environ['ORBIT_IGNORE_DOTENV']='1'
from app.db import init_db
from app.main import app

@pytest.fixture
def client(tmp_path,monkeypatch):
    for key in ('DATABASE_URL','ORBIT_MODE','ORBIT_STORAGE','ORBIT_ADMIN_PASSWORD_HASH','ORBIT_PUBLIC_URL'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('ORBIT_DATA_DIR',str(tmp_path/'appdata'))
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    init_db()
    with TestClient(app) as c: yield c
