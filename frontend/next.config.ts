import type { NextConfig } from "next";

// Na Vercel (Vercel Services), o roteamento /api/* → FastAPI é feito pelo vercel.json da raiz,
// no mesmo domínio: o navegador chama "/api/..." e a requisição nunca chega ao Next.js.
// Fora da Vercel (desenvolvimento local e Docker), o Next.js faz o proxy de /api para BACKEND_URL.
const onVercel = !!process.env.VERCEL;
const backend = process.env.BACKEND_URL || "http://localhost:8000";

const config: NextConfig = {
  // "standalone" é usado pela imagem Docker; a Vercel usa o próprio formato de build.
  output: onVercel ? undefined : "standalone",
  poweredByHeader: false,
  async rewrites() {
    if (onVercel) return [];
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};
export default config;
