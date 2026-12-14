"use client";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
} from "@xyflow/react";
import {
  Database,
  GitBranch,
  Box,
  FileCode,
  ShieldCheck,
  Cpu,
  Check,
  FlaskConical,
  Radio,
  Plug,
  Cloud,
  Workflow,
} from "lucide-react";
import { useState } from "react";
import { labels, type Step } from "./types";
const icons: Record<string, typeof Box> = {
  database: Database,
  agent: Cpu,
  model: Cpu,
  file: FileCode,
  security: ShieldCheck,
  repository: GitBranch,
  git: GitBranch,
  test: FlaskConical,
  status: Check,
  api: Radio,
  service: Plug,
  deployment: Cloud,
};
function Card({ data }: { data: { step: Step } }) {
  const s = data.step,
    Icon = icons[s.kind] || Workflow;
  return (
    <div className={"step " + s.status}>
      <Handle type="target" position={Position.Top} />
      <Icon />
      <span>{labels[s.label] || s.label}</span>
      <i />
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
const nodeTypes = { card: Card };
export default function Graph({
  steps,
  light,
}: {
  steps: Step[];
  light: boolean;
}) {
  const [selected, pick] = useState("");
  const current = steps.find((s) => s.id === selected) || steps.at(-1);
  const nodes = steps.map((s, i) => ({
    id: s.id,
    type: "card",
    width: 238,
    height: 46,
    position: { x: 0, y: i * 69 },
    data: { step: s },
  }));
  const edges = steps.flatMap((s) =>
    s.depends.map((d) => ({
      source: d,
      target: s.id,
      id: d + s.id,
      animated: s.status === "running",
      style: {
        stroke: s.status === "running" ? "#ff6500" : "#777",
        strokeWidth: 1.6,
      },
    })),
  );
  return (
    <div className="graph">
      <div className="flow">
        <ReactFlow
          key={nodes.length}
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          colorMode={light ? "light" : "dark"}
          fitView
          fitViewOptions={{ padding: 0.13, maxZoom: 1.1 }}
          minZoom={0.25}
          nodesDraggable={false}
          nodesConnectable={false}
          onNodeClick={(_, n) => pick(n.id)}
        >
          <Background gap={18} size={1} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      {current && (
        <section className="details">
          <div className="flex items-center justify-between">
            <b>{labels[current.label] || current.label}</b>
            <small>{labels[current.status]}</small>
          </div>
          <p>
            {new Date(current.start).toLocaleTimeString("fr-FR")}{" "}
            {current.duration != null && " · " + current.duration + " ms"}
          </p>
          {current.depends.map((d) => (
            <p key={d}>Après {steps.find((s) => s.id === d)?.label}</p>
          ))}
          {[current.source, current.proof, current.error]
            .filter(Boolean)
            .map((v, i) => (
              <code key={i}>{v}</code>
            ))}
        </section>
      )}
    </div>
  );
}
