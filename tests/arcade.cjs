// Exercise the shipped frame loop with a recording canvas and synthetic input.
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const source = fs.readFileSync("web/app.js", "utf8");
const loop = source.slice(source.indexOf("function startDemo()"), source.indexOf("(async () => {", source.indexOf("function startDemo()")));
let frame, score, left, right, ball, focused = true;
const draw = {
  fillRect(x,y) { if (x===14) left=y; if (x===534) right=y; },
  fillText(t) {score=t;}, arc(x,y) {ball=[x,y];},
  setLineDash(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, fill(){}
};
const env = {hideMenuPointer(){},demo:null, keys:new Set(), pads:()=>[], document:{hasFocus:()=>focused},
  openModal(){}, $:()=>({getContext:()=>draw}), requestAnimationFrame(fn){frame=fn;}};
vm.runInNewContext(loop+"\nstartDemo()",env);
let time=0;
function advance(n) {while(n--) frame(time+=16.67);}
env.keys.add("ArrowUp"); env.keys.add("w");
advance(30); assert.equal(left,0); assert.equal(right,0);
advance(55); assert.match(score,/^1\s+:\s+0$/);
const hold=ball; env.demo.paused=true; advance(20); assert.equal(score,"Paused"); assert.equal(hold,ball);
env.demo.paused=false; focused=false; advance(10); assert.equal(hold,ball);
env.keys.clear(); focused=true;
env.pads=()=>[{axes:[0,1],buttons:[]},{axes:[0,1],buttons:[]}];
advance(55); assert.equal(left,250); assert.equal(right,250);
advance(600); assert.notEqual(ball,hold);
console.log("Arcade PASS, keyboard, scoring, pause, lost focus, two gamepads, final score",score);
