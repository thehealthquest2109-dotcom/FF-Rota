"""The HACCP checks, from the app through the real haccp.gs to a pretend sheet. Needs both servers running (see README)."""
import asyncio, datetime as dt, json, os, re, urllib.request as U
from playwright.async_api import async_playwright
T=json.load(open("test_codes.json")); KEYS=T["keys"]; PASS=json.load(open("pass.json"))["good"]
APP,SRV="http://localhost:8765/","http://localhost:8766"
fails=[]; n=0
def ok(c,m):
    global n
    n+=1
    if not c: fails.append(m); print("FAIL:",m)
def srv(p,b=""): return U.urlopen(U.Request(SRV+p,data=(b if isinstance(b,str) else json.dumps(b)).encode())).read().decode()
def tab(name,book="TEST"):
    t=[t for t in json.loads(srv("/dump"))[book]["tabs"] if t["name"]==name]; return t[0] if t else None
def direct(**k): return json.loads(srv("/",{"id":"tom","name":"Tom","mode":"test","pass":PASS,"op":"get",**k}))
def clock(iso): srv("/now",str(int(dt.datetime.fromisoformat(iso+"+00:00").timestamp()*1000)))
async def page(b,iso,me,rota=None,w=390,net=None):
    clock(iso)
    c=await b.new_context(viewport={"width":w,"height":844},timezone_id="Europe/London",service_workers="block",reduced_motion="reduce"); net=net if net is not None else {}
    async def google(r):
        if net.get("off"): return await r.abort()
        body=r.request.post_data; res=srv("/",body); net.setdefault("sent",[]).append(json.loads(body))
        if net.get("old")==2: res=json.dumps({**json.loads(res),"fr":1})   # the script from before the heating check
        elif net.get("old"): res=json.dumps({k:v for k,v in json.loads(res).items() if k!="fr"})   # the script from before the fridge restock
        if net.get("lose"): net["lose"]=0; return await r.abort()   # saved, but the answer never got back
        await r.fulfill(body=res,headers={"Access-Control-Allow-Origin":"*"})
    await c.route("https://script.google.com/**",google)
    if rota: await c.route(re.compile(r"/rota\.json"),lambda r:r.fulfill(path=rota))
    p=await c.new_page(); p.errs=[]; p.on("pageerror",lambda e:p.errs.append(str(e))); p.on("dialog",lambda d:d.accept())
    await p.clock.install(time=dt.datetime.fromisoformat(iso))
    await c.add_init_script(f"if(!localStorage.ff_key)localStorage.ff_key='{KEYS[me]}'")
    await p.goto(APP); await p.wait_for_selector("#sw"); return c,p,net
async def open_(p,t): await p.click(f'.hb[data-t="{t}"]')
async def settle(p): await p.wait_for_function("()=>!hcBusy"); 
async def send(p): await p.click('#hcf .go[type=submit]'); await settle(p)
wide="()=>document.documentElement.scrollWidth<=innerWidth"
FOH=[["Week commencing 14/12/2026"],["Name","Mon 14th","Tue 15th","Wed 16th","Thu 17th","Fri 18th","Sat 19th","Sun 20th","Total Hrs"],["Tom H"]+["5:00-23:00"]*7+["0"],["Total"],[],
 ["Week commencing 21/12/2026"],["Name","Mon 21st","Tue 22nd","Wed 23rd","Thu 24th","Fri 25th","Sat 26th","Sun 27th","Total Hrs"],
 ["Tom Hxxxxx","9:00-14:00 ","5:15-9:00","X","10:00-14:00","","8:30-9:30 Run Club","X","1"],["Dylan H","14:00-19:30","","","","","","","1"],["Tommy S (DM)","Classes 7-10 and 12-1","","","","","","","0"],
 ["Peter H (DM)","5:15-9:00 19:00-22:00","9:00-22:00 Close","Close","7:15-10:00","","Open 7:45-8:00 12:00-14:00","N.A.",""],["Total amount","","","","","","","",""],["Tom H"]+["5:00-23:00"]*7]
SUBS={"tom":"https://web.push.apple.com/tom-phone","peter":"https://fcm.googleapis.com/fcm/send/peter-phone"}
def person(i,**k):
    import hmac; name={"tom":"Tom","peter":"Peter"}[i]; mode=k.pop("mode","live")
    return json.loads(srv("/",{"id":i,"name":name,"mode":mode,"pass":hmac.new(b"test-secret",f"{i}|{name}|{mode}".encode(),"sha256").hexdigest(),**k}))
def tick(iso): clock(iso); r=json.loads(srv("/remind")); return [("tom" if "tom" in x["url"] else "peter",x["title"],x["body"]) for x in r["sent"]],r["opened"]
async def reminders(b):
    D="FF HACCP - December 2026"; W=[(r+[""]*9)[:9] for r in FOH]
    srv("/reset"); srv("/month",D); srv("/foh",[{"name":"November 26","rows":W},{"name":"December 26","rows":W}])
    # the script's checks and shifts are the same as the app's
    c,p,_=await page(b,"2026-12-21T09:00:00","peter","checks_live.json")
    for d in [f"2026-12-{x}" for x in range(21,32)]+["2027-01-01","2027-01-02","2027-01-04","2027-01-08","2027-01-09","2027-03-26","2027-03-31","2027-04-01","2027-09-30","2027-10-01"]:
        app=await p.evaluate(f"()=>hcTasks('{d}').map(t=>({{id:t.id,n:t.n,at:t.at,when:t.when||''}}))"); key=lambda t:t["id"]
        ok(sorted(app,key=key)==sorted(json.loads(srv("/tasks",d)),key=key),f"app and script agree on {d}")
    done=await p.evaluate("()=>{const C={};for(const c of 'BCDEFIJK')for(let r=7;r<43;r++)C[c+r]='Y';return hcTasks('2026-12-21').every(t=>t.done(C)&&!t.done({}))}"); ok(done,"app done rules")
    await c.close()
    desk=lambda d:[(s["id"],s["a"],s["b"]) for s in json.loads(srv("/desk",d))]
    ok(desk("2026-12-21")==[("tom",540,840),("dylan",840,1170),("peter",315,540),("peter",1140,1320)],f"Monday desk {desk('2026-12-21')}"); ok(desk("2026-12-23")==[] and desk("2026-12-26")==[("peter",465,480),("peter",720,840)],"lock up and run club are not desk shifts")
    t=next(r for r in W if r[0].startswith("Tom H") and "Run Club" in r[6]); had=t[6]
    for cell,want in (("8:30-9:30 Run Club 13:00-16:00",[(780,960)]),("13:00-16:00 8:30-9:30 Run Club",[(780,960)]),("Run Club 8:30-9:30",[]),(had,[])):
        t[6]=cell; srv("/foh",[{"name":"December 26","rows":W}]); got=[(a,z) for i,a,z in desk("2026-12-26") if i=="tom"]; ok(got==want,f"run club with a desk shift: {cell} {got}")
    srv("/foh",[{"name":"November 26","rows":W},{"name":"December 26","rows":W}])
    # nobody signed up: nothing is opened. Then who gets what, and when
    ok(tick("2026-12-21T05:32:00")==([],0),"no phones, no work")
    for i,e in SUBS.items(): ok(person(i,op="sub",ep=e)["ok"],f"{i} signs up")
    s,o=tick("2026-12-21T05:27:00"); ok(s==[] and o==0,"not before it is due, and no sheet opened")
    s,_=tick("2026-12-21T05:32:00"); ok(len(s)==1 and s[0][0]=="peter" and s[0][1]=="8 checks to do now" and "Reformer Studio heating" in s[0][2] and "Weekly pest check" in s[0][2] and "Toilets, 5:30am" in s[0][2],f"opening goes to the opener {s}")
    s,o=tick("2026-12-21T05:37:00"); ok(s==[] and o==0,"not repeated")
    srv("/set",{"book":D,"tab":"21/12","cells":{"B7":4,"C7":4,"B25":"Y","I26":"Y","I30":"Not needed",**{f"B{r}":"Y" for r in range(13,18)},**{f"{x}{r}":"Y" for x in "DE" for r in range(30,35)}}})
    s,_=tick("2026-12-21T05:52:00"); ok(s==[("peter","Still to do: toilets, 5:30am","Tap to record it.")],f"one follow-up, only for what is left {s}")
    ok(tick("2026-12-21T05:57:00")[0]==[] and tick("2026-12-21T06:20:00")[0]==[],"never a third")
    s,_=tick("2026-12-21T09:31:00"); ok(s==[("tom","Due now: toilets, 9:30am","Tap to record it.")],f"mid-morning goes to Tom {s}")
    srv("/set",{"book":D,"tab":"21/12","cells":{"I9":"Y"}}); ok(tick("2026-12-21T09:52:00")[0]==[],"done in time, no follow-up")
    ok(tick("2026-12-21T15:31:00")[0]==[],"on Dylan's shift nobody else is told"); s,_=tick("2026-12-21T19:32:00"); ok([x[:2] for x in s]==[("peter","Due now: toilets, 7:30pm")],f"evening {s}")
    s,_=tick("2026-12-21T21:31:00"); ok(s==[("peter","4 checks to do now","Toilets, 9:30pm. Empty the water dispenser. Milk stock. Sign off the day.")],f"closing {s}")
    # someone else on by the time of the follow-up; a swap on the rota counts at once; closed day; site down
    W[7][1]="9:00-11:40"; W[10][1]="11:40-22:00"; srv("/foh",[{"name":"December 26","rows":W}]); srv("/reset"); srv("/month",D)
    for i,e in SUBS.items(): person(i,op="sub",ep=e,quiet=1)
    ok([x[0] for x in tick("2026-12-21T11:31:00")[0]]==["tom"] and [x[:2] for x in tick("2026-12-21T11:52:00")[0]]==[("peter","Still to do: toilets, 11:30am")],"follow-up goes to who is on now")
    ok(tick("2026-12-25T09:00:00")==([],0),"nothing on Christmas Day"); srv("/sitedown","1"); s,_=tick("2026-12-24T11:31:00"); ok([x[0] for x in s]==["tom"],f"works from the last copy when the site is down {s}"); srv("/sitedown","0")
    # phones that have gone, and what the script refuses
    srv("/answer","410"); tick("2026-12-24T07:31:00"); ok(sum(k.startswith("sub_peter") for k in json.loads(srv("/props")))==0,"a phone that has gone is forgotten"); srv("/answer","201")
    for bad in ("https://evil.example/x","http://fcm.googleapis.com/x","https://fcm.googleapis.com.evil.com/x","https://evil.com/https://fcm.googleapis.com/x"): ok(not person("tom",op="sub",ep=bad)["ok"],f"refuses {bad}")
    ok(not json.loads(srv("/",{"op":"sub","id":"tom","name":"Tom","mode":"live","pass":"x","ep":SUBS["tom"]}))["ok"],"no pass, no reminders"); ok(json.loads(srv("/",{"op":"due","ep":"nope"}))=={"ok":False},"unknown phone learns nothing")
    for i in range(5): clock(f"2026-12-24T12:0{i}:00"); person("tom",op="sub",ep=SUBS["tom"]+str(i),quiet=1)
    ok(sum(k.startswith("sub_tom") for k in json.loads(srv("/props")))==3,"three phones each at most"); person("peter",op="sub",ep=SUBS["tom"]+"4",quiet=1); q=json.loads(srv("/props")); ok(sum(SUBS["tom"]+"4" in str(v) for v in q.values())==1,"a shared phone belongs to the last person")
    person("peter",op="unsub",ep=SUBS["tom"]+"4"); ok(not any(k.startswith("sub_peter") for k in json.loads(srv("/props"))),"turning off")
    # the full stock count: Thursdays 15 minutes before opening, once, to whichever of the two opens
    def thu(rows):
        srv("/reset"); srv("/month","FF HACCP - January 2027"); srv("/foh",[{"name":"January 27","rows":[["Week commencing 04/01/2027"],["Name","Mon 4th","Tue 5th","Wed 6th","Thu 7th","Fri 8th","Sat 9th","Sun 10th","Hrs"],*rows]}])
        for i,e in SUBS.items(): person(i,op="sub",ep=e,quiet=1)
        person("tom",mode="test",op="sub",ep=SUBS["tom"]+"-test",quiet=1)
    X=["X"]*8; row=lambda n,t:[n,"X","X","X",t,"X","X","X",""]; msg=("Stock count today","Restock the drinks fridge first, then count everything, front and storage.")
    for rows,who in (([row("Peter H (DM)","5:15-8:00"),row("Tom H","8:00-9:00")],"peter"),([row("Tom H","5:15-9:00"),row("Peter H (DM)","X")],"tom"),([row("Dylan H","5:15-9:00")],"peter")):
        thu(rows); ok(tick("2027-01-07T05:12:00")[0]==[],"not before 5:15"); s=tick("2027-01-07T05:16:00")[0]; ok(s==[(who,*msg)],f"stock count to {who} {s}"); ok(not any("Stock" in x[1] for t in ("05:21","05:31","06:10") for x in tick(f"2027-01-07T{t}:00")[0]),"only once")
    for d in ("2027-01-06","2027-01-08"): thu([]); ok(not any("Stock" in x[1] for x in tick(d+"T05:16:00")[0]),f"not on {d}")
    srv("/foh",[{"name":"December 26","rows":W}])
    # in the app
    FAKE="""(()=>{let s=null,perm=PERM;const mk=()=>({endpoint:'https://fcm.googleapis.com/fcm/send/app-phone',unsubscribe:async()=>{s=null;return true}});
      if(localStorage.sub)s=mk();const pm={getSubscription:async()=>s,subscribe:async o=>{window.keyLen=o.applicationServerKey.length;s=mk();localStorage.sub=1;return s}};
      Object.defineProperty(navigator.serviceWorker,'ready',{value:Promise.resolve({pushManager:pm})});window.PushManager=function(){};
      window.Notification={get permission(){return perm},requestPermission:async()=>perm=ANSWER}})()"""
    srv("/reset"); srv("/month",D)
    for w in (320,390):
        c,p,_=await page(b,"2026-12-21T09:40:00","tom","checks_live.json",w); await c.add_init_script(FAKE.replace("PERM","localStorage.sub?'granted':'default'").replace("ANSWER","'granted'")); await p.reload(); await p.wait_for_selector("#sw"); await p.wait_for_function("()=>ps"); await p.click("#hcgo"); await settle(p)
        ok(await p.locator("#pson").count()==1 and await p.evaluate(wide),f"offered {w}"); await p.click("#pson"); await p.wait_for_function("()=>!psBusy"); ok("On for this phone" in await p.inner_text(".ps") and "test message" in await p.inner_text(".ps") and await p.evaluate("()=>keyLen")==65,f"turned on {w}")
        ok(sum("app-phone" in str(v) for v in json.loads(srv("/props")).values())==1,"script knows the phone"); ok(await p.evaluate("async()=>(await(await(await caches.open('ff-push')).match('push-link')).json()).url")=="https://script.google.com/macros/s/abc-123/exec","link kept for the service worker")
        await p.reload(); await p.wait_for_selector("#sw"); await p.wait_for_function("()=>ps=='on'"); ok("Reminders are off" not in await p.inner_text("#hc"),"still on after a restart"); await p.click("#hcgo"); await settle(p); await p.screenshot(path=f"ps{w}.png",full_page=True)
        await p.click("#psoff"); await p.wait_for_timeout(300); ok(await p.locator("#pson").count()==1 and not any("app-phone" in str(v) for v in json.loads(srv("/props")).values()),"turned off"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    c,p,_=await page(b,"2026-12-21T09:40:00","tom","checks_live.json"); await c.add_init_script(FAKE.replace("PERM","'default'").replace("ANSWER","'denied'")); await p.reload(); await p.wait_for_function("()=>window.ps!==''&&typeof ps!='undefined'&&ps"); await p.click("#hcgo"); await settle(p); await p.click("#pson"); await p.wait_for_function("()=>!psBusy"); ok("blocked" in await p.inner_text(".ps"),"says when notifications are blocked"); await c.close()
    c,p,_=await page(b,"2026-12-21T09:40:00","tom","checks_live.json"); await c.add_init_script("delete window.PushManager;Object.defineProperty(navigator,'userAgent',{value:'iPhone'})"); await p.goto(APP+"?x#checks"); await p.wait_for_selector(".hb"); await p.wait_for_function("()=>ps=='home'"); await settle(p); ok("Add to Home Screen" in await p.inner_text(".ps"),"iPhone is told to add it first; notification link opens checks"); await c.close()
async def main():
  async with async_playwright() as pw:
    b=await pw.chromium.launch(executable_path=os.environ.get("CHROME","/usr/bin/google-chrome"),args=["--no-sandbox"])
    # practice: Peter alone sees it, nothing leaves the phone, and it is still there after a restart
    for who in T["codes"]:
        c,p,_=await page(b,"2026-12-22T09:30:00",who); ok((await p.locator("#hc").count()>0)==(who=="peter"),f"card visibility {who}"); await c.close()
    srv("/reset"); c,p,_=await page(b,"2026-12-22T05:45:00","peter"); calls=[]; p.on("request",lambda r:calls.append(r.url) if "google" in r.url else None)
    await p.click("#hcgo"); ok("Practice" in await p.inner_text("#app"),"practice notice")
    await open_(p,"bins"); await p.click("#hcall"); await p.click("#hcf .go[type=submit]")
    ok(await p.locator('.hi.done .hb[data-t="bins"]').count()==1,"practice save"); await p.reload(); await p.wait_for_selector("#sw"); ok("1 of" in await p.inner_text("#hc"),"kept after restart")
    ok(not calls and not tab("22/12"),"practice stayed on the phone"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    # a full weekday, cell by cell
    srv("/reset"); c,p,net=await page(b,"2026-12-21T05:45:00","tom","checks_test.json"); await p.click("#hcgo"); await settle(p)
    ids=await p.evaluate("()=>hcTasks(nowKey).map(t=>t.id)"); ok(set(ids)=={"heat","f1","water1","fill","bins","pest","pestw",*[f"t{i}" for i in range(9)],"f2","water2","milk","sign"},f"Monday tasks {ids}")
    ok(not tab("21/12"),"just looking makes no tab")
    await open_(p,"f1"); await p.click("#hcf .go[type=submit]"); ok("both temperatures" in await p.inner_text(".er"),"blank temperature refused")
    await p.fill('[data-f=B7]','9,1'); await p.fill('[data-f=C7]','4.2'); await p.click("#hcf .go[type=submit]"); ok(await p.locator('[data-f=E7]').count()==1 and await p.input_value('[data-f=B7]')=="9,1","hot fridge asks for action")
    await p.fill('[data-f=E7]','=1+1 moved food'); await send(p); t=tab("21/12"); v=t["v"]
    ok((v["B7"],v["C7"],v["D7"],v["E7"],v["F7"])==(9.1,4.2,"N","=1+1 moved food","Tom"),f"fridge row {v}"); ok("Tom, 21 Dec 05:45, staff app"==t["n"]["F7"],f"note {t['n']}"); ok(v["B2"]=="Monday 21 December 2026","date on the new tab")
    await open_(p,"bins"); await p.click("#hcall"); await send(p); await open_(p,"water1"); await p.click('[data-yn=B25][data-v=Y]'); await send(p)
    await open_(p,"pest"); await p.click("#hcall"); await p.click('[data-yn=E31][data-v=Y]'); await p.click("#hcf .go[type=submit]"); ok("what you found" in await p.inner_text(".er"),"pest needs a note")
    await p.fill('[data-f=A36]','Droppings by the bin'); await send(p); v=tab("21/12")["v"]
    ok([v.get(x+str(r)) for r in range(30,34) for x in "DEF"]==["Y","N","Tom","Y","Y","Tom","Y","N","Tom","Y","N","Tom"],"pest rows"); ok(v["A36"]=="Tom 05:45: Droppings by the bin",f"pest note {v.get('A36')}"); ok([v[f"B{r}"]+v[f"F{r}"] for r in range(13,18)]==["YTom"]*5 and v["B25"]=="Y","bins and water")
    # toilets: every slot goes to its own row
    for x,r in enumerate(range(7,16)):
        iso=f"2026-12-21T{5+2*x:02}:35:00"; clock(iso); await p.clock.set_fixed_time(dt.datetime.fromisoformat(iso)); await p.evaluate("()=>render(true)")
        ok(await p.evaluate(f"()=>hcState(hcTasks(nowKey).find(t=>t.id=='t{x}'),{{}})")=="due",f"slot {x} due"); await open_(p,f"t{x}"); await p.click(f'[data-yn=I{r}][data-v=Y]'); await send(p); v=tab("21/12"); ok(v["v"][f"I{r}"]=="Y" and v["v"][f"H{r}"]==f"{5+2*x}:30" and f"{5+2*x:02}:35" in v["n"][f"K{r}"],f"slot {x}")
    # no signal, then back; and an answer lost on the way does not save twice
    clock("2026-12-21T21:30:00"); await p.clock.set_fixed_time(dt.datetime(2026,12,21,21,30)); net["off"]=1; await open_(p,"milk")
    for r,q in ((20,"2.5"),(21,"0"),(22,"12")): await p.fill(f"[data-f=I{r}]",q); await p.click(f"[data-yn=J{r}][data-v={'Y' if r==21 else 'N'}]")
    await send(p); ok("No connection" in await p.inner_text("#app") and await p.locator('.hi.done .hb[data-t=milk]').count()==1,"offline kept on the phone"); ok("I20" not in tab("21/12")["v"],"not sent yet")
    clock("2026-12-21T21:50:00"); net["off"]=0; await p.evaluate("()=>hcSync()"); t=tab("21/12"); ok([t["v"][f"I{r}"] for r in (20,21,22)]==[2.5,0,12] and t["v"]["J21"]=="Y","milk"); ok("21:30, staff app (sent 21:50)" in t["n"]["K20"],f"late note {t['n'].get('K20')}")
    net["lose"]=1; await open_(p,"sign"); ok("water dispenser" in await p.inner_text(".hf .alert"),"sign off lists what is missing"); await p.fill("[data-f=A39]","Bulb out"); await send(p); await p.evaluate("()=>hcSync()")
    v=tab("21/12")["v"]; ok(v["B42"]=="Tom" and v["A39"].count("Bulb out")==1,f"resend saved once {v['A39']}"); ok(await p.evaluate("()=>hcOut().length")==0,"queue empty")
    # someone wrote in the sheet meanwhile
    await open_(p,"water2"); await p.click('[data-yn=B22][data-v=Y]'); srv("/set",{"book":"TEST","tab":"21/12","cells":{"B22":"N","F22":"dylan"}}); await send(p); v=tab("21/12")["v"]
    ok(v["B22"]=="N" and v["F22"]=="dylan" and "already filled in" in await p.inner_text("#app"),"does not overwrite someone else"); ok(not p.errs,f"errors {p.errs}")
    await p.click("#hcback"); await p.wait_for_selector("#sw"); await c.close()
    # restocking the drinks fridge: its own box, or a note while the script is still the old one
    for old in (0,1):
        for full in "YN":
            srv("/reset"); net={"old":old}; c,p,net=await page(b,"2026-12-22T05:45:00","tom","checks_test.json",net=net); await p.click("#hcgo"); await settle(p); await open_(p,"fill")
            x=await p.inner_text("#hcf"); ok(all(k in x for k in ("7up","Diet Coke","Vitamin Well Zero Peach")) and x.count("12")==4 and x.count("82")==2 and x.count("18")==1 and x.count("24")==1,f"fridge list {x}")
            await p.click(f"[data-yn=I26][data-v={full}]")
            if full=="N": await p.click("#hcf .go[type=submit]"); ok("what is short" in (await p.inner_text(".er")).lower(),"short needs a note"); await p.fill("[data-f=A39]","No Diet Coke")
            await send(p); v=tab("22/12")["v"]; note="Tom 05:45: "+("Drinks fridge restocked." if full=="Y" else "Restock the drinks fridge: No Diet Coke")
            ok(((v.get("I26"),v.get("J26"))==((None,None) if old else (full,"Tom"))) and v.get("A39")==(note if old or full=="N" else None),f"fridge saved old={old} {full} {v}")
            ok("I26" not in str([q.get("cells") for q in net["sent"]]) if old else True,"old script is never sent the new box")
            await p.reload(); await p.wait_for_selector("#sw"); await settle(p); await p.click("#hcgo"); await settle(p); d=p.locator('.hi.done',has=p.locator('[data-t=fill]')); ok(await d.count()==1 and "Tom, 05:45" in await d.inner_text(),f"fridge shows done old={old} {full}")
            ok(("For a manager" in await p.inner_text("#app"))==(full=="N"),"only a shortage is a manager note"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    # the Reformer Studio heating: October to March, its own box, or a note while the script is still an older one
    for old in (0,1,2):
        for pick in ("Turned on","Not needed"):
            srv("/reset"); net={"old":old}; c,p,net=await page(b,"2026-12-22T05:45:00","tom","checks_test.json",net=net); await p.click("#hcgo"); await settle(p); await open_(p,"heat")
            await p.click("#hcf .go[type=submit]"); ok("Choose Turned on" in await p.inner_text(".er"),"heating needs a choice"); await p.click(f'#hcf [data-v="{pick}"]')
            if not old: ok(await p.evaluate("()=>document.documentElement.scrollWidth<=innerWidth&&[...document.querySelectorAll('.yn.two button')].every(b=>b.getBoundingClientRect().height>=44)"),"heating buttons fit"); await p.screenshot(path="heat.png")
            await send(p); v=tab("22/12")["v"]; ok((v.get("I30"),v.get("J30"),v.get("A39"))==((None,None,f"Tom 05:45: Reformer Studio heating: {pick}.") if old else (pick,"Tom",None)),f"heating saved old={old} {pick} {v}")
            if old: ok("I30" not in str([q.get("cells") for q in net["sent"]]),"older script is never sent the heating box")
            await open_(p,"fill"); await p.click("[data-yn=I26][data-v=Y]"); await send(p)
            await p.reload(); await p.wait_for_selector("#sw"); await settle(p); await p.click("#hcgo"); await settle(p)
            for i in ("heat","fill"): d=p.locator('.hi.done',has=p.locator(f'[data-t={i}]')); x=await d.inner_text() if await d.count() else ""; ok("Tom, 05:45" in x and (i=="fill" or pick in x),f"{i} done old={old} {pick} {x}")
            ok("For a manager" not in await p.inner_text("#app"),"heating is not a manager note"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    ok(not direct(op="save",day="2026-12-22",cells={"I30":"Y","J30":"Tom"},seen={},hours=["05:30","22:00"],at=0,uid="h1")["ok"],"only the two answers are allowed")
    # what is due on other kinds of day
    c,p,_=await page(b,"2026-12-24T09:00:00","peter","checks_test.json")
    for day,want in (("2026-12-24","7:30 9:30 11:30 13:30"),("2026-12-25",""),("2026-12-31","5:30 7:30 9:30 11:30 13:30 15:30 f2"),("2027-01-09","7:30 9:30 11:30 13:30 15:30 17:30 19:30 f2"),("2027-01-08","5:30 7:30 9:30 11:30 13:30 15:30 17:30 19:30 f2"),("2027-01-07","5:30 7:30 9:30 11:30 13:30 15:30 17:30 19:30 21:30 f2"),("2026-12-26","8:00 10:00 12:00")):
        got=await p.evaluate(f"()=>hcTasks('{day}').filter(t=>t.id=='f2'||t.kind=='toilet').map(t=>t.kind=='toilet'?Math.floor(t.at/60)+':'+p2(t.at%60):t.id)"); ok(sorted(got)==sorted(want.split()),f"{day} {got}")
    ok(await p.evaluate("()=>hcTasks('2026-12-24').some(t=>t.id=='pestw')")is False,"weekly check is Mondays only"); await c.close()
    # a short day: the app's hours go into the sheet, and the weekly check is for whoever opens
    srv("/reset"); c,p,_=await page(b,"2026-12-24T09:40:00","peter","checks_test.json"); await p.click("#hcgo"); await settle(p); await open_(p,"t1"); await p.click('[data-yn=I8][data-v=Y]'); await send(p); v=tab("24/12")["v"]
    ok([v[k] for k in ("I2","J2","H7","H8","H10","H11","I8","K8")]==["07:30","14:00","7:30","9:30","13:30","","Y","Peter"],f"short day {v}")
    ok(await p.evaluate("()=>{const t=hcTasks('2026-12-21').find(t=>t.id=='pestw'),f=hcTasks('2026-12-21').find(t=>t.id=='f1');return hcWho(t,'2026-12-21')+''==hcWho(f,'2026-12-21')+''&&hcWho(t,'2026-12-21').length==1}"),"weekly check goes to the opener"); await c.close()
    c,p,_=await page(b,"2026-12-25T09:00:00","peter","checks_test.json"); ok(await p.locator("#hc").count()==0,"nothing on Christmas Day"); await c.close()
    # layout, missed checks
    for w in (320,375,430):
        srv("/reset"); c,p,_=await page(b,"2026-12-21T13:30:00","peter","checks_test.json",w); await p.click("#hcgo"); await settle(p)
        for t in ids:
            await open_(p,t); ok(await p.evaluate(wide),f"overflow {t} {w}"); small=await p.evaluate("()=>[...document.querySelectorAll('.hf button,.hb')].filter(x=>x.getBoundingClientRect().height<44).length"); ok(not small,f"small buttons {t} {w}"); await open_(p,t)
        await open_(p,"t1"); await p.click("#hcmiss"); await settle(p); v=tab("21/12")["v"]; ok((v["I8"],v["J8"],v["K8"])==("N","Missed","Peter"),"missed"); ok(not p.errs,f"errors {p.errs}"); await c.close()
    # typing is never wiped by the minute refresh
    c,p,_=await page(b,"2026-12-21T13:30:00","peter","checks_test.json"); await p.click("#hcgo"); await settle(p); await open_(p,"sign"); await p.fill("[data-f=A39]","half a sent"); await p.evaluate("()=>{refresh();render(true)}"); ok(await p.input_value("[data-f=A39]")=="half a sent","typing kept"); await c.close()
    # live mode: that month's real sheet, whatever style its name is in, or a new one from the template
    srv("/reset"); c,p,_=await page(b,"2027-01-04T05:45:00","tom","checks_live.json"); await p.click("#hcgo"); await settle(p); await open_(p,"bins"); await p.click("#hcall"); await send(p); d=json.loads(srv("/dump")); new=[x for x in d.values() if x["name"]=="FF HACCP - January 2027"]
    ok(len(new)==1 and new[0]["editors"]==["r"] and any(t["name"]=="04/01" and t["v"]["B13"]=="Y" for t in new[0]["tabs"]) and len(d["TEST"]["tabs"])==1,"new month made in live mode"); ok("Test." not in await p.inner_text("#app"),"no test notice when live"); await c.close()
    # the next day's tab starts once today has something in it, skips closed days, crosses into a new month, and never repeats or overwrites
    D,J="FF HACCP - December 2026","FF HACCP - January 2027"
    names=lambda b=D:[t["name"] for t in json.loads(srv("/dump")).get(b,{"tabs":[]})["tabs"]]
    srv("/reset"); srv("/month",D); clock("2026-12-22T06:00:00"); srv("/timer"); ok(names()==["How to Use","TEMPLATE"],"no tab today: nothing made")
    srv("/set",{"book":D,"tab":"22/12","cells":{}}); srv("/timer"); ok("23/12" not in names(),"today still empty: nothing made")
    srv("/set",{"book":D,"tab":"22/12","cells":{"B7":5.1}}); srv("/timer"); srv("/timer"); ok(names()==["How to Use","TEMPLATE","23/12","22/12"],f"tomorrow made once, in place {names()}")
    v=tab("23/12",D)["v"]; ok(v["B2"]=="Wednesday 23 December 2026" and v["H15"]=="21:30" and "B7" not in v,"tomorrow is dated and blank")
    srv("/set",{"book":D,"tab":"23/12","cells":{"I7":"Y"}}); srv("/set",{"book":D,"tab":"24/12","cells":{"B7":4}}); clock("2026-12-23T06:00:00"); srv("/timer"); ok(tab("24/12",D)["v"]["B7"]==4 and names().count("24/12")==1,"one already there is left alone")
    clock("2026-12-24T08:00:00"); srv("/timer"); ok("26/12" in names() and "25/12" not in names(),f"Christmas Day skipped {names()}")
    srv("/set",{"book":D,"tab":"31/12","cells":{"B13":"Y"}}); clock("2026-12-31T06:00:00"); srv("/timer"); d=json.loads(srv("/dump")); new=[x for x in d.values() if x["name"]==J]; ok(len(new)==1 and any(t["name"]=="01/01" for t in new[0]["tabs"]),"new month started from the template")
    await reminders(b)
    # a start date: nothing shows before it, and it appears by itself at midnight. The owner is never offered reminders
    srv("/reset"); srv("/month","FF HACCP - December 2026")
    for who in ("aaron","amber","peter","tommy"):
        for iso,want in (("2026-12-31T09:00:00",who=="peter"),("2027-01-02T09:00:00",who!="tommy")):
            c,p,_=await page(b,iso,who,"checks_later.json"); ok((await p.evaluate("()=>!!HC"))==want,f"start date {who} {iso}")
            if who=="aaron": ok((await p.locator("#hc").count()>0)==want,f"owner card {iso}")
            if want and who!="peter": await c.add_init_script("window.PushManager=function(){};window.Notification={permission:'default'};Object.defineProperty(navigator.serviceWorker,'ready',{value:Promise.resolve({pushManager:{getSubscription:async()=>null}})})"); await p.reload(); await p.wait_for_selector("#sw"); await settle(p); await p.wait_for_timeout(300); ok((await p.evaluate("()=>ps"))==("" if who=="aaron" else "off"),f"reminders offered {who}")
            ok(not p.errs,f"errors {p.errs}"); await c.close()
    c,p,_=await page(b,"2026-12-31T23:58:00","aaron","checks_later.json"); ok(await p.locator("#hc").count()==0,"owner, before midnight"); clock("2027-01-01T00:01:00"); await p.clock.set_fixed_time(dt.datetime(2027,1,1,0,1)); await p.evaluate("()=>refresh()"); await settle(p); ok(await p.locator("#hc").count()==1,"owner, after midnight")
    c2,p2,_=await page(b,"2027-01-01T09:00:00","tom","checks_later.json"); await p2.click("#hcgo"); await settle(p2); await open_(p2,"bins"); await p2.click("#hcall"); await send(p2); await c2.close(); await p.clock.set_fixed_time(dt.datetime(2027,1,1,9,2)); await p.evaluate("()=>render(true)")
    await p.click("#hcgo"); await settle(p); await p.evaluate("()=>hcSync()"); await settle(p); x=await p.inner_text("#app"); ok("Tom, 09:00" in x and "not done yet" in x.lower() and "to do now" not in x.lower() and not re.search(r"\bYou\b",x),f"owner sees {x!r}"+" what was done and by whom")
    ok(await p.locator("button.hb").count()==0 and await p.locator(".hb").count()>5,"owner has nothing to fill in"); await p.locator(".hb").first.click(); ok(await p.locator("#hcf").count()==0 and await p.locator(".ps").count()==0,"no form, no reminders"); await p.evaluate("()=>hcSave(hcTasks(nowKey)[0],{B25:'Y'})"); ok(await p.evaluate("()=>hcOut().length")==0,"cannot save"); await p.screenshot(path="view.png",full_page=True); await c.close()
    clock("2026-12-21T12:00:00"); ok(json.loads(srv("/setup"))==[{"f":"tomorrow","n":5},{"f":"remind","n":5}],"setup run twice leaves one of each timer")
    # the script itself refuses what it should
    clock("2026-12-21T12:00:00"); s=lambda cells,**k:direct(op="save",day=k.pop("day","2026-12-21"),cells=cells,seen={},at="2026-12-21T12:00:00Z",uid=str(cells)+str(k),**{"hours":["05:30","22:00"],**k})
    for label,r in (("wrong pass",s({"B13":"Y"},**{"pass":"x"})),("someone else's name",s({"B13":"Y"},name="Peter")),("test pass used on live",s({"B13":"Y"},mode="live")),("old day",s({"B13":"Y"},day="2026-12-10")),("heading cell",s({"A1":"x"})),("formula in a yes/no",s({"B13":"=1"})),("text as a number",s({"B7":"5"})),("nothing",s({})),("no hours",s({"B13":"Y"},hours=None)),("hours that do not fit the row",s({"I15":"Y"},hours=["07:30","14:00"]))): ok(not r["ok"],f"should refuse: {label}")
    srv("/reset"); srv("/set",{"book":"TEST","tab":"21 Dec","cells":{"A13":"Moved"}}); r=s({"B13":"Y"}); ok(not r["ok"] and "rearranged" in r["error"],"changed layout refused")
    await b.close()
  print(f"Checks: {n-len(fails)} passed, {len(fails)} failed"); raise SystemExit(bool(fails))
asyncio.run(main())
