const crypto = require("node:crypto");
function failure(status, message) { return Object.assign(new Error(message), {status}); }
function createAdapter({base, token, fetcher=fetch}) {
  if (!base || !token) throw failure(503,"Shared backend configuration missing");
  const url = new URL(base);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && ["localhost","127.0.0.1"].includes(url.hostname))) throw failure(503,"HTTPS backend required");
  async function request(path, body) {
    let r;
    try { r = await fetcher(base.replace(/\/$/,"") + "/api/internal/logistics" + path, {method:body ? "POST":"GET", headers:{authorization:"Bearer "+token,"content-type":"application/json"},body:body?JSON.stringify(body):undefined,redirect:"error",signal:AbortSignal.timeout(8000)}); }
    catch { throw failure(503,"Shared backend unavailable"); }
    if (!r.ok) throw failure([400,404,409,422].includes(r.status)?r.status:503,"Shared backend rejected request");
    try { return await r.json(); } catch { throw failure(503,"Invalid backend response"); }
  }
  const orderPath=id=>"/orders/"+encodeURIComponent(id);
  return {health:()=>request("/health"),list:()=>request("/orders"),order:id=>request(orderPath(id)),events:id=>request(orderPath(id)+"/events"),action:(id,action,expected_status,idempotency_key)=>request(orderPath(id)+"/actions",{action,expected_status,idempotency_key})};
}
function registerShared(app, env=process.env) {
  let adapter;
  try { adapter=createAdapter({base:env.BUYBUDDY_API_URL,token:env.BUYBUDDY_API_TOKEN}); } catch {}
  app.get("/api/health",async (_req,res)=>{try { if(!adapter || !(await adapter.health()).ok) throw Error(); res.json({ok:true,mode:"shared"}); } catch {res.status(503).json({ok:false,mode:"shared"});} });
  app.use("/api",(req,res,next)=>{
    const expected=Buffer.from(env.LOGISTICS_ACCESS_TOKEN||"");
    const supplied=Buffer.from((req.get("authorization")||"").replace(/^Bearer /,""));
    if(!expected.length || expected.length!==supplied.length || !crypto.timingSafeEqual(expected,supplied)) return res.status(401).json({error:"Unauthorized"});
    if(!adapter) return res.status(503).json({error:"Shared backend not configured"});
    next();
  });
  const route=fn=>async(req,res)=>{try {res.json(await fn(req));} catch(e){res.status(e.status||503).json({error:e.status?e.message:"Shared backend unavailable"});}};
  app.get("/api/orders",route(()=>adapter.list()));
  app.get("/api/orders/:id",route(req=>adapter.order(req.params.id)));
  app.get("/api/orders/:id/events",route(req=>adapter.events(req.params.id)));
  app.post("/api/orders/:id/:action",route(req=>{
    if(!["pack","ship","deliver","delay-alert"].includes(req.params.action)) throw failure(409,"Action requires separate approval or is unsupported");
    const key=req.get("idempotency-key"), status=req.body?.expected_status;
    if(!key || key.length>128 || typeof status!=="string" || !status) throw failure(400,"Idempotency-Key and expected_status required");
    return adapter.action(req.params.id,req.params.action,status,key);
  }));
  app.use("/api",(_req,res)=>res.status(404).json({error:"Unsupported shared-mode endpoint"}));
}
module.exports={createAdapter,registerShared};
