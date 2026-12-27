import { useEffect, useMemo, useRef, useState } from "react";
import type { CzFieldRenderState, CziStory } from "../types";

type CzFieldProps = {
  stories: CziStory[];
  activeId: number;
  onSelect: (id: number) => void;
};

type FieldNode = {
  story: CziStory;
  angle: number;
  radius: number;
  depth: number;
  drift: number;
};

type Point = { x: number; y: number; radius: number };
type Palette = {
  canvas: string;
  grid: string;
  signal: string;
  gold: string;
  crimson: string;
  ink: string;
  muted: string;
};

const MAX_FIELD_NODES = 24;
const MAX_FIELD_PIXELS = 2_400_000;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
const TAU = Math.PI * 2;

function storyHash(story: CziStory): number {
  const input = `${story.id}:${story.title}:${story.beatSlug}`;
  let hash = 2166136261;
  for (let index = 0; index < input.length; index += 1) {
    hash ^= input.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function fieldNodes(stories: CziStory[]): FieldNode[] {
  const selected = stories
    .filter((story) => Number.isSafeInteger(story.id) && story.id > 0)
    .slice(0, MAX_FIELD_NODES);
  return selected.map((story, index) => {
    const seed = storyHash(story);
    const progress = (index + 0.75) / Math.max(1, selected.length);
    return {
      story,
      angle: index * GOLDEN_ANGLE + (seed % 629) / 1000,
      radius: 0.16 + Math.sqrt(progress) * 0.74,
      depth: 0.62 + ((seed >>> 8) % 1000) / 2600,
      drift: ((seed >>> 18) % 1000) / 1000,
    };
  });
}

function geometry(width: number, height: number) {
  const compact = width < 700;
  return {
    compact,
    centerX: width * (compact ? 0.5 : 0.69),
    centerY: height * (compact ? 0.47 : 0.45),
    scale: compact
      ? Math.min(width * 0.42, height * 0.48)
      : Math.min(width * 0.3, height * 0.45),
  };
}

function projectNode(
  node: FieldNode,
  width: number,
  height: number,
  time: number,
  scroll: number,
  pointer: Point & { energy: number },
  active: boolean,
): Point {
  const shape = geometry(width, height);
  const orbit = node.angle + time * 0.000018 * node.depth + scroll * 0.34;
  const breathe = Math.sin(time * 0.00022 + node.drift * TAU) * 0.012;
  let x = shape.centerX + Math.cos(orbit) * (node.radius + breathe) * shape.scale * 1.3;
  let y = shape.centerY + Math.sin(orbit) * (node.radius + breathe) * shape.scale * 0.64;
  y += (node.depth - 0.8) * shape.scale * 0.18 - scroll * shape.scale * 0.08;
  const dx = x - pointer.x;
  const dy = y - pointer.y;
  const distance = Math.max(1, Math.hypot(dx, dy));
  const influence = Math.exp(-(distance * distance) / Math.max(1, shape.scale * shape.scale * 0.24));
  const displacement = influence * pointer.energy * Math.min(46, shape.scale * 0.15);
  x += (dx / distance) * displacement;
  y += (dy / distance) * displacement;
  const margin = Math.min(34, width / 8, height / 8);
  return {
    x: Math.max(margin, Math.min(width - margin, x)),
    y: Math.max(margin, Math.min(height - margin, y)),
    radius: active ? 7 : node.story.urgent ? 5 : 3.5,
  };
}

function readPalette(canvas: HTMLCanvasElement): Palette {
  const style = getComputedStyle(canvas);
  const token = (name: string, fallback: string) => {
    const value = style.getPropertyValue(name).trim();
    return value && CSS.supports("color", value) ? value : fallback;
  };
  return {
    canvas: token("--cz-field-canvas", "#07090d"),
    grid: token("--cz-field-grid", "#26313c"),
    signal: token("--cz-accent-signal", "#62dbe4"),
    gold: token("--cz-accent-gold", "#d5aa58"),
    crimson: token("--cz-accent-crimson", "#ed4962"),
    ink: token("--cz-ink-primary", "#f1f0eb"),
    muted: token("--cz-ink-muted", "#89939f"),
  };
}

function StaticFieldPoster({ nodes, activeId }: { nodes: FieldNode[]; activeId: number }) {
  const pointer = { x: -1000, y: -1000, radius: 0, energy: 0 };
  const points = nodes.map((node) => projectNode(node, 800, 600, 0, 0, pointer, node.story.id === activeId));
  return (
    <svg className="cz-field__poster" viewBox="0 0 800 600" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <g className="cz-field__poster-grid">
        {[0.2, 0.36, 0.54, 0.72, 0.9].map((radius) => (
          <ellipse key={radius} cx="552" cy="270" rx={radius * 312} ry={radius * 154} />
        ))}
        <path d="M190 270H780M552 48V492M270 120L742 420M270 420L742 120" />
      </g>
      <g className="cz-field__poster-links">
        {points.slice(1).map((point, index) => {
          const previous = points[index];
          return previous && nodes[index + 1]?.story.beatSlug === nodes[index]?.story.beatSlug
            ? <line key={nodes[index + 1]?.story.id} x1={previous.x} y1={previous.y} x2={point.x} y2={point.y} />
            : null;
        })}
      </g>
      <g className="cz-field__poster-nodes">
        {points.map((point, index) => {
          const node = nodes[index];
          if (!node) return null;
          const active = node.story.id === activeId;
          return (
            <g key={node.story.id} className={active ? "is-active" : node.story.urgent ? "is-urgent" : ""}>
              <circle cx={point.x} cy={point.y} r={point.radius} />
              {active ? <circle cx={point.x} cy={point.y} r="18" className="cz-field__poster-reticle" /> : null}
            </g>
          );
        })}
      </g>
    </svg>
  );
}

export function SovereignField({ stories, activeId, onSelect }: CzFieldProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const activeIdRef = useRef(activeId);
  const onSelectRef = useRef(onSelect);
  const invalidateRef = useRef<(() => void) | null>(null);
  const [renderState, setRenderState] = useState<CzFieldRenderState>("poster");
  const nodes = useMemo(() => fieldNodes(stories), [stories]);

  useEffect(() => {
    activeIdRef.current = activeId;
    invalidateRef.current?.();
  }, [activeId]);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    setRenderState("poster");
    let context: CanvasRenderingContext2D | null = null;
    try {
      context = canvas.getContext("2d", { alpha: false });
    } catch {
      setRenderState("unavailable");
      return;
    }
    if (!context) {
      setRenderState("unavailable");
      return;
    }
    const ctx = context;
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reduced = motionQuery.matches;
    let palette = readPalette(canvas);
    let disposed = false;
    let visible = true;
    let frame = 0;
    let width = 1;
    let height = 1;
    let origin = performance.now();
    let previousTime = origin;
    let frameCount = 0;
    let fpsWindowStart = origin;
    let hitPoints: Array<Point & { id: number }> = [];
    const pointer = { x: -1000, y: -1000, targetX: -1000, targetY: -1000, energy: 0, impulse: 0, radius: 0 };
    let scroll = 0;
    let scrollTarget = 0;

    canvas.dataset.nodeCount = String(nodes.length);
    canvas.dataset.animation = reduced ? "static" : "paused";

    const updateFrameCounter = (now: number) => {
      frameCount += 1;
      const elapsed = now - fpsWindowStart;
      if (elapsed >= 1000) {
        canvas.dataset.fps = (frameCount * 1000 / elapsed).toFixed(1);
        frameCount = 0;
        fpsWindowStart = now;
      }
    };

    const drawGrid = (time: number) => {
      const shape = geometry(width, height);
      ctx.save();
      ctx.strokeStyle = palette.grid;
      ctx.lineWidth = 1;
      ctx.globalAlpha = 0.72;
      for (let ring = 1; ring <= 10; ring += 1) {
        const radius = ring / 10;
        ctx.beginPath();
        for (let segment = 0; segment <= 96; segment += 1) {
          const angle = segment / 96 * TAU;
          const warp = Math.sin(angle * 3 + ring * 0.46 + time * 0.00008) * pointer.energy * 0.024;
          const x = shape.centerX + Math.cos(angle + scroll * 0.08) * (radius + warp) * shape.scale * 1.3;
          const y = shape.centerY + Math.sin(angle + scroll * 0.08) * (radius + warp) * shape.scale * 0.64 - scroll * shape.scale * 0.08;
          if (segment === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 0.5;
      for (let spoke = 0; spoke < 28; spoke += 1) {
        const angle = spoke / 28 * TAU + scroll * 0.08;
        ctx.beginPath();
        ctx.moveTo(shape.centerX, shape.centerY - scroll * shape.scale * 0.08);
        ctx.lineTo(
          shape.centerX + Math.cos(angle) * shape.scale * 1.3,
          shape.centerY + Math.sin(angle) * shape.scale * 0.64 - scroll * shape.scale * 0.08,
        );
        ctx.stroke();
      }
      ctx.restore();
    };

    const draw = (now: number) => {
      const time = reduced ? 0 : now - origin;
      ctx.save();
      ctx.globalAlpha = 1;
      ctx.fillStyle = palette.canvas;
      ctx.fillRect(0, 0, width, height);
      drawGrid(time);

      const points = nodes.map((node) => ({
        node,
        point: projectNode(node, width, height, time, scroll, pointer, node.story.id === activeIdRef.current),
      }));
      hitPoints = points.map(({ node, point }) => ({ ...point, id: node.story.id }));

      ctx.save();
      ctx.lineWidth = 1;
      for (let index = 1; index < points.length; index += 1) {
        const current = points[index];
        const previous = points[index - 1];
        if (!current || !previous) continue;
        const related = current.node.story.beatSlug === previous.node.story.beatSlug;
        if (!related) continue;
        const active = current.node.story.id === activeIdRef.current || previous.node.story.id === activeIdRef.current;
        ctx.beginPath();
        ctx.moveTo(previous.point.x, previous.point.y);
        const midX = (previous.point.x + current.point.x) / 2;
        const midY = (previous.point.y + current.point.y) / 2 - pointer.energy * 18;
        ctx.quadraticCurveTo(midX, midY, current.point.x, current.point.y);
        ctx.strokeStyle = active ? palette.gold : related ? palette.signal : palette.grid;
        ctx.globalAlpha = active ? 0.82 : related ? 0.34 : 0.24;
        ctx.stroke();
      }
      ctx.restore();

      for (const { node, point } of points) {
        const active = node.story.id === activeIdRef.current;
        ctx.save();
        ctx.globalAlpha = active ? 1 : 0.82;
        ctx.fillStyle = active ? palette.gold : node.story.urgent ? palette.crimson : palette.signal;
        ctx.beginPath();
        ctx.arc(point.x, point.y, point.radius, 0, TAU);
        ctx.fill();
        ctx.strokeStyle = active ? palette.gold : palette.grid;
        ctx.lineWidth = 1;
        if (active) {
          ctx.globalAlpha = 0.86;
          ctx.beginPath();
          ctx.arc(point.x, point.y, 18 + Math.sin(time * 0.002) * 2, 0, TAU);
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(point.x - 29, point.y);
          ctx.lineTo(point.x - 12, point.y);
          ctx.moveTo(point.x + 12, point.y);
          ctx.lineTo(point.x + 29, point.y);
          ctx.moveTo(point.x, point.y - 29);
          ctx.lineTo(point.x, point.y - 12);
          ctx.moveTo(point.x, point.y + 12);
          ctx.lineTo(point.x, point.y + 29);
          ctx.stroke();
        }
        if (active) {
          const label = `CZ-${String(node.story.id).padStart(4, "0")} / ${node.story.evidence}`;
          ctx.font = "10px 'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace";
          ctx.textBaseline = "middle";
          const labelWidth = ctx.measureText(label).width;
          const labelX = Math.max(8, Math.min(width - labelWidth - 16, point.x + 16));
          const labelY = Math.max(16, Math.min(height - 16, point.y - 18));
          ctx.globalAlpha = 0.94;
          ctx.fillStyle = palette.canvas;
          ctx.fillRect(labelX - 5, labelY - 9, labelWidth + 10, 18);
          ctx.fillStyle = active ? palette.gold : palette.muted;
          ctx.fillText(label, labelX, labelY);
        }
        ctx.restore();
      }

      if (pointer.energy > 0.025 && pointer.x >= 0 && pointer.y >= 0) {
        ctx.save();
        ctx.strokeStyle = palette.signal;
        ctx.globalAlpha = Math.min(0.75, pointer.energy);
        ctx.lineWidth = 1;
        const size = 9 + pointer.energy * 8;
        ctx.beginPath();
        ctx.moveTo(pointer.x - size, pointer.y);
        ctx.lineTo(pointer.x + size, pointer.y);
        ctx.moveTo(pointer.x, pointer.y - size);
        ctx.lineTo(pointer.x, pointer.y + size);
        ctx.stroke();
        ctx.restore();
      }
      ctx.restore();
    };

    const renderAt = (now: number) => {
      if (disposed) return;
      try {
        draw(now);
        setRenderState((current) => current === (reduced ? "static" : "live") ? current : reduced ? "static" : "live");
      } catch {
        canvas.dataset.animation = "unavailable";
        setRenderState("unavailable");
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
      }
    };

    const canAnimate = () => !disposed && !reduced && visible && document.visibilityState === "visible";
    const tick = (now: number) => {
      frame = 0;
      if (!canAnimate()) return;
      const delta = Math.min(64, Math.max(1, now - previousTime));
      previousTime = now;
      const pointerBlend = 1 - Math.exp(-delta / 85);
      pointer.x += (pointer.targetX - pointer.x) * pointerBlend;
      pointer.y += (pointer.targetY - pointer.y) * pointerBlend;
      pointer.impulse *= Math.exp(-delta / 130);
      pointer.energy = Math.max(pointer.impulse, pointer.energy * Math.exp(-delta / 240));
      scroll += (scrollTarget - scroll) * (1 - Math.exp(-delta / 120));
      renderAt(now);
      if (canvas.dataset.animation !== "unavailable") updateFrameCounter(now);
      if (canAnimate() && canvas.dataset.animation !== "unavailable") {
        canvas.dataset.animation = "running";
        frame = requestAnimationFrame(tick);
      }
    };
    const start = () => {
      if (!canAnimate() || frame) return;
      previousTime = performance.now();
      fpsWindowStart = previousTime;
      frameCount = 0;
      canvas.dataset.animation = "running";
      frame = requestAnimationFrame(tick);
    };
    const pause = () => {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      delete canvas.dataset.fps;
      if (!disposed) canvas.dataset.animation = reduced ? "static" : "paused";
    };
    invalidateRef.current = () => {
      if (reduced) renderAt(0);
      else start();
    };

    const resize = () => {
      if (disposed) return;
      const bounds = canvas.getBoundingClientRect();
      width = Math.max(1, bounds.width);
      height = Math.max(1, bounds.height);
      const deviceDpr = Math.max(1, window.devicePixelRatio || 1);
      const pixelBudgetDpr = Math.sqrt(MAX_FIELD_PIXELS / Math.max(1, width * height));
      const dpr = Math.min(2, deviceDpr, pixelBudgetDpr);
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      canvas.dataset.dpr = dpr.toFixed(2);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      renderAt(reduced ? 0 : performance.now());
    };
    let lastPointerTime = 0;
    let lastPointerX = 0;
    let lastPointerY = 0;
    const moved = (event: PointerEvent) => {
      if (reduced) return;
      const bounds = canvas.getBoundingClientRect();
      const x = event.clientX - bounds.left;
      const y = event.clientY - bounds.top;
      const now = performance.now();
      const elapsed = Math.max(8, now - (lastPointerTime || now - 16));
      const distance = Math.hypot(x - (lastPointerTime ? lastPointerX : x), y - (lastPointerTime ? lastPointerY : y));
      const velocity = Math.min(1, distance / elapsed / 1.4);
      pointer.targetX = x;
      pointer.targetY = y;
      if (pointer.x < 0) {
        pointer.x = x;
        pointer.y = y;
      }
      pointer.impulse = Math.max(pointer.impulse, 0.16 + velocity * 0.84);
      lastPointerTime = now;
      lastPointerX = x;
      lastPointerY = y;
      const hit = hitPoints.find((point) => Math.hypot(point.x - x, point.y - y) <= 28);
      canvas.style.cursor = hit ? "pointer" : "crosshair";
      start();
    };
    const left = () => {
      pointer.targetX = -1000;
      pointer.targetY = -1000;
      canvas.style.cursor = "crosshair";
    };
    const clicked = (event: MouseEvent) => {
      const bounds = canvas.getBoundingClientRect();
      const x = event.clientX - bounds.left;
      const y = event.clientY - bounds.top;
      const hit = hitPoints
        .map((point) => ({ point, distance: Math.hypot(point.x - x, point.y - y) }))
        .filter(({ distance }) => distance <= 30)
        .sort((a, b) => a.distance - b.distance)[0];
      if (hit) onSelectRef.current(hit.point.id);
    };
    const scrolled = () => {
      scrollTarget = Math.min(1, Math.max(0, window.scrollY / Math.max(1, window.innerHeight)));
    };
    const visibility = () => {
      if (document.visibilityState === "visible") start();
      else pause();
    };
    const motion = (event: MediaQueryListEvent) => {
      reduced = event.matches;
      pause();
      if (reduced) renderAt(0);
      else {
        origin = performance.now();
        start();
      }
    };
    const theme = new MutationObserver(() => {
      palette = readPalette(canvas);
      renderAt(reduced ? 0 : performance.now());
    });
    const resizeObserver = new ResizeObserver(resize);
    const intersectionObserver = new IntersectionObserver((entries) => {
      visible = entries[0]?.isIntersecting ?? true;
      if (visible) start();
      else pause();
    }, { rootMargin: "120px 0px" });

    palette = readPalette(canvas);
    resizeObserver.observe(canvas);
    intersectionObserver.observe(canvas);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    canvas.addEventListener("pointermove", moved, { passive: true });
    canvas.addEventListener("pointerleave", left, { passive: true });
    canvas.addEventListener("click", clicked);
    window.addEventListener("scroll", scrolled, { passive: true });
    document.addEventListener("visibilitychange", visibility);
    motionQuery.addEventListener("change", motion);
    scrolled();
    resize();
    start();

    return () => {
      disposed = true;
      pause();
      invalidateRef.current = null;
      resizeObserver.disconnect();
      intersectionObserver.disconnect();
      theme.disconnect();
      canvas.removeEventListener("pointermove", moved);
      canvas.removeEventListener("pointerleave", left);
      canvas.removeEventListener("click", clicked);
      window.removeEventListener("scroll", scrolled);
      document.removeEventListener("visibilitychange", visibility);
      motionQuery.removeEventListener("change", motion);
      hitPoints = [];
      canvas.width = 1;
      canvas.height = 1;
    };
  }, [nodes]);

  return (
    <div className="cz-field" data-render-state={renderState}>
      <StaticFieldPoster nodes={nodes} activeId={activeId} />
      <canvas
        ref={canvasRef}
        className="cz-field__canvas"
        aria-hidden="true"
        data-render-state={renderState}
      />
      <span className="cz-field__axis cz-field__axis--x" aria-hidden="true">X / SOURCE FILINGS</span>
      <span className="cz-field__axis cz-field__axis--y" aria-hidden="true">Y / DETERMINISTIC PHASE</span>
    </div>
  );
}
