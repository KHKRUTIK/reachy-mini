// Execute the actual browser scripts in a deterministic, mocked DOM.
// No OpenAI requests, no real secret, and no physical robot.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname,'../field-desk');
const html = fs.readFileSync(path.join(root,'index.html'),'utf8');
const main = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
const flush = () => new Promise(resolve => setImmediate(resolve));

function element() {
  return {handlers:{},attrs:{},dataset:{},children:[],textContent:'',value:'',disabled:false,
    setAttribute(k,v){this.attrs[k]=String(v)},getAttribute(k){return this.attrs[k]},
    toggleAttribute(k,force){if(force)this.attrs[k]='';else delete this.attrs[k]},
    addEventListener(k,fn){this.handlers[k]=fn},append(row){this.children.push(row)},
    replaceChildren(){this.children=[]},
    querySelector(){return {textContent:this.dataset.mode||''}},
    showModal(){this.open=true},close(){this.open=false;this.handlers.close?.()}};
}

test('all six demo role selections play two different scripted exchanges, then stop', async () => {
  const ids=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],element()]));
  const modes=['greeter','translator','compliment'].map((mode,i)=>{
    const e=element();e.dataset.mode=mode;e.attrs['aria-pressed']=String(i<2);return e;
  });
  let gestures=0;
  const context=vm.createContext({
    document:{getElementById:id=>ids[id],querySelector:()=>element(),querySelectorAll:()=>modes,createElement:element},
    location:{origin:'file://'},window:{addEventListener(){}},
    animateReachyPortrait:()=>({acknowledgeSelection(){gestures++}}),
    createPoseConnection:()=>({connected:false,toggle(){}}),
    fetch:()=>{throw Error('Demo must not request a backend')},setInterval(){throw Error('Demo must not poll')}
  });
  vm.runInContext(main,context);
  const command=(text)=>{ids.commandInput.value=text;ids.commandForm.handlers.submit({preventDefault(){}})};
  const lines=()=>ids.consoleLog.children.filter(r=>r.className==='log-line response').map(r=>r.textContent);
  assert.equal(ids.startButton.textContent,'Start preview');
  for(const selection of ['greeter','translator','compliment','greeter translator','greeter compliment','translator compliment']){
    command('mode '+selection);
    assert.equal(modes.filter(m=>m.attrs['aria-pressed']==='true').length,selection.split(' ').length);
    ids.startButton.handlers.click();
    assert.equal(ids.startButton.disabled,true);
    assert.equal(ids.stopButton.disabled,false);
    const first=lines().at(-1);
    assert.match(first,/ › /);
    assert.equal(first.includes('ES ›'),selection.includes('translator'));
    command('sample');
    assert.notEqual(lines().at(-1),first);
    ids.stopButton.handlers.click();
    assert.equal(ids.sessionLabel.textContent,'No session running');
    assert.equal(ids.stopButton.disabled,true);
  }
  assert.equal(gestures,12);
  command('mode none');
  assert.equal(ids.startButton.disabled,true);
  command('mode greeter translator compliment');
  assert.match(ids.startHint.textContent,/Choose up to two/);
  assert.equal(ids.startButton.disabled,true);
  command('something unknown');
  assert.match(ids.consoleLog.children.at(-1).textContent,/not recognized/);
});

test('actual portrait animation renders demo frames and live pose transforms, then returns to demo',()=>{
  const parts=new Map();
  const portrait=element();
  portrait.querySelector=id=>{if(!parts.has(id))parts.set(id,element());return parts.get(id)};
  let frame=0, callbacks=new Map();
  const context=vm.createContext({
    document:{hidden:false,addEventListener(){}},
    window:{matchMedia:()=>({matches:false,addEventListener(){}})},
    requestAnimationFrame:fn=>{callbacks.set(++frame,fn);return frame},
    cancelAnimationFrame:id=>callbacks.delete(id)
  });
  vm.runInContext(fs.readFileSync(path.join(root,'portrait-motion.js'),'utf8'),context);
  const viewer=context.animateReachyPortrait(portrait);
  function tick(time){const [id,fn]=[...callbacks.entries()].at(-1);callbacks.delete(id);fn(time)}
  for(let i=0;i<300;i++)tick(i*100); // more than two whole demo cycles
  const original=parts.get('#headPose').attrs.transform;
  assert.ok(original);
  const pose=context.decodeReachyPose({head_pose:{yaw:.3,pitch:.1,roll:.05,x:.001,y:.001,z:.001},body_yaw:.2,antennas_position:[.1,-.2]});
  assert.ok(pose);
  viewer.mirror(pose);
  tick(30000);
  assert.equal(parts.get('#viewSource').textContent,'Live pose');
  assert.notEqual(parts.get('#headPose').attrs.transform,original);
  for(const part of parts.values())for(const value of Object.values(part.attrs))assert.doesNotMatch(value,/NaN|Infinity/);
  assert.equal(context.decodeReachyPose({head_pose:{yaw:'invalid'}}),null);
  viewer.preview();
  assert.equal(parts.get('#viewSource').textContent,'Demo motion');
  parts.get('#portraitMotion').handlers.click();
  assert.match(parts.get('#viewSource').textContent,/paused/);
  assert.equal(callbacks.size,0);
});

test('operator key is masked, cleared, write-only; guest navigation opens separate tab',async()=>{
  const ids=Object.fromEntries(['keyDialog','guestButton','keyButton','keyInput','keyState','keyMessage','keySave','keyCancel','keyForm'].map(id=>[id,element()]));
  let requests=[], opened=[];
  const fake='sk-test-not-a-real-key';
  const context=vm.createContext({
    document:{getElementById:id=>ids[id]},location:{origin:'http://127.0.0.1:8766'},window:{open:(...args)=>opened.push(args)},
    fetch:async(url,opts)=>{requests.push({url,opts});return {ok:true,json:async()=>url==='/api/settings'?{token:'fake-token',configured:true}:{configured:true}}}
  });
  vm.runInContext(fs.readFileSync(path.join(root,'operator-settings.js'),'utf8'),context);
  assert.match(html,/<input id="keyInput" type="password"/);
  await ids.keyButton.handlers.click();
  assert.equal(ids.keyDialog.open,true);
  assert.equal(ids.keyInput.value,'');
  ids.keyInput.value=fake;
  await ids.keyForm.handlers.submit({preventDefault(){}});
  assert.equal(ids.keyInput.value,'');
  assert.equal(requests.at(-1).opts.headers['X-Reachy-Token'],'fake-token');
  assert.equal(JSON.parse(requests.at(-1).opts.body).key,fake);
  assert.doesNotMatch(ids.keyMessage.textContent,/sk-test/);
  ids.keyCancel.handlers.click();
  await ids.keyButton.handlers.click();
  assert.equal(ids.keyInput.value,'');
  ids.guestButton.handlers.click();
  assert.deepEqual(opened,[['/guest.html','_blank','noopener,noreferrer']]);
  await flush();
});
