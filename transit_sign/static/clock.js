// Clock mode: New York City and San Francisco side by side, drawn like railway travel posters.
// Each sky follows the real sun and weather there. sign.html decides when it shows; drawCities() draws it.
const Cities = (() => {
const CITIES = [
  { id: "ny", name: "New York City", tz: "America/New_York", lat: 40.71, lon: -73.96 },
  { id: "sf", name: "San Francisco", tz: "America/Los_Angeles", lat: 37.77, lon: -122.42 },
];
// Colours by the sun's height in degrees: five sky bands (outermost first), then far, middle
// and near ground, water, lit windows, sun or moon. Heights in between are blended.
const K=[
 [-14,['#0f1a35','#142344','#1b2e55','#253b66','#334b78'],'#1b2a4c','#121d39','#0a1228','#101c38','#ffcf6b','#f3e6cc'],
 [-4, ['#23305c','#3d3f70','#6b4d7c','#a8607a','#dc8468'],'#54436f','#342f58','#1c1f40','#3a3a66','#ffcf6b','#f3e6cc'],
 [3,  ['#1f5a70','#4d7a7c','#c0764a','#e08a44','#f3b45c'],'#a8604c','#743f45','#3b2838','#7d4a4a','#ffd98a','#fff0c4'],
 [22, ['#1c6e94','#2f83a5','#4e9bb5','#7fb8c4','#b9d6cf'],'#6f9fa5','#3f7280','#1f4656','#2c6a80','#cfe4dd','#fff3cf']];
const hx=h=>[1,3,5].map(i=>parseInt(h.substr(i,2),16));
const mix=(a,b,k)=>'#'+hx(a).map((v,i)=>Math.round(v+(hx(b)[i]-v)*k).toString(16).padStart(2,'0')).join('');
function pal(a){a=Math.max(-14,Math.min(22,a));let i=0;while(i<2&&a>K[i+1][0])i++;const A=K[i],B=K[i+1],k=(a-A[0])/(B[0]-A[0]);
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
function newYork(c,night){const B=512,r=rnd(77);let o='',x=-6;
 while(x<520){const w=22+r()*26,h=40+r()*75;o+=rect(x,B-h,w+1,h,c.far);x+=w}
 const p=night>0?.42:0,m=c.mid;
 const b=(x,w,h,q=p)=>{o+=rect(x,B-h,w,h,m)+(q?windows(r,x,B-h,w,B,c.win,q):'')};
 // One World Trade: tapering, with a mast
 o+=poly(`M40 ${B}V${B-150}L50 ${B-186}H72L82 ${B-150}V${B}Z`,m)+rect(60,B-222,2.5,40,m);if(p)o+=windows(r,42,B-150,38,B,c.win,p);
 b(-4,40,92);b(88,34,112);b(126,26,78);
 // Empire State: setbacks and spire
 b(196,84,74,0);b(206,64,118,0);b(216,44,186,0);if(p){o+=windows(r,218,B-180,40,B-120,c.win,p)+windows(r,208,B-112,60,B-76,c.win,p)+windows(r,198,B-70,80,B,c.win,p)}b(222,32,204,0);b(228,20,216,0);o+=rect(234,B-230,8,16,m)+poly(`M236 ${B-228}L238 ${B-262}L240 ${B-228}Z`,m);
 // Chrysler: stepped crown
 b(318,42,132,0);b(324,30,158,0);if(p)o+=windows(r,320,B-128,38,B,c.win,p);o+=poly(`M324 ${B-158}Q326 ${B-184} 337 ${B-204}L339 ${B-240}L341 ${B-204}Q352 ${B-184} 354 ${B-158}Z`,m);
 for(let i=0;i<3;i++)o+=`<path d="M${329+i*3} ${B-162-i*11}Q339 ${B-180-i*11} ${349-i*3} ${B-162-i*11}" fill="none" stroke="${mix(c.far,c.lit,night)}" stroke-width="2"/>`;
 b(290,24,84);b(368,30,96);b(410,13,214);b(430,36,122);b(472,46,88);b(158,34,100);
 o+=rect(0,B,512,88,c.water);
 // near shore: low warehouses and water towers
 o+=poly('M0 600V536H70V528H132V540H210V532H300V542H392V526H452V536H512V600Z',c.near);
 for(const[x,y]of[[96,528],[420,526]])o+=rect(x-8,y-25,16,15,c.near)+poly(`M${x-10} ${y-25}L${x} ${y-34}L${x+10} ${y-25}Z`,c.near)+rect(x-7,y-11,2,12,c.near)+rect(x+5,y-11,2,12,c.near);
 return o}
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
const time = (ms, tz) => new Intl.DateTimeFormat("en-US", { timeZone: tz, hour: "numeric", minute: "2-digit" }).format(ms);

// The next sunrise or sunset, to the minute.
function nextSun(ms, city) {
  const up = t => sun(t, city.lat, city.lon) > -0.83;
  const now = up(ms);
  let t = ms;
  for (let i = 0; i < 1440 && up(t) === now; i++) t += 60000;
  return `${now ? "Sunset" : "Sunrise"} ${time(t, city.tz)}`;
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
      <div class="foot"><span class="wx2">${wx}</span><span>${nextSun(ms, city)}</span></div></section>`;
  }).join("");
};
})();
