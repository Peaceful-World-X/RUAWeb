const {chromium}=require('playwright'),fs=require('fs');
const port=+process.argv[2],dir='output/playwright/'+port;
fs.mkdirSync(dir,{recursive:true});
const report=(obj)=>{console.log(JSON.stringify(obj));fs.appendFileSync(dir+'/report.jsonl',JSON.stringify(obj)+'\n')};
(async()=>{
const b=await chromium.launch({executablePath:process.env.BIN||undefined,args:['--disable-background-timer-throttling']});
const p=await b.newPage({viewport:{width:1500,height:1000}});
p.on('pageerror',e=>console.log(e.message));
await p.goto('http://127.0.0.1:'+port);
const wait=async(fn,v,ms=540000)=>p.waitForFunction(fn,v,{timeout:ms});
const click=async sel=>p.locator(sel).first().click({timeout:10000});
const idle=async()=>wait(()=>connected&&!busy&&(fatal||current&&waiting===null));
const state=async()=>p.evaluate(()=>({id:episode,task:current?.task,step:current?.step,limit:current?.limit,score:current?.score,end:current?.end,cmd:current?.commands,arms:current?.arms,instruction:current?.instruction,detail:!!current?.detail,last,images:all('.screens canvas').map(c=>c.toDataURL('image/jpeg').length),fatal}));
const capture=async name=>p.screenshot({path:dir+'/'+name+'.png',fullPage:true});
await wait(()=>connected&&(!config||current||fatal));
const tasks=await p.evaluate(()=>tasks.map(t=>t.id));
async function open(id,standard=false){
 if(await p.evaluate(()=>busy))await idle()
 const ep=await p.evaluate(()=>episode);
 if(!await p.locator('#picker').isVisible())await click('#pick');
 await click('[data-task="'+id+'"]');
 await p.selectOption('#standard',standard?'yes':'no');await click('#open');
 await wait(old=>episode!==old,ep,10000);await idle();
}
async function finish(){
 await wait(()=>fatal||(!busy&&waiting===null&&last),null,120000);
 const r=await state();if(r.fatal||r.last?.type==='error')throw Error(JSON.stringify(r.last));
 return r;
}
async function smoke(i){
 const task=tasks[i-1],start=Date.now();
 await open(task);
 const first=await state();
 if(first.fatal||first.task!==task||!first.instruction||first.step!==0||!first.detail||first.images.some(n=>n<5000)||!Object.values(first.arms).every(a=>a.joints.length===6&&a.pose.length===6))throw Error('初始观测异常 '+JSON.stringify(first.last));
 await capture(task);
 await click('[data-jog="Z+"]');
 const next=await finish();
 if(next.step<=0||next.cmd!==1||next.last.missed||Math.abs(next.arms.left.pose[2]-first.arms.left.pose[2]-10)>3||next.images.some(n=>n<5000))throw Error('移动异常 '+JSON.stringify(next.last));
 await click('#reset');await wait(old=>episode!==old,next.id,10000);await idle();
 const reset=await state();
 if(reset.step!==0||reset.cmd!==0||reset.task!==task)throw Error('重置异常 '+JSON.stringify(reset.last));
 report({i,task,seconds:(Date.now()-start)/1000,first,next,reset,pass:true});
}
if(process.argv[3]==='shot'){await idle();await capture('test');console.log(await state())}
else if(process.argv[3]==='script'){await require('./'+process.argv[4])({p,open,click,wait,state,finish,idle,capture,dir,report})}
else for(const i of process.argv.slice(3).map(Number)){
 try{console.log(new Date().toISOString(),'starting',i);await smoke(i)}
 catch(e){report({i,task:tasks[i-1],pass:false,reason:e.message.slice(0,420)});await capture('error'+i);await p.waitForTimeout(3500);await p.reload();await wait(()=>connected&&(!config||current||fatal))}
}
await b.close()
})().catch(e=>{console.error(e);process.exit(1)})
