// Clock mode: San Francisco and New York City side by side, drawn like railway travel posters.
// Each sky follows the real sun and weather there. sign.html decides when it shows; drawCities() draws it.
const Cities = (() => {
const CITIES = [
  { id: "sf", name: "San Francisco", tz: "America/Los_Angeles", lat: 37.77, lon: -122.42 },
  { id: "ny", name: "New York City", tz: "America/New_York", lat: 40.71, lon: -73.96 },
];
// Colours by the sun's height in degrees: five sky bands (outermost first), then far, middle
// and near ground, water, lit windows, sun or moon. Heights in between are blended.
const K=[
 [-14,['#0f1a35','#142344','#1b2e55','#253b66','#334b78'],'#1b2a4c','#121d39','#0a1228','#101c38','#ffcf6b','#f3e6cc'],
 [-9, ['#141f42','#20295a','#383667','#604671','#8c5a70'],'#2b2c55','#1a2145','#0e1530','#1d2549','#ffcf6b','#f3e6cc'],
 [-4, ['#1f2f61','#443f7a','#874e80','#c9667a','#ee9168'],'#4d3d6a','#2c2a55','#171a3a','#3d3763','#ffcf6b','#ffe2b8'],
 [0,  ['#29457c','#625b93','#b1637f','#e97f5c','#fbb35a'],'#7a4d74','#3f335f','#20203f','#67486b','#ffd27a','#fff0c4'],
 [4,  ['#2b5a8e','#5f7099','#b87c7f','#ea985f','#fdc768'],'#8f6a7c','#4a4768','#262b48','#7a6478','#ffd98a','#fff4cf'],
 [10, ['#2468a0','#4480ad','#7d9cb0','#c4b596','#f3d796'],'#7f8c9e','#435f7c','#223c57','#4a7088','#d9dccb','#fff5d6'],
 [22, ['#1c6e94','#2f83a5','#4e9bb5','#7fb8c4','#b9d6cf'],'#6f9fa5','#3f7280','#1f4656','#2c6a80','#cfe4dd','#fff3cf']];
const hx=h=>[1,3,5].map(i=>parseInt(h.substr(i,2),16));
const mix=(a,b,k)=>'#'+hx(a).map((v,i)=>Math.round(v+(hx(b)[i]-v)*k).toString(16).padStart(2,'0')).join('');
function pal(a){a=Math.max(-14,Math.min(22,a));let i=0;while(i<K.length-2&&a>K[i+1][0])i++;const A=K[i],B=K[i+1],k=(a-A[0])/(B[0]-A[0]);
 const m=j=>mix(A[j],B[j],k);return{sky:A[1].map((c,j)=>mix(c,B[1][j],k)),far:m(2),mid:m(3),near:m(4),water:m(5),win:m(6),sun:m(7)}}
const R=Math.PI/180;
// The sun's height above the horizon, in degrees (within about a degree).
function sun(ms,lat,lon){const d=ms/864e5-10957.5,g=(357.529+.98560028*d)*R,q=280.459+.98564736*d,L=(q+1.915*Math.sin(g)+.02*Math.sin(2*g))*R,e=23.439*R;
 const ra=Math.atan2(Math.cos(e)*Math.sin(L),Math.cos(L)),dec=Math.asin(Math.sin(e)*Math.sin(L)),H=(280.4606+360.98564737*d+lon)*R-ra;
 return Math.asin(Math.sin(lat*R)*Math.sin(dec)+Math.cos(lat*R)*Math.cos(dec)*Math.cos(H))/R}
// Repeatable "random" numbers, so the skyline is the same every time it's drawn.
function rnd(s){return()=>(s=(s*16807)%2147483647)/2147483647}
const rect=(x,y,w,h,f)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${f}"/>`;
const poly=(p,f)=>`<path d="${p}" fill="${f}"/>`;
function windows(r,x,y,w,h,f,p){let o='';for(let j=y+7;j<h-6;j+=9)for(let i=x+5;i<x+w-5;i+=7)if(r()<p)o+=rect(i,j,3,4.5,f);return o}
// Midtown Manhattan as seen from Domino Park in Williamsburg, looking north-west. Bearings, widths
// and heights are the real ones (NYC building footprints survey, plus published heights and
// setbacks for the landmarks), with heights stretched 1.8 times. Left to right: Empire State,
// Bank of America, One Vanderbilt, MetLife, Chrysler (in front of 270 Park), 432 Park, Citigroup, UN.
// back and front list single buildings, far to near, as x, width, height, shade.
const MIDTOWN = {
  back: [0,512,48,0,269,15,101,1,290,9,108,1,273,13,87,0,433,5,82,0,278,16,76,1,0,20,68,0,434,10,66,1,156,18,79,1,33,13,74,1,494,7,58,1,461,29,95,0,215,25,91,1,265,29,71,0,133,24,71,0,243,34,104,1,501,11,86,0,467,21,74,1,53,25,94,1,188,13,85,1,401,10,90,1,305,13,75,1,457,29,56,1,126,19,96,1,449,9,60,0,103,14,90,1,409,18,84,0,501,9,48,1,161,17,74,0,481,8,56,1,378,14,80,1,439,17,52,1,492,10,45,0,109,11,70,0,266,15,64,0,126,13,85,0,276,9,64,1,79,17,69,1,45,10,73,0,133,17,86,1,484,12,45,1,351,31,84,0,390,9,106,0,249,14,60,0,171,20,87,0,118,14,60,1,182,14,45,1,288,20,99,1,396,14,73,1,238,12,58,1,213,11,126,0,472,12,50,0,109,14,57,0,60,13,48,0,84,18,63,0,417,5,54,1,0,10,77,1,277,21,39,0,332,29,96,1,387,11,78,0,46,8,41,1,196,16,100,0,95,15,62,1,49,8,37,0,276,10,44,1,445,8,43,0,401,13,66,1,51,14,44,1,272,10,48,0,321,29,87,0,238,19,43,0,142,7,51,0,292,29,70,1,68,11,36,1,394,11,65,0,137,10,42,1,436,10,48,0,96,12,68,0,461,11,29,0,201,13,66,1,154,10,57,1,253,21,55,1,226,19,74,1,145,8,40,0,347,21,54,1,315,25,48,1,432,10,31,1,390,18,48,0,135,7,52,0,125,8,37,0,361,20,62,1,150,11,32,1,129,6,43,1,445,12,29,1,189,13,51,0,76,17,46,0,104,7,39,1,130,8,38,0,87,8,60,1,54,14,51,0,185,10,55,0,380,12,64,0,119,6,39,1,1,10,35,0,207,23,81,0,451,12,44,0,398,7,47,1,110,6,38,0,91,10,39,0,192,5,49,1,347,10,39,1,156,17,69,1,421,14,92,0,6,40,49,0,505,7,42,0,329,9,43,0,97,6,35,1,203,8,46,0,387,10,48,1,113,7,36,1,486,7,48,0,230,13,51,0,98,8,31,0,195,8,41,1,353,17,51,0,61,8,41,1,410,8,58,0,468,13,78,1,324,9,39,0,207,10,56,1,225,7,35,1,0,4,47,1,73,10,38,1],
  far: "M261.8 512V418.1H262.8V374.5H264V359.4H270.2V374.5H271.5V418.1H272.4V512ZM313.5 512L313.5 428L314.6 428L314.6 404.5L315.7 404.5L315.7 386.1L316.9 386.1L316.9 372.7L318 372.7L318 366L318.9 366L318.9 512ZM290 512L291.2 447.8L295.6 397.9L297.2 397.9L300.9 451.3L301.7 512ZM301.9 512V462.8H304V423.9H306V389.2H308.1V362.6H310.4V339H319.2V362.6H321.5V389.2H323.6V423.9H325.6V462.8H327.7V512ZM59.6 436L60.2 390.9L60.4 390.9L60.9 436Z",
  landmarks: "M50.8 512V501.7H53.8V474.4H56.4V461.3H58.3V387.8H59.5V371.4H60.8V362.1H64.9V355.5H65.9V339.7H66.6V333.6H68.4V339.7H69.1V355.5H70.2V362.1H74.3V371.4H75.6V387.8H76.8V461.3H78.6V474.4H81.2V501.7H84.3V512ZM66.9 336.4L67.4 304.8L67.7 304.8L68.2 336.4ZM300.4 512V480.1H303V459.6H305V415.5H316.8V459.6H318.8V480.1H321.4V512ZM305 416L305 409.1L305.7 401.9L306.9 395.5L308.5 390.5L309.8 386L310.4 381.4L310.8 366.9L311.1 366.9L311.4 381.4L312.1 386L313.3 390.5L314.9 395.5L316.2 401.9L316.8 409.1L316.8 416ZM240.3 512L240.8 464.2L242.7 381.7L244 368.7L244 356.6L247.4 350.6L247.4 341.9L250.1 338.5L250.3 326.8L250.8 326.8L251.1 339.3L254.2 344.5L254.2 360.1L257.4 365.2L258.1 381.7L260.3 464.2L260.8 512ZM139 512L139 444.3L141.3 407.7L146.2 397.4L146.4 366.5L146.8 366.5L147.1 399L150.7 407.7L152.5 404.6L157.4 412.5L159.6 452.3L159.6 512ZM276 512V495.6H278V405.8H300.8V495.6H302.8V512ZM397.7 512V358.1H405.6V512ZM426.9 512L426.9 419.7L440.6 403.9L441.3 403.9L441.3 512ZM45.7 512V378.6H52.6V512Z",
  front: [0,512,34,0,485,7,30,2,417,7,66,2,228,24,100,3,180,15,96,3,157,10,93,1,471,11,121,2,499,13,59,2,205,12,81,3,222,23,76,1,116,14,93,3,270,20,94,3,184,16,61,2,210,22,83,0,451,15,84,0,249,19,98,0,425,19,76,3,445,11,61,3,436,16,79,1,422,16,34,3,306,22,82,2,280,16,89,0,98,9,76,0,418,13,48,0,52,11,67,0,460,17,82,3,405,13,48,3,19,9,108,3,297,23,87,0,394,16,51,1,26,16,96,0,142,21,92,3,380,17,78,2,107,18,68,1,51,9,67,2,33,12,109,2,220,16,70,3,331,32,86,3,59,12,48,3,24,14,82,0,50,9,47,0,380,19,69,3,0,19,86,1,365,17,57,0,171,12,68,0,350,17,95,1,358,16,84,3,28,15,51,3,338,27,59,0,67,11,81,0,312,34,69,2,294,36,50,0,0,17,52,3,276,50,64,3,311,13,51,0,0,6,51,1,23,11,51,1,244,45,38,0,103,25,64,3,241,32,59,2,38,20,52,1,80,24,41,3,275,24,61,2,4,28,46,3,104,11,61,1,63,23,58,1,39,16,56,3,115,24,41,0,201,35,59,0,304,15,72,2,102,14,46,2,68,22,54,3,81,17,49,1,295,19,86,0,165,79,43,3,127,68,62,1,251,18,84,0,289,20,84,3],
  crown: "M306.3 414.6Q310.9 400.6 315.5 414.6M307 407.3Q310.9 393.3 314.8 407.3M308.1 400.5Q310.9 386.5 313.7 400.5",
  windows: "M61 396h2.4v3.8h-2.4zM61 412h2.4v3.8h-2.4zM64.6 404h2.4v3.8h-2.4zM64.6 420h2.4v3.8h-2.4zM68.1 412h2.4v3.8h-2.4zM71.6 420h2.4v3.8h-2.4zM63.7 369h2.4v3.8h-2.4zM63.7 377h2.4v3.8h-2.4zM63.7 385h2.4v3.8h-2.4zM66.3 369h2.4v3.8h-2.4zM66.3 377h2.4v3.8h-2.4zM66.3 385h2.4v3.8h-2.4zM69 377h2.4v3.8h-2.4zM249.6 387h2.4v3.8h-2.4zM249.6 395h2.4v3.8h-2.4zM249.6 403h2.4v3.8h-2.4zM253.8 387h2.4v3.8h-2.4zM253.8 395h2.4v3.8h-2.4zM400.4 373h2.4v3.8h-2.4zM400.4 389h2.4v3.8h-2.4zM400.4 405h2.4v3.8h-2.4zM400.4 413h2.4v3.8h-2.4zM400.4 421h2.4v3.8h-2.4zM400.4 453h2.4v3.8h-2.4zM432.9 427h2.4v3.8h-2.4zM295.7 414h2.4v3.8h-2.4zM48 395h2.4v3.8h-2.4zM48 427h2.4v3.8h-2.4zM494.8 499h2.4v3.8h-2.4zM487.6 487h1.8v3h-1.8zM487.6 501h1.8v3h-1.8zM236.5 417h2v5.4h-2zM188.8 421h2.4v3.8h-2.4zM188.8 429h2.4v3.8h-2.4zM474.7 402h3.6v2.2h-3.6zM474.7 408h3.6v2.2h-3.6zM502 478h2v5.4h-2zM502 488h2v5.4h-2zM507 478h2v5.4h-2zM507 488h2v5.4h-2zM507 498h2v5.4h-2zM121.2 424h3.6v2.2h-3.6zM121.2 436h3.6v2.2h-3.6zM274 423h2v5.4h-2zM214.1 448h1.8v3h-1.8zM222.1 434h1.8v3h-1.8zM226.1 434h1.8v3h-1.8zM453.7 445h3.6v2.2h-3.6zM252.5 419h2v5.4h-2zM428.3 449h2.4v3.8h-2.4zM439.2 438h3.6v2.2h-3.6zM439.2 468h3.6v2.2h-3.6zM439.2 504h3.6v2.2h-3.6zM445.2 444h3.6v2.2h-3.6zM445.2 450h3.6v2.2h-3.6zM445.2 474h3.6v2.2h-3.6zM445.2 486h3.6v2.2h-3.6zM445.2 492h3.6v2.2h-3.6zM445.2 504h3.6v2.2h-3.6zM320.8 435h2.4v3.8h-2.4zM283.1 442h1.8v3h-1.8zM100.7 441h3.6v2.2h-3.6zM421 469h2v5.4h-2zM421 489h2v5.4h-2zM421 499h2v5.4h-2zM463.6 456h1.8v3h-1.8zM463.6 463h1.8v3h-1.8zM463.6 491h1.8v3h-1.8zM463.6 498h1.8v3h-1.8zM463.6 505h1.8v3h-1.8zM467.6 435h1.8v3h-1.8zM467.6 456h1.8v3h-1.8zM467.6 498h1.8v3h-1.8zM471.6 442h1.8v3h-1.8zM471.6 449h1.8v3h-1.8zM471.6 498h1.8v3h-1.8zM22.5 419h2v5.4h-2zM314.8 430h2.4v3.8h-2.4zM401.1 480h1.8v3h-1.8zM401.1 494h1.8v3h-1.8zM405.1 473h1.8v3h-1.8zM405.1 480h1.8v3h-1.8zM146.5 425h2v5.4h-2zM146.5 435h2v5.4h-2zM27.5 455h2v5.4h-2zM32.5 455h2v5.4h-2zM382.6 448h1.8v3h-1.8zM386.6 448h1.8v3h-1.8zM386.6 462h1.8v3h-1.8zM386.6 476h1.8v3h-1.8zM386.6 483h1.8v3h-1.8zM386.6 490h1.8v3h-1.8zM390.6 448h1.8v3h-1.8zM390.6 455h1.8v3h-1.8zM390.6 483h1.8v3h-1.8zM390.6 490h1.8v3h-1.8zM390.6 497h1.8v3h-1.8zM390.6 504h1.8v3h-1.8zM394.6 448h1.8v3h-1.8zM394.6 469h1.8v3h-1.8zM394.6 476h1.8v3h-1.8zM394.6 483h1.8v3h-1.8zM394.6 490h1.8v3h-1.8zM394.6 504h1.8v3h-1.8zM4.7 449h3.6v2.2h-3.6zM10.7 437h3.6v2.2h-3.6zM375 460h2v5.4h-2zM375 470h2v5.4h-2zM375 500h2v5.4h-2zM353.6 436h1.8v3h-1.8zM357.6 422h1.8v3h-1.8zM361.6 422h1.8v3h-1.8zM367.2 445h3.6v2.2h-3.6zM367.2 451h3.6v2.2h-3.6zM367.2 457h3.6v2.2h-3.6zM367.2 463h3.6v2.2h-3.6zM367.2 493h3.6v2.2h-3.6zM367.2 505h3.6v2.2h-3.6zM347.8 466h2.4v3.8h-2.4zM347.8 498h2.4v3.8h-2.4zM352.8 458h2.4v3.8h-2.4zM352.8 474h2.4v3.8h-2.4zM357.8 474h2.4v3.8h-2.4zM357.8 490h2.4v3.8h-2.4zM69.6 436h1.8v3h-1.8zM69.6 450h1.8v3h-1.8zM73.6 450h1.8v3h-1.8zM327.2 454h3.6v2.2h-3.6zM333.2 448h3.6v2.2h-3.6zM333.2 454h3.6v2.2h-3.6zM333.2 460h3.6v2.2h-3.6zM333.2 478h3.6v2.2h-3.6zM333.2 490h3.6v2.2h-3.6zM339.2 466h3.6v2.2h-3.6zM339.2 484h3.6v2.2h-3.6zM339.2 502h3.6v2.2h-3.6zM119.7 459h3.6v2.2h-3.6zM246 458h2v5.4h-2zM246 468h2v5.4h-2zM246 488h2v5.4h-2zM246 498h2v5.4h-2zM99.1 490h1.8v3h-1.8zM99.1 497h1.8v3h-1.8zM279.2 456h3.6v2.2h-3.6zM279.2 480h3.6v2.2h-3.6zM279.2 492h3.6v2.2h-3.6zM279.2 498h3.6v2.2h-3.6zM279.2 504h3.6v2.2h-3.6zM7 491h2v5.4h-2zM12 491h2v5.4h-2zM12 501h2v5.4h-2zM17 471h2v5.4h-2zM17 481h2v5.4h-2zM17 501h2v5.4h-2zM27 491h2v5.4h-2zM27 501h2v5.4h-2zM108.3 456h2.4v3.8h-2.4zM42.2 461h3.6v2.2h-3.6zM42.2 503h3.6v2.2h-3.6zM48.2 461h3.6v2.2h-3.6zM48.2 467h3.6v2.2h-3.6zM48.2 479h3.6v2.2h-3.6zM118.5 486h2v5.4h-2zM123.5 496h2v5.4h-2zM209.8 458h2.4v3.8h-2.4zM107.2 477h3.6v2.2h-3.6zM107.2 495h3.6v2.2h-3.6zM107.2 501h3.6v2.2h-3.6zM73 463h2v5.4h-2zM73 493h2v5.4h-2zM78 463h2v5.4h-2zM78 483h2v5.4h-2zM78 503h2v5.4h-2zM85.8 500h2.4v3.8h-2.4zM90.8 500h2.4v3.8h-2.4zM199.7 480h3.6v2.2h-3.6zM199.7 492h3.6v2.2h-3.6zM205.7 474h3.6v2.2h-3.6zM205.7 486h3.6v2.2h-3.6zM205.7 492h3.6v2.2h-3.6zM205.7 498h3.6v2.2h-3.6zM211.7 486h3.6v2.2h-3.6zM217.7 486h3.6v2.2h-3.6zM217.7 492h3.6v2.2h-3.6zM217.7 504h3.6v2.2h-3.6zM223.7 486h3.6v2.2h-3.6zM223.7 498h3.6v2.2h-3.6zM229.7 474h3.6v2.2h-3.6zM229.7 486h3.6v2.2h-3.6zM229.7 498h3.6v2.2h-3.6zM140 465h2v5.4h-2zM140 475h2v5.4h-2zM145 475h2v5.4h-2zM145 495h2v5.4h-2zM145 505h2v5.4h-2zM150 475h2v5.4h-2zM150 485h2v5.4h-2zM155 455h2v5.4h-2zM155 465h2v5.4h-2zM155 475h2v5.4h-2zM155 485h2v5.4h-2zM155 495h2v5.4h-2zM160 505h2v5.4h-2zM165 485h2v5.4h-2zM165 505h2v5.4h-2zM170 475h2v5.4h-2zM170 485h2v5.4h-2zM170 495h2v5.4h-2zM170 505h2v5.4h-2zM175 455h2v5.4h-2zM175 485h2v5.4h-2zM175 495h2v5.4h-2zM180 455h2v5.4h-2zM180 465h2v5.4h-2zM180 485h2v5.4h-2zM185 475h2v5.4h-2zM185 485h2v5.4h-2zM190 455h2v5.4h-2zM190 475h2v5.4h-2zM190 495h2v5.4h-2zM253.8 441h2.4v3.8h-2.4zM253.8 457h2.4v3.8h-2.4zM253.8 473h2.4v3.8h-2.4zM253.8 481h2.4v3.8h-2.4zM253.8 497h2.4v3.8h-2.4zM258.8 449h2.4v3.8h-2.4zM258.8 481h2.4v3.8h-2.4zM258.8 489h2.4v3.8h-2.4zM258.8 497h2.4v3.8h-2.4zM263.8 433h2.4v3.8h-2.4zM263.8 441h2.4v3.8h-2.4zM263.8 449h2.4v3.8h-2.4zM263.8 473h2.4v3.8h-2.4zM263.8 505h2.4v3.8h-2.4zM292.1 433h1.8v3h-1.8zM292.1 454h1.8v3h-1.8zM292.1 468h1.8v3h-1.8zM292.1 503h1.8v3h-1.8zM296.1 440h1.8v3h-1.8zM296.1 447h1.8v3h-1.8zM296.1 461h1.8v3h-1.8zM296.1 468h1.8v3h-1.8zM296.1 482h1.8v3h-1.8zM296.1 489h1.8v3h-1.8zM296.1 503h1.8v3h-1.8zM300.1 447h1.8v3h-1.8zM300.1 489h1.8v3h-1.8zM304.1 433h1.8v3h-1.8zM304.1 496h1.8v3h-1.8z",
};
function newYork(c, night) {
  const M = MIDTOWN;
  const blocks = (list, shades) => {
    let s = "";
    for (let i = 0; i < list.length; i += 4) s += rect(list[i], 512 - list[i + 2], list[i + 1], list[i + 2], shades[list[i + 3]]);
    return s;
  };
  let o = poly(M.far, mix(c.far, c.sky[3], .35)) + blocks(M.back, [c.far, mix(c.far, c.mid, .4)]) + poly(M.landmarks, c.mid)
    + `<path d="${M.crown}" fill="none" stroke="${mix(c.far, c.lit, night)}" stroke-width="1.5"/>`
    + blocks(M.front, [mix(c.far, c.mid, .6), mix(c.mid, c.near, .15), mix(c.mid, c.near, .5), mix(c.mid, c.near, .9)]);
  if (night > 0) o += `<path d="${M.windows}" fill="${c.lit}" opacity="${night.toFixed(2)}"/>`;
  // the East River, then the park's railing and lamps
  o += rect(0, 512, 512, 88, c.water) + rect(0, 546, 512, 54, c.near) + rect(0, 530, 512, 2.5, c.near);
  for (let x = 4; x < 512; x += 9) o += rect(x, 531, 1.3, 16, c.near);
  for (const x of [92, 348]) o += rect(x - 1.5, 494, 3, 54, c.near) + rect(x - 7, 491, 14, 3.5, c.near)
    + `<circle cx="${x}" cy="497" r="3.2" fill="${mix(c.near, c.lit, night)}"/>`;
  return o;
}
function sanFrancisco(c,night){let o='';
 o+=poly('M0 470Q60 428 128 444T250 418Q330 380 400 414T512 396V540H0Z',c.far);
 o+=rect(0,500,512,100,c.water);
 const red=mix('#c8452c','#a8412f',night),D=462,T=[138,392],top=286,w=16;
 let cab=[];const f=(x)=>{if(x<T[0]){const k=(T[0]-x)/T[0];return top+(D-8-top)*Math.pow(k,.8)}if(x>T[1]){const k=(x-T[1])/(512-T[1]);return top+(D-8-top)*Math.pow(k,.8)}const k=(x-(T[0]+T[1])/2)/((T[1]-T[0])/2);return D-14-(D-14-top)*(1-k*k)*0-(D-14-top)*k*k};
 for(let x=0;x<=512;x+=4)cab.push(`${x} ${f(x).toFixed(1)}`);
 for(let x=6;x<512;x+=12)o+=`<path d="M${x} ${f(x)}V${D}" stroke="${red}" stroke-width="1.3"/>`;
 o+=`<path d="M${cab.join('L')}" fill="none" stroke="${red}" stroke-width="4"/>`+rect(0,D,512,9,red)+rect(0,D+13,512,2.5,red);
 for(let x=0;x<512;x+=13)o+=`<path d="M${x} ${D+9}l6.5 5l6.5 -5" fill="none" stroke="${red}" stroke-width="1.6"/>`;
 for(const x of T){for(const s of[-w,w-8])o+=rect(x+s,top-6,8,D-top+66,red)+rect(x+s-2,D+8,12,58,red);
  for(const y of[top+2,top+46,top+92,top+138])o+=rect(x-w,y,w*2,11,red);
  o+=poly(`M${x-26} 536V520H${x+26}V536Z`,c.mid);if(night>0)o+=`<circle cx="${x}" cy="${top-9}" r="3" fill="#ff7a5c" opacity="${night}"/>`}
 if(night>0)for(let x=18;x<512;x+=36)o+=`<circle cx="${x}" cy="${D-4}" r="2.2" fill="${c.lit}" opacity="${night}"/>`;
 // fog rolling through, then the near headland
 const fog=c.sky[3];
 o+=`<path d="M-20 508Q30 484 84 500T190 498Q240 480 292 498T408 500Q460 484 540 502V570H-20Z" fill="${fog}" opacity=".55"/>`;
 o+=poly('M0 600V530C80 518 130 548 240 546S400 518 512 524V600Z',c.near);
 return o}
// What each weather description from the sign adds to the scene. grey: how much colour the sky loses.
const WEATHER = {
  "Partly cloudy": { clouds: 2, grey: 0 }, "Cloudy": { clouds: 5, grey: .5 }, "Fog": { clouds: 0, grey: .5, fog: true },
  "Drizzle": { clouds: 5, grey: .5, rain: 45 }, "Rain": { clouds: 5, grey: .6, rain: 120 }, "Showers": { clouds: 4, grey: .45, rain: 80 },
  "Snow": { clouds: 4, grey: .45, snow: 110 }, "Storms": { clouds: 5, grey: .7, rain: 130, bolt: true },
};
const CLOUDS = [[70, 330, 1.05], [392, 300, .95], [250, 356, .8], [492, 372, 1.1], [-6, 392, 1]];
const cloud = (x, y, k, f) => `<path transform="translate(${x} ${y}) scale(${k})" fill="${f}"
  d="M-74 18A15 15 0 0 1 -58 -8A24 24 0 0 1 -16 -22A31 31 0 0 1 38 -12A17 17 0 0 1 72 18Z"/>`;

// 0 to 1 as x goes from a to b, so lights, stars and clouds change gradually at dusk and dawn.
const fade = (x, a, b) => Math.max(0, Math.min(1, (x - a) / (b - a)));

function picture(id, sunHeight, weather) {
  const wx = WEATHER[weather] || { clouds: 0, grey: 0 };
  const c = pal(sunHeight), dark = fade(sunHeight, 4, -5), stars = fade(sunHeight, -5, -10), r = rnd(id === "ny" ? 9 : 31);
  if (wx.grey) {
    const cloudy = mix("#8296a0", "#2b3448", dark);
    c.sky = c.sky.map(v => mix(v, cloudy, wx.grey));
    for (const k of ["far", "mid", "water"]) c[k] = mix(c[k], mix("#5b6f7b", "#1a2233", dark), wx.grey * .6);
  }
  const cx = id === "ny" ? 178 : 265;
  let s = `<svg aria-hidden="true" viewBox="0 0 512 600" preserveAspectRatio="xMidYMax slice">${rect(0, 0, 512, 600, c.sky[0])}`;
  [410, 315, 225, 140].forEach((size, i) => s += `<circle cx="${cx}" cy="480" r="${size}" fill="${c.sky[i + 1]}"/>`);
  if (!wx.grey) {   // sun, moon and stars are hidden by a covered sky
    if (sunHeight > -7) {   // sinks behind the hills and buildings
      const y = sunHeight < 0 ? 430 - sunHeight * 14 : 430 - Math.min(1, sunHeight / 40) * 110;
      s += `<circle cx="${cx - (id === "ny" ? 32 : 0)}" cy="${y.toFixed(1)}" r="38" fill="${c.sun}" opacity="${1 - fade(sunHeight, -3, -7)}"/>`;
    }
    if (stars) {
      s += `<g opacity="${stars.toFixed(2)}">`;
      for (let i = 0; i < 46; i++) s += `<circle cx="${r() * 512}" cy="${r() * 300}" r="${.7 + r() * 1.1}" fill="#f3e6cc" opacity="${.35 + r() * .5}"/>`;
      s += `<path transform="translate(${id === "ny" ? 462 : 300} 316) rotate(28)" d="M-8 -23A24 24 0 1 1 -8 23A25 25 0 0 0 -8 -23Z" fill="${c.sun}"/></g>`;
    }
  }
  const light = mix(c.sky[4], "#fbf1dc", .5 - .4 * dark);
  CLOUDS.slice(0, wx.clouds).forEach(([x, y, k], i) => s += cloud(x, y, k, i % 2 ? mix(light, c.sky[3], .45) : light));
  if (wx.bolt) s += `<path d="M${id === "ny" ? 300 : 262} 322l-22 44h17l-12 42l34 -56h-18l14 -30Z" fill="#ffd76a"/>`;
  const lights = Math.max(dark, wx.grey >= .6 ? .7 : 0);   // on in dark weather too
  c.lit = c.win;
  c.win = mix(c.mid, c.lit, lights);
  s += (id === "ny" ? newYork : sanFrancisco)(c, lights);
  if (wx.fog) for (const [y, h, o] of [[318, 40, .35], [372, 46, .5], [430, 44, .62], [484, 40, .7]])
    s += `<path d="M-10 ${y + 12}Q90 ${y - 10} 200 ${y + 8}T400 ${y + 4}T530 ${y + 10}V${y + h}Q400 ${y + h + 14} 270 ${y + h}T-10 ${y + h + 4}Z" fill="${light}" opacity="${o}"/>`;
  let fall = "";
  for (let i = 0; i < (wx.rain || 0); i++) { const x = r() * 540, y = 250 + r() * 290; fall += `M${x.toFixed()} ${y.toFixed()}l-5 17`; }
  if (fall) s += `<path d="${fall}" stroke="#dbe7ee" stroke-width="1.6" stroke-linecap="round" opacity=".6"/>`;
  for (let i = 0; i < (wx.snow || 0); i++) s += `<circle cx="${(r() * 512).toFixed()}" cy="${(250 + r() * 300).toFixed()}" r="${(1.3 + r() * 2.2).toFixed(1)}" fill="#fff" opacity=".9"/>`;
  return s + "</svg>";
}
let drawn = "";
// Draws only when the minute or the weather changes, so it costs a slow Pi almost nothing.
return function drawCities(el, ms, weather) {
  const key = Math.floor(ms / 60000) + JSON.stringify(weather || {});
  if (key === drawn) return;
  drawn = key;
  el.innerHTML = CITIES.map(city => {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: city.tz, weekday: "short", month: "short",
      day: "numeric", hour: "numeric", minute: "2-digit" }).formatToParts(ms).map(x => [x.type, x.value]));
    const w = (weather || {})[city.id];
    const wx = w ? `${w.temp}° ${w.text || ""}`.replace(/[&<>]/g, "") : "";
    return `<section class="city ${city.id}">${picture(city.id, sun(ms, city.lat, city.lon), w && w.text)}
      <div class="top"><h2>${city.name}</h2><span>${p.weekday}, ${p.month} ${p.day}</span></div>
      <div class="time">${p.hour}:${p.minute}<small>${p.dayPeriod}</small></div>
      <div class="foot"><span class="wx2">${wx}</span></div></section>`;
  }).join("");
};
})();
