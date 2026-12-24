/** Draggable, keyboard-operable edge of a resizable panel. */
export function Grip({
  label,
  value,
  min,
  max,
  sign,
  change,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  sign: 1 | -1;
  change: (n: number) => void;
}) {
  const clamp = (n: number) => Math.round(Math.max(min, Math.min(max, n)));
  return (
    <div
      className="grip"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onKeyDown={(e) => {
        const d = e.key === "ArrowRight" ? 16 : e.key === "ArrowLeft" ? -16 : 0;
        if (d) change(clamp(value + d * sign));
      }}
      onPointerDown={(e) => {
        const from = e.clientX;
        const node = e.currentTarget;
        node.setPointerCapture(e.pointerId);
        node.onpointermove = (m) =>
          change(clamp(value + (m.clientX - from) * sign));
        node.onlostpointercapture = () => (node.onpointermove = null);
      }}
    />
  );
}
