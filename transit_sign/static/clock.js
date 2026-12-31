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
const MIDTOWN = {
  back: "M0 512V435H10V444H20V463H30V461H33V438H46V439H53V418H78V438H80V443H93V441H103V422H117V442H120V448H123V452H126V416H145V426H150V441H155V440H156V433H171V425H191V427H196V412H212V428H213V386H224V421H240V424H243V408H277V411H284V425H286V427H288V413H290V404H299V413H308V437H315V432H321V425H332V416H361V428H382V430H390V406H399V430H401V422H411V428H421V420H435V430H438V446H444V452H447V450H452V452H458V456H461V417H490V456H491V464H494V454H501V426H512V512Z",
  far: "M261.8 512V418.1H262.8V374.5H264V359.4H270.2V374.5H271.5V418.1H272.4V512ZM313.5 512L313.5 428L314.6 428L314.6 404.5L315.7 404.5L315.7 386.1L316.9 386.1L316.9 372.7L318 372.7L318 366L318.9 366L318.9 512ZM290 512L291.2 447.8L295.6 397.9L297.2 397.9L300.9 451.3L301.7 512ZM301.9 512V462.8H304V423.9H306V389.2H308.1V362.6H310.4V339H319.2V362.6H321.5V389.2H323.6V423.9H325.6V462.8H327.7V512ZM59.6 436L60.2 390.9L60.4 390.9L60.9 436Z",
  landmarks: "M50.8 512V501.7H53.8V474.4H56.4V461.3H58.3V387.8H59.5V371.4H60.8V362.1H64.9V355.5H65.9V339.7H66.6V333.6H68.4V339.7H69.1V355.5H70.2V362.1H74.3V371.4H75.6V387.8H76.8V461.3H78.6V474.4H81.2V501.7H84.3V512ZM66.9 336.4L67.4 304.8L67.7 304.8L68.2 336.4ZM300.4 512V480.1H303V459.6H305V415.5H316.8V459.6H318.8V480.1H321.4V512ZM305 416L305 409.1L305.7 401.9L306.9 395.5L308.5 390.5L309.8 386L310.4 381.4L310.8 366.9L311.1 366.9L311.4 381.4L312.1 386L313.3 390.5L314.9 395.5L316.2 401.9L316.8 409.1L316.8 416ZM240.3 512L240.8 464.2L242.7 381.7L244 368.7L244 356.6L247.4 350.6L247.4 341.9L250.1 338.5L250.3 326.8L250.8 326.8L251.1 339.3L254.2 344.5L254.2 360.1L257.4 365.2L258.1 381.7L260.3 464.2L260.8 512ZM139 512L139 444.3L141.3 407.7L146.2 397.4L146.4 366.5L146.8 366.5L147.1 399L150.7 407.7L152.5 404.6L157.4 412.5L159.6 452.3L159.6 512ZM276 512V495.6H278V405.8H300.8V495.6H302.8V512ZM397.7 512V358.1H405.6V512ZM426.9 512L426.9 419.7L440.6 403.9L441.3 403.9L441.3 512ZM45.7 512V378.6H52.6V512Z",
  front: "M0 512V426H19V404H28V416H33V403H45V452H51V445H63V454H65V434H67V431H68V429H77V431H78V454H86V458H90V463H98V436H107V444H116V419H130V447H142V420H157V419H167V450H171V444H180V416H195V451H200V460H201V453H205V431H210V429H219V428H228V412H252V414H268V428H269V453H270V418H290V423H296V425H322V430H328V443H331V426H350V417H367V428H374V446H378V447H380V434H397V443H399V460H401V461H405V460H412V464H417V446H424V457H425V436H436V433H451V428H466V437H471V391H482V478H499V453H512V512ZM460 512V429.6H476.8V512Z",
  crown: "M306.3 414.6Q310.9 400.6 315.5 414.6M307 407.3Q310.9 393.3 314.8 407.3M308.1 400.5Q310.9 386.5 313.7 400.5",
  windows: "M3 432h2.4v3.8h-2.4zM3 440h2.4v3.8h-2.4zM3 456h2.4v3.8h-2.4zM3 464h2.4v3.8h-2.4zM9 432h2.4v3.8h-2.4zM9 448h2.4v3.8h-2.4zM9 456h2.4v3.8h-2.4zM9 464h2.4v3.8h-2.4zM9 472h2.4v3.8h-2.4zM15 440h2.4v3.8h-2.4zM15 448h2.4v3.8h-2.4zM15 488h2.4v3.8h-2.4zM21 426h2.4v3.8h-2.4zM21 442h2.4v3.8h-2.4zM21 474h2.4v3.8h-2.4zM27 462h2.4v3.8h-2.4zM27 470h2.4v3.8h-2.4zM27 486h2.4v3.8h-2.4zM27 494h2.4v3.8h-2.4zM33 422h2.4v3.8h-2.4zM33 446h2.4v3.8h-2.4zM33 462h2.4v3.8h-2.4zM33 478h2.4v3.8h-2.4zM33 494h2.4v3.8h-2.4zM33 502h2.4v3.8h-2.4zM39 417h2.4v3.8h-2.4zM39 441h2.4v3.8h-2.4zM39 449h2.4v3.8h-2.4zM39 457h2.4v3.8h-2.4zM39 481h2.4v3.8h-2.4zM39 489h2.4v3.8h-2.4zM39 497h2.4v3.8h-2.4zM45 466h2.4v3.8h-2.4zM51 466h2.4v3.8h-2.4zM51 474h2.4v3.8h-2.4zM57 475h2.4v3.8h-2.4zM57 483h2.4v3.8h-2.4zM57 499h2.4v3.8h-2.4zM63 476h2.4v3.8h-2.4zM63 484h2.4v3.8h-2.4zM63 492h2.4v3.8h-2.4zM63 500h2.4v3.8h-2.4zM69 451h2.4v3.8h-2.4zM69 459h2.4v3.8h-2.4zM69 483h2.4v3.8h-2.4zM69 491h2.4v3.8h-2.4zM69 499h2.4v3.8h-2.4zM75 460h2.4v3.8h-2.4zM75 476h2.4v3.8h-2.4zM75 484h2.4v3.8h-2.4zM75 500h2.4v3.8h-2.4zM81 468h2.4v3.8h-2.4zM87 477h2.4v3.8h-2.4zM87 493h2.4v3.8h-2.4zM93 469h2.4v3.8h-2.4zM93 501h2.4v3.8h-2.4zM99 442h2.4v3.8h-2.4zM99 450h2.4v3.8h-2.4zM99 458h2.4v3.8h-2.4zM99 466h2.4v3.8h-2.4zM99 482h2.4v3.8h-2.4zM99 490h2.4v3.8h-2.4zM111 458h2.4v3.8h-2.4zM111 466h2.4v3.8h-2.4zM111 498h2.4v3.8h-2.4zM117 481h2.4v3.8h-2.4zM123 425h2.4v3.8h-2.4zM123 457h2.4v3.8h-2.4zM123 473h2.4v3.8h-2.4zM123 497h2.4v3.8h-2.4zM129 453h2.4v3.8h-2.4zM129 493h2.4v3.8h-2.4zM129 501h2.4v3.8h-2.4zM135 461h2.4v3.8h-2.4zM135 477h2.4v3.8h-2.4zM141 469h2.4v3.8h-2.4zM141 485h2.4v3.8h-2.4zM147 442h2.4v3.8h-2.4zM147 450h2.4v3.8h-2.4zM147 490h2.4v3.8h-2.4zM153 442h2.4v3.8h-2.4zM153 466h2.4v3.8h-2.4zM153 498h2.4v3.8h-2.4zM159 425h2.4v3.8h-2.4zM159 449h2.4v3.8h-2.4zM159 457h2.4v3.8h-2.4zM165 464h2.4v3.8h-2.4zM165 480h2.4v3.8h-2.4zM165 488h2.4v3.8h-2.4zM171 472h2.4v3.8h-2.4zM171 488h2.4v3.8h-2.4zM171 496h2.4v3.8h-2.4zM177 458h2.4v3.8h-2.4zM177 490h2.4v3.8h-2.4zM177 498h2.4v3.8h-2.4zM183 454h2.4v3.8h-2.4zM183 462h2.4v3.8h-2.4zM183 478h2.4v3.8h-2.4zM189 438h2.4v3.8h-2.4zM189 470h2.4v3.8h-2.4zM195 457h2.4v3.8h-2.4zM195 489h2.4v3.8h-2.4zM195 497h2.4v3.8h-2.4zM201 466h2.4v3.8h-2.4zM201 482h2.4v3.8h-2.4zM207 445h2.4v3.8h-2.4zM207 461h2.4v3.8h-2.4zM207 485h2.4v3.8h-2.4zM207 501h2.4v3.8h-2.4zM213 435h2.4v3.8h-2.4zM213 443h2.4v3.8h-2.4zM213 451h2.4v3.8h-2.4zM213 499h2.4v3.8h-2.4zM219 483h2.4v3.8h-2.4zM225 458h2.4v3.8h-2.4zM231 418h2.4v3.8h-2.4zM231 426h2.4v3.8h-2.4zM231 434h2.4v3.8h-2.4zM231 490h2.4v3.8h-2.4zM237 418h2.4v3.8h-2.4zM237 426h2.4v3.8h-2.4zM237 482h2.4v3.8h-2.4zM237 490h2.4v3.8h-2.4zM243 442h2.4v3.8h-2.4zM243 450h2.4v3.8h-2.4zM243 458h2.4v3.8h-2.4zM243 466h2.4v3.8h-2.4zM243 498h2.4v3.8h-2.4zM249 420h2.4v3.8h-2.4zM249 428h2.4v3.8h-2.4zM249 444h2.4v3.8h-2.4zM249 484h2.4v3.8h-2.4zM249 500h2.4v3.8h-2.4zM255 420h2.4v3.8h-2.4zM255 428h2.4v3.8h-2.4zM255 436h2.4v3.8h-2.4zM255 444h2.4v3.8h-2.4zM255 452h2.4v3.8h-2.4zM255 468h2.4v3.8h-2.4zM261 484h2.4v3.8h-2.4zM267 459h2.4v3.8h-2.4zM267 467h2.4v3.8h-2.4zM267 483h2.4v3.8h-2.4zM273 432h2.4v3.8h-2.4zM273 456h2.4v3.8h-2.4zM273 472h2.4v3.8h-2.4zM273 488h2.4v3.8h-2.4zM273 496h2.4v3.8h-2.4zM279 440h2.4v3.8h-2.4zM279 472h2.4v3.8h-2.4zM285 472h2.4v3.8h-2.4zM285 496h2.4v3.8h-2.4zM291 453h2.4v3.8h-2.4zM291 469h2.4v3.8h-2.4zM291 493h2.4v3.8h-2.4zM297 439h2.4v3.8h-2.4zM303 439h2.4v3.8h-2.4zM303 447h2.4v3.8h-2.4zM303 487h2.4v3.8h-2.4zM303 495h2.4v3.8h-2.4zM303 503h2.4v3.8h-2.4zM309 455h2.4v3.8h-2.4zM309 487h2.4v3.8h-2.4zM315 439h2.4v3.8h-2.4zM315 455h2.4v3.8h-2.4zM315 471h2.4v3.8h-2.4zM315 479h2.4v3.8h-2.4zM321 436h2.4v3.8h-2.4zM321 460h2.4v3.8h-2.4zM321 500h2.4v3.8h-2.4zM327 481h2.4v3.8h-2.4zM327 489h2.4v3.8h-2.4zM333 440h2.4v3.8h-2.4zM333 480h2.4v3.8h-2.4zM333 496h2.4v3.8h-2.4zM339 440h2.4v3.8h-2.4zM339 448h2.4v3.8h-2.4zM339 456h2.4v3.8h-2.4zM339 472h2.4v3.8h-2.4zM339 488h2.4v3.8h-2.4zM345 432h2.4v3.8h-2.4zM345 440h2.4v3.8h-2.4zM345 448h2.4v3.8h-2.4zM345 488h2.4v3.8h-2.4zM345 496h2.4v3.8h-2.4zM351 439h2.4v3.8h-2.4zM351 447h2.4v3.8h-2.4zM351 463h2.4v3.8h-2.4zM351 479h2.4v3.8h-2.4zM357 423h2.4v3.8h-2.4zM357 439h2.4v3.8h-2.4zM357 455h2.4v3.8h-2.4zM357 471h2.4v3.8h-2.4zM357 479h2.4v3.8h-2.4zM357 487h2.4v3.8h-2.4zM357 495h2.4v3.8h-2.4zM357 503h2.4v3.8h-2.4zM363 455h2.4v3.8h-2.4zM363 463h2.4v3.8h-2.4zM363 503h2.4v3.8h-2.4zM369 466h2.4v3.8h-2.4zM369 474h2.4v3.8h-2.4zM369 482h2.4v3.8h-2.4zM375 493h2.4v3.8h-2.4zM375 501h2.4v3.8h-2.4zM381 440h2.4v3.8h-2.4zM381 448h2.4v3.8h-2.4zM381 464h2.4v3.8h-2.4zM381 480h2.4v3.8h-2.4zM387 448h2.4v3.8h-2.4zM387 456h2.4v3.8h-2.4zM387 472h2.4v3.8h-2.4zM387 480h2.4v3.8h-2.4zM387 488h2.4v3.8h-2.4zM393 464h2.4v3.8h-2.4zM393 472h2.4v3.8h-2.4zM393 496h2.4v3.8h-2.4zM399 483h2.4v3.8h-2.4zM399 499h2.4v3.8h-2.4zM405 467h2.4v3.8h-2.4zM405 499h2.4v3.8h-2.4zM411 470h2.4v3.8h-2.4zM417 478h2.4v3.8h-2.4zM423 471h2.4v3.8h-2.4zM423 495h2.4v3.8h-2.4zM423 503h2.4v3.8h-2.4zM429 442h2.4v3.8h-2.4zM429 450h2.4v3.8h-2.4zM429 466h2.4v3.8h-2.4zM429 482h2.4v3.8h-2.4zM429 490h2.4v3.8h-2.4zM435 466h2.4v3.8h-2.4zM435 474h2.4v3.8h-2.4zM441 447h2.4v3.8h-2.4zM441 463h2.4v3.8h-2.4zM441 495h2.4v3.8h-2.4zM447 447h2.4v3.8h-2.4zM447 471h2.4v3.8h-2.4zM453 434h2.4v3.8h-2.4zM453 442h2.4v3.8h-2.4zM453 466h2.4v3.8h-2.4zM453 482h2.4v3.8h-2.4zM459 442h2.4v3.8h-2.4zM459 458h2.4v3.8h-2.4zM459 490h2.4v3.8h-2.4zM465 436h2.4v3.8h-2.4zM465 460h2.4v3.8h-2.4zM465 492h2.4v3.8h-2.4zM471 452h2.4v3.8h-2.4zM471 460h2.4v3.8h-2.4zM471 468h2.4v3.8h-2.4zM471 492h2.4v3.8h-2.4zM477 437h2.4v3.8h-2.4zM477 453h2.4v3.8h-2.4zM477 461h2.4v3.8h-2.4zM477 477h2.4v3.8h-2.4zM477 485h2.4v3.8h-2.4zM477 493h2.4v3.8h-2.4zM483 484h2.4v3.8h-2.4zM483 500h2.4v3.8h-2.4zM489 492h2.4v3.8h-2.4zM495 500h2.4v3.8h-2.4zM501 459h2.4v3.8h-2.4zM501 491h2.4v3.8h-2.4zM507 459h2.4v3.8h-2.4zM61.0 396h2.4v3.8h-2.4zM64.6 396h2.4v3.8h-2.4zM64.6 404h2.4v3.8h-2.4zM64.6 412h2.4v3.8h-2.4zM64.6 420h2.4v3.8h-2.4zM68.1 396h2.4v3.8h-2.4zM68.1 404h2.4v3.8h-2.4zM68.1 420h2.4v3.8h-2.4zM71.6 396h2.4v3.8h-2.4zM71.6 412h2.4v3.8h-2.4zM63.7 377h2.4v3.8h-2.4zM66.3 369h2.4v3.8h-2.4zM66.3 377h2.4v3.8h-2.4zM69.0 369h2.4v3.8h-2.4zM69.0 377h2.4v3.8h-2.4zM245.4 387h2.4v3.8h-2.4zM249.6 387h2.4v3.8h-2.4zM249.6 395h2.4v3.8h-2.4zM253.8 387h2.4v3.8h-2.4zM253.8 395h2.4v3.8h-2.4zM400.4 373h2.4v3.8h-2.4zM400.4 381h2.4v3.8h-2.4zM400.4 397h2.4v3.8h-2.4zM400.4 405h2.4v3.8h-2.4zM400.4 413h2.4v3.8h-2.4zM400.4 429h2.4v3.8h-2.4zM429.7 427h2.4v3.8h-2.4zM432.9 427h2.4v3.8h-2.4z",
};
function newYork(c, night) {
  const M = MIDTOWN;
  let o = poly(M.far, mix(c.far, c.sky[3], .35)) + poly(M.back, c.far) + poly(M.landmarks, c.mid)
    + `<path d="${M.crown}" fill="none" stroke="${mix(c.far, c.lit, night)}" stroke-width="1.5"/>`
    + poly(M.front, mix(c.mid, c.near, .4));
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
