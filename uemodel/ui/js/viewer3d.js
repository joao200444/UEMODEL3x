(function () {
  const h = UM.h;
  const PALETTE = ["#8b5cf6", "#34d399", "#f59e0b", "#38bdf8", "#f472b6", "#a3e635", "#fb7185", "#22d3ee", "#facc15", "#c084fc"];
  const PRESETS = {
    persp: { yaw: -0.75, pitch: 0.42, label: "3D" },
    front: { yaw: 0, pitch: 0, label: "Frente" },
    back: { yaw: Math.PI, pitch: 0, label: "Trás" },
    left: { yaw: Math.PI / 2, pitch: 0, label: "Esq." },
    right: { yaw: -Math.PI / 2, pitch: 0, label: "Dir." },
    top: { yaw: -Math.PI / 2, pitch: Math.PI / 2 - 0.001, label: "Topo" },
    bottom: { yaw: -Math.PI / 2, pitch: -Math.PI / 2 + 0.001, label: "Base" },
  };
  const MODES = [["lit", "Sombreado"], ["normals", "Normais"], ["uv", "UV"], ["sections", "Seções"], ["unlit", "Plano"]];
  const MODE_ID = { lit: 0, normals: 1, uv: 2, sections: 3, unlit: 4 };
  const MAX_PITCH = Math.PI / 2 - 0.001;
  const KEY_STEP = 0.012;

  const SOLID_VS = `
    attribute vec3 aPos; attribute vec3 aNrm; attribute vec2 aUv;
    uniform mat4 uMvp; uniform mat4 uModel;
    varying vec3 vNrm; varying vec2 vUv; varying vec3 vWorld;
    void main() {
      vec4 world = uModel * vec4(aPos, 1.0);
      vWorld = world.xyz;
      vNrm = mat3(uModel) * aNrm;
      vUv = aUv;
      gl_Position = uMvp * vec4(aPos, 1.0);
    }`;
  const SOLID_FS = `
    #extension GL_OES_standard_derivatives : enable
    #ifdef GL_FRAGMENT_PRECISION_HIGH
    precision highp float;
    #else
    precision mediump float;
    #endif
    varying vec3 vNrm; varying vec2 vUv; varying vec3 vWorld;
    uniform sampler2D uDiffuse; uniform sampler2D uNormalMap; uniform sampler2D uSpec;
    uniform float uHasDiffuse; uniform float uHasNormal; uniform float uHasSpec;
    uniform int uMode; uniform vec3 uColor; uniform vec3 uEye; uniform vec3 uKey; uniform vec3 uFill; uniform vec3 uRim;
    uniform float uIntensity; uniform float uRoughness;
    const float PI = 3.14159265359;
    float distributionGGX(vec3 n, vec3 h, float roughness) {
      float a = roughness * roughness;
      float nh = max(dot(n, h), 0.0);
      vec3 nxh = cross(n, h);
      float k = a / (dot(nxh, nxh) + nh * a * nh * a);
      return k * k / PI;
    }
    float geometrySchlick(float nv, float roughness) {
      float r = roughness + 1.0;
      float k = (r * r) / 8.0;
      return nv / (nv * (1.0 - k) + k);
    }
    vec3 fresnel(float c, vec3 f0) { return f0 + (1.0 - f0) * pow(1.0 - c, 5.0); }
    vec3 shadeLight(vec3 albedo, vec3 n, vec3 v, vec3 l, vec3 radiance, float roughness) {
      vec3 h = normalize(v + l);
      float nl = max(dot(n, l), 0.0);
      float nv = max(dot(n, v), 0.001);
      vec3 f = fresnel(max(dot(h, v), 0.0), vec3(0.04));
      float d = distributionGGX(n, h, roughness);
      float g = geometrySchlick(nv, roughness) * geometrySchlick(nl, roughness);
      vec3 spec = (d * g * f) / (4.0 * nv * nl + 0.001);
      vec3 diff = (vec3(1.0) - f) * albedo / PI;
      return (diff + spec) * radiance * nl;
    }
    mat3 cotangentFrame(vec3 n, vec3 p, vec2 uv) {
      vec3 dp1 = dFdx(p); vec3 dp2 = dFdy(p);
      vec2 duv1 = dFdx(uv); vec2 duv2 = dFdy(uv);
      vec3 dp2perp = cross(dp2, n); vec3 dp1perp = cross(n, dp1);
      vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
      vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
      float invmax = inversesqrt(max(dot(t, t), dot(b, b)) + 1e-12);
      return mat3(t * invmax, b * invmax, n);
    }
    void main() {
      vec3 n = normalize(vNrm);
      if (!gl_FrontFacing) n = -n;
      if (uMode == 1) { gl_FragColor = vec4(n * 0.5 + 0.5, 1.0); return; }
      if (uMode == 2) {
        vec2 g = floor(vUv * 8.0);
        float c = mod(g.x + g.y, 2.0);
        vec3 base = mix(vec3(0.18), vec3(0.82), c);
        base = mix(base, vec3(fract(vUv.x), fract(vUv.y), 0.35), 0.28);
        gl_FragColor = vec4(base, 1.0);
        return;
      }
      vec3 base = uColor;
      if (uHasDiffuse > 0.5) base = texture2D(uDiffuse, vUv).rgb * uColor;
      if (uMode == 4) { gl_FragColor = vec4(base, 1.0); return; }
      if (uHasNormal > 0.5) {
        vec3 tn = texture2D(uNormalMap, vUv).xyz * 2.0 - 1.0;
        tn.y = -tn.y;
        n = normalize(cotangentFrame(n, vWorld, vUv) * tn);
      }
      vec3 albedo = pow(base, vec3(2.2));
      float roughness = uRoughness;
      vec3 v = normalize(uEye - vWorld);
      float sky = n.z * 0.5 + 0.5;
      vec3 ambient = albedo * mix(vec3(0.10, 0.10, 0.13), vec3(0.34, 0.37, 0.46), sky) * uIntensity;
      vec3 color = ambient;
      color += shadeLight(albedo, n, v, normalize(uKey), vec3(2.9, 2.6, 2.3) * uIntensity, roughness);
      color += shadeLight(albedo, n, v, normalize(uFill), vec3(0.9, 1.0, 1.3) * uIntensity, roughness);
      float rim = smoothstep(0.15, 0.95, 1.0 - max(dot(n, v), 0.0)) * max(dot(n, normalize(uRim)), 0.0);
      color += rim * vec3(0.14, 0.27, 0.49) * uIntensity;
      vec3 mapped = color / (vec3(1.0) + 0.28 * color);
      gl_FragColor = vec4(pow(clamp(mapped, 0.0, 1.0), vec3(1.0 / 2.2)), 1.0);
    }`;
  const LINE_VS = `
    attribute vec3 aPos; uniform mat4 uMvp; uniform float uPoint;
    void main() { gl_Position = uMvp * vec4(aPos, 1.0); gl_PointSize = uPoint; }`;
  const LINE_FS = `
    precision mediump float; uniform vec4 uColor;
    void main() { gl_FragColor = uColor; }`;
  const GRID_VS = `
    attribute vec3 aPos; uniform mat4 uMvp; varying vec3 vW;
    void main() { vW = aPos; gl_Position = uMvp * vec4(aPos, 1.0); }`;
  const GRID_FS = `
    #extension GL_OES_standard_derivatives : enable
    precision highp float;
    varying vec3 vW; uniform float uStep; uniform vec3 uCam; uniform float uFade;
    float lineCover(float coord, float step) {
      float scaled = coord / step;
      float width = max(fwidth(scaled), 1e-5);
      float g = abs(fract(scaled - 0.5) - 0.5) / width;
      return 1.0 - min(g, 1.0);
    }
    void main() {
      float minor = max(lineCover(vW.x, uStep), lineCover(vW.y, uStep));
      float major = max(lineCover(vW.x, uStep * 10.0), lineCover(vW.y, uStep * 10.0));
      float fade = 1.0 - smoothstep(0.25, 1.0, length(vW.xy - uCam.xy) / uFade);
      vec3 color = vec3(0.62, 0.64, 0.74);
      float alpha = max(minor * 0.16, major * 0.34);
      float ax = 1.0 - min(abs(vW.y) / max(fwidth(vW.y), 1e-5), 1.0);
      float ay = 1.0 - min(abs(vW.x) / max(fwidth(vW.x), 1e-5), 1.0);
      color = mix(color, vec3(1.0, 0.35, 0.4), ax);
      color = mix(color, vec3(0.43, 0.91, 0.66), ay);
      alpha = max(alpha, max(ax, ay) * 0.8);
      alpha *= fade;
      if (alpha < 0.004) discard;
      gl_FragColor = vec4(color, alpha);
    }`;
  const SHADOW_VS = `
    attribute vec3 aPos; uniform mat4 uViewProj; uniform mat4 uModel; uniform vec3 uSun; uniform float uPlane;
    void main() {
      vec3 world = (uModel * vec4(aPos, 1.0)).xyz;
      float t = max(world.z - uPlane, 0.0) / uSun.z;
      vec3 ground = world - uSun * t;
      gl_Position = uViewProj * vec4(ground.xy, uPlane + 0.02, 1.0);
    }`;
  const SHADOW_FS = `
    precision mediump float; uniform vec4 uColor;
    void main() { gl_FragColor = uColor; }`;
  const SKY_VS = `
    attribute vec2 aPos; varying vec2 vNdc;
    void main() { vNdc = aPos; gl_Position = vec4(aPos, 0.9999, 1.0); }`;
  const SKY_FS = `
    precision highp float;
    varying vec2 vNdc; uniform mat4 uInv; uniform vec3 uSunDir; uniform float uBrightness;
    vec3 unproject(float z) { vec4 p = uInv * vec4(vNdc, z, 1.0); return p.xyz / p.w; }
    void main() {
      vec3 dir = normalize(unproject(1.0) - unproject(-1.0));
      float h = dir.z;
      vec3 zenith = vec3(0.10, 0.22, 0.50);
      vec3 mid = vec3(0.34, 0.52, 0.80);
      vec3 horizon = vec3(0.80, 0.86, 0.94);
      vec3 ground = vec3(0.20, 0.22, 0.27);
      vec3 sky = mix(horizon, mid, smoothstep(0.0, 0.25, h));
      sky = mix(sky, zenith, smoothstep(0.2, 0.9, h));
      vec3 color = h >= 0.0 ? sky : mix(horizon * 0.55, ground, smoothstep(0.0, 0.5, -h));
      float sun = max(dot(dir, normalize(uSunDir)), 0.0);
      color += vec3(1.0, 0.92, 0.75) * (pow(sun, 900.0) * 2.0 + pow(sun, 24.0) * 0.28);
      float haze = exp(-abs(h) * 9.0);
      color = mix(color, horizon, haze * 0.35);
      gl_FragColor = vec4(color * uBrightness, 1.0);
    }`;
  const BG_VS = `
    attribute vec2 aPos; varying float vY;
    void main() { vY = aPos.y * 0.5 + 0.5; gl_Position = vec4(aPos, 0.999, 1.0); }`;
  const BG_FS = `
    precision mediump float; varying float vY; uniform vec3 uTop; uniform vec3 uBottom;
    void main() { gl_FragColor = vec4(mix(uBottom, uTop, vY), 1.0); }`;

  function decode(text, Type) {
    const binary = atob(text);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return new Type(bytes.buffer);
  }

  const M = {
    identity() { return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]); },
    multiply(a, b) {
      const out = new Float32Array(16);
      for (let col = 0; col < 4; col += 1) {
        for (let row = 0; row < 4; row += 1) {
          let sum = 0;
          for (let k = 0; k < 4; k += 1) sum += a[k * 4 + row] * b[col * 4 + k];
          out[col * 4 + row] = sum;
        }
      }
      return out;
    },
    perspective(fov, aspect, near, far) {
      const f = 1 / Math.tan(fov / 2);
      const out = new Float32Array(16);
      out[0] = f / aspect; out[5] = f; out[10] = (far + near) / (near - far); out[11] = -1; out[14] = (2 * far * near) / (near - far);
      return out;
    },
    ortho(halfH, aspect, near, far) {
      const out = new Float32Array(16);
      out[0] = 1 / (halfH * aspect); out[5] = 1 / halfH; out[10] = -2 / (far - near); out[14] = -(far + near) / (far - near); out[15] = 1;
      return out;
    },
    invert(m) {
      const inv = new Float32Array(16);
      const a = m;
      inv[0] = a[5] * a[10] * a[15] - a[5] * a[11] * a[14] - a[9] * a[6] * a[15] + a[9] * a[7] * a[14] + a[13] * a[6] * a[11] - a[13] * a[7] * a[10];
      inv[4] = -a[4] * a[10] * a[15] + a[4] * a[11] * a[14] + a[8] * a[6] * a[15] - a[8] * a[7] * a[14] - a[12] * a[6] * a[11] + a[12] * a[7] * a[10];
      inv[8] = a[4] * a[9] * a[15] - a[4] * a[11] * a[13] - a[8] * a[5] * a[15] + a[8] * a[7] * a[13] + a[12] * a[5] * a[11] - a[12] * a[7] * a[9];
      inv[12] = -a[4] * a[9] * a[14] + a[4] * a[10] * a[13] + a[8] * a[5] * a[14] - a[8] * a[6] * a[13] - a[12] * a[5] * a[10] + a[12] * a[6] * a[9];
      inv[1] = -a[1] * a[10] * a[15] + a[1] * a[11] * a[14] + a[9] * a[2] * a[15] - a[9] * a[3] * a[14] - a[13] * a[2] * a[11] + a[13] * a[3] * a[10];
      inv[5] = a[0] * a[10] * a[15] - a[0] * a[11] * a[14] - a[8] * a[2] * a[15] + a[8] * a[3] * a[14] + a[12] * a[2] * a[11] - a[12] * a[3] * a[10];
      inv[9] = -a[0] * a[9] * a[15] + a[0] * a[11] * a[13] + a[8] * a[1] * a[15] - a[8] * a[3] * a[13] - a[12] * a[1] * a[11] + a[12] * a[3] * a[9];
      inv[13] = a[0] * a[9] * a[14] - a[0] * a[10] * a[13] - a[8] * a[1] * a[14] + a[8] * a[2] * a[13] + a[12] * a[1] * a[10] - a[12] * a[2] * a[9];
      inv[2] = a[1] * a[6] * a[15] - a[1] * a[7] * a[14] - a[5] * a[2] * a[15] + a[5] * a[3] * a[14] + a[13] * a[2] * a[7] - a[13] * a[3] * a[6];
      inv[6] = -a[0] * a[6] * a[15] + a[0] * a[7] * a[14] + a[4] * a[2] * a[15] - a[4] * a[3] * a[14] - a[12] * a[2] * a[7] + a[12] * a[3] * a[6];
      inv[10] = a[0] * a[5] * a[15] - a[0] * a[7] * a[13] - a[4] * a[1] * a[15] + a[4] * a[3] * a[13] + a[12] * a[1] * a[7] - a[12] * a[3] * a[5];
      inv[14] = -a[0] * a[5] * a[14] + a[0] * a[6] * a[13] + a[4] * a[1] * a[14] - a[4] * a[2] * a[13] - a[12] * a[1] * a[6] + a[12] * a[2] * a[5];
      inv[3] = -a[1] * a[6] * a[11] + a[1] * a[7] * a[10] + a[5] * a[2] * a[11] - a[5] * a[3] * a[10] - a[9] * a[2] * a[7] + a[9] * a[3] * a[6];
      inv[7] = a[0] * a[6] * a[11] - a[0] * a[7] * a[10] - a[4] * a[2] * a[11] + a[4] * a[3] * a[10] + a[8] * a[2] * a[7] - a[8] * a[3] * a[6];
      inv[11] = -a[0] * a[5] * a[11] + a[0] * a[7] * a[9] + a[4] * a[1] * a[11] - a[4] * a[3] * a[9] - a[8] * a[1] * a[7] + a[8] * a[3] * a[5];
      inv[15] = a[0] * a[5] * a[10] - a[0] * a[6] * a[9] - a[4] * a[1] * a[10] + a[4] * a[2] * a[9] + a[8] * a[1] * a[6] - a[8] * a[2] * a[5];
      let det = a[0] * inv[0] + a[1] * inv[4] + a[2] * inv[8] + a[3] * inv[12];
      det = det === 0 ? 1 : 1 / det;
      for (let i = 0; i < 16; i += 1) inv[i] *= det;
      return inv;
    },
    lookAt(eye, target, up) {
      let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
      let len = Math.hypot(zx, zy, zz) || 1;
      zx /= len; zy /= len; zz /= len;
      let xx = up[1] * zz - up[2] * zy, xy = up[2] * zx - up[0] * zz, xz = up[0] * zy - up[1] * zx;
      len = Math.hypot(xx, xy, xz) || 1;
      xx /= len; xy /= len; xz /= len;
      const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
      return new Float32Array([
        xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0,
        -(xx * eye[0] + xy * eye[1] + xz * eye[2]),
        -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
        -(zx * eye[0] + zy * eye[1] + zz * eye[2]),
        1,
      ]);
    },
  };

  function compile(gl, type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    return shader;
  }

  function program(gl, vs, fs) {
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, vs));
    gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    const info = { prog, attr: {}, uni: {} };
    const attrs = gl.getProgramParameter(prog, gl.ACTIVE_ATTRIBUTES);
    for (let i = 0; i < attrs; i += 1) { const a = gl.getActiveAttrib(prog, i); info.attr[a.name] = gl.getAttribLocation(prog, a.name); }
    const unis = gl.getProgramParameter(prog, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < unis; i += 1) { const u = gl.getActiveUniform(prog, i); info.uni[u.name] = gl.getUniformLocation(prog, u.name); }
    return info;
  }

  function hexColor(text) {
    const value = parseInt(text.slice(1), 16);
    return [((value >> 16) & 255) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255];
  }

  function convertMesh(mesh) {
    const positions = decode(mesh.positions, Float32Array).slice();
    const normals = decode(mesh.normals, Float32Array).slice();
    const uvs = decode(mesh.uvs, Float32Array);
    const indices = decode(mesh.indices, Uint32Array).slice();
    for (let i = 1; i < positions.length; i += 3) { positions[i] = -positions[i]; normals[i] = -normals[i]; }
    for (let i = 0; i + 2 < indices.length; i += 3) { const t = indices[i + 1]; indices[i + 1] = indices[i + 2]; indices[i + 2] = t; }
    return { positions, normals, uvs, indices };
  }

  function bounds(mesh) {
    const low = [mesh.min[0], -mesh.max[1], mesh.min[2]];
    const high = [mesh.max[0], -mesh.min[1], mesh.max[2]];
    const center = low.map((v, i) => (v + high[i]) / 2);
    const radius = Math.max(Math.hypot(high[0] - low[0], high[1] - low[1], high[2] - low[2]) / 2, 1e-3);
    return { low, high, center, radius };
  }

  function boxLines(box) {
    const [x0, y0, z0] = box.low, [x1, y1, z1] = box.high;
    const c = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]];
    const edges = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
    return new Float32Array(edges.flatMap(([a, b]) => [...c[a], ...c[b]]));
  }

  function boneLines(bones) {
    const out = [];
    const points = [];
    bones.forEach((bone) => {
      const p = [bone.position[0], -bone.position[1], bone.position[2]];
      points.push(...p);
      if (bone.parent >= 0 && bones[bone.parent]) {
        const q = bones[bone.parent].position;
        out.push(q[0], -q[1], q[2], ...p);
      }
    });
    return { lines: new Float32Array(out), points: new Float32Array(points) };
  }

  function edgeIndices(indices) {
    const out = new Uint32Array(indices.length * 2);
    for (let i = 0, o = 0; i + 2 < indices.length; i += 3) {
      out[o++] = indices[i]; out[o++] = indices[i + 1];
      out[o++] = indices[i + 1]; out[o++] = indices[i + 2];
      out[o++] = indices[i + 2]; out[o++] = indices[i];
    }
    return out;
  }

  const DISPLAY_FLIP = [1, -1, 1, 1];
  const ROUGHNESS = 0.6;
  const SUN_DIR = [0.45, -0.35, 0.82];
  const TEXTURE_SLOTS = ["diffuse", "normal", "specular"];
  const MAX_POT = 1024;

  function displayMatrix(matrix) {
    const out = M.identity();
    if (!matrix || matrix.length !== 16) return out;
    for (let c = 0; c < 4; c += 1) {
      for (let r = 0; r < 4; r += 1) out[c * 4 + r] = DISPLAY_FLIP[r] * matrix[c * 4 + r] * DISPLAY_FLIP[c];
    }
    return out;
  }

  function transformPoint(m, p) {
    return [
      m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12],
      m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13],
      m[2] * p[0] + m[6] * p[1] + m[10] * p[2] + m[14],
    ];
  }

  function partBounds(box, model) {
    const low = [Infinity, Infinity, Infinity];
    const high = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < 8; i += 1) {
      const corner = [i & 1 ? box.high[0] : box.low[0], i & 2 ? box.high[1] : box.low[1], i & 4 ? box.high[2] : box.low[2]];
      const p = transformPoint(model, corner);
      for (let k = 0; k < 3; k += 1) { low[k] = Math.min(low[k], p[k]); high[k] = Math.max(high[k], p[k]); }
    }
    return { low, high };
  }

  function mergeBounds(list) {
    const low = [Infinity, Infinity, Infinity];
    const high = [-Infinity, -Infinity, -Infinity];
    list.forEach((box) => { for (let k = 0; k < 3; k += 1) { low[k] = Math.min(low[k], box.low[k]); high[k] = Math.max(high[k], box.high[k]); } });
    if (!Number.isFinite(low[0])) return { low: [-1, -1, -1], high: [1, 1, 1], center: [0, 0, 0], radius: 1 };
    const center = low.map((v, i) => (v + high[i]) / 2);
    const radius = Math.max(Math.hypot(high[0] - low[0], high[1] - low[1], high[2] - low[2]) / 2, 1e-3);
    return { low, high, center, radius };
  }

  function buildAnimation(mesh) {
    const info = mesh.animation;
    if (!info) return null;
    return {
      frames: info.frames,
      length: info.length,
      bones: info.bones,
      times: Float32Array.from(info.times),
      data: decode(info.positions, Float32Array),
      parents: mesh.bones.map((bone) => bone.parent),
    };
  }

  function frameBlend(anim, time) {
    const times = anim.times;
    if (time <= times[0]) return [0, 0, 0];
    if (time >= times[times.length - 1]) return [times.length - 1, times.length - 1, 0];
    let low = 0;
    let high = times.length - 1;
    while (high - low > 1) {
      const mid = (low + high) >> 1;
      if (times[mid] <= time) low = mid; else high = mid;
    }
    const span = times[high] - times[low];
    return [low, high, span > 0 ? (time - times[low]) / span : 0];
  }

  function nextPot(value) {
    let size = 1;
    while (size < value && size < MAX_POT) size *= 2;
    return size;
  }

  UM.viewer3d = function (payload, options) {
    options = options || {};
    const canvas = h("canvas", { class: "v3d-canvas", tabindex: 0 });
    const gl = canvas.getContext("webgl", { antialias: true, alpha: false, stencil: true, preserveDrawingBuffer: false });
    if (!gl) return { el: UM.empty("x", "WebGL indisponível", "Este ambiente não suporta renderização 3D"), dispose() {} };
    const uintExt = gl.getExtension("OES_element_index_uint");
    const derivExt = gl.getExtension("OES_standard_derivatives");
    if (!uintExt || !derivExt) return { el: UM.empty("x", "Extensão WebGL ausente", "OES_element_index_uint e OES_standard_derivatives são necessárias"), dispose() {} };

    const solid = program(gl, SOLID_VS, SOLID_FS);
    const line = program(gl, LINE_VS, LINE_FS);
    const gridProg = program(gl, GRID_VS, GRID_FS);
    const bgProg = program(gl, BG_VS, BG_FS);
    const skyProg = program(gl, SKY_VS, SKY_FS);
    const shadowProg = program(gl, SHADOW_VS, SHADOW_FS);

    const rawParts = payload.parts || [{ mesh: payload, matrix: null }];
    const images = Object.assign({}, payload.images || {});
    rawParts.forEach((part) => Object.assign(images, part.mesh.images || {}));
    const textureStore = new Map();

    const makeBuffer = (target, data) => {
      const buffer = gl.createBuffer();
      gl.bindBuffer(target, buffer);
      gl.bufferData(target, data, gl.STATIC_DRAW);
      return buffer;
    };

    function loadTexture(path) {
      if (textureStore.has(path)) return textureStore.get(path);
      const entry = { tex: null, ready: false };
      textureStore.set(path, entry);
      const url = images[path];
      if (!url) return entry;
      const image = new Image();
      image.onload = () => {
        if (disposed) return;
        const width = nextPot(image.naturalWidth);
        const height = nextPot(image.naturalHeight);
        const staging = document.createElement("canvas");
        staging.width = width;
        staging.height = height;
        staging.getContext("2d").drawImage(image, 0, 0, width, height);
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, staging);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
        entry.tex = tex;
        entry.ready = true;
        state.dirty = true;
      };
      image.src = url;
      return entry;
    }

    const parts = rawParts.map((raw, index) => {
      const mesh = raw.mesh;
      const geo = convertMesh(mesh);
      const model = displayMatrix(raw.matrix);
      const local = bounds(mesh);
      const world = partBounds(local, model);
      const bonesData = boneLines(mesh.bones || []);
      return {
        mesh, geo, model, world, anim: buildAnimation(mesh),
        sections: mesh.sections.map((section, i) => ({ ...section, visible: true, color: hexColor(PALETTE[(index + i) % PALETTE.length]), paletteIndex: (index + i) % PALETTE.length })),
        bonesData,
        buffers: {
          pos: makeBuffer(gl.ARRAY_BUFFER, geo.positions),
          nrm: makeBuffer(gl.ARRAY_BUFFER, geo.normals),
          uv: makeBuffer(gl.ARRAY_BUFFER, geo.uvs),
          idx: makeBuffer(gl.ELEMENT_ARRAY_BUFFER, geo.indices),
          wire: null,
          boneLines: makeBuffer(gl.ARRAY_BUFFER, bonesData.lines),
          bonePoints: makeBuffer(gl.ARRAY_BUFFER, bonesData.points),
          box: makeBuffer(gl.ARRAY_BUFFER, boxLines(local)),
        },
        wireCount: 0,
      };
    });
    const box = mergeBounds(parts.map((part) => part.world));
    const hasBones = parts.some((part) => part.bonesData.points.length);
    const totals = parts.reduce((sum, part) => ({ vertices: sum.vertices + part.mesh.vertices, triangles: sum.triangles + part.mesh.triangles }), { vertices: 0, triangles: 0 });
    const gridExtent = box.radius * 40;
    const gridBuffer = makeBuffer(gl.ARRAY_BUFFER, new Float32Array([
      -gridExtent, -gridExtent, box.low[2], gridExtent, -gridExtent, box.low[2], gridExtent, gridExtent, box.low[2],
      -gridExtent, -gridExtent, box.low[2], gridExtent, gridExtent, box.low[2], -gridExtent, gridExtent, box.low[2],
    ]));
    const bgBuffer = makeBuffer(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]));
    const axisLen = box.radius * 0.6;
    const axesBuffer = makeBuffer(gl.ARRAY_BUFFER, new Float32Array([0, 0, 0, axisLen, 0, 0, 0, 0, 0, 0, -axisLen, 0, 0, 0, 0, 0, 0, axisLen]));
    let gridStep = Math.pow(10, Math.floor(Math.log10(box.radius / 2)));
    if (box.radius / gridStep > 12) gridStep *= 2;

    parts.forEach((part) => part.sections.forEach((section) => {
      section.slots = {};
      TEXTURE_SLOTS.forEach((slot) => {
        const path = section.textures && section.textures[slot];
        if (path) section.slots[slot] = loadTexture(path);
      });
    }));

    const animPart = parts.find((part) => part.anim) || null;
    const isSkeleton = parts.length === 1 && parts[0].mesh.kind === "skeleton";
    const state = {
      yaw: PRESETS.persp.yaw, pitch: PRESETS.persp.pitch, dist: 1, target: box.center.slice(),
      fov: 45, ortho: false, mode: "lit", wire: false, wireOnly: false, grid: true, axes: true, box: false, bones: isSkeleton,
      twoSided: true, auto: false, textures: true, sky: true, shadow: true, playing: !!animPart, loop: true, speed: 1, time: 0, intensity: 1.0, background: "#12121b", dirty: true,
    };
    let disposed = false;
    let frame = 0;
    const keys = new Set();

    function fit() {
      state.target = box.center.slice();
      state.dist = box.radius / Math.sin(Math.min(state.fov, 100) * Math.PI / 360) * 1.05;
      state.dirty = true;
    }

    function cameraPosition() {
      const cp = Math.cos(state.pitch);
      return [
        state.target[0] + state.dist * cp * Math.cos(state.yaw),
        state.target[1] + state.dist * cp * Math.sin(state.yaw),
        state.target[2] + state.dist * Math.sin(state.pitch),
      ];
    }

    function matrices(aspect) {
      const eye = cameraPosition();
      const view = M.lookAt(eye, state.target, [0, 0, 1]);
      const near = Math.max(state.dist * 0.01, box.radius * 0.005);
      const far = state.dist + box.radius * 80;
      const proj = state.ortho
        ? M.ortho(state.dist * Math.tan(state.fov * Math.PI / 360), aspect, -far, far)
        : M.perspective(state.fov * Math.PI / 180, aspect, near, far);
      return { eye, view, viewProj: M.multiply(proj, view) };
    }

    function bindAttr(info, name, buffer, size) {
      const loc = info.attr[name];
      if (loc === undefined) return;
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    }

    function drawLines(mvp, buffer, count, color, mode, pointSize, first) {
      gl.useProgram(line.prog);
      gl.uniformMatrix4fv(line.uni.uMvp, false, mvp);
      gl.uniform4fv(line.uni.uColor, color);
      gl.uniform1f(line.uni.uPoint, pointSize || 1);
      bindAttr(line, "aPos", buffer, 3);
      gl.drawArrays(mode || gl.LINES, first || 0, count);
    }

    function bindSlot(unit, name, flagName, entry) {
      const has = !!(entry && entry.ready && state.textures && state.mode !== "sections");
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, has ? entry.tex : null);
      gl.uniform1i(solid.uni[name] || null, unit);
      gl.uniform1f(solid.uni[flagName] || null, has ? 1 : 0);
      return has;
    }

    function drawSolid(part, mvp, eye, lights) {
      gl.useProgram(solid.prog);
      gl.uniformMatrix4fv(solid.uni.uMvp, false, mvp);
      gl.uniformMatrix4fv(solid.uni.uModel, false, part.model);
      gl.uniform1i(solid.uni.uMode, MODE_ID[state.mode]);
      gl.uniform3fv(solid.uni.uEye, eye);
      gl.uniform3fv(solid.uni.uKey, lights.key);
      gl.uniform3fv(solid.uni.uFill, lights.fill);
      gl.uniform3fv(solid.uni.uRim, lights.rim);
      gl.uniform1f(solid.uni.uIntensity, state.intensity);
      gl.uniform1f(solid.uni.uRoughness, ROUGHNESS);
      bindAttr(solid, "aPos", part.buffers.pos, 3);
      bindAttr(solid, "aNrm", part.buffers.nrm, 3);
      bindAttr(solid, "aUv", part.buffers.uv, 2);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, part.buffers.idx);
      part.sections.forEach((section) => {
        if (!section.visible) return;
        const hasDiffuse = bindSlot(0, "uDiffuse", "uHasDiffuse", section.slots.diffuse);
        bindSlot(1, "uNormalMap", "uHasNormal", section.slots.normal);
        bindSlot(2, "uSpec", "uHasSpec", section.slots.specular);
        let color = [0.74, 0.74, 0.8];
        if (state.mode === "sections") color = section.color;
        else if (hasDiffuse) color = [1, 1, 1];
        else if (state.textures && section.color) color = section.color;
        gl.uniform3fv(solid.uni.uColor, color);
        gl.drawElements(gl.TRIANGLES, section.count, gl.UNSIGNED_INT, section.first * 4);
      });
      gl.activeTexture(gl.TEXTURE0);
    }

    function ensureWire(part) {
      if (part.buffers.wire) return;
      const data = edgeIndices(part.geo.indices);
      part.wireCount = data.length;
      part.buffers.wire = makeBuffer(gl.ELEMENT_ARRAY_BUFFER, data);
    }

    function drawWire(part, mvp) {
      ensureWire(part);
      gl.useProgram(line.prog);
      gl.uniformMatrix4fv(line.uni.uMvp, false, mvp);
      gl.uniform4fv(line.uni.uColor, state.wireOnly ? [0.77, 0.71, 0.99, 1] : [0.05, 0.05, 0.08, 0.55]);
      gl.uniform1f(line.uni.uPoint, 1);
      bindAttr(line, "aPos", part.buffers.pos, 3);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, part.buffers.wire);
      gl.drawElements(gl.LINES, part.wireCount, gl.UNSIGNED_INT, 0);
    }

    function drawBackground() {
      const base = hexColor(state.background);
      const top = base.map((v) => Math.min(v * 1.5 + 0.03, 1));
      const bottom = base.map((v) => v * 0.55);
      gl.disable(gl.DEPTH_TEST);
      gl.useProgram(bgProg.prog);
      gl.uniform3fv(bgProg.uni.uTop, top);
      gl.uniform3fv(bgProg.uni.uBottom, bottom);
      bindAttr(bgProg, "aPos", bgBuffer, 2);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.enable(gl.DEPTH_TEST);
    }

    function drawSky(viewProj) {
      gl.disable(gl.DEPTH_TEST);
      gl.useProgram(skyProg.prog);
      gl.uniformMatrix4fv(skyProg.uni.uInv, false, M.invert(viewProj));
      gl.uniform3fv(skyProg.uni.uSunDir, SUN_DIR);
      gl.uniform1f(skyProg.uni.uBrightness, 0.55 + state.intensity * 0.45);
      bindAttr(skyProg, "aPos", bgBuffer, 2);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.enable(gl.DEPTH_TEST);
    }

    function drawShadows(viewProj) {
      const sunLen = Math.hypot(...SUN_DIR);
      const sun = SUN_DIR.map((v) => v / sunLen);
      gl.useProgram(shadowProg.prog);
      gl.uniformMatrix4fv(shadowProg.uni.uViewProj, false, viewProj);
      gl.uniform3fv(shadowProg.uni.uSun, sun);
      gl.uniform1f(shadowProg.uni.uPlane, box.low[2]);
      gl.uniform4fv(shadowProg.uni.uColor, [0.02, 0.03, 0.08, 0.42]);
      gl.enable(gl.STENCIL_TEST);
      gl.stencilFunc(gl.NOTEQUAL, 1, 0xff);
      gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
      gl.depthMask(false);
      gl.disable(gl.CULL_FACE);
      parts.forEach((part) => {
        if (!part.geo.indices.length) return;
        gl.uniformMatrix4fv(shadowProg.uni.uModel, false, part.model);
        bindAttr(shadowProg, "aPos", part.buffers.pos, 3);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, part.buffers.idx);
        part.sections.forEach((section) => {
          if (section.visible) gl.drawElements(gl.TRIANGLES, section.count, gl.UNSIGNED_INT, section.first * 4);
        });
      });
      gl.depthMask(true);
      gl.disable(gl.STENCIL_TEST);
    }

    function drawGrid(viewProj, eye) {
      gl.useProgram(gridProg.prog);
      gl.uniformMatrix4fv(gridProg.uni.uMvp, false, viewProj);
      gl.uniform1f(gridProg.uni.uStep, gridStep);
      gl.uniform3fv(gridProg.uni.uCam, eye);
      gl.uniform1f(gridProg.uni.uFade, box.radius * 14);
      bindAttr(gridProg, "aPos", gridBuffer, 3);
      gl.depthMask(false);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
      gl.depthMask(true);
    }

    function render() {
      if (disposed) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (!width || !height) return;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearDepth(1);
      gl.clear(gl.DEPTH_BUFFER_BIT | gl.COLOR_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.clearStencil(0);
      gl.clear(gl.STENCIL_BUFFER_BIT);
      const { eye, viewProj } = matrices(width / height);
      if (state.sky) drawSky(viewProj); else drawBackground();
      const forward = [eye[0] - state.target[0], eye[1] - state.target[1], eye[2] - state.target[2]];
      const len = Math.hypot(...forward) || 1;
      const f = forward.map((v) => v / len);
      const right = [-f[1], f[0], 0];
      const lights = {
        key: [f[0] * 0.8 - right[0] * 0.55, f[1] * 0.8 - right[1] * 0.55, f[2] * 0.8 + 0.75],
        fill: [f[0] * 0.6 + right[0] * 0.85, f[1] * 0.6 + right[1] * 0.85, f[2] * 0.6 - 0.2],
        rim: [-f[0] * 0.68 + right[0] * 0.8, -f[1] * 0.68 + right[1] * 0.8, 0.44],
      };

      if (state.grid) drawGrid(viewProj, eye);
      if (state.shadow && !state.wireOnly) drawShadows(viewProj);
      parts.forEach((part) => {
        const mvp = M.multiply(viewProj, part.model);
        if (!state.wireOnly) {
          gl.disable(gl.CULL_FACE);
          if (!state.twoSided) { gl.enable(gl.CULL_FACE); gl.cullFace(gl.BACK); }
          if (state.wire) { gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1, 1); }
          drawSolid(part, mvp, eye, lights);
          gl.disable(gl.POLYGON_OFFSET_FILL);
          gl.disable(gl.CULL_FACE);
        }
        if (state.wire || state.wireOnly) drawWire(part, mvp);
        if (state.box) drawLines(mvp, part.buffers.box, 24, [0.99, 0.76, 0.42, 0.9]);
        if (state.bones && part.bonesData.points.length) {
          gl.disable(gl.DEPTH_TEST);
          if (part.bonesData.lines.length) drawLines(mvp, part.buffers.boneLines, part.bonesData.lines.length / 3, [0.43, 0.91, 0.66, 1]);
          drawLines(mvp, part.buffers.bonePoints, part.bonesData.points.length / 3, [1, 0.95, 0.5, 1], gl.POINTS, 5);
          gl.enable(gl.DEPTH_TEST);
        }
      });
      if (state.axes) {
        gl.disable(gl.DEPTH_TEST);
        drawLines(viewProj, axesBuffer, 2, [1, 0.35, 0.4, 1], gl.LINES, 1, 0);
        drawLines(viewProj, axesBuffer, 2, [0.43, 0.91, 0.66, 1], gl.LINES, 1, 2);
        drawLines(viewProj, axesBuffer, 2, [0.54, 0.71, 1, 1], gl.LINES, 1, 4);
        gl.enable(gl.DEPTH_TEST);
      }
      stats.cam.textContent = `dist ${state.dist.toFixed(1)} · yaw ${(state.yaw * 180 / Math.PI).toFixed(0)}° · pitch ${(state.pitch * 180 / Math.PI).toFixed(0)}° · fov ${state.fov.toFixed(0)}`;
      state.dirty = false;
    }

    function applyAnimation(part) {
      const anim = part.anim;
      const [a, b, t] = frameBlend(anim, state.time);
      const count = anim.bones;
      const points = part.bonesData.points;
      const lines = part.bonesData.lines;
      let cursor = 0;
      for (let bone = 0; bone < count; bone += 1) {
        const from = (a * count + bone) * 3;
        const to = (b * count + bone) * 3;
        points[bone * 3] = anim.data[from] + (anim.data[to] - anim.data[from]) * t;
        points[bone * 3 + 1] = -(anim.data[from + 1] + (anim.data[to + 1] - anim.data[from + 1]) * t);
        points[bone * 3 + 2] = anim.data[from + 2] + (anim.data[to + 2] - anim.data[from + 2]) * t;
      }
      for (let bone = 0; bone < count; bone += 1) {
        const parent = anim.parents[bone];
        if (parent < 0 || parent >= count) continue;
        lines.set(points.subarray(parent * 3, parent * 3 + 3), cursor);
        lines.set(points.subarray(bone * 3, bone * 3 + 3), cursor + 3);
        cursor += 6;
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, part.buffers.bonePoints);
      gl.bufferData(gl.ARRAY_BUFFER, points, gl.DYNAMIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, part.buffers.boneLines);
      gl.bufferData(gl.ARRAY_BUFFER, lines, gl.DYNAMIC_DRAW);
    }

    let lastTick = performance.now();
    function stepAnimation() {
      const now = performance.now();
      const delta = (now - lastTick) / 1000;
      lastTick = now;
      if (!animPart) return;
      if (state.playing && animPart.anim.length > 0) {
        state.time += delta * state.speed;
        if (state.time > animPart.anim.length) state.time = state.loop ? state.time % animPart.anim.length : animPart.anim.length;
        if (state.time >= animPart.anim.length && !state.loop) state.playing = false;
        state.dirty = true;
      }
      if (state.dirty) {
        applyAnimation(animPart);
        if (animControls) animControls.sync();
      }
    }

    function tick() {
      if (disposed) return;
      frame = requestAnimationFrame(tick);
      stepAnimation();
      if (state.auto) { state.yaw += 0.008; state.dirty = true; }
      if (keys.size) moveByKeys();
      if (state.dirty) render();
    }

    function moveByKeys() {
      const speed = state.dist * KEY_STEP * (keys.has("shift") ? 3 : 1);
      const f = [Math.cos(state.yaw), Math.sin(state.yaw)];
      const r = [-f[1], f[0]];
      if (keys.has("w")) { state.target[0] -= f[0] * speed; state.target[1] -= f[1] * speed; }
      if (keys.has("s")) { state.target[0] += f[0] * speed; state.target[1] += f[1] * speed; }
      if (keys.has("a")) { state.target[0] -= r[0] * speed; state.target[1] -= r[1] * speed; }
      if (keys.has("d")) { state.target[0] += r[0] * speed; state.target[1] += r[1] * speed; }
      if (keys.has("q")) state.target[2] -= speed;
      if (keys.has("e")) state.target[2] += speed;
      if (keys.has("x")) state.fov = Math.min(110, state.fov + 0.5);
      if (keys.has("c")) state.fov = Math.max(15, state.fov - 0.5);
      state.dirty = true;
    }

    function pan(dx, dy) {
      const scale = (state.dist * Math.tan(state.fov * Math.PI / 360) * 2) / Math.max(canvas.clientHeight, 1);
      const r = [-Math.sin(state.yaw), Math.cos(state.yaw), 0];
      const cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
      const u = [-sp * Math.cos(state.yaw), -sp * Math.sin(state.yaw), cp];
      for (let i = 0; i < 3; i += 1) state.target[i] += (-dx * r[i] + dy * u[i]) * scale;
      state.dirty = true;
    }

    let drag = null;
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    canvas.addEventListener("pointerdown", (event) => {
      canvas.focus();
      canvas.setPointerCapture(event.pointerId);
      drag = { x: event.clientX, y: event.clientY, pan: event.button === 2 || event.button === 1 || event.shiftKey };
      state.auto = false;
      syncToggles();
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      drag.x = event.clientX;
      drag.y = event.clientY;
      if (drag.pan) pan(dx, dy);
      else {
        state.yaw -= dx * 0.008;
        state.pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, state.pitch + dy * 0.008));
      }
      state.dirty = true;
    });
    const endDrag = () => { drag = null; };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      state.dist = Math.max(box.radius * 0.05, Math.min(box.radius * 60, state.dist * Math.exp(event.deltaY * 0.0012)));
      state.dirty = true;
    }, { passive: false });
    canvas.addEventListener("dblclick", fit);
    canvas.addEventListener("keydown", (event) => {
      const key = event.key.toLowerCase();
      if (event.key === "Shift") { keys.add("shift"); return; }
      if ("wasdqexc".includes(key) && key.length === 1) { keys.add(key); event.preventDefault(); }
      if (key === "f") fit();
      if (key === "r") { applyPreset("persp"); fit(); }
      if (key === "z") { state.wire = !state.wire; syncToggles(); state.dirty = true; }
    });
    canvas.addEventListener("keyup", (event) => { keys.delete(event.key === "Shift" ? "shift" : event.key.toLowerCase()); });
    canvas.addEventListener("blur", () => keys.clear());

    function applyPreset(id) {
      state.yaw = PRESETS[id].yaw;
      state.pitch = PRESETS[id].pitch;
      state.dirty = true;
    }

    const first = parts[0].mesh;
    const summary = isSkeleton
      ? `Esqueleto · ${first.bones.length} ossos`
      : parts.length > 1
        ? `${parts.length} peças · ${images ? Object.keys(images).length : 0} texturas`
        : `${first.kind === "skeletal" ? "Skeletal" : "Static"} mesh · ${first.lods} LOD · ${first.uv_sets} UV · ${first.bones.length} ossos`;
    const stats = {
      info: h("div", { class: "v3d-stats" },
        h("b", {}, isSkeleton ? "Esqueleto" : `${UM.fmt.num(totals.vertices)} vértices · ${UM.fmt.num(totals.triangles)} triângulos`),
        h("span", {}, summary)
      ),
      cam: h("span", { class: "v3d-cam" }, ""),
    };

    const toggleDefs = [
      ["textures", "Texturas"], ["sky", "Céu"], ["shadow", "Sombra"], ["wire", "Malha"], ["wireOnly", "Só aramado"], ["grid", "Grade"], ["axes", "Eixos"], ["box", "Caixa"],
      ["bones", "Ossos"], ["twoSided", "Dupla face"], ["auto", "Girar"], ["ortho", "Ortogr."],
    ].filter(([key]) => key !== "bones" || hasBones);
    const toggleNodes = {};
    function syncToggles() {
      for (const [key, node] of Object.entries(toggleNodes)) node.classList.toggle("on", !!state[key]);
    }
    const toggles = h("div", { class: "v3d-row" }, toggleDefs.map(([key, label]) => {
      toggleNodes[key] = h("span", { class: "chip toggle", onclick: () => { state[key] = !state[key]; state.dirty = true; syncToggles(); } }, label);
      return toggleNodes[key];
    }));
    syncToggles();

    const modeSelect = h("select", { class: "v3d-select", onchange: (event) => { state.mode = event.target.value; state.dirty = true; } }, MODES.map(([id, label]) => h("option", { value: id }, label)));
    const presets = h("div", { class: "v3d-row" }, Object.entries(PRESETS).map(([id, info]) => h("button", { class: "v3d-mini", onclick: () => { applyPreset(id); if (id === "persp") fit(); } }, info.label)));

    function slider(label, min, max, step, value, apply, format) {
      const readout = h("span", { class: "v3d-val" }, format(value));
      const input = h("input", { type: "range", min, max, step, value, oninput: (event) => { const v = Number(event.target.value); apply(v); readout.textContent = format(v); state.dirty = true; } });
      return h("label", { class: "v3d-slider" }, h("span", {}, label), input, readout);
    }

    const background = h("input", { type: "color", value: state.background, class: "v3d-color", title: "Cor de fundo", oninput: (event) => { state.background = event.target.value; state.dirty = true; } });

    function shot() {
      render();
      const url = canvas.toDataURL("image/png");
      const name = (options.name || "modelo").replace(/\.[^.]+$/, "");
      UM.try("save_screenshot", name, url).then((result) => result && UM.toast(`Captura salva em ${result.file}`, "ok"));
    }


    function buildAnimControls() {
      if (!animPart) return null;
      const length = animPart.anim.length;
      const play = h("button", { class: "v3d-mini", onclick: () => { state.playing = !state.playing; if (state.playing && state.time >= length) state.time = 0; state.dirty = true; } }, "Pausar");
      const range = h("input", { type: "range", min: 0, max: length, step: length / 1000 || 0.001, value: 0, class: "v3d-timeline", oninput: (event) => { state.time = Number(event.target.value); state.playing = false; state.dirty = true; } });
      const readout = h("span", { class: "v3d-val" }, "");
      const speed = h("select", { class: "v3d-select", onchange: (event) => { state.speed = Number(event.target.value); } }, [0.25, 0.5, 1, 2, 4].map((v) => h("option", { value: v, selected: v === 1 }, `${v}x`)));
      const loop = h("span", { class: "chip toggle on", onclick: () => { state.loop = !state.loop; loop.classList.toggle("on", state.loop); } }, "Loop");
      return {
        el: h("div", { class: "v3d-row v3d-anim" }, play, range, readout, speed, loop),
        sync() {
          play.textContent = state.playing ? "Pausar" : "Tocar";
          range.value = state.time;
          readout.textContent = `${state.time.toFixed(2)}s / ${length.toFixed(2)}s`;
        },
      };
    }
    const animControls = buildAnimControls();

    const sectionRows = [];
    parts.forEach((part, partIndex) => part.sections.forEach((section) => {
      const swatch = h("i", { style: { background: PALETTE[section.paletteIndex] } });
      const check = h("input", { type: "checkbox", checked: true, onchange: (event) => { section.visible = event.target.checked; state.dirty = true; } });
      const label = parts.length > 1 ? `${part.mesh.name || `Peça ${partIndex + 1}`} · ${section.name}` : section.name;
      sectionRows.push(h("label", { class: "v3d-sec", title: section.path || section.name }, check, swatch, h("span", {}, label), h("em", {}, `${UM.fmt.num(section.count / 3)} tri`)));
    }));
    const sectionBox = h("div", { class: "v3d-sections" }, sectionRows);

    const controls = h("div", { class: "v3d-panel" },
      animControls ? animControls.el : null,
      h("div", { class: "v3d-row" }, modeSelect, background, h("button", { class: "v3d-mini", onclick: fit }, "Enquadrar"), h("button", { class: "v3d-mini", onclick: shot }, "Captura")),
      toggles,
      presets,
      h("div", { class: "v3d-row sliders" },
        slider("FOV", 15, 110, 1, state.fov, (v) => { state.fov = v; }, (v) => `${v}°`),
        slider("Luz", 0, 2, 0.05, state.intensity, (v) => { state.intensity = v; }, (v) => v.toFixed(2))
      ),
      sectionBox
    );

    const hint = h("div", { class: "v3d-hint" }, "Arraste: orbitar · Botão direito/Shift: mover · Roda: zoom · WASD/QE: câmera · X/C: FOV · F: enquadrar · Z: malha · 2 cliques: enquadrar");
    const stageEl = h("div", { class: "v3d-stage" }, canvas, stats.info, stats.cam, hint);
    const el = h("div", { class: "v3d" }, stageEl, controls);

    const observer = new ResizeObserver(() => { state.dirty = true; });
    observer.observe(canvas);
    fit();
    frame = requestAnimationFrame(tick);

    return {
      el,
      dispose() {
        disposed = true;
        cancelAnimationFrame(frame);
        observer.disconnect();
        const lose = gl.getExtension("WEBGL_lose_context");
        if (lose) lose.loseContext();
      },
    };
  };
})();
