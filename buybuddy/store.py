import json
from .database import connect, is_postgres
from pathlib import Path

class Store:
    def __init__(self, path):
        self.path=path if is_postgres(path) else Path(path)
        self.backend="postgresql" if is_postgres(path) else "sqlite"
        self.order_column="seq" if self.backend=="postgresql" else "rowid"
        with self.connect() as db:
            if self.backend=="postgresql": db.execute("BEGIN IMMEDIATE")
            schema="""
            CREATE TABLE IF NOT EXISTS learning (id TEXT PRIMARY KEY, record TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, payload TEXT NOT NULL, review_state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS investigations (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS metrics (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS learning_audit (id TEXT PRIMARY KEY, mode TEXT NOT NULL, record TEXT NOT NULL);
            """
            if self.backend=="postgresql":
                schema=schema.replace("PRIMARY KEY,", "PRIMARY KEY, seq BIGSERIAL UNIQUE,")
            db.executescript(schema)
    def connect(self):
        return connect(self.path)
    def local_memories(self):
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute(f"SELECT record FROM learning ORDER BY {self.order_column} DESC")]
    def save_local(self, record):
        with self.connect() as db:
            db.execute("INSERT INTO learning (id,record) VALUES (?,?) ON CONFLICT(id) DO NOTHING",(record["resolution_id"],json.dumps(record)))
    def ticket(self, id, payload):
        with self.connect() as db:
            db.execute("INSERT INTO tickets (id,payload,review_state) VALUES (?,?,?)",(id,json.dumps(payload),"pending"))
    def finalize_investigation(self, id, result, ticket=None):
        """Publish investigation, metric and optional review queue atomically.

        Operational actions retain their independent idempotent receipts.
        A failed publish rolls back all three records, never a partial dashboard.
        """
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if ticket is not None:
                db.execute("INSERT INTO tickets (id,payload,review_state) VALUES (?,?,?)",
                           (id,json.dumps(ticket),"pending"))
            db.execute("INSERT INTO metrics (id,payload) VALUES (?,?)",(id,json.dumps(result["metrics"])))
            db.execute("INSERT INTO investigations (id,payload) VALUES (?,?)",(id,json.dumps(result)))

    def superseded_learning(self, mode, issue):
        """Durable tombstones even when a provider retrieves only an old version."""
        with self.connect() as db:
            rows=db.execute("SELECT record FROM learning_audit WHERE mode=?",(mode,)).fetchall()
        records=(json.loads(r[0]) for r in rows)
        return {r["supersedes"] for r in records if r.get("issue")==issue
                and isinstance(r.get("supersedes"),str)}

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
            db.execute("INSERT INTO metrics (id,payload) VALUES (?,?)",(id,json.dumps(payload)))
    def metrics(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(f"SELECT payload FROM metrics ORDER BY {self.order_column} DESC LIMIT 100")]


    def save_investigation(self, id, payload):
        with self.connect() as db:
            db.execute("INSERT INTO investigations (id,payload) VALUES (?,?)",(id,json.dumps(payload)))
    def investigations(self):
        with self.connect() as db:
            rows=db.execute(f"SELECT i.payload,t.review_state FROM investigations i LEFT JOIN tickets t ON i.id=t.id ORDER BY i.{self.order_column} DESC LIMIT 100").fetchall()
        return [{**json.loads(payload),"review_state":state} for payload,state in rows]

    def record_learning(self, record, result, mode):
        with self.connect() as db:
            db.execute("INSERT INTO learning_audit (id,mode,record) VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",(record["resolution_id"],mode,json.dumps({**record,**result})))

    def complete_learning_review(self, tid, record, result, mode):
        """Commit the confirmed write audit and review-state transition together."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur=db.execute("UPDATE tickets SET review_state='approved' WHERE id=? AND review_state='writing'",(tid,))
            if cur.rowcount!=1:
                raise RuntimeError("Learning review claim no longer active")
            db.execute("INSERT INTO learning_audit (id,mode,record) VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                       (record["resolution_id"],mode,json.dumps({**record,**result})))

    def learning_audit(self, mode):
        with self.connect() as db:
            rows=db.execute(f"SELECT record FROM learning_audit WHERE mode=? ORDER BY {self.order_column} DESC LIMIT 100",(mode,)).fetchall()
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
