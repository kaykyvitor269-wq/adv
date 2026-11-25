"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/Shell";
import { Balls, Card, ErrorBox, Loading } from "@/components/ui";
import { api, downloadPdf, fmtBRL, fmtDateTime, getToken, setToken } from "@/lib/api";
import { useLottery } from "@/lib/lottery";

export default function Favorites() {
  const { lotteries } = useLottery();
  const [email, setEmail] = useState<string | null>(null);
  const [items, setItems] = useState<any[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState({ email: "", password: "" });
  const [mode, setMode] = useState<"login" | "register">("login");

  const load = async () => {
    setErr(null);
    try { const me = await api("/auth/me"); setEmail(me.email); setItems(await api("/favorites")); }
    catch (e: any) { if (e.status === 401) { setToken(null); setEmail(null); } else setErr(e.message); }
  };
  useEffect(() => { if (getToken()) load(); }, []);

  const auth = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    try { const r = await api(`/auth/${mode}`, { method: "POST", json: form, auth: false }); setToken(r.token); await load(); }
    catch (e: any) { setErr(e.message); }
  };
  const remove = async (id: number) => { try { await api(`/favorites/${id}`, { method: "DELETE" }); setItems((it) => (it || []).filter((x) => x.id !== id)); } catch (e: any) { setErr(e.message); } };
  const name = (s: string) => lotteries.find((l) => l.slug === s)?.name || s;
  const groups = (items || []).reduce((acc: Record<string, any[]>, f) => { (acc[f.lottery] ||= []).push(f); return acc; }, {});

  if (!email) return (
    <div>
      <PageHeader title="Jogos Favoritos" subtitle="Entre para salvar e exportar seus jogos. Senhas armazenadas com hash scrypt." />
      <Card className="max-w-md" title={mode === "login" ? "Entrar" : "Criar conta"}>
        <form className="space-y-3" onSubmit={auth}>
          <input className="input" type="email" required placeholder="e-mail" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="email" />
          <input className="input" type="password" required minLength={8} placeholder="senha (mín. 8 caracteres)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {err && <ErrorBox message={err} />}
          <button className="btn btn-gold w-full justify-center">{mode === "login" ? "Entrar" : "Cadastrar"}</button>
          <button type="button" className="text-xs text-muted hover:text-gold" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "Não tem conta? Cadastre-se" : "Já tem conta? Entrar"}</button>
        </form>
      </Card>
    </div>
  );

  return (
    <div>
      <PageHeader title="Jogos Favoritos" subtitle={`Conectado como ${email}`} right={<button className="btn btn-ghost" onClick={() => { setToken(null); setEmail(null); setItems(null); }}>Sair</button>} />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      {!items ? <Loading /> : items.length === 0 ? <div className="card p-6 text-sm text-muted">Nenhum favorito ainda. Gere jogos no Gerador e clique em “Favoritar”.</div> : (
        <div className="space-y-4">
          {Object.entries(groups).map(([lot, list]) => (
            <Card key={lot} title={`${name(lot)} (${list.length})`} subtitle={`Total ${fmtBRL(list.reduce((a, f) => a + f.cost, 0))}`}
              right={<button className="btn btn-ghost !py-1.5 text-xs" onClick={() => downloadPdf(lot, list.map((f) => ({ numbers: f.numbers, extras: f.extras, cost: f.cost })), { title: "Jogos favoritos" }).catch((e) => setErr(e.message))}>Exportar PDF</button>}>
              <ul className="divide-y divide-line/60">{list.map((f) => (
                <li key={f.id} className="py-3 flex flex-col md:flex-row md:items-center gap-3">
                  <div className="flex-1"><Balls numbers={f.numbers} />{f.extras && <div className="text-xs text-muted mt-1">Extras: {f.extras.join(", ")}</div>}</div>
                  <div className="text-xs text-muted">{f.strategy} · {fmtBRL(f.cost)} · {fmtDateTime(f.created_at)}</div>
                  <button className="btn btn-ghost !py-1 text-xs" onClick={() => remove(f.id)}>Remover</button>
                </li>))}
              </ul>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
