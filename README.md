# LotoMind AI

Plataforma de inteligência estatística para as loterias da Caixa: **Lotofácil, Mega-Sena, Quina,
Lotomania, Dupla Sena, Dia de Sorte, Timemania e +Milionária**.

- Coleta automática e auditável dos resultados **oficiais** (API pública do Portal Loterias Caixa).
- Motor estatístico com comparação ao valor teórico e testes de hipótese.
- Probabilidades **exatas** (aritmética racional) para qualquer tamanho de aposta.
- Gerador estratégico com orçamento, 7 estratégias, métricas de carteira e simulação Monte Carlo.
- Backtesting walk-forward com rateio oficial, teste pareado contra a geração uniforme e diagnóstico de overfitting.
- **LotoMind Intelligence**: agente determinístico que responde perguntas com dados do banco e cálculo — sem IA generativa e sem previsões inventadas.
- Dashboard dark premium (Next.js + Tailwind + Recharts), favoritos com login e exportação em PDF.

> Em sorteios justos, todas as combinações válidas de mesmo tamanho têm a mesma probabilidade.
> O LotoMind não promete aumentar a chance de um jogo; ele mede, explica e otimiza custo, cobertura e diversidade.

## Arquitetura e tecnologias

| Camada | Tecnologia |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Recharts |
| API | Python 3.13, FastAPI, Pydantic v2 |
| Cálculo | NumPy, SciPy, `fractions` (probabilidades exatas) |
| Banco | PostgreSQL 17 (SQLite em desenvolvimento/testes) via SQLAlchemy 2 |
| Agendamento | APScheduler em processo *worker* dedicado |
| Infra | Docker Compose, logs JSON estruturados, healthchecks, GitHub Actions |

Detalhes, diagrama e garantias de confiabilidade: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

```
backend/
  app/
    core/          config, banco, logs JSON, segurança (scrypt + JWT)
    lotteries/     regras declarativas de cada modalidade (universo, apostas, faixas, preços)
    collector/     cliente Caixa (retry, backoff, circuit breaker) + importador idempotente
    analytics/     DrawSet NumPy, estatística, probabilidade exata, apuração de prêmios
    generator/     estratégias, orçamento, métricas de carteira, Monte Carlo
    backtest/      validação walk-forward
    intelligence/  agente LotoMind Intelligence + relatórios
    export/        PDF (reportlab)
    api/           rotas REST, schemas de validação, rate limit
    scheduler.py   sincronização periódica + revalidação após novos concursos
    worker.py      processo dedicado do agendador
    cli.py         `sync` / `status`
  tests/           117 testes (matemática, coletor, estatística, gerador, backtest, API, PostgreSQL)
frontend/
  app/             painel, estatísticas, gerador, backtest, inteligência, favoritos, dados & coleta
  components/      UI e gráficos
  lib/             cliente da API e contexto de modalidade
docker-compose.yml PostgreSQL + api + worker + web
```

## Como executar

### Docker (produção/local completo)

```bash
cp .env.example .env            # defina POSTGRES_PASSWORD, JWT_SECRET e ADMIN_TOKEN
docker compose up -d --build
# Web: http://localhost:3000  ·  API: http://localhost:8000/docs
```

O *worker* inicia a importação do histórico imediatamente e depois verifica novos concursos a cada
`SYNC_INTERVAL_MINUTES`. A primeira carga completa (~24 mil concursos) leva de 20 a 40 minutos;
o progresso aparece em **Dados & Coleta**. Para acelerar, rode manualmente:

```bash
docker compose exec api python -m app.cli sync                 # todas as modalidades
docker compose exec api python -m app.cli sync --lottery megasena
docker compose exec api python -m app.cli status
```

### Vercel (Vercel Services — frontend e backend no mesmo domínio)

O `vercel.json` da raiz declara dois serviços em um único projeto Vercel:

| Serviço | Pasta | Rota pública |
|---|---|---|
| `web` (Next.js) | `frontend/` | `/` (todas as rotas que não são da API) |
| `api` (FastAPI, `app.main:app`) | `backend/` | `/api/*`, `/docs`, `/openapi.json` |

O backend recebe o caminho original (`/api/...`), que já é o prefixo das rotas FastAPI. O frontend
chama `/api/...` de forma relativa, portanto usa o mesmo domínio em produção sem configurar URL.

1. Importe o repositório na Vercel. **Root Directory**: raiz do repositório (vazio). Se o painel não
   detectar automaticamente, selecione o Framework Preset **Services**.
2. Crie um PostgreSQL (ex.: Neon pelo Marketplace da Vercel) e confirme que `DATABASE_URL` existe no
   projeto. URLs `postgres://` e `postgresql://` são convertidas automaticamente para o driver psycopg.
3. Defina as variáveis: `DATABASE_URL`, `JWT_SECRET`, `ADMIN_TOKEN` (opcionais: `PRICE_<SLUG>`, `LOG_LEVEL`).
   Na Vercel o agendador interno fica desligado por padrão (`SCHEDULER_ENABLED`), pois funções não
   mantêm processos contínuos.
4. Faça o deploy (push na branch conectada, ou `vercel deploy` na raiz).
5. Importe e mantenha o histórico atualizado com o workflow **Sincronizar resultados oficiais**
   (`.github/workflows/sync-results.yml`): crie o secret de repositório `DATABASE_URL` (o mesmo banco da
   Vercel) e execute-o uma vez em *Actions → Run workflow* para a carga inicial. Depois ele roda sozinho
   após os sorteios e revalida as estratégias quando há concursos novos. Se a CDN da Caixa recusar os IPs
   dos servidores do GitHub (HTTP 403 no resumo da execução), registre um runner self-hosted no Brasil e
   crie a variável de repositório `SYNC_RUNNER=self-hosted`. Alternativa manual:
   `cd backend && DATABASE_URL=... python -m app.cli sync --revalidate`.

Teste local idêntico ao roteamento da Vercel: `vercel dev` na raiz do repositório.

### Desenvolvimento

```bash
cd backend && pip install -r requirements.txt
python -m app.cli sync --lottery lotofacil         # importa dados oficiais (SQLite ./lotomind.db)
uvicorn app.main:app --reload --port 8000

cd frontend && npm install && npm run dev           # http://localhost:3000 (proxy /api → :8000)
```

### Testes

```bash
cd backend && python -m pytest -q
DATABASE_URL=postgresql+psycopg://user:pass@host/db python -m pytest tests/test_postgres.py   # trigger de imutabilidade
cd frontend && npx tsc --noEmit && npm run build
```

Os testes usam payloads **sintéticos** no formato da API Caixa (servidor HTTP simulado), nunca dados
apresentados como oficiais. Eles cobrem: probabilidades contra as odds oficiais publicadas, apuração
de apostas múltiplas, idempotência, recuperação de falhas, imutabilidade, ausência de vazamento de
futuro no backtest, validação de entradas, autenticação e isolamento de favoritos entre usuários.

## API (resumo)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/lotteries` | Regras + status de coleta de cada modalidade |
| GET | `/api/lotteries/{slug}/contests` | Concursos oficiais (paginado) |
| GET | `/api/lotteries/{slug}/stats/{frequency\|delays\|parity\|ranges\|sums\|repetition\|consecutive\|spatial}` | `?window=` ou `?start=&end=` |
| GET | `/api/lotteries/{slug}/stats/overview` · `/persistence` · `/combinations?size=` · `/intersection?a=&b=` | |
| GET | `/api/lotteries/{slug}/probability?k=&extras=` | Probabilidades exatas |
| POST | `/api/generate` | Gerador estratégico |
| POST | `/api/backtest` · GET `/api/backtests` | Backtesting |
| POST | `/api/intelligence/ask` · GET `/api/intelligence/report/{slug}` | Central de Inteligência |
| GET | `/api/sync/status` · `/api/sync/errors` · POST `/api/sync/{slug}` (header `X-Admin-Token`) | Coleta |
| POST | `/api/auth/register` · `/api/auth/login` · CRUD `/api/favorites` · POST `/api/export/pdf` | Usuário |

Documentação interativa: `/docs` (OpenAPI).

## Limitações conhecidas (transparência)

- **Preços**: tabela de referência vigente desde 07/2025, configurável por `PRICE_<SLUG>`. O backtest aplica o preço atual a concursos antigos e usa prêmios nominais (sem correção monetária).
- **Faixas acumuladas** não têm valor observável no backtest e são contadas à parte (`unvalued_prizes`).
- **Timemania**: o prêmio do Time do Coração não é simulado (a lista oficial de times não é exposta pela API).
- **Anomalias da fonte** são rejeitadas, não corrigidas. Ex.: a API oficial retorna 8 dezenas para o concurso 1307 da Timemania; ele fica registrado em `collection_errors` para revisão manual e fora das estatísticas.
- **+Milionária**: o custo segue `C(n,6)·C(t,2)·preço`; confira no portal as combinações de dezenas/trevos aceitas.

Jogue com responsabilidade. Loterias têm valor esperado negativo para o apostador.
