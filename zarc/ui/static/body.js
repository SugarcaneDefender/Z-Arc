// Her body: a VRM model (made in VRoid Studio or similar) drawn in her interface with three.js and
// pixiv's three-vrm. Everything here ships with Z-Arc; nothing loads from the internet.
//
// What she does:
//   - breathes, sways a little, blinks, and looks at you (with small glances away)
//   - moves her mouth with her voice (the same loudness her pulse wave draws)
//   - shows her feelings: her [happy], [sad], [excited]... tags, as she writes them
//   - closes her eyes and lowers her head while she's resting; leans in a little while you talk
//   - animal ears and a tail, if her model has them: the tail sways, and wags faster and wider the happier
//     she is; ears perk up when she's happy, droop when she's sad, go back when she's angry, lean in while
//     you talk, and twitch now and then
//
// The view: drag to turn around her, scroll (or pinch) to zoom, right-drag (or two fingers) to move,
// double-click (double-tap) to go back to the usual view. Her eyes follow you, and her head turns
// part of the way toward you.
//
// startBody(canvas, url, onProblem) returns { feel(spec), home(), shapes(), setFaces(faces), hold(shapes),
// talk(on), stop() } once the model is loaded.
// spec mixes, each with an optional strength: VRM expressions ("happy:0.6,surprised:0.2"), faces made in
// the face lab ("smug:0.8"), or single face shapes by their VRoid names ("Fcl_MTH_SkinFung_R"). "" = neutral.
// Faces are stored by those shape names, which every VRoid export shares, so they survive a re-export;
// a shape a model doesn't have is just skipped.

import * as THREE from "./lib/three.module.js";
import { GLTFLoader } from "./lib/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "./lib/addons/controls/OrbitControls.js";
import { VRMLoaderPlugin, VRMUtils, VRMSpringBoneCollider, VRMSpringBoneColliderShapeSphere } from "./lib/three-vrm.module.min.js";
import { VRMAnimationLoaderPlugin, createVRMAnimationClip } from "./lib/three-vrm-animation.module.min.js";
import { parseVMD, vmdClip, restOf, smoothLoop } from "./vmd.js";
import { bodyShape, tidyClip } from "./tidy.js";

const FEELINGS = ["happy", "angry", "sad", "relaxed", "surprised"];
const HOLD_MS = 9000;          // a feeling fades this long after it was last shown
// Faces every model gets, alongside the face lab's own (by VRoid shape names). "soft smile": a warm,
// closed-mouth smile, the mouth a little wider. Her resting face unless one's chosen in the face lab.
const BUILTIN_FACES = { "soft smile": { Fcl_MTH_Fun: 0.6, Fcl_MTH_Large: 0.2 } };

export async function startBody(canvas, url, onProblem) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, stencil: true, powerPreference: "low-power" });
  // How finely she's drawn ("Detail" in the Closet): a multiple of the screen's own pixels. Drawing her
  // bigger and scaling down smooths thin lines (her mouth, outlines). Never more than about a 4K frame.
  let detail = 1.5;
  function pixelRatio(w, h) {
    const want = Math.max(1, window.devicePixelRatio || 1) * detail;
    return Math.max(0.75, Math.min(want, Math.sqrt(8.3e6 / Math.max(1, w * h))));
  }
  renderer.setPixelRatio(pixelRatio(canvas.clientWidth || 1, canvas.clientHeight || 1));
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(26, 1, 0.1, 30);
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(0.2, 1.1, 1.6);
  scene.add(key);
  // Soft shadows from her main light (Closet -> Shadows): mostly her chin on her neck and her hair on her face.
  // Without them her neck was exactly as bright as her face, nothing parted her jaw from her neck, and her face
  // read longer and fuller than in VRoid. PCF with a blur radius = soft edges; strength = how dark (0-1).
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.012;
  key.shadow.radius = 7;
  key.shadow.intensity = 0.7;
  const sc = key.shadow.camera;                  // a box around her upper body, from the light's side
  sc.left = -0.55; sc.right = 0.55; sc.top = 0.55; sc.bottom = -0.55; sc.near = 0.1; sc.far = 6;
  scene.add(key.target);
  const lightDir = new THREE.Vector3(0, Math.sin(50 * Math.PI / 180), Math.cos(50 * Math.PI / 180));   // Closet -> Light from
  let lightUser = true;                          // the Closet's Light from sliders steer her main light
  // Light from: degrees to her right (+) or left (-) of the camera's side of her, and degrees above her.
  function setLightFrom(side, height) {
    if (side === null || side === undefined) { lightUser = false; return; }
    const y = (+side) * Math.PI / 180, h = Math.max(0, Math.min(85, +height)) * Math.PI / 180;
    lightDir.set(Math.sin(y) * Math.cos(h), Math.sin(h), Math.cos(y) * Math.cos(h)).normalize();
    lightUser = true; aimKey();
  }
  function setShadows(on, strength, soft) {
    key.castShadow = !!on;
    if (strength !== undefined) key.shadow.intensity = Math.max(0, Math.min(1, +strength / 100));
    if (soft !== undefined) key.shadow.radius = Math.max(1, Math.min(12, +soft));
  }
  function aimKey() { key.position.copy(key.target.position).addScaledVector(lightDir, 3); }
  const amb = new THREE.AmbientLight(0xffffff, 0.7);
  scene.add(amb);
  const rim = new THREE.DirectionalLight(0xffffff, 0.25);       // a faint edge from behind
  rim.position.set(-1.2, 1.4, -1.0);
  scene.add(rim);
  const fill = new THREE.DirectionalLight(0xffffff, 0);           // a second colour from the other side (neon)
  fill.position.set(1.3, 1.0, 0.2);
  scene.add(fill);

  // Her lighting (the Closet). Each: the main light (colour, strength, where from), the room's light, an
  // edge light from behind, and a second side light. "space" takes its colours from her background.
  // Like VRoid Studio's preview (build 134): a white front light, a soft white room light and a faint white
  // edge, so her model shows its own colours. Darker setups left most of her in her MToon shade colours,
  // which VRoid makes deeper and more saturated than the base ones (her skin and white top came out pink and
  // violet). The coloured presets are tinted the same gentle way: colour mostly in the room and edge light.
  const LIGHTS = {
    studio:   { key: [0xffffff, 2.2, [0.2, 1.1, 1.6]], amb: [0xffffff, 0.7], rim: [0xffffff, 0.25], fill: [0xffffff, 0] },
    soft:     { key: [0xfff8f2, 1.8, [0.2, 1.4, 1.6]], amb: [0xfff6f0, 0.95], rim: [0xece4ff, 0.2], fill: [0xffffff, 0.2] },
    warm:     { key: [0xffe2c8, 2.0, [1.3, 0.8, 0.9]], amb: [0xfff0e4, 0.62], rim: [0xffa27a, 0.5], fill: [0xb8a8ff, 0.1] },
    night:    { key: [0xc4d2ff, 1.6, [-0.5, 1.6, 1.0]], amb: [0x7a88b8, 0.6], rim: [0x93a8ff, 0.6], fill: [0x3a4570, 0.15] },
    neon:     { key: [0xffc2ec, 1.7, [-0.9, 1.0, 1.1]], amb: [0x6a5080, 0.55], rim: [0xb88cff, 0.55], fill: [0x8af0ff, 0.9, [1.6, 0.6, -0.9]] },
    dramatic: { key: [0xffe8d0, 1.1, [1.9, 1.0, 0.1]], amb: [0x8a96b4, 0.15], rim: [0xe2eaff, 1.5], fill: [0xffffff, 0] },
  };
  function setLight(preset, level, spaceRGB) {
    let L = (preset && typeof preset === "object") ? preset : (LIGHTS[preset] || LIGHTS.studio);   // (an object: a custom set)
    if (preset === "space") {
      // Her background's own colour: in the room's light and her edge light; the main light stays near
      // white, nudged toward it, so her face keeps its true colours.
      const c = new THREE.Color().setRGB(...(spaceRGB || [0.5, 0.45, 0.6]).map(x => x));
      const hsl = c.getHSL({}), edge = new THREE.Color().setHSL(hsl.h, Math.min(0.7, hsl.s * 0.9 + 0.1), 0.7);
      const room = new THREE.Color().setHSL(hsl.h, Math.min(0.6, hsl.s), Math.max(0.55, hsl.l));
      const main = new THREE.Color(0xffffff).lerp(room, 0.12);
      L = { key: [main.getHex(), 2.0, [0.2, 1.1, 1.6]], amb: [room.getHex(), 0.55 + 0.2 * hsl.l], rim: [edge.getHex(), 0.5], fill: [edge.getHex(), 0.1] };
    }
    const k = Math.max(0.3, Math.min(1.8, (+level || 100) / 100));
    key.color.set(L.key[0]); key.intensity = L.key[1] * k;
    if (!lightUser) lightDir.set(...L.key[2]).normalize();   // the preset's own direction, unless set by hand
    aimKey();
    amb.color.set(L.amb[0]); amb.intensity = L.amb[1] * k;
    rim.color.set(L.rim[0]); rim.intensity = L.rim[1] * k;
    fill.color.set(L.fill[0]); fill.intensity = L.fill[1] * k; fill.position.set(...(L.fill[2] || [1.3, 1.0, 0.2]));
  }

  const loader = new GLTFLoader();
  loader.register(parser => new VRMLoaderPlugin(parser));
  let gltf;
  try {
    gltf = await loader.loadAsync(url);
  } catch (e) {
    onProblem && onProblem("Her body couldn't be loaded: " + (e && e.message || e));
    renderer.dispose();
    return null;
  }
  const vrm = gltf.userData.vrm;
  if (!vrm) { onProblem && onProblem("That file isn't a VRM model."); return null; }
  VRMUtils.removeUnnecessaryVertices(gltf.scene);
  if (VRMUtils.combineSkeletons) VRMUtils.combineSkeletons(gltf.scene);
  VRMUtils.rotateVRM0(vrm);                                   // older VRoid exports face the other way
  // Textures read at an angle stay crisp instead of shimmering (her eyes, mouth line, clothes' details).
  const aniso = renderer.capabilities.getMaxAnisotropy ? renderer.capabilities.getMaxAnisotropy() : 1;
  vrm.scene.traverse(o => {
    for (const m of [].concat(o.material || [])) for (const k of ["map", "shadeMultiplyTexture", "normalMap", "emissiveMap", "matcapTexture", "rimMultiplyTexture"]) {
      const t = m[k];
      if (t && t.isTexture && t.anisotropy !== aniso) { t.anisotropy = aniso; t.needsUpdate = true; }
    }
  });
  vrm.scene.traverse(o => { o.frustumCulled = false; if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  // Her eyebrows over her bangs, the way Umamusume (and most anime) draw them (Closet -> Eyebrows over her
  // hair). Only their depth is pulled toward the camera, by a few centimetres: they're still drawn where
  // they are, they just win against hair that close in front of them (her bangs), while anything farther,
  // like the back of her head when you look from behind, still covers them. VRoid's brow material is
  // "FaceBrow"; other models simply have none, and nothing changes.
  // (Tried for her bang tips and dropped: pulling or pushing the hair outlines' depth didn't remove the broken
  // dark line under curled bang tips; that's the inverted-hull outline itself on thin curled geometry.)
  const browPull = { value: 0.04 };                             // metres (Closet -> Eyebrows over her hair)
  function pullDepth(m, pull, tag) {
    if (m.userData["zarc" + tag]) return;
    m.userData["zarc" + tag] = true;
    const prev = m.onBeforeCompile, prevKey = m.customProgramCacheKey;
    m.onBeforeCompile = function (sh, r) {
      if (prev) prev.call(this, sh, r);
      sh.uniforms.zarcPull = pull;
      sh.vertexShader = "uniform float zarcPull;\n" + sh.vertexShader.replace("#include <project_vertex>", `#include <project_vertex>
  if (zarcPull > 0.0) {
    vec4 zp = projectionMatrix * vec4(mvPosition.xyz + normalize(-mvPosition.xyz) * zarcPull, 1.0);
    gl_Position.z = zp.z / zp.w * gl_Position.w;
  }`);
    };
    m.customProgramCacheKey = function () { return (prevKey ? prevKey.call(this) : "") + "|zarc" + tag; };
    m.needsUpdate = true;
  }
  vrm.scene.traverse(o => {
    for (const m of [].concat(o.material || [])) {
      if (/FaceBrow/i.test(m.name || "")) pullDepth(m, browPull, "Brow");
    }
  });

  // Depth for her face and shape (Closet -> Contour, Rim light). Both hook into her toon shader right where it
  // knows how much each spot faces away from you (1 - view . normal), just before it adds its own rim:
  //  - Contour (her skin only): a soft darkening toward a rosy shade where her skin curves away from you, the
  //    way anime and make-up shade a face. The eye judges a face's width by where its shading starts, so this
  //    slims her far more than it darkens.
  //  - Rim light (hair, skin, clothes): a thin coloured edge glow, stronger on the side away from her main
  //    light, like a backlight, so her silhouette lifts off the background.
  const contourU = { zarcContour: { value: 0.45 }, zarcContourStart: { value: 0.45 },
                     zarcContourTint: { value: new THREE.Color(0.8, 0.6, 0.64) } };
  const rimU = { zarcRimColor: { value: new THREE.Color(0, 0, 0) }, zarcRimPower: { value: 4 },
                 zarcRimDir: { value: new THREE.Vector3(-1, 0.3, 0) } };
  const FACE_PARTS = /Eye|FaceBrow|FaceEyeline|FaceEyelash|FaceMouth/i;
  vrm.scene.traverse(o => {
    for (const m of [].concat(o.material || [])) {
      if (!m || m.isOutline || !m.isMToonMaterial || m.userData.zarcDepth || FACE_PARTS.test(m.name || "")) continue;
      m.userData.zarcDepth = true;
      const skin = /SKIN/i.test(m.name || "");
      const prev = m.onBeforeCompile, prevKey = m.customProgramCacheKey;
      m.onBeforeCompile = function (sh, r) {
        if (prev) prev.call(this, sh, r);
        Object.assign(sh.uniforms, rimU, skin ? contourU : {});
        sh.fragmentShader = "uniform vec3 zarcRimColor;\nuniform float zarcRimPower;\nuniform vec3 zarcRimDir;\n"
          + (skin ? "uniform float zarcContour;\nuniform float zarcContourStart;\nuniform vec3 zarcContourTint;\n" : "")
          + sh.fragmentShader.replace("col += rimMix * rim;", `{
    float zarcFacing = clamp(1.0 - dot(viewDir, normal), 0.0, 1.0);   // 0 facing you, 1 edge-on
    ${skin ? "col *= mix(vec3(1.0), zarcContourTint, zarcContour * smoothstep(zarcContourStart, 1.0, zarcFacing));" : ""}
    float zarcSide = clamp(0.35 + 0.65 * dot(normal, zarcRimDir), 0.0, 1.0);
    col += zarcRimColor * pow(zarcFacing, zarcRimPower) * zarcSide;
  }
  col += rimMix * rim;`);
      };
      m.customProgramCacheKey = function () { return (prevKey ? prevKey.call(this) : "") + "|zarcDepth" + (skin ? "S" : ""); };
      m.needsUpdate = true;
    }
  });
  const rimBase = new THREE.Color(0.72, 0.6, 1.0);
  let rimOn = true, rimStrength = 0.5;
  function applyRim() { rimU.zarcRimColor.value.copy(rimBase).multiplyScalar(rimOn ? rimStrength : 0); }
  function setRim(on, strength, color, width) {
    rimOn = !!on;
    if (strength !== undefined) rimStrength = Math.max(0, Math.min(1.5, +strength / 100));
    if (color) rimBase.set(color);
    if (width !== undefined) rimU.zarcRimPower.value = 10.5 - Math.max(1, Math.min(10, +width));   // wider = lower power
    applyRim();
  }
  function setContour(strength, width) {
    contourU.zarcContour.value = Math.max(0, Math.min(1, +strength / 100));
    if (width !== undefined) contourU.zarcContourStart.value = 0.85 - Math.max(0, Math.min(10, +width)) * 0.07;   // wider = starts further in
  }
  // Toon shading (the Closet): how much of her is in her MToon shade colours where she turns from the light,
  // separate from Shadows (shadows cast by her hair, arms and so on). 100% is the model as made; lower pushes
  // every part toward its lit colour, by raising each material's shading shift (at 0%, all of her is lit).
  const toonMats = [];
  vrm.scene.traverse(o => { for (const m of [].concat(o.material || [])) if (m && m.isMToonMaterial && typeof m.shadingShiftFactor === "number" && !toonMats.includes(m)) {
    m.userData.zarcShift = m.shadingShiftFactor; toonMats.push(m); } });
  function setShading(pct) {
    const k = Math.max(0, Math.min(1, (pct ?? 100) / 100));
    for (const m of toonMats) { const s0 = m.userData.zarcShift; m.shadingShiftFactor = s0 + (1 - k) * (2.0 - s0); }
  }
  applyRim();
  const _rimW = new THREE.Vector3();
  function aimRim() {          // each frame: the rim comes from the far side of her main light, in view space
    _rimW.set(-lightDir.x, 0.35, -lightDir.z * 0.3);
    if (Math.abs(_rimW.x) < 0.15) _rimW.x = -0.6;          // light straight on: from her left, a little above
    _rimW.normalize().transformDirection(camera.matrixWorldInverse);
    rimU.zarcRimDir.value.copy(_rimW);
  }

  // ---- Her eyes through her hair (Closet: "Eyes through hair") ----
  // The anime way: her eyes, lashes and eyeliner show faintly through her bangs. Her hair marks where it's
  // drawn (a stencil); then a copy of each eye part (sharing her skeleton and face shapes, so it blinks and
  // looks around with her) is drawn on top at the chosen strength, only there. Each copy is brought a few
  // centimetres toward the camera for the depth test only, so it clears her bangs but never shows through
  // the side or back of her head.
  const eyeThrough = (() => {
    const PART = /EyeWhite|EyeIris|EyeHighlight|FaceEyelash|FaceEyeline/i, ORDER = ["EyeWhite", "EyeIris", "EyeHighlight", "FaceEyelash", "FaceEyeline"];
    const srcs = [];
    vrm.scene.traverse(o => { if (o.isSkinnedMesh && !Array.isArray(o.material) && o.material && !o.material.isOutline && PART.test(o.material.name || "")) srcs.push(o); });
    if (!srcs.length) return null;
    // Hair marks the stencil (1) where it's drawn; everything else of her clears it (0) where it's drawn on top.
    // So the mark means "hair is what you see here". Without the clearing, hair behind her head drawn before
    // her face left its mark under her face, and the see-through eyes were drawn over her normal eyes too,
    // washing them out (it came and went with the order things happened to be drawn in).
    vrm.scene.traverse(o => { if (/^zarc-eyes-through/.test(o.name || "")) return;
      for (const m of [].concat(o.material || [])) { if (!m || m.isOutline) continue;
        const hair = /HAIR/i.test(m.name || "");
        m.stencilWrite = true; m.stencilRef = hair ? 1 : 0; m.stencilFunc = THREE.AlwaysStencilFunc;
        m.stencilZPass = THREE.ReplaceStencilOp; m.stencilFail = THREE.KeepStencilOp; m.stencilZFail = THREE.KeepStencilOp; } });
    const bias = { value: 0.05 };                     // metres toward the camera (her bangs sit 1-4 cm in front of her eyes)
    const copies = srcs.map(src => {
      const sm = src.material, mat = new THREE.MeshBasicMaterial({
        map: sm.map || null, color: sm.color ? sm.color.clone() : new THREE.Color(1, 1, 1), transparent: true, opacity: 0.5,
        depthWrite: false, depthTest: true, side: sm.side, alphaTest: 0.02,
        stencilWrite: true, stencilRef: 1, stencilFunc: THREE.EqualStencilFunc, stencilWriteMask: 0,
        stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp });
      mat.onBeforeCompile = sh => {
        sh.uniforms.zarcBias = bias;
        sh.vertexShader = "uniform float zarcBias;\n" + sh.vertexShader.replace("#include <project_vertex>",
          "#include <project_vertex>\n  { vec4 zb = projectionMatrix * vec4(mvPosition.xyz + vec3(0.0, 0.0, zarcBias), 1.0); gl_Position.z = zb.z / zb.w * gl_Position.w; }");
      };
      const m = new THREE.SkinnedMesh(src.geometry, mat);
      m.bind(src.skeleton, src.bindMatrix);
      m.morphTargetInfluences = src.morphTargetInfluences;    // (the same array: blinks and looks follow)
      m.morphTargetDictionary = src.morphTargetDictionary;
      m.frustumCulled = false; m.name = "zarc-eyes-through";
      const k = ORDER.findIndex(n => new RegExp(n, "i").test(sm.name || ""));
      m.renderOrder = 50 + Math.max(0, k);
      m.position.copy(src.position); m.quaternion.copy(src.quaternion); m.scale.copy(src.scale);
      src.parent.add(m);
      return m;
    });
    // Her eyelids still cover them: a depth-only copy of her face skin, brought forward by the same amount,
    // is drawn just before (only behind her hair), so the parts of each eye that hide under her lids stay
    // hidden here too (without it, the edges of her eye whites showed as a pale ring).
    vrm.scene.traverse(o => {
      if (!o.isSkinnedMesh || ![].concat(o.material).some(m => m && !m.isOutline && /Face_00_SKIN/i.test(m.name || ""))) return;
      const mat = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: true, depthTest: true, transparent: true,
        stencilWrite: true, stencilRef: 1, stencilFunc: THREE.EqualStencilFunc, stencilWriteMask: 0,
        stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp });
      mat.onBeforeCompile = copies[0].material.onBeforeCompile;
      const m = new THREE.SkinnedMesh(o.geometry, mat);
      m.bind(o.skeleton, o.bindMatrix);
      m.morphTargetInfluences = o.morphTargetInfluences; m.morphTargetDictionary = o.morphTargetDictionary;
      m.frustumCulled = false; m.name = "zarc-eyes-through-lids"; m.renderOrder = 49;
      m.position.copy(o.position); m.quaternion.copy(o.quaternion); m.scale.copy(o.scale);
      o.parent.add(m); copies.push(m);
    });
    return { set(on, pct) { const a = Math.max(0, Math.min(1, (pct ?? 50) / 100)); for (const m of copies) { m.visible = !!on && a > 0; if (m.material.colorWrite !== false) m.material.opacity = a; } } };
  })();
  function setEyesThrough(on, pct) { if (eyeThrough) eyeThrough.set(on, pct); }

  // ---- Her nose (Closet -> Nose) ----
  // VRoid paints the nose into the face's skin texture (a soft pink-grey patch, hard to take out in VRoid),
  // and every outfit is its own .vrm with its own copy. So it's done here, on each load, on a copy in memory:
  // the painted nose is wiped from a small oval (each row bridged from the skin on its left to the skin on its
  // right, so her face's own soft gradients carry straight through) and the chosen nose is drawn in its place.
  // The model file is never touched. "original" keeps the model's own. Models without VRoid's face skin: no change.
  // Where: the face skin's most forward point between her eyes and mouth (her nose tip), read from the mesh;
  // VRoid's own layout if that can't be found. Sizes are in pixels of a 1024 texture, scaled to the real one.
  const noseKit = (() => {
    let mat = null;
    vrm.scene.traverse(o => { for (const m of [].concat(o.material || [])) if (!mat && m && !m.isOutline && /Face_00_SKIN/i.test(m.name || "") && m.map && m.map.image) mat = m; });
    if (!mat) return null;
    const orig = mat.map.image, W = orig.width, H = orig.height;
    if (!(W > 0 && H > 0)) return null;
    const texes = ["map", "shadeMultiplyTexture"].map(k => mat[k]).filter((t, i, a) => t && t.isTexture && t.image === orig && a.indexOf(t) === i);
    let tip = [0.5, 0.66];
    try {
      vrm.scene.updateMatrixWorld(true);
      const hu = vrm.humanoid, V = THREE.Vector3;
      const eL = hu.getRawBoneNode("leftEye"), eR = hu.getRawBoneNode("rightEye");
      if (eL && eR) {
        const a = eL.getWorldPosition(new V()), b = eR.getWorldPosition(new V()), cx = (a.x + b.x) / 2, ey = (a.y + b.y) / 2, gap = Math.max(0.01, a.distanceTo(b));
        let best = null; const v = new V();
        vrm.scene.traverse(o => {
          if (!o.isMesh || !o.geometry || !o.geometry.attributes.uv) return;
          const ms = [].concat(o.material), g = o.geometry, P = g.attributes.position, U = g.attributes.uv, idx = g.index;
          const groups = g.groups.length ? g.groups : [{ start: 0, count: idx ? idx.count : P.count, materialIndex: 0 }];
          for (const gr of groups) {
            if ((ms[gr.materialIndex] || ms[0]) !== mat) continue;
            for (let k = gr.start; k < gr.start + gr.count; k++) {
              const i = idx ? idx.getX(k) : k;
              v.fromBufferAttribute(P, i); if (o.isSkinnedMesh) o.applyBoneTransform(i, v); v.applyMatrix4(o.matrixWorld);
              if (Math.abs(v.x - cx) > gap * 0.35 || v.y > ey - gap * 0.2 || v.y < ey - gap * 1.2) continue;
              if (!best || v.z > best.z) best = { z: v.z, u: U.getX(i), w: U.getY(i) };
            }
          }
        });
        if (best && Math.abs(best.u - 0.5) < 0.08 && Math.abs(best.w - 0.66) < 0.08) tip = [best.u, best.w];
      }
    } catch (_) {}
    const S = W / 1024, tx = tip[0] * W, ty = tip[1] * H;
    let wiped = null;
    function wipe() {                     // the model's texture with its painted nose taken out (made once)
      if (wiped) return wiped;
      const c = document.createElement("canvas"); c.width = W; c.height = H;
      const g = c.getContext("2d", { willReadFrequently: true });
      g.drawImage(orig, 0, 0, W, H);
      const cx = tx, cy = ty - 27 * S, rx = 80 * S, ry = 96 * S, F = 1.25;
      const x0 = Math.max(0, Math.floor(cx - rx * F - 6)), x1 = Math.min(W, Math.ceil(cx + rx * F + 6));
      const y0 = Math.max(0, Math.floor(cy - ry * F)), y1 = Math.min(H, Math.ceil(cy + ry * F));
      const img = g.getImageData(x0, y0, x1 - x0, y1 - y0), d = img.data, bw = x1 - x0;
      const at = (x, y) => 4 * ((y - y0) * bw + (x - x0));
      for (let y = y0; y < y1; y++) {
        const q = (y - cy) / (ry * F); if (Math.abs(q) >= 1) continue;
        const hw = rx * F * Math.sqrt(1 - q * q);
        const xl = Math.max(x0 + 2, Math.floor(cx - hw) - 2), xr = Math.min(x1 - 3, Math.ceil(cx + hw) + 2);
        if (xr - xl < 3) continue;
        const L = [0, 0, 0], R = [0, 0, 0];
        for (let j = 0; j < 3; j++) for (let c3 = 0; c3 < 3; c3++) { L[c3] += d[at(xl - j, y) + c3] / 3; R[c3] += d[at(xr + j, y) + c3] / 3; }
        for (let x = xl + 1; x < xr; x++) {
          const t = (x - xl) / (xr - xl), e = Math.hypot((x - cx) / rx, (y - cy) / ry);
          const w = e <= 0.85 ? 1 : e >= F ? 0 : 1 - (e - 0.85) / (F - 0.85);
          if (w <= 0) continue;
          const o = at(x, y), ws = w * w * (3 - 2 * w);
          for (let c3 = 0; c3 < 3; c3++) d[o + c3] = d[o + c3] * (1 - ws) + (L[c3] + (R[c3] - L[c3]) * t) * ws;
        }
      }
      g.putImageData(img, x0, y0);
      return (wiped = c);
    }
    let out = null, shown = orig;
    function show(im) { if (shown === im && im !== out) return; shown = im; for (const t of texes) { t.image = im; t.needsUpdate = true; } }
    function set(style, strength, size, lift) {
      style = String(style || "original").toLowerCase();
      if (style === "original" || !texes.length) return show(orig);
      const base = wipe();
      if (style === "none") return show(base);
      if (!out) { out = document.createElement("canvas"); out.width = W; out.height = H; }
      const g = out.getContext("2d"), k = Math.max(0, Math.min(1.5, (+strength || 100) / 100)), z = S * Math.max(0.5, Math.min(2, (+size || 100) / 100));
      const x = tx, y = ty - (+lift || 0) * 3 * S;
      g.clearRect(0, 0, W, H); g.filter = "none"; g.globalAlpha = 1; g.drawImage(base, 0, 0);
      g.save();
      if (style === "dot") {                    // a tiny soft dot at the tip
        g.filter = "blur(" + (1.5 * z).toFixed(2) + "px)"; g.fillStyle = "rgba(205,140,130," + Math.min(1, 0.6 * k) + ")";
        g.beginPath(); g.ellipse(x, y - 11 * z, 5 * z, 3 * z, 0, 0, Math.PI * 2); g.fill();
      } else if (style === "side") {            // a soft shadow down one side of the bridge
        g.filter = "blur(" + (2 * z).toFixed(2) + "px)"; g.fillStyle = "rgba(205,145,135," + Math.min(1, 0.5 * k) + ")";
        g.beginPath(); g.ellipse(x + 10 * z, y - 23 * z, 2 * z, 11 * z, -12 * Math.PI / 180, 0, Math.PI * 2); g.fill();
      } else {                                  // "uma": Umamusume's nose, one fine stroke down the bridge to the tip, fading in from the top
        const top = [x + 7 * z, y - 52 * z], end = [x + 1 * z, y - 11 * z];
        const gr = g.createLinearGradient(top[0], top[1], end[0], end[1]);
        gr.addColorStop(0, "rgba(185,115,110,0)"); gr.addColorStop(0.35, "rgba(185,115,110," + Math.min(1, 0.5 * k) + ")");
        gr.addColorStop(1, "rgba(175,105,100," + Math.min(1, 0.8 * k) + ")");
        g.filter = "blur(" + (0.6 * z).toFixed(2) + "px)"; g.strokeStyle = gr; g.lineCap = "round"; g.lineWidth = 2.6 * z;
        g.beginPath(); g.moveTo(top[0], top[1]); g.quadraticCurveTo(x + 6 * z, y - 28 * z, end[0], end[1]); g.stroke();
        g.fillStyle = "rgba(175,105,100," + Math.min(1, 0.7 * k) + ")";   // the little foot at the tip
        g.beginPath(); g.ellipse(end[0] - 2 * z, end[1] + 0.5 * z, 3 * z, 1.3 * z, -0.15, 0, Math.PI * 2); g.fill();
      }
      g.restore();
      show(out);
    }
    return { set, tip: () => tip.slice() };
  })();
  function setNose(style, strength, size, lift) { if (noseKit) noseKit.set(style, strength, size, lift); }
  scene.add(vrm.scene);
  vrm.scene.updateMatrixWorld(true);
  {                                                // her shadow box follows her: centred a little below her head
    const hb = vrm.humanoid.getRawBoneNode("head");
    if (hb) { hb.getWorldPosition(key.target.position); key.target.position.y -= 0.2; }
    aimKey();
  }

  const bone = name => vrm.humanoid && vrm.humanoid.getNormalizedBoneNode(name);
  // Every single face shape the model has (VRoid: Fcl_BRW_*, Fcl_EYE_*, Fcl_MTH_*, Fcl_HA_*...), by name.
  const shapeAt = {};
  vrm.scene.traverse(o => {
    if (o.morphTargetDictionary && o.morphTargetInfluences)
      for (const [n, i] of Object.entries(o.morphTargetDictionary)) (shapeAt[n] = shapeAt[n] || []).push([o, i]);
  });
  const em = vrm.expressionManager;
  const has = name => !!(em && em.getExpression(name));

  // Older VRM 0.x models (most VRoid exports before VRM 1.0) have their bones' x and z turned the other
  // way round (three-vrm's own retargeting example flips them the same way), so every pose goes through this.
  const FLIP = vrm.meta && vrm.meta.metaVersion === "0" ? -1 : 1;
  const rot = (b, x, y, z) => { if (b) b.rotation.set(FLIP * x, y, FLIP * z); };

  const restPose = vrm.humanoid ? restOf(vrm) : {};            // for MMD motions: her bones before any pose
  // Arms down from the T-pose models are saved in, and a relaxed bend at the elbows.
  // (a little out from her sides, so her skirt can sway past her hands without catching)
  const pose = { leftUpperArm: [0, 0, -1.1], rightUpperArm: [0, 0, 1.1], leftLowerArm: [0, -0.18, -0.1],
                 rightLowerArm: [0, 0.18, 0.1], leftHand: [0, 0, -0.1], rightHand: [0, 0, 0.1] };
  for (const [name, r] of Object.entries(pose)) rot(bone(name), ...r);

  // Frame her from the chest up, the way a video call would.
  vrm.scene.updateMatrixWorld(true);
  const headPos = new THREE.Vector3();
  (bone("head") || vrm.scene).getWorldPosition(headPos);
  const lookTarget = new THREE.Object3D();
  scene.add(lookTarget);
  if (vrm.lookAt) vrm.lookAt.target = lookTarget;

  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.12;
  controls.screenSpacePanning = true;
  controls.minDistance = 0.3;
  controls.maxDistance = 6;
  controls.zoomSpeed = 0.8;
  controls.rotateSpeed = 0.7;
  let moved = false;                                           // once you've moved the view, a resize keeps it
  controls.addEventListener("start", () => { moved = true; });

  // The lens (Closet -> Lens): a narrower field of view looks flatter, closer to how VRoid Studio shows her
  // (anime faces are drawn to be seen nearly flat; up close, a wide lens makes her nose and cheeks a touch
  // bigger than her ears and hair). The camera steps back by just as much, so she stays the same size.
  // Her outlines (MToon): VRoid exports their width in metres (her jaw and hair: about 0.9 mm). Seen from our
  // flatter lens, a step further back than VRoid's editor, and drawn at 1.5x detail then scaled down, that
  // comes out a hairline, so her jaw melted into her neck and her face read wider. Closet -> Outlines scales them.
  let outlineMult = 2, hairOutlineMult = 1.25;   // hair thinner: at 2x the bang tips grew dark jagged wedges
  function applyOutlines() {
    if (!vrm) return;
    vrm.scene.traverse(o => {
      if (!o.isMesh) return;
      for (const m of [].concat(o.material)) {
        if (!m || !m.isOutline || m.outlineWidthFactor === undefined) continue;
        if (m.userData.zarcW0 === undefined) m.userData.zarcW0 = m.outlineWidthFactor;
        m.outlineWidthFactor = m.userData.zarcW0 * (/_HAIR/i.test(m.name || "") ? hairOutlineMult : outlineMult);
      }
    });
  }
  function setOutlines(mult, hair) {
    outlineMult = Math.max(0, Math.min(5, +mult));
    if (hair !== undefined) hairOutlineMult = Math.max(0, Math.min(5, +hair));
    applyOutlines();
  }
  function setHeadFollow(on) { headFollow = on ? 1 : 0; }

  // Eye reach (Closet -> Eye reach): VRoid maps a full 90 degrees of "where to look" onto only 12-15 degrees
  // of eye turn (her model's own maximum, before the iris hides under the lids), so someone 30 degrees to her
  // side got about 5 degrees of glance. Reach divides that 90 down: at 3x her eyes reach their full turn by
  // 30 degrees off, and look right at you instead of roughly your way. The maximum itself is never exceeded.
  let eyeReach = 2;
  const EYE_MAX = 0.9;          // her eyes' furthest turn, x the model's own: a touch less, so they never look strained
  function applyEyeReach() {
    const ap = vrm && vrm.lookAt && vrm.lookAt.applier;
    if (!ap) return;
    for (const k of ["rangeMapHorizontalInner", "rangeMapHorizontalOuter", "rangeMapVerticalDown", "rangeMapVerticalUp"]) {
      const m = ap[k];
      if (!m || m.inputMaxValue === undefined) continue;
      if (m.zarcIn0 === undefined) { m.zarcIn0 = m.inputMaxValue; m.zarcOut0 = m.outputScale; }
      m.inputMaxValue = m.zarcIn0 / eyeReach;
      m.outputScale = m.zarcOut0 * EYE_MAX;
    }
  }
  function setEyeReach(r) { eyeReach = Math.max(1, Math.min(6, +r || 1)); applyEyeReach(); }
  applyEyeReach();
  applyOutlines();

  function setBrows(cm) { browPull.value = Math.max(0, Math.min(10, +cm || 0)) / 100; }

  const BASE_FOV = 26;
  let lensK = 1;                                                // how much farther than at 26 degrees
  function setLens(fov) {
    fov = Math.max(1, Math.min(40, +fov || BASE_FOV));
    const k = Math.tan(BASE_FOV * Math.PI / 360) / Math.tan(fov * Math.PI / 360);
    const off = camera.position.clone().sub(controls.target).multiplyScalar(k / lensK);   // a moved view keeps its framing
    camera.position.copy(controls.target).add(off);
    lensK = k;
    camera.fov = fov; camera.far = 30 * k; camera.near = Math.max(0.05, 0.1 * k * 0.5);
    controls.minDistance = 0.3 * k; controls.maxDistance = 6 * k;
    camera.updateProjectionMatrix(); controls.update();
  }

  function home() {
    // Taller than wide (a narrow strip, a portrait window): step back so her shoulders still fit.
    const dist = (camera.aspect < 0.8 ? 2.1 : 1.6) * lensK;
    // Aimed a little above the head bone's height, so tall ears and hair ornaments stay in view.
    camera.position.set(0, headPos.y + 0.06, dist);
    controls.target.set(0, headPos.y - 0.06, 0);
    controls.update();
    moved = false;
  }
  function frame() {
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    renderer.setPixelRatio(pixelRatio(w, h));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (!moved) home();
  }
  frame();
  canvas.addEventListener("dblclick", home);
  const ro = new ResizeObserver(frame);
  ro.observe(canvas);

  // ---------------- what she's doing ----------------
  let level = 0, mouth = 0, talking = 0, state = "idle";
  const es = new EventSource("/events");                       // her voice loudness, 30 times a second
  es.onmessage = e => { try { const d = JSON.parse(e.data); level = +d.v || 0; state = d.s || "idle"; } catch (_) {} };

  const feeling = Object.fromEntries(FEELINGS.map(f => [f, 0]));
  let target = Object.fromEntries(FEELINGS.map(f => [f, 0]));
  let shapeTarget = {}, shapeNow = {};          // single shapes: from faces, or named directly
  let faces = { ...BUILTIN_FACES };            // the face lab's saved faces (and the built-in ones): name -> { shape: weight }
  let held = null, talkTest = false;            // the face lab: its face, shown as is; "try talking"
  let feltAt = 0;
  function parseFace(spec) {
    const t = Object.fromEntries(FEELINGS.map(f => [f, 0])), st = {};
    for (const part of String(spec || "").split(",")) {
      const [raw, w] = part.trim().split(":");
      const name = (raw || "").trim(), k = Math.max(0, Math.min(1, w === undefined ? 1 : +w || 0));
      if (FEELINGS.includes(name)) { if (has(name)) t[name] = k; }
      else if (faces[name]) for (const [sh, v] of Object.entries(faces[name])) st[sh] = Math.min(1, (st[sh] || 0) + v * k);
      else if (shapeAt[name]) st[name] = Math.min(1, (st[name] || 0) + k);
    }
    return { t, st };
  }
  // Her resting face: what her face goes back to when a feeling fades (the face lab: "Her resting face").
  let restSpec = "soft smile", rest = { t: Object.fromEntries(FEELINGS.map(f => [f, 0])), st: {} };
  function setResting(spec) { restSpec = spec == null ? "soft smile" : String(spec); rest = parseFace(restSpec); }
  function feel(spec) {
    const { t, st } = parseFace(spec);
    target = t; shapeTarget = st; feltAt = performance.now();
  }
  const isMouth = n => /^Fcl_(MTH|ALL)_/.test(n), isEyes = n => /^Fcl_(EYE|ALL)_/.test(n);
  let added = [];                               // what this frame added on top of her expressions

  const pose_ = { lean: 0, yaw: 0, pitch: 0, wantYaw: 0, wantPitch: 0 };

  // ---------------- motions (.vrma files: VRM Animation) ----------------
  // A motion blends in over her idle pose, plays, and blends back out. Her face, eyes, ears and tail
  // physics keep working through it (the tail follows her hips as she moves).
  const mixer = new THREE.AnimationMixer(vrm.scene);
  const animLoader = new GLTFLoader();
  animLoader.register(parser => new VRMAnimationLoaderPlugin(parser));
  const clips = new Map();
  let motion = null;                                   // { action, ending, endAt }
  const vmdData = new Map();                           // url -> parsed .vmd (parsed once, baked per model)
  async function loadMotion(url, target, rest, opts = {}) {
    if (opts.vmd) {
      if (!vmdData.has(url)) {
        const r = await fetch(url);
        if (!r.ok) throw new Error("couldn't read that motion");
        vmdData.set(url, parseVMD(await r.arrayBuffer()));
      }
      return vmdClip(vmdData.get(url), target, rest || restPose);
    }
    const g = await animLoader.loadAsync(url);
    const va = g.userData.vrmAnimations && g.userData.vrmAnimations[0];
    if (!va) throw new Error("that file has no VRM animation in it");
    return createVRMAnimationClip(va, target);
  }
  // Her idle: the built-in one (breathing, arms down), or a looping motion she settles back into.
  let idle = null;                                     // { url, action }
  const idleKey = (url, opts) => url + "|" + (opts.loop || 0) + "|" + (opts.tidy ? 1 : 0);
  let shape = null;                                    // her body's shape, read once (for keeping her arms clear)
  async function setIdle(url, opts = {}) {
    if (!url) {
      if (idle) { const a = idle.action; a.fadeOut(0.6); setTimeout(() => { if (!idle || idle.action !== a) { a.stop(); mixer.uncacheAction(a.getClip()); } }, 700); }
      idle = null;
      return 0;
    }
    if (idle && idle.key === idleKey(url, opts)) return idle.report;
    let clip = await loadMotion(url, vrm, restPose, opts);
    clip = smoothLoop(clip, +opts.loop || 0);
    let report = { tidy: false };
    if (opts.tidy) {
      // worked out once, here: standing her up and keeping her arms out of her body, then looped as is
      try {
        if (!shape) shape = bodyShape(vrm, restPose);
        report = tidyClip(clip, vrm, restPose, shape, { loop: true });
        clip = report.clip; delete report.clip; report.tidy = true;
      } catch (e) { console.warn("tidying her idle:", e); }
    }
    const action = mixer.clipAction(clip);
    action.setLoop(THREE.LoopRepeat, Infinity);
    action.reset().play();
    const was = idle && idle.action;
    if (motion && !motion.ending) action.enabled = false;       // a motion is playing: it comes back after
    else { action.setEffectiveWeight(1).fadeIn(0.6); if (was) was.fadeOut(0.6); }
    if (was) setTimeout(() => { if (!idle || idle.action !== was) { was.stop(); mixer.uncacheAction(was.getClip()); } }, 700);
    idle = { key: idleKey(url, opts), action, report };
    return report;
  }
  async function play(url, opts = {}) {
    const key = url + (opts.vmd ? "|vmd" : "");
    if (!clips.has(key)) clips.set(key, await loadMotion(url, vrm, restPose, opts));
    const clip = clips.get(key), action = mixer.clipAction(clip);
    if (motion && motion.action !== action) motion.action.fadeOut(0.35);
    if (idle && idle.action.enabled) idle.action.fadeOut(0.35);
    action.reset();
    action.setLoop(opts.loop ? THREE.LoopRepeat : THREE.LoopOnce, opts.loop ? Infinity : 1);
    action.clampWhenFinished = true;
    action.setEffectiveWeight(1).fadeIn(0.35).play();
    motion = { action, ending: false, endAt: 0 };
    return clip.duration;
  }
  function stopMotion() {
    if (motion && !motion.ending) {
      motion.action.fadeOut(0.45); motion.ending = true; motion.endAt = performance.now() + 500;
      if (idle) { idle.action.enabled = true; idle.action.setEffectiveWeight(1).fadeIn(0.45); }
    }
  }
  mixer.addEventListener("finished", e => { if (motion && e.action === motion.action) stopMotion(); });

  // Preview pictures: a second copy of her, out of sight, posed part-way through a motion, full length.
  let thumbRig = null;
  async function thumbnail(motionUrl, opts = {}) {
    if (!thumbRig) {
      const c = document.createElement("canvas");
      const r = new THREE.WebGLRenderer({ canvas: c, antialias: true, alpha: true, preserveDrawingBuffer: true });
      r.setPixelRatio(1); r.setSize(240, 320, false); r.outputColorSpace = THREE.SRGBColorSpace;
      const sc = new THREE.Scene();
      sc.add(new THREE.AmbientLight(0xffffff, 0.7));            // her studio light (like VRoid Studio's)
      const d = new THREE.DirectionalLight(0xffffff, 2.2); d.position.set(0.2, 1.1, 1.6); sc.add(d);
      const rimT = new THREE.DirectionalLight(0xffffff, 0.25); rimT.position.set(-1.2, 1.4, -1.0); sc.add(rimT);
      const g = await loader.loadAsync(url);
      const v2 = g.userData.vrm;
      VRMUtils.rotateVRM0(v2);
      v2.scene.traverse(o => { o.frustumCulled = false; });
      sc.add(v2.scene);
      thumbRig = { c, r, sc, v2, rest: restOf(v2), cam: new THREE.PerspectiveCamera(30, 240 / 320, 0.1, 30), mx: new THREE.AnimationMixer(v2.scene) };
    }
    const { c, r, sc, v2, cam, mx, rest } = thumbRig;
    const clip = await loadMotion(motionUrl, v2, rest, opts);
    mx.stopAllAction();
    mx.clipAction(clip).play();
    mx.setTime(clip.duration * 0.45);                  // part-way through: the motion, not the start pose
    v2.humanoid.update();
    v2.scene.updateMatrixWorld(true);
    const hips = (v2.humanoid.getRawBoneNode("hips") || v2.scene).getWorldPosition(new THREE.Vector3());
    cam.position.set(hips.x, hips.y + 0.05, hips.z + 3.3);
    cam.lookAt(hips.x, hips.y - 0.02, hips.z);
    r.render(sc, cam);
    const data = c.toDataURL("image/jpeg", 0.85);
    mx.stopAllAction(); mx.uncacheClip(clip);
    return data;
  }
  function dropThumbs() {
    if (!thumbRig) return;
    VRMUtils.deepDispose(thumbRig.v2.scene); thumbRig.r.dispose(); thumbRig.r.forceContextLoss(); thumbRig = null;
  }

  // ---------------- ears and tail ----------------
  // Found by themselves. A tail: a swaying bone chain named "...Tail..." (VRoid's tail accessories). Ears:
  // the highest mirrored pair of swaying hair chains on top of her head (VRoid makes animal ears from hair).
  // Or named in config (display.ears "J_a,J_b", display.tail "J_name"; "off" for none).
  const swayBones = new Set();
  const sbm = vrm.springBoneManager;
  if (sbm && sbm.joints) for (const j of sbm.joints) swayBones.add(j.bone);
  const chainFrom = root => {
    const out = [root];
    for (let b = root; out.length < 8;) {
      const next = b.children.find(c => swayBones.has(c));
      if (!next) break;
      out.push(next); b = next;
    }
    return out;
  };
  const roots = [...swayBones].filter(b => !swayBones.has(b.parent));
  const rawHead = vrm.humanoid && vrm.humanoid.getRawBoneNode("head");
  vrm.scene.updateMatrixWorld(true);
  const restPos = b => b.getWorldPosition(new THREE.Vector3());
  let parts = { ears: [], tail: [] };
  // Her skirt gives way to her hands: invisible spheres on her hands and forearms push its sway bones
  // aside, the way cloth moves when a hand rests against it (hands behind her back, clasped in front).
  (function handsMoveSkirt() {
    if (!sbm || !vrm.humanoid) return;
    const skirt = [...sbm.joints].filter(j => /skirt/i.test(j.bone.name));
    if (!skirt.length) return;
    vrm.humanoid.update(); vrm.scene.updateMatrixWorld(true);
    const raw = n => vrm.humanoid.getRawBoneNode(n), colliders = [];
    for (const s of ["left", "right"]) {
      const fore = raw(s + "LowerArm"), hand = raw(s + "Hand");
      if (!fore || !hand) continue;
      const e = fore.getWorldPosition(new THREE.Vector3()), w = hand.getWorldPosition(new THREE.Vector3());
      const along = w.clone().sub(e).normalize();
      const spots = [[fore, e.clone().lerp(w, 0.55), 0.03], [hand, w.clone(), 0.03],
                     [hand, w.clone().addScaledVector(along, 0.06), 0.038], [hand, w.clone().addScaledVector(along, 0.11), 0.03]];
      for (const [bone, at, r] of spots) {
        const col = new VRMSpringBoneCollider(new VRMSpringBoneColliderShapeSphere({ offset: bone.worldToLocal(at.clone()), radius: r }));
        bone.add(col); colliders.push(col);
      }
    }
    const hands = { colliders };
    for (const j of skirt) { j.colliderGroups = [...j.colliderGroups, hands]; sbm.addJoint(j); }
  })();

  // Her hair stays off her body (Closet -> Hair). VRoid gives long hair only a few joints, far apart (hers:
  // 5 down to her thighs, about 19 cm apart), and tests just those joint points against small spheres on her
  // arms, so an arm moving back slips between two joints and the strand goes through it. After her physics
  // each frame, this tests every whole hair segment against capsules on her arms, hands, back, hips and thighs
  // (sized from her own mesh, so any outfit fits) and bends the strand just clear, telling her physics so it
  // carries on from there. Wherever hair already rests inside one at rest (front locks on her chest), that much
  // is allowed, so her styling isn't pushed about.
  const hairGuard = (() => {
    if (!sbm || !sbm.joints || !vrm.humanoid) return null;
    const hairJ = [...sbm.joints].filter(j => /hair/i.test(j.bone.name) && !/tail/i.test(j.bone.name) && j.bone.parent);
    if (!hairJ.length) return null;
    const raw = n => vrm.humanoid.getRawBoneNode(n);
    vrm.humanoid.update(); vrm.scene.updateMatrixWorld(true);
    const V3 = THREE.Vector3, W = b => b.getWorldPosition(new V3());
    // Her surface, per bone: skin and clothes (not hair, face or eyes), each point given to the bone that moves it most.
    const pts = new Map(), v = new V3();
    vrm.scene.traverse(o => {
      if (!o.isSkinnedMesh || !o.geometry.attributes.skinIndex || !o.getVertexPosition) return;
      if ([].concat(o.material).every(m => /HAIR|FACE|EYE/i.test((m && m.name) || ""))) return;
      const idx = o.geometry.attributes.skinIndex, wt = o.geometry.attributes.skinWeight, bones = o.skeleton.bones;
      const step = Math.max(1, Math.floor(idx.count / 30000));
      for (let k = 0; k < idx.count; k += step) {
        let best = -1, bw = 0;
        for (let c = 0; c < 4; c++) { const w = wt.getComponent(k, c); if (w > bw) { bw = w; best = idx.getComponent(k, c); } }
        const bone = bones[best];
        if (bw < 0.5 || !bone || /hair/i.test(bone.name)) continue;
        o.getVertexPosition(k, v); v.applyMatrix4(o.matrixWorld);
        let arr = pts.get(bone); if (!arr) pts.set(bone, arr = []); arr.push(v.clone());
      }
    });
    const pct = (a, q) => { if (!a.length) return 0; const s2 = [...a].sort((x, y) => x - y); return s2[Math.min(s2.length - 1, Math.floor(q * s2.length))]; };
    const caps = [], at = (bone, p) => [bone, bone.worldToLocal(p.clone())];
    const near = (A, ax, L2, p) => { const t = p.clone().sub(A).dot(ax) / L2; return [t, A.clone().addScaledVector(ax, t)]; };
    let kindArm = false;
    function limb(b0, b1, lo, hi, tipOf) {             // a capsule down one bone of her arm or leg
      if (!b0 || !(b1 || tipOf)) return;
      const A = W(b0), B = b1 ? W(b1) : tipOf(A), ax = B.clone().sub(A), L2 = ax.lengthSq();
      if (L2 < 1e-6) return;
      const d = [];
      for (const p of pts.get(b0) || []) { const [t, q] = near(A, ax, L2, p); if (t > 0.1 && t < 0.9) d.push(p.distanceTo(q)); }
      const r = Math.max(lo, Math.min(hi, d.length > 8 ? pct(d, 0.75) : (lo + hi) / 2));
      caps.push({ a: at(b0, A), b: at(b1 || b0, B), r, limb: !!kindArm, arm: kindArm === "arm" });
    }
    function trunk(b0, b1, extra) {                    // her body: two capsules side by side (a rounded slab)
      // Measured front and back (her chest and bust included), so hair falling forward rests on her
      // chest instead of passing into it; the slab is centred between the two.
      if (!b0 || !b1) return;
      const A = W(b0), B = W(b1), ax = B.clone().sub(A), L2 = ax.lengthSq();
      if (L2 < 1e-6) return;
      const back = [], front = [], side = [];
      for (const bone of [b0, ...(extra || [])]) for (const p of pts.get(bone) || []) {
        const [t, q] = near(A, ax, L2, p); if (t < -0.1 || t > 1.1) continue;
        const dx = p.x - q.x, dz = p.z - q.z;
        if (Math.abs(dx) < 0.06) (dz < 0 ? back : front).push(Math.abs(dz));
        if (Math.abs(dz) < 0.05) side.push(Math.abs(dx));
      }
      const rb = back.length > 8 ? pct(back, 0.85) : 0.08, rf = front.length > 8 ? pct(front, 0.85) : rb;
      const r = Math.max(0.04, Math.min(0.16, (rb + rf) / 2)), zc = Math.max(-0.08, Math.min(0.08, (rf - rb) / 2));
      const off = Math.max(0, (side.length > 8 ? pct(side, 0.85) : r) - r);
      for (const sx of off > 0.01 ? [-off, off] : [0])
        caps.push({ a: at(b0, A.clone().add(new V3(sx, 0, zc))), b: at(b1, B.clone().add(new V3(sx, 0, zc))), r });
    }
    for (const s of ["left", "right"]) {
      kindArm = "arm";
      limb(raw(s + "UpperArm"), raw(s + "LowerArm"), 0.025, 0.08);
      limb(raw(s + "LowerArm"), raw(s + "Hand"), 0.02, 0.07);
      kindArm = "hand";
      const fore = raw(s + "LowerArm"), hand = raw(s + "Hand");
      if (fore && hand) limb(hand, raw(s + "MiddleProximal") ? null : null, 0.025, 0.05,
        A => A.clone().addScaledVector(W(hand).sub(W(fore)).normalize(), 0.09));
      kindArm = false;
      limb(raw(s + "UpperLeg"), raw(s + "LowerLeg"), 0.04, 0.11);
    }
    const hips = raw("hips"), spine = raw("spine"), chest = raw("chest"), upper = raw("upperChest"), neck = raw("neck");
    const skirtBones = hips ? [...pts.keys()].filter(b => /skirt/i.test(b.name)) : [];
    trunk(hips, spine, skirtBones.concat([raw("leftUpperLeg"), raw("rightUpperLeg")].filter(Boolean)).filter(b => b !== hips));
    const bust = [...pts.keys()].filter(b => /bust|breast/i.test(b.name));   // (her bust sways on its own bones)
    trunk(spine, chest || upper || neck);
    if (chest) trunk(chest, upper || neck, upper ? [] : bust);
    if (upper && neck) trunk(upper, neck, bust);
    if (!caps.length) return null;
    const H = 0.04;                                    // the thickness of a strand of her hair (each side of its bone)
    // Her back, the way hair is moved by an arm: it drapes over the arm toward her back, not off to one side.
    const backBone = upper || chest || spine || hips, backDir = new V3(), _bq = new THREE.Quaternion();
    const backLocal = backBone ? new V3(0, 0, -1).applyQuaternion(backBone.getWorldQuaternion(new THREE.Quaternion()).invert()) : null;
    // closest points between segments p0-p1 and q0-q1 -> [s on p, distance, point on p, point on q]
    const _d1 = new V3(), _d2 = new V3(), _r = new V3(), _ps = new V3(), _qs = new V3();
    function closest(p0, p1, q0, q1) {
      _d1.subVectors(p1, p0); _d2.subVectors(q1, q0); _r.subVectors(p0, q0);
      const a = _d1.dot(_d1), e = _d2.dot(_d2), f = _d2.dot(_r);
      let s2, t;
      if (a < 1e-9) { s2 = 0; t = Math.max(0, Math.min(1, f / e)); }
      else {
        const c = _d1.dot(_r);
        if (e < 1e-9) { t = 0; s2 = Math.max(0, Math.min(1, -c / a)); }
        else {
          const b = _d1.dot(_d2), den = a * e - b * b;
          s2 = den > 1e-9 ? Math.max(0, Math.min(1, (b * f - c * e) / den)) : 0;
          t = (b * s2 + f) / e;
          if (t < 0) { t = 0; s2 = Math.max(0, Math.min(1, -c / a)); } else if (t > 1) { t = 1; s2 = Math.max(0, Math.min(1, (b - c) / a)); }
        }
      }
      _ps.copy(p0).addScaledVector(_d1, s2); _qs.copy(q0).addScaledVector(_d2, t);
      return s2;
    }
    // her hair, chain by chain from the head down (the order a push carries down a strand)
    const inHair = new Set(hairJ.map(j => j.bone)), byBone = new Map(hairJ.map(j => [j.bone, j]));
    const chains = hairJ.filter(j => !inHair.has(j.bone.parent)).map(j => {
      const out = [j];
      for (let b = j.bone; out.length < 32;) { const n = b.children.find(c => byBone.has(c)); if (!n) break; out.push(byBone.get(n)); b = n; }
      return out;
    });
    // Her very long back hair (Closet: "Long hair and her arms"): it can fall past her arms, still not through
    // her hands. Long = a chain over 40 cm. "through" also drops VRoid's own arm colliders from those strands.
    const longJ = new Set();
    for (const ch of chains) {
      let len = 0; for (let i = 1; i < ch.length; i++) len += W(ch[i].bone).distanceTo(W(ch[i - 1].bone));
      const last = ch[ch.length - 1], end = last.initialLocalChildPosition.clone().applyMatrix4(last.bone.matrixWorld);
      if (len + W(last.bone).distanceTo(end) > 0.4) ch.forEach(j => longJ.add(j));
    }
    const armBones = new Set(["leftUpperArm", "leftLowerArm", "rightUpperArm", "rightLowerArm"].map(raw).filter(Boolean));
    const modelGroups = new Map([...longJ].map(j => [j, j.colliderGroups]));
    const noArms = new Map();                          // (each VRoid group, without its arm spheres; made once)
    let armsThrough = true;
    function setArms(through) {
      armsThrough = !!through;
      for (const [j, groups] of modelGroups) j.colliderGroups = !armsThrough ? groups : groups.map(g => {
        if (!g.colliders.some(c => armBones.has(c.parent))) return g;
        if (!noArms.has(g)) noArms.set(g, { name: g.name, colliders: g.colliders.filter(c => !armBones.has(c.parent)) });
        return noArms.get(g);
      });
    }
    const A = new V3(), B = new V3(), head = new V3(), tail = new V3(), push = new V3(), n = new V3(), _side = new V3(), m4 = new THREE.Matrix4();
    const tailOf = (j, out) => out.copy(j.initialLocalChildPosition).applyMatrix4(j.bone.matrixWorld);
    const ends = c => { A.copy(c.a[1]).applyMatrix4(c.a[0].matrixWorld); B.copy(c.b[1]).applyMatrix4(c.b[0].matrixWorld); };
    // how far each strand already rests inside each capsule (allowed), and which side of it each strand
    // rests on (kept in the body part's own frame): pushed out of her body, hair goes back to that side,
    // so a lock resting on her chest stays in front instead of being shoved round behind her shoulder
    const allow = new Map(), restSide = new Map(), _q = new THREE.Quaternion(), frame = () => backBone || hips;
    for (const ch of chains) for (const j of ch) {
      head.setFromMatrixPosition(j.bone.matrixWorld); tailOf(j, tail);
      const row = [], sides = [];
      caps.forEach(c => {
        ends(c); closest(head, tail, A, B);
        row.push(Math.max(0, c.r + H - _ps.distanceTo(_qs)));
        const d = _ps.clone().sub(_qs); d.y = 0;
        sides.push(d.lengthSq() > 1e-8 ? d.normalize().applyQuaternion(frame().getWorldQuaternion(_q).invert()) : null);
      });
      allow.set(j, row); restSide.set(j, sides);
    }
    let on = true;
    function solve() {
      if (!on) return;
      const skip = new Set([...parts.tail, ...parts.ears.map(e => e.b)]);
      for (const c of caps) { ends(c); c.A = (c.A || new V3()).copy(A); c.B = (c.B || new V3()).copy(B); }
      if (backLocal) backDir.copy(backLocal).applyQuaternion(backBone.getWorldQuaternion(_bq)).normalize(); else backDir.set(0, 0, -1);
      for (const ch of chains) for (const j of ch) {
        if (skip.has(j.bone) || !j._boneAxis) continue;
        for (let pass = 0; pass < 2; pass++) {        // (a second look, in case the first move met another part of her)
        head.setFromMatrixPosition(j.bone.matrixWorld); tailOf(j, tail);
        const L = head.distanceTo(tail), row = allow.get(j), sides = restSide.get(j);
        push.set(0, 0, 0);
        const pastArms = armsThrough && longJ.has(j);
        caps.forEach((c, i) => {
          if (pastArms && c.arm) return;               // (long hair falls past her arms; hands still count)
          const s2 = closest(head, tail, c.A, c.B);
          if (s2 < 0.02) return;
          n.subVectors(_ps, _qs); const d = n.length(), need = c.r + H - row[i];
          if (d >= need) return;
          if (d < 1e-5) n.copy(backDir); else n.divideScalar(d);
          // Back out the side the strand rests on (in her chest's frame, so it holds as her arms swing):
          // long hair behind her arms goes over them toward her back; locks resting on her chest stay in front.
          if (sides[i]) n.add(_side.copy(sides[i]).applyQuaternion(frame().getWorldQuaternion(_q)).multiplyScalar(2)).normalize();
          else if (c.limb) n.multiplyScalar(0.5).add(backDir).normalize();
          push.addScaledVector(n, (need - d) / Math.max(s2, 0.3));
        });
        if (push.lengthSq() < 1e-10) break;
        if (push.length() > 0.5 * L) push.setLength(0.5 * L);          // (one frame never swings a strand far)
        const nt = tail.clone().add(push).sub(head).setLength(L).add(head);
        m4.multiplyMatrices(j.bone.parent.matrixWorld, j._initialLocalMatrix).invert();
        j.bone.quaternion.setFromUnitVectors(j._boneAxis, nt.clone().applyMatrix4(m4).normalize()).premultiply(j._initialLocalRotation);
        j.bone.updateMatrix(); j.bone.updateMatrixWorld(true);
        if (!j.center) { const dlt = nt.sub(tail); j._currentTail.add(dlt); j._prevTail.add(dlt); }
        }
      }
    }
    setArms(true);
    return { solve, setArms, set: x => { on = !!x; }, caps: () => caps.map(c => ({ r: +c.r.toFixed(3), a: c.a[0].name, b: c.b[0].name })) };
  })();
  function setHairGuard(on, arms) { if (hairGuard) { hairGuard.set(on); if (arms !== undefined) hairGuard.setArms(arms !== "drape"); } }
  let testPose = null;                               // (tests: a pose set just before her physics each frame)

  function findParts(cfg) {
    // Standard Edition: switched off. This found (or, with madeEars, built) animal ears and a tail on the
    // model and gave them twitches, moods and weight. It was written for one companion's model (Redcane's;
    // hair-piece ears with no bones of their own), and isn't general enough yet for everyone's. It's kept
    // here, commented out, for anyone who wants to bring it back: remove the comment marks and set
    // display.ears / display.tail to "auto" in config.json.
    parts = { ears: [], tail: [] };
    void cfg;
    /*
    const byName = n => vrm.scene.getObjectByName(n);
    const want = cfg || {};
    // tail
    let tail = null;
    if (String(want.tail || "auto") === "off") tail = null;
    else if (want.tail && want.tail !== "auto") tail = byName(want.tail) || null;
    else tail = roots.find(b => /tail/i.test(b.name)) || null;
    // ears
    let ears = [];
    const e = String(want.ears || "auto");
    if (e !== "off" && e !== "auto") ears = e.split(",").map(n => byName(n.trim())).filter(Boolean);
    else if (e === "auto" && rawHead) {
      // Ears point up from her head; hair, tassels and ribbons hang down (one model's tassels sat high enough
      // to be taken for ears and got her ear twitches). A matching left/right pair if there is one; if only
      // one ear moves (the other has no sway bones), that one.
      const up = b => { const c = chainFrom(b); return c.length && restPos(c[c.length - 1]).y - restPos(b).y > 0.02; };
      const hp = restPos(rawHead), cand = roots.filter(b => b.parent === rawHead && up(b)).map(b => ({ b, p: restPos(b).sub(hp) }));
      let best = null;
      for (const a of cand) for (const c of cand) {
        if (a === c || a.p.x <= 0.02) continue;
        if (Math.abs(a.p.x + c.p.x) < 0.012 && Math.abs(a.p.y - c.p.y) < 0.012 && Math.abs(a.p.z - c.p.z) < 0.02
            && a.p.y > 0.12 && (!best || a.p.y > best.y)) best = { y: a.p.y, pair: [a.b, c.b] };
      }
      if (best) ears = best.pair;
      else {
        const lone = cand.filter(a => Math.abs(a.p.x) > 0.02 && a.p.y > 0.12).sort((a, b) => b.p.y - a.p.y);
        if (lone.length) ears = [lone[0].b];
      }
      if (!ears.length) ears = madeEars();            // no ear bones in the model: Z-Arc makes its own
    }
    parts = { tail: tail ? chainFrom(tail).slice(0, 5) : [], ears: ears.map(b => ({ b, side: Math.sign(restPos(b).x - (rawHead ? restPos(rawHead).x : 0)) || 1 })) };
    firmEars(want);
    */
  }
  // Ears without bones (VRoid's hair bounce can't point a bone up an ear, and the first model's ears had none): her ears
  // are the hair pieces standing up above the top of her head. Each is given a bone of its own at its base,
  // pointing up to its tip, and its vertices are moved onto it (blending into her head over the bottom quarter,
  // so the base never tears). Made once per model, at rest; then her twitches and moods move them like any ears.
  let earsMade = null;
  function madeEars() {
    if (earsMade) return earsMade;
    earsMade = [];
    if (!rawHead) return earsMade;
    try {
      vrm.scene.updateMatrixWorld(true);
      const hp = rawHead.getWorldPosition(new THREE.Vector3()), v = new THREE.Vector3();
      const meshes = [];
      vrm.scene.traverse(o => { if (o.isSkinnedMesh && o.geometry.index && [].concat(o.material).some(m => m && !m.isOutline && /HAIR/i.test(m.name || ""))) meshes.push(o); });
      if (!meshes.length) return earsMade;
      // the top of her head: the highest hair right above the middle of it
      let crown = -Infinity; const world = new Map();
      for (const m of meshes) {
        const P = m.geometry.attributes.position, arr = new Float32Array(P.count * 3);
        for (let i = 0; i < P.count; i++) { m.getVertexPosition(i, v); v.applyMatrix4(m.matrixWorld); arr.set([v.x, v.y, v.z], 3 * i);
          if (Math.abs(v.x - hp.x) < 0.03 && v.y > crown) crown = v.y; }
        world.set(m, arr);
      }
      if (!isFinite(crown)) return earsMade;
      // pieces of hair (connected parts of the mesh) that rise well above her crown, off to one side
      const found = { "-1": [], "1": [] };
      for (const m of meshes) {
        const W3 = world.get(m), I = m.geometry.index, n = W3.length / 3, up = new Int32Array(n).map((_, i) => i);
        const root = i => { while (up[i] !== i) { up[i] = up[up[i]]; i = up[i]; } return i; };
        for (let k = 0; k < I.count; k += 3) { const a = root(I.getX(k)), b = root(I.getX(k + 1)), c = root(I.getX(k + 2)); up[b] = a; up[c] = a; }
        const isl = new Map();
        for (let i = 0; i < n; i++) { const r = root(i); let e = isl.get(r); if (!e) isl.set(r, e = { idx: [], top: -Infinity, sx: 0 });
          e.idx.push(i); e.top = Math.max(e.top, W3[3 * i + 1]); e.sx += W3[3 * i]; }
        for (const e of isl.values()) {
          const cx = e.sx / e.idx.length - hp.x;
          if (e.top > crown + 0.03 && Math.abs(cx) > 0.025 && e.idx.length >= 8) found[Math.sign(cx)].push({ m, idx: e.idx });
        }
      }
      const parentInv = new THREE.Matrix4().copy(rawHead.matrixWorld).invert();
      for (const side of [-1, 1]) {
        const parts_ = found[side]; if (!parts_.length) continue;
        let lo = Infinity, hi = -Infinity;
        for (const { m, idx } of parts_) for (const i of idx) { const y = world.get(m)[3 * i + 1]; lo = Math.min(lo, y); hi = Math.max(hi, y); }
        const H = Math.max(0.01, hi - lo), base = new THREE.Vector3(); let nb = 0;
        for (const { m, idx } of parts_) for (const i of idx) { const W3 = world.get(m); if (W3[3 * i + 1] < lo + 0.2 * H) { base.x += W3[3 * i]; base.y += W3[3 * i + 1]; base.z += W3[3 * i + 2]; nb++; } }
        base.divideScalar(Math.max(1, nb));
        const bone = new THREE.Bone(); bone.name = side > 0 ? "ZArc_Ear_L" : "ZArc_Ear_R";
        bone.position.copy(base).applyMatrix4(parentInv); rawHead.add(bone); bone.updateMatrixWorld(true);
        bone.userData.rest = bone.quaternion.clone();
        // move the ear's vertices onto it (each mesh's skeleton gains the bone)
        const byMesh = new Map(); for (const p of parts_) { if (!byMesh.has(p.m)) byMesh.set(p.m, []); byMesh.get(p.m).push(...p.idx); }
        for (const [m, idx] of byMesh) {
          const sk = m.skeleton; let bi = sk.bones.indexOf(bone);
          if (bi < 0) {
            const inv = new THREE.Matrix4().copy(bone.matrixWorld).invert();
            const nsk = new THREE.Skeleton(sk.bones.concat([bone]), sk.boneInverses.concat([inv]));
            vrm.scene.traverse(o => { if (o.isSkinnedMesh && o.skeleton === sk) o.bind(nsk, o.bindMatrix); });
            bi = nsk.bones.length - 1;
          }
          const hi_ = m.skeleton.bones.indexOf(rawHead), SI = m.geometry.attributes.skinIndex, SW = m.geometry.attributes.skinWeight, W3 = world.get(m);
          for (const i of idx) {
            const t = (W3[3 * i + 1] - lo) / H, w = Math.min(1, Math.max(0, t / 0.25));
            if (hi_ >= 0) { SI.setXYZW(i, bi, hi_, 0, 0); SW.setXYZW(i, w, 1 - w, 0, 0); } else { SI.setXYZW(i, bi, 0, 0, 0); SW.setXYZW(i, 1, 0, 0, 0); }
          }
          SI.needsUpdate = true; SW.needsUpdate = true;
        }
        earsMade.push(bone);
      }
    } catch (e) { console.warn("Z-Arc: making her ear bones:", e); earsMade = []; }
    return earsMade;
  }

  // Her ears are firm: a model's ear bones often carry soft hair-like sway (hers came in at stiffness 0.4),
  // which leaves them hanging in the air like jelly as her head moves. Z-Arc gives them their twitches and
  // moods itself, so their own sway is made stiff, without gravity (display.ear_physics "model" keeps it).
  const earModel = new Map();
  function firmEars(cfg) {
    if (!sbm || !sbm.joints) return;
    const firm = String((cfg && cfg.ear_physics) || "firm") !== "model";
    const mine = new Set(parts.ears.flatMap(e => chainFrom(e.b)));
    for (const j of sbm.joints) {
      if (!mine.has(j.bone) && !earModel.has(j)) continue;
      if (!earModel.has(j)) earModel.set(j, { ...j.settings });
      const m = earModel.get(j);
      if (firm && mine.has(j.bone)) Object.assign(j.settings, { stiffness: Math.max(m.stiffness, 3), dragForce: Math.max(m.dragForce, 0.7), gravityPower: 0 });
      else Object.assign(j.settings, { stiffness: m.stiffness, dragForce: m.dragForce, gravityPower: m.gravityPower });
    }
  }
  findParts(null);

  // Her tail's weight: VRoid often exports tails with no gravity (they just hold their modelled curve) and
  // without anything to bump into. So it gets some gravity (display.tail_gravity, "model" keeps the
  // model's own), and invisible spheres following the back of her skirt (from the skirt's own sway bones;
  // her hips and legs if she wears no skirt), so the extra weight can't pull it through her clothes.
  const tailJoints = () => sbm && sbm.joints ? [...sbm.joints].filter(j => parts.tail.includes(j.bone)) : [];
  let tailGuard = null, modelGravity = new Map();
  function tailWeight(cfg) {
    const joints = tailJoints();
    if (!joints.length) return;
    const g = String((cfg && cfg.tail_gravity) ?? "0.45");
    for (const j of joints) {
      if (!modelGravity.has(j)) modelGravity.set(j, j.settings.gravityPower);
      j.settings.gravityPower = g === "model" ? modelGravity.get(j) : Math.max(0, Math.min(2, +g || 0));
    }
    if (tailGuard) return;                             // (the spheres are made once per model)
    const hips = vrm.humanoid && vrm.humanoid.getRawBoneNode("hips");
    if (!hips) return;
    vrm.scene.updateMatrixWorld(true);
    const hp = hips.getWorldPosition(new THREE.Vector3());
    // Where the back of her skirt really is: its own vertices (the parts that sway with her skirt bones),
    // in strips around her and bands down her, the outermost point of each. Small spheres sit just inside
    // that surface, so the guard follows the cloth and never bulges out past it.
    const bins = new Map(), v = new THREE.Vector3();
    vrm.scene.traverse(o => {
      if (!o.isSkinnedMesh || !o.geometry.attributes.skinIndex || !o.getVertexPosition) return;
      const skirtIdx = new Set(o.skeleton.bones.map((b, i) => (/skirt/i.test(b.name) ? i : -1)).filter(i => i >= 0));
      if (!skirtIdx.size) return;
      const idx = o.geometry.attributes.skinIndex, wt = o.geometry.attributes.skinWeight;
      for (let k = 0; k < idx.count; k++) {
        let w = 0;
        for (let c = 0; c < 4; c++) if (skirtIdx.has(idx.getComponent(k, c))) w += wt.getComponent(k, c);
        if (w < 0.3) continue;
        o.getVertexPosition(k, v); v.applyMatrix4(o.matrixWorld);
        const dx = v.x - hp.x, dz = v.z - hp.z, ang = Math.atan2(dx, -dz), rad = Math.hypot(dx, dz);
        if (Math.abs(ang) > 1.7) continue;           // the back and sides only
        const key = Math.round(ang / 0.22) + ":" + Math.round(v.y / 0.035);
        const cur = bins.get(key);
        if (!cur || rad > cur.rad) bins.set(key, { ang, rad, y: v.y });
      }
    });
    const R = 0.06, MARGIN = 0.022;                    // sphere size; her tail's thickness
    const spheres = bins.size
      ? [...bins.values()].map(({ ang, rad, y }) => ({
          c: new THREE.Vector3(hp.x + Math.sin(ang) * (rad - R), y, hp.z - Math.cos(ang) * (rad - R)), r: R + MARGIN }))
      : [{ c: hp.clone(), r: 0.13 }];
    const colliders = spheres.map(({ c, r }) => {
      const col = new VRMSpringBoneCollider(new VRMSpringBoneColliderShapeSphere({ offset: hips.worldToLocal(c.clone()), radius: r }));
      hips.add(col);
      return col;
    });
    tailGuard = { colliders };
    const legs = new Set();                            // her legs' own colliders, from whatever already uses them
    for (const j of sbm.joints) if (/skirt/i.test(j.bone.name)) for (const cg of j.colliderGroups) legs.add(cg);
    joints.forEach(j => {
      // Only the part of her tail that's outside her skirt to begin with is kept outside it (where it
      // tucks in under her clothes, the guard would only push it about).
      const child = j.child || j.bone.children[0];
      if (!child) return;
      const p = restPos(child);
      if (spheres.some(({ c, r }) => p.distanceTo(c) < r)) return;
      j.colliderGroups = [...j.colliderGroups, tailGuard, ...legs];
      sbm.addJoint(j);                                 // (tells her physics the joint changed)
    });
    makeTailBase(joints);
  }

  // The muscle at the base of her tail. Her tail isn't animated: a pivot slipped in where it joins her
  // hips is turned by a muscle (a damped spring pulling toward where she wants it, plus kicks), and her
  // sway physics carries that down the tail, with its own momentum, lag, overshoot and whip, and her skirt
  // guard working the whole time. The tail itself is loosened a little (less stiff, less drag) so momentum
  // carries; its gravity is above.
  let tailBase = null;
  // Loose (each part follows the one above it in its own time), little drag (it glides on), and shoves
  // that travel down it (each kick and each turn of a happy wag sends a swoosh through her whole tail).
  const TAIL_STIFF = 0.8, TAIL_DRAG = 0.12;
  const SHOVE_SIDE = 2.0, SHOVE_LIFT = 1.3, WAG_SHOVE = 0.8, WAVE_MS = 55;
  const _o = new THREE.Vector3(), _w = new THREE.Vector3(), UPV = new THREE.Vector3(0, 1, 0);
  // A shove through her whole tail: every part gets a push of speed (stronger toward the tip), each a
  // moment after the one above it, so it travels down her tail as a wave and each part glides on its own.
  function shove(side, lift, now) {
    const tb = tailBase;
    tb.chain.forEach((j, i) => tb.pushes.push([now + i * WAVE_MS, j, side * (0.5 + 0.25 * i), lift * (0.6 + 0.15 * i)]));
  }
  function applyShoves(now, dt) {
    const tb = tailBase;
    tb.pushes = tb.pushes.filter(([at, j, sv, lv]) => {
      if (now < at) return true;
      // speed -> this frame's step, in the space her physics keeps the tail in; it carries on as momentum
      const m = j._getMatrixWorldToCenter();
      _o.set(0, 0, 0).applyMatrix4(m);
      _w.copy(tb.sideDir).multiplyScalar(sv * dt).addScaledVector(UPV, lv * dt).applyMatrix4(m).sub(_o);
      j._prevTail.sub(_w);
      return false;
    });
  }
  function makeTailBase(joints) {
    if (tailBase || !parts.tail.length) return;
    const root = parts.tail[0], parent = root.parent;
    if (!parent || !joints.some(j => j.bone === root)) return;
    const pivot = new THREE.Object3D();
    pivot.name = "ZArc_TailBase";
    pivot.position.copy(root.position);
    parent.add(pivot);
    pivot.add(root);
    root.position.set(0, 0, 0);
    root.updateMatrix();
    pivot.updateWorldMatrix(true, true);
    for (const j of joints) {
      j.settings.stiffness *= TAIL_STIFF;             // how firmly her tail holds its shape (passes the push on)
      j.settings.dragForce *= TAIL_DRAG;               // less drag: momentum carries
      // a little thicker toward the tip, as far as bumping into her skirt goes: the end moves fastest, so it
      // keeps a bit more room
      const at = parts.tail.indexOf(j.bone);
      j.settings.hitRadius = Math.max(j.settings.hitRadius || 0, 0.012 + 0.006 * at);
      j.setInitState();                                // (the joints learn their rest pose under the pivot)
      sbm.addJoint(j);
    }
    // Its two directions, from how her tail actually hangs (base to tip): side to side, and out and up.
    const tipBone = joints[joints.length - 1].child || parts.tail[parts.tail.length - 1];
    const d = restPos(tipBone).sub(restPos(root));
    const inv = parent.getWorldQuaternion(new THREE.Quaternion()).invert();
    d.applyQuaternion(inv).normalize();
    const out = new THREE.Vector3(1, 0, 0).applyQuaternion(inv).normalize();   // her left-right, in the hips' frame
    const sideAxis = d.clone().cross(out).normalize();
    const pq = parent.getWorldQuaternion(new THREE.Quaternion());
    const sideDir = sideAxis.clone().applyQuaternion(pq).cross(d.clone().applyQuaternion(pq)).normalize();  // where a + swing sends it
    const chain = joints.slice().sort((a, b) => parts.tail.indexOf(a.bone) - parts.tail.indexOf(b.bone));
    tailBase = { pivot, sideAxis, liftAxis: out, sideDir, chain, swing: 0, swingV: 0, lift: 0, liftV: 0, pushes: [], lastDir: 0 };
  }
  tailWeight(null);
  const _q = new THREE.Quaternion(), _pq = new THREE.Quaternion(), _ax = new THREE.Vector3();
  const UP = new THREE.Vector3(0, 1, 0), FWD = new THREE.Vector3(0, 0, 1), SIDE = new THREE.Vector3(1, 0, 0);
  function turn(bone, worldAxis, angle) {             // turns a bone about a world axis, on top of its pose
    if (!bone || !bone.parent || !angle) return;
    bone.parent.getWorldQuaternion(_pq);
    _ax.copy(worldAxis).applyQuaternion(_pq.invert()).normalize();
    bone.quaternion.premultiply(_q.setFromAxisAngle(_ax, angle));
    bone.updateMatrix();                                // (swaying bones don't rebuild this by themselves)
    bone.updateMatrixWorld(true);
  }
  const TAIL_PULL = 140, TAIL_DAMP = 8;              // the tail muscle: how strongly it pulls, how damped
  const KICK_SWING = 8.5, KICK_LIFT = 3.6, LIFT_SWAY = 0.6;   // its kicks, and how much each sway rises
  const _q2 = new THREE.Quaternion();
  const ear = { joy: 0, sad: 0, angry: 0, listen: 0, tailPh: 0, twitchAt: performance.now() + 3000, twitch: null,
                swishAt: performance.now() + 2500 };
  let blinkAt = performance.now() + 2500, blink = 0;
  let glanceAt = performance.now() + 4000;
  const glance = new THREE.Vector3();
  const clock = new THREE.Clock();    // (three.js suggests Timer now; Clock still works)
  // She turns toward you from whatever pose she's in (her idle, a loop, a dance): the turn her face
  // needs is worked out from where her face points right now, and she goes part of the way (about half
  // to the side, under half up or down, a gentle turn), mostly in her neck and head with a touch of her
  // back. Her eyes do the rest, kept within a comfortable range of where her head points.
  const FACE = FLIP;                                    // which way her face points along her head's z
  const _hp = new THREE.Vector3(), _hq = new THREE.Quaternion(), _f = new THREE.Vector3(), _to = new THREE.Vector3();
  const _aimAx = new THREE.Vector3(), _r = new THREE.Quaternion(), _r2 = new THREE.Quaternion(), _pw = new THREE.Quaternion();
  const _leanAx = new THREE.Vector3(), _r3 = new THREE.Quaternion();
  const turn_ = { yaw: 0, pitch: 0 };
  const EYE_YAW = 0.62, EYE_PITCH = 0.36, EYE_UP = 0.44;  // how far her eyes go from where her head points
  let headFollow = 1;          // Closet -> Head follows you: 0 = only her eyes follow (her head stays as posed)
  function aim(dt, will, chain) {
    will *= headFollow;
    const head = chain[chain.length - 1][0];
    if (!head) return;
    head.updateWorldMatrix(true, false);
    head.getWorldPosition(_hp); head.getWorldQuaternion(_hq);
    _f.set(0, 0, FACE).applyQuaternion(_hq);
    _to.copy(camera.position).sub(_hp).normalize();
    let yaw = Math.atan2(_to.x, _to.z) - Math.atan2(_f.x, _f.z);
    yaw = Math.atan2(Math.sin(yaw), Math.cos(yaw));
    const pitch = Math.asin(Math.max(-1, Math.min(1, _to.y))) - Math.asin(Math.max(-1, Math.min(1, _f.y)));
    const k = Math.min(1, dt * 3.5);
    turn_.yaw += (Math.max(-0.9, Math.min(0.9, yaw)) * 0.68 * will - turn_.yaw) * k;
    turn_.pitch += (Math.max(-0.5, Math.min(0.5, pitch)) * 0.45 * will - turn_.pitch) * k;
    _aimAx.set(_to.x, 0, _to.z);
    if (_aimAx.lengthSq() < 1e-6) _aimAx.set(0, 0, 1);
    _aimAx.normalize().cross(UP).normalize();               // her "right" toward you: the axis she nods about
    _leanAx.set(_to.x, 0, _to.z);                              // toward you, flat: the axis she leans about
    if (_leanAx.lengthSq() < 1e-6) _leanAx.set(0, 0, 1);
    _leanAx.normalize();
    for (const [b, share, lean = 0] of chain) {
      if (!b || !b.parent) continue;
      _r.setFromAxisAngle(UP, turn_.yaw * share).multiply(_r2.setFromAxisAngle(_aimAx, turn_.pitch * share))
        .multiply(_r3.setFromAxisAngle(_leanAx, -turn_.yaw * lean));   // a slight lean into the turn
      b.parent.getWorldQuaternion(_pw);
      b.quaternion.premultiply(_pw.clone().invert().multiply(_r).multiply(_pw));
    }
    // Her eyes: at you (plus a glance), but never further than they comfortably go from her head.
    head.updateWorldMatrix(true, false);
    head.getWorldPosition(_hp); head.getWorldQuaternion(_hq);
    _to.copy(camera.position).addScaledVector(glance, 1 / eyeReach).sub(_hp);   // (glances stay small with more reach)
    const dist = _to.length();
    _to.applyQuaternion(_hq.clone().invert());
    const ly = Math.max(-EYE_YAW, Math.min(EYE_YAW, Math.atan2(_to.x, _to.z * FACE)));
    const lp = Math.max(-EYE_PITCH, Math.min(EYE_UP, Math.atan2(_to.y, Math.hypot(_to.x, _to.z))));
    _to.set(Math.sin(ly) * Math.cos(lp), Math.sin(lp), FACE * Math.cos(ly) * Math.cos(lp)).multiplyScalar(dist).applyQuaternion(_hq).add(_hp);
    lookTarget.position.lerp(_to, Math.min(1, dt * 3.2));        // (was 6: her eyes darted on quick camera swings)
  }

  let raf = 0, last = 0;
  const _procQ = new THREE.Quaternion(), _procE = new THREE.Euler();

  function tick(now) {
    raf = requestAnimationFrame(tick);
    if (document.hidden || now - last < 1000 / 30) return;     // 30 frames a second is plenty
    last = now;
    const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
    const resting = state === "resting", listening = state === "listening";

    // Breathing and a slow sway; a little nod while she speaks.
    // (These go on top of whatever pose a motion or idle loop gives her, after it's applied below.)
    const spine = bone("spine"), chest = bone("chest") || bone("upperChest"), neck = bone("neck"), head = bone("head");
    const proc = [];
    proc.push([spine, 0.02 * Math.sin(t * 1.5), 0.015 * Math.sin(t * 0.37), 0.012 * Math.sin(t * 0.5)]);
    proc.push([chest, 0.018 * Math.sin(t * 1.5 + 0.6), 0, 0]);
    pose_.lean += ((listening ? 0.06 : resting ? 0.22 : 0) - pose_.lean) * Math.min(1, dt * 4);

    // Her head moves with a smooth "she's talking" envelope (eases in over about half a second), not with
    // each syllable, so starting to speak never jolts her.
    talking += ((mouth > 0.06 ? 1 : 0) - talking) * Math.min(1, dt * (mouth > 0.06 ? 2.2 : 1.2));
    const nod = 0.03 * talking * Math.sin(t * 4.2) + 0.008 * talking * Math.sin(t * 7.3);
    // During a motion (not her idle loop) her own little head moves give way to the motion's.
    const moving = motion ? motion.action.getEffectiveWeight() : 0, follow = 1 - 0.7 * moving;
    proc.push([neck, (pose_.lean * 0.5 + 0.015 * talking) * follow, 0, 0]);
    proc.push([head, (pose_.lean * 0.5 + nod) * follow, 0, (0.035 * Math.sin(t * 0.43) + (listening ? 0.06 : 0)) * follow]);
    for (const [b] of proc) if (b) b.quaternion.identity();

    // Eyes: at you, with a small glance away now and then (aimed after her pose is set, below).
    if (now > glanceAt) {
      glance.set((Math.random() - 0.5) * 0.5, (Math.random() - 0.4) * 0.25, 0);
      glanceAt = now + 2500 + Math.random() * 4000;
      setTimeout(() => glance.set(0, 0, 0), 600 + Math.random() * 900);
    }

    // Mouth with her voice: opens fast, closes a little slower. ("Try talking" in the face lab fakes a voice.)
    const lv = talkTest ? 0.018 + 0.05 * Math.abs(Math.sin(t * 8.3) * Math.sin(t * 3.1)) : level;
    const want = Math.max(0, Math.min(1, (lv - 0.004) * 14));
    mouth += (want - mouth) * Math.min(1, dt * (want > mouth ? 16 : 9));

    // Feelings fade back to neutral after a while. The face lab's face shows as it is, while it's open.
    const atRest = now - feltAt > HOLD_MS;
    if (atRest) { target = { ...rest.t }; shapeTarget = { ...rest.st }; }   // back to her resting face
    const k = Math.min(1, dt * (held ? 12 : 3));
    for (const f of FEELINGS) feeling[f] += ((held ? 0 : target[f]) - feeling[f]) * k;
    const st = held || shapeTarget;
    for (const n of new Set([...Object.keys(shapeNow), ...Object.keys(st)])) {
      shapeNow[n] = (shapeNow[n] || 0) + ((st[n] || 0) - (shapeNow[n] || 0)) * k;
      if (!st[n] && shapeNow[n] < 0.002) delete shapeNow[n];
    }
    let shapeMouth = 0, shapeEyes = 0;
    for (const [n, v] of Object.entries(shapeNow)) {
      if (isMouth(n)) shapeMouth = Math.max(shapeMouth, v);
      if (isEyes(n)) shapeEyes = Math.max(shapeEyes, v);
    }

    // Blinking (eyes stay shut while she rests).
    if (!resting && now > blinkAt) { blink = 1; blinkAt = now + 2200 + Math.random() * 4200; }
    blink = resting ? 1 : Math.max(0, blink - dt * 7);

    if (em) {
      // A feeling's face (VRoid's "Joy", "Fun"...) already shapes her mouth, often open, and the talking
      // mouth adds on top of it. So while a feeling shows, her talking mouth opens less, and the feeling
      // itself eases a little while she's actually speaking: smiling and talking, never both at full.
      // (her resting face isn't a feeling: her mouth moves freely over it, and it eases while she speaks)
      const felt = Math.min(1, FEELINGS.reduce((n, f) => n + (has(f) ? feeling[f] * (atRest && !held ? 0 : 1) : 0), 0) + (atRest && !held ? 0 : shapeMouth));
      const talk = mouth * (1 - 0.6 * felt);
      for (const f of FEELINGS) if (has(f)) em.setValue(f, feeling[f] * (1 - 0.35 * mouth));
      const smiling = Math.max(feeling.happy + feeling.relaxed, shapeEyes);
      if (has("blink")) em.setValue("blink", Math.min(1, resting ? 1 : (blink > 0.5 ? 1 : blink * 2) * (1 - 0.6 * smiling)));
      if (has("aa")) em.setValue("aa", talk * 0.85);
      if (has("oh")) em.setValue("oh", talk * 0.35 * (0.5 + 0.5 * Math.sin(t * 9)));
    }
    controls.update();
    // Single shapes go on top of what her expressions set: last frame's are taken off first (her
    // expressions reset only their own shapes each frame), then this frame's are added after.
    for (const [m, i, a] of added) m.morphTargetInfluences[i] -= a;
    added = [];
    // A motion, if one's playing, on top of her idle pose (before her physics, so her tail follows it).
    mixer.update(dt);
    if (motion && motion.ending && performance.now() > motion.endAt) { motion.action.stop(); motion = null; }
    for (const [b, x, y, z] of proc) if (b) b.quaternion.multiply(_procQ.setFromEuler(_procE.set(FLIP * x, y, FLIP * z)));
    // [bone, share of the turn, lean]: more of it in her body than before (spine and chest), so she turns
    // toward you with her shoulders too, leaning slightly into it; her eyes finish the turn (aim, below).
    aim(dt, resting ? 0 : 1 - 0.7 * moving, [[spine, 0.14, 0.06], [chest, 0.18, 0.05], [neck, 0.3], [head, 0.38]]);
    if (tailBase) {
      // Where she wants her tail: a slow sway when calm, a quick wag the happier she is; tucked down when
      // she's sad, carried a little higher when she's happy; barely moving while she rests.
      const tb = tailBase, calm = resting ? 0.25 : 1 - 0.7 * ear.sad;
      const amp = (0.12 + 0.38 * ear.joy) * calm, hz = 0.45 + 2.2 * ear.joy;
      ear.tailPh += dt * Math.PI * 2 * hz;
      const wantSwing = amp * Math.sin(ear.tailPh);
      // (and a rise and fall with each sway: up as it swings out to either side, down through the middle)
      const wantLift = 0.18 * ear.joy - 0.15 * ear.sad - (resting ? 0.08 : 0) + LIFT_SWAY * amp * Math.abs(Math.sin(ear.tailPh));
      // Every 6-7 seconds, a kick to one side and a little up: momentum does the rest.
      if (now > ear.swishAt) {
        const side = Math.random() < 0.5 ? -1 : 1, k = (resting ? 0.45 : 1) * (1 - 0.6 * ear.joy);
        tb.swingV += side * KICK_SWING * k; tb.liftV += KICK_LIFT * k;
        if (SHOVE_SIDE || SHOVE_LIFT) shove(side * SHOVE_SIDE * k, SHOVE_LIFT * k, now);
        ear.swishAt = now + 6000 + Math.random() * 1000;
      }
      // The muscle: pulls toward where she wants it, damped (a little springy, so it overshoots).
      tb.swingV += (TAIL_PULL * (wantSwing - tb.swing) - TAIL_DAMP * tb.swingV) * dt;
      tb.liftV += (TAIL_PULL * 0.7 * (wantLift - tb.lift) - TAIL_DAMP * tb.liftV) * dt;
      tb.swing = Math.max(-1, Math.min(1, tb.swing + tb.swingV * dt));
      tb.lift = Math.max(-0.3, Math.min(0.8, tb.lift + tb.liftV * dt));
      tb.pivot.quaternion.setFromAxisAngle(tb.liftAxis, tb.lift).premultiply(_q2.setFromAxisAngle(tb.sideAxis, tb.swing));
      tb.pivot.updateWorldMatrix(false, false);
      // The happy wag shoves too, each time it turns: a swoosh each way.
      const dir = Math.sign(Math.cos(ear.tailPh));
      if (WAG_SHOVE && ear.joy > 0.25 && dir && dir !== tb.lastDir) shove(dir * WAG_SHOVE * ear.joy, 0.3 * WAG_SHOVE * ear.joy, now);
      tb.lastDir = dir;
      applyShoves(now, dt);
    }
    if (testPose) testPose(vrm, now);
    vrm.update(dt);
    if (hairGuard) hairGuard.solve();            // her hair kept clear of her arms and body
    // Ears and tail go on after her sway physics, every frame (the physics resets them first, so nothing builds up).
    if (parts.tail.length || parts.ears.length) {
      const k2 = Math.min(1, dt * 2.2);
      ear.joy += (Math.min(1, feeling.happy + 0.6 * feeling.relaxed + 0.4 * feeling.surprised) - ear.joy) * k2;
      ear.sad += (feeling.sad - ear.sad) * k2;
      ear.angry += (feeling.angry - ear.angry) * k2;
      ear.listen += ((listening ? 1 : 0) - ear.listen) * k2;
      // Tail: moved by the muscle at its base, before her physics runs (below).
      // Ears: a twitch now and then (more often when happy), and how they sit with her feelings.
      if (!resting && now > ear.twitchAt && parts.ears.length) {
        ear.twitch = { i: Math.floor(Math.random() * parts.ears.length), at: now, both: Math.random() < 0.3 };
        ear.twitchAt = now + (2500 + Math.random() * 6000) * (1 - 0.5 * ear.joy);
      }
      parts.ears.forEach((e, i) => {
        if (e.b.userData.rest) { e.b.quaternion.copy(e.b.userData.rest); e.b.updateMatrixWorld(true); }   // (Z-Arc's own ear bones: no physics resets them)
        let tilt = 0.6 * ear.sad - 0.12 * ear.joy, back = 0.5 * ear.angry + 0.25 * ear.sad - 0.15 * ear.listen - 0.08 * ear.joy;
        if (ear.twitch && (ear.twitch.both || ear.twitch.i === i)) {
          const u = (now - ear.twitch.at) / 260;
          if (u < 1) { const f = Math.sin(Math.PI * u); tilt += 0.32 * f; back += 0.14 * f; }
        }
        turn(e.b, FWD, -e.side * tilt);              // outward (droop) or inward (perk)
        turn(e.b, SIDE, back);                       // back (pinned) or forward (listening)
      });
    }
    for (const [n, v0] of Object.entries(shapeNow)) {
      const v = isMouth(n) ? v0 * (1 - (atRest && !held ? 0.7 : 0.35) * mouth) : v0;
      for (const [m, i] of shapeAt[n] || []) {
        const cur = m.morphTargetInfluences[i], nv = Math.min(1, cur + v);
        m.morphTargetInfluences[i] = nv; added.push([m, i, nv - cur]);
      }
    }
    aimRim();
    renderer.render(scene, camera);
  }
  raf = requestAnimationFrame(tick);

  return {
    feel,
    home,
    shapes: () => Object.keys(shapeAt),
    setFaces(f) { faces = { ...BUILTIN_FACES, ...(f || {}) }; rest = parseFace(restSpec); },
    setResting,                                    // (her resting face: a spec like feel's, "" = neutral; null = the soft smile)
    setLight,                                      // (preset, level %, [r, g, b] of her background for "space")
    setLens,                                       // (field of view in degrees, 1-40; 26 = the original lens)
    setBrows,                                      // (centimetres her eyebrows win over her bangs; 0 = off)
    setOutlines,                                   // (outline thickness x the model's own, and her hair's; 0 = none)
    setHeadFollow,                                 // (true: her head turns to you too; false: only her eyes)
    setEyeReach,                                   // (1 = the model's own; 3 = full eye turn by 30 degrees off)
    setShadows,                                    // (on, strength %, softness 1-12)
    setLightFrom,                                  // (degrees to her side, degrees above; null = the preset's own)
    setContour,                                    // (strength %, width 0-10)
    setRim,                                        // (on, strength %, colour, width 1-10)
    setHairGuard,                                  // (on: her long hair kept clear of her arms and body)
    hairCaps: () => hairGuard ? hairGuard.caps() : null,   // (for tests)
    _pose(fn) { testPose = fn || null; },                    // (for tests)
    setShading,                                    // (toon shading %: 100 as made, 0 all lit)
    setEyesThrough,                                // (on, % how strongly her eyes show through her hair)
    setNose,                                       // ("original" | "none" | "dot" | "side" | "uma", strength %, size %, up/down -10..10)
    noseTip: () => noseKit ? noseKit.tip() : null,   // (for tests)
    _view: () => ({ camera, controls, head: bone("head"), scene: vrm.scene, renderer }),   // (for tests)
    _vrm: () => vrm,                                                                       // (for tests)
    setDetail(x) { detail = Math.max(1, Math.min(2, +x || 1.5)); frame(); },   // (past 2x the browser's scaling skips detail)
    setParts(cfg) { findParts(cfg); tailWeight(cfg); },             // { ears: "auto" | "off" | "J_a,J_b", tail: "auto" | "off" | "J_name" }
    parts: () => ({ ears: parts.ears.map(e => e.b.name), tail: parts.tail.map(b => b.name) }),
    hold(map) { held = map ? { ...map } : null; },
    talk(on) { talkTest = !!on; },
    now: () => ({ ...shapeNow }),                // the single shapes showing right now (for checking)
    play, stopMotion, thumbnail, dropThumbs,       // motions: play(url, { loop, vmd }) -> its length in seconds
    setIdle,                                       // (url | null, { vmd, loop: seconds smoothed, tidy }) her idle loop -> what tidying did
    idling: () => idle ? idle.key : "",
    playing: () => !!(motion && !motion.ending),
    stop() {                                    // (switching outfits: everything of this model is let go)
      cancelAnimationFrame(raf); ro.disconnect(); es.close(); controls.dispose(); mixer.stopAllAction(); dropThumbs();
      canvas.removeEventListener("dblclick", home);
      scene.remove(vrm.scene); VRMUtils.deepDispose(vrm.scene);
      renderer.dispose(); renderer.forceContextLoss();
    },
  };
}
