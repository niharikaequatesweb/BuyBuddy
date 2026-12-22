import asyncio
import sqlite3
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from buybuddy.shared_logistics import register

def test_shared_logistics(tmp_path,monkeypatch):
    target=tmp_path/"isolated.sqlite"
    for role in ("finance","technical","logistics"):
        monkeypatch.setenv("SHARED_"+role.upper()+"_TOKEN",role+"-test")
    with sqlite3.connect(target) as db:
        db.executescript((Path(__file__).resolve().parents[1]/"data/operational/schema.sql").read_text())
        db.execute("INSERT INTO customers VALUES ('C','Synthetic','ACTIVE')")
        db.execute("INSERT INTO checkouts VALUES ('C1','C','2026-01-01',100,'NONE','test')")
        db.execute("INSERT INTO orders VALUES ('O-1','C1','CONFIRMED','2026-01-01')")
        db.execute("INSERT INTO shipments VALUES ('S','O-1','Demo','NOT_DISPATCHED','2026-01-02','NONE')")
        db.execute("INSERT INTO payments VALUES ('P','C1',100,'CAPTURED','VERIFIED','NOT_REQUESTED','2026-01-01')")
    app=FastAPI()
    async def durable(op): return await op()
    register(app,target,durable)
    client=TestClient(app)
    url="/api/internal/logistics/orders/O-1"
    auth=lambda role:{"Authorization":"Bearer "+role+"-test"}
    payload={"action":"pack","expected_status":"NOT_DISPATCHED","idempotency_key":"k"}
    assert client.get(url).status_code==401
    assert client.get(url,headers=auth("finance")).status_code==200
    assert client.post(url+"/actions",json=payload,headers=auth("technical")).status_code==403
    assert client.post(url+"/actions",json=payload,headers=auth("finance")).status_code==403
    assert client.post(url+"/actions",json=payload,headers=auth("logistics")).status_code==200
    assert client.post(url+"/actions",json=payload,headers=auth("logistics")).status_code==200
    assert client.post(url+"/actions",json={**payload,"idempotency_key":"k2"},headers=auth("logistics")).status_code==409
    assert client.post(url+"/actions",json={**payload,"action":"refund"},headers=auth("logistics")).status_code==409
    assert client.delete(url,headers=auth("logistics")).status_code==405
    assert len(client.get(url+"/events",headers=auth("logistics")).json())==1
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT amount,status FROM payments").fetchone()==(100,"CAPTURED")
        assert db.execute("SELECT status FROM orders").fetchone()==("CONFIRMED",)
        assert db.execute("SELECT COUNT(*) FROM shared_logistics_audit").fetchone()==(1,)
