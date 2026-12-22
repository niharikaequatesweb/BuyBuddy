"""Bounded Meko artifact storage for a single-writer synthetic SQLite demo."""
import base64
from contextlib import closing
from datetime import datetime, timezone
import gzip
import hashlib
import hmac
import io
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

import httpx

API = "https://api.mekodata.ai/api/v1"
MAX_ARTIFACT = 900_000  # Stay below the inline artifact threshold.
MAX_DATABASE = 16 * 1024 * 1024
# Meko Free documents 100 MB shared storage and inactivity-based expiry.
# Budget this namespace conservatively; never call an undocumented artifact delete.
MAX_SNAPSHOTS = 500
MAX_NAMESPACE_BYTES = 40_000_000
RESERVED_SNAPSHOTS = 5
MAGIC = b"BUYBUDDY-SNAPSHOT-V1\n"
INTERVAL = 300
HEX = re.compile(r"[0-9a-f]{64}")
REQUIRED_TABLES = {"op_meta","customers","products","inventory","checkouts","checkout_items","orders",
                   "order_items","payments","refunds","shipments","shipment_events","technical_logs",
                   "webhook_events","support_tickets","learning","learning_audit","tickets","investigations","metrics"}


class SnapshotError(RuntimeError):
    pass


class MekoArtifacts:
    def __init__(self, key, datapack, transport=None):
        if not key or not datapack:
            raise SnapshotError("Meko artifact credentials missing")
        self.path = API + "/datapacks/" + quote(datapack,safe="") + "/artifacts"
        self.headers = {"Authorization":"Bearer "+key,"User-Agent":"BuyBuddy-Synthetic/1.0"}
        self.transport = transport

    def call(self, method, suffix="", **kwargs):
        try:
            with httpx.Client(headers=self.headers,timeout=20,follow_redirects=False,transport=self.transport) as client:
                response=client.request(method,self.path+suffix,**kwargs)
            if response.status_code not in (200,201):
                raise SnapshotError("Meko artifact API returned HTTP "+str(response.status_code))
            payload=response.json()
            if not isinstance(payload,dict) or payload.get("error") or "data" not in payload:
                raise SnapshotError("Unexpected Meko artifact response")
            return payload["data"]
        except SnapshotError:
            raise
        except Exception:
            raise SnapshotError("Meko artifact connection or response failed") from None

    def list(self,prefix):
        rows=[]
        for page in range(1,6):
            payload=self.call("GET",params={"q":prefix,"page":page,"page_size":200})
            batch=payload if isinstance(payload,list) else next((payload[k] for k in ("artifacts","items","results","data") if isinstance(payload,dict) and isinstance(payload.get(k),list)),None)
            if batch is None:
                raise SnapshotError("Unrecognized artifact list response")
            rows.extend(batch)
            if len(batch)<200:
                return rows
        raise SnapshotError("Artifact listing exceeds safe pagination limit")

    def put(self,name,content):
        expected=hashlib.sha256(content).hexdigest()
        data=self.call("POST",json={"filename":name,"content_type":"application/octet-stream",
                                   "content_base64":base64.b64encode(content).decode("ascii")})
        if not isinstance(data,dict) or data.get("content_hash")!=expected:
            raise SnapshotError("Artifact upload hash not verified")
        return expected

    def get(self,digest):
        if not HEX.fullmatch(digest):
            raise SnapshotError("Invalid artifact hash")
        data=self.call("GET","/"+digest)
        encoded=data.get("content_base64") if isinstance(data,dict) else None
        if not isinstance(encoded,str) or len(encoded)>MAX_ARTIFACT*2:
            raise SnapshotError("Artifact bytes missing or oversized")
        try:
            content=base64.b64decode(encoded,validate=True)
        except Exception:
            raise SnapshotError("Invalid artifact encoding") from None
        if len(content)>MAX_ARTIFACT or hashlib.sha256(content).hexdigest()!=digest:
            raise SnapshotError("Artifact checksum mismatch")
        return content


class SnapshotManager:
    def __init__(self,path,client,namespace,signing_key,interval=INTERVAL):
        if not re.fullmatch(r"[a-z0-9-]{3,48}",namespace) or not signing_key:
            raise SnapshotError("Invalid snapshot namespace or signing key")
        self.path=Path(path).resolve()
        self.client=client
        self.namespace=namespace
        self.prefix=namespace+"-sqlite-v1-"
        self.key=signing_key.encode()
        self.interval=max(60,interval)
        self.lock=threading.Lock()
        self.last_hash=None
        self.pending_hash=None
        self.last_attempt=0.0
        self.last_verified=None
        self.snapshot_count=0
        self.snapshot_bytes=0
        self.size_bytes=0
        self.restored=False
        self.state="not_synced"
        self.message="No snapshot verified yet."

    def status(self):
        return {"enabled":True,"state":self.state,"message":self.message,
                "restored":self.restored,"last_verified_at":self.last_verified,
                "snapshots":self.snapshot_count,"snapshot_limit":MAX_SNAPSHOTS,
                "size_bytes":self.size_bytes,"snapshot_bytes":self.snapshot_bytes,"snapshot_budget_bytes":MAX_NAMESPACE_BYTES,
                "guest_writes_available":self.can_accept_guest_write(),"retention":"provider_expiry_latest_verified","interval_seconds":self.interval,
                "latest_hash":self.last_hash,"namespace":self.namespace,"immediate_backups":True}

    def can_accept_guest_write(self):
        # Reserve space for employee/recovery writes; unknown artifact sizes are
        # charged at the maximum possible size, never optimistically ignored.
        return (self.snapshot_count<MAX_SNAPSHOTS-RESERVED_SNAPSHOTS and
                self.snapshot_bytes+(RESERVED_SNAPSHOTS+1)*MAX_ARTIFACT<=MAX_NAMESPACE_BYTES)
    def _mac(self,data):
        return hmac.new(self.key,MAGIC+self.namespace.encode()+b"\n"+data,hashlib.sha256).hexdigest().encode()

    def encode(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/"backup.sqlite"
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=10)) as source, closing(sqlite3.connect(target)) as dest:
                source.backup(dest)
            raw=target.read_bytes()
        if len(raw)>MAX_DATABASE:
            raise SnapshotError("SQLite snapshot exceeds safe database size")
        packed=gzip.compress(raw,compresslevel=6,mtime=0)
        content=MAGIC+self._mac(packed)+b"\n"+packed
        if len(content)>MAX_ARTIFACT:
            raise SnapshotError("Compressed database exceeds inline artifact limit")
        return content

    def _decode(self,content):
        if not content.startswith(MAGIC) or len(content)>MAX_ARTIFACT:
            raise SnapshotError("Invalid snapshot format")
        signature,separator,packed=content[len(MAGIC):].partition(b"\n")
        if not separator or not hmac.compare_digest(signature,self._mac(packed)):
            raise SnapshotError("Snapshot signature mismatch; check namespace and signing key")
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(packed)) as f:
                raw=f.read(MAX_DATABASE+1)
        except Exception:
            raise SnapshotError("Invalid compressed snapshot") from None
        if len(raw)>MAX_DATABASE or not raw.startswith(b"SQLite format 3\x00"):
            raise SnapshotError("Invalid SQLite snapshot")
        return raw

    def _validate(self,path):
        try:
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                entries=db.execute("SELECT name,type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
                if any(kind not in ("table","index") for _,kind in entries):
                    raise SnapshotError("Unexpected SQLite schema objects")
                tables={name for name,kind in entries if kind=="table"}
                if not REQUIRED_TABLES<=tables<=REQUIRED_TABLES|{"customer_accounts","corrective_actions","support_action_receipts","checkout_destinations","gateway_transactions","shared_logistics_audit"} or db.execute("PRAGMA quick_check").fetchone()!=("ok",):
                    raise SnapshotError("Snapshot schema or database integrity invalid")
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise SnapshotError("Snapshot relational integrity invalid")
                if db.execute("SELECT value FROM op_meta WHERE key='seed_v1'").fetchone()!=("1",):
                    raise SnapshotError("Snapshot seed marker missing")
        except sqlite3.Error:
            raise SnapshotError("Snapshot SQLite validation failed") from None

    def _inventory(self):
        rows=self.client.list(self.prefix)
        pattern=re.compile(re.escape(self.prefix)+r"[0-9]{8}T[0-9]{12}Z\.bin")
        candidates=[]
        total_bytes=0
        for row in rows:
            if not isinstance(row,dict):
                raise SnapshotError("Malformed artifact listing")
            name=row.get("filename")
            if isinstance(name,str) and pattern.fullmatch(name):
                digest=row.get("content_hash")
                if not isinstance(digest,str) or not HEX.fullmatch(digest):
                    raise SnapshotError("Snapshot listing hash missing")
                size=row.get("size_bytes")
                total_bytes+=size if type(size) is int and 0<size<=MAX_ARTIFACT else MAX_ARTIFACT
                candidates.append((name,digest))
        self.snapshot_count=len(candidates)
        self.snapshot_bytes=total_bytes
        return sorted(candidates,reverse=True)

    def initialize(self):
        """Restore only into an absent local file. Never overwrite live SQLite."""
        with self.lock:
            inventory=self._inventory()
            if not inventory:
                self.state="ready"
                self.message="No prior snapshot; ready to back up the deterministic seed."
                return
            digest=inventory[0][1]
            content=self.client.get(digest)
            raw=self._decode(content)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.path.parent) as folder:
                temp=Path(folder)/"verified.sqlite"
                temp.write_bytes(raw)
                self._validate(temp)
                if not self.path.exists():
                    temp.replace(self.path)
                    self.restored=True
            self.last_hash=digest
            self.last_verified=datetime.now(timezone.utc).isoformat()
            self.size_bytes=len(content)
            self.state="restored" if self.restored else "ready"
            self.message="Verified latest Meko snapshot; "+("restored SQLite." if self.restored else "existing local SQLite retained.")

    def sync(self,manual=False):
        with self.lock:
            if not manual and time.monotonic()-self.last_attempt<self.interval:
                return self.status()
            self.last_attempt=time.monotonic()
            try:
                content=self.encode()
                digest=hashlib.sha256(content).hexdigest()
                inventory=self._inventory()
                latest=inventory[0][1] if inventory else None
                if latest!=self.last_hash:
                    # Recover only our own uncertain upload, never an unknown writer.
                    if latest and latest==self.pending_hash:
                        self._decode(self.client.get(latest))
                        self.last_hash=latest
                        self.pending_hash=None
                    else:
                        raise SnapshotError("Remote snapshot changed; restart or reconcile before syncing")
                if digest==latest:
                    if self.client.get(digest)!=content:
                        raise SnapshotError("Existing snapshot readback mismatch")
                    self.state="synced"
                    self.message="Current SQLite state already matches Meko; no duplicate uploaded."
                else:
                    if len(inventory)>=MAX_SNAPSHOTS or self.snapshot_bytes+len(content)>MAX_NAMESPACE_BYTES:
                        raise SnapshotError("Demo snapshot quota reached; no paid storage requested")
                    name=self.prefix+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".bin"
                    self.pending_hash=digest
                    self.client.put(name,content)
                    if self.client.get(digest)!=content:
                        raise SnapshotError("Snapshot readback mismatch")
                    if not any(h==digest for _,h in self._inventory()):
                        raise SnapshotError("Uploaded snapshot not yet discoverable")
                    self.last_hash=digest
                    self.pending_hash=None
                    self.state="synced"
                    self.message="SQLite backup uploaded to Meko and readback verified."
                self.size_bytes=len(content)
                self.last_verified=datetime.now(timezone.utc).isoformat()
            except SnapshotError as exc:
                self.state="error"
                self.message=str(exc)
            except Exception:
                self.state="error"
                self.message="SQLite backup failed; local state remains intact."
            return self.status()
