"""Archive a LOCAL database; stop the server first. Never deletes data or Meko memory."""
import argparse
import os
from datetime import datetime,timezone
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
p=argparse.ArgumentParser();p.add_argument("--confirm-server-stopped",action="store_true");args=p.parse_args()
if os.getenv("DATABASE_URL") or os.getenv("MEMORY_MODE","local")!="local" or not args.confirm_server_stopped:
    p.error("Only local demo state can be archived; stop the server and confirm first.")
db=Path(os.getenv("STATE_DB",".state/buybuddy.sqlite3"))
if any(Path(str(db)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
    p.error("SQLite has active sidecar state. Stop all processes and retry.")
if db.exists():
    target=db.with_name(db.name+"."+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".archive")
    db.rename(target);print("Archived",target)
else:print("No local state to archive.")
