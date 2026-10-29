// Cooling Lab viewer: a guided 3D story of an Inventor's Workshop session,
// plus a live mode that runs the final design in today's real weather.

import * as THREE from 'three';
import { OrbitControls } from './lib/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from './lib/CSS2DRenderer.js';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const num = (v, d = 0) => typeof v === 'number' ? v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: 0 }) : v;
const rand = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();

// =====================================================================
// Plain-language text for every lab test
// =====================================================================
const TESTS = {
  commissioning:     { title: 'Switch-on check', ask: 'Is the cooling liquid safely below the temperature the chips can handle?' },
  rack_density:      { title: 'Next-generation AI servers', ask: 'Can it cool racks that use 600 kW: about 5 times today\'s AI servers?' },
  full_year:         { title: 'A whole year in 8 cities', ask: 'Every hour of a year, from Phoenix to Finland: zero water and less energy than today\'s best design?' },
  heat_wave:         { title: 'Record heat wave', ask: 'Phoenix hits 50°C for three days. Do the servers stay cool without straining the power grid?' },
  humid:             { title: 'Hot and humid', ask: 'Singapore\'s wet air weakens many cooling tricks. Does this design still work?' },
  equipment_failure: { title: 'Something breaks', ask: 'A quarter of the main cooling equipment fails on the hottest days. Can it cope?' },
  outage:            { title: 'Cooling suddenly stops', ask: 'A power blip trips the cooling plant. How many minutes before the chips overheat?' },
  freeze:            { title: 'Deep freeze', ask: '−14°C in Finland. Will any pipes outside freeze and burst?' },
  scale_up:          { title: '100 times bigger', ask: 'Real AI campuses are 100 MW. Does the outdoor equipment fit on real land?' },
  economics:         { title: 'Does it pay off?', ask: 'Is the extra building cost earned back by energy savings within 10 years?' },
};

// The few numbers worth showing for each test: [label, value, unit, good?]
function keyNumbers(id, r) {
  const g = (ok) => ok ? 'good' : 'bad';
  switch (id) {
    case 'commissioning': return [['Cooling liquid', r.supply_C, '°C'], ['Chip limit', r.chip_limit_C, '°C'], ['Safety margin', r.margin_C, '°C', g(r.margin_C >= 2)]];
    case 'rack_density': return [['Rack power it can cool', r.rack_kW_supported, 'kW', g(r.rack_kW_supported >= r.target_kW)], ['Needed', r.target_kW, 'kW'], ['Technology maturity', `${r.technology_readiness}/9`, '', r.technology_readiness <= 5 ? 'warn' : '']];
    case 'full_year': return [['Energy overhead (PUE)', r.PUE, '', g(r.PUE <= r.baseline_PUE)], ["Today's best zero-water", r.baseline_PUE, ''], ['Water used on site', r.onsite_water_L_per_kWh, 'L/kWh', g(r.onsite_water_L_per_kWh <= .05)]];
    case 'heat_wave': return [['Peak air temperature', r.peak_air_C, '°C'], ['Hours of overheating', r.overheat_hours, 'h', g(!r.overheat_hours)], ['Peak cooling power', r.peak_cooling_power_per_MW_IT, 'MW per MW', g(r.peak_cooling_power_per_MW_IT <= r.baseline_peak + .005)], ["Today's design", r.baseline_peak, 'MW per MW']];
    case 'humid': return [['PUE in Singapore', r.PUE_singapore, '', g(r.PUE_singapore <= r.baseline_PUE_singapore + .01)], ["Today's design", r.baseline_PUE_singapore, ''], ['Hours of overheating', r.overheat_hours, 'h', g(!r.overheat_hours)]];
    case 'equipment_failure': return [['What broke', String(r.failed_part || '').replace(/_/g, ' '), ''], ['Hours of overheating', r.overheat_hours, 'h', g(!r.overheat_hours)], ['Peak power with failure', r.peak_power_with_failure, 'MW per MW']];
    case 'outage': return [['Time before chips overheat', r.ride_through_minutes, 'min', g(r.ride_through_minutes >= r.required_minutes)], ['Time needed to restart', r.required_minutes, 'min'], ['Cold storage', r.storage_hours, 'h']];
    case 'freeze': return [['Coldest air', r.coldest_air_C, '°C'], ['Cooling liquid', r.coolant, ''], ['Outdoor equipment', (r.outdoor_equipment || []).length ? r.outdoor_equipment.length + ' types' : 'none', '']];
    case 'scale_up': return [['Land for a 100 MW campus', r.land_100MW_hectares, 'hectares'], ['Fits in', (r.fits_at || []).length + ' of 8', 'cities', g((r.fits_at || []).length >= 6)], ['Boreholes needed', r.boreholes_100MW, '']];
    case 'economics': return [['Extra build cost', r.capex_per_MW - r.baseline_capex_per_MW, '$ per MW'], ['Saved each year', (r.energy_saving_per_MW_year || 0) + (r.heat_sales_per_MW_year || 0), '$ per MW'], ['Pays back in', r.payback_years ?? 'never', r.payback_years != null ? 'years' : '', g(r.payback_years != null && r.payback_years <= 10)]];
  }
  return [];
}

// =====================================================================
// Environments
// =====================================================================
const ENV = {
  day:       { top: 0x5e9bd6, bot: 0xcfe3f2, grass: 0x7d9a5a, pad: 0xb8b4ac, sun: 0xfff1dc, sunI: 2.2, hemi: [0xdfefff, 0x5a6a3a, 1.0], fog: [160, 520], trees: 0x4f7a3a },
  heat:      { top: 0xd8763e, bot: 0xf6c590, grass: 0xb59a62, pad: 0xc4b3a0, sun: 0xffb070, sunI: 2.6, hemi: [0xffd2a0, 0x7a4a2a, 1.0], fog: [120, 420], trees: 0x7a7a3a, bigSun: true },
  night:     { top: 0x0a1430, bot: 0x22304f, grass: 0x2c3a26, pad: 0x55585e, sun: 0xb4c4ff, sunI: 1.0, hemi: [0x8090d0, 0x2a2a34, 1.5], fog: [160, 520], trees: 0x1f3020, stars: true, lights: true },
  humid:     { top: 0x8aa6a2, bot: 0xd5dfd9, grass: 0x5f8a48, pad: 0x9a9d96, sun: 0xfff2dc, sunI: 1.5, hemi: [0xe6f0ea, 0x40553a, 1.1], fog: [70, 300], trees: 0x3d6e30, sea: true, palms: true },
  freeze:    { top: 0x9db4ca, bot: 0xe9eef3, grass: 0xf1f4f7, pad: 0xd2d6db, sun: 0xfff6ea, sunI: 1.3, hemi: [0xf0f4ff, 0x9aa6b4, 1.2], fog: [110, 380], trees: 0x2f4a3a, snow: true, snowyTrees: true },
  scale:     { top: 0x5e9bd6, bot: 0xcfe3f2, grass: 0x7d9a5a, pad: 0xb8b4ac, sun: 0xfff1dc, sunI: 2.2, hemi: [0xdfefff, 0x5a6a3a, 1.0], fog: [900, 2400], trees: 0x4f7a3a },
  blueprint: { top: 0x0a2a52, bot: 0x0a2a52, fog: [160, 420] },
};
const TEST_ENV = { commissioning: 'day', rack_density: 'day', full_year: 'day', heat_wave: 'heat', humid: 'humid',
  equipment_failure: 'heat', outage: 'day', freeze: 'freeze', scale_up: 'scale', economics: 'day' };
const CAM = {
  overview: [[70, 52, 86], [0, 0, 2]], inside: [[30, 30, 34], [0, 1, 0]], heat: [[-72, 50, -62], [4, 0, 0]],
  night: [[70, 46, 70], [0, 0, 0]], humid: [[70, 40, -70], [0, 0, -6]], freeze: [[60, 44, 80], [0, 0, 0]],
  scale: [[520, 470, 640], [0, 0, 0]], blueprint: [[8, 74, 70], [0, 0, 0]], site: [[104, 78, 132], [-4, 0, 4]],
};

// =====================================================================
// Renderer, scene, camera
// =====================================================================
const host = $('scene');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
host.appendChild(renderer.domElement);
const labelR = new CSS2DRenderer();
labelR.setSize(innerWidth, innerHeight);
labelR.domElement.style.cssText = 'position:fixed;inset:0;pointer-events:none';
host.appendChild(labelR.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(36, innerWidth / innerHeight, .5, 6000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI * .47;
controls.minDistance = 15;
controls.maxDistance = 1400;
let camGoal = null;
controls.addEventListener('start', () => { camGoal = null; });
function viewOffset() {
  // keep the model centred in the space between the side panels and above the story card
  camera.aspect = innerWidth / innerHeight;
  camera.setViewOffset(innerWidth, innerHeight, 0, innerWidth > 760 && !params.get('clean') ? 70 : 0, innerWidth, innerHeight);
}
viewOffset();
camera.position.set(...CAM.site[0]);
controls.target.set(...CAM.site[1]);

const skyMat = new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, fog: false,
  uniforms: { a: { value: new THREE.Color() }, b: { value: new THREE.Color() } },
  vertexShader: 'varying float h; void main(){ h = normalize(position).y; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }',
  fragmentShader: 'uniform vec3 a; uniform vec3 b; varying float h; void main(){ gl_FragColor = vec4(mix(b,a,clamp(h*1.8,0.,1.)),1.); }' });
scene.add(new THREE.Mesh(new THREE.SphereGeometry(3000, 32, 16), skyMat));
const hemi = new THREE.HemisphereLight(0xffffff, 0x444444, 1); scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffffff, 2);
sun.position.set(60, 90, 40); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -80, right: 80, top: 80, bottom: -80, far: 300 });
sun.shadow.bias = -0.0005;
scene.add(sun);
scene.fog = new THREE.Fog(0xffffff, 160, 520);

let world = new THREE.Group(); scene.add(world);
const anim = { pipes: [], fans: [], alarms: [], plumes: [], flow: 1, fanSpeed: 5, alarm: false, precip: null, precipSpeed: 0, roof: null, t: 0 };
const ui = { labels: true, roof: false };

// =====================================================================
// Building helpers
// =====================================================================
let BLUE = false;
const bpMat = new THREE.LineBasicMaterial({ color: 0x7cc4ff, transparent: true, opacity: .85 });
const M = (c, o = {}) => new THREE.MeshStandardMaterial({ color: c, roughness: .8, metalness: .05, ...o });
const at = (m, x, y, z) => { m.position.set(x, y, z); return m; };
function add(mesh, parent = world, shadow = true) {
  if (BLUE) {
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 25), bpMat);
    e.position.copy(mesh.position); e.rotation.copy(mesh.rotation); e.scale.copy(mesh.scale);
    parent.add(e); return e;
  }
  mesh.castShadow = shadow; mesh.receiveShadow = true; parent.add(mesh); return mesh;
}
function box(w, h, d, c, x, y, z, o = {}, parent = world) { return add(at(new THREE.Mesh(new THREE.BoxGeometry(w, h, d), M(c, o)), x, y, z), parent); }
function label(name, detail, pos, cls = '', always = false) {
  if (!ui.labels && !always) return null;
  const d = document.createElement('div'); d.className = 'lbl ' + cls;
  d.innerHTML = `${name}${detail && !BLUE ? ` <em>· ${detail}</em>` : ''}${cls.includes('changed') ? '<span class="tag">changed</span>' : ''}`;
  const o = new CSS2DObject(d); o.position.set(...pos); world.add(o); return o;
}
function pipe(points, hot, r = .22) {
  const curve = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)), false, 'catmullrom', .08);
  if (BLUE) {
    world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(100)),
      new THREE.LineBasicMaterial({ color: hot ? 0xffb08a : 0x9fd2ff, transparent: true, opacity: .75 })));
    return;
  }
  add(new THREE.Mesh(new THREE.TubeGeometry(curve, 90, r, 10, false), M(hot ? 0x9a6f62 : 0x6f8798, { roughness: .5, metalness: .35 })));
  const n = Math.max(2, Math.round(curve.getLength() / 3.2));
  const dots = new THREE.InstancedMesh(new THREE.SphereGeometry(r * 1.03, 8, 6),
    new THREE.MeshBasicMaterial({ color: hot ? 0xc49b8d : 0xa3b9c7, transparent: true, opacity: .65 }), n);
  world.add(dots); anim.pipes.push({ curve, dots, n });
}
function clearWorld() {
  world.traverse(o => {
    if (o.isCSS2DObject && o.element) o.element.remove();          // labels live in the DOM: remove them too
    if (o.geometry) o.geometry.dispose();
  });
  scene.remove(world);
  world = new THREE.Group(); scene.add(world);
  Object.assign(anim, { pipes: [], fans: [], alarms: [], plumes: [], precip: null, roof: null });
}

// =====================================================================
// The site: building, trees, road, parking, office, substation, hills
// =====================================================================
function buildSite(E, opts) {
  if (BLUE) {
    const g = new THREE.GridHelper(260, 130, 0x2f6fb0, 0x16416f); g.position.y = .01; world.add(g);
    return;
  }
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(5000, 5000), M(E.grass, { roughness: 1 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; world.add(ground);
  // concrete yard and asphalt
  add(at(new THREE.Mesh(new THREE.BoxGeometry(92, .2, 66), M(E.pad, { roughness: .95 })), 0, .1, 0), world, false);
  add(at(new THREE.Mesh(new THREE.BoxGeometry(400, .22, 9), M(0x3c3f44, { roughness: .9 })), 0, .11, 42), world, false);
  add(at(new THREE.Mesh(new THREE.BoxGeometry(7, .23, 12), M(0x3c3f44, { roughness: .9 })), 0, .12, 36), world, false);
  for (let x = -190; x < 200; x += 9) add(at(new THREE.Mesh(new THREE.BoxGeometry(4, .25, .3), M(0xe8e2c8)), x, .13, 42), world, false);
  // parking with cars
  add(at(new THREE.Mesh(new THREE.BoxGeometry(22, .22, 9), M(0x45484d, { roughness: .9 })), 16, .12, 25), world, false);
  const carCols = [0xc8ccd2, 0x2d3a4f, 0x8a1f1f, 0xe7e7e7, 0x1f1f22, 0x56708a, 0xb08d57];
  for (let i = 0; i < 7; i++) if (rand() > .2) {
    const c = carCols[i % carCols.length];
    box(2, .9, 4, c, 7 + i * 3, .65, 25, { metalness: .5, roughness: .4 });
    box(1.7, .6, 2.1, 0x23272c, 7 + i * 3, 1.35, 25.2, { metalness: .6, roughness: .2 });
  }
  // office block with windows
  box(12, 7, 6, 0xd9d4cc, -14, 3.6, 27);
  const win = E.lights ? M(0xffd98a, { emissive: 0xffc35a, emissiveIntensity: .9 }) : M(0x5a7f9c, { metalness: .6, roughness: .15 });
  for (let f = 0; f < 2; f++) for (let w = 0; w < 5; w++) add(at(new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.4, .1), win), -18.6 + w * 2.3, 2.2 + f * 3, 30.05), world, false);
  label('Office', '', [-9, 8.6, 29]);
  // substation + generators
  for (let i = 0; i < 3; i++) { box(2.6, 2.6, 2, 0x8d939a, -38 + i * 3.6, 1.5, 25); box(.3, 1.6, .3, 0x6a6f75, -38 + i * 3.6, 3.6, 25); }
  fence(-42, 21, -26, 30);
  label('Power substation', '', [-34, 5.2, 25]);
  for (let i = 0; i < 3; i++) box(2.6, 2.8, 7, 0xe1e4e6, -40 + i * 3.6, 1.6, -27);
  label('Backup generators', '', [-36, 4.4, -27]);
  // site fence
  fence(-46, -34, 46, 34, 4);
  // trees outside the fence and along the road
  const treeSpots = [];
  for (let i = 0; i < 70; i++) {
    const side = i % 4, k = rand();
    let x, z;
    if (side === 0) { x = -60 + k * 120; z = -42 - rand() * 16; }
    else if (side === 1) { x = -58 - rand() * 18; z = -40 + k * 76; }
    else if (side === 2) { x = 56 + rand() * 18; z = -40 + k * 76; }
    else { x = -80 + k * 160; z = 50 + rand() * 18; }
    treeSpots.push([x, z, .8 + rand() * .7]);
  }
  trees(treeSpots, E);
  // distant hills
  for (let i = 0; i < 16; i++) {
    const a = i / 16 * Math.PI * 2, r = 700 + rand() * 300;
    const h = new THREE.Mesh(new THREE.SphereGeometry(140 + rand() * 120, 16, 10), M(E.snowyTrees ? 0xe6ebf0 : new THREE.Color(E.grass).multiplyScalar(.75).getHex(), { roughness: 1 }));
    h.scale.y = .28 + rand() * .2; h.position.set(Math.cos(a) * r, -10, Math.sin(a) * r); world.add(h);
  }
  // clouds
  if (opts.clouds > 0) {
    const cm = new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: .9, roughness: 1 });
    const n = Math.round(4 + opts.clouds * 18);
    for (let i = 0; i < n; i++) {
      const g = new THREE.Group(); g.position.set(-300 + rand() * 600, 90 + rand() * 50, -300 + rand() * 500);
      for (let k = 0; k < 5; k++) { const s = new THREE.Mesh(new THREE.SphereGeometry(10 + rand() * 10, 12, 8), cm); s.position.set(k * 12 - 24, rand() * 5, rand() * 8); s.scale.y = .6; g.add(s); }
      world.add(g);
    }
  }
  if (E.stars) {
    const pts = []; for (let i = 0; i < 1200; i++) { const v = new THREE.Vector3().randomDirection(); v.y = Math.abs(v.y) + .05; pts.push(v.multiplyScalar(2800)); }
    world.add(new THREE.Points(new THREE.BufferGeometry().setFromPoints(pts), new THREE.PointsMaterial({ color: 0xffffff, size: 2, fog: false, sizeAttenuation: false })));
    const lampM = M(0xfff1c4, { emissive: 0xffd27a, emissiveIntensity: 1.5 });
    for (let x = -40; x <= 40; x += 16) add(at(new THREE.Mesh(new THREE.SphereGeometry(.5, 8, 6), lampM), x, 6, 33), world, false);
  }
  if (E.bigSun) { const s = new THREE.Mesh(new THREE.SphereGeometry(70, 24, 12), new THREE.MeshBasicMaterial({ color: 0xffe2a8, fog: false })); s.position.set(900, 1000, -1800); world.add(s); }
  if (E.sea || opts.sea) {
    const sea = new THREE.Mesh(new THREE.PlaneGeometry(3000, 900), M(0x3b6f7c, { roughness: .2, metalness: .3 }));
    sea.rotation.x = -Math.PI / 2; sea.position.set(0, .3, -560); world.add(sea);
  }
  if (opts.precip) precipitation(opts.precip);
}
function fence(x1, z1, x2, z2, step = 3) {
  const m = new THREE.LineBasicMaterial({ color: 0x8a8f96, transparent: true, opacity: .8 });
  const pts = [[x1, z1], [x2, z1], [x2, z2], [x1, z2], [x1, z1]];
  for (const h of [.6, 1.8]) world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(([x, z]) => new THREE.Vector3(x, h, z))), m));
  const post = new THREE.CylinderGeometry(.06, .06, 2), pm = M(0x7a7f86);
  const segs = [[x1, z1, x2, z1], [x2, z1, x2, z2], [x2, z2, x1, z2], [x1, z2, x1, z1]];
  for (const [a, b, c, d] of segs) {
    const L = Math.hypot(c - a, d - b), n = Math.floor(L / step);
    for (let i = 0; i <= n; i++) world.add(at(new THREE.Mesh(post, pm), a + (c - a) * i / n, 1, b + (d - b) * i / n));
  }
}
function trees(spots, E) {
  const trunkG = new THREE.CylinderGeometry(.25, .35, 2.4, 6), leafG = E.palms ? new THREE.ConeGeometry(2.6, 1.2, 7) : new THREE.ConeGeometry(2.2, 5.5, 7);
  const roundG = new THREE.IcosahedronGeometry(2.4, 0);
  const trunks = new THREE.InstancedMesh(trunkG, M(0x6b4a2f), spots.length);
  const leaves = new THREE.InstancedMesh(leafG, M(E.snowyTrees ? 0xe9eef2 : E.trees, { flatShading: true }), spots.length);
  const rounds = new THREE.InstancedMesh(roundG, M(new THREE.Color(E.trees).offsetHSL(.03, 0, .04).getHex(), { flatShading: true }), spots.length);
  const o = new THREE.Object3D();
  spots.forEach(([x, z, s], i) => {
    o.position.set(x, 1.2 * s, z); o.scale.setScalar(s); o.rotation.set(0, rand() * 6, 0); o.updateMatrix(); trunks.setMatrixAt(i, o.matrix);
    const conical = i % 3 !== 0 || E.palms;
    o.position.y = (E.palms ? 5 : conical ? 4.6 : 4) * s; o.updateMatrix();
    (conical ? leaves : rounds).setMatrixAt(i, o.matrix);
    o.scale.setScalar(0); o.updateMatrix(); (conical ? rounds : leaves).setMatrixAt(i, o.matrix);
  });
  for (const m of [trunks, leaves, rounds]) { m.castShadow = true; m.receiveShadow = true; world.add(m); }
}
function precipitation(kind) {
  const n = kind === 'snow' ? 1500 : 2200, pts = [];
  for (let i = 0; i < n; i++) pts.push(new THREE.Vector3((rand() - .5) * 200, rand() * 70, (rand() - .5) * 160));
  const p = new THREE.Points(new THREE.BufferGeometry().setFromPoints(pts), new THREE.PointsMaterial({
    color: kind === 'snow' ? 0xffffff : 0xa9c4dd, size: kind === 'snow' ? .45 : .22, transparent: true, opacity: kind === 'snow' ? .95 : .6 }));
  world.add(p); anim.precip = p; anim.precipSpeed = kind === 'snow' ? 3 : 28;
}

// =====================================================================
// The cooling system, built from the design
// =====================================================================
function buildDesign(d, envName, fx = {}) {
  const E = ENV[envName] || ENV.day;
  const changed = new Set(fx.changed || []);
  const cls = k => changed.has(k) ? 'changed' : '';
  const methods = d.heat_rejection || [];
  const has = m => methods.find(x => x.method === m);
  const failed = fx.failed;

  // data center building (walls, roof that can be hidden to see inside)
  const W = 26, D = 16, H = 7;
  box(W, .5, D, 0x5f6368, 0, .35, 0);
  const wallC = 0xc9ccd0;
  for (const [w, dd, x, z] of [[W, .4, 0, -D / 2], [W, .4, 0, D / 2], [.4, D, -W / 2, 0], [.4, D, W / 2, 0]]) {
    const wall = box(w, H, dd, wallC, x, H / 2 + .5, z);
    if (!BLUE && dd < 1) for (let k = -W / 2 + 2; k < W / 2; k += 2.6) add(at(new THREE.Mesh(new THREE.BoxGeometry(.12, H, .1), M(0xa9adb2)), k, H / 2 + .5, z + (z > 0 ? .25 : -.25)), world, false);
    if (!BLUE) wall.material.transparent = false;
  }
  if (!BLUE) {
    box(4, 3.6, .2, 0x3d4a57, 8, 2.3, D / 2 + .2, { metalness: .4 });      // loading door
    box(9, 1.2, .1, 0x1f2a36, -6, 6.2, D / 2 + .25);
  }
  const roof = new THREE.Group();
  box(W + .6, .5, D + .6, 0x8b9096, 0, H + .75, 0, {}, roof);
  for (let i = 0; i < 4; i++) box(2.4, 1.4, 2.4, 0xb9bec4, -8 + i * 5.3, H + 1.7, -3, {}, roof);
  roof.visible = ui.roof; anim.roof = roof; world.add(roof);
  const ciName = { air: 'air-cooled', cold_plate: 'liquid cold plates', single_phase_immersion: 'servers in oil', two_phase_immersion: 'two-phase immersion', in_chip_microfluidic: 'liquid inside the chips' }[d.chip_interface] || d.chip_interface;
  label('Data center', ciName, [-6, H + 3.2, D / 2], cls('chip'), true);

  // racks
  const immersion = d.chip_interface.includes('immersion');
  const rackM = M(envName === 'night' ? 0x2a3140 : 0x1f2328, { metalness: .5, roughness: .45 });
  for (let r = 0; r < 3; r++) for (let i = 0; i < 7; i++) {
    const x = -8.4 + i * 2.4, z = -4.2 + r * 4.2;
    if (immersion) {
      box(1.9, 1.3, 1.6, 0x2b3038, x, 1.25, z, { metalness: .4 });
      if (!BLUE) box(1.7, .06, 1.4, 0xd9b64a, x, 1.92, z, { roughness: .2 });
    } else {
      add(at(new THREE.Mesh(new THREE.BoxGeometry(1.6, 2.8, 1.3), rackM), x, 2, z));
      if (!BLUE) for (let k = 0; k < 6; k++) {
        const led = new THREE.Mesh(new THREE.BoxGeometry(1.3, .05, .02), new THREE.MeshBasicMaterial({ color: (i + k + r) % 5 ? 0x4fd18b : 0x8fc7ff }));
        led.position.set(x, 1 + k * .4, z + .66); world.add(led); if (k < 2) anim.alarms.push(led);
      }
    }
  }
  // coolant unit + manifolds
  box(1.6, 2.6, 3.4, 0x4f6f8f, 11.4, 1.9, 0, { metalness: .3 });
  if (d.chip_interface !== 'air') for (const z of [-4.2, 0, 4.2]) {
    pipe([[10.6, 3.55, z + 1], [-9.6, 3.55, z + 1]], true, .09);
    pipe([[-9.6, 3.35, z - 1], [10.6, 3.35, z - 1]], false, .09);
  }

  // dry coolers (east yard)
  const dry = has('dry_cooler') || has('adiabatic_dry');
  if (dry) {
    const banks = clamp(Math.round((dry.oversize ?? 1) * 2), 1, 8);
    for (let i = 0; i < banks; i++) {
      const g = new THREE.Group(); g.position.set(26 + Math.floor(i / 4) * 5.5, 0, -10 + (i % 4) * 6.2);
      box(3.6, 2.4, 5, 0xdadde0, 0, 1.4, 0, { metalness: .4, roughness: .5 }, g);
      for (let f = 0; f < 2; f++) {
        add(at(new THREE.Mesh(new THREE.CylinderGeometry(1, 1, .25, 28, 1, true), M(0x4a4f57, { side: THREE.DoubleSide })), 0, 2.7, -1.2 + f * 2.4), g);
        if (!BLUE) {
          const bl = new THREE.Group(); bl.position.set(0, 2.7, -1.2 + f * 2.4);
          for (let b = 0; b < 3; b++) { const m = new THREE.Mesh(new THREE.BoxGeometry(1.8, .03, .26), M(0x30343a)); m.rotation.y = b * Math.PI / 3; bl.add(m); }
          g.add(bl); anim.fans.push(bl);
        }
      }
      if (failed === dry.method && i === banks - 1 && !BLUE) {
        const b = new THREE.Mesh(new THREE.BoxGeometry(3.8, 2.6, 5.2), new THREE.MeshBasicMaterial({ color: 0xff5d4d, transparent: true, opacity: .3, depthWrite: false }));
        b.position.y = 1.4; g.add(b);
      }
      if (dry.method === 'adiabatic_dry' && !BLUE && (envName === 'heat' || envName === 'humid')) for (let k = 0; k < 5; k++) {
        const m = new THREE.Mesh(new THREE.SphereGeometry(.6, 8, 6), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: .22, depthWrite: false }));
        m.position.set((rand() - .5) * 2.5, 3.3 + rand(), (rand() - .5) * 3.5); g.add(m);
      }
      world.add(g);
    }
    label(dry.method === 'adiabatic_dry' ? 'Fan coolers + water mist' : 'Fan coolers', `${banks} units`, [26, 5, -10], cls(dry.method));
    if (failed === dry.method) label('One unit broken', '', [26 + Math.floor((banks - 1) / 4) * 5.5, 5, -10 + ((banks - 1) % 4) * 6.2], 'alert', true);
    pipe([[11.4, 3.3, 1.2], [15, 4, 1.2], [21, 4, 1.2], [23.6, 3, -10], [23.6, 3, 10]], true);
    pipe([[24.4, 1, 10], [24.4, 1, -10], [19, 1, -1.2], [15, 1, -1.2], [12.2, 1, -1.2]], false);
  }

  // cooling tower
  if (has('evaporative')) {
    const g = new THREE.Group(); g.position.set(18, 0, -22);
    const pts = []; for (let i = 0; i <= 10; i++) pts.push(new THREE.Vector2(3.4 - 1.3 * Math.sin(Math.PI * i / 12), i * .95));
    add(new THREE.Mesh(new THREE.LatheGeometry(pts, 32), M(0xd7d2cb, { side: THREE.DoubleSide })), g);
    if (!BLUE) for (let k = 0; k < 8; k++) { const p = new THREE.Mesh(new THREE.SphereGeometry(1.8 + k * .25, 10, 8), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: .22, depthWrite: false })); p.position.set(Math.sin(k) * .6, 10, Math.cos(k) * .6); g.add(p); anim.plumes.push(p); }
    world.add(g);
    label('Cooling tower', 'uses water', [18, 11.5, -22], cls('evaporative'));
    if (failed === 'evaporative') label('Part of the tower broken', '', [18, 9, -22], 'alert', true);
    pipe([[11, 3.4, -1.6], [14, 3.6, -12], [16.4, 2, -19.5]], true, .2);
    pipe([[19.6, .7, -19.3], [15, .7, -11], [11.8, .7, -1.8]], false, .2);
  }

  // sky panels (west yard)
  const rad = has('radiative_sky');
  if (rad) {
    const area = rad.area_m2_per_MW ?? 2000, count = clamp(Math.round(area / 62), 4, 66), cols = 6;
    const pm = envName === 'night' ? M(0xe8f1ff, { emissive: 0x2a5cff, emissiveIntensity: .35, metalness: .2, roughness: .15 }) : M(0xf3f1ee, { metalness: .25, roughness: .12 });
    const rows = Math.ceil(count / cols);
    for (let k = 0; k < count; k++) {
      const c = k % cols, r = Math.floor(k / cols);
      const x = -40 + c * 3.8, z = -14 + r * 2.8;
      const p = add(at(new THREE.Mesh(new THREE.BoxGeometry(3.4, .08, 2), failed === 'radiative_sky' && k >= count * .75 ? M(0xd9503f) : pm), x, 1.2, z));
      p.rotation.x = -.2;
      add(at(new THREE.Mesh(new THREE.CylinderGeometry(.05, .05, 1.2), M(0x777b82)), x, .6, z));
    }
    label('Sky-cooling panels', `${num(area)} m² per MW`, [-30, 3.6, -15.5], cls('radiative_sky'));
    if (failed === 'radiative_sky') label('Quarter of panels broken', '', [-30, 3.6, -11], 'alert', true);
    pipe([[-6, 6, -19], [-14, 3.4, -16], [-18, 1.4, -15], [-40, 1.4, -15]], true, .16);
    pipe([[-40, .6, -14 + rows * 2.8], [-18, .6, -14 + rows * 2.8], [-14, .6, -6], [10.6, .6, -1.4]], false, .16);
  }

  // cold-water storage tank
  const hrs = d.thermal_storage_hours || 0;
  if (hrs > 0) {
    const R = 1.8 + Math.min(hrs, 24) * .14, Ht = 3.4 + Math.min(hrs, 24) * .38;
    const tank = add(at(new THREE.Mesh(new THREE.CylinderGeometry(R, R, Ht, 40), M(0xe9e6e1, { metalness: .5, roughness: .35, transparent: !BLUE, opacity: .5 })), -4, Ht / 2 + .2, -21));
    if (!BLUE) {
      const lvl = clamp(fx.storage ?? .6, .03, 1);
      add(at(new THREE.Mesh(new THREE.CylinderGeometry(R - .15, R - .15, Ht * lvl, 40), M(0x5b88b0, { emissive: 0x23405c, emissiveIntensity: .4 })), -4, .2 + Ht * lvl / 2, -21), world, false);
      for (let k = 0; k < 4; k++) add(at(new THREE.Mesh(new THREE.TorusGeometry(R + .03, .06, 6, 40), M(0x9aa0a6)), -4, .8 + k * Ht / 4, -21), world, false).rotation.x = Math.PI / 2;
    }
    label('Cold-water tank', `${num(hrs, 1)} h of storage${fx.storageText ? ' · ' + fx.storageText : ''}`, [-4, Ht + 1.6, -21], cls('storage'));
    pipe([[10.6, 3.8, -1.8], [10.6, 4, -12], [0, 4, -17], [-4 + R, 3.8, -21]], true, .18);
    pipe([[-4 - R, 1, -21], [-9, 1, -16], [-9, 1, -9.4], [10, 1, -9.4], [11, 1, -1.8]], false, .18);
  }

  // ground loop (boreholes)
  const gl = has('ground_loop');
  if (gl) {
    const n = clamp(Math.round((gl.borehole_m_per_MW ?? 5000) / 150), 4, 40), cols = 8;
    for (let i = 0; i < n; i++) {
      const x = -40 + (i % cols) * 2.8, z = 11 + Math.floor(i / cols) * 2.4;
      add(at(new THREE.Mesh(new THREE.CylinderGeometry(.4, .4, .3), M(failed === 'ground_loop' && i >= n * .75 ? 0xd9503f : 0x5a5e66)), x, .35, z));
    }
    label('Underground pipes', `${n} wells, 150 m deep`, [-30, 2.4, 11 + Math.ceil(n / cols) * 2.4 + 1.6], cls('ground_loop'));
    if (failed === 'ground_loop') label('Quarter of wells broken', '', [-24, 2.4, 9], 'alert', true);
    pipe([[11, .7, 1.8], [11, .7, 8.6], [-2, .45, 10], [-40, .45, 10]], true, .16);
    pipe([[-40, .3, 13], [-2, .3, 12.8], [12, .6, 9.6], [12, .6, 2]], false, .16);
  }

  // sea / lake water
  if (has('water_body')) {
    if (!(ENV[envName] || {}).sea && !BLUE) { const sea = new THREE.Mesh(new THREE.PlaneGeometry(3000, 900), M(0x3b6f7c, { roughness: .2, metalness: .3 })); sea.rotation.x = -Math.PI / 2; sea.position.set(0, .3, -560); world.add(sea); }
    label('Sea or lake water', 'coastal sites only', [8, 3, -34], cls('water_body'));
    if (failed === 'water_body') label('Intake pump broken', '', [8, 5.5, -34], 'alert', true);
    pipe([[10.8, .6, -2], [9, .5, -20], [7, .3, -110]], false, .26);
    pipe([[11.8, .6, -2], [11, .5, -20], [10, .3, -110]], true, .26);
  }

  // heat reuse: neighbourhood that gets the heat
  if (has('heat_reuse')) {
    for (let i = 0; i < 10; i++) { const h = 2.4 + (i % 3) * .8; box(3, h, 3, 0xc9a27e, 60 + (i % 5) * 4.4, h / 2, 18 + Math.floor(i / 5) * 5); box(3.2, .5, 3.2, 0x7a4a3a, 60 + (i % 5) * 4.4, h + .25, 18 + Math.floor(i / 5) * 5); }
    label('Homes heated by the waste heat', '', [69, 6, 20], cls('heat_reuse'));
    pipe([[12, 1.2, 3], [30, 1.2, 14], [58, 1.2, 18]], true, .16);
  }

  // backup
  if (d.trim === 'chiller') {
    const on = !!fx.chillerOn;
    box(3.4, 2.6, 3.4, on ? 0xc8644a : 0x8a929c, 20, 1.5, 15, { emissive: on ? 0x8a2a10 : 0, emissiveIntensity: on ? .4 : 0 });
    label(on ? 'Backup chiller · ON' : 'Backup chiller', on ? 'using extra power' : 'off', [20, 4.2, 15], on ? 'alert' : cls('trim'));
    pipe([[12.2, 1.2, 1.4], [16, 1.2, 12], [18.2, 1.2, 15]], true, .14);
  } else if (d.trim === 'evaporative') {
    box(1.6, 3.4, 1.6, 0xcfc9c0, 20, 1.9, 15);
    label('Backup water cooler', 'uses water', [20, 4.6, 15], cls('trim'));
  } else {
    label('No backup cooling', '', [20, 1.4, 15], d.trim === 'none' ? 'alert' : cls('trim'));
  }

  if (fx.outage) label('Cooling has stopped', 'fans off, alarms on', [0, 13, 0], 'alert', true);
  if (fx.freezeRisk) label('Pipes could freeze', 'the lab test says the coolant freezes', [26, 7, 0], 'alert', true);
  anim.flow = fx.outage ? 0 : envName === 'heat' ? 1.5 : 1;
  anim.fanSpeed = fx.outage ? 0 : fx.fanSpeed ?? (envName === 'heat' ? 9 : envName === 'night' || envName === 'freeze' ? 2.5 : 5);
  anim.alarm = !!fx.outage || !!fx.overheat;
  if (fx.outage) anim.plumes.forEach(p => p.visible = false);
}

function buildScale(fx) {
  const gm = new THREE.LineBasicMaterial({ color: 0x5b6b4a, transparent: true, opacity: .45 });
  for (let i = -5; i < 5; i++) for (let j = -5; j < 5; j++) {
    if (i === 0 && j === 0) continue;
    const b = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(92, 4, 66)), gm);
    b.position.set(i * 100, 2, j * 76); world.add(b);
  }
  label('100 MW campus', `${num(fx.hectares ?? 0, 1)} ha of outdoor cooling gear · each outline = one pilot`, [0, 40, -420], '', true);
  label('This 1 MW pilot', '', [0, 14, 0], '', true);
}

function scene3d(design, envName, fx = {}, opts = {}) {
  clearWorld();
  BLUE = envName === 'blueprint';
  document.body.classList.toggle('blueprint', BLUE);
  const E = ENV[envName] || ENV.day;
  applySky(opts.sky || E);
  buildSite(E, { clouds: opts.clouds ?? (envName === 'day' ? .3 : envName === 'humid' ? .8 : envName === 'freeze' ? .6 : 0),
    precip: opts.precip ?? (E.snow ? 'snow' : null), sea: opts.sea });
  if (design) {
    if (envName === 'scale') { const keep = ui.labels; ui.labels = false; buildDesign(design, 'day', fx); ui.labels = keep; buildScale(fx); }
    else buildDesign(design, envName, fx);
  } else {
    box(26, .5, 16, 0x9a9da2, 0, .35, 0);
    label('Empty plot', 'ready for a 1 MW pilot data center', [0, 3, 0], '', true);
  }
}
function applySky(E) {
  skyMat.uniforms.a.value.set(E.top); skyMat.uniforms.b.value.set(E.bot);
  scene.fog.color.set(E.bot); scene.fog.near = E.fog[0]; scene.fog.far = E.fog[1];
  scene.background = new THREE.Color(E.bot);
  if (E.hemi) { hemi.color.set(E.hemi[0]); hemi.groundColor.set(E.hemi[1]); hemi.intensity = E.hemi[2]; }
  if (E.sun) { sun.color.set(E.sun); sun.intensity = E.sunI; }
  if (BLUE) { hemi.intensity = 1; sun.intensity = .6; }
  renderer.shadowMap.enabled = !BLUE;
}
function moveCam(key) { const c = CAM[key] || CAM.overview; camGoal = { pos: new THREE.Vector3(...c[0]), target: new THREE.Vector3(...c[1]) }; }

// =====================================================================
// Story
// =====================================================================
const CHAPTERS = [
  { t: 'Learn from the past', s: 'What already exists' },
  { t: 'Ideas on paper', s: 'Six ways of thinking' },
  { t: 'Pick the best idea', s: 'Before spending lab time' },
  { t: 'Build and test', s: '10 tests + fixes' },
  { t: 'Result', s: 'What it achieved' },
];
let R = null, steps = [], cur = 0, playing = false, speed = 1, timer = null, mode = 'story';

function diffDesign(a, b) {
  if (!a || !b) return [];
  const out = [];
  if (a.chip_interface !== b.chip_interface) out.push('chip');
  if ((a.thermal_storage_hours || 0) !== (b.thermal_storage_hours || 0)) out.push('storage');
  if (a.trim !== b.trim) out.push('trim');
  if (Math.abs(a.supply_temp_C - b.supply_temp_C) >= 1) out.push('temp');
  const ma = Object.fromEntries((a.heat_rejection || []).map(m => [m.method, JSON.stringify(m)]));
  const mb = Object.fromEntries((b.heat_rejection || []).map(m => [m.method, JSON.stringify(m)]));
  for (const k of new Set([...Object.keys(ma), ...Object.keys(mb)])) if (ma[k] !== mb[k]) out.push(k);
  return out;
}
const PART = { chip: 'chip cooling', storage: 'cold-water tank', trim: 'backup', temp: 'liquid temperature', dry_cooler: 'fan coolers',
  adiabatic_dry: 'fan coolers with mist', evaporative: 'cooling tower', radiative_sky: 'sky panels', ground_loop: 'underground pipes',
  water_body: 'sea/lake water', heat_reuse: 'heat reuse' };

function buildSteps(r) {
  const s = [{ ch: 0, kind: 'intro' }, { ch: 0, kind: 'study' }];
  r.pages.forEach((p, i) => s.push({ ch: 1, kind: 'page', i }));
  s.push({ ch: 2, kind: 'choose' });
  s.push({ ch: 3, kind: 'build', design: r.initial.design });
  r.initial.results.forEach((t, i) => s.push({ ch: 3, kind: 'test', design: r.initial.design, test: t, all: r.initial.results, upto: i }));
  let d = r.initial.design, res = r.initial.results;
  for (const e of r.experiments) {
    const target = res.find(x => x.id === e.target_id);
    s.push({ ch: 3, kind: 'exp', e, design: e.design_after, target, changed: diffDesign(e.design_before, e.design_after) });
    if (e.kept) { d = e.design_after; res = e.results_after; }
    s.push({ ch: 3, kind: 'expres', e, design: d, results: res, changed: e.kept ? diffDesign(e.design_before, e.design_after) : [] });
  }
  s.push({ ch: 4, kind: 'final', design: r.final.design, results: r.final.results });
  return s;
}
function fxFor(test, design) {
  const fx = {}, rd = test?.readings || {};
  if (!test) return fx;
  if (test.id === 'equipment_failure') { fx.failed = (design.heat_rejection || []).find(m => m.method !== 'heat_reuse')?.method; fx.chillerOn = rd.peak_power_with_failure > rd.peak_power_normal + .01; }
  if (test.id === 'heat_wave') { fx.chillerOn = (rd.extra_chiller_hours || 0) > 0; fx.storage = .1; fx.storageText = 'nearly empty by afternoon'; }
  if (test.id === 'outage') { fx.outage = true; fx.storage = .5; }
  if (test.id === 'freeze' && !test.passed) fx.freezeRisk = true;
  if (test.id === 'scale_up') fx.hectares = rd.land_100MW_hectares;
  fx.overheat = !test.passed && /overheat/i.test(test.why);
  return fx;
}
function statsHTML(rows, title) {
  return `<div class="eyebrow">${esc(title)}</div>` + rows.filter(r => r && r[1] !== undefined && r[1] !== null && r[1] !== '').map(([l, v, u, c = '']) =>
    `<div class="stat"><div class="l">${esc(l)}</div><div class="v ${c}"${String(v).length > 16 ? ' style="font-size:15px;line-height:1.35;font-weight:600"' : ''}>${esc(typeof v === 'number' ? num(v, Math.abs(v) < 10 ? 2 : 0) : v)}${u ? `<small>${esc(u)}</small>` : ''}</div></div>`).join('');
}
function passCount(res) { return res.filter(r => r.passed).length; }

function show(i, instant = false) {
  cur = clamp(i, 0, steps.length - 1);
  const st = steps[cur];
  const T = (id) => TESTS[id] || { title: id, ask: '' };
  let eyebrow = '', title = '', body = '', why = '', nums = '', env = 'day', design = st.design || null, fx = {}, cam = 'overview';

  if (st.kind === 'intro') {
    eyebrow = 'The problem';
    title = 'AI data centers use huge amounts of water to stay cool';
    body = 'Most cool their servers by evaporating water: about 2 litres for every kWh of computing. In early 2026, 75 US projects worth about $130 billion were blocked or delayed, with water among the reasons.';
    why = '<b>The goal:</b> find a design that uses no water and less energy than today\'s best, works from Phoenix to Finland, and is genuinely new.';
    nums = statsHTML([['Water used by evaporative cooling', 2, 'L per kWh'], ['US data center water use (2023)', '17.4', 'billion gallons'], ["Microsoft's zero-water design", 0, 'L per kWh', 'good']], 'Real-world numbers');
    design = null; cam = 'site';
  } else if (st.kind === 'study') {
    const s = R.study;
    eyebrow = 'Chapter 1 · Learn from the past';
    title = `The AI studies ${s.past_designs ? num(s.past_designs) + ' earlier designs' : 'how cooling works today'}`;
    body = 'Before inventing, it reads a knowledge base of real systems (Google, Meta, Microsoft, Lefdal Mine) from 2011 to 2027, its own earlier attempts, and lessons measured in past lab tests.';
    why = (s.lessons || []).length ? `<b>One lesson it learned:</b> ${esc(s.lessons[0])}` : '<b>Why:</b> good inventors don\'t start from zero; they start from what already failed.';
    nums = statsHTML([['Past designs tested', s.past_designs || 0, ''], ['Real systems in its knowledge', '15+', ''], ['Lessons from earlier lab work', (s.lessons || []).length, '']], 'What it knows');
    design = null; cam = 'site';
  } else if (st.kind === 'page') {
    const p = R.pages[st.i], nk = p.napkin;
    eyebrow = `Chapter 2 · Idea ${st.i + 1} of ${R.pages.length} · thinking method: ${p.method}`;
    title = `“${p.key_insight || p.design.name}”`;
    body = esc(p.thought_experiment).slice(0, 360);
    why = `<b>Quick math on paper:</b> ${esc(p.napkin_math)}` + (p.deep_thinking ? `<br><b>Its thinking:</b> “${esc(p.deep_thinking.replace(/\s+/g, ' ').slice(0, 200))}…”` : '');
    nums = statsHTML([['Idea', p.design.name, ''], ['Quick checks passed', `${nk.passed} of ${nk.total}`, '', nk.passed === nk.total ? 'good' : nk.passed >= nk.total - 1 ? 'warn' : 'bad'],
      ...Object.entries(nk.hottest_day || {}).map(([k, v]) => [`Hours without a chiller on ${k[0].toUpperCase() + k.slice(1)}'s hottest day`, `${v.passive_hours_of_24} of 24`, '', v.passive_hours_of_24 >= 20 ? 'good' : 'warn'])], 'Paper check');
    env = 'blueprint'; design = p.design; cam = 'blueprint';
  } else if (st.kind === 'choose') {
    const c = R.choice, p = R.pages[c.index], nv = c.novelty || {};
    eyebrow = 'Chapter 3 · Pick the best idea';
    title = `It picks “${p.design.name}” to build`;
    body = esc(c.why);
    why = nv.closest_existing ? `<b>Closest thing that already exists:</b> ${esc(nv.closest_existing)}` : '';
    nums = statsHTML([['Ideas sketched', R.pages.length, ''], ['Novelty score', `${nv.novelty ?? '?'} / 10`, '', (nv.novelty ?? 0) >= 7 ? 'good' : 'warn'], ['Quick checks passed', `${p.napkin.passed} of ${p.napkin.total}`, '']], 'The choice');
    env = 'blueprint'; design = p.design; cam = 'blueprint';
  } else if (st.kind === 'build') {
    eyebrow = 'Chapter 4 · Build and test';
    title = `It builds ${design.name} as a 1 MW pilot data center`;
    body = esc(design.one_line || '') + ' ' + (design.how_it_works || []).slice(0, 2).map(esc).join(' ');
    why = '<b>Next:</b> 10 tough tests, the kind real engineers run before building anything.';
    nums = statsHTML(designNumbers(design), 'The prototype');
    cam = 'overview';
  } else if (st.kind === 'test') {
    const t = st.test, info = T(t.id);
    eyebrow = `Chapter 4 · Test ${st.upto + 1} of ${st.all.length}`;
    title = `${info.title} <span class="pill ${t.passed ? 'pass' : 'fail'}">${t.passed ? 'PASSED' : 'FAILED'}</span>`;
    body = esc(info.ask);
    why = `<b>Result:</b> ${esc(t.why)}`;
    nums = statsHTML(keyNumbers(t.id, t.readings || {}), 'Measurements');
    env = TEST_ENV[t.id] || 'day'; fx = fxFor(t, design); cam = env === 'day' ? 'overview' : env;
    if (t.id === 'scale_up') cam = 'scale';
  } else if (st.kind === 'exp') {
    const e = st.e, info = T(e.target_id);
    eyebrow = `Chapter 4 · Fix attempt ${e.n} · problem: ${info.title}`;
    title = `Idea: ${esc(e.hypothesis)}`;
    body = `<b>Change:</b> ${esc(e.change)}`;
    why = `<b>It predicts:</b> ${esc(e.prediction)}` + (e.thinking ? `<br><b>Its thinking:</b> “${esc(e.thinking.replace(/\s+/g, ' ').slice(0, 220))}…”` : '');
    nums = statsHTML([['Changing', st.changed.length ? st.changed.map(k => PART[k] || k).join(', ') : 'settings', ''], ...designNumbers(design).slice(0, 3)], 'The change (highlighted in blue)');
    env = TEST_ENV[e.target_id] || 'day'; fx = { ...fxFor(st.target, design), changed: st.changed };
    if (env === 'scale') env = 'day';
    cam = env === 'day' ? 'overview' : env;
  } else if (st.kind === 'expres') {
    const e = st.e;
    eyebrow = `Chapter 4 · Fix attempt ${e.n} · result`;
    title = e.kept ? `It worked: ${e.before} → ${e.after} tests passing <span class="pill pass">KEPT</span>`
      : `It didn't help: ${e.before} → ${e.after} tests <span class="pill fail">UNDONE</span>`;
    body = e.kept ? (e.target_passed ? 'The problem is fixed and nothing else broke, so the change stays.' : 'More tests pass overall, so the change stays, but the original problem isn\'t fully fixed yet.')
      : `After re-running all 10 tests, the change made things worse${(e.broke || []).length ? ` (it broke: ${e.broke.map(b => (TESTS[(R.tests.find(t => t.name === b) || {}).id] || { title: b }).title).join(', ')})` : ''}, so the AI puts the old version back.`;
    why = '<b>Why re-run every test?</b> A fix in one place can break something else, just like in real engineering.';
    nums = statsHTML([['Tests passing before', e.before, ''], ['Tests passing after', e.after, '', e.after > e.before ? 'good' : 'bad'], ['Decision', e.kept ? 'keep' : 'undo', '', e.kept ? 'good' : 'bad']], 'Result');
    design = st.design; fx = { changed: st.changed }; cam = 'overview';
  } else if (st.kind === 'final') {
    const p = passCount(st.results), fails = st.results.filter(r => !r.passed);
    eyebrow = 'Chapter 5 · Result';
    title = `${design.name} passed ${p} of ${st.results.length} lab tests`;
    body = esc(design.one_line || '') + (fails.length ? ` Still open: ${fails.map(f => ((TESTS[f.id] || {}).title || f.name).replace(/\?$/, '')).join(', ')}.` : ' It passed every test.');
    why = '<b>What this means:</b> an idea worth real engineering study, not a proven invention. The physics here is simplified.';
    nums = statsHTML([['Tests passed', `${p} of ${st.results.length}`, '', p === st.results.length ? 'good' : p >= 8 ? 'warn' : 'bad'], ['Fix attempts', R.experiments.length, ''], ['Fixes that worked', R.experiments.filter(e => e.kept).length, '', 'good'], ...designNumbers(design).slice(0, 1)], 'Final result');
    cam = 'site';
  }

  $('s-eyebrow').textContent = eyebrow;
  $('s-title').innerHTML = title;
  $('s-body').innerHTML = body;
  $('s-why').innerHTML = why;
  $('numbers').innerHTML = nums + `<button class="detailsbtn" id="openDetails">Show all details</button>`;
  $('openDetails').onclick = () => toggleDrawer(true);
  $('subtitle').textContent = design ? `Design: ${design.name}` : 'An AI inventor at work';
  renderChapters(st);
  $('barfill').style.width = (cur / (steps.length - 1)) * 100 + '%';
  $('count').textContent = `${cur + 1} / ${steps.length}`;
  if (!$('drawer').hidden) renderDrawer();
  scene3d(design, env, fx);
  moveCam(cam);
  if (instant) { camera.position.copy(camGoal.pos); controls.target.copy(camGoal.target); camGoal = null; }
}
function designNumbers(d) {
  const lim = { air: 27, cold_plate: 45, single_phase_immersion: 45, two_phase_immersion: 50, in_chip_microfluidic: 60 }[d.chip_interface] ?? 45;
  return [['Cooling liquid temperature', d.supply_temp_C, '°C'], ['Safety margin to chip limit', lim - d.supply_temp_C, '°C', lim - d.supply_temp_C >= 2 ? 'good' : 'bad'],
    ['Cold-water storage', d.thermal_storage_hours || 0, 'hours'], ['Backup', { chiller: 'chiller', evaporative: 'water cooler', none: 'none' }[d.trim] || d.trim, '']];
}
function renderChapters(st) {
  const sub = st.kind === 'page' ? `Idea ${st.i + 1} of ${R.pages.length}` : st.kind === 'test' ? `Test ${st.upto + 1} of 10` : (st.kind === 'exp' || st.kind === 'expres') ? `Fix attempt ${st.e.n}` : '';
  $('chapters').innerHTML = CHAPTERS.map((c, k) => `<div class="chap ${k < st.ch ? 'done' : ''} ${k === st.ch ? 'on' : ''}" data-ch="${k}">
    <div class="n">${k < st.ch ? '✓' : k + 1}</div><div><b>${c.t}</b><small>${c.s}</small>${k === st.ch && sub ? `<div class="sub">${sub}</div>` : ''}</div></div>`).join('');
  document.querySelectorAll('.chap').forEach(el => el.onclick = () => { const j = steps.findIndex(s => s.ch === +el.dataset.ch); if (j >= 0) { setPlay(false); show(j); } });
}
function toggleDrawer(on) {
  $('drawer').hidden = !on; $('numbers').hidden = on || mode !== 'story';
  if (on) renderDrawer();
}
function renderDrawer() {
  const st = steps[cur];
  let res = st.kind === 'test' ? st.all.map((r, k) => k <= st.upto ? r : null) : st.results || (st.kind === 'exp' ? null : null);
  if (!res) { const prev = steps.slice(0, cur + 1).reverse().find(s => s.results || s.all); res = prev ? (prev.results || prev.all) : null; }
  let h = `<button class="detailsbtn" style="margin:0 0 10px" id="closeDetails">← Back to summary</button><h3>All details</h3>`;
  if (res) h += `<div class="eyebrow">Lab tests</div>` + R.tests.map((t, k) => {
    const r = res[k]; const s = !r ? '' : r.passed ? 'pass' : 'fail';
    return `<div class="trow"><div class="dot ${s}">${!r ? k + 1 : r.passed ? '✓' : '✕'}</div><div><b>${esc((TESTS[t.id] || {}).title || t.name)}</b><br><span style="color:var(--muted)">${r ? esc(r.why) : 'not run yet'}</span></div></div>`;
  }).join('');
  const t = st.test || st.target;
  if (t && t.readings) h += `<div class="eyebrow" style="margin-top:16px">Raw readings · ${esc(t.name)}</div>` + Object.entries(t.readings).map(([k, v]) =>
    `<div class="kv"><span>${esc(k.replace(/_/g, ' '))}</span><span>${esc(typeof v === 'object' ? JSON.stringify(v).replace(/[{}"]/g, '').replace(/,/g, ', ') : v)}</span></div>`).join('');
  const d = st.design;
  if (d) h += `<div class="eyebrow" style="margin-top:16px">Design sheet · ${esc(d.name)}</div><ol style="padding-left:18px;color:var(--soft);font-size:13px;margin:8px 0">${(d.how_it_works || []).map(x => `<li>${esc(x)}</li>`).join('')}</ol>` +
    [['chip cooling', d.chip_interface], ['liquid', `${d.coolant}, ${d.supply_temp_C}°C → ${d.supply_temp_C + d.delta_T_C}°C`], ['outdoor cooling', (d.heat_rejection || []).map(m => m.method).join(', ')], ['storage', `${d.thermal_storage_hours} h`], ['backup', d.trim]]
      .map(([k, v]) => `<div class="kv"><span>${k}</span><span>${esc(String(v).replace(/_/g, ' '))}</span></div>`).join('');
  $('drawer').innerHTML = h;
  $('closeDetails').onclick = () => toggleDrawer(false);
}
function setPlay(on) {
  playing = on; $('play').textContent = on ? '❚❚ Pause' : '▶ Play';
  clearInterval(timer);
  if (on) timer = setInterval(() => { if (cur >= steps.length - 1) setPlay(false); else show(cur + 1); }, 7000 / speed);
}

// =====================================================================
// Live weather mode
// =====================================================================
const CITIES = {
  phoenix: ['Phoenix, Arizona', 33.45, -112.07], dallas: ['Dallas, Texas', 32.78, -96.80], ashburn: ['Ashburn, Virginia', 39.04, -77.49],
  toronto: ['Toronto, Ontario', 43.65, -79.38], queretaro: ['Querétaro, Mexico', 20.59, -100.39], santiago: ['Santiago, Chile', -33.45, -70.67],
  singapore: ['Singapore', 1.35, 103.82], dublin: ['Dublin, Ireland', 53.35, -6.26], hamina: ['Hamina, Finland', 60.57, 27.20],
};
const CHIP = { air: [27, .08], cold_plate: [45, .025], single_phase_immersion: [45, .02], two_phase_immersion: [50, .015], in_chip_microfluidic: [60, .03] };
let SITES = {}, liveTimer = null, liveDesign = null;

function wetBulb(t, rh) {
  rh = clamp(rh, 5, 99);
  return t * Math.atan(.151977 * Math.sqrt(rh + 8.313659)) + Math.atan(t + rh) - Math.atan(rh - 1.676331) + .00391838 * rh ** 1.5 * Math.atan(.023101 * rh) - 4.686035;
}
function coolable(sink, approach, ts, tr) { if (sink + approach <= ts) return 1; if (sink + approach >= tr) return 0; return (tr - (sink + approach)) / (tr - ts); }
// One-hour version of physics.py: what share of the heat each part handles right now.
function liveState(d, w, site) {
  const [lim, pump] = CHIP[d.chip_interface] || CHIP.cold_plate;
  const ts = d.supply_temp_C, tr = ts + d.delta_T_C, load = 1 + pump, twb = wetBulb(w.t, w.rh);
  let rem = load, water = 0, over = pump + .05;
  const parts = [];
  for (const m of d.heat_rejection || []) {
    let cap = 0, fan = .01;
    if (m.method === 'dry_cooler' || m.method === 'adiabatic_dry') {
      const os = m.oversize ?? 1, ap = Math.max(6 / os, 1.5);
      cap = coolable(w.t, ap, ts, tr) * load; fan = .015 / os ** 1.5;
      if (m.method === 'adiabatic_dry' && cap < rem) {
        const te = w.t - .8 * (w.t - twb), cw = coolable(te, ap, ts, tr) * load, extra = Math.min(cw, rem) - Math.min(cap, rem);
        if (extra > 0) { water += extra * 3600 / (1.005 * 10) * 1.005 * (w.t - te) / 2430; cap = cw; }
      }
    } else if (m.method === 'evaporative') { cap = coolable(twb + 0, 4, ts, tr) * load; }
    else if (m.method === 'radiative_sky') {
      const hum = clamp(1 - .5 * (w.rh - 30) / 70, .4, 1), clear = 1 - (w.cloud ?? 30) / 130;
      const wm2 = Math.min((w.isDay ? 35 : 70) * clear * hum + 5 * Math.max((ts + tr) / 2 - w.t, 0), 250);
      cap = (m.area_m2_per_MW ?? 2000) * wm2 / 1e6; if ((ts + tr) / 2 < w.t - 3) cap *= .3; fan = .005;
    } else if (m.method === 'ground_loop') { cap = coolable((site.temp_mean ?? 12) + 1, 4, ts, tr) * (m.borehole_m_per_MW ?? 5000) * 40 / 1e6; }
    else if (m.method === 'water_body') { cap = site.water_body ? coolable(site.water_body.temp_mean, 3, ts, tr) * load : 0; }
    else if (m.method === 'heat_reuse') { cap = Math.min((site.district_heat_demand ?? 0) * (.1 + clamp((16 - w.t) / 16, 0, 1)), 1); fan = 0; }
    const used = Math.min(cap, rem);
    rem -= used; over += used * fan;
    if (m.method === 'evaporative') water += used * 3600 / 2430 * (1 + 1 / 3);
    if (used > .001) parts.push([m.method, used / load]);
  }
  let storage = 'idle', chiller = 0, overheat = 0;
  if (rem > 1e-3 && (d.thermal_storage_hours || 0) > 0) { storage = 'helping now'; const s = Math.min(rem, .6 * Math.min(1, d.thermal_storage_hours / 4)); parts.push(['storage', s / load]); rem -= s; }
  else if (rem <= 1e-3 && (d.thermal_storage_hours || 0) > 0) storage = 'charging';
  if (rem > 1e-3) {
    if (d.trim === 'chiller') { const tc = ts - 3 + 273.15, th = w.t + 12 + 273.15; const cop = clamp(.5 * tc / Math.max(th - tc, .1), 2, 10); over += rem / cop; chiller = rem / load; }
    else if (d.trim === 'evaporative') { water += rem * 3600 / 2430 * (1 + 1 / 3); parts.push(['evaporative backup', rem / load]); }
    else overheat = rem / load;
  }
  return { parts, chiller, overheat, storage, water, pue: 1 + over, margin: lim - ts, twb };
}
async function fetchWeather(key) {
  const [, lat, lon] = CITIES[key];
  const url = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=temperature_2m,relative_humidity_2m,is_day,cloud_cover,precipitation,snowfall,weather_code,wind_speed_10m&timezone=auto`;
  const r = await fetch(url); if (!r.ok) throw new Error(r.status);
  const j = await r.json(), c = j.current;
  return { t: c.temperature_2m, rh: c.relative_humidity_2m, isDay: !!c.is_day, cloud: c.cloud_cover, precip: c.precipitation, snow: c.snowfall, code: c.weather_code, wind: c.wind_speed_10m, time: c.time, tz: j.timezone_abbreviation };
}
function wxText(w) {
  const c = w.code;
  const d = c === 0 ? 'Clear' : c <= 3 ? 'Partly cloudy' : c <= 48 ? 'Fog' : c <= 67 ? 'Rain' : c <= 77 ? 'Snow' : c <= 82 ? 'Showers' : c <= 86 ? 'Snow showers' : 'Thunderstorm';
  const icon = !w.isDay ? (c <= 3 ? '🌙' : '☁️') : c === 0 ? '☀️' : c <= 3 ? '⛅' : c <= 48 ? '🌫️' : c <= 67 || (c >= 80 && c <= 82) ? '🌧️' : c <= 86 ? '❄️' : '⛈️';
  return [d, icon];
}
function liveSky(w) {
  const day = w.isDay, cloudy = (w.cloud ?? 0) / 100;
  const hot = w.t >= 35, cold = w.t <= 0;
  const base = !day ? ENV.night : hot ? ENV.heat : cold ? ENV.freeze : ENV.day;
  const sky = { ...base };
  if (day && cloudy > .5) { sky.top = new THREE.Color(sky.top).lerp(new THREE.Color(0x9aa3ad), cloudy - .3).getHex(); sky.sunI = base.sunI * (1.2 - cloudy); }
  return sky;
}
async function runLive(key) {
  const site = SITES[key] || {}, d = liveDesign;
  $('wx').innerHTML = `<div class="s">Getting today's weather…</div>`;
  let w, sample = false;
  try { w = await fetchWeather(key); }
  catch (e) {
    sample = true;
    const m = new Date().getMonth(), summer = [5, 6, 7].includes(m);
    w = { t: (site.temp_mean ?? 15) + (summer ? site.seasonal_amp ?? 8 : 0), rh: site.rh_mean ?? 50, isDay: true, cloud: 20, precip: 0, snow: 0, code: 1 };
  }
  const [desc, icon] = wxText(w);
  $('wx').innerHTML = `<div style="font-size:34px">${icon}</div><div><div class="t">${num(w.t, 1)}°C</div><div class="s">${desc} · humidity ${Math.round(w.rh)}%${w.wind != null ? ` · wind ${Math.round(w.wind)} km/h` : ''}</div><div class="s" style="color:var(--muted)">${sample ? 'Sample weather (couldn\'t reach the weather service)' : `Live · ${String(w.time || '').replace('T', ' ')} ${w.tz || ''}`}</div></div>`;
  const s = liveState(d, w, site);
  const passive = s.parts.reduce((a, [, f]) => a + f, 0);
  const status = s.overheat > 0 ? ['Not enough cooling right now', 'bad'] : s.chiller > .01 ? ['Backup chiller is helping', 'warn'] : s.water > .05 ? ['Cooling, but using some water', 'warn'] : ['Cooling with no water and no chiller', 'good'];
  $('lstatus').innerHTML = `<span class="${status[1]}">${status[0]}</span>`;
  const seg = [...s.parts.map(([k, f]) => [PART[k] || k, f, k === 'storage' ? '#7fa3bd' : '#4fd18b']), ...(s.chiller ? [['backup chiller', s.chiller, '#ffbf5a']] : []), ...(s.overheat ? [['not covered', s.overheat, '#ff6b5e']] : [])];
  $('lmeters').innerHTML = `
    <div class="meter"><div class="top"><span>Where the heat goes right now</span></div>
      <div class="track">${seg.map(([n, f, c]) => `<i style="width:${clamp(f, 0, 1) * 100}%;background:${c}" title="${esc(n)}"></i>`).join('')}</div>
      <div style="font-size:12px;color:var(--muted);margin-top:6px">${seg.map(([n, f, c]) => `<span style="color:${c}">●</span> ${esc(n)} ${Math.round(f * 100)}%`).join(' &nbsp; ')}</div></div>
    ${[['Energy overhead (PUE) right now', num(s.pue, 3), s.pue <= 1.1 ? 'good' : 'warn'], ['Water use right now', `${num(s.water, 2)} L/kWh`, s.water <= .05 ? 'good' : 'warn'],
       ['Safety margin to chip limit', `${num(s.margin, 0)}°C`, s.margin >= 2 ? 'good' : 'bad'], ['Cold-water tank', (d.thermal_storage_hours || 0) > 0 ? s.storage : 'none', '']]
      .map(([l, v, c]) => `<div class="kv"><span>${l}</span><span class="${c}">${v}</span></div>`).join('')}`;
  $('lnote').textContent = `Design: ${d.name}. Wet-bulb temperature ${num(s.twb, 1)}°C. Checked against the same simplified model as the lab; updates every 10 minutes.`;
  const sky = liveSky(w);
  const env = !w.isDay ? 'night' : w.t >= 35 ? 'heat' : w.t <= 0 ? 'freeze' : (w.rh >= 75 && w.t >= 25) ? 'humid' : 'day';
  scene3d(d, env, { chillerOn: s.chiller > .01, overheat: s.overheat > 0, storage: s.storage === 'charging' ? .85 : s.storage === 'helping now' ? .35 : .6,
    storageText: s.storage, fanSpeed: 1.5 + 8 * clamp(passive, 0, 1) }, {
    sky, clouds: (w.cloud ?? 0) / 100, precip: (w.snow > 0 || (w.precip > 0 && w.t <= 0)) ? 'snow' : w.precip > 0 ? 'rain' : null,
    sea: !!(SITES[key] || {}).water_body });
  $('subtitle').textContent = `Live: ${CITIES[key][0]} · design ${d.name}`;
}
function setMode(m) {
  mode = m;
  $('m-story').classList.toggle('on', m === 'story'); $('m-live').classList.toggle('on', m === 'live');
  for (const id of ['chapters', 'story', 'legend']) $(id).hidden = m !== 'story';
  $('numbers').hidden = m !== 'story' || !$('drawer').hidden; $('drawer').hidden = true;
  $('live').hidden = m !== 'live'; $('liveintro').hidden = m !== 'live';
  clearInterval(liveTimer);
  if (m === 'live') {
    setPlay(false);
    runLive($('city').value); moveCam('site');
    liveTimer = setInterval(() => runLive($('city').value), 10 * 60 * 1000);
  } else show(cur);
}

// =====================================================================
// Animation
// =====================================================================
const tmp = new THREE.Object3D();
let last = performance.now();
function loop(now) {
  const dt = clamp((now - last) / 1000, 0, .1); last = now; anim.t += dt;
  const t = anim.t;
  for (const p of anim.pipes) {
    for (let i = 0; i < p.n; i++) { const u = ((((i / p.n) + t * .045 * anim.flow) % 1) + 1) % 1; p.curve.getPointAt(u, tmp.position); tmp.updateMatrix(); p.dots.setMatrixAt(i, tmp.matrix); }
    p.dots.instanceMatrix.needsUpdate = true;
  }
  anim.fans.forEach(f => f.rotation.y += dt * anim.fanSpeed);
  if (anim.alarm) anim.alarms.forEach(l => l.material.color.setHex(Math.sin(t * 6) > 0 ? 0xff4a3a : 0x3a1010));
  anim.plumes.forEach((p, i) => { p.position.y = 10 + ((t * .8 + i * 1.4) % 11); p.material.opacity = .24 * (1 - (p.position.y - 10) / 11); });
  if (anim.precip) { const a = anim.precip.geometry.attributes.position; for (let i = 0; i < a.count; i++) { let y = a.getY(i) - dt * anim.precipSpeed; if (y < 0) y += 70; a.setY(i, y); } a.needsUpdate = true; }
  if (camGoal) {
    const k = 1 - Math.pow(.04, dt);
    camera.position.lerp(camGoal.pos, k); controls.target.lerp(camGoal.target, k);
    if (camera.position.distanceTo(camGoal.pos) < .3) camGoal = null;
  }
  controls.update();
  renderer.render(scene, camera); labelR.render(scene, camera);
  requestAnimationFrame(loop);
}
addEventListener('resize', () => { viewOffset(); renderer.setSize(innerWidth, innerHeight); labelR.setSize(innerWidth, innerHeight); });

// =====================================================================
// Start
// =====================================================================
async function start() {
  try {
    const src = params.get('replay'); if (!src) throw 0;
    const r = await fetch(src); if (!r.ok) throw 0;
    R = await r.json();
  } catch {
    $('msg').innerHTML = 'Couldn\'t load a session.<br><br>In your cooling-lab folder run <code>python3 replay.py --demo</code> or, after a workshop session, <code>python3 replay.py</code>.';
    return;
  }
  try { const s = await fetch('/sites.json'); if (s.ok) { SITES = await s.json(); delete SITES._note; } } catch {}
  SITES.toronto = SITES.toronto || { temp_mean: 9.4, seasonal_amp: 13, rh_mean: 70, water_body: { temp_mean: 10 }, district_heat_demand: .3 };
  liveDesign = R.final.design;
  $('msg').remove();
  steps = buildSteps(R);
  $('city').innerHTML = Object.entries(CITIES).map(([k, [n]]) => `<option value="${k}">${n}</option>`).join('');
  $('city').value = params.get('city') || 'phoenix';
  $('city').onchange = () => runLive($('city').value);
  for (const id of ['top', 'chapters', 'numbers', 'story', 'legend']) $(id).hidden = false;
  if (R.mock) { $('flag').hidden = false; $('flag').textContent = 'demo · test data from a fake model'; }

  $('prev').onclick = () => { setPlay(false); show(cur - 1); };
  $('next').onclick = () => { setPlay(false); show(cur + 1); };
  $('play').onclick = () => setPlay(!playing);
  $('speed').onclick = () => { speed = speed === 1 ? 2 : speed === 2 ? .5 : 1; $('speed').textContent = speed + '×'; if (playing) setPlay(true); };
  $('bar').onclick = e => { const r = $('bar').getBoundingClientRect(); setPlay(false); show(Math.round((e.clientX - r.left) / r.width * (steps.length - 1))); };
  $('m-story').onclick = () => setMode('story');
  $('m-live').onclick = () => setMode('live');
  $('t-labels').onclick = () => { ui.labels = !ui.labels; $('t-labels').classList.toggle('on', ui.labels); mode === 'live' ? runLive($('city').value) : show(cur); };
  $('t-roof').onclick = () => { ui.roof = !ui.roof; $('t-roof').classList.toggle('on', ui.roof); if (anim.roof) anim.roof.visible = ui.roof; };
  $('t-help').onclick = () => { $('intro').hidden = false; };
  $('go-story').onclick = () => { $('intro').hidden = true; setMode('story'); show(0, true); setPlay(true); };
  $('go-live').onclick = () => { $('intro').hidden = true; setMode('live'); };
  addEventListener('keydown', e => {
    if (mode !== 'story' || !$('intro').hidden) return;
    if (e.key === 'ArrowRight') { setPlay(false); show(cur + 1); }
    else if (e.key === 'ArrowLeft') { setPlay(false); show(cur - 1); }
    else if (e.key === ' ') { e.preventDefault(); setPlay(!playing); }
  });

  if (params.get('clean')) {                // video / screenshot mode: 3D only
    document.body.classList.add('clean');
    if (params.get('nolabels')) { ui.labels = false; }
  }
  const startStep = params.get('step');
  if (params.get('mode') === 'live') { setMode('live'); }
  else { show(startStep ? +startStep : 0, true); if (!startStep && params.get('intro') !== '0' && !params.get('clean')) $('intro').hidden = false; }
  window.__ready = true;
  window.__steps = steps;
}
requestAnimationFrame(loop);
start();
