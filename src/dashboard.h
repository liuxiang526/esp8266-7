#pragma once
static const char dashboard[] PROGMEM = R"HTML(<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>室内温湿度</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#edf3f0;color:#183d37;font:15px system-ui,sans-serif}main{width:min(94%,660px);margin:6vh auto}header,footer,.row{display:flex;align-items:center;justify-content:space-between;gap:12px}header{font-size:13px;letter-spacing:1px}#status{background:#dae7e2;border-radius:22px;padding:7px 12px}h1{font-size:30px;margin:24px 0 18px}article,section{border-radius:22px;padding:clamp(14px,4vw,26px);background:white}article{flex:1;min-width:0}article:first-child{background:#fff1df;color:#a54a17}article+article{background:#dceffc;color:#146590}strong{display:block;font-size:clamp(32px,9vw,60px);letter-spacing:-1px;margin-top:12px;font-variant-numeric:tabular-nums}small{font-size:17px;font-weight:500}section{margin:16px 0}h2{font-size:18px;margin:0}span,footer{font-size:13px;color:#52716b}canvas{width:100%;height:230px;display:block;margin:16px 0}i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px}footer{flex-wrap:wrap}#note{line-height:1.7}
</style>
<main>
<header><b>DHT11 &nbsp; / &nbsp; ESP8266</b><div id="status">正在连接</div></header>
<h1>室内温湿度</h1>
<div class="row">
<article>温度<strong><b id="t">--</b><small> °C</small></strong></article>
<article>相对湿度<strong><b id="h">--</b><small> %</small></strong></article>
</div>
<section>
<div class="row"><h2>变化趋势</h2><span>最近 2 分钟</span></div>
<canvas id="plot" aria-label="温度与相对湿度随时间变化"></canvas>
<footer><span><i style="background:#d96a24"></i>温度 °C（左轴）</span><span><i style="background:#1685bc"></i>湿度 %（右轴）</span></footer>
</section>
<footer><span id="note">等待首次采样</span><span>每 2 秒刷新</span></footer>
</main>
<script>
const el=id=>document.getElementById(id),c=el('plot'),g=c.getContext('2d');
let points=[],last=null;
function draw(){
 const w=c.clientWidth,r=window.devicePixelRatio||1,now=Date.now();
 c.width=w*r;c.height=230*r;g.scale(r,r);
 points=points.filter(p=>now-p.time<=120000);
 g.font='12px sans-serif';g.fillStyle='#52716b';g.textAlign='center';
 for(let i=0;i<=5;i++){
  let y=12+i*37;g.fillStyle='#e8eeeb';g.fillRect(30,y,w-60,1);
  g.fillStyle='#a54a17';g.fillText(50-i*10,12,y+4);
  g.fillStyle='#146590';g.fillText(100-i*20,w-13,y+4);
 }
 g.fillStyle='#52716b';g.fillText('2 分钟前',31,222);g.fillText('1 分钟前',w/2,222);g.fillText('现在',w-30,222);
 for(const [key,max,color] of [['t',50,'#d96a24'],['h',100,'#1685bc']]){
  g.strokeStyle=g.fillStyle=color;g.lineWidth=2.5;g.beginPath();
  let prev=0,x,y;
  for(const p of points){
   x=w-30-(now-p.time)/120000*(w-60);y=197-p[key]/max*185;
   if(p.time-prev>5000)g.moveTo(x,y);else g.lineTo(x,y);
   prev=p.time;
  }
  g.stroke();if(points.length){g.beginPath();g.arc(x,y,4,0,Math.PI*2);g.fill()}
 }
}
async function poll(){
 const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),1800);
 let p;
 try{const res=await fetch('/data',{cache:'no-store',signal:ctrl.signal});if(res.ok)p=await res.json()}catch(e){}finally{clearTimeout(timer)}
 if(p && p.state==='ok' && Number.isFinite(p.t) && Number.isFinite(p.h)){
  el('status').textContent='● 在线';el('t').textContent=p.t.toFixed(1);el('h').textContent=p.h.toFixed(1);
  if(last!==p.id){last=p.id;points.push({...p,time:Date.now()});el('note').textContent='更新于 '+new Date().toLocaleTimeString('zh-CN',{hour12:false})}
 }else{
  el('t').textContent=el('h').textContent='--';
  el('status').textContent=p?'等待采样':'连接中断';
  el('note').textContent=!p?'请连接 DHT11-8266 热点':p.state==='starting'?'传感器启动中':'读取失败，请检查 D2 和供电';
 }
 draw()
}
window.onresize=draw;draw();poll();setInterval(poll,2000);
</script></html>)HTML";
