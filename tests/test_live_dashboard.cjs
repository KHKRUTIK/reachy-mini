const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('live dashboard starts one mode, locks controls, stops, and preserves demo', async () => {
  const html = fs.readFileSync(path.join(__dirname, '../field-desk/index.html'), 'utf8');
  const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
  function element() {
    return {handlers:{}, attrs:{}, dataset:{}, textContent:'', value:'', disabled:false,
      setAttribute(k,v){this.attrs[k]=v}, getAttribute(k){return this.attrs[k]},
      addEventListener(k,fn){this.handlers[k]=fn}, append(){}, replaceChildren(){},
      querySelector(){return {textContent:this.dataset.mode || ''}}};
  }
  const ids = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m => [m[1],element()]));
  const modes = ['greeter','translator','compliment'].map((mode,i) => {
    const e=element(); e.dataset.mode=mode; e.attrs['aria-pressed']=String(i<2); return e;
  });
  let state={supported:true,state:'idle',message:'Connect USB',mode:null,voiceReady:false,daemonReady:false};
  const operations=[];
  let poll;
  const context=vm.createContext({
    document:{getElementById:id=>ids[id],querySelector:()=>element(),querySelectorAll:()=>modes,createElement:element},
    location:{origin:'http://127.0.0.1:8766'},window:{addEventListener(){}},
    animateReachyPortrait:()=>({acknowledgeSelection(){}}),
    createPoseConnection:()=>({connected:false,toggle(){}}),
    AbortSignal, setInterval:fn=>{poll=fn},
    fetch:async (url,options)=>{
      if (url==='/api/settings') return {ok:true,json:async()=>({token:'test-token'})};
      if (url==='/api/live/start'){
        assert.equal(options.headers['X-Reachy-Token'],'test-token');
        assert.equal(JSON.parse(options.body).mode,'translator');
        operations.push('start');
        state={...state,state:'starting',mode:'translator',message:'Starting'};
      }
      if(url==='/api/live/stop'){
        operations.push('stop'); state={...state,state:'idle',message:'Stopped',voiceReady:false};
      }
      return {ok:true,json:async()=>({...state})};
    }
  });
  vm.runInContext(script,context);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  await flush();
  assert.equal(ids.startButton.textContent,'Start Reachy');
  assert.equal(modes[0].attrs['aria-pressed'],'true');
  modes[1].handlers.click();
  assert.equal(modes[0].attrs['aria-pressed'],'false');
  ids.startButton.handlers.click();
  await flush();
  assert.equal(ids.sessionType.disabled,true);
  assert.equal(modes[0].disabled,true);
  state={...state,state:'running',voiceReady:true,message:'Connected'};
  await poll();
  assert.equal(ids.voiceStatus.textContent,'Connected');
  ids.stopButton.handlers.click();
  await flush();
  assert.equal(ids.startButton.disabled,false);
  ids.sessionType.handlers.change({target:{value:'demo'}});
  modes[0].handlers.click();
  assert.equal(ids.startButton.textContent,'Start preview');
  ids.startButton.handlers.click();
  assert.match(ids.sessionLabel.textContent,/Preview/);
  ids.stopButton.handlers.click();
  assert.deepEqual(operations,['start','stop']);
});
