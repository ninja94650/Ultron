import { useEffect, useRef } from 'react';

export function StarfieldCanvas() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const sf = canvasRef.current;
    if (!sf) return;
    const sctx = sf.getContext('2d');
    if (!sctx) return;

    const drawStars = () => {
      sf.width = window.innerWidth;
      sf.height = window.innerHeight;
      sctx.clearRect(0, 0, sf.width, sf.height);
      const count = 180;
      for (let i = 0; i < count; i++) {
        const x = (((i * 7919 + 104729) % 10000) / 10000) * sf.width;
        const y = (((i * 6271 + 324528) % 10000) / 10000) * sf.height;
        const r = i % 7 === 0 ? 1.6 : i % 3 === 0 ? 1.1 : 0.75;
        const alpha = 0.25 + ((i * 37) % 70) / 100;
        sctx.fillStyle = `rgba(240, 240, 252, ${alpha.toFixed(2)})`;
        sctx.beginPath();
        sctx.arc(x, y, r, 0, Math.PI * 2);
        sctx.fill();
      }
    };

    drawStars();
    window.addEventListener('resize', drawStars);
    return () => window.removeEventListener('resize', drawStars);
  }, []);

  return (
    <canvas
      ref={canvasRef}
      id="starfield"
      className="pointer-events-none fixed inset-0 w-full h-full z-0"
      aria-hidden="true"
    />
  );
}
