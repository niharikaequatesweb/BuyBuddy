import json
import sqlite3
from pathlib import Path

class Store:
    def __init__(self, path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS learning (id TEXT PRIMARY KEY, record TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, payload TEXT NOT NULL, review_state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS investigations (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS metrics (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            """)
    def connect(self):
        return sqlite3.connect(self.path,timeout=10)
    def local_memories(self):
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT record FROM learning ORDER BY rowid DESC")]
    def save_local(self, record):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO learning VALUES (?,?)",(record["resolution_id"],json.dumps(record)))
    def ticket(self, id, payload):
        with self.connect() as db:
            db.execute("INSERT INTO tickets VALUES (?,?,?)",(id,json.dumps(payload),"pending"))
    def read_ticket(self, id):
        with self.connect() as db:
            row=db.execute("SELECT payload,review_state FROM tickets WHERE id=?",(id,)).fetchone()
        return (json.loads(row[0]),row[1]) if row else (None,None)
    def set_review(self, id, expected, state):
        with self.connect() as db:
            cur=db.execute("UPDATE tickets SET review_state=? WHERE id=? AND review_state=?",(state,id,expected))
            return cur.rowcount==1
    def add_metric(self, id, payload):
        with self.connect() as db:
            db.execute("INSERT INTO metrics VALUES (?,?)",(id,json.dumps(payload)))
    def metrics(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM metrics ORDER BY rowid DESC LIMIT 100")]


    def save_investigation(self, id, payload):
        with self.connect() as db:
            db.execute("INSERT INTO investigations VALUES (?,?)",(id,json.dumps(payload)))
    def investigations(self):
        with self.connect() as db:
            rows=db.execute("SELECT i.payload,t.review_state FROM investigations i LEFT JOIN tickets t ON i.id=t.id ORDER BY i.rowid DESC LIMIT 100").fetchall()
        return [{**json.loads(payload),"review_state":state} for payload,state in rows]

    def record_learning(self, record, result, mode):
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS learning_audit (id TEXT PRIMARY KEY, mode TEXT NOT NULL, record TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO learning_audit VALUES (?,?,?)",(record["resolution_id"],mode,json.dumps({**record,**result})))

    def learning_audit(self, mode):
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS learning_audit (id TEXT PRIMARY KEY, mode TEXT NOT NULL, record TEXT NOT NULL)")
            rows=db.execute("SELECT record FROM learning_audit WHERE mode=? ORDER BY rowid DESC LIMIT 100",(mode,)).fetchall()
            return [json.loads(r[0]) for r in rows]


    def read_investigation(self, tid):
        with self.connect() as db:
            row=db.execute("SELECT payload FROM investigations WHERE id=?",(tid,)).fetchone()
            return json.loads(row[0]) if row else None

    def mark_customer_feedback(self,tid,case_id,mode):
        """Persist only a synthetic feedback flag, not raw customer text."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT payload FROM investigations WHERE id=?",(tid,)).fetchone()
            if not row:return False
            payload=json.loads(row[0])
            if payload["case_id"]!=case_id or payload["metrics"]["memory_mode"]!=mode:return False
            payload["customer_feedback"]="Customer requested further human assistance."
            db.execute("UPDATE investigations SET payload=? WHERE id=?",(json.dumps(payload),tid))
            return True
