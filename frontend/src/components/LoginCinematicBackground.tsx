import React, { useEffect, useRef, useState } from "react";
import type * as THREE from "three";
import doomColorUrl from "@/assets/doom-login-scene.webp";
import doomDepthUrl from "@/assets/doom-depth-map.webp";
import ironColorUrl from "@/assets/ironman-login-scene.webp";
import ironDepthUrl from "@/assets/ironman-depth-map.webp";

export type LoginCinematicPhase =
  | "doom"
  | "transition-to-ironman"
  | "ironman"
  | "transition-to-doom";

const CYCLE_DURATION_SEC = 14.0;
const DOOM_HOLD_END_SEC = 5.6;
const TRANS_TO_IRON_END_SEC = 7.0;
const IRON_HOLD_END_SEC = 12.6;

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - edge0) / Math.max(edge1 - edge0, 1e-5)));
  return t * t * (3 - 2 * t);
}

/**
 * Compute deterministic cinematic timeline state for Doctor Doom <-> Iron Man loop:
 * - 0.0s .. 5.6s: Doctor Doom hold (~5.6s) + smooth initial mist reveal (0..1.1s)
 * - 5.6s .. 7.0s: Smooth optical blur & crossfade from Doctor Doom to Iron Man (1.4s)
 * - 7.0s .. 12.6s: Iron Man hold (~5.6s)
 * - 12.6s .. 14.0s: Smooth optical blur & crossfade from Iron Man back to Doctor Doom (1.4s)
 */
export function computeLoginCinematicState(totalElapsedSec: number): {
  phase: LoginCinematicPhase;
  doomWeight: number;
  ironWeight: number;
  doomBlur: number;
  ironBlur: number;
  doomZoom: number;
  ironZoom: number;
} {
  const cycleTime = ((totalElapsedSec % CYCLE_DURATION_SEC) + CYCLE_DURATION_SEC) % CYCLE_DURATION_SEC;

  let phase: LoginCinematicPhase = "doom";
  let doomWeight = 1;
  let ironWeight = 0;
  let doomBlur = 0;
  let ironBlur = 1;

  if (cycleTime < DOOM_HOLD_END_SEC) {
    phase = "doom";
    const introBlur = totalElapsedSec < 1.1 ? (1 - smoothstep(0, 1.1, totalElapsedSec)) * 0.48 : 0;
    const introReveal = totalElapsedSec < 0.7 ? smoothstep(0, 0.7, totalElapsedSec) : 1;
    doomWeight = introReveal;
    ironWeight = 0;
    doomBlur = introBlur;
    ironBlur = 1;
  } else if (cycleTime < TRANS_TO_IRON_END_SEC) {
    phase = "transition-to-ironman";
    const k = smoothstep(DOOM_HOLD_END_SEC, TRANS_TO_IRON_END_SEC, cycleTime);
    doomBlur = smoothstep(0.0, 0.85, k);
    doomWeight = 1 - smoothstep(0.15, 0.96, k);
    ironWeight = smoothstep(0.08, 0.92, k);
    ironBlur = 1 - smoothstep(0.22, 1.0, k);
  } else if (cycleTime < IRON_HOLD_END_SEC) {
    phase = "ironman";
    doomWeight = 0;
    ironWeight = 1;
    doomBlur = 1;
    ironBlur = 0;
  } else {
    phase = "transition-to-doom";
    const k = smoothstep(IRON_HOLD_END_SEC, CYCLE_DURATION_SEC, cycleTime);
    ironBlur = smoothstep(0.0, 0.85, k);
    ironWeight = 1 - smoothstep(0.15, 0.96, k);
    doomWeight = smoothstep(0.08, 0.92, k);
    doomBlur = 1 - smoothstep(0.22, 1.0, k);
  }

  // Smooth zoom-in / zoom-out breathing synchronized with each character's 7s visual arc
  const doomZoom = 1.06 + 0.07 * Math.sin((cycleTime / DOOM_HOLD_END_SEC) * Math.PI);
  const ironLocal = Math.max(0, cycleTime - TRANS_TO_IRON_END_SEC);
  const ironZoom = 1.05 + 0.075 * Math.sin((ironLocal / (IRON_HOLD_END_SEC - TRANS_TO_IRON_END_SEC)) * Math.PI);

  return {
    phase,
    doomWeight: Number(doomWeight.toFixed(3)),
    ironWeight: Number(ironWeight.toFixed(3)),
    doomBlur: Number(doomBlur.toFixed(3)),
    ironBlur: Number(ironBlur.toFixed(3)),
    doomZoom,
    ironZoom,
  };
}

function checkWebGLSupported(): boolean {
  if (typeof document === "undefined") return false;
  if (typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent)) {
    return false;
  }
  try {
    const probe = document.createElement("canvas");
    const gl =
      probe.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      probe.getContext("webgl", { failIfMajorPerformanceCaveat: false });
    return Boolean(gl);
  } catch {
    return false;
  }
}

function createSoftParticleTexture(three: typeof THREE): THREE.CanvasTexture {
  const size = 96;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d");
  if (ctx) {
    const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    grad.addColorStop(0, "rgba(255, 255, 255, 1)");
    grad.addColorStop(0.35, "rgba(255, 255, 255, 0.55)");
    grad.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
  }
  const tex = new three.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

const CHARACTER_VERTEX_SHADER = /* glsl */ `
  uniform sampler2D uDepthTex;
  uniform float uExtrude;
  uniform float uZoom;
  uniform vec2 uViewportAspect; // x = viewportW/viewportH, y = imageW/imageH
  uniform vec2 uFocalBias;

  varying vec2 vCoverUv;
  varying float vDepth;

  vec2 computeCoverUv(vec2 uv) {
    float vpAspect = uViewportAspect.x;
    float imgAspect = uViewportAspect.y;
    vec2 scaled = uv - 0.5;
    if (vpAspect < imgAspect) {
      // Portrait / narrow viewport: fit height cleanly, crop sides softly with character focal bias
      scaled.x *= (vpAspect / imgAspect);
      scaled.x += uFocalBias.x;
    } else if (vpAspect > imgAspect) {
      // Ultrawide: fit width cleanly
      scaled.y *= (imgAspect / vpAspect);
      scaled.y += uFocalBias.y;
    }
    scaled /= max(uZoom, 1.0);
    return scaled + 0.5;
  }

  void main() {
    vec2 coverUv = computeCoverUv(uv);
    vec2 safeUv = clamp(coverUv, vec2(0.01), vec2(0.99));
    float d = texture2D(uDepthTex, safeUv).r;
    vCoverUv = coverUv;
    vDepth = d;

    vec3 pos = position;
    // Gentle macro surface arc (avoiding sharp high-frequency vertex cliffs)
    pos.z += (d - 0.35) * uExtrude;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
  }
`;

const CHARACTER_FRAGMENT_SHADER = /* glsl */ `
  uniform sampler2D uColorTex;
  uniform sampler2D uDepthTex;
  uniform float uOpacity;
  uniform float uBlur;
  uniform vec2 uParallax;
  uniform vec3 uAtmosphereColor;
  uniform float uPulse;

  varying vec2 vCoverUv;
  varying float vDepth;

  vec4 sampleColorParallax(vec2 baseUv, float blurRadius) {
    vec2 safeBase = clamp(baseUv, vec2(0.015), vec2(0.985));
    float d = texture2D(uDepthTex, safeBase).r;
    // Foreground (high d) shifts stronger opposite distant background (low d)
    vec2 shiftedUv = clamp(safeBase + uParallax * (d - 0.42), vec2(0.008), vec2(0.992));

    if (blurRadius <= 0.0005) {
      return texture2D(uColorTex, shiftedUv);
    }

    // 9-tap circular optical Gaussian bokeh kernel for smooth cinematic crossfade transitions
    vec4 acc = texture2D(uColorTex, shiftedUv) * 0.22;
    vec2 r1 = vec2(blurRadius, blurRadius * 1.45);
    vec2 r2 = vec2(blurRadius * 2.05, blurRadius * 2.95);

    acc += texture2D(uColorTex, clamp(shiftedUv + vec2( r1.x,  0.0), vec2(0.005), vec2(0.995))) * 0.11;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2(-r1.x,  0.0), vec2(0.005), vec2(0.995))) * 0.11;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2( 0.0,  r1.y), vec2(0.005), vec2(0.995))) * 0.11;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2( 0.0, -r1.y), vec2(0.005), vec2(0.995))) * 0.11;

    acc += texture2D(uColorTex, clamp(shiftedUv + vec2( r2.x,  r2.y) * 0.7, vec2(0.005), vec2(0.995))) * 0.085;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2(-r2.x,  r2.y) * 0.7, vec2(0.005), vec2(0.995))) * 0.085;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2( r2.x, -r2.y) * 0.7, vec2(0.005), vec2(0.995))) * 0.085;
    acc += texture2D(uColorTex, clamp(shiftedUv + vec2(-r2.x, -r2.y) * 0.7, vec2(0.005), vec2(0.995))) * 0.085;

    return acc;
  }

  void main() {
    float blurRadius = uBlur * 0.022;
    vec4 texColor = sampleColorParallax(vCoverUv, blurRadius);

    // Subtle depth-based atmospheric mist and rim illumination
    float fgGlow = smoothstep(0.55, 0.96, vDepth);
    float bgMist = (1.0 - smoothstep(0.05, 0.52, vDepth));
    vec3 col = texColor.rgb;
    col += uAtmosphereColor * fgGlow * (0.045 + 0.035 * uPulse);
    col = mix(col, col + uAtmosphereColor * 0.07, bgMist * 0.25 * uPulse);

    // Subtle cinematic edge vignette preserving central Login Card contrast
    float centerDist = distance(vCoverUv, vec2(0.5));
    col *= (1.0 - smoothstep(0.45, 0.98, centerDist) * 0.28);

    gl_FragColor = vec4(col, uOpacity);
  }
`;

interface EmberParticle {
  x: number;
  y: number;
  z: number;
  speedX: number;
  speedY: number;
  phase: number;
}

/**
 * Exclusive Authentication Cinematic 2.5D/3D Three.js Background ("Doctor Doom -> Iron Man").
 * Uses the two exact supplied character images paired with AI-estimated depth maps,
 * 2.5D shader depth parallax + smooth 9-tap optical blur crossfade loop.
 * Strictly mounted ONLY on the three unauthenticated AuthPage flows (Sign In, Register,
 * Reset Password). Never mounted on Landing Page or authenticated Dashboard routes.
 */
export function LoginCinematicBackground() {
  const rootRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    }
    return false;
  });
  const [webglActive, setWebglActive] = useState<boolean>(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    setReducedMotion(mq.matches);
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  useEffect(() => {
    if (reducedMotion || !checkWebGLSupported()) {
      setWebglActive(false);
      return;
    }

    const canvas = canvasRef.current;
    if (!canvas) return;

    let disposed = false;
    let rafId = 0;
    let renderer: THREE.WebGLRenderer | null = null;
    const geometries: THREE.BufferGeometry[] = [];
    const materials: THREE.Material[] = [];
    const textures: THREE.Texture[] = [];

    let pointerTargetX = 0;
    let pointerTargetY = 0;
    let pointerCurrentX = 0;
    let pointerCurrentY = 0;

    const handlePointerMove = (e: PointerEvent) => {
      const w = window.innerWidth || 1;
      const h = window.innerHeight || 1;
      pointerTargetX = (e.clientX / w - 0.5) * 2;
      pointerTargetY = (e.clientY / h - 0.5) * 2;
    };

    const startScene = async () => {
      const three = await import("three");
      if (disposed || !canvasRef.current) return;

      try {
        renderer = new three.WebGLRenderer({
          canvas: canvasRef.current,
          antialias: true,
          alpha: false,
          powerPreference: "high-performance",
          failIfMajorPerformanceCaveat: false,
        });
      } catch {
        setWebglActive(false);
        return;
      }

      if (disposed) {
        renderer.dispose();
        return;
      }

      setWebglActive(true);

      const width = window.innerWidth || 1280;
      const height = window.innerHeight || 720;
      const vpAspect = width / Math.max(height, 1);

      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setSize(width, height, false);
      renderer.outputColorSpace = three.SRGBColorSpace;

      const scene = new three.Scene();
      scene.background = new three.Color(0x04070d);

      // Perspective camera sized so a full-bleed plane cleanly covers viewport with Z depth room
      const camera = new three.PerspectiveCamera(42, vpAspect, 0.1, 60);
      camera.position.set(0, 0, 10);

      const loader = new three.TextureLoader();
      const doomColorTex = loader.load(doomColorUrl);
      doomColorTex.colorSpace = three.SRGBColorSpace;
      const doomDepthTex = loader.load(doomDepthUrl);

      const ironColorTex = loader.load(ironColorUrl);
      ironColorTex.colorSpace = three.SRGBColorSpace;
      const ironDepthTex = loader.load(ironDepthUrl);

      const sparkTex = createSoftParticleTexture(three);
      textures.push(doomColorTex, doomDepthTex, ironColorTex, ironDepthTex, sparkTex);

      const computePlaneDims = (aspect: number) => {
        const dist = 10;
        const vFovRad = (42 * Math.PI) / 180;
        const visibleH = 2 * Math.tan(vFovRad / 2) * dist;
        const visibleW = visibleH * aspect;
        // Overscan by 10% so camera parallax never exposes frame edges
        return { w: visibleW * 1.12, h: visibleH * 1.12 };
      };

      const initDims = computePlaneDims(vpAspect);
      const planeGeo = new three.PlaneGeometry(1, 1, 84, 48);
      geometries.push(planeGeo);

      const doomUniforms = {
        uColorTex: { value: doomColorTex },
        uDepthTex: { value: doomDepthTex },
        uOpacity: { value: 1.0 },
        uBlur: { value: 0.0 },
        uExtrude: { value: 0.0 },
        uZoom: { value: 1.06 },
        uViewportAspect: { value: new three.Vector2(vpAspect, 16 / 9) },
        uFocalBias: { value: new three.Vector2(0.08, 0.0) },
        uParallax: { value: new three.Vector2(0, 0) },
        uAtmosphereColor: { value: new three.Vector3(0.14, 0.88, 0.44) },
        uPulse: { value: 0.5 },
      };

      const ironUniforms = {
        uColorTex: { value: ironColorTex },
        uDepthTex: { value: ironDepthTex },
        uOpacity: { value: 0.0 },
        uBlur: { value: 1.0 },
        uExtrude: { value: 0.0 },
        uZoom: { value: 1.05 },
        uViewportAspect: { value: new three.Vector2(vpAspect, 16 / 9) },
        uFocalBias: { value: new three.Vector2(-0.02, 0.0) },
        uParallax: { value: new three.Vector2(0, 0) },
        uAtmosphereColor: { value: new three.Vector3(0.98, 0.62, 0.16) },
        uPulse: { value: 0.5 },
      };

      const doomMat = new three.ShaderMaterial({
        uniforms: doomUniforms,
        vertexShader: CHARACTER_VERTEX_SHADER,
        fragmentShader: CHARACTER_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
      });

      const ironMat = new three.ShaderMaterial({
        uniforms: ironUniforms,
        vertexShader: CHARACTER_VERTEX_SHADER,
        fragmentShader: CHARACTER_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
      });
      materials.push(doomMat, ironMat);

      const doomMesh = new three.Mesh(planeGeo, doomMat);
      doomMesh.scale.set(initDims.w, initDims.h, 1);
      doomMesh.position.set(0, 0, 0);

      const ironMesh = new three.Mesh(planeGeo, ironMat);
      ironMesh.scale.set(initDims.w, initDims.h, 1);
      ironMesh.position.set(0, 0, -0.4);

      scene.add(ironMesh, doomMesh);

      // Atmospheric 3D Arcane / Ember Particles morphing between Doom (emerald) and Iron Man (gold/crimson)
      const isCompact = width < 768;
      const sparkCount = isCompact ? 65 : 130;
      const sparks: EmberParticle[] = [];
      const sparkPos = new Float32Array(sparkCount * 3);

      for (let i = 0; i < sparkCount; i++) {
        const sp: EmberParticle = {
          x: (Math.random() - 0.5) * initDims.w,
          y: (Math.random() - 0.5) * initDims.h,
          z: 0.8 + Math.random() * 4.5,
          speedX: (Math.random() - 0.2) * 0.45,
          speedY: 0.25 + Math.random() * 0.55,
          phase: Math.random() * Math.PI * 2,
        };
        sparks.push(sp);
        sparkPos[i * 3] = sp.x;
        sparkPos[i * 3 + 1] = sp.y;
        sparkPos[i * 3 + 2] = sp.z;
      }

      const sparkGeo = new three.BufferGeometry();
      const sparkPosAttr = new three.BufferAttribute(sparkPos, 3);
      sparkGeo.setAttribute("position", sparkPosAttr);
      const sparkMat = new three.PointsMaterial({
        size: 0.22,
        map: sparkTex,
        color: new three.Color(0x22c55e),
        transparent: true,
        opacity: 0.58,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(sparkGeo);
      materials.push(sparkMat);
      const sparkPoints = new three.Points(sparkGeo, sparkMat);
      scene.add(sparkPoints);

      const doomParticleColor = new three.Color(0x22c55e);
      const ironParticleColor = new three.Color(0xf59e0b);

      const handleResize = () => {
        if (!renderer || disposed) return;
        const nextW = window.innerWidth || 1280;
        const nextH = window.innerHeight || 720;
        const nextAspect = nextW / Math.max(nextH, 1);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
        renderer.setSize(nextW, nextH, false);
        camera.aspect = nextAspect;
        camera.updateProjectionMatrix();

        const nextDims = computePlaneDims(nextAspect);
        doomMesh.scale.set(nextDims.w, nextDims.h, 1);
        ironMesh.scale.set(nextDims.w, nextDims.h, 1);
        doomUniforms.uViewportAspect.value.x = nextAspect;
        ironUniforms.uViewportAspect.value.x = nextAspect;
      };

      window.addEventListener("resize", handleResize, { passive: true });
      window.addEventListener("pointermove", handlePointerMove, { passive: true });

      let lastNow = performance.now();
      let totalElapsed = 0;
      let renderedFrames = 0;

      const animate = (now: number) => {
        if (disposed || !renderer) return;
        rafId = window.requestAnimationFrame(animate);

        if (document.hidden) {
          lastNow = now;
          return;
        }

        const rawDelta = (now - lastNow) * 0.001;
        lastNow = now;
        const dt = Math.min(Math.max(rawDelta, 0.001), 0.05);
        totalElapsed += dt;

        pointerCurrentX += (pointerTargetX - pointerCurrentX) * 0.05;
        pointerCurrentY += (pointerTargetY - pointerCurrentY) * 0.05;

        const state = computeLoginCinematicState(totalElapsed);

        // Autonomous subtle orbital 3D camera sway + depth parallax even without mouse input
        const autoSwayX = Math.sin(totalElapsed * 0.42) * 0.28 + pointerCurrentX * 0.16;
        const autoSwayY = Math.cos(totalElapsed * 0.34) * 0.16 - pointerCurrentY * 0.1;
        camera.position.set(autoSwayX, autoSwayY, 10 + Math.sin(totalElapsed * 0.28) * 0.22);
        camera.lookAt(0, 0, 0);

        const px = Math.sin(totalElapsed * 0.48) * 0.014 + pointerCurrentX * 0.009;
        const py = Math.cos(totalElapsed * 0.39) * 0.009 - pointerCurrentY * 0.006;

        doomUniforms.uOpacity.value = state.doomWeight;
        doomUniforms.uBlur.value = state.doomBlur;
        doomUniforms.uZoom.value = state.doomZoom;
        doomUniforms.uParallax.value.set(px, py);
        doomUniforms.uPulse.value = 0.5 + 0.5 * Math.sin(totalElapsed * 2.1);

        ironUniforms.uOpacity.value = state.ironWeight;
        ironUniforms.uBlur.value = state.ironBlur;
        ironUniforms.uZoom.value = state.ironZoom;
        ironUniforms.uParallax.value.set(-px * 0.9, py * 0.9);
        ironUniforms.uPulse.value = 0.5 + 0.5 * Math.cos(totalElapsed * 1.9);

        // Subtle Z separation & gentle 3D perspective tilt during transitions
        doomMesh.position.z = (state.doomWeight - 1) * 1.1;
        doomMesh.rotation.y = Math.sin(totalElapsed * 0.35) * 0.025 + pointerCurrentX * 0.018;
        doomMesh.rotation.x = Math.cos(totalElapsed * 0.29) * 0.015 - pointerCurrentY * 0.012;

        ironMesh.position.z = (state.ironWeight - 1) * 1.1;
        ironMesh.rotation.y = Math.cos(totalElapsed * 0.32) * 0.025 + pointerCurrentX * 0.018;
        ironMesh.rotation.x = Math.sin(totalElapsed * 0.27) * 0.015 - pointerCurrentY * 0.012;

        // Keep rendering active character on top during crossfade
        doomMesh.visible = state.doomWeight > 0.005;
        ironMesh.visible = state.ironWeight > 0.005;
        doomMesh.renderOrder = state.doomWeight >= state.ironWeight ? 2 : 1;
        ironMesh.renderOrder = state.ironWeight > state.doomWeight ? 2 : 1;

        // Smoothly morph particle stream color & direction (Doom emerald wind <-> Iron Man rising embers)
        const ironBlend = state.ironWeight / Math.max(state.doomWeight + state.ironWeight, 0.001);
        sparkMat.color.lerpColors(doomParticleColor, ironParticleColor, ironBlend);

        const halfW = doomMesh.scale.x * 0.52;
        const halfH = doomMesh.scale.y * 0.52;
        for (let i = 0; i < sparks.length; i++) {
          const sp = sparks[i];
          const windDir = 1 - ironBlend * 2; // +right storm wind for Doom, gentle drift for Iron Man
          sp.x += (sp.speedX * windDir + Math.sin(totalElapsed + sp.phase) * 0.14) * dt;
          sp.y += (sp.speedY * (ironBlend * 1.35 - 0.55)) * dt;

          if (sp.x > halfW) sp.x = -halfW;
          if (sp.x < -halfW) sp.x = halfW;
          if (sp.y > halfH) sp.y = -halfH;
          if (sp.y < -halfH) sp.y = halfH;

          sparkPos[i * 3] = sp.x;
          sparkPos[i * 3 + 1] = sp.y;
          sparkPos[i * 3 + 2] = sp.z;
        }
        sparkPosAttr.needsUpdate = true;

        renderer.render(scene, camera);
        renderedFrames++;

        // Expose lightweight throttled transition/frame telemetry for deterministic QA
        if (rootRef.current && canvasRef.current) {
          rootRef.current.dataset.scenePhase = state.phase;
          rootRef.current.dataset.doomWeight = String(state.doomWeight);
          rootRef.current.dataset.ironWeight = String(state.ironWeight);
          rootRef.current.dataset.doomBlur = String(state.doomBlur);
          rootRef.current.dataset.ironBlur = String(state.ironBlur);
          if (renderedFrames === 1 || renderedFrames % 8 === 0) {
            canvasRef.current.dataset.renderedFrames = String(renderedFrames);
          }
        }
      };

      rafId = window.requestAnimationFrame(animate);
      return () => window.removeEventListener("resize", handleResize);
    };

    let cleanupResize: (() => void) | undefined;
    startScene().then((fn) => {
      cleanupResize = fn;
    });

    return () => {
      disposed = true;
      if (rafId) window.cancelAnimationFrame(rafId);
      cleanupResize?.();
      window.removeEventListener("pointermove", handlePointerMove);
      for (const g of geometries) g.dispose();
      for (const m of materials) m.dispose();
      for (const t of textures) t.dispose();
      if (renderer) renderer.dispose();
      setWebglActive(false);
    };
  }, [reducedMotion]);

  return (
    <div
      ref={rootRef}
      data-testid="login-cinematic-background"
      data-engine="three-2.5d-depth"
      data-webgl-active={String(webglActive)}
      data-reduced-motion={String(reducedMotion)}
      data-scene-phase="doom"
      data-doom-weight="1"
      data-iron-weight="0"
      data-doom-blur="0"
      data-iron-blur="1"
      data-characters="doctor-doom,iron-man"
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none bg-[#04070d]"
    >
      {/* Graceful Static Fallback when prefers-reduced-motion is active or WebGL is unsupported */}
      {!webglActive && (
        <img
          src={doomColorUrl}
          data-bg-asset="doom-login-fallback"
          alt=""
          className="absolute inset-0 h-full w-full object-cover opacity-80"
        />
      )}

      {/* Hidden/Preloaded reference bindings guaranteeing both character assets remain traceable */}
      <canvas
        ref={canvasRef}
        data-testid="login-3d-canvas"
        data-rendered-frames="0"
        className={`absolute inset-0 h-full w-full block transition-opacity duration-500 ${
          webglActive ? "opacity-100" : "opacity-0"
        }`}
      />

      {/* Contrast scrim keeping the central Login Card & inputs crisp while revealing Doom & Iron Man */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 50% 50%, rgba(4, 7, 13, 0.18) 0%, rgba(4, 7, 13, 0.12) 50%, rgba(4, 7, 13, 0.54) 100%)",
        }}
      />
    </div>
  );
}
