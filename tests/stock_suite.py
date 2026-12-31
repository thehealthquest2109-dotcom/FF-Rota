"""The stock page and the 7-day page, from the app through the real haccp.gs to a pretend sheet. Needs both servers running (see README)."""
import asyncio, datetime as dt, hmac, json, os, re, urllib.request as U
from playwright.async_api import async_playwright
T=json.load(open("test_codes.json")); KEYS=T["keys"]; ROTA=T["rota"]; PEOPLE={p["id"]:p for p in ROTA["people"]}
APP,SRV=os.environ.get("APP","http://localhost:8765/"),os.environ.get("SRV","http://localhost:8766")
fails=[]; n=0
def ok(c,m):
    global n
    n+=1
    if not c: fails.append(m); print("FAIL:",m)
def srv(p,b=""): return U.urlopen(U.Request(SRV+p,data=(b if isinstance(b,str) else json.dumps(b)).encode())).read().decode()
def grid(name,book="STOCKTEST"): return next(t for t in json.loads(srv("/dump"))[book]["tabs"] if t["name"]==name)
def line(p,book="STOCKTEST"): return next(r for r in grid("Stock",book)["rows"] if r and r[0]==p)
def clock(iso): srv("/now",str(int(dt.datetime.fromisoformat(iso+"+00:00").timestamp()*1000)))
def direct(i="tom",name="Tom",mode="stock-test",**k): return json.loads(srv("/",{"id":i,"name":name,"mode":mode,"pass":hmac.new(b"test-secret",f"{i}|{name}|{mode}".encode(),"sha256").hexdigest(),"at":"2026-12-28T09:00:00Z","uid":json.dumps(k),**k}))
SPEECH="""window.SpeechRecognition=window.webkitSpeechRecognition=function(){const r=this;window.mic=r;r.start=()=>{};r.stop=()=>setTimeout(()=>r.onend&&r.onend(),0);
 window.hear=(t,f=true)=>r.onresult({resultIndex:0,results:[Object.assign([{transcript:t}],{isFinal:f})]})}"""
async def page(b,iso,me,rota="stock_test.json",w=390,net=None,extra=""):
    clock(iso); c=await b.new_context(viewport={"width":w,"height":844},timezone_id="Europe/London",service_workers="block",reduced_motion="reduce"); net=net if net is not None else {}
    async def google(r):
        if net.get("off"): return await r.abort()
        body=r.request.post_data; net.setdefault("ops",[]).append(json.loads(body)["op"]); res=srv("/",body)
        if net.get("lose"): net["lose"]=0; return await r.abort()
        await r.fulfill(body=res,headers={"Access-Control-Allow-Origin":"*"})
    await c.route("https://script.google.com/**",google); await c.route(re.compile(r"/rota\.json"),lambda r:r.fulfill(path=rota))
    p=await c.new_page(); p.set_default_timeout(6000); p.errs=[]; p.on("pageerror",lambda e:p.errs.append(str(e))); p.on("dialog",lambda d:d.accept())
    await p.clock.install(time=dt.datetime.fromisoformat(iso)); await c.add_init_script(f"if(!localStorage.ff_key)localStorage.ff_key='{KEYS[me]}';{extra}")
    await p.goto(APP); await p.wait_for_selector("#sw"); await p.wait_for_function("()=>!stBusy&&!hcBusy"); return c,p,net
idle=lambda p:p.wait_for_function("()=>!stBusy")
wide="()=>document.documentElement.scrollWidth<=innerWidth"
small="""()=>[...document.querySelectorAll('#app button')].filter(b=>!b.matches('.pn,.rf')&&b.getBoundingClientRect().height<44).map(b=>b.textContent)"""
async def tab(p,t): await p.click(f'[data-st="{t}"]')
async def say(p,t): await p.fill("#stsay",t); await p.click("#stadd")
async def save(p): await p.click("#stsv"); await p.wait_for_function("()=>!stBusy&&!stOut().length")
async def stock(b):
    for who in T["codes"]:   # three people, and nobody else, not even in the page's memory
        srv("/reset"); c,p,net=await page(b,"2026-12-28T09:00:00",who); on=who in("peter","tom","aaron")
        ok((await p.locator("#stc").count()==1)==on and (await p.evaluate("()=>!!STL"))==on,f"stock shown {who}"); ok(on or "stock" not in net.get("ops",[]),f"no call {who}")
        if not on: await p.evaluate("()=>subOpen('stock')"); ok(await p.locator("#stsv,.st3").count()==0 and await p.locator("#sw").count()==1,f"{who} cannot open it")
        ok(not p.errs,f"errors {who} {p.errs}"); await c.close()
    c,p,_=await page(b,"2026-12-28T09:00:00","tom","checks_test.json"); ok(await p.locator("#stc").count()==0,"no stock until switched on"); await c.close()
    for w in (320,390,430):
        srv("/reset"); c,p,net=await page(b,"2026-12-28T09:00:00","tom",w=w); ok("8 products to order" in await p.inner_text("#stc"),f"card {await p.inner_text('#stc')}"); ok(await p.evaluate(wide),f"home fits {w}")
        await p.click("#stgo"); await idle(p); x=await p.inner_text("#app"); ok("Test." in x and "To order (8)" in x and "Tesco" in x and "No supplier set" in x and "Have 23, minimum 35" in x and "1 pack of 24" in x and "4 pack" not in x.replace("4 × pack","") ,f"order list {x}")
        ok("Coca Cola Zero" not in x and "Whole Milk" not in x,"well stocked left out"); await p.click("#stal"); ok(await p.locator("div.od2").count()==11 and "Front 33, storage 30" in await p.inner_text("#app"),"all stock")
        ok(await p.evaluate(wide) and not await p.evaluate(small),f"order page fits {w} {await p.evaluate(small)}"); await p.screenshot(path=f"st_order{w}.png",full_page=True)
        await p.click('[data-tick="7up"]'); ok(await p.locator(".od2.on").count()==1,"tick"); await p.reload(); await p.wait_for_selector("#stgo"); await p.click("#stgo"); ok(await p.locator(".od2.on").count()==1,"tick kept"); await p.click("#stut"); ok(await p.locator(".od2.on").count()==0,"ticks cleared")
        await tab(p,"count"); await say(p,"Pepsi Max 14, diet coke 20 storage 7 up 30 banana 4"); await p.wait_for_selector(".sw2"); ok(await p.locator(".sw2").count()==4 and await p.locator(".sw2.q").count()>=1,f"four heard {await p.inner_text('#app')}")
        await p.click('[data-put="Whole Milk"]'); ok(await p.evaluate(wide) and not await p.evaluate(small),f"count page fits {w} {await p.evaluate(small)}"); await p.screenshot(path=f"st_count{w}.png",full_page=True)
        await tab(p,"stockin"); ok(await p.evaluate(wide) and not await p.evaluate(small),f"restock fits {w}"); await p.screenshot(path=f"st_in{w}.png"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    # the full count each Thursday: up until everything is counted, gone after Sunday; tapping goes straight to counting
    for day,want in (("2026-12-30",None),("2026-12-31","Today. 11 products"),("2027-01-03","Late, due Thursday. 11 products"),("2027-01-04",None)):
        srv("/reset"); c,p,net=await page(b,day+"T05:20:00","peter"); x=await p.inner_text("#stc"); ok(("Count all the stock" in x)==bool(want) and (want or "") in x.replace("\n"," "),f"Thursday count {day} {x}")
        if day=="2026-12-31":
            await p.screenshot(path="st_thu.png",full_page=True); ok(await p.evaluate(wide) and await p.evaluate("()=>[...document.querySelectorAll('#stc button')].every(b=>b.getBoundingClientRect().height>=44)"),"fits")
            ok("Restock the drinks fridge" in x and x.index("Restock the drinks") < x.index("Count all"),f"fridge first {x}"); await p.click("#stop"); ok(await p.locator("#stal").count()==1,"stock list still open to them"); await p.click("#sbk")
            await p.click("#stgo"); ok(await p.locator('#hcf[data-t=fill]').count()==1,"goes to the fridge first"); await p.click("[data-yn=I26][data-v=Y]"); await p.click("#hcf .go[type=submit]"); await p.click("#hcback"); await p.wait_for_selector("#stc"); x=await p.inner_text("#stc"); ok("drinks fridge" not in x and "Count the stock" in x,f"then the count {x}")
            await p.click("#stgo"); ok(await p.locator("#stsv").count()==1,"opens on counting")
            await say(p,"Pepsi Max 4"); await save(p); await p.click("#sbk"); await p.wait_for_selector("#stc"); ok("10 of 11 left" in await p.inner_text("#stc"),f"partly done {await p.inner_text('#stc')}")
            await p.evaluate("()=>{const o=JSON.parse(localStorage.ff_st_day);o.items.forEach(x=>x.at=Date.now());localStorage.ff_st_day=JSON.stringify(o);render()}"); x=await p.inner_text("#stc"); ok("count is done" in x and "Open stock" in x,f"all done {x}")
        ok(not p.errs,f"errors {p.errs}"); await c.close()
    c,p,_=await page(b,"2026-12-31T05:20:00","peter"); await p.goto(APP+"?n=1#stock"); await p.wait_for_selector("#hcf[data-t=fill]"); ok(await p.evaluate("()=>location.hash")=="" and not p.errs,"the message opens the fridge job first"); await c.close(); c,p,_=await page(b,"2026-12-31T05:20:00","tom"); await p.goto(APP+"?n=1#stock"); await p.wait_for_selector("#stsv"); ok("Count all" in await p.evaluate("()=>stCard()"),"straight to the count without checks"); await c.close()
    c,p,_=await page(b,"2026-12-31T05:20:00","dylan"); await p.goto(APP+"?n=1#stock"); await p.wait_for_selector("#sw"); ok(await p.locator("#stsv,#stc").count()==0,"not for anyone else"); await c.close()
    # a count: right cells, formulas left alone, weekly line, storage untouched when only the front was counted
    srv("/reset"); before=grid("Stock")["rows"]; c,p,net=await page(b,"2026-12-28T09:00:00","tom"); await p.click("#stgo"); await tab(p,"count"); await say(p,"Pepsi Max 40"); await p.click('.sw2 [data-a="up"]'); await p.click('[data-loc="g"]'); await say(p,"7up 30")
    ok(await p.inner_text("#stsv")=="Save 2 products","save button"); await save(p); r=line("Pepsi Max"); ok(r[5]==41 and r[6]==5 and r[13].startswith("2026-12-28T09:00"),f"front only {r}"); r=line("7up"); ok(r[5]==12 and r[6]==30,f"storage only {r}")
    ok([x for x in grid("Stock")["rows"] if x and x[0] not in("Pepsi Max","7up")]==[x for x in before if x and x[0] not in("Pepsi Max","7up")],"nothing else touched")
    wk=grid("Weekly counts")["rows"][1:]; ok(sorted(map(tuple,wk))==[("2027-01-03T00:00:00.000Z","7up",42,"Tom, staff app"),("2027-01-03T00:00:00.000Z","Pepsi Max",46,"Tom, staff app")],f"weekly {wk}")
    x=await p.inner_text("#app"); ok("Count saved: 2 products." in x and "9 of 11" in x.lower() and "not saved yet" not in x.lower(),f"after saving {x[:300]}"); await tab(p,"order"); ok("To order (7)" in await p.inner_text("#app") and "7up" not in await p.inner_text("#app"),"order list follows")
    await tab(p,"count"); await p.click('[data-loc="f"]'); await say(p,"Pepsi Max 1. Pepsi Max 2,"); ok(await p.locator(".sw2").count()==1,"said twice, later one wins"); await save(p); wk=grid("Weekly counts")["rows"]; ok(line("Pepsi Max")[5]==2 and len(wk)==3 and any(r[1]=="Pepsi Max" and r[2]==7 for r in wk),"same week updates its line")
    ok(line("Pepsi Max","STOCK")[5]==10 and len(grid("Weekly counts","STOCK")["rows"])==1,"real sheet untouched by a test phone")
    # a Sunday belongs to that Sunday; zero and halves are real counts
    await c.close(); srv("/reset"); c,p,net=await page(b,"2026-12-27T09:00:00","peter"); await p.click("#stop"); await tab(p,"count"); await p.click('[data-put="Whole Milk"]'); await p.keyboard.type("0"); await p.click('[data-put="Monin Sugar Free Vanilla Syrup"]'); await p.keyboard.type("0,5"); ok(await p.inner_text("#stsv")=="Save 2 products","typed numbers"); await save(p)
    ok(line("Whole Milk")[5]==0 and line("Monin Sugar Free Vanilla Syrup")[5]==.5 and all(r[0].startswith("2026-12-27") for r in grid("Weekly counts")["rows"][1:]),"zero, half, Sunday"); await c.close()
    # restock: log only
    srv("/reset"); c,p,net=await page(b,"2026-12-28T09:00:00","aaron"); await p.click("#stgo"); await tab(p,"stockin"); await say(p,"7up 24 pepsi max 48"); await save(p); lg=grid("Restock log")["rows"][1:]
    ok(lg==[["2026-12-28T00:00:00.000Z","7up",24,"Costco","Aaron, staff app"],["2026-12-28T00:00:00.000Z","Pepsi Max",48,"Costco","Aaron, staff app"]] and line("7up")[5]==12,f"restock {lg}"); await p.click('[data-put="7up"]'); await p.keyboard.type("0"); ok(await p.locator("#stsv").is_disabled(),"nothing bought, nothing saved"); ok(not p.errs,f"errors {p.errs}")
    # answer lost on the way back: sent again, logged once. No signal: kept, then sent
    await p.click("#stclr"); await say(p,"diet coke 30"); net["lose"]=1; await p.click("#stsv"); await p.wait_for_function("()=>stStale"); ok("will send by itself" in await p.inner_text("#app"),"waiting notice"); clock("2026-12-29T18:00:00"); await p.evaluate("()=>stSync()"); await idle(p); ok(len(grid("Restock log")["rows"])==4 and await p.evaluate("()=>stOut().length")==0,"logged once")
    net["off"]=1; await tab(p,"count"); await say(p,"diet coke 60"); await p.click("#stsv"); await idle(p); await tab(p,"order"); ok("Diet Coke" not in await p.inner_text("#app"),"unsent count already off the order list"); L=await p.evaluate("()=>stItems().map(x=>[x.n,x.t,x.o,x.ou])")
    await p.reload(); await p.wait_for_selector("#stgo"); await idle(p); ok("waiting for signal" in await p.inner_text("#stc") and line("Diet Coke")[5]==12,"kept after a restart"); net["off"]=0; await p.evaluate("()=>stSync()"); await idle(p); ok(await p.evaluate("()=>stItems().map(x=>[x.n,x.t,x.o,x.ou])")==L,"phone and sheet work out the same order"); ok(line("Diet Coke")[5]==60 and "waiting" not in await p.inner_text("#stc"),"sent when back"); await c.close()
    # drafts survive a restart, typing is never wiped, sign out clears
    c,p,net=await page(b,"2026-12-28T09:00:00","peter"); await p.click("#stgo"); await tab(p,"count"); await say(p,"7up 9"); await p.reload(); await p.click("#stgo"); await tab(p,"count"); ok(await p.input_value("[data-q]")=="9","draft kept"); await p.fill("#stsay","half a"); await p.evaluate("()=>{refresh();render(true)}"); ok(await p.input_value("#stsay")=="half a","typing kept")
    await say(p,"nothing useful"); ok("No product and number" in await p.inner_text("#app") and await p.input_value("#stsay")=="nothing useful","not understood"); await p.click('.sw2 [data-a="rm"]'); ok(await p.locator(".sw2").count()==0,"removed")
    await p.click("#sbk"); await p.wait_for_selector("#sw"); await p.click("#sw"); ok(await p.evaluate("()=>Object.keys(localStorage).filter(k=>k.startsWith('ff_st')).length")==0 and await p.evaluate("()=>STL===null"),"signed out clean"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    # speaking, across pauses, with the place switched by voice, and stopping when leaving
    c,p,net=await page(b,"2026-12-28T09:00:00","tom",extra=SPEECH); srv("/reset"); await p.click("#stgo"); await tab(p,"count"); await p.click("#stmic"); ok(await p.locator(".mic.live2").count()==1,"listening"); await p.evaluate("hear('pepsi',false)"); ok(await p.input_value("#stsay")=="pepsi","words shown live")
    await p.evaluate("hear('pepsi max')"); await p.evaluate("hear('twenty five storage seven up 3')"); r=await p.evaluate("stR.count.map(r=>[r.p,r.q,r.l])"); ok(r==[["Pepsi Max",25,"f"],["7up",3,"g"]],f"heard {r}"); await p.evaluate("mic.onend()"); await p.clock.run_for(400); ok(await p.evaluate("stOn"),"keeps listening after a quiet moment")
    await p.click("#sbk"); await p.wait_for_selector("#sw"); ok(not await p.evaluate("stOn"),"stops when leaving"); await c.close()
    c,p,net=await page(b,"2026-12-28T09:00:00","tom",extra="delete window.webkitSpeechRecognition;delete window.SpeechRecognition;"); await p.click("#stgo"); await tab(p,"count"); await p.click("#stmic"); ok("microphone on your keyboard" in await p.inner_text("#app"),"no speech here"); await c.close()
    # live goes to the real sheet, with no test notice
    srv("/reset"); c,p,net=await page(b,"2026-12-28T09:00:00","peter","stock_live.json"); await p.click("#stgo"); await idle(p); ok("Test." not in await p.inner_text("#app"),"no test notice"); await tab(p,"count"); await say(p,"7up 40"); await save(p); ok(line("7up","STOCK")[5]==40 and line("7up")[5]==12,"live goes to the real sheet"); await c.close()
    # what the script refuses
    srv("/reset"); clock("2026-12-28T09:00:00")
    for label,r in (("wrong pass",json.loads(srv("/",{"op":"stock","id":"tom","name":"Tom","mode":"stock-test","pass":"x"}))),("checks pass",direct(mode="test",op="stock")),("test pass on live",json.loads(srv("/",{"op":"stock","id":"tom","name":"Tom","mode":"stock-live","pass":hmac.new(b"test-secret",b"tom|Tom|stock-test","sha256").hexdigest()}))),("stock pass on checks",direct(op="get",day="2026-12-28")),
      ("stock pass for reminders",direct(op="sub",ep="https://fcm.googleapis.com/x")),("minus",direct(op="stockcount",items=[{"p":"7up","f":-1}])),("words",direct(op="stockcount",items=[{"p":"7up","f":"=1"}])),("no number",direct(op="stockcount",items=[{"p":"7up"}])),("blank name",direct(op="stockcount",items=[{"p":"","f":1}])),("nothing",direct(op="stockin",items=[])),("bought none",direct(op="stockin",items=[{"p":"7up","q":0}])),("unknown job",direct(op="stockwipe",items=[{"p":"7up","q":1}]))):
        ok(not r["ok"] and r.get("stop"),f"refused: {label} {r}")
    r=direct(op="stockcount",items=[{"p":"Gone","f":1},{"p":"7up","f":2}]); ok(r["ok"] and r["missing"]==["Gone"] and r["saved"]==1 and line("7up")[5]==2,"unknown product reported, the rest saved")
    ok(direct(op="stock",name="Tom")["ok"],"reads"); srv("/move"); r=direct(op="stockcount",items=[{"p":"7up","f":9}]); ok(not r["ok"] and "rearranged" in r["error"],"changed layout refused")
def want(i,iso):   # worked out separately from the app
    f=lambda t:(lambda h,m:f"{h%12 or 12}{':%02d'%m if m else ''}{'pm' if h>=12 else 'am'}")(*map(int,t.split(":"))); name=PEOPLE[i]["n"] if i in PEOPLE else i[5:]; out=[]
    for x in range(7):
        k=(dt.date.fromisoformat(iso)+dt.timedelta(x)).isoformat(); L=[(s["a"],("Lock up "+f(s["a"])) if s["t"]=="k" else f(s["a"])+" – "+f(s["b"])) for s in ROTA["shifts"].get(k,[]) if s["id"]==i]+[(c["a"],f(c["a"])+" – "+f(c["b"])) for c in ROTA["classes"].get(k,[]) if c["by"].lower()==name.lower()]
        out.append([t for _,t in sorted(L,key=lambda z:z[0])] or ["Not published yet" if k>"2027-01-31" else "Gym closed" if k=="2026-12-25" else "Off"])
    return out
async def week(b):
    for me in ("peter","aaron"):
        for iso in ("2026-12-22","2027-01-28"):
            c,p,_=await page(b,iso+"T10:00:00",me)
            for i in [*PEOPLE,"name:Teacher"]:
                await p.evaluate(f"()=>{{whoId='{i}';subOpen('who')}}"); got=await p.evaluate("()=>[...document.querySelectorAll('.dy')].map(d=>[...d.querySelectorAll('li')].map(l=>l.firstChild.textContent))"); ok(got==want(i,iso),f"{me} sees {i} {iso} {got} {want(i,iso)}")
                name=PEOPLE[i]["n"] if i in PEOPLE else "Teacher"; ok(await p.inner_text("h1")==name+".",f"title {i}"); ok(await p.evaluate(wide),f"fits {i}"); ok(not re.search("£|pay",await p.inner_text("#app"),re.I),"no pay"); await p.evaluate("()=>subBack()"); await p.wait_for_selector("#sw")
            ok(not p.errs,f"errors {p.errs}"); await c.close()
    for w in (320,390):   # every place a name shows opens that person, and back returns to the same spot
        c,p,_=await page(b,"2026-12-28T10:00:00","peter",w=w); await p.click('[data-k="2026-12-30"]'); k=await p.locator("[data-who]").count(); ok(k>25,f"names to tap {k}")
        for i in range(k):
            q=p.locator("[data-who]").nth(i); who=await q.get_attribute("data-who"); await q.scroll_into_view_if_needed(); y=await p.evaluate("scrollY"); await q.click(); ok(await p.inner_text("h1")==(PEOPLE[who]["n"] if who in PEOPLE else who[5:])+"." and await p.evaluate("scrollY")==0,f"tap {who}"); await p.go_back(); await p.wait_for_selector("#sw"); ok(abs(await p.evaluate("scrollY")-y)<3,f"back to the same place {who} {y} {await p.evaluate('scrollY')}")
        ok(await p.evaluate(wide),f"home fits {w}"); await p.click('[data-who="tom"]'); await p.screenshot(path=f"who{w}.png",full_page=True); ok(await p.locator(".pwa .wa").count()==1,"WhatsApp there too"); await p.go_back(); await p.screenshot(path=f"home{w}.png",full_page=True); ok(not p.errs,f"errors {p.errs}"); await c.close()
    for who in T["codes"]:
        if PEOPLE[who].get("mgr"): continue
        c,p,_=await page(b,"2026-12-28T10:00:00",who); ok(await p.locator("[data-who]").count()==0,f"plain names for {who}"); await p.evaluate("()=>{whoId='peter';subOpen('who')}"); ok(await p.locator(".dy").count()==0,f"{who} cannot open it"); await c.close()
async def main():
  async with async_playwright() as pw:
    b=await pw.chromium.launch(executable_path=os.environ.get("CHROME","/usr/bin/google-chrome"),args=["--no-sandbox"]); await stock(b); await week(b); await b.close()
  print(f"Stock and week: {n-len(fails)} passed, {len(fails)} failed"); raise SystemExit(bool(fails))
asyncio.run(main())
