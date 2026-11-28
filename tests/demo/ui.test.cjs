const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const html = fs.readFileSync("web/index.html", "utf8");
class Node {
  constructor(tag="div") {this.tag=tag;this.children=[];this.dataset={};this.textContent="";}
  get textContent() { return this.children.map(child=>child.textContent).join("") || this.valueText || ""; }
    set textContent(value) { this.valueText=value; this.children=[]; }
    set innerHTML(_) {throw Error("Unsafe HTML assignment");}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  setAttribute(k,v){this[k]=v;}
  addEventListener(k,fn){this[k]=fn;}
  querySelectorAll(tag){return this.children.filter(n=>n.tag===tag);}
}
const nodes = new Map([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],new Node()]));
const index=JSON.parse(fs.readFileSync("recordings/index.json","utf8"));
const recordings=index.sessions.map(e=>JSON.parse(fs.readFileSync("recordings/"+e.session_id+".json","utf8")));
const requested=[];
const context=vm.createContext({
 document:{getElementById:id=>{assert(nodes.has(id),"Missing HTML ID: "+id);return nodes.get(id);},createElement:tag=>new Node(tag)},
 URL,location:{href:"http://127.0.0.1:8000/demo"},history:{replaceState(){}},
 fetch:async url=>{requested.push(url);assert(url.startsWith("/v1/demo/sessions"));return {ok:true,json:async()=>url==="/v1/demo/sessions"?{sessions:recordings,bundle_sha256:index.bundle_sha256}:recordings.find(r=>url.endsWith("/"+r.session_id))};}
});
vm.runInContext(fs.readFileSync("web/local-recordings.js","utf8"),context);
vm.runInContext(fs.readFileSync("web/app.js","utf8"),context);
(async()=>{
 await new Promise(setImmediate);
 assert.equal(nodes.get("sessions").children.length,3);
 for(const r of recordings){
   await vm.runInContext('selectSession('+JSON.stringify(r.session_id)+')',context);
   assert.equal(nodes.get("question").textContent,r.question);
   assert.equal(nodes.get("candidate").textContent,r.candidate_sql);
   assert.equal(nodes.get("record")["aria-busy"],"false");
 }
 const r=structuredClone(recordings[0]);r.title='<img src=x onerror="attack()">';r.rows[0][0]='<script>attack()</script>';
 context.hostile=r;vm.runInContext("render(hostile)",context);
 assert.equal(nodes.get("record-title").textContent,r.title);
 assert(requested.every(u=>u.startsWith("/v1/demo/sessions")));
 console.log("PASS: all three JS selections, HTML element contract, hostile text rendering, replay-only fetches.");
})().catch(e=>{console.error(e);process.exitCode=1;});
