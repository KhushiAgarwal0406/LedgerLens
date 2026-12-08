import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import fcose from "cytoscape-fcose";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import { riskColor } from "../lib/format";

cytoscape.use(fcose);

export interface CyNode { id: string; risk: number; label?: string; kind?: string | null; isCenter?: boolean;
  illicit?: boolean; size?: number; dim?: boolean }
export interface CyEdge { id: string; source: string; target: string; risk: number; width?: number; label?: string;
  highlight?: boolean; dim?: boolean; illicit?: boolean }

export interface CytoHandle { fit: () => void; png: () => string | undefined }

interface Props {
  nodes: CyNode[];
  edges: CyEdge[];
  layout?: "fcose" | "breadthfirst" | "circle";
  roots?: string[];
  onNode?: (id: string) => void;
  onEdge?: (id: string) => void;
  selected?: string | null;
  height?: number | string;
  ariaLabel: string;
}

const STYLE: cytoscape.StylesheetJson = [
  {
    selector: "node",
    style: {
      "background-color": "data(color)", width: "data(size)", height: "data(size)",
      "border-width": 1.5, "border-color": "#08111f", label: "data(label)", color: "#8fa3bf",
      "font-size": 9, "font-family": "JetBrains Mono, monospace", "text-valign": "bottom", "text-margin-y": 4,
      "text-outline-color": "#08111f", "text-outline-width": 2, "min-zoomed-font-size": 7,
    },
  },
  { selector: "node[kind = 'business'], node[kind = 'merchant']", style: { shape: "round-rectangle" } },
  { selector: "node.center", style: { "border-color": "#3fd0e0", "border-width": 3, color: "#e6edf7", "font-size": 11, "z-index": 10 } },
  { selector: "node.illicit", style: { "border-color": "#ee4d6b", "border-style": "dashed", "border-width": 2 } },
  { selector: "node.dim, edge.dim", style: { opacity: 0.18 } },
  { selector: "node:selected", style: { "border-color": "#e6edf7", "border-width": 3 } },
  {
    selector: "edge",
    style: {
      width: "data(width)", "line-color": "data(color)", "target-arrow-color": "data(color)",
      "target-arrow-shape": "triangle", "arrow-scale": 0.7, "curve-style": "bezier", opacity: 0.75,
      label: "data(label)", "font-size": 8, color: "#8fa3bf", "text-rotation": "autorotate",
      "text-outline-color": "#08111f", "text-outline-width": 2, "min-zoomed-font-size": 8,
    },
  },
  { selector: "edge.highlight", style: { "line-color": "#3fd0e0", "target-arrow-color": "#3fd0e0", opacity: 1, "z-index": 9, width: 3.2 } },
  { selector: "edge:selected", style: { "line-color": "#e6edf7", "target-arrow-color": "#e6edf7", opacity: 1 } },
];

function toElements(nodes: CyNode[], edges: CyEdge[]): ElementDefinition[] {
  const ids = new Set(nodes.map((n) => n.id));
  return [
    ...nodes.map((n) => ({
      data: { id: n.id, label: n.label ?? n.id, color: riskColor(n.risk), size: n.size ?? (n.isCenter ? 30 : 14 + n.risk * 14), kind: n.kind ?? "" },
      classes: [n.isCenter && "center", n.illicit && "illicit", n.dim && "dim"].filter(Boolean).join(" "),
    })),
    ...edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({
      data: { id: e.id, source: e.source, target: e.target, color: e.highlight ? "#3fd0e0" : riskColor(e.risk),
        width: e.width ?? 1.2 + e.risk * 2.5, label: e.label ?? "" },
      classes: [e.highlight && "highlight", e.dim && "dim"].filter(Boolean).join(" "),
    })),
  ];
}

export const CytoGraph = forwardRef<CytoHandle, Props>(function CytoGraph(
  { nodes, edges, layout = "fcose", roots, onNode, onEdge, selected, height = 520, ariaLabel }, ref,
) {
  const el = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const handlers = useRef({ onNode, onEdge });
  handlers.current = { onNode, onEdge };

  useImperativeHandle(ref, () => ({
    fit: () => cy.current?.animate({ fit: { eles: cy.current.elements(), padding: 30 } }, { duration: 300 }),
    png: () => cy.current?.png({ bg: "#0d1a2e", full: true, scale: 2 }),
  }));

  useEffect(() => {
    if (!el.current) return;
    const inst = cytoscape({
      container: el.current, elements: [], style: STYLE, minZoom: 0.15, maxZoom: 3.5, wheelSensitivity: 0.25,
      boxSelectionEnabled: false,
    });
    inst.on("tap", "node", (e) => handlers.current.onNode?.(e.target.id()));
    inst.on("tap", "edge", (e) => handlers.current.onEdge?.(e.target.id()));
    cy.current = inst;
    return () => { inst.destroy(); cy.current = null; };
  }, []);

  useEffect(() => {
    const inst = cy.current;
    if (!inst) return;
    inst.batch(() => {
      inst.elements().remove();
      inst.add(toElements(nodes, edges));
    });
    const opts: cytoscape.LayoutOptions =
      layout === "fcose"
        ? ({ name: "fcose", quality: "default", randomize: true, animate: false, nodeRepulsion: 6500,
            idealEdgeLength: 70, nodeSeparation: 60, packComponents: true, padding: 24 } as cytoscape.LayoutOptions)
        : layout === "breadthfirst"
          ? ({ name: "breadthfirst", directed: true, spacingFactor: 1.1, padding: 24, animate: false, avoidOverlap: true,
              roots: roots?.length ? inst.nodes().filter((n) => roots.includes(n.id())) : undefined } as cytoscape.LayoutOptions)
          : { name: "circle", padding: 24, animate: false };
    if (inst.nodes().length) inst.layout(opts).run();
  }, [nodes, edges, layout, roots]);

  useEffect(() => {
    const inst = cy.current;
    if (!inst) return;
    inst.elements().unselect();
    if (selected) inst.getElementById(selected).select();
  }, [selected, nodes, edges]);

  return (
    <div ref={el} role="img" aria-label={ariaLabel} style={{ height }}
      className="w-full rounded-lg bg-[radial-gradient(circle_at_50%_40%,#0f2038_0%,#0b1628_70%)]" />
  );
});
