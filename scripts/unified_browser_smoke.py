"""Exercise unified shopping and fulfillment UI against a disposable LOCAL app only."""
from playwright.sync_api import sync_playwright, expect
import os
from urllib.parse import urlparse

base=os.getenv("APP_URL","http://127.0.0.1:3000")
assert urlparse(base).hostname in ("localhost","127.0.0.1"),"Local-only test"
with sync_playwright() as p:
    opts={"headless":True,"args":["--no-sandbox"]}
    if os.getenv("CHROMIUM_PATH"):opts["executable_path"]=os.environ["CHROMIUM_PATH"]
    browser=p.chromium.launch(**opts)
    page=browser.new_page(viewport={"width":1280,"height":900})
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(base)
    expect(page.locator("#product-list .product-card").first).to_be_visible()
    page.get_by_role("button",name="Need help?").click()
    page.get_by_role("button",name="Find a product").click()
    page.get_by_label("Product type").select_option("tech")
    page.get_by_label("Maximum budget in rupees").fill("5000")
    page.get_by_role("button",name="Compare products").click()
    expect(page.locator(".advisor-card").first).to_be_visible()
    assert 1<=page.locator(".advisor-card").count()<=3
    page.get_by_label("Maximum budget in rupees").fill("1")
    page.get_by_role("button",name="Compare products").click()
    expect(page.locator(".advisor-results")).to_contain_text("No in-stock")
    page.get_by_role("button",name="Back to order support").click()
    expect(page.get_by_role("button",name="Where is my order?")).to_be_visible()
    # Create a normal order from this isolated browser account using the canonical APIs.
    order=page.evaluate("""async()=>{
      const post=async (url,body)=>{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw Error(await r.text());return r.json()};
      await post('/api/customer/enter',{username:'unified_smoke_customer'});
      return await post('/api/customer/checkout',{items:[{product_id:'P-001',quantity:1}],outcome:'normal',city:'Jaipur'});
    }""")
    page.goto(base+"/employee")
    page.get_by_role("link",name="Logistics workspace").click()
    expect(page.locator("#log-content")).to_be_visible()
    page.locator("#log-search").fill(order["order_id"])
    page.get_by_role("button",name="Search",exact=True).click()
    expect(page.locator("#log-order-rows")).to_contain_text(order["order_id"])
    row=page.locator("#log-order-rows tr").filter(has_text=order["order_id"])
    row.get_by_role("button",name="Dispatch demo").click()
    expect(page.locator("#log-track-summary")).to_contain_text("IN TRANSIT")
    expect(page.locator("#log-map")).to_contain_text("Jodhpur")
    page.get_by_role("button",name="Orders & Dispatch").click()
    row.get_by_role("button",name="Mark delivered").click()
    expect(page.locator("#log-track-summary")).to_contain_text("DELIVERED")
    expect(page.locator("#log-events")).to_contain_text("Delivered · Demo completed")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors,errors
    browser.close()
    print("PASS: shopping comparison, no-match handling, support navigation, dispatch, tracking, delivery, mobile overflow, no page errors")
