import React, { useEffect, useRef, useState } from "react";
import type * as THREE from "three";
import cosmosBackdropUrl from "@/assets/ai-sentinel-cosmos-backdrop.webp";
import shieldCoreUrl from "@/assets/ai-sentinel-shield-core.webp";
import fallbackShieldUrl from "@/assets/auth-shield-bg.webp";

interface NeuralNode3D {
  x: number;
  y: number;
  z: number;
  vx: number;
  vy: number;
  vz: number;
  orbitAngle: number;
  orbitSpeed: number;
}

interface StreamParticle3D {
  x: number;
  yBase: number;
  z: number;
  speed: number;
  phase: number;
  amp: number;
}

function createGlowDiscTexture(three: typeof THREE, innerColor: string, midColor: string): THREE.CanvasTexture {
  const size = 128;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d");
  if (ctx) {
    const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    grad.addColorStop(0, innerColor);
    grad.addColorStop(0.32, midColor);
    grad.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
  }
  const tex = new three.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

function createHexFloorTexture(three: typeof THREE): THREE.CanvasTexture {
  const size = 512;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "rgba(3, 7, 18, 0)";
    ctx.clearRect(0, 0, size, size);

    const r = 32;
    const dx = r * 1.5;
    const dy = r * Math.sqrt(3);

    ctx.lineWidth = 1.6;
    for (let row = -1; row * dy < size + dy; row++) {
      for (let col = -1; col * dx < size + dx; col++) {
        const cx = col * dx;
        const cy = row * dy + (col % 2 === 0 ? 0 : dy / 2);
        const accent = (row + col) % 7 === 0;
        ctx.strokeStyle = accent
          ? "rgba(34, 211, 238, 0.34)"
          : "rgba(59, 130, 246, 0.16)";
        ctx.beginPath();
        for (let k = 0; k < 6; k++) {
          const angle = (Math.PI / 3) * k;
          const px = cx + (r - 2) * Math.cos(angle);
          const py = cy + (r - 2) * Math.sin(angle);
          if (k === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.closePath();
        ctx.stroke();

        if (accent) {
          ctx.fillStyle = "rgba(6, 182, 212, 0.08)";
          ctx.fill();
        }
      }
    }
  }
  const tex = new three.CanvasTexture(c);
  tex.wrapS = three.RepeatWrapping;
  tex.wrapT = three.RepeatWrapping;
  tex.repeat.set(9, 9);
  tex.needsUpdate = true;
  return tex;
}

function checkWebGLAvailable(): boolean {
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

/**
 * Unified Three.js 3D Animated Background ("Sentinel Cyber-Core Observatory") strictly for
 * authenticated DashboardLayout routes.
 * Incorporates AI-transformed reference textures (holographic shield core + cyber-neural cosmos),
 * true 3D depth parallax, continuous autonomous camera motion, counter-rotating gyroscopic telemetry
 * rings, scrolling 3D procedural hex floor, 3D volumetric neural synapses, and depth particle waves.
 * Strictly excluded from Login (/auth), Registration (/auth?mode=register), and Landing (/).
 */
export function AuthenticatedBackground() {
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
    if (reducedMotion) {
      setWebglActive(false);
      return;
    }
    if (!checkWebGLAvailable()) {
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

    const startThreeScene = async () => {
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
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setSize(width, height, false);
      renderer.outputColorSpace = three.SRGBColorSpace;
      renderer.toneMapping = three.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.08;

      const scene = new three.Scene();
      scene.background = new three.Color(0x030712);
      scene.fog = new three.FogExp2(0x030712, 0.036);

      const camera = new three.PerspectiveCamera(46, width / Math.max(height, 1), 0.1, 100);
      camera.position.set(0, 0.5, 11.4);

      const loader = new three.TextureLoader();
      const cosmosTex = loader.load(cosmosBackdropUrl);
      cosmosTex.colorSpace = three.SRGBColorSpace;
      const shieldTex = loader.load(shieldCoreUrl);
      shieldTex.colorSpace = three.SRGBColorSpace;
      const glowTex = createGlowDiscTexture(
        three,
        "rgba(103, 232, 249, 0.95)",
        "rgba(6, 182, 212, 0.35)"
      );
      const particleTex = createGlowDiscTexture(
        three,
        "rgba(224, 242, 254, 1)",
        "rgba(34, 211, 238, 0.45)"
      );
      const hexFloorTex = createHexFloorTexture(three);
      textures.push(cosmosTex, shieldTex, glowTex, particleTex, hexFloorTex);

      // 1. Deep AI-Transformed Cyber-Neural Cosmos Backdrop Plane
      const cosmosGeo = new three.PlaneGeometry(42, 23.6, 18, 10);
      const cosmosMat = new three.MeshBasicMaterial({
        map: cosmosTex,
        transparent: true,
        opacity: 0.78,
        depthWrite: false,
      });
      geometries.push(cosmosGeo);
      materials.push(cosmosMat);
      const cosmosMesh = new three.Mesh(cosmosGeo, cosmosMat);
      cosmosMesh.position.set(0, 0.3, -15.5);
      scene.add(cosmosMesh);

      // 2. Real 3D Procedural Scrolling Hexagonal Cyber Floor
      const floorGeo = new three.PlaneGeometry(48, 48, 24, 24);
      const floorMat = new three.MeshBasicMaterial({
        map: hexFloorTex,
        transparent: true,
        opacity: 0.86,
        blending: three.AdditiveBlending,
        depthWrite: false,
        side: three.DoubleSide,
      });
      geometries.push(floorGeo);
      materials.push(floorMat);
      const floorMesh = new three.Mesh(floorGeo, floorMat);
      floorMesh.rotation.x = -Math.PI / 2;
      floorMesh.position.set(0, -3.35, -3.5);
      scene.add(floorMesh);

      // 3. Central Holographic AI Shield Monolith + Counter-Rotating Gyroscopic Telemetry Rings
      const shieldGroup = new three.Group();
      shieldGroup.position.set(width >= 1024 ? 0.65 : 0, 0.15, -1.2);
      scene.add(shieldGroup);

      // Volumetric pulsing core halo behind shield
      const haloGeo = new three.PlaneGeometry(8.2, 8.2);
      const haloMat = new three.MeshBasicMaterial({
        map: glowTex,
        transparent: true,
        opacity: 0.42,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(haloGeo);
      materials.push(haloMat);
      const haloMesh = new three.Mesh(haloGeo, haloMat);
      haloMesh.position.set(0, 0, -0.8);
      shieldGroup.add(haloMesh);

      // Three depth-separated holographic slices of the AI-transformed shield for real 3D parallax
      const shieldPlaneGeo = new three.PlaneGeometry(5.1, 5.1);
      geometries.push(shieldPlaneGeo);

      const backEchoMat = new three.MeshBasicMaterial({
        map: shieldTex,
        transparent: true,
        opacity: 0.25,
        color: 0x06b6d4,
        blending: three.AdditiveBlending,
        depthWrite: false,
        side: three.DoubleSide,
      });
      const coreShieldMat = new three.MeshBasicMaterial({
        map: shieldTex,
        transparent: true,
        opacity: 0.94,
        blending: three.AdditiveBlending,
        depthWrite: false,
        side: three.DoubleSide,
      });
      const frontEchoMat = new three.MeshBasicMaterial({
        map: shieldTex,
        transparent: true,
        opacity: 0.2,
        color: 0x67e8f9,
        blending: three.AdditiveBlending,
        depthWrite: false,
        side: three.DoubleSide,
      });
      materials.push(backEchoMat, coreShieldMat, frontEchoMat);

      const shieldBackMesh = new three.Mesh(shieldPlaneGeo, backEchoMat);
      shieldBackMesh.position.z = -0.34;
      shieldBackMesh.scale.setScalar(1.07);

      const shieldCoreMesh = new three.Mesh(shieldPlaneGeo, coreShieldMat);
      shieldCoreMesh.position.z = 0;

      const shieldFrontMesh = new three.Mesh(shieldPlaneGeo, frontEchoMat);
      shieldFrontMesh.position.z = 0.26;
      shieldFrontMesh.scale.setScalar(0.95);

      shieldGroup.add(shieldBackMesh, shieldCoreMesh, shieldFrontMesh);

      // Outer gyroscopic torus ring
      const outerRingGeo = new three.TorusGeometry(3.85, 0.022, 12, 96);
      const outerRingMat = new three.MeshBasicMaterial({
        color: 0x22d3ee,
        transparent: true,
        opacity: 0.45,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(outerRingGeo);
      materials.push(outerRingMat);
      const outerRing = new three.Mesh(outerRingGeo, outerRingMat);
      outerRing.rotation.set(1.16, 0.25, 0.35);
      shieldGroup.add(outerRing);

      // Mid counter-rotating ring
      const midRingGeo = new three.TorusGeometry(3.15, 0.018, 10, 84);
      const midRingMat = new three.MeshBasicMaterial({
        color: 0x3b82f6,
        transparent: true,
        opacity: 0.52,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(midRingGeo);
      materials.push(midRingMat);
      const midRing = new three.Mesh(midRingGeo, midRingMat);
      midRing.rotation.set(-0.88, 0.42, -0.2);
      shieldGroup.add(midRing);

      // Inner equatorial orbit ring with 6 glowing Sentinel octahedron probes
      const probeRingGroup = new three.Group();
      probeRingGroup.rotation.set(0.32, 0.15, 0);
      shieldGroup.add(probeRingGroup);

      const innerRingGeo = new three.TorusGeometry(2.55, 0.013, 8, 72);
      const innerRingMat = new three.MeshBasicMaterial({
        color: 0x67e8f9,
        transparent: true,
        opacity: 0.4,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      const probeGeo = new three.OctahedronGeometry(0.085, 0);
      const probeMat = new three.MeshBasicMaterial({
        color: 0xa5f3fc,
        wireframe: true,
        transparent: true,
        opacity: 0.85,
        blending: three.AdditiveBlending,
      });
      geometries.push(innerRingGeo, probeGeo);
      materials.push(innerRingMat, probeMat);

      const innerRing = new three.Mesh(innerRingGeo, innerRingMat);
      probeRingGroup.add(innerRing);

      const probes: THREE.Mesh[] = [];
      for (let i = 0; i < 6; i++) {
        const angle = (i / 6) * Math.PI * 2;
        const probe = new three.Mesh(probeGeo, probeMat);
        probe.position.set(Math.cos(angle) * 2.55, Math.sin(angle) * 2.55, 0);
        probeRingGroup.add(probe);
        probes.push(probe);
      }

      // 4. True 3D Volumetric Neural Synapse Network (Points + Dynamic LineSegments)
      const isCompact = width < 768;
      const neuralCount = isCompact ? 24 : 42;
      const neuralNodes: NeuralNode3D[] = [];
      const neuralPositions = new Float32Array(neuralCount * 3);

      for (let i = 0; i < neuralCount; i++) {
        const angle = Math.random() * Math.PI * 2;
        const radius = 3.2 + Math.random() * 6.5;
        const node: NeuralNode3D = {
          x: Math.cos(angle) * radius,
          y: (Math.random() - 0.5) * 7.2,
          z: -6.5 + Math.random() * 9.5,
          vx: (Math.random() - 0.5) * 0.32,
          vy: (Math.random() - 0.5) * 0.24,
          vz: (Math.random() - 0.5) * 0.24,
          orbitAngle: angle,
          orbitSpeed: (0.04 + Math.random() * 0.06) * (i % 2 === 0 ? 1 : -1),
        };
        neuralNodes.push(node);
        neuralPositions[i * 3] = node.x;
        neuralPositions[i * 3 + 1] = node.y;
        neuralPositions[i * 3 + 2] = node.z;
      }

      const neuralPointsGeo = new three.BufferGeometry();
      const neuralPosAttr = new three.BufferAttribute(neuralPositions, 3);
      neuralPointsGeo.setAttribute("position", neuralPosAttr);
      const neuralPointsMat = new three.PointsMaterial({
        size: 0.26,
        map: particleTex,
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.85,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(neuralPointsGeo);
      materials.push(neuralPointsMat);
      const neuralPoints = new three.Points(neuralPointsGeo, neuralPointsMat);
      scene.add(neuralPoints);

      const maxSegments = (neuralCount * (neuralCount - 1)) / 2;
      const linePositions = new Float32Array(maxSegments * 6);
      const lineColors = new Float32Array(maxSegments * 6);
      const lineGeo = new three.BufferGeometry();
      const linePosAttr = new three.BufferAttribute(linePositions, 3);
      const lineColAttr = new three.BufferAttribute(lineColors, 3);
      lineGeo.setAttribute("position", linePosAttr);
      lineGeo.setAttribute("color", lineColAttr);
      lineGeo.setDrawRange(0, 0);

      const lineMat = new three.LineBasicMaterial({
        vertexColors: true,
        transparent: true,
        opacity: 0.52,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(lineGeo);
      materials.push(lineMat);
      const neuralLines = new three.LineSegments(lineGeo, lineMat);
      scene.add(neuralLines);

      // 5. Flowing 3D Depth-Layered Cyber Particle Wave Stream
      const streamCount = isCompact ? 110 : 220;
      const streamParticles: StreamParticle3D[] = [];
      const streamPositions = new Float32Array(streamCount * 3);

      for (let i = 0; i < streamCount; i++) {
        const sp: StreamParticle3D = {
          x: (Math.random() - 0.5) * 26,
          yBase: (Math.random() - 0.5) * 4.4 - 0.2,
          z: -9.5 + Math.random() * 13.0,
          speed: 0.55 + Math.random() * 1.15,
          phase: Math.random() * Math.PI * 2,
          amp: 0.45 + Math.random() * 0.95,
        };
        streamParticles.push(sp);
        streamPositions[i * 3] = sp.x;
        streamPositions[i * 3 + 1] = sp.yBase;
        streamPositions[i * 3 + 2] = sp.z;
      }

      const streamGeo = new three.BufferGeometry();
      const streamPosAttr = new three.BufferAttribute(streamPositions, 3);
      streamGeo.setAttribute("position", streamPosAttr);
      const streamMat = new three.PointsMaterial({
        size: 0.16,
        map: particleTex,
        color: 0x67e8f9,
        transparent: true,
        opacity: 0.72,
        blending: three.AdditiveBlending,
        depthWrite: false,
      });
      geometries.push(streamGeo);
      materials.push(streamMat);
      const streamPoints = new three.Points(streamGeo, streamMat);
      scene.add(streamPoints);

      const handleResize = () => {
        if (!renderer || disposed) return;
        const nextW = window.innerWidth || 1280;
        const nextH = window.innerHeight || 720;
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
        renderer.setSize(nextW, nextH, false);
        camera.aspect = nextW / Math.max(nextH, 1);
        camera.updateProjectionMatrix();
        shieldGroup.position.x = nextW >= 1024 ? 0.65 : 0;
      };

      window.addEventListener("resize", handleResize, { passive: true });
      window.addEventListener("pointermove", handlePointerMove, { passive: true });

      let lastNow = performance.now();
      let elapsed = 0;
      let renderedFrames = 0;
      const linkDist = isCompact ? 3.5 : 3.9;
      const linkDistSq = linkDist * linkDist;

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
        elapsed += dt;

        // Smoothly damp pointer contribution without requiring pointer movement
        pointerCurrentX += (pointerTargetX - pointerCurrentX) * 0.05;
        pointerCurrentY += (pointerTargetY - pointerCurrentY) * 0.05;

        // Continuous autonomous cinematic camera orbital drift
        const autoCamX = Math.sin(elapsed * 0.24) * 1.15;
        const autoCamY = 0.45 + Math.cos(elapsed * 0.19) * 0.38;
        const autoCamZ = 11.4 + Math.sin(elapsed * 0.15) * 0.75;
        camera.position.set(
          autoCamX + pointerCurrentX * 0.85,
          autoCamY - pointerCurrentY * 0.55,
          autoCamZ
        );
        camera.lookAt(width >= 1024 ? 0.45 : 0, 0.05, -1.6);

        // Backdrop subtle breathing
        cosmosMesh.position.x = Math.sin(elapsed * 0.14) * 0.45;
        cosmosMesh.position.y = 0.3 + Math.cos(elapsed * 0.11) * 0.22;
        cosmosMesh.rotation.z = Math.sin(elapsed * 0.08) * 0.015;

        // Continuous scrolling 3D procedural hex floor
        hexFloorTex.offset.y -= dt * 0.15;
        floorMesh.position.y = -3.35 + Math.sin(elapsed * 0.5) * 0.05;

        // Holographic Shield levitation, gimbal motion & depth pulsation
        shieldGroup.position.y = 0.15 + Math.sin(elapsed * 0.9) * 0.22;
        shieldGroup.rotation.y = Math.sin(elapsed * 0.42) * 0.26 + pointerCurrentX * 0.12;
        shieldGroup.rotation.x = Math.cos(elapsed * 0.33) * 0.07 - pointerCurrentY * 0.07;

        const pulse = 0.86 + 0.14 * Math.sin(elapsed * 1.5);
        haloMat.opacity = 0.34 + 0.14 * Math.sin(elapsed * 1.2);
        haloMesh.scale.setScalar(0.95 + 0.08 * Math.sin(elapsed * 1.2));
        coreShieldMat.opacity = 0.84 + 0.12 * pulse;
        shieldFrontMesh.position.z = 0.24 + Math.sin(elapsed * 1.1) * 0.06;
        shieldBackMesh.position.z = -0.34 - Math.cos(elapsed * 1.1) * 0.06;

        // Counter-rotating 3D telemetry rings & probe orbit
        outerRing.rotation.z += dt * 0.26;
        outerRing.rotation.y += dt * 0.14;
        midRing.rotation.z -= dt * 0.34;
        midRing.rotation.x += dt * 0.12;
        probeRingGroup.rotation.z += dt * 0.44;
        probeRingGroup.rotation.y = Math.sin(elapsed * 0.38) * 0.28;
        for (let i = 0; i < probes.length; i++) {
          probes[i].rotation.x += dt * 1.4;
          probes[i].rotation.y += dt * 1.1;
        }

        // 3D Neural Synapse Nodes & Dynamic Edge Rebuilding
        for (let i = 0; i < neuralNodes.length; i++) {
          const n = neuralNodes[i];
          const cosA = Math.cos(n.orbitSpeed * dt);
          const sinA = Math.sin(n.orbitSpeed * dt);
          const nx = n.x * cosA - n.z * sinA + n.vx * dt;
          const nz = n.x * sinA + n.z * cosA + n.vz * dt;
          n.x = nx;
          n.z = nz;
          n.y += n.vy * dt;

          if (n.y > 4.2 || n.y < -3.0) n.vy *= -1;
          if (n.z > 3.6 || n.z < -8.0) n.vz *= -1;

          neuralPositions[i * 3] = n.x;
          neuralPositions[i * 3 + 1] = n.y;
          neuralPositions[i * 3 + 2] = n.z;
        }
        neuralPosAttr.needsUpdate = true;

        let lineIdx = 0;
        for (let i = 0; i < neuralNodes.length; i++) {
          const a = neuralNodes[i];
          for (let j = i + 1; j < neuralNodes.length; j++) {
            const b = neuralNodes[j];
            const dx = a.x - b.x;
            const dy = a.y - b.y;
            const dz = a.z - b.z;
            const dSq = dx * dx + dy * dy + dz * dz;
            if (dSq < linkDistSq) {
              const strength = 1 - Math.sqrt(dSq) / linkDist;
              const base = lineIdx * 6;
              linePositions[base] = a.x;
              linePositions[base + 1] = a.y;
              linePositions[base + 2] = a.z;
              linePositions[base + 3] = b.x;
              linePositions[base + 4] = b.y;
              linePositions[base + 5] = b.z;

              // Cyan -> cobalt neural energy tint scaled by proximity
              const rC = 0.08 * strength;
              const gC = 0.72 * strength;
              const bC = 0.96 * strength;
              lineColors[base] = rC;
              lineColors[base + 1] = gC;
              lineColors[base + 2] = bC;
              lineColors[base + 3] = rC * 0.6;
              lineColors[base + 4] = gC * 0.75;
              lineColors[base + 5] = bC;

              lineIdx++;
            }
          }
        }
        lineGeo.setDrawRange(0, lineIdx * 2);
        linePosAttr.needsUpdate = true;
        lineColAttr.needsUpdate = true;

        // 3D Depth Particle Stream Waves
        for (let i = 0; i < streamParticles.length; i++) {
          const sp = streamParticles[i];
          sp.x += sp.speed * dt;
          if (sp.x > 13.5) sp.x = -13.5;
          const waveY = sp.yBase + Math.sin(sp.x * 0.45 + elapsed * 1.1 + sp.phase) * sp.amp;
          streamPositions[i * 3] = sp.x;
          streamPositions[i * 3 + 1] = waveY;
          streamPositions[i * 3 + 2] = sp.z + Math.cos(sp.x * 0.3 + sp.phase) * 0.45;
        }
        streamPosAttr.needsUpdate = true;

        renderer.render(scene, camera);
        renderedFrames++;
        if (canvasRef.current && (renderedFrames === 1 || renderedFrames % 10 === 0)) {
          canvasRef.current.dataset.renderedFrames = String(renderedFrames);
        }
      };

      rafId = window.requestAnimationFrame(animate);

      return () => {
        window.removeEventListener("resize", handleResize);
      };
    };

    let cleanupResize: (() => void) | undefined;
    startThreeScene().then((fn) => {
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
      if (renderer) {
        renderer.dispose();
      }
      setWebglActive(false);
    };
  }, [reducedMotion]);

  return (
    <div
      data-testid="authenticated-3d-background"
      data-engine="three-webgl"
      data-webgl-active={String(webglActive)}
      data-reduced-motion={String(reducedMotion)}
      data-ai-assets="ai-sentinel-shield-core,ai-sentinel-cosmos-backdrop"
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none bg-[#030712]"
    >
      {/* Static / Reduced-Motion / Non-WebGL Layered AI Fallback */}
      {!webglActive && (
        <div className="absolute inset-0 flex items-center justify-center">
          <img
            src={cosmosBackdropUrl}
            data-bg-asset="ai-cosmos-fallback"
            alt=""
            className="absolute inset-0 h-full w-full object-cover opacity-75"
          />
          <img
            src={shieldCoreUrl || fallbackShieldUrl}
            data-bg-asset="auth-shield"
            alt=""
            className="relative h-[68vh] max-h-[540px] w-auto object-contain opacity-70 mix-blend-screen"
          />
        </div>
      )}

      {/* Three.js WebGL 3D Scene Canvas */}
      <canvas
        ref={canvasRef}
        data-testid="sentinel-3d-canvas"
        data-rendered-frames="0"
        className={`absolute inset-0 h-full w-full block transition-opacity duration-700 ${
          webglActive ? "opacity-100" : "opacity-0"
        }`}
      />

      {/* Calibrated Radial Readability Scrim keeping cards, charts, and code editors sharp */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 56% 48%, rgba(3, 7, 18, 0.14) 0%, rgba(3, 7, 18, 0.44) 60%, rgba(3, 7, 18, 0.80) 100%)",
        }}
      />
    </div>
  );
}
