"use client";
import { useCallback, useEffect, useState } from "react";

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function detailToText(d: unknown): string {
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x: { msg?: string; loc?: unknown[] }) => `${(x.loc || []).slice(1).join(".")}: ${x.msg}`).join("; ");
  return "Erro inesperado.";
}

export function getToken(): string | null {
  try { return localStorage.getItem("lotomind_token"); } catch { return null; }
}
export function setToken(t: string | null) {
  try { if (t) localStorage.setItem("lotomind_token", t); else localStorage.removeItem("lotomind_token"); } catch {}
}

export async function api<T = any>(path: string, init?: RequestInit & { json?: unknown; auth?: boolean }): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init?.json !== undefined) headers["Content-Type"] = "application/json";
  const tok = getToken();
  if (tok && init?.auth !== false) headers["Authorization"] = `Bearer ${tok}`;
  const res = await fetch(`/api${path}`, {
    ...init, headers: { ...headers, ...(init?.headers as Record<string, string> || {}) },
    body: init?.json !== undefined ? JSON.stringify(init.json) : init?.body,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { msg = detailToText((await res.json()).detail); } catch {}
    if (res.status === 502 || res.status === 504) msg = "Backend indisponível. Verifique se a API está em execução.";
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

export function useApi<T = any>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const load = useCallback(() => {
    if (!path) { setLoading(false); return; }
    setLoading(true); setError(null);
    api<T>(path).then(setData).catch((e) => setError(e.message)).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load };
}

export async function downloadPdf(lottery: string, games: { numbers: number[]; extras?: number[] | null; cost?: number }[],
  meta: { title?: string; strategy?: string; seed?: number }) {
  const blob = await api<Blob>("/export/pdf", { method: "POST", json: { lottery, games, ...meta } });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = `lotomind-${lottery}.pdf`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const fmtInt = (n: number | null | undefined) => n == null ? "—" : n.toLocaleString("pt-BR");
export const fmtNum = (n: number | null | undefined, d = 2) => n == null ? "—" : n.toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
export const fmtBRL = (n: number | null | undefined) => n == null ? "—" : n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
export const fmtPct = (n: number | null | undefined, d = 1) => n == null ? "—" : `${(n * 100).toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d })}%`;
export const fmtDate = (s: string | null | undefined) => !s ? "—" : new Date(s.length === 10 ? s + "T12:00:00" : s).toLocaleDateString("pt-BR");
export const fmtDateTime = (s: string | null | undefined) => !s ? "—" : new Date(s).toLocaleString("pt-BR");
export const pad = (n: number) => String(n).padStart(2, "0");
