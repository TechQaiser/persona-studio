import React from "react";

/* Small SVG country flags. Windows ships no flag emoji, so Chrome there shows
 * "GB" for the emoji; these look the same everywhere. A country without one
 * here renders nothing, and the grid still shows its two-letter code. */
const bands = (dir, colors) => colors.map((c, i) => {
  const n = colors.length;
  return dir === "h"
    ? <rect key={i} x="0" y={(14 / n) * i} width="20" height={14 / n + 0.1} fill={c} />
    : <rect key={i} x={(20 / n) * i} y="0" width={20 / n + 0.1} height="14" fill={c} />;
});
const star = (cx, cy, r, fill, rot = 0) => {
  const pts = [...Array(10)].map((_, i) => {
    const a = ((i * 36 - 90 + rot) * Math.PI) / 180, q = i % 2 ? r * 0.4 : r;
    return `${(cx + q * Math.cos(a)).toFixed(2)},${(cy + q * Math.sin(a)).toFixed(2)}`;
  });
  return <polygon points={pts.join(" ")} fill={fill} />;
};

const FLAGS = {
  DE: () => bands("h", ["#000", "#D00", "#FFCE00"]),
  FR: () => bands("v", ["#0055A4", "#fff", "#EF4135"]),
  IT: () => bands("v", ["#009246", "#fff", "#CE2B37"]),
  NL: () => bands("h", ["#AE1C28", "#fff", "#21468B"]),
  ES: () => <>{bands("h", ["#AA151B", "#F1BF00", "#F1BF00", "#AA151B"])}</>,
  IN: () => <>{bands("h", ["#FF9933", "#fff", "#138808"])}<circle cx="10" cy="7" r="1.8" fill="none" stroke="#000080" strokeWidth=".6" /></>,
  PK: () => <><rect width="20" height="14" fill="#01411C" /><rect width="5" height="14" fill="#fff" />
    <circle cx="12" cy="7.2" r="3.6" fill="#fff" /><circle cx="13.1" cy="6.4" r="3.2" fill="#01411C" />{star(14.4, 4.9, 1.5, "#fff", 20)}</>,
  TR: () => <><rect width="20" height="14" fill="#E30A17" /><circle cx="7.5" cy="7" r="3.5" fill="#fff" />
    <circle cx="8.4" cy="7" r="2.8" fill="#E30A17" />{star(12.2, 7, 1.7, "#fff", -90)}</>,
  US: () => <>{[...Array(7)].map((_, i) => <rect key={i} y={i * 2} width="20" height="2" fill={i % 2 ? "#fff" : "#B22234"} />)}
    <rect width="9" height="8" fill="#3C3B6E" />
    {[1.5, 3.5, 5.5, 7.5].flatMap(x => [1.6, 4, 6.4].map(y => <circle key={x + "-" + y} cx={x} cy={y} r=".5" fill="#fff" />))}</>,
  GB: () => <><rect width="20" height="14" fill="#012169" />
    <path d="M0 0L20 14M20 0L0 14" stroke="#fff" strokeWidth="2.8" /><path d="M0 0L20 14M20 0L0 14" stroke="#C8102E" strokeWidth="1.1" />
    <path d="M10 0V14M0 7H20" stroke="#fff" strokeWidth="4.6" /><path d="M10 0V14M0 7H20" stroke="#C8102E" strokeWidth="2.6" /></>,
};

export default function Flag({ country }) {
  const draw = FLAGS[(country || "").toUpperCase()];
  if (!draw) return null;
  return (
    <svg width="18" height="12.6" viewBox="0 0 20 14" aria-hidden="true"
      style={{ borderRadius: 2.5, flex: "none", boxShadow: "0 0 0 1px rgba(128,128,160,.35)" }}>
      {draw()}
    </svg>
  );
}
