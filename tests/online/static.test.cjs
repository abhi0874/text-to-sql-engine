const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict"), test = require("node:test");
test("static recordings survive unavailable backend; live responses remain text", async () => {
  const html = fs.readFileSync("dist/pages/index.html", "utf8"), nodes = new Map();
  class Node {
    constructor(tag="div") { this.tag=tag; this.children=[]; this.dataset={}; this.textContent=""; this.hidden=false; }
    get textContent() { return this.children.map(child=>child.textContent).join("") || this.valueText || ""; }
    set textContent(value) { this.valueText=value; this.children=[]; }
    set innerHTML(_) { throw Error("Unsafe HTML assignment"); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children=children; }
    setAttribute(key,value) { this[key]=value; }
    addEventListener(key,fn) { this[key]=fn; }
    querySelectorAll(tag) { return this.children.filter(n=>n.tag===tag); }
    remove() { nodes.delete(this.id); }
  }
  for (const m of html.matchAll(/id="([^"]+)"/g)) nodes.set(m[1], new Node());
  nodes.get("live-panel").hidden=true;
  const requests=[], win={}, head=new Node();
  head.append=node=>{nodes.set(node.id,node); node.onload();};
  let reply = {ok:true,json:async()=>({candidate_sql:"<script>attack()</script>", rows:[["<img onerror=attack()>" ]],validation:{accepted:true}})};
  const context=vm.createContext({window:win, document:{head,getElementById:id=>nodes.get(id)||null,createElement:tag=>new Node(tag)},
    URL,location:{href:"http://localhost/"},history:{replaceState(){}},AbortController,setTimeout,clearTimeout,
    fetch:async (url,options)=>{requests.push({url,options});if(reply instanceof Error)throw reply;return reply;}});
  for (const name of ["recordings.js","static-recordings.js","config.js","live.js","app.js"]) vm.runInContext(fs.readFileSync("dist/pages/"+name,"utf8"),context);
  await new Promise(setImmediate);
  assert.equal(nodes.get("sessions").children.length,3);
  for (const [id,record] of Object.entries(win.TEXT2SQL_RECORDINGS.records)) {
    await vm.runInContext("selectSession("+JSON.stringify(id)+")", context);
    assert.equal(nodes.get("candidate").textContent,record.candidate_sql);
  }
  nodes.get("open-live").click();
  assert.match(nodes.get("live-status").textContent,/disabled/);
  assert.equal(requests.length,0);
  assert.equal(nodes.get("open-live")["aria-expanded"],"true");
  nodes.get("open-live").click();
  assert.equal(nodes.get("live-panel").hidden,true);
  win.TEXT2SQL_ONLINE.api_base="https://local-fixture.onrender.com";
  win.TEXT2SQL_ONLINE.turnstile_site_key="public-fixture";
  win.turnstile={render:(_,opts)=>{opts.callback("mock-token");return 1;},reset:()=>{}};
  nodes.get("open-live").click();
  nodes.get("live-consent").checked=true;
  nodes.get("live-question").value="Count customers";
  nodes.get("live-access").value="private-test-" + "x".repeat(32);
  await nodes.get("live-form").submit({preventDefault(){}});
  assert.match(nodes.get("live-result").textContent,/<script>attack\(\)<\/script>/);
  assert.deepEqual(JSON.parse(requests[0].options.body),{question:"Count customers",turnstile_token:"mock-token"});
  assert.equal(requests[0].options.credentials,"omit");
  assert.equal(requests[0].options.headers.Authorization,"Bearer private-test-" + "x".repeat(32));
  assert.equal(nodes.get("live-access").value, "");
  for (const code of ["private_access_required","daily_budget_exhausted","verification_failed","security_rejected","execution_failed","dependency_unavailable"]) {
    vm.runInContext('challenge="next-mock-token"',context);
    reply={ok:false,json:async()=>({code})};
    nodes.get("live-access").value="private-test-" + "x".repeat(32);
    await nodes.get("live-form").submit({preventDefault(){}});
    assert.notEqual(nodes.get("live-status").textContent, "");
    assert.equal(nodes.get("live-result").textContent, "");
  }
  reply=Error("Backend offline");vm.runInContext('challenge="offline-token"',context);
  nodes.get("live-access").value="private-test-" + "x".repeat(32);
  await nodes.get("live-form").submit({preventDefault(){}});
  assert.match(nodes.get("live-status").textContent,/asleep or unavailable/);
  const count=requests.length;
  await vm.runInContext('selectSession("pruned-success")',context);
  assert.equal(requests.length,count);
  assert.equal(nodes.get("record")["aria-busy"],"false");
});
