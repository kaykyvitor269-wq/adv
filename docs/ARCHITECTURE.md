# LotoMind AI — Arquitetura

## Visão geral

```mermaid
flowchart LR
  CAIXA[(API oficial<br/>Loterias Caixa)] -->|HTTPS + retry/backoff<br/>circuit breaker| COL[Coletor<br/>collector/]
  subgraph Backend [FastAPI · Python]
    COL -->|upsert idempotente<br/>dezenas imutáveis| DB[(PostgreSQL)]
    DB --> DATA[analytics/data.py<br/>DrawSet NumPy, somente leitura]
    DATA --> STATS[Motor estatístico<br/>stats.py · probability.py · scoring.py]
    DATA --> GEN[Gerador estratégico<br/>generator/]
    DATA --> BT[Backtesting walk-forward<br/>backtest/]
    STATS & GEN & BT --> AG[LotoMind Intelligence<br/>intelligence/agent.py]
    AG -->|auditoria| LOG[(analysis_logs)]
    API[REST /api] --- STATS & GEN & BT & AG
  end
  WORKER[Worker agendado<br/>APScheduler] -->|a cada 30 min| COL
  WORKER -->|novos concursos → revalida estratégias| BT
  WEB[Next.js · React · Tailwind · Recharts] -->|/api rewrite| API
```

## Princípios

| Princípio | Como é garantido |
|---|---|
| Não inventar resultados | Única fonte é a API oficial. Falha → `SyncRun.status=failed` + `CollectionError`; endpoints respondem 503 “sem dados oficiais”. Payload inconsistente com as regras é rejeitado, nunca “corrigido”. |
| Sem duplicidade | `UNIQUE(lottery, number)` + upsert idempotente + lock por modalidade. |
| Resultados imutáveis | Importador nunca sobrescreve dezenas (divergência vira `conflict`); no PostgreSQL um *trigger* recusa UPDATE das dezenas e DELETE. O agente só tem acesso de leitura (`DrawSet`). |
| Recuperação de falhas | Retentativas com backoff exponencial + jitter, circuit breaker, concursos ausentes reprocessados na próxima execução, rateio incompleto (`prizes_complete=false`) atualizado depois. |
| Rastreabilidade | `sync_runs` (origem, horário, contagens), `collection_errors`, `payload_sha256` por concurso, `analysis_logs` para cada resposta/relatório, semente registrada em cada geração. |
| Oficial × simulado | Tabelas separadas (`contests/prize_tiers` × `generation_runs/backtest_runs/saved_games`); simulações Monte Carlo são rotuladas “SIMULADO”. |
| Honestidade estatística | Toda métrica vem com o valor teórico; testes de hipótese (χ², aderência hipergeométrica, persistência entre janelas); backtest pareado por concurso com Bonferroni e diagnóstico de overfitting. |

## Fluxo de dados

1. **Coleta** (`collector/importer.py`): busca o último concurso, calcula os ausentes (`1..último` − armazenados) e os de rateio incompleto, baixa em paralelo, valida com as regras da modalidade e grava em lotes.
2. **Carga analítica** (`analytics/data.py`): converte o histórico em matrizes NumPy com cache invalidado por (contagem, máximo, `updated_at`).
3. **Análise** (`analytics/stats.py`): frequência (janelas e períodos), atrasos, paridade, faixas, soma, repetição, consecutivas, distribuição espacial, pares/trios, interseção e teste de persistência preditiva.
4. **Probabilidade exata** (`analytics/probability.py`): hipergeométrica com `fractions.Fraction`; apostas múltiplas, Dupla Sena (2 sorteios independentes), trevos da +Milionária.
5. **Apuração** (`analytics/scoring.py`): conta, por faixa oficial, quantas apostas simples de uma aposta múltipla seriam premiadas — `C(m,h)·C(k−m,d−h)`.
6. **Geração** (`generator/`): 7 estratégias + orçamento + métricas de carteira + Monte Carlo vetorizado.
7. **Backtesting** (`backtest/engine.py`): walk-forward sem vazamento (`DrawSet.slice(0, i)`), apurado com rateio oficial.
8. **Agente** (`intelligence/agent.py`): roteador de intenções em PT-BR → ferramentas de cálculo; respostas com proveniência.

## Por que não há “previsão”

Num sorteio justo sem reposição, toda combinação de *d* dezenas tem probabilidade `1/C(N,d)`. O sistema
testa empiricamente essa hipótese (χ², persistência de frequência entre janelas, backtesting contra
geração uniforme) e reporta o resultado — inclusive quando há desvio histórico, como o da Lotofácil
no histórico completo (que desaparece nos últimos concursos). O que pode ser otimizado de forma
legítima é a **carteira**: custo, cobertura de dezenas/pares e sobreposição, que alteram a chance de
“ao menos um prêmio” e a variância, nunca o valor esperado por real apostado.

## Machine learning

Nenhum modelo de ML é usado para escolher dezenas, porque a validação fora da amostra (persistência
e backtesting) não mostra sinal preditivo. A arquitetura permite adicionar um modelo como nova
estratégia em `generator/strategies.py`; ele seria avaliado automaticamente pelo mesmo backtesting
pareado, que é o critério de aceitação.
