import { useEffect, useRef } from 'react';
import type { BotState } from '../types/ultron';

interface UltronBotCore3DProps {
  botState?: BotState;
  variant?: 'fullscreen' | 'compact';
  anchorRef?: React.RefObject<HTMLDivElement | null>;
  className?: string;
}

interface SpherePoint {
  x: number;
  y: number;
  z: number;
  size: number;
  bright: boolean;
}

interface CircuitArc {
  tiltX: number;
  tiltY: number;
  radius: number;
  start: number;
  span: number;
  speed: number;
  width: number;
}

interface RadialSpoke {
  x: number;
  y: number;
  z: number;
  len: number;
}

function rotate3D(x: number, y: number, z: number, ax: number, ay: number) {
  const cosY = Math.cos(ay);
  const sinY = Math.sin(ay);
  const x1 = x * cosY - z * sinY;
  const z1 = x * sinY + z * cosY;
  const cosX = Math.cos(ax);
  const sinX = Math.sin(ax);
  const y2 = y * cosX - z1 * sinX;
  const z2 = y * sinX + z1 * cosX;
  return { x: x1, y: y2, z: z2 };
}

export function UltronBotCore3D({
  botState = 'idle',
  variant = 'compact',
  anchorRef,
  className = '',
}: UltronBotCore3DProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<BotState>(botState);

  useEffect(() => {
    stateRef.current = botState;
  }, [botState]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const isFullscreen = variant === 'fullscreen';
    let W = isFullscreen ? window.innerWidth : 300;
    let H = isFullscreen ? window.innerHeight : 250;

    const resize = () => {
      if (isFullscreen) {
        W = canvas.width = window.innerWidth;
        H = canvas.height = window.innerHeight;
      } else {
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const cw = canvas.clientWidth || 280;
        const ch = canvas.clientHeight || 240;
        W = cw;
        H = ch;
        canvas.width = Math.round(cw * dpr);
        canvas.height = Math.round(ch * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
    };
    resize();
    window.addEventListener('resize', resize);

    // Deterministic Fibonacci sphere neural nodes
    const N = isFullscreen ? 460 : 320;
    const points: SpherePoint[] = [];
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const theta = goldenAngle * i;
      points.push({
        x: Math.cos(theta) * r,
        y,
        z: Math.sin(theta) * r,
        size: i % 9 === 0 ? 2.8 : i % 3 === 0 ? 1.8 : 1.1,
        bright: i % 4 === 0,
      });
    }

    // 3D circuit arc segments
    const arcCount = isFullscreen ? 72 : 48;
    const arcs: CircuitArc[] = [];
    for (let i = 0; i < arcCount; i++) {
      const s1 = ((i * 1931 + 17) % 1000) / 1000;
      const s2 = ((i * 3571 + 43) % 1000) / 1000;
      const s3 = ((i * 5119 + 91) % 1000) / 1000;
      arcs.push({
        tiltX: (s1 - 0.5) * Math.PI,
        tiltY: (s2 - 0.5) * Math.PI,
        radius: 0.52 + s3 * 0.54,
        start: s1 * Math.PI * 2,
        span: 0.35 + s2 * 1.15,
        speed: (i % 2 === 0 ? 1 : -1) * (0.4 + s3 * 1.1),
        width: s1 > 0.72 ? 2.2 : 1.0,
      });
    }

    // Radial energy spokes
    const spokes: RadialSpoke[] = [];
    for (let i = 0; i < 18; i++) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / 18);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      spokes.push({
        x: Math.sin(phi) * Math.cos(theta),
        y: Math.cos(phi),
        z: Math.sin(phi) * Math.sin(theta),
        len: 0.75 + (i % 3) * 0.12,
      });
    }

    let mouseX = 0;
    let mouseY = 0;
    const onMouseMove = (e: MouseEvent) => {
      mouseX = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 0.6;
      mouseY = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 0.6;
    };
    window.addEventListener('mousemove', onMouseMove);

    let targetZoom = 1.0;
    let currentZoom = 1.0;
    const onWheel = (e: WheelEvent) => {
      if (!isFullscreen) return;
      const delta = e.ctrlKey ? -e.deltaY : e.deltaY;
      if (Math.abs(delta) < 1) return;
      e.preventDefault();
      targetZoom = Math.max(1.0, Math.min(3.2, targetZoom + delta * 0.0022));
    };
    if (isFullscreen) {
      window.addEventListener('wheel', onWheel, { passive: false });
    }

    let t = 0;
    let rafId = 0;
    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const electrons = [
      { tiltX: 0.55, tiltY: 0.35, orbitMult: 1.55, speed: 2.6, phase: 0.4 },
      { tiltX: -0.55, tiltY: 1.25, orbitMult: 1.62, speed: -2.2, phase: 2.5 },
      { tiltX: 1.25, tiltY: -0.65, orbitMult: 1.48, speed: 3.0, phase: 4.6 },
    ];

    const render = () => {
      ctx.clearRect(0, 0, W, H);
      ctx.globalCompositeOperation = 'source-over';

      currentZoom += (targetZoom - currentZoom) * 0.12;
      if (Math.abs(targetZoom - currentZoom) < 0.001) currentZoom = targetZoom;
      const zoomNorm = (currentZoom - 1.0) / 2.2;
      const camZ = 3.2 - zoomNorm * 1.85;

      let cx = W / 2;
      let cy = H / 2;
      if (isFullscreen && anchorRef?.current) {
        const rect = anchorRef.current.getBoundingClientRect();
        const acx = rect.left + rect.width / 2;
        const acy = rect.top + rect.height / 2;
        cx = acx + (W / 2 - acx) * zoomNorm;
        cy = acy + (H / 2 - acy) * zoomNorm;
      }

      const mode = stateRef.current;
      let rotSpeed = 0.006;
      let pulseAmp = 0.04;
      let coreRadius = isFullscreen ? 28 : 22;
      if (mode === 'idle') {
        rotSpeed = 0.003;
        pulseAmp = 0.02;
        coreRadius = isFullscreen ? 24 : 20;
      } else if (mode === 'listening') {
        rotSpeed = 0.008;
        pulseAmp = 0.08;
        coreRadius = isFullscreen ? 31 : 25;
      } else if (mode === 'thinking') {
        rotSpeed = 0.018;
        pulseAmp = 0.06;
        coreRadius = isFullscreen ? 27 : 23;
      } else if (mode === 'speaking') {
        rotSpeed = 0.01;
        pulseAmp = 0.14;
        coreRadius = isFullscreen ? 34 : 27;
      }

      if (!reducedMotion) t += rotSpeed;

      const maxRadius = Math.hypot(W, H) * 0.42;
      const initialBase = isFullscreen ? 152 : Math.min(W, H) * 0.36;
      const baseScale =
        (initialBase + zoomNorm * (maxRadius - initialBase)) *
        (1 + Math.sin(t * 4) * pulseAmp);
      const ax = 0.35 + mouseY;
      const ay = t + mouseX;

      const drawShellLayer = (frontHalf: boolean) => {
        ctx.globalCompositeOperation = 'lighter';

        spokes.forEach((sp) => {
          const r = rotate3D(sp.x, sp.y, sp.z, ax, ay);
          if (frontHalf ? r.z <= 0 : r.z > 0) return;
          const denom = Math.max(0.28, camZ - r.z);
          const persp = camZ / denom;
          const sx = cx + r.x * baseScale * sp.len * persp;
          const sy = cy + r.y * baseScale * sp.len * persp;
          ctx.strokeStyle = frontHalf
            ? 'rgba(255, 175, 60, 0.32)'
            : 'rgba(255, 150, 40, 0.18)';
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(cx, cy);
          ctx.lineTo(sx, sy);
          ctx.stroke();
        });

        arcs.forEach((arc) => {
          const steps = 14;
          ctx.beginPath();
          let started = false;
          for (let s = 0; s <= steps; s++) {
            const ang = arc.start + t * arc.speed + (s / steps) * arc.span;
            const px = Math.cos(ang) * arc.radius;
            const py = Math.sin(ang) * arc.radius;
            const r1 = rotate3D(px, py, 0, arc.tiltX, arc.tiltY);
            const r2 = rotate3D(r1.x, r1.y, r1.z, ax, ay);
            const inHalf = frontHalf ? r2.z > 0 : r2.z <= 0;
            const denom = camZ - r2.z;
            if (!inHalf || denom <= 0.22) {
              started = false;
              continue;
            }
            const persp = camZ / denom;
            const sx = cx + r2.x * baseScale * persp;
            const sy = cy + r2.y * baseScale * persp;
            if (!started) {
              ctx.moveTo(sx, sy);
              started = true;
            } else {
              ctx.lineTo(sx, sy);
            }
          }
          ctx.strokeStyle = frontHalf
            ? 'rgba(255, 168, 52, 0.62)'
            : 'rgba(255, 145, 40, 0.28)';
          ctx.lineWidth = arc.width;
          ctx.stroke();
        });

        const projected: Array<{ sx: number; sy: number; z: number; alpha: number } | null> = [];
        for (let i = 0; i < points.length; i++) {
          const p = points[i];
          const r = rotate3D(p.x, p.y, p.z, ax, ay);
          if (frontHalf ? r.z <= 0 : r.z > 0) {
            projected.push(null);
            continue;
          }
          const denom = camZ - r.z;
          if (denom <= 0.22) {
            projected.push(null);
            continue;
          }
          const persp = camZ / denom;
          const sx = cx + r.x * baseScale * persp;
          const sy = cy + r.y * baseScale * persp;
          const alpha = Math.max(0.16, Math.min(0.98, (r.z + 1.1) * 0.52));
          projected.push({ sx, sy, z: r.z, alpha });

          ctx.fillStyle = p.bright
            ? `rgba(255, 232, 150, ${alpha})`
            : `rgba(255, 141, 74, ${alpha * 0.88})`;
          ctx.beginPath();
          ctx.arc(sx, sy, Math.min(7, p.size * persp * (isFullscreen ? 1 : 0.8)), 0, Math.PI * 2);
          ctx.fill();
        }

        ctx.lineWidth = 0.7;
        for (let i = 0; i < projected.length; i += 4) {
          const a = projected[i];
          const b = projected[(i + 7) % projected.length];
          if (!a || !b) continue;
          const dist = Math.hypot(a.sx - b.sx, a.sy - b.sy);
          if (dist < (isFullscreen ? 64 : 44) * (1 + zoomNorm * 0.8)) {
            ctx.strokeStyle = `rgba(255, 180, 70, ${a.alpha * (frontHalf ? 0.42 : 0.2)})`;
            ctx.beginPath();
            ctx.moveTo(a.sx, a.sy);
            ctx.lineTo(b.sx, b.sy);
            ctx.stroke();
          }
        }
      };

      // Ambient golden-orange core glow
      ctx.globalCompositeOperation = 'lighter';
      const grad = ctx.createRadialGradient(cx, cy, 4, cx, cy, baseScale * 1.4);
      grad.addColorStop(0, `rgba(255, 240, 180, ${(0.58 + zoomNorm * 0.18).toFixed(2)})`);
      grad.addColorStop(0.22, 'rgba(255, 175, 60, 0.34)');
      grad.addColorStop(0.55, 'rgba(255, 107, 0, 0.14)');
      grad.addColorStop(1, 'rgba(10, 14, 23, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, baseScale * 1.4, 0, Math.PI * 2);
      ctx.fill();

      drawShellLayer(false);

      // Molten Lava Core
      const pulseCore =
        coreRadius * (1 + zoomNorm * 2.2) +
        Math.sin(t * 7) * (mode === 'speaking' ? 5 : 2.5);

      ctx.save();
      ctx.globalCompositeOperation = 'source-over';
      ctx.beginPath();
      ctx.arc(cx, cy, pulseCore, 0, Math.PI * 2);
      ctx.clip();

      const lavaGrad = ctx.createRadialGradient(
        cx - pulseCore * 0.22 + Math.sin(t * 2.3) * 3,
        cy - pulseCore * 0.18 + Math.cos(t * 1.9) * 3,
        pulseCore * 0.08,
        cx,
        cy,
        pulseCore
      );
      lavaGrad.addColorStop(0, '#FFF5C0');
      lavaGrad.addColorStop(0.32, '#FF9E2C');
      lavaGrad.addColorStop(0.72, '#D93B00');
      lavaGrad.addColorStop(1, 'rgba(90, 14, 0, 0.72)');
      ctx.fillStyle = lavaGrad;
      ctx.fillRect(cx - pulseCore, cy - pulseCore, pulseCore * 2, pulseCore * 2);

      for (let c = 0; c < 7; c++) {
        const ang = t * (c % 2 === 0 ? 0.9 : -0.7) + c * 0.9;
        const dist = pulseCore * (0.32 + 0.28 * Math.sin(t * 1.6 + c));
        const bx = cx + Math.cos(ang) * dist;
        const by = cy + Math.sin(ang) * dist;
        const br = pulseCore * (0.28 + 0.12 * Math.cos(t * 2.1 + c * 1.7));
        const cellGrad = ctx.createRadialGradient(bx, by, 1, bx, by, br);
        if (c % 2 === 0) {
          cellGrad.addColorStop(0, 'rgba(255, 225, 115, 0.72)');
          cellGrad.addColorStop(0.55, 'rgba(255, 105, 10, 0.35)');
          cellGrad.addColorStop(1, 'rgba(255, 80, 0, 0)');
        } else {
          cellGrad.addColorStop(0, 'rgba(42, 6, 0, 0.62)');
          cellGrad.addColorStop(0.6, 'rgba(95, 16, 0, 0.32)');
          cellGrad.addColorStop(1, 'rgba(95, 16, 0, 0)');
        }
        ctx.fillStyle = cellGrad;
        ctx.beginPath();
        ctx.arc(bx, by, br, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      ctx.globalCompositeOperation = 'lighter';
      ctx.strokeStyle = 'rgba(255, 168, 52, 0.65)';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(cx, cy, pulseCore, 0, Math.PI * 2);
      ctx.stroke();

      electrons.forEach((el) => {
        const orbitR = pulseCore * el.orbitMult;
        ctx.beginPath();
        for (let s = 0; s <= 48; s++) {
          const a = (s / 48) * Math.PI * 2;
          const r1 = rotate3D(Math.cos(a), Math.sin(a), 0, el.tiltX, el.tiltY);
          const r2 = rotate3D(r1.x, r1.y, r1.z, ax * 0.25, ay * 0.25);
          const ox = cx + r2.x * orbitR;
          const oy = cy + r2.y * orbitR;
          if (s === 0) ctx.moveTo(ox, oy);
          else ctx.lineTo(ox, oy);
        }
        ctx.strokeStyle = 'rgba(255, 190, 95, 0.22)';
        ctx.lineWidth = 1;
        ctx.stroke();

        for (let k = 6; k >= 0; k--) {
          const ang = el.phase + t * el.speed - k * 0.13 * Math.sign(el.speed);
          const r1 = rotate3D(Math.cos(ang), Math.sin(ang), 0, el.tiltX, el.tiltY);
          const r2 = rotate3D(r1.x, r1.y, r1.z, ax * 0.25, ay * 0.25);
          const sx = cx + r2.x * orbitR;
          const sy = cy + r2.y * orbitR;
          const depthAlpha = r2.z >= -0.2 ? 1.0 : 0.4;
          if (k === 0) {
            const pGlow = ctx.createRadialGradient(sx, sy, 0.5, sx, sy, 9 + zoomNorm * 5);
            pGlow.addColorStop(0, `rgba(255, 255, 240, ${depthAlpha})`);
            pGlow.addColorStop(0.4, `rgba(255, 215, 110, ${0.78 * depthAlpha})`);
            pGlow.addColorStop(1, 'rgba(255, 140, 30, 0)');
            ctx.fillStyle = pGlow;
            ctx.beginPath();
            ctx.arc(sx, sy, 9 + zoomNorm * 5, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = '#FFFFFF';
            ctx.beginPath();
            ctx.arc(sx, sy, 2.6 + zoomNorm * 1.2, 0, Math.PI * 2);
            ctx.fill();
          } else {
            const tailAlpha = ((7 - k) / 7) * 0.5 * depthAlpha;
            ctx.fillStyle = `rgba(255, 210, 100, ${tailAlpha.toFixed(2)})`;
            ctx.beginPath();
            ctx.arc(sx, sy, (2.0 - k * 0.2) * (1 + zoomNorm * 0.4), 0, Math.PI * 2);
            ctx.fill();
          }
        }
      });

      drawShellLayer(true);

      if (!reducedMotion) {
        rafId = requestAnimationFrame(render);
      }
    };

    render();

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', onMouseMove);
      if (isFullscreen) window.removeEventListener('wheel', onWheel);
    };
  }, [variant, anchorRef]);

  return (
    <canvas
      ref={canvasRef}
      className={
        variant === 'fullscreen'
          ? `pointer-events-none fixed inset-0 w-full h-full z-[1] ${className}`
          : `w-full h-full ${className}`
      }
      aria-label="Animated 3D orange ULTRON holographic bot core"
    />
  );
}
