// MikuMikuDance motions (.vmd) on her VRM body.
//
// A VMD keys an MMD model's bones by their Japanese names (センター, 上半身, 右腕...), in MMD's
// left-handed space, with a Bezier curve per key. Here it's turned into an ordinary three.js clip on
// her normalized VRM bones, baked at 30 frames a second, so it plays, fades, queues and makes pictures
// exactly like a .vrma.
//
// What the translation does:
//   - left-handed -> right-handed (z of positions, x and y of rotations, as three.js's MMD loader did)
//   - MMD's bone layout -> VRM's (MMD's upper and lower body both hang off the centre; VRM's spine
//     hangs off the hips; twist bones fold into the arm they turn)
//   - MMD models stand with their arms angled down, VRoid models in a T-pose: the arms get that angle
//     added in, and everything below them is turned the same way, so the motion looks right on her
//   - most dances move the feet with IK targets (足ＩＫ, つま先ＩＫ) rather than rotating the legs:
//     a two-bone IK solve puts her ankles on those targets, knees bending forward, her feet facing
//     where the dance points them
//   - MMD units -> her size, by leg length
//   - elbows bend only as elbows do, and a big twist along the upper arm (which wrings her shoulder) is
//     carried by the forearm instead when the elbow is fairly straight
//   - her lowest foot is put on the floor (motions made on a model with higher ankles float her)
//   - fingers keep their curl, but lose any twist along their length and keep their spread small
//     (converted motions often twist fingers in ways a hand can't)
// Face keys (あ, まばたき...) are left out for now: her own face, voice mouth and blinking carry on.

import * as THREE from "./lib/three.module.js";

const FPS = 30;
const MMD_LEG = 10;               // an MMD model's hip-to-ankle length in MMD units (about 0.8 m)
const ARM_DOWN = 35 * Math.PI / 180;

export function isVMD(buffer) {
  return new TextDecoder("ascii").decode(new Uint8Array(buffer, 0, Math.min(20, buffer.byteLength))) === "Vocaloid Motion Data";
}

export function parseVMD(buffer) {
  const dv = new DataView(buffer), sjis = new TextDecoder("shift-jis");
  const name = (o, n) => { const b = new Uint8Array(buffer, o, n); const z = b.indexOf(0); return sjis.decode(z < 0 ? b : b.subarray(0, z)); };
  if (!isVMD(buffer)) throw new Error("that file isn't a VMD motion");
  let o = 50;
  const count = dv.getUint32(o, true); o += 4;
  const bones = new Map();
  let last = 0;
  for (let i = 0; i < count; i++, o += 111) {
    const b = name(o, 15), f = dv.getUint32(o + 15, true);
    const pos = [dv.getFloat32(o + 19, true), dv.getFloat32(o + 23, true), -dv.getFloat32(o + 27, true)];
    const rot = [-dv.getFloat32(o + 31, true), -dv.getFloat32(o + 35, true), dv.getFloat32(o + 39, true), dv.getFloat32(o + 43, true)];
    const ip = new Uint8Array(buffer, o + 47, 64);
    const curve = j => [ip[j] / 127, ip[j + 8] / 127, ip[j + 4] / 127, ip[j + 12] / 127];   // x1, x2, y1, y2
    if (!bones.has(b)) bones.set(b, []);
    bones.get(b).push({ f, pos, rot, cx: curve(0), cy: curve(1), cz: curve(2), cr: curve(3) });
    last = Math.max(last, f);
  }
  for (const keys of bones.values()) {
    keys.sort((a, b) => a.f - b.f);
    for (let i = keys.length - 1; i > 0; i--) if (keys[i].f === keys[i - 1].f) keys.splice(i - 1, 1);   // the later key wins
  }
  return { bones, frames: last };
}

// MMD's Bezier easing between two keys (three.js's MMD loader did the same, by bisection).
function ease([x1, x2, y1, y2], x) {
  if (x1 === y1 && x2 === y2) return x;
  let c = 0.5, t = c, s = 1 - t, a = 0, b = 0, ttt = 0;
  for (let i = 0; i < 15; i++) {
    a = 3 * s * s * t; b = 3 * s * t * t; ttt = t * t * t;
    const ft = a * x1 + b * x2 + ttt - x;
    if (Math.abs(ft) < 1e-5) break;
    c /= 2; t += ft < 0 ? c : -c; s = 1 - t;
  }
  return a * y1 + b * y2 + ttt;
}

// One bone's local position and rotation at a frame.
function sample(keys, f, outP, outQ) {
  if (!keys || !keys.length) { outP.set(0, 0, 0); outQ.identity(); return false; }
  let i = 0;
  while (i < keys.length && keys[i].f <= f) i++;
  if (i === 0) { outP.fromArray(keys[0].pos); outQ.fromArray(keys[0].rot); return true; }
  const k0 = keys[i - 1];
  if (i === keys.length || k0.f === f) { outP.fromArray(k0.pos); outQ.fromArray(k0.rot); return true; }
  const k1 = keys[i], u = (f - k0.f) / (k1.f - k0.f);
  outP.set(k0.pos[0] + (k1.pos[0] - k0.pos[0]) * ease(k1.cx, u),
           k0.pos[1] + (k1.pos[1] - k0.pos[1]) * ease(k1.cy, u),
           k0.pos[2] + (k1.pos[2] - k0.pos[2]) * ease(k1.cz, u));
  outQ.fromArray(k0.rot).slerp(_q.fromArray(k1.rot), ease(k1.cr, u));
  return true;
}
const _q = new THREE.Quaternion();

// Turns a rest direction plus a "front" direction into new ones: the rotation between two frames.
function align(dRest, upRest, dNew, upNew, out) {
  const b = (d, u) => {
    const x = d.clone().normalize(), z = u.clone().sub(x.clone().multiplyScalar(u.dot(x))).normalize(), y = z.clone().cross(x);
    return new THREE.Matrix4().makeBasis(x, y, z);
  };
  const m0 = b(dRest, upRest), m1 = b(dNew, upNew);
  return out.setFromRotationMatrix(m1.multiply(m0.transpose()));
}

// A finger's turn, made one a finger can do: curl toward the palm, a little spread, no twist along
// its length. `along` is the finger's direction at rest (VRM's normalized T-pose: palms down).
const _tw = new THREE.Quaternion(), _v = new THREE.Vector3(), _cA = new THREE.Vector3(), _sw = new THREE.Quaternion();
function fingerOnly(q, along, thumb, out) {
  _v.set(q.x, q.y, q.z);
  const d = _v.dot(along);
  _tw.set(along.x * d, along.y * d, along.z * d, q.w).normalize();           // the twist along the finger
  _sw.copy(q).multiply(_tw.invert());                                          // what's left: the swing
  if (_sw.w < 0) _sw.set(-_sw.x, -_sw.y, -_sw.z, -_sw.w);
  const ang = 2 * Math.acos(Math.min(1, _sw.w)), s = Math.sqrt(Math.max(0, 1 - _sw.w * _sw.w));
  if (s < 1e-6) return out.identity();
  _v.set(_sw.x / s * ang, _sw.y / s * ang, _sw.z / s * ang);                 // as a rotation vector
  if (thumb) { const m = _v.length(), lim = 0.9; if (m > lim) _v.multiplyScalar(lim / m); return out.setFromAxisAngle(_v.clone().normalize(), Math.min(m, lim)); }
  _cA.set(0, -1, 0).cross(along).negate().normalize();                       // the curl axis (toward the palm)
  const up = new THREE.Vector3(0, 1, 0);
  const curl = Math.max(-0.1, Math.min(1.75, _v.dot(_cA))), spread = Math.max(-0.22, Math.min(0.22, _v.dot(up)));
  return out.setFromAxisAngle(_cA, curl).multiply(_sw.setFromAxisAngle(up, spread));
}

// Arms the way arms work (VRM's normalized T-pose: an arm runs along +x on her left, -x on her right).
// An elbow is a hinge: it bends forward (up to 150 degrees, a touch past straight), carries a few degrees
// to the side, and the forearm turns along its length; any other bend is taken out.
const _sp = new THREE.Vector3();
function splitTwist(q, axis, twistOut, swingVec) {
  const d = q.x * axis.x + q.y * axis.y + q.z * axis.z;
  twistOut.set(axis.x * d, axis.y * d, axis.z * d, q.w);
  if (twistOut.lengthSq() < 1e-12) twistOut.identity(); else twistOut.normalize();
  const sw = q.clone().multiply(twistOut.clone().invert());
  if (sw.w < 0) sw.set(-sw.x, -sw.y, -sw.z, -sw.w);
  const a = 2 * Math.acos(Math.min(1, sw.w)), s = Math.sqrt(Math.max(0, 1 - sw.w * sw.w));
  if (s < 1e-6) swingVec.set(0, 0, 0); else swingVec.set(sw.x / s * a, sw.y / s * a, sw.z / s * a);
  let t = 2 * Math.acos(Math.min(1, Math.abs(twistOut.w)));
  if ((twistOut.x * axis.x + twistOut.y * axis.y + twistOut.z * axis.z) * (twistOut.w < 0 ? -1 : 1) < 0) t = -t;
  return t;                                         // the twist angle, signed about `axis`
}
export function elbowOnly(q, side, out) {
  const axis = new THREE.Vector3(side === "left" ? 1 : -1, 0, 0), tw = new THREE.Quaternion();
  const t = Math.max(-1.75, Math.min(1.75, splitTwist(q, axis, tw, _sp)));
  const k = side === "left" ? -1 : 1;                // forward bend: -y on her left, +y on her right
  const bend = Math.max(-0.09, Math.min(2.6, _sp.y * k)) * k, carry = Math.max(-0.21, Math.min(0.21, _sp.z));
  const sw = new THREE.Vector3(0, bend, carry), ang = sw.length();
  out.copy(ang > 1e-9 ? new THREE.Quaternion().setFromAxisAngle(sw.normalize(), ang) : new THREE.Quaternion());
  return out.multiply(new THREE.Quaternion().setFromAxisAngle(axis, t));
}
// A shoulder can't take a big twist along the upper arm without the mesh wringing; with the elbow fairly
// straight the same arm can carry that twist in the forearm instead (forearm and hand end up exactly
// where they were). Past 60 degrees of elbow bend nothing moves, since there it would change the pose.
export function untwistUpper(qU, qL, side) {
  const axis = new THREE.Vector3(side === "left" ? 1 : -1, 0, 0), tw = new THREE.Quaternion(), v = new THREE.Vector3();
  const t = splitTwist(qU, axis, tw, v);
  const limit = 0.7, extra = t - Math.max(-limit, Math.min(limit, t));
  if (!extra) return;
  splitTwist(qL, axis, tw, v);
  const bend = v.length(), w = Math.max(0, Math.min(1, 1 - (bend - 0.35) / 0.7));
  const move = extra * w;
  if (Math.abs(move) < 1e-4) return;
  qU.multiply(new THREE.Quaternion().setFromAxisAngle(axis, -move));
  qL.premultiply(new THREE.Quaternion().setFromAxisAngle(axis, move));
}

const SIDES = { left: "左", right: "右" };
const FINGERS = [["Thumb", "親指", ["Metacarpal", "Proximal", "Distal"], ["０", "１", "２"]],
                 ["Index", "人指", ["Proximal", "Intermediate", "Distal"], ["１", "２", "３"]],
                 ["Middle", "中指", ["Proximal", "Intermediate", "Distal"], ["１", "２", "３"]],
                 ["Ring", "薬指", ["Proximal", "Intermediate", "Distal"], ["１", "２", "３"]],
                 ["Little", "小指", ["Proximal", "Intermediate", "Distal"], ["１", "２", "３"]]];

// The VMD as a clip on this VRM's normalized bones (the same bones a .vrma clip drives).
export function vmdClip(vmd, vrm, rest) {
  const H = vrm.humanoid, node = n => H.getNormalizedBoneNode(n);
  const flip = vrm.meta && vrm.meta.metaVersion === "0";        // VRM 0.x: x and z the other way round
  const keys = n => vmd.bones.get(n);
  const has = n => !!(keys(n) && keys(n).length);
  const off = n => (rest[n] || new THREE.Vector3());
  const legLen = off("leftLowerLeg").length() + off("leftFoot").length() || 0.8;
  const scale = legLen / MMD_LEG;
  const useIK = has("左足ＩＫ") || has("右足ＩＫ");

  const P = {}, Q = {};
  const get = n => { P[n] = P[n] || new THREE.Vector3(); Q[n] = Q[n] || new THREE.Quaternion(); sample(keys(n), F, P[n], Q[n]); return Q[n]; };
  let F = 0;
  const out = new Map();                                        // VRM bone -> Float32 quaternions per frame
  const want = n => { if (node(n) && !out.has(n)) out.set(n, new Float32Array((vmd.frames + 1) * 4)); return node(n); };
  const hipsPos = new Float32Array((vmd.frames + 1) * 3);

  const arms = ["shoulder", "upperArm", "lowerArm", "hand"];
  const used = ["hips", "spine", "chest", "upperChest", "neck", "head",
    ...Object.keys(SIDES).flatMap(s => [...arms.map(a => s + a[0].toUpperCase() + a.slice(1)),
      `${s}UpperLeg`, `${s}LowerLeg`, `${s}Foot`,
      ...FINGERS.flatMap(([v, , joints]) => joints.map(j => `${s}${v}${j}`))])];
  const mmdFor = { hips: "下半身", spine: "上半身", chest: "上半身2", upperChest: "上半身3", neck: "首", head: "頭" };
  for (const n of used) {
    const side = n.startsWith("left") ? "左" : n.startsWith("right") ? "右" : "";
    const part = n.replace(/^(left|right)/, "");
    const src = side ? { Shoulder: "肩", UpperArm: "腕", LowerArm: "ひじ", Hand: "手首", UpperLeg: "足", LowerLeg: "ひざ", Foot: "足首" }[part] : mmdFor[n];
    let keyed = src && has(side + src);
    for (const [v, m, joints, nums] of FINGERS) joints.forEach((j, i) => { if (part === v + j && has(side + m + nums[i])) keyed = true; });
    if (n === "hips" && (has("センター") || has("グルーブ") || has("腰") || has("全ての親"))) keyed = true;
    if (part.endsWith("Leg") || part === "Foot") keyed = keyed || useIK;
    if (keyed) want(n);
  }

  const zL = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), -ARM_DOWN);
  const zR = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), ARM_DOWN);
  const t = { a: new THREE.Quaternion(), b: new THREE.Quaternion(), c: new THREE.Quaternion(), v: new THREE.Vector3() };
  const conj = (z, q, o) => o.copy(z).invert().multiply(q).multiply(z);
  const put = (n, q) => {
    const a = out.get(n); if (!a) return;
    const x = flip ? -q.x : q.x, z = flip ? -q.z : q.z;
    a.set([x, q.y, z, q.w], F * 4);
  };
  const restHips = off("hips");
  const ups = new THREE.Vector3(0, 1, 0), fwd = new THREE.Vector3(0, 0, 1);

  // Each finger joint's direction at rest (toward the next joint; the last joint keeps its parent's).
  const fingerAlong = {};
  for (const s of Object.keys(SIDES)) for (const [v, , joints] of FINGERS) joints.forEach((jn, i) => {
    const next = joints[i + 1] ? off(s + v + joints[i + 1]) : null;
    const d = next && next.lengthSq() > 1e-8 ? next.clone() : (fingerAlong[s + v + joints[i - 1]] || new THREE.Vector3(s === "left" ? 1 : -1, 0, 0));
    fingerAlong[s + v + jn] = d.clone().normalize();
  });
  // Her lowest foot on the floor: how far the dance's ankle targets sit above her own ankle height at most.
  let ground = 0;
  if (useIK) {
    let low = Infinity;
    const restAnkleY = s => restHips.y + off(s + "UpperLeg").y + off(s + "LowerLeg").y + off(s + "Foot").y;
    for (F = 0; F <= vmd.frames; F++) {
      const rootQ = get("全ての親").clone(), rootP = P["全ての親"].clone().multiplyScalar(scale);
      for (const [s, j] of Object.entries(SIDES)) {
        get(j + "足ＩＫ");
        const T = new THREE.Vector3(0, restAnkleY(s), 0).add(P[j + "足ＩＫ"].clone().multiplyScalar(scale)).applyQuaternion(rootQ).add(rootP);
        low = Math.min(low, T.y - restAnkleY(s));
      }
    }
    if (low > 0.005 && low < Infinity) ground = low;
  }

  for (F = 0; F <= vmd.frames; F++) {
    // the centre: 全ての親 (everything), センター, グルーブ, 腰
    const rootQ = get("全ての親").clone(), rootP = P["全ての親"].clone().multiplyScalar(scale);
    const cQ = rootQ.clone().multiply(get("センター")).multiply(get("グルーブ")).multiply(get("腰"));
    const cP = P["センター"].clone().add(P["グルーブ"]).multiplyScalar(scale);
    const lower = get("下半身").clone(), upper = get("上半身").clone();
    const hipsQ = cQ.clone().multiply(lower);
    const hp = restHips.clone().add(cP).applyQuaternion(rootQ).add(rootP);
    hp.y -= ground;
    hipsPos.set(flip ? [-hp.x, hp.y, -hp.z] : [hp.x, hp.y, hp.z], F * 3);
    put("hips", hipsQ);
    put("spine", t.a.copy(lower).invert().multiply(upper));
    put("chest", get("上半身2"));
    put("upperChest", get("上半身3"));
    put("neck", get("首"));
    put("head", get("頭"));

    for (const [s, j] of Object.entries(SIDES)) {
      const z = s === "left" ? zL : zR;
      put(s + "Shoulder", get(j + "肩"));
      const qU = t.a.copy(get(j + "腕")).multiply(get(j + "腕捩")).multiply(z).clone();
      const qL = conj(z, t.b.copy(get(j + "ひじ")).multiply(get(j + "手捩")), t.c).clone();
      elbowOnly(qL, s, qL);                           // a hinge, as elbows are
      untwistUpper(qU, qL, s);                        // big upper-arm twist carried by the forearm instead
      put(s + "UpperArm", qU);
      put(s + "LowerArm", qL);
      put(s + "Hand", conj(z, get(j + "手首"), t.c));
      for (const [v, m, joints, nums] of FINGERS) joints.forEach((jn, i) => {
        const along = fingerAlong[s + v + jn];
        conj(z, get(j + m + nums[i]), t.c);
        put(s + v + jn, along ? fingerOnly(t.c, along, v === "Thumb", t.b) : t.c);
      });

      if (!useIK) {                                           // legs keyed directly
        put(s + "UpperLeg", get(j + "足")); put(s + "LowerLeg", get(j + "ひざ")); put(s + "Foot", get(j + "足首"));
        continue;
      }
      // Legs by IK: her ankle onto 足ＩＫ, her toes toward つま先ＩＫ.
      const U = s + "UpperLeg", L = s + "LowerLeg", Fo = s + "Foot";
      const d1 = off(L), d2 = off(Fo), L1 = d1.length(), L2 = d2.length();
      if (!L1 || !L2) continue;
      const ikQ = rootQ.clone().multiply(get(j + "足ＩＫ"));
      const restAnkle = restHips.clone().add(off(U)).add(d1).add(d2);
      const T = restAnkle.add(P[j + "足ＩＫ"].clone().multiplyScalar(scale)).applyQuaternion(rootQ).add(rootP);
      T.y -= ground;
      const toeRest = rest[s + "Toes"] ? off(s + "Toes").clone() : new THREE.Vector3(0, -0.04, 0.12);
      get(j + "つま先ＩＫ");
      const toeT = toeRest.add(P[j + "つま先ＩＫ"].clone().multiplyScalar(scale)).applyQuaternion(ikQ).add(T);
      const P0 = off(U).clone().applyQuaternion(hipsQ).add(hp);
      const v = T.clone().sub(P0);
      const dist = Math.min(L1 + L2 - 1e-4, Math.max(Math.abs(L1 - L2) + 1e-4, v.length()));
      v.normalize();
      const pole = fwd.clone().applyQuaternion(hipsQ).add(fwd.clone().applyQuaternion(ikQ));
      const bend = pole.sub(v.clone().multiplyScalar(pole.dot(v)));
      if (bend.lengthSq() < 1e-8) bend.copy(fwd); bend.normalize();
      const a = Math.acos(Math.max(-1, Math.min(1, (L1 * L1 + dist * dist - L2 * L2) / (2 * L1 * dist))));
      const K = P0.clone().add(v.clone().multiplyScalar(L1 * Math.cos(a))).add(bend.clone().multiplyScalar(L1 * Math.sin(a)));
      const ankle = P0.clone().add(v.clone().multiplyScalar(dist));
      const Qt = align(d1, fwd, K.clone().sub(P0), bend, new THREE.Quaternion());
      const Qs = align(d2, fwd, ankle.clone().sub(K), bend, new THREE.Quaternion());
      const footFwd = rest[s + "Toes"] ? off(s + "Toes") : new THREE.Vector3(0, -0.04, 0.12);
      const Qf = align(footFwd, ups, toeT.clone().sub(T), ups.clone().applyQuaternion(ikQ), new THREE.Quaternion());
      put(U, t.a.copy(hipsQ).invert().multiply(Qt));
      put(L, t.b.copy(Qt).invert().multiply(Qs));
      put(Fo, t.c.copy(Qs).invert().multiply(Qf));
    }
  }

  const times = Float32Array.from({ length: vmd.frames + 1 }, (_, i) => i / FPS);
  const tracks = [];
  for (const [n, a] of out) tracks.push(new THREE.QuaternionKeyframeTrack(node(n).name + ".quaternion", times, a));
  if (out.has("hips")) tracks.push(new THREE.VectorKeyframeTrack(node("hips").name + ".position", times, hipsPos));
  return new THREE.AnimationClip("vmd", vmd.frames / FPS, tracks);
}

// Where each normalized bone sits relative to its parent, before any pose: read once per model.
export function restOf(vrm) {
  const rest = {};
  for (const n of Object.keys(vrm.humanoid.humanBones || {})) {
    const b = vrm.humanoid.getNormalizedBoneNode(n);
    if (b) rest[n] = b.position.clone();
  }
  return rest;
}

// A loop that doesn't jump: the last `seconds` blend into the start, so the end flows into the beginning.
export function smoothLoop(clip, seconds) {
  const n = Math.round(clip.duration * FPS), k = Math.round(Math.max(0, seconds) * FPS);
  if (!k || n < 2 * k + 2) return clip;
  const len = n - k;
  const times = Float32Array.from({ length: len + 1 }, (_, i) => i / FPS);
  const tracks = clip.tracks.map(tr => {
    const size = tr.getValueSize(), it = tr.createInterpolant(), quat = tr instanceof THREE.QuaternionKeyframeTrack;
    const at = f => Float32Array.from(it.evaluate(Math.min(clip.duration, f / FPS)));
    const vals = new Float32Array((len + 1) * size);
    for (let i = 0; i <= len; i++) {
      let v = at(i);
      if (i < k || i === len) {
        const j = i === len ? 0 : i, w = j / k, s = w * w * (3 - 2 * w);   // eased blend
        const end = at(j + len), start = at(j);
        v = new Float32Array(size);
        if (quat) THREE.Quaternion.slerpFlat(v, 0, end, 0, start, 0, s);
        else for (let c = 0; c < size; c++) v[c] = end[c] + (start[c] - end[c]) * s;
      }
      vals.set(v, i * size);
    }
    return new tr.constructor(tr.name, times, vals);
  });
  return new THREE.AnimationClip(clip.name + "-loop", len / FPS, tracks);
}
