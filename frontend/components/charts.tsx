"use client";
import {
  Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { fmtNum, fmtPct } from "@/lib/api";


// Paleta validada (scripts/validate_palette.js, modo escuro, superfície #12141a)
export const C = { gold: "#b38d24", blue: "#4f8ef7", grid: "#232733", axis: "#8a91a3", text: "#e8e9ee" };
const tip = { contentStyle: { background: "#0d0f14", border: "1px solid #2b3040", borderRadius: 10, fontSize: 12, color: C.text },
  labelStyle: { color: C.axis }, cursor: { fill: "rgba(255,255,255,.04)" } };
const axis = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: { stroke: C.grid } };

export function FrequencyChart({ items, expected, height = 260 }: { items: { number: number; count: number; deviation: number }[]; expected: number; height?: number }) {
  return (
    <div style={{ height: height + 22 }} role="img" aria-label="Frequência por dezena com linha do valor esperado">
      <ResponsiveContainer height={height}>
        <BarChart data={items} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey="number" {...axis} interval="preserveStartEnd" minTickGap={4} />
          <YAxis {...axis} />
          <Tooltip {...tip} formatter={(v: any, _n, p: any) => [`${v} (${p.payload.deviation >= 0 ? "+" : ""}${fmtPct(p.payload.deviation)} vs esperado)`, "Aparições"]}
            labelFormatter={(l) => `Dezena ${String(l).padStart(2, "0")}`} />
          <ReferenceLine y={expected} stroke={C.blue} strokeDasharray="4 4" strokeWidth={2} />
          <Bar dataKey="count" name="Aparições" fill={C.gold} radius={[4, 4, 0, 0]} animationDuration={400} />
        </BarChart>
      </ResponsiveContainer>
      <div className="flex gap-4 text-[11px] text-muted mt-1 pl-2">
        <span><span className="inline-block w-2.5 h-2.5 rounded-sm align-middle mr-1" style={{ background: C.gold }} />Aparições observadas</span>
        <span><span className="inline-block w-4 border-t-2 border-dashed align-middle mr-1" style={{ borderColor: C.blue }} />Esperado num sorteio uniforme ({fmtNum(expected, 1)})</span>
      </div>
    </div>
  );
}

export function CompareChart({ items, xKey, height = 240, observedLabel = "Observado", expectedLabel = "Teórico" }:
  { items: any[]; xKey: string; height?: number; observedLabel?: string; expectedLabel?: string }) {
  return (
    <div style={{ height }} role="img" aria-label={`${observedLabel} versus ${expectedLabel}`}>
      <ResponsiveContainer>
        <BarChart data={items} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barGap={2}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey={xKey} {...axis} />
          <YAxis {...axis} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
          <Tooltip {...tip} formatter={(v: any, n) => [fmtPct(v as number), n]} />
          <Legend wrapperStyle={{ fontSize: 12, color: C.axis }} iconType="circle" />
          <Bar name={observedLabel} dataKey="observed_pct" fill={C.gold} radius={[4, 4, 0, 0]} />
          <Bar name={expectedLabel} dataKey="expected_pct" fill={C.blue} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Histogram({ items, height = 220, refX }: { items: { from: number; to: number; count: number }[]; height?: number; refX?: number }) {
  const data = items.map((x) => ({ ...x, label: `${x.from}` }));
  return (
    <div style={{ height }} role="img" aria-label="Histograma">
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 22, right: 8, left: -12, bottom: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey="label" {...axis} />
          <YAxis {...axis} />
          <Tooltip {...tip} labelFormatter={(_l, p: any) => p?.[0] ? `Soma ${p[0].payload.from}–${p[0].payload.to - 1}` : ""} formatter={(v: any) => [v, "Sorteios"]} />
          {refX != null && <ReferenceLine x={String(data.reduce((b, x) => Math.abs(x.from - refX) < Math.abs(b.from - refX) ? x : b, data[0])?.from)} stroke={C.blue} strokeDasharray="4 4" label={{ value: "média teórica", fill: C.blue, fontSize: 11, position: "top" }} />}
          <Bar dataKey="count" fill={C.gold} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function SimpleBars({ items, xKey, yKey, height = 220, name, format }: { items: any[]; xKey: string; yKey: string; height?: number; name: string; format?: (v: number) => string }) {
  return (
    <div style={{ height }} role="img" aria-label={name}>
      <ResponsiveContainer>
        <BarChart data={items} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey={xKey} {...axis} interval={0} tick={{ fontSize: 10 }} />
          <YAxis {...axis} tickFormatter={format} domain={["auto", "auto"]} />
          <Tooltip {...tip} formatter={(v: any) => [format ? format(v) : v, name]} />
          <Bar dataKey={yKey} name={name} fill={C.gold} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
