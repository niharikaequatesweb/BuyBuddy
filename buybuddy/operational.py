"""Synthetic operational data. Explicit parameterized read tools; no model-generated SQL."""
from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
from .database import connect, is_postgres
import uuid
from .cases import CASES, PLAYBOOKS
from .destinations import CITY_TIERS, destination, estimated_date, eta_for_checkout

SCHEMA=Path(__file__).resolve().parent.parent/'data/operational/schema.sql'
FEATURED=[('P-001','AeroRun Sneakers','Lightweight running shoes',2499,1),
          ('P-002','Pulse Headphones','Wireless audio',4299,1),
          ('P-003','Orbit Smartwatch','Activity and time tracking',3799,1),
          ('P-004','Slate Backpack','Everyday travel bag',1899,1)]
TABLES=('customers','products','inventory','checkouts','checkout_items','orders','order_items','payments','refunds','shipments','shipment_events','technical_logs','webhook_events','support_tickets')
STORE_SCENARIOS={"existing_order":"BB-1003","payment_order_mismatch":"BB-1001","refund_pending":"BB-4001","paid_order_unshipped":"BB-7002","checkout_502":"BB-8007"}
TODAY='2026-12-01'  # fixed reference date for deterministic historical seed only

class OperationalDB:
    def __init__(self,path):
        self.path=path if is_postgres(path) else Path(path).resolve()
        self.backend="postgresql" if is_postgres(path) else "sqlite"
        with closing(self.connect()) as db:
            if self.backend=="sqlite":
                db.executescript(SCHEMA.read_text())
            with db:
                db.execute('BEGIN IMMEDIATE')
                if self.backend=="postgresql":
                    db.executescript(SCHEMA.read_text())
                if not db.execute("SELECT 1 FROM op_meta WHERE key='seed_v1'").fetchone():
                    self.seed(db)
                    db.execute("INSERT INTO op_meta VALUES ('seed_v1','1')")
    def connect(self,readonly=False):
        return connect(self.path,readonly,named=True)
    def seed(self,db):
        db.executemany('INSERT INTO customers VALUES (?,?,?)',[(f'C-{i:04}',f'Demo customer {i:04}','ACTIVE') for i in range(1,201)])
        products=FEATURED+[(f'P-{i:03}',f'{["Desk lamp","Travel mug","Notebook","USB cable","Storage box","Phone stand"][i%6]} — model {i:02}','Synthetic catalog item',399+i*79,0) for i in range(5,51)]
        db.executemany('INSERT INTO products VALUES (?,?,?,?,?)',products)
        db.executemany('INSERT INTO inventory VALUES (?,?,?)',[(p[0],50+i%50,'DEMO-WH') for i,p in enumerate(products)])
        templates=list(CASES.values())
        # Keep the existing 45 named scenarios, plus 255 linked repeat cases and 700 normal checkouts.
        for i in range(1,1001):
            case=templates[(i-1)%len(templates)] if i<=300 else None
            issue=case.issue if case else 'existing_order'
            ref=f'CHK-{i:05}'; customer=f'C-{(i-1)%200+1:04}'
            product=products[(i-1)%50]
            items=[(product[0],1,product[3])]
            if i%3==0:
                other=products[i%50];items.append((other[0],2,other[3]))
            support_id=case.id if i<=len(templates) else (f'SUP-{i:05}' if case else None)
            self.insert_checkout(db,ref,customer,items,issue,'seed',support_id,case.id if case else None, i)
    def insert_checkout(self,db,ref,customer,items,issue,source,support_id,template_id,index=0,city=None):
        created=TODAY if source=='seed' else datetime.now(timezone.utc).isoformat()
        total=sum(q*p for _,q,p in items)
        no_order=issue in {'payment_order_mismatch','failed_payment','webhook_order_sync','checkout_502','auth_otp','cart_stale','api_timeout_search','sso_saml_error'}
        no_payment=issue in {'checkout_502','auth_otp','cart_stale','api_timeout_search','sso_saml_error'}
        reconciliation='VERIFIED' if issue=='payment_order_mismatch' else 'PENDING' if issue=='webhook_order_sync' else 'NOT_APPLICABLE'
        db.execute('INSERT INTO checkouts VALUES (?,?,?,?,?,?)',(ref,customer,created,total,reconciliation,source))
        if city:
            db.execute("INSERT INTO checkout_destinations VALUES (?,?,?)",(ref,city,CITY_TIERS[city]))
        db.executemany('INSERT INTO checkout_items VALUES (?,?,?,?)',[(ref,*item) for item in items])
        order_id='ORD-'+ref[4:]
        if not no_order:
            db.execute('INSERT INTO orders VALUES (?,?,?,?)',(order_id,ref,'CONFIRMED',created))
            db.executemany('INSERT INTO order_items VALUES (?,?,?,?)',[(order_id,*item) for item in items])
        payment_id='PAY-'+ref[4:]+'-1'
        if not no_payment:
            status='FAILED' if issue=='failed_payment' else 'CAPTURED'
            auth='UNVERIFIED' if issue=='payment_dispute' else 'VERIFIED'
            eligibility='UNKNOWN' if issue in {'duplicate_charge','payment_dispute'} else 'NOT_REQUESTED'
            db.execute('INSERT INTO payments VALUES (?,?,?,?,?,?,?)',(payment_id,ref,total,status,auth,eligibility,created))
            if issue=='duplicate_charge':
                db.execute('INSERT INTO payments VALUES (?,?,?,?,?,?,?)',('PAY-'+ref[4:]+'-2',ref,total,'CAPTURED','VERIFIED','UNKNOWN',created))
            if issue=='refund_pending':
                db.execute('INSERT INTO refunds VALUES (?,?,?,?,?)',('REF-'+ref[4:],payment_id,total,'INITIATED','PENDING'))
        if not no_order:
            status='NOT_DISPATCHED' if issue=='paid_order_unshipped' else 'IN_TRANSIT' if issue=='delivery_delay' else 'DELIVERED'
            if source=='store' and issue=='existing_order':status='NOT_DISPATCHED'
            eta=estimated_date(CITY_TIERS.get(city)) if source=='store' else '2020-01-01' if issue=='delivery_delay' else '2026-12-04'
            reason='MANUAL_REVIEW_PENDING' if issue=='paid_order_unshipped' else 'NONE'
            shipment='SHP-'+ref[4:]
            db.execute('INSERT INTO shipments VALUES (?,?,?,?,?,?)',(shipment,order_id,'Demo carrier',status,eta,reason))
            for j,step in enumerate(['BOOKED']+(['IN_TRANSIT','DELIVERED'] if status=='DELIVERED' else ['IN_TRANSIT'] if status=='IN_TRANSIT' else [])):
                db.execute('INSERT INTO shipment_events VALUES (?,?,?,?)',(f'{shipment}-{j}',shipment,step,created))
        if issue in {'payment_order_mismatch','webhook_order_sync'}:
            db.execute('INSERT INTO webhook_events VALUES (?,?,?,?)',('WH-'+ref[4:],ref,'ORDER_CREATE','DEAD_LETTER' if issue=='webhook_order_sync' else 'RECONCILED'))
        elif not no_payment:
            db.execute('INSERT INTO webhook_events VALUES (?,?,?,?)',('WH-'+ref[4:],ref,'PAYMENT','FAILED' if issue=='failed_payment' else 'PROCESSED'))
        facts={
            'checkout_502':{'service':'promo','http_status':502,'endpoint':'/api/v2/promo/validate','cache_stale':1},
            'auth_otp':{'service':'auth','smtp_status':'soft_bounce','rate_limited':1,'provider':'primary'},
            'cart_stale':{'service':'cart','cart_conflict':1,'jwt_refresh':1,'platform':'mobile'},
            'app_crash_ios':{'service':'mobile','app_version':'4.12.0','os':'iOS 18','tracking_url':None},
            'api_timeout_search':{'service':'search','p95_ms':10400+(index%5)*500,'replica_lag':1,'cache_enabled':0},
            'sso_saml_error':{'service':'identity','idp_cert_rotated':1,'metadata_stale':1},
        }.get(issue,{'service':'checkout','http_status':504 if issue=='webhook_order_sync' else 200,'endpoint':'/api/orders'})
        fields=['log_id','checkout_id',*facts]
        db.execute('INSERT INTO technical_logs ('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+')',('LOG-'+ref[4:],ref,*facts.values()))
        if source=="store":
            # Synthetic authoritative events are generated only for explicitly selected demo scenarios.
            # These are not customer claims or model decisions.
            event={"refund_pending":("REFUND_SETTLEMENT","CONFIRMED"),
                   "paid_order_unshipped":("WAREHOUSE_RELEASE","APPROVED"),
                   "checkout_502":("PROMO_CACHE_REFRESH","APPROVED")}.get(issue)
            if event:db.execute("INSERT INTO webhook_events VALUES (?,?,?,?)",("AUTH-"+ref[4:],ref,*event))
        if support_id: db.execute('INSERT INTO support_tickets VALUES (?,?,?,?)',(support_id,ref,template_id,source))
    def catalog(self):
        with closing(self.connect(True)) as db:
            return [dict(r) for r in db.execute('SELECT p.product_id,p.name,p.description,p.price,i.available FROM products p JOIN inventory i USING(product_id) ORDER BY product_id')]
    def simulate(self,items,customer_id='C-0001',issue='payment_order_mismatch',city=None):
        # Only cart writes are allowed here. No external payment or inventory changes.
        if issue not in STORE_SCENARIOS:raise ValueError('Unsupported demo scenario.')
        if city is not None and city not in CITY_TIERS:raise ValueError('Select a supported delivery city.')
        if not items or len(items)>10: raise ValueError('Choose 1–10 demo products.')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT COUNT(*) FROM checkouts WHERE source='store'").fetchone()[0]>=1000: raise ValueError('Synthetic checkout limit reached; use existing demo records.')
            qty={}
            for item in items:
                pid,q=item['product_id'],item['quantity']
                if type(q) is not int or not 1<=q<=10: raise ValueError('Quantity must be 1–10.')
                qty[pid]=qty.get(pid,0)+q
                if qty[pid]>10: raise ValueError('Quantity must be 1–10 per product.')
            lines=[]
            for pid,q in qty.items():
                row=db.execute('SELECT p.price,i.available FROM products p JOIN inventory i USING(product_id) WHERE p.product_id=?',(pid,)).fetchone()
                if not row or q>row['available']: raise ValueError('Invalid demo product or quantity.')
                lines.append((pid,q,row['price']))
            ref='CHK-'+uuid.uuid4().hex[:12].upper()
            if customer_id.startswith('G-'):
                db.execute("INSERT INTO customers VALUES (?,?,?) ON CONFLICT(customer_id) DO NOTHING",(customer_id,'Demo guest','ACTIVE'))
            template=STORE_SCENARIOS[issue]
            self.insert_checkout(db,ref,customer_id,lines,issue,'store',ref,template,city=city)
            return {'checkout_id':ref,'amount':sum(q*p for _,q,p in lines),'currency':'INR','synthetic':True,'order_id':None if issue in {'payment_order_mismatch','checkout_502'} else 'ORD-'+ref[4:]}
    def restore_paid_order(self, ref, customer_id, ticket_id):
        """Restore only an owned, synthetic checkout with exactly one verified captured payment.
        This is a fixed, atomic operation; the model never supplies SQL or amounts.
        """
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            record=db.execute("SELECT * FROM checkouts WHERE checkout_id=? AND customer_id=? AND source='store'",(ref,customer_id)).fetchone()
            if not record:
                return None
            existing=db.execute('SELECT * FROM corrective_actions WHERE checkout_id=?',(ref,)).fetchone()
            if existing:
                return dict(existing)
            payments=self._rows(db,'SELECT * FROM payments WHERE checkout_id=?',ref)
            items=self._rows(db,'SELECT * FROM checkout_items WHERE checkout_id=?',ref)
            hooks=self._rows(db,'SELECT * FROM webhook_events WHERE checkout_id=?',ref)
            if (record['reconciliation']!='VERIFIED' or len(payments)!=1 or not items
                or sum(i['quantity']*i['unit_price'] for i in items)!=record['amount']
                or payments[0]['status']!='CAPTURED' or payments[0]['authorization']!='VERIFIED'
                or payments[0]['amount']!=record['amount'] or payments[0]['refund_eligibility']!='NOT_REQUESTED'
                or not any(h['event_type']=='ORDER_CREATE' and h['status']=='RECONCILED' for h in hooks)
                or db.execute('SELECT 1 FROM orders WHERE checkout_id=?',(ref,)).fetchone()
                or db.execute('SELECT 1 FROM refunds WHERE payment_id=?',(payments[0]['payment_id'],)).fetchone()):
                return None
            order_id='ORD-'+ref[4:]
            shipment_id='SHP-'+ref[4:]
            now=datetime.now(timezone.utc).isoformat()
            db.execute('INSERT INTO orders VALUES (?,?,?,?)',(order_id,ref,'CONFIRMED',now))
            db.execute('INSERT INTO order_items SELECT ?,product_id,quantity,unit_price FROM checkout_items WHERE checkout_id=?',(order_id,ref))
            db.execute('INSERT INTO shipments VALUES (?,?,?,?,?,?)',(shipment_id,order_id,'Demo carrier','NOT_DISPATCHED',eta_for_checkout(db,ref),'NONE'))
            db.execute('INSERT INTO shipment_events VALUES (?,?,?,?)',(shipment_id+'-0',shipment_id,'BOOKED',now))
            db.execute("UPDATE checkouts SET reconciliation='RESTORED' WHERE checkout_id=?",(ref,))
            db.execute("INSERT INTO corrective_actions VALUES (?,?,?,?,?)",(ref,ticket_id,order_id,'restore_paid_order',now))
            return dict(db.execute('SELECT * FROM corrective_actions WHERE checkout_id=?',(ref,)).fetchone())
    def repair_receipt(self, ref, ticket_id=None):
        with closing(self.connect(True)) as db:
            record=self._resolve(db,ref)
            if not record:return None
            receipt=db.execute('SELECT * FROM corrective_actions WHERE checkout_id=?',(record['checkout_id'],)).fetchone()
            if not receipt or (ticket_id and receipt['ticket_id']!=ticket_id):return None
            if record['order_id']!=receipt['order_id'] or record['reconciliation']!='RESTORED':return None
            items=db.execute('SELECT product_id,quantity,unit_price FROM checkout_items WHERE checkout_id=? ORDER BY product_id',(record['checkout_id'],)).fetchall()
            purchased=db.execute('SELECT product_id,quantity,unit_price FROM order_items WHERE order_id=? ORDER BY product_id',(receipt['order_id'],)).fetchall()
            payments=self._rows(db,'SELECT * FROM payments WHERE checkout_id=?',record['checkout_id'])
            if not items or [dict(r) for r in items]!=[dict(r) for r in purchased] or len(payments)!=1 or payments[0]['status']!='CAPTURED' or payments[0]['authorization']!='VERIFIED' or payments[0]['amount']!=record['amount'] or record['order_status']!='CONFIRMED':return None
            if sum(r["quantity"]*r["unit_price"] for r in items)!=record["amount"]:return None
            if db.execute("SELECT 1 FROM refunds WHERE payment_id=?",(payments[0]["payment_id"],)).fetchone():return None
            if not db.execute('SELECT 1 FROM shipments WHERE order_id=?',(receipt['order_id'],)).fetchone():return None
            return dict(receipt)
    def customer_orders(self,customer_id,samples=()):
        """Only the guest's own data plus explicitly allowed fictional sample checkouts."""
        with closing(self.connect(True)) as db:
            sample_sql=" OR (c.source='seed' AND st.support_id IN ("+','.join('?' for _ in samples)+"))" if samples else ""
            rows=db.execute("""SELECT c.checkout_id,c.amount,c.created_at,c.source,c.reconciliation,o.order_id,o.status,
                st.support_id,st.template_id,sh.status shipment_status,sh.estimated_date shipment_eta,sh.reason shipment_reason,d.city destination_city,d.tier destination_tier FROM checkouts c
                LEFT JOIN orders o USING(checkout_id) LEFT JOIN support_tickets st USING(checkout_id)
                LEFT JOIN shipments sh USING(order_id) LEFT JOIN checkout_destinations d ON d.checkout_id=c.checkout_id WHERE (c.customer_id=?"""+sample_sql+
                ") ORDER BY c.created_at DESC,c.checkout_id DESC LIMIT 100",(customer_id,*samples)).fetchall()
            result=[]
            for raw in rows:
                row=dict(raw);ref=row["checkout_id"]
                row["items"]=self._rows(db,"SELECT p.product_id,p.name,ci.quantity,ci.unit_price FROM checkout_items ci JOIN products p USING(product_id) WHERE ci.checkout_id=?",ref)
                row["payments"]=self._rows(db,"SELECT status,amount FROM payments WHERE checkout_id=? ORDER BY payment_id",ref)
                row["refunds"]=self._rows(db,"SELECT r.status,r.amount,r.settlement FROM refunds r JOIN payments p USING(payment_id) WHERE p.checkout_id=?",ref)
                row["sample"]=row.pop("source")=="seed"
                row.pop("support_id",None)
                template=CASES.get(row.pop("template_id",None))
                row["issue"]=template.issue if template else "existing_order"
                row["retry_ready"]=row["issue"]=="checkout_502" and row["reconciliation"]=="READY_TO_RETRY"
                row.pop("reconciliation",None)
                result.append(row)
            return result
    def resolve(self,ref):
        with closing(self.connect(True)) as db:
            return self._resolve(db,ref)
    def _resolve(self,db,ref):
        row=db.execute('''SELECT c.checkout_id,c.amount,c.reconciliation,c.source,o.order_id,o.status order_status,s.template_id
            FROM checkouts c LEFT JOIN orders o USING(checkout_id) LEFT JOIN support_tickets s USING(checkout_id)
            WHERE c.checkout_id=? OR o.order_id=? OR s.support_id=?''',(ref,ref,ref)).fetchone()
        return dict(row) if row else None
    def logistics_summary(self):
        with closing(self.connect(True)) as db:
            row=db.execute("""SELECT COUNT(*) total,
                SUM(CASE WHEN UPPER(status)='NOT_DISPATCHED' THEN 1 ELSE 0 END) awaiting_dispatch,
                SUM(CASE WHEN UPPER(status)='IN_TRANSIT' THEN 1 ELSE 0 END) in_transit,
                SUM(CASE WHEN UPPER(status)='DELIVERED' THEN 1 ELSE 0 END) delivered
                FROM shipments""").fetchone()
            return {k:int(row[k] or 0) for k in ("total","awaiting_dispatch","in_transit","delivered")} | {"mode":"demo","simulated":True}

    def logistics_orders(self,query=""):
        with closing(self.connect(True)) as db:
            pattern="%"+query.strip()+"%"
            rows=db.execute("""SELECT o.order_id,o.status order_status,s.shipment_id,s.carrier,s.status shipment_status,
                s.estimated_date,c.amount,c.created_at,COALESCE(d.city,'Demo destination') destination_city
                FROM shipments s JOIN orders o USING(order_id) JOIN checkouts c USING(checkout_id)
                LEFT JOIN checkout_destinations d USING(checkout_id)
                WHERE o.order_id LIKE ? OR s.shipment_id LIKE ? OR COALESCE(d.city,'') LIKE ?
                ORDER BY CASE WHEN s.status='NOT_DISPATCHED' THEN 0 WHEN s.status='IN_TRANSIT' THEN 1 ELSE 2 END,c.created_at DESC,o.order_id DESC LIMIT 100""",(pattern,pattern,pattern)).fetchall()
            return {"orders":[dict(r) for r in rows],"mode":"demo","simulated":True}

    def dispatch_demo(self,order_id):
        from datetime import datetime,timedelta,timezone
        from uuid import uuid4
        route=[
            ("Picked up · BuyBuddy demo fulfilment centre","Jodhpur",26.2389,73.0243),
            ("In transit · Demo checkpoint","Pali",25.7711,73.3234),
            ("Arrived · Demo sorting hub","Ajmer",26.4499,74.6399),
            ("Out for delivery · Demo hub","Jaipur",26.9124,75.7873),
        ]
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT s.shipment_id,s.status FROM shipments s JOIN orders o USING(order_id) WHERE o.order_id=?",(order_id,)).fetchone()
            if not row:raise ValueError("No shipment exists for this order.")
            if row["status"]!="NOT_DISPATCHED":raise ValueError("Only an order awaiting dispatch can be dispatched in demo mode.")
            now=datetime.now(timezone.utc)
            db.execute("UPDATE shipments SET status='IN_TRANSIT',carrier='BuyBuddy Demo Logistics' WHERE shipment_id=?",(row["shipment_id"],))
            for i,(status,location,lat,lon) in enumerate(route):
                db.execute("INSERT INTO shipment_demo_events(event_id,shipment_id,status,location,latitude,longitude,event_at) VALUES (?,?,?,?,?,?,?)",
                    ("DEMO-"+uuid4().hex[:16],row["shipment_id"],status,location,lat,lon,(now-timedelta(hours=(len(route)-i-1)*4)).isoformat()))
            return {"order_id":order_id,"shipment_id":row["shipment_id"],"status":"IN_TRANSIT","mode":"demo","simulated":True}

    def deliver_demo(self,shipment_id):
        from datetime import datetime,timezone
        from uuid import uuid4
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT status FROM shipments WHERE shipment_id=?",(shipment_id,)).fetchone()
            if not row:raise ValueError("Shipment not found.")
            if row["status"]!="IN_TRANSIT":raise ValueError("Only an in-transit demo shipment can be marked delivered.")
            db.execute("UPDATE shipments SET status='DELIVERED' WHERE shipment_id=?",(shipment_id,))
            db.execute("INSERT INTO shipment_demo_events(event_id,shipment_id,status,location,latitude,longitude,event_at) VALUES (?,?,?,?,?,?,?)",
                ("DEMO-"+uuid4().hex[:16],shipment_id,"Delivered · Demo completed","Jaipur",26.9124,75.7873,datetime.now(timezone.utc).isoformat()))
            return {"shipment_id":shipment_id,"status":"DELIVERED","mode":"demo","simulated":True}

    def track_demo(self,shipment_ref):
        with closing(self.connect(True)) as db:
            row=db.execute("""SELECT s.shipment_id,s.order_id,s.carrier,s.status,s.estimated_date,d.city destination_city
                FROM shipments s JOIN orders o USING(order_id) JOIN checkouts c USING(checkout_id)
                LEFT JOIN checkout_destinations d USING(checkout_id)
                WHERE s.shipment_id=? OR s.order_id=? LIMIT 1""",(shipment_ref,shipment_ref)).fetchone()
            if not row:return None
            events=db.execute("SELECT status,location,latitude,longitude,event_at FROM shipment_demo_events WHERE shipment_id=? ORDER BY event_at",(row["shipment_id"],)).fetchall()
            return {"shipment":dict(row),"events":[dict(e) for e in events],"mode":"demo","simulated":True,
                    "notice":"All tracking events and map coordinates are simulated demonstration data, not live courier GPS."}

    def counts(self):
        with closing(self.connect(True)) as db:
            return {table:db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in TABLES}
    def order_list(self,query='',limit=20,offset=0):
        # Only whitelisted synthetic fields; bound LIKE parameters; bounded pagination.
        with closing(self.connect(True)) as db:
            pattern='%'+query+'%'
            where='WHERE c.checkout_id LIKE ? OR COALESCE(o.order_id,\'\') LIKE ? OR COALESCE(s.support_id,\'\') LIKE ?'
            params=(pattern,pattern,pattern)
            base=' FROM checkouts c LEFT JOIN orders o USING(checkout_id) LEFT JOIN support_tickets s USING(checkout_id)'
            rows=db.execute('SELECT c.checkout_id,c.amount,c.source,o.order_id,o.status,s.support_id'+base+where+' ORDER BY (c.source=\'store\') DESC,c.created_at DESC,c.checkout_id DESC LIMIT ? OFFSET ?',(*params,limit,offset))
            return {'total':db.execute('SELECT COUNT(*)'+base+where,params).fetchone()[0],'records':[dict(r) for r in rows]}
    def _rows(self,db,sql,ref):
        return [dict(r) for r in db.execute(sql,(ref,))]
    def evidence(self,ref,case):
        """Query narrowly scoped agent views and derive conditions from current rows, not fixture strings."""
        with closing(self.connect(True)) as db:
            db.execute('BEGIN')
            record=self._resolve(db,ref)
            if not record: return None
            cid=record['checkout_id']
            p=self._rows(db,'SELECT payment_id,status,amount,"authorization",refund_eligibility FROM payments WHERE checkout_id=? ORDER BY payment_id',cid)
            refunds=self._rows(db,'SELECT r.refund_id,r.amount,r.status,r.settlement FROM refunds r JOIN payments p USING(payment_id) WHERE p.checkout_id=?',cid)
            logs=self._rows(db,'SELECT * FROM technical_logs WHERE checkout_id=? ORDER BY log_id',cid)
            hooks=self._rows(db,'SELECT webhook_id,event_type,status FROM webhook_events WHERE checkout_id=?',cid)
            shipments=self._rows(db,'SELECT s.shipment_id,s.status,s.estimated_date,s.reason,s.carrier FROM shipments s JOIN orders o USING(order_id) WHERE o.checkout_id=?',cid)
            tracking=self._rows(db,'SELECT e.status,e.event_at FROM shipment_events e JOIN shipments s USING(shipment_id) JOIN orders o USING(order_id) WHERE o.checkout_id=? ORDER BY e.event_id',cid)
            lines=self._rows(db,'SELECT p.name,ci.quantity,ci.unit_price,i.available FROM checkout_items ci JOIN products p USING(product_id) JOIN inventory i USING(product_id) WHERE ci.checkout_id=?',cid)
        captured=[x for x in p if x['status']=='CAPTURED']; log=logs[-1] if logs else {}; sh=shipments[0] if shipments else {}; rf=refunds[0] if refunds else {}
        conditions=set()
        if captured: conditions.add('captured')
        else: conditions.add('no_capture')
        if record['order_id'] and record['order_status']=='CONFIRMED': conditions.add('order_exists')
        elif not record['order_id']: conditions.add('missing_order')
        if record['reconciliation']=='VERIFIED':conditions.add('reconciliation_verified')
        if len(captured)==2:conditions.add('duplicate_charge')
        if any(x['status']=='FAILED' for x in p): conditions.add('payment_failed')
        if any(x['authorization']=='UNVERIFIED' for x in p):conditions.add('authorization_unverified')
        if any(x['refund_eligibility']=='UNKNOWN' for x in p):conditions.add('manual_review_required')
        if rf.get('status')=='INITIATED':conditions.add('refund_initiated')
        if rf.get('settlement')=='PENDING':conditions.add('settlement_pending')
        if sh.get('status')=='NOT_DISPATCHED':conditions.add('not_dispatched')
        if sh.get('reason')=='MANUAL_REVIEW_PENDING':conditions.add('fulfillment_review_pending')
        if sh.get('status')=='IN_TRANSIT':
            conditions.add('in_transit')
            if sh.get('estimated_date','9999')<date.today().isoformat():conditions.add('overdue')
        if any(x['status']=='DEAD_LETTER' for x in hooks):conditions.add('webhook_dlq')
        checks={'http_502':log.get('http_status')==502,'promo_endpoint':log.get('endpoint')=='/api/v2/promo/validate','stale_cache':log.get('cache_stale')==1,
                'smtp_soft_bounce':log.get('smtp_status')=='soft_bounce','rate_limited':log.get('rate_limited')==1,
                'cart_version_conflict':log.get('cart_conflict')==1,'jwt_refresh':log.get('jwt_refresh')==1,'mobile':log.get('platform')=='mobile',
                'ios_18':log.get('os')=='iOS 18','build_4_12_0':log.get('app_version')=='4.12.0','tracking_url_missing':log.get('service')=='mobile' and not log.get('tracking_url'),
                'search_slow':(log.get('p95_ms') or 0)>=10000,'replica_lag':log.get('replica_lag')==1,'cache_disabled':log.get('cache_enabled')==0,
                'idp_cert_rotated':log.get('idp_cert_rotated')==1,'metadata_stale':log.get('metadata_stale')==1}
        conditions.update(k for k,v in checks.items() if v)
        if checks['idp_cert_rotated'] and checks['metadata_stale']:conditions.add('manual_review_required')
        required=set(PLAYBOOKS[case.issue]['conditions'])
        # Conflicting critical facts make an old playbook inapplicable even if its required subset is present.
        conflict=(case.issue=='existing_order' and bool(conditions & {'duplicate_charge','authorization_unverified','refund_initiated','fulfillment_review_pending','in_transit'})) or (case.issue in {'payment_order_mismatch','webhook_order_sync','paid_order_unshipped'} and bool(conditions & {'duplicate_charge','authorization_unverified'}))
        conflict=conflict or any(x['amount']!=record['amount'] for x in captured) or len(captured)>2
        valid=required<=conditions and not conflict
        finance=[f"Checkout {cid}: INR {record['amount']:,}",* [f"{x['payment_id']}: {x['status']} · INR {x['amount']:,} · authorization {x['authorization']} · refund eligibility {x['refund_eligibility']}" for x in p],* [f"{x['refund_id']}: {x['status']} / settlement {x['settlement']}" for x in refunds]]
        if not p:finance.append('No payment record')
        technical=[f"Order {record['order_id'] or 'not created'} · {record['order_status'] or 'NO_ORDER'}",f"Reconciliation: {record['reconciliation']}",* [f"{x['webhook_id']}: {x['event_type']} / {x['status']}" for x in hooks]]
        for key,value in log.items():
            if key not in {'checkout_id'} and value is not None:technical.append(f"{key}: {value}")
        logistics=[f"{x['shipment_id']}: {x['status']} · ETA {x['estimated_date']} · {x['reason']}" for x in shipments]
        if not shipments:logistics.append('No shipment record')
        logistics.extend(f"{x['event_at']}: {x['status']}" for x in tracking)
        logistics.extend(f"{x['name']} × {x['quantity']} · INR {x['unit_price']:,} each · stock {x['available']}" for x in lines)
        by_agent={'finance':{'tables':['checkouts','payments','refunds'],'facts':finance},'technical':{'tables':['orders','technical_logs','webhook_events'],'facts':technical},'logistics':{'tables':['shipments','shipment_events','checkout_items','products','inventory'],'facts':logistics}}
        # Keep condition list identical to the approved policy only after independent SQL validation.
        return {'record':record,'valid':valid,'missing':sorted(required-conditions),'conflict':conflict,'by_agent':by_agent,'conditions':tuple(case.conditions) if valid else tuple(sorted(conditions))}
    def grounded_case(self,ref,template):
        result=self.evidence(ref,template)
        if not result: return None,None
        relevant=list(dict.fromkeys([template.agent,template.handoff,*template.collaborators]))
        relevant=[a for a in relevant if a]
        facts=tuple(f for a in relevant for f in result['by_agent'][a]['facts'])
        return replace(template,id=ref,evidence=facts,conditions=result['conditions']),result
