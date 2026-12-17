import { useNavigate } from "react-router-dom";
import type { EgoGraph as G } from "../api";
import { bindingColor, shortTitle } from "../util";

export default function EgoGraph({ graph }: { graph: G }) {
  const nav = useNavigate();
  const W = 560, H = 420, cx = W / 2, cy = H / 2;
  const [center, ...others] = graph.nodes;
  if (!center) return null;
  const ds = others.map((n) => n.distance);
  const dmin = Math.min(...ds, 0), dmax = Math.max(...ds, 1);
  const pos = new Map<number, { x: number; y: number }>();
  pos.set(center.id, { x: cx, y: cy });
  // livres en cercle autour du centre, le rayon suit la distance de Jaccard
  others.forEach((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(others.length, 1) - Math.PI / 2;
    const r = 95 + (105 * (n.distance - dmin)) / (dmax - dmin || 1);
    pos.set(n.id, { x: cx + r * Math.cos(a) * 1.18, y: cy + r * Math.sin(a) * 0.92 });
  });
  return (
    <figure className="ego">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Livres voisins de ${center.title} dans le graphe de Jaccard`}>
        {graph.edges.map((e) => {
          const a = pos.get(e.source), b = pos.get(e.target);
          if (!a || !b) return null;
          const spoke = e.source === center.id || e.target === center.id;
          return <line key={`${e.source}-${e.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={spoke ? "ego__spoke" : "ego__edge"} />;
        })}
        {others.map((n) => {
          const p = pos.get(n.id)!;
          const right = p.x >= cx;
          return (
            <g key={n.id} className="ego__node" tabIndex={0} role="link" aria-label={n.title}
               onClick={() => nav(`/book/${n.id}`)} onKeyDown={(e) => e.key === "Enter" && nav(`/book/${n.id}`)}>
              <circle cx={p.x} cy={p.y} r={6 + Math.min(n.degree, 40) / 6} fill={bindingColor(n.id)} />
              <text x={p.x + (right ? 12 : -12)} y={p.y + 4} textAnchor={right ? "start" : "end"}>
                {shortTitle(n.title).slice(0, 26)}
              </text>
            </g>
          );
        })}
        <circle cx={cx} cy={cy} r={14} className="ego__center" />
      </svg>
      <figcaption>
        Plus un livre est loin du centre, plus sa distance de Jaccard est grande. La taille d'un point suit son degré.
      </figcaption>
    </figure>
  );
}
