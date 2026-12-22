// Tidying a motion for her own body, worked out once when it's chosen as her idle, then looped as is.
//
//   - standing up: a loop that leans her back more than UPRIGHT degrees on average is brought forward
//     to that, in her spine and chest (its own sway kept)
//   - her head level: a loop's built-in head tilt taken out (idles only; tag motions keep theirs)
//   - arms clear of her body: her real shape (torso and chest) is read from her model once; each
//     frame, where an arm or hand would sink into it, the upper arm is turned out just enough, plus a
//     margin. The fix is the same through the whole loop (the most any frame needs), so her arms move
//     only as the loop moves them.
//
// Works on any clip on her normalized VRM bones (.vmd or .vrma), at 30 frames a second.

import * as THREE from "./lib/three.module.js";
import { elbowOnly } from "./vmd.js";

const FPS = 30;
const UPRIGHT = 5 * Math.PI / 180;      // leaning back more than this on average gets straightened to it
const MARGIN = 0.012;                   // (default clearance for depthIn)
const REST = 0.012;                     // how far an arm may rest into her (skin and cloth give) before it counts
const ANCHORS = ["hips", "spine", "chest", "upperChest"];

// ------------------------------------------------------------------ her shape, read once per model

// Her torso and chest as stacks of slices around each body bone: for each 2 cm of height, how far out
// her outer surface (clothes included) reaches in each direction. Read from her mesh in its rest pose;
// hair, tail, arms, legs and her skirt are left out (the skirt is pushed aside by her hands instead,
// in body.js, the way cloth would be).
export function bodyShape(vrm, rest) {
  const H = vrm.humanoid, rawToName = new Map();
  for (const [n, hb] of Object.entries(H.humanBones || {})) if (hb && hb.node) rawToName.set(hb.node, n);
  const anchorOf = new Map();
  const anchor = bone => {
    if (anchorOf.has(bone)) return anchorOf.get(bone);
    let b = bone, a = null;
    while (b) {
      if (/hair|tail|ear|skirt/i.test(b.name || "")) break;  // (her skirt is soft: it gives way to her hands instead)
      const n = rawToName.get(b);
      if (n) { a = ANCHORS.includes(n) ? n : null; break; }
      b = b.parent;
    }
    anchorOf.set(bone, a);
    return a;
  };
  const restWorld = restPositions(vrm, rest);
  vrm.scene.updateMatrixWorld(true);
  const toScene = new THREE.Matrix4().copy(vrm.scene.matrixWorld).invert();
  const pts = Object.fromEntries(ANCHORS.map(a => [a, []]));
  const p = new THREE.Vector3(), m = new THREE.Matrix4();
  vrm.scene.traverse(o => {
    if (!o.isSkinnedMesh || !o.geometry.attributes.skinIndex) return;
    if ([].concat(o.material).every(mt => /hair|face|eye/i.test(mt.name || ""))) return;
    const g = o.geometry, pos = g.attributes.position, si = g.attributes.skinIndex, sw = g.attributes.skinWeight;
    m.multiplyMatrices(toScene, o.matrixWorld);
    for (let i = 0; i < pos.count; i++) {
      let best = 0, bi = 0;
      for (let k = 0; k < 4; k++) { const w = sw.getComponent(i, k); if (w > best) { best = w; bi = si.getComponent(i, k); } }
      const bone = o.skeleton.bones[bi], a = bone && anchor(bone);
      if (!a || !restWorld[a]) continue;
      p.fromBufferAttribute(pos, i).applyMatrix4(m).sub(restWorld[a]);
      pts[a].push(p.x, p.y, p.z);
    }
  });
  const shape = {};
  for (const a of ANCHORS) {
    const v = pts[a];
    if (v.length < 60) continue;
    let y0 = Infinity, y1 = -Infinity;
    for (let i = 1; i < v.length; i += 3) { y0 = Math.min(y0, v[i]); y1 = Math.max(y1, v[i]); }
    const DY = 0.02, NA = 32, ns = Math.max(1, Math.ceil((y1 - y0) / DY));
    const cx = new Float32Array(ns), cz = new Float32Array(ns), cnt = new Uint32Array(ns);
    for (let i = 0; i < v.length; i += 3) { const s = Math.min(ns - 1, Math.floor((v[i + 1] - y0) / DY)); cx[s] += v[i]; cz[s] += v[i + 2]; cnt[s]++; }
    for (let s = 0; s < ns; s++) if (cnt[s]) { cx[s] /= cnt[s]; cz[s] /= cnt[s]; }
    const R = new Float32Array(ns * NA);
    for (let i = 0; i < v.length; i += 3) {
      const s = Math.min(ns - 1, Math.floor((v[i + 1] - y0) / DY));
      const dx = v[i] - cx[s], dz = v[i + 2] - cz[s];
      const bin = (Math.floor((Math.atan2(dz, dx) + Math.PI) / (2 * Math.PI) * NA)) % NA;
      R[s * NA + bin] = Math.max(R[s * NA + bin], Math.hypot(dx, dz));
    }
    // gaps (a direction with no surface in a slice): the smaller neighbour, so a gap never grows her
    for (let s = 0; s < ns; s++) for (let b = 0; b < NA; b++) if (!R[s * NA + b]) {
      const l = R[s * NA + (b + NA - 1) % NA], r = R[s * NA + (b + 1) % NA];
      R[s * NA + b] = l && r ? Math.min(l, r) : 0;
    }
    shape[a] = { y0, DY, ns, NA, cx, cz, cnt, R };
  }
  return shape;
}

// How far a point (in an anchor bone's own frame) is inside her surface, and which way is out.
function depthIn(sh, x, y, z, radius, outDir, margin = MARGIN) {
  const s = Math.floor((y - sh.y0) / sh.DY);
  if (s < 0 || s >= sh.ns || sh.cnt[s] < 6) return -1;
  const dx = x - sh.cx[s], dz = z - sh.cz[s], r = Math.hypot(dx, dz);
  const bin = (Math.floor((Math.atan2(dz, dx) + Math.PI) / (2 * Math.PI) * sh.NA)) % sh.NA;
  const R = sh.R[s * sh.NA + bin];
  if (!R) return -1;
  const d = R + radius + margin - r;
  if (d > 0) outDir.set(r > 1e-5 ? dx / r : 1, 0, r > 1e-5 ? dz / r : 0);
  return d;
}

// ------------------------------------------------------------------ her bones, frame by frame

function restPositions(vrm, rest) {
  const out = {}, H = vrm.humanoid;
  for (const n of Object.keys(rest)) {
    let p = new THREE.Vector3(), node = H.getNormalizedBoneNode(n);
    while (node && node !== H.normalizedHumanBonesRoot && node !== vrm.scene) {
      const nm = nameOf(vrm, node);
      p.add(nm && rest[nm] ? rest[nm] : node.position);
      node = node.parent;
    }
    out[n] = p;
  }
  return out;
}
function nameOf(vrm, node) {
  if (!vrm.__zarcNames) {
    vrm.__zarcNames = new Map();
    for (const n of Object.keys(vrm.humanoid.humanBones || {})) { const b = vrm.humanoid.getNormalizedBoneNode(n); if (b) vrm.__zarcNames.set(b, n); }
  }
  return vrm.__zarcNames.get(node);
}

// A clip as per-frame local rotations of her bones (and her hips' position), plus forward kinematics.
class Frames {
  constructor(clip, vrm, rest) {
    const H = vrm.humanoid;
    this.n = Math.max(2, Math.round(clip.duration * FPS) + 1);
    this.names = Object.keys(rest).filter(n => H.getNormalizedBoneNode(n));
    this.parent = {};
    for (const n of this.names) { let p = H.getNormalizedBoneNode(n).parent; while (p && !nameOf(vrm, p) && p !== vrm.scene) p = p.parent; this.parent[n] = p ? nameOf(vrm, p) : null; }
    this.order = [...this.names].sort((a, b) => this.depth(a) - this.depth(b));
    this.rest = rest;
    this.q = {}; this.hips = new Float32Array(this.n * 3);
    const byName = new Map(clip.tracks.map(t => [t.name, t]));
    this.other = clip.tracks.filter(t => !this.names.some(n => t.name === H.getNormalizedBoneNode(n).name + ".quaternion" || (n === "hips" && t.name === H.getNormalizedBoneNode(n).name + ".position")));
    this.trackNames = {};
    for (const n of this.names) {
      const node = H.getNormalizedBoneNode(n), tr = byName.get(node.name + ".quaternion");
      this.trackNames[n] = node.name;
      const a = new Float32Array(this.n * 4);
      if (tr) { const it = tr.createInterpolant(); for (let i = 0; i < this.n; i++) a.set(it.evaluate(Math.min(clip.duration, i / FPS)), i * 4); }
      else for (let i = 0; i < this.n; i++) a[i * 4 + 3] = 1;
      this.q[n] = a;
      this.keyed = this.keyed || {}; this.keyed[n] = !!tr;
    }
    const hp = byName.get(this.trackNames.hips + ".position");
    if (hp) { const it = hp.createInterpolant(); for (let i = 0; i < this.n; i++) this.hips.set(it.evaluate(Math.min(clip.duration, i / FPS)), i * 3); }
    else for (let i = 0; i < this.n; i++) this.hips.set([rest.hips.x, rest.hips.y, rest.hips.z], i * 3);
    this.hasHips = !!hp;
    this.wq = {}; this.wp = {};
    for (const n of this.names) { this.wq[n] = new THREE.Quaternion(); this.wp[n] = new THREE.Vector3(); }
    this.duration = clip.duration; this.name = clip.name;
  }
  depth(n) { let d = 0; for (let p = this.parent[n]; p; p = this.parent[p]) d++; return d; }
  local(n, i, out) { return out.fromArray(this.q[n], i * 4); }
  setLocal(n, i, q) { q.toArray(this.q[n], i * 4); this.keyed[n] = true; }
  pose(i, only) {                                     // world rotations and positions at frame i
    const tq = new THREE.Quaternion();
    for (const n of only || this.order) {
      const p = this.parent[n];
      this.local(n, i, tq);
      if (n === "hips" || !p) {
        this.wq[n].copy(tq);
        if (n === "hips") this.wp[n].fromArray(this.hips, i * 3); else this.wp[n].copy(this.rest[n]);
      } else {
        this.wq[n].copy(this.wq[p]).multiply(tq);
        this.wp[n].copy(this.rest[n]).applyQuaternion(this.wq[p]).add(this.wp[p]);
      }
    }
  }
  clip() {
    const times = Float32Array.from({ length: this.n }, (_, i) => i / FPS), tracks = [];
    for (const n of this.names) if (this.keyed[n]) tracks.push(new THREE.QuaternionKeyframeTrack(this.trackNames[n] + ".quaternion", times, this.q[n]));
    if (this.hasHips) tracks.push(new THREE.VectorKeyframeTrack(this.trackNames.hips + ".position", times, this.hips));
    return new THREE.AnimationClip(this.name + "-tidy", (this.n - 1) / FPS, [...tracks, ...this.other]);
  }
}

// ------------------------------------------------------------------ the tidy-up

export function tidyClip(clip, vrm, rest, shape, opts = {}) {
  const fr = new Frames(clip, vrm, rest), n = fr.n, loop = opts.loop !== false, report = { frames: n };
  const face = vrm.meta && vrm.meta.metaVersion === "0" ? -1 : 1;
  const tq = new THREE.Quaternion(), tq2 = new THREE.Quaternion(), v = new THREE.Vector3(), w = new THREE.Vector3();

  // 1. Standing up: her average lean back (hips to neck, against where her hips face).
  if (opts.upright !== false && fr.wp.neck) {
    let sum = 0;
    for (let i = 0; i < n; i++) {
      fr.pose(i);
      const up = v.copy(fr.wp.neck).sub(fr.wp.hips).normalize(), fwd = w.set(0, 0, face).applyQuaternion(fr.wq.hips);
      fwd.y = 0; fwd.normalize();
      sum += Math.asin(Math.max(-1, Math.min(1, -up.dot(fwd))));
    }
    const lean = sum / n, fix = lean - UPRIGHT;
    report.leanBack = +(lean * 180 / Math.PI).toFixed(1);
    if (fix > 0.01) {
      const parts = [["spine", 0.5], [fr.q.chest ? "chest" : "upperChest", 0.5]].filter(([b]) => fr.q[b]);
      for (let i = 0; i < n; i++) for (const [b, k] of parts) {
        tq2.setFromAxisAngle(w.set(1, 0, 0), face * fix * k);                // forward, about her own side-to-side axis
        fr.setLocal(b, i, fr.local(b, i, tq).premultiply(tq2));
      }
      report.straightened = +(fix * 180 / Math.PI).toFixed(1);
    }
  }

  // 2. Her head level: an idle keeps her head and neck at her own neutral angle (a loop's built-in tilt
  //    taken out, its small movements kept). Her tag motions keep theirs: tilting her head is hers to do.
  if (opts.level !== false) for (const b of ["neck", "head"]) {
    if (!fr.q[b] || !fr.keyed[b]) continue;
    const m = new THREE.Quaternion(0, 0, 0, 0), first = fr.local(b, 0, new THREE.Quaternion());
    for (let i = 0; i < n; i++) {
      fr.local(b, i, tq);
      const sgn = tq.x * first.x + tq.y * first.y + tq.z * first.z + tq.w * first.w < 0 ? -1 : 1;
      m.set(m.x + sgn * tq.x, m.y + sgn * tq.y, m.z + sgn * tq.z, m.w + sgn * tq.w);
    }
    m.normalize();
    (report.levelled = report.levelled || {})[b] = +(2 * Math.acos(Math.min(1, Math.abs(m.w))) * 180 / Math.PI).toFixed(1);
    const undo = m.clone().invert();
    for (let i = 0; i < n; i++) fr.setLocal(b, i, fr.local(b, i, tq).premultiply(undo));
  }

  // 3. Arms clear of her body.
  if (opts.clear !== false && shape && Object.keys(shape).length) {
    const inv = new THREE.Quaternion(), out = new THREE.Vector3(), lp = new THREE.Vector3();
    const sides = ["left", "right"].filter(s => fr.q[s + "UpperArm"] && fr.q[s + "LowerArm"] && fr.q[s + "Hand"]);
    const anchors = Object.keys(shape).filter(a => fr.q[a] || a === "hips");
    const best = { d: 0, seg: 0, p: new THREE.Vector3(), n: new THREE.Vector3(), what: "" };
    // where an arm sinks in deepest this frame: depth, which part (0 upper arm, 1 forearm, 2 hand), the
    // point, and the way out (world)
    const deepest = s => {
      best.d = 0;
      const S = fr.wp[s + "UpperArm"], E = fr.wp[s + "LowerArm"], W = fr.wp[s + "Hand"];
      const tip = new THREE.Vector3().copy(fr.rest[s + "MiddleProximal"] || new THREE.Vector3(s === "left" ? 0.05 : -0.05, 0, 0))
        .multiplyScalar(2).applyQuaternion(fr.wq[s + "Hand"]).add(W);
      // Resting against her is fine (skin and cloth give a little): only sinking in past that counts. The
      // upper arm is only checked from near the elbow (it hangs against her side by nature).
      const segs = [[S, E, 0.65, 1, 0.03, -0.01], [E, W, 0, 1, 0.028, -REST], [W, tip, 0, 1, 0.022, -REST]];
      segs.forEach(([a, b, t0, t1, rad, mg], si) => {
        for (let k = 0; k <= 4; k++) {
          const t = t0 + (t1 - t0) * k / 4, p = v.copy(a).lerp(b, t);
          for (const an of anchors) {
            inv.copy(fr.wq[an]).invert();
            lp.copy(p).sub(fr.wp[an]).applyQuaternion(inv);
            const d = depthIn(shape[an], lp.x, lp.y, lp.z, rad, out, mg);
            if (d > best.d) {
              best.d = d; best.seg = si; best.p.copy(p);
              best.n.copy(out).applyQuaternion(fr.wq[an]); best.n.y = 0; best.n.normalize();
              best.what = an + " seg" + si + " t" + t.toFixed(2);
            }
          }
        }
      });
      return best.d;
    };
    // Turning a bone in world space, kept as a turn in its parent's frame (returned, for easing later).
    const turnBone = (name, i, worldQ) => {
      const pw = fr.wq[fr.parent[name]], delta = pw.clone().invert().multiply(worldQ).multiply(pw);
      fr.setLocal(name, i, fr.local(name, i, tq).premultiply(delta));
      return delta;
    };
    const handWorld = {};                               // where each hand points, before any fixing
    for (const s of sides) handWorld[s] = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) { fr.pose(i); for (const s of sides) fr.wq[s + "Hand"].toArray(handWorld[s], i * 4); }
    const keepHand = (s, i) => {                        // her hand keeps its own angle (clasped stays clasped)
      const L = s + "LowerArm", H = s + "Hand";
      fr.setLocal(H, i, fr.wq[L].clone().invert().multiply(tq.fromArray(handWorld[s], i * 4)));
      fr.pose(i, [H]);
    };
    const corr = Object.fromEntries(sides.flatMap(s => [[s + "UpperArm", new Float32Array(n * 3)], [s + "LowerArm", new Float32Array(n * 3)]]));
    const note = (pass, name, i, delta) => { if (pass === 0) { const rv = rotVec(delta); for (let c = 0; c < 3; c++) corr[name][i * 3 + c] += rv[c]; } };
    let hit = 0;
    const solve = pass => {
      for (let i = 0; i < n; i++) {
        fr.pose(i);
        const facing = new THREE.Vector3(0, 0, face).applyQuaternion(fr.wq.hips); facing.y = 0; facing.normalize();
        for (const s of sides) {
          const U = s + "UpperArm", L = s + "LowerArm", H = s + "Hand";
          let moved = false;
          if (opts.debug && pass === 0 && i % 40 === 0 && deepest(s) > 0) (report.debug = report.debug || []).push(`${s} f${i}: ${best.what} depth ${best.d.toFixed(3)}`);
          const startU = fr.local(U, i, new THREE.Quaternion()), MAXFIX = 35 * Math.PI / 180;
          for (let it = 0; it < 6 && deepest(s) > 0 && fr.local(U, i, tq).angleTo(startU) < MAXFIX; it++) {
            // An arm in front of her (hands clasped, arms crossed) comes forward, one behind her goes back,
            // rather than swinging out to the side; one beside her moves straight out.
            if (opts.debug && pass === 0 && i === 0) (report.debug = report.debug || []).push(`${s} it${it}: ${best.what} depth ${best.d.toFixed(3)} n ${best.n.toArray().map(x => x.toFixed(2))}`);
            const fd = best.n.dot(facing);
            if (Math.abs(fd) > 0.3) best.n.copy(facing).multiplyScalar(Math.sign(fd));
            const push = best.d + 0.003;
            // Slide the arm out of her: the elbow and wrist move out together (an elbow-only touch leaves the
            // wrist where it was, so clasped hands stay clasped), the upper arm and forearm re-aim at those
            // spots, and her hand keeps its own angle.
            const S = fr.wp[U], E = fr.wp[L].clone(), W = fr.wp[H].clone();
            const t = best.seg === 0 ? Math.max(0.5, best.p.distanceTo(S) / Math.max(1e-4, E.distanceTo(S))) : 1;
            const E2 = E.clone().addScaledVector(best.n, best.seg === 2 ? push * 0.5 : push / t);
            const W2 = best.seg === 0 ? W : W.clone().addScaledVector(best.n, push);
            const aim = (bone, from, to, at) => note(pass, bone, i,
              turnBone(bone, i, tq2.setFromUnitVectors(from.clone().sub(at).normalize(), to.clone().sub(at).normalize())));
            aim(U, E, E2, S);
            fr.pose(i, [U, L, H]);
            aim(L, fr.wp[H].clone(), W2, fr.wp[L]);
            fr.setLocal(L, i, elbowOnly(fr.local(L, i, tq), s, tq));   // her elbow stays a hinge
            fr.pose(i, [L, H]);
            keepHand(s, i);
            moved = true;
          }
          if (moved && pass === 0) hit++;
        }
      }
    };
    // Steady arms: in an idle her arms only move as the loop moves them, never because of the fixing. So
    // each round finds the frame that needs the most help and gives that same help to every frame; a few
    // rounds settle it (two touches pulling different ways, her skirt and her chest, can't make it swing).
    const keys = Object.keys(corr);
    for (let round = 0; round < 4; round++) {
      const snap = Object.fromEntries(keys.map(b => [b, fr.q[b].slice()]));
      for (const b of keys) corr[b].fill(0);
      hit = 0;
      solve(0);
      if (round === 0) report.armFrames = hit;
      if (!hit) break;
      for (const s of sides) {
        const U = s + "UpperArm", L = s + "LowerArm", mag = (b, i) => Math.hypot(corr[b][i * 3], corr[b][i * 3 + 1], corr[b][i * 3 + 2]);
        let worst = -1, most = 0;
        for (let i = 0; i < n; i++) { const m = mag(U, i) + mag(L, i); if (m > most) { most = m; worst = i; } }
        for (const b of [U, L]) {
          fr.q[b].set(snap[b]);
          if (worst < 0) continue;
          v.fromArray(corr[b], worst * 3);
          if (v.lengthSq() < 1e-12) continue;
          tq2.setFromAxisAngle(w.copy(v).normalize(), v.length());
          for (let i = 0; i < n; i++) fr.setLocal(b, i, fr.local(b, i, tq).premultiply(tq2));
        }
      }
      for (let i = 0; i < n; i++) {
        fr.pose(i);
        for (const s of sides) {
          fr.setLocal(s + "LowerArm", i, elbowOnly(fr.local(s + "LowerArm", i, tq), s, tq));
          fr.pose(i, [s + "LowerArm", s + "Hand"]);
          keepHand(s, i);
        }
      }
      report.rounds = round + 1;
    }
    // Last: anything still touching gets a nudge on just that frame (none in tests).
    hit = 0; solve(1); report.armFramesAfterEasing = hit;
    if (loop) for (const s of sides) for (const b of [s + "UpperArm", s + "LowerArm", s + "Hand"]) {   // the loop's ends stay the same
      const q = fr.q[b]; for (let c = 0; c < 4; c++) q[(n - 1) * 4 + c] = q[c];
    }
  }
  report.clip = fr.clip();
  return report;
}

function rotVec(q) {
  const w = Math.max(-1, Math.min(1, q.w)), s = Math.sqrt(1 - w * w), ang = 2 * Math.acos(w);
  if (s < 1e-6) return [0, 0, 0];
  const k = (ang > Math.PI ? ang - 2 * Math.PI : ang) / s;
  return [q.x * k, q.y * k, q.z * k];
}
