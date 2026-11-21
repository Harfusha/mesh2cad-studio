(()=>{
'use strict';
const MAX_BYTES=100_000_000,MAX_POINTS=5000;
function fail(code){throw new Error(`DEVIATION_HEATMAP_${code}`)}
function parseDeviationPly(input){
 const bytes=input instanceof Uint8Array?input:new Uint8Array(input);
 if(bytes.byteLength>MAX_BYTES)fail('SIZE');
 const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(!/^ply\r?\nformat ascii 1\.0/m.test(text.slice(0,256)))fail('FORMAT');
 const end=text.indexOf('end_header');
 if(end<0)fail('HEADER');
 const header=text.slice(0,end).split(/\r?\n/);
 if(!header.includes('format ascii 1.0'))fail('FORMAT');
 const vertexLines=header.filter(line=>/^element vertex \d+$/.test(line)),vertexLine=vertexLines[0];
 const count=Number(vertexLine?.split(' ')[2]);
 const properties=header.filter(line=>line.startsWith('property '));
 if(!Number.isSafeInteger(count)||count<1||vertexLines.length!==1||properties.join('|')!==['property float x','property float y','property float z','property uchar red','property uchar green','property uchar blue'].join('|'))fail('VERTEX');
 let cursor=end+10;if(text[cursor]==='\r')cursor++;if(text[cursor]==='\n')cursor++;
 const sampleCount=Math.min(count,MAX_POINTS),points=[],groups=Array.from({length:5},()=>[]),rawEntries=[];let sample=0,target=0;
 for(let index=0;index<count;index++){
  const lineEnd=text.indexOf('\n',cursor),stop=lineEnd<0?text.length:lineEnd;
  if(cursor>=text.length)fail('VERTEX');
  if(index!==target){cursor=stop+1;continue;}
  const values=text.slice(cursor,stop).trim().split(/\s+/).map(Number);
  if(values.length<6||!values.slice(0,6).every(Number.isFinite)||values.slice(3,6).some(v=>v<0||v>255||!Number.isInteger(v)))fail('VERTEX');
  const point=values.slice(0,3),[red,,blue]=values.slice(3,6).map(value=>value/255);
  // shortcut: colors give approximate 0..0.2 mm bins; switch to scalar PLY deviations when the export adds them.
  const normalized=red>=0.999?1:red>0?(red+0.5)/2:Math.max(0,(0.5-blue)/2);
  const devMm=(normalized-0.5)*0.4;
  const bin=Math.min(4,Math.floor(normalized*5));
  points.push(point);groups[bin].push(point);rawEntries.push({point,devMm,normalized});sample++;target=Math.floor(sample*count/sampleCount);cursor=stop+1;
 }
 return {points,groups,totalCount:count,maxDeviationMm:0.2,rawEntries};
}
function rebinDeviation(heatmap,toleranceMm){
 if(!heatmap||!Array.isArray(heatmap.rawEntries))return heatmap;
 const tol=Math.max(0.001,Number(toleranceMm)||0.05);
 const groups=Array.from({length:5},()=>[]);
 for(let i=0;i<heatmap.rawEntries.length;i++){
  const {point,devMm}=heatmap.rawEntries[i];
  let bin=2;
  if(devMm<-tol*1.5)bin=0;
  else if(devMm<-tol*0.5)bin=1;
  else if(devMm>tol*1.5)bin=4;
  else if(devMm>tol*0.5)bin=3;
  groups[bin].push(point);
 }
 return {...heatmap,groups,activeToleranceMm:tol};
}
const api={parseDeviationPly,rebinDeviation};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
if(typeof window!=='undefined')window.Scan2CADDeviationHeatmap=api;
})();
