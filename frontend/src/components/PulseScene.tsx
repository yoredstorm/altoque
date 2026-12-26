import { useEffect, useRef } from "react";
import * as THREE from "three";

export type SceneStatus = "idle" | "working" | "success" | "error";

type PulseSceneProps = {
  status: SceneStatus;
};

const COLORS = {
  idle: 0xff3d6e,
  working: 0xff3d6e,
  success: 0x3dffb0,
  error: 0xffb020,
};

export default function PulseScene({ status }: PulseSceneProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const statusRef = useRef(status);
  statusRef.current = status;

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !webglAvailable()) {
      return;
    }

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const mobile = window.innerWidth < 640;
    const particleCount = reduced ? 40 : mobile ? 90 : 220;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 100);
    camera.position.z = 6.1;

    const renderer = new THREE.WebGLRenderer({ antialias: !mobile, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, mobile ? 1.5 : 2));
    renderer.setClearColor(0x000000, 0);
    host.appendChild(renderer.domElement);

    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(1.15, 1),
      new THREE.MeshBasicMaterial({
        color: COLORS.idle,
        wireframe: true,
        transparent: true,
        opacity: 0.55,
      }),
    );
    scene.add(core);

    const glow = new THREE.Mesh(
      new THREE.SphereGeometry(1.55, 24, 24),
      new THREE.MeshBasicMaterial({
        color: COLORS.idle,
        transparent: true,
        opacity: 0.28,
      }),
    );
    scene.add(glow);

    const rings = [2.1, 2.7, 3.35].map((radius, index) => {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(radius, 0.055, 16, 120),
        new THREE.MeshBasicMaterial({
          color: index === 1 ? 0xf6f1ea : COLORS.idle,
          transparent: true,
          opacity: 0.72 - index * 0.1,
        }),
      );
      ring.rotation.x = Math.PI / 2.4 + index * 0.35;
      scene.add(ring);
      return ring;
    });

    const positions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i += 1) {
      const radius = 2.4 + Math.random() * 3.4;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      positions[i * 3] = radius * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
      positions[i * 3 + 2] = radius * Math.cos(phi);
    }
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particles = new THREE.Points(
      particleGeometry,
      new THREE.PointsMaterial({
        color: COLORS.idle,
        size: mobile ? 0.07 : 0.055,
        transparent: true,
        opacity: 0.95,
      }),
    );
    scene.add(particles);

    const resize = () => {
      const width = Math.max(host.clientWidth, window.innerWidth, 1);
      const height = Math.max(host.clientHeight, window.innerHeight, 1);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    window.addEventListener("resize", resize);

    let frame = 0;
    const clock = new THREE.Clock();

    const tick = () => {
      frame = window.requestAnimationFrame(tick);
      const elapsed = clock.getElapsedTime();
      const current = statusRef.current;
      const color = COLORS[current];
      const speed = reduced ? 0.05 : current === "working" ? 1.35 : current === "success" ? 0.7 : 0.28;

      (core.material as THREE.MeshBasicMaterial).color.setHex(color);
      (glow.material as THREE.MeshBasicMaterial).color.setHex(color);
      (particles.material as THREE.PointsMaterial).color.setHex(color);
      rings.forEach((ring, index) => {
        (ring.material as THREE.MeshBasicMaterial).color.setHex(index === 1 ? 0xf6f1ea : color);
        ring.rotation.z = elapsed * speed * (index % 2 === 0 ? 1 : -1);
        ring.rotation.y = Math.sin(elapsed * 0.4 + index) * 0.25;
      });

      core.rotation.y = elapsed * speed * 0.6;
      core.rotation.x = Math.sin(elapsed * 0.3) * 0.2;
      particles.rotation.y = elapsed * speed * 0.25;

      const pulse = current === "working" ? 1 + Math.sin(elapsed * 6) * 0.06 : 1;
      core.scale.setScalar(pulse);
      glow.scale.setScalar(pulse * 1.05);
      renderer.render(scene, camera);
    };
    tick();

    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", resize);
      particleGeometry.dispose();
      (particles.material as THREE.Material).dispose();
      rings.forEach((ring) => {
        ring.geometry.dispose();
        (ring.material as THREE.Material).dispose();
      });
      core.geometry.dispose();
      (core.material as THREE.Material).dispose();
      glow.geometry.dispose();
      (glow.material as THREE.Material).dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div ref={hostRef} className="pulse-scene pointer-events-none absolute inset-0" aria-hidden="true" />;
}

function webglAvailable(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl") || canvas.getContext("experimental-webgl"));
  } catch {
    return false;
  }
}
