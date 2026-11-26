import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
from app.db import init_db
from app.main import app

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('ORBIT_DATA_DIR',str(tmp_path/'appdata'))
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    init_db()
    with TestClient(app) as c: yield c
