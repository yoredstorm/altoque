import { useEffect, useRef, type RefObject } from "react";
import * as THREE from "three";

export type SceneStatus = "idle" | "working" | "success" | "error";

type PulseSceneProps = {
  status: SceneStatus;
  anchorRef: RefObject<HTMLElement | null>;
};

const COLORS = {
  idle: 0xff3d6e,
  working: 0xff3d6e,
  success: 0x3dffb0,
  error: 0xffb020,
};

const CORE_RADIUS = 1.18;

const glowVertex = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const glowFragment = /* glsl */ `
  uniform vec3 uColor;
  uniform float uTime;
  uniform float uPulse;
  varying vec2 vUv;

  void main() {
    vec2 p = vUv - 0.5;
    float d = length(p);
    float core = smoothstep(0.48, 0.0, d);
    float halo = smoothstep(0.5, 0.12, d);
    float ripple = 0.08 * sin(d * 28.0 - uTime * 2.4);
    float alpha = (core * 0.55 + halo * 0.42 + ripple * halo) * uPulse;
    gl_FragColor = vec4(uColor, alpha);
  }
`;

export default function PulseScene({ status, anchorRef }: PulseSceneProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const statusRef = useRef(status);

  useEffect(() => {
    statusRef.current = status;
  }, [status]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !webglAvailable()) {
      return;
    }

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const mobile = window.innerWidth < 640;
    const lowEnd = mobile || (navigator.hardwareConcurrency || 8) <= 4;
    const armCount = 3;
    const galaxyCount = reduced ? 70 : mobile ? 220 : 520;
    const starCount = reduced ? 120 : lowEnd ? 260 : 780;
    const dustCount = reduced ? 50 : lowEnd ? 140 : 360;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 80);
    camera.position.set(0, 0, 7.4);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: !mobile,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      host.classList.add("pulse-fallback");
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, lowEnd ? 1.25 : 2));
    renderer.setClearColor(0x000000, 0);
    host.appendChild(renderer.domElement);

    const galaxy = new THREE.Group();
    scene.add(galaxy);

    const glowMaterial = new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: new THREE.Color(COLORS.idle) },
        uTime: { value: 0 },
        uPulse: { value: 1 },
      },
      vertexShader: glowVertex,
      fragmentShader: glowFragment,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const glow = new THREE.Mesh(new THREE.PlaneGeometry(5.4, 5.4), glowMaterial);
    galaxy.add(glow);

    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(CORE_RADIUS, 1),
      new THREE.MeshBasicMaterial({
        color: COLORS.idle,
        wireframe: true,
        transparent: true,
        opacity: 0.72,
      }),
    );
    galaxy.add(core);

    const innerGlow = new THREE.Mesh(
      new THREE.SphereGeometry(1.42, 28, 28),
      new THREE.MeshBasicMaterial({
        color: COLORS.idle,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }),
    );
    galaxy.add(innerGlow);

    const rings = [2.05, 2.62, 3.28].map((radius, index) => {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(radius, index === 1 ? 0.028 : 0.042, 12, 140),
        new THREE.MeshBasicMaterial({
          color: index === 1 ? 0xfff4ea : COLORS.idle,
          transparent: true,
          opacity: 0.88 - index * 0.12,
        }),
      );
      ring.rotation.x = Math.PI / 2.35 + index * 0.28;
      galaxy.add(ring);
      return ring;
    });

    const galaxyPositions = new Float32Array(galaxyCount * 3);
    const galaxyColors = new Float32Array(galaxyCount * 3);
    const idleColor = new THREE.Color(COLORS.idle);
    const cream = new THREE.Color(0xfff1e6);
    for (let i = 0; i < galaxyCount; i += 1) {
      const arm = i % armCount;
      const t = Math.random();
      const radius = 0.55 + t * 3.55;
      const spin = t * 4.6;
      const angle = spin + (arm * Math.PI * 2) / armCount + (Math.random() - 0.5) * 0.42;
      const lift = (Math.random() - 0.5) * (0.18 + t * 0.55);
      galaxyPositions[i * 3] = Math.cos(angle) * radius;
      galaxyPositions[i * 3 + 1] = lift;
      galaxyPositions[i * 3 + 2] = Math.sin(angle) * radius * 0.72;
      const mix = cream.clone().lerp(idleColor, 0.35 + t * 0.65);
      galaxyColors[i * 3] = mix.r;
      galaxyColors[i * 3 + 1] = mix.g;
      galaxyColors[i * 3 + 2] = mix.b;
    }
    const galaxyGeometry = new THREE.BufferGeometry();
    galaxyGeometry.setAttribute("position", new THREE.BufferAttribute(galaxyPositions, 3));
    galaxyGeometry.setAttribute("color", new THREE.BufferAttribute(galaxyColors, 3));
    const galaxyMaterial = new THREE.PointsMaterial({
      size: mobile ? 0.055 : 0.042,
      transparent: true,
      opacity: 0.95,
      vertexColors: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const galaxyDust = new THREE.Points(galaxyGeometry, galaxyMaterial);
    galaxy.add(galaxyDust);

    const starPositions = new Float32Array(starCount * 3);
    const starGeometry = new THREE.BufferGeometry();
    starGeometry.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
    const starMaterial = new THREE.PointsMaterial({
      color: 0xffe7f0,
      size: mobile ? 0.07 : 0.055,
      transparent: true,
      opacity: 0.95,
      depthWrite: false,
    });
    const stars = new THREE.Points(starGeometry, starMaterial);
    scene.add(stars);

    const dustPositions = new Float32Array(dustCount * 3);
    const dustColors = new Float32Array(dustCount * 3);
    const dustPink = new THREE.Color(COLORS.idle);
    const dustCream = new THREE.Color(0xfff4ea);
    for (let i = 0; i < dustCount; i += 1) {
      const mix = dustCream.clone().lerp(dustPink, 0.35 + Math.random() * 0.65);
      dustColors[i * 3] = mix.r;
      dustColors[i * 3 + 1] = mix.g;
      dustColors[i * 3 + 2] = mix.b;
    }
    const dustGeometry = new THREE.BufferGeometry();
    dustGeometry.setAttribute("position", new THREE.BufferAttribute(dustPositions, 3));
    dustGeometry.setAttribute("color", new THREE.BufferAttribute(dustColors, 3));
    const dustMaterial = new THREE.PointsMaterial({
      size: mobile ? 0.095 : 0.075,
      transparent: true,
      opacity: 0.92,
      vertexColors: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const fieldDust = new THREE.Points(dustGeometry, dustMaterial);
    scene.add(fieldDust);

    const pointer = { x: 0, y: 0 };
    const onPointerMove = (event: PointerEvent) => {
      pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
    };
    if (!reduced) {
      window.addEventListener("pointermove", onPointerMove, { passive: true });
    }

    const worldTarget = new THREE.Vector3();
    const ndc = new THREE.Vector3();

    const fillField = (positions: Float32Array, count: number, depth: number) => {
      const halfH =
        Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z * 1.15;
      const halfW = halfH * Math.max(camera.aspect, 0.6);
      for (let i = 0; i < count; i += 1) {
        positions[i * 3] = (Math.random() - 0.5) * halfW * 2;
        positions[i * 3 + 1] = (Math.random() - 0.5) * halfH * 2;
        positions[i * 3 + 2] = (Math.random() - 0.5) * depth;
      }
    };

    const resize = () => {
      const width = Math.max(host.clientWidth, 1);
      const height = Math.max(host.clientHeight, 1);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
      fillField(starPositions, starCount, 2.4);
      fillField(dustPositions, dustCount, 1.8);
      starGeometry.attributes.position.needsUpdate = true;
      dustGeometry.attributes.position.needsUpdate = true;
    };

    const alignGalaxy = () => {
      const canvas = renderer.domElement;
      const canvasRect = canvas.getBoundingClientRect();
      const anchor = anchorRef.current;
      if (!anchor || canvasRect.width < 2 || canvasRect.height < 2) {
        galaxy.position.set(0, 0, 0);
        galaxy.scale.setScalar(1);
        return;
      }

      const rect = anchor.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      camera.updateMatrixWorld();
      ndc.set(
        ((cx - canvasRect.left) / canvasRect.width) * 2 - 1,
        -(((cy - canvasRect.top) / canvasRect.height) * 2 - 1),
        0.5,
      );
      ndc.unproject(camera);
      const direction = ndc.sub(camera.position).normalize();
      const distance = (0 - camera.position.z) / direction.z;
      worldTarget.copy(camera.position).add(direction.multiplyScalar(distance));
      galaxy.position.copy(worldTarget);

      const visibleHeight =
        2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z;
      const worldPerPx = visibleHeight / canvasRect.height;
      const targetRadius = (rect.width / 2) * 1.18;
      const scale = Math.max((targetRadius * worldPerPx) / CORE_RADIUS, 0.35);
      galaxy.scale.setScalar(scale);
    };

    resize();
    const observer = new ResizeObserver(() => {
      resize();
      alignGalaxy();
    });
    observer.observe(host);
    window.addEventListener("resize", resize);

    let frame = 0;
    let visible = document.visibilityState === "visible";
    let contextLost = false;
    const clock = new THREE.Clock();
    const lookTarget = new THREE.Vector3();

    const onVisibility = () => {
      visible = document.visibilityState === "visible";
    };
    const onContextLost = (event: Event) => {
      event.preventDefault();
      contextLost = true;
    };
    document.addEventListener("visibilitychange", onVisibility);
    renderer.domElement.addEventListener("webglcontextlost", onContextLost);

    const tick = () => {
      frame = window.requestAnimationFrame(tick);
      if (!visible || contextLost) {
        return;
      }
      const elapsed = clock.getElapsedTime();
      const current = statusRef.current;
      const color = COLORS[current];
      const speed = reduced
        ? 0.04
        : current === "working"
          ? 1.45
          : current === "success"
            ? 0.78
            : 0.32;

      alignGalaxy();

      if (!reduced) {
        camera.position.x += (pointer.x * 0.28 - camera.position.x) * 0.04;
        camera.position.y += (-pointer.y * 0.18 - camera.position.y) * 0.04;
      }
      lookTarget.copy(galaxy.position);
      camera.lookAt(lookTarget);

      glowMaterial.uniforms.uColor.value.setHex(color);
      glowMaterial.uniforms.uTime.value = elapsed;
      glowMaterial.uniforms.uPulse.value =
        current === "working" ? 1.15 + Math.sin(elapsed * 6) * 0.18 : 1;

      (core.material as THREE.MeshBasicMaterial).color.setHex(color);
      (innerGlow.material as THREE.MeshBasicMaterial).color.setHex(color);
      rings.forEach((ring, index) => {
        (ring.material as THREE.MeshBasicMaterial).color.setHex(index === 1 ? 0xfff4ea : color);
        ring.rotation.z = elapsed * speed * (index % 2 === 0 ? 1 : -1);
        ring.rotation.y = Math.sin(elapsed * 0.45 + index) * 0.22;
      });

      core.rotation.y = elapsed * speed * 0.55;
      core.rotation.x = Math.sin(elapsed * 0.28) * 0.18;
      galaxyDust.rotation.y = elapsed * speed * 0.22;
      stars.rotation.y = elapsed * 0.012;
      fieldDust.rotation.y = elapsed * 0.02;
      fieldDust.rotation.x = Math.sin(elapsed * 0.08) * 0.04;

      const pulse = current === "working" ? 1 + Math.sin(elapsed * 6) * 0.05 : 1;
      core.scale.setScalar(pulse);
      innerGlow.scale.setScalar(pulse * 1.04);
      renderer.render(scene, camera);
    };
    tick();

    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("visibilitychange", onVisibility);
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
      galaxyGeometry.dispose();
      galaxyMaterial.dispose();
      starGeometry.dispose();
      starMaterial.dispose();
      dustGeometry.dispose();
      dustMaterial.dispose();
      glow.geometry.dispose();
      glowMaterial.dispose();
      rings.forEach((ring) => {
        ring.geometry.dispose();
        (ring.material as THREE.Material).dispose();
      });
      core.geometry.dispose();
      (core.material as THREE.Material).dispose();
      innerGlow.geometry.dispose();
      (innerGlow.material as THREE.Material).dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [anchorRef]);

  return <div ref={hostRef} className="pulse-scene pointer-events-none absolute inset-0" aria-hidden="true" />;
}

function webglAvailable(): boolean {
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl") || canvas.getContext("experimental-webgl");
    const lose = gl && "getExtension" in gl ? gl.getExtension("WEBGL_lose_context") : null;
    lose?.loseContext();
    return Boolean(gl);
  } catch {
    return false;
  }
}
