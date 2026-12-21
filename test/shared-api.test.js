const {test}=require("node:test");
const assert=require("node:assert/strict");
const {createAdapter}=require("../shared-api");
test("opaque IDs and bearer token",async()=>{let seen;const a=createAdapter({base:"https://example.test",token:"secret",fetcher:async(url,opts)=>{seen={url,opts};return new Response('{"id":"BB/1001"}');}});assert.equal((await a.order("BB/1001")).id,"BB/1001");assert.match(seen.url,/BB%2F1001$/);assert.equal(seen.opts.headers.authorization,"Bearer secret");assert.equal(seen.opts.redirect,"error");});
test("unavailable upstream fails closed",async()=>{const a=createAdapter({base:"https://example.test",token:"secret",fetcher:async()=>{throw Error("private");}});await assert.rejects(a.health(),{status:503});});
test("conflicts preserved",async()=>{const a=createAdapter({base:"https://example.test",token:"secret",fetcher:async()=>new Response("",{status:409})});await assert.rejects(a.action("BB-1","pack","NEW","key"),{status:409});});
test("missing configuration rejected",()=>assert.throws(()=>createAdapter({}),{status:503}));
test("action forwards idempotency",async()=>{let body;const a=createAdapter({base:"https://example.test",token:"secret",fetcher:async(_,opts)=>{body=JSON.parse(opts.body);return new Response("{}");}});await a.action("BB-1","pack","NEW","key");assert.deepEqual(body,{action:"pack",expected_status:"NEW",idempotency_key:"key"});});
