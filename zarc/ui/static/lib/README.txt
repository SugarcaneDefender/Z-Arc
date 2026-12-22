Libraries for her body, shipped here so nothing loads from the internet:
  three.module.js + three.core.js   three.js r187 (MIT, LICENSE-three.txt)
  addons/                           three.js examples: GLTFLoader, BufferGeometryUtils, SkeletonUtils, OrbitControls (MIT)
  three-vrm.module.min.js           @pixiv/three-vrm 3.6.0 (MIT, LICENSE-three-vrm.txt)
  three-vrm-animation.module.min.js @pixiv/three-vrm-animation 3.6.0 (MIT, same authors: LICENSE-three-vrm.txt)

Their `import ... from 'three'` lines are rewritten to relative paths (./three.module.js), so they
load without an import map.

vmd.js (one level up, ours): reads MikuMikuDance .vmd motions onto her VRM bones. Written for Z-Arc; the Bezier
easing and the left-to-right-handed flip follow three.js's old MMDLoader (MIT).
tidy.js (one level up, ours): fits an idle loop to her body (standing up, arms kept out of her torso).
