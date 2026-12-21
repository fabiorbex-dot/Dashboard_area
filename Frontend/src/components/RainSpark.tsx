type Props = { values: number[] };

/** Mini bar chart for 48h precip (HTML #wc stand-in). */
export function RainSpark({ values }: Props) {
  if (!values.length) return null;
  const max = Math.max(...values, 0.5);
  const w = 260;
  const h = 56;
  const gap = 1;
  const bw = Math.max(1, (w - gap * values.length) / values.length);
  return (
    <svg width="100%" height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Pioggia oraria 48 h">
      {values.map((v, i) => {
        const bh = (v / max) * (h - 4);
        return (
          <rect
            key={i}
            x={i * (bw + gap)}
            y={h - bh}
            width={bw}
            height={bh}
            fill="#3896dc"
            rx={1}
          />
        );
      })}
    </svg>
  );
}
