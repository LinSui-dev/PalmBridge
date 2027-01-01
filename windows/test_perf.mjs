// Exercise the actual WebView sampling and input functions with a virtual clock.
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import assert from 'node:assert/strict';
const src = readFileSync(new URL('../android/app/src/main/assets/app.js', import.meta.url),'utf8');
const section = (start,end) => src.slice(src.indexOf(start), end ? src.indexOf(end,src.indexOf(start)) : undefined);
for (const fast of [false,true]) {
  let tick, period, now=0;
  const sent=[];
  const c={
    generation:1, document:{hidden:false}, performance:{now:()=>now},
    experiment:()=>fast, trace:{}, probeAt:0, mode:'auto',
    setInterval(fn,ms){tick=fn; period=ms},
    send(e){if(e[0]==='quality')sent.push([now,e[2]])},
  };
  runInNewContext(section('function selectedPath','function recover('),c);
  let frames=0;
  const row={type:'inbound-rtp',kind:'video',id:'a',jitter:0.1};
  const stats=new Map([['in',row],['t',{type:'transport',selectedCandidatePairId:'p'}],
    ['p',{localCandidateId:'a',remoteCandidateId:'b'}],['a',{candidateType:'host'}]]);
  assert.equal(c.selectedPath(stats),'unknown');
  stats.set('b',{candidateType:'srflx'});
  assert.equal(c.selectedPath(stats),'direct');
  stats.set('b',{candidateType:'relay'});
  assert.equal(c.selectedPath(stats),'relay');
  c.watchVideo({getStats:async()=>stats},1);
  async function sample(){
    frames++;
    Object.assign(row,{framesDecoded:frames,packetsReceived:frames*10,totalDecodeTime:frames*.01,
      jitterBufferDelay:frames*.02,jitterBufferEmittedCount:frames});
    stats.set('in',{...row});
    now+=period;
    await tick();
  }
  for(let i=0;i<4;i++) await sample();
  assert.equal(sent[1][0],fast?2000:4500);
  assert.equal(sent[1][1],true);
  assert.equal(Math.round(c.trace.decodeMs),10);
  frames=0;
  const n=sent.length;
  await sample();
  assert.equal(sent.length,n);
  row.jitter=0;
  for(let i=0;i<4;i++)await sample();
  assert.equal(sent.at(-1)[1],false);
  const events=[];
  const d={pendingPoint:null,pointBudget:fast?0:256,
    dc:{readyState:'open',bufferedAmount:50,send:x=>events.push(JSON.parse(x))}};
  runInNewContext(section('function send(event)'),d);
  for(let i=0;i<100;i++)d.send(['point',i/100,0]);
  for(const op of ['down','move','move','release','text','keys'])d.send([op,1]);
  assert.deepEqual(events.slice(-7).map(e=>e[0]),['point','down','move','move','release','text','keys']);
  assert.equal(events.at(-7)[1],.99);
  assert.equal(events.length,fast?7:106);
}
console.log('feedback cadence, recovery, counter reset, paths and input ordering passed');

const touch=readFileSync(new URL('../android/app/src/main/assets/touch.js', import.meta.url),'utf8');
const view={surface:{clientWidth:800,clientHeight:360}, video:{style:{}},
  x:0,y:0,zoom:1,drawPointer(){},position(u,v){view.last=[u,v]},
  clamp:(v,l,h)=>Math.max(l,Math.min(h,v))};
view.video.getBoundingClientRect=()=>({left:view.x,top:view.y,width:view.w,height:view.h});
runInNewContext(touch.slice(touch.indexOf('function layout()'),touch.indexOf('function fit()'))+
  touch.slice(touch.indexOf('function point('),touch.indexOf('let gesture')),view);
for (const zoom of [1,1.5,2]) {
  for (const h of [1080,720,1080]) {
    view.zoom=zoom;
    Object.assign(view.video,{videoWidth:h*16/9,videoHeight:h});
    view.layout();
    for (const [u,v] of [[0,0],[1,0],[.5,.5],[0,1],[1,1]]) {
      view.x=u*(800-view.w);view.y=v*(360-view.h);view.layout();
      assert(view.point({clientX:view.x+u*view.w,clientY:view.y+v*view.h}));
      assert.deepEqual(view.last,[u,v]);
    }
  }
}
console.log("zoom and resolution coordinate mapping passed");
