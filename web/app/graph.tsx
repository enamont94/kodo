"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  Handle,
  Panel,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type ReactFlowInstance,
} from "@xyflow/react";
import { LocateFixed, X } from "lucide-react";
import { StepDetail, StepState, stepIcon, stepName } from "./activity";
import { duration } from "./format";
import type { Step } from "./types";

const W = 232,
  H = 50,
  GAP_X = 24,
  GAP_Y = 30;
type StepNode = Node<{ step: Step; selected: boolean }>;
function Card({ data: { step, selected } }: { data: StepNode["data"] }) {
  const Icon = stepIcon(step.kind);
  return (
    <button
      type="button"
      className={"step " + step.status}
      aria-expanded={selected}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <Icon className="kind" aria-hidden="true" />
      <span>{stepName(step)}</span>
      {step.duration != null && <small>{duration(step.duration)}</small>}
      <StepState status={step.status} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </button>
  );
}
const nodeTypes = { card: Card };

/** Layered layout from the real dependencies; parallel branches sit side by side. */
export function layout(steps: Step[]) {
  const level = new Map<string, number>();
  const x = new Map<string, number>();
  const rows: Step[][] = [];
  for (const s of steps) {
    // Only earlier steps count, so an unexpected cycle cannot loop.
    const parents = s.depends.filter((d) => level.has(d));
    const row = parents.length
      ? 1 + Math.max(...parents.map((d) => level.get(d)!))
      : 0;
    level.set(s.id, row);
    (rows[row] ||= []).push(s);
  }
  rows.forEach((row) => {
    const wish = (s: Step) => {
      const known = s.depends.filter((d) => x.has(d)).map((d) => x.get(d)!);
      return known.length ? known.reduce((a, b) => a + b) / known.length : 0;
    };
    const wished = row
      .map((s) => ({ s, want: wish(s) }))
      .sort((a, b) => a.want - b.want);
    let next = -Infinity;
    const placed = wished.map(({ want }) => {
      const at = Math.max(want, next);
      next = at + W + GAP_X;
      return at;
    });
    const drift =
      placed.reduce((a, at, i) => a + at - wished[i].want, 0) / placed.length;
    wished.forEach(({ s }, i) => x.set(s.id, placed[i] - drift));
  });
  return new Map(
    steps.map((s) => [
      s.id,
      { x: x.get(s.id)!, y: level.get(s.id)! * (H + GAP_Y) },
    ]),
  );
}
export default function Graph({
  steps,
  light,
}: {
  steps: Step[];
  light: boolean;
}) {
  const [selected, pick] = useState("");
  const [flow, setFlow] = useState<ReactFlowInstance<StepNode>>();
  const closer = useRef<HTMLButtonElement>(null);
  const place = useMemo(() => layout(steps), [steps]);
  const current = steps.find((s) => s.id === selected);
  const nodes: StepNode[] = useMemo(
    () =>
      steps.map((s) => ({
        id: s.id,
        type: "card",
        width: W,
        height: H,
        position: place.get(s.id)!,
        data: { step: s, selected: s.id === selected },
      })),
    [steps, place, selected],
  );
  const edges: Edge[] = useMemo(
    () =>
      steps.flatMap((s) =>
        s.depends
          .filter((d) => place.has(d))
          .map((d) => ({
            id: d + ">" + s.id,
            source: d,
            target: s.id,
            animated: s.status === "running",
            style: {
              stroke: s.status === "running" ? "#ff6500" : "var(--line-strong)",
              strokeWidth: 1.6,
            },
          })),
      ),
    [steps, place],
  );
  useEffect(() => {
    if (selected) closer.current?.focus({ preventScroll: true });
  }, [selected]);
  function latest(duration = 300) {
    const last = steps.findLast((s) => s.status === "running") || steps.at(-1);
    const at = last && place.get(last.id);
    if (at) flow?.setCenter(at.x + W / 2, at.y, { zoom: 0.95, duration });
  }
  if (!steps.length)
    return (
      <p className="empty">Le graphe apparaîtra avec la première étape.</p>
    );
  return (
    <div className="graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        colorMode={light ? "light" : "dark"}
        onInit={(instance) => {
          setFlow(instance);
          // Open on the whole graph, but never too small to read. Afterwards the
          // viewport belongs to the user: new steps do not move it.
          instance.fitView({ padding: 0.1, minZoom: 0.62, maxZoom: 1 });
        }}
        minZoom={0.15}
        maxZoom={1.8}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        onNodeClick={(_, n) => pick(n.id)}
        onPaneClick={() => pick("")}
      >
        <Background gap={20} size={1} />
        <Controls
          showInteractive={false}
          position="bottom-left"
          aria-label="Commandes du graphe"
        />
        <Panel position="top-right">
          <button type="button" className="locate" onClick={() => latest()}>
            <LocateFixed /> Dernière étape
          </button>
        </Panel>
      </ReactFlow>
      {current && (
        <section
          className="nodeSheet"
          role="dialog"
          aria-label={"Étape : " + stepName(current)}
          onKeyDown={(e) => {
            if (e.key !== "Escape") return;
            e.stopPropagation();
            pick("");
          }}
        >
          <div className="nodeHead">
            <StepState status={current.status} />
            <strong>{stepName(current)}</strong>
            <button
              type="button"
              ref={closer}
              className="iconBtn"
              aria-label="Fermer le détail"
              onClick={() => pick("")}
            >
              <X />
            </button>
          </div>
          <StepDetail step={current} steps={steps} />
        </section>
      )}
    </div>
  );
}
