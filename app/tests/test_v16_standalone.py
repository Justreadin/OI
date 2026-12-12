import os, subprocess, sys
from app.browser_assistant import _profile_dir

def test_browser_profile_isolated_by_uid_and_host(tmp_path,monkeypatch):
    monkeypatch.setenv('BROWSER_DATA_DIR',str(tmp_path))
    a=_profile_dir('https://jobs.example.com/apply','uid-a')
    b=_profile_dir('https://jobs.example.com/apply','uid-b')
    c=_profile_dir('https://other.example.com/apply','uid-a')
    assert a!=b and a!=c
    assert os.path.isdir(tmp_path)

def test_standalone_v16_import_has_no_sqlalchemy_dependency():
    code='''import sys\nfrom fastapi.testclient import TestClient\nfrom app.v16_app import app\nassert "sqlalchemy" not in sys.modules\nc=TestClient(app)\nassert c.get("/").status_code==200\nassert c.get("/api/v16/dashboard").status_code==401\nassert c.get("/api/v16/discovery/opportunities").status_code==401\nimport app.firestore_discovery\nassert "sqlalchemy" not in sys.modules\n'''
    result=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True)
    assert result.returncode==0, result.stdout+'\n'+result.stderr
