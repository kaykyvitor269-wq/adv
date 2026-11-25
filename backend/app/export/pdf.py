"""Exportação de jogos em PDF (reportlab)."""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..lotteries.rules import get_rules

GOLD = colors.HexColor("#c9a227")
INK = colors.HexColor("#111318")


def games_pdf(lottery: str, games: list[dict], title: str = "Jogos gerados", meta: dict | None = None) -> bytes:
    rules = get_rules(lottery)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"LotoMind AI — {rules.name}")
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Title"], textColor=INK, fontSize=18)
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=8, textColor=colors.HexColor("#555555"))
    els = [Paragraph(f"LotoMind AI — {rules.name}", h), Paragraph(title, ss["Heading3"]),
           Paragraph(f"Gerado em {datetime.now():%d/%m/%Y %H:%M}" + (
               f" · estratégia: {meta.get('strategy')}" if meta and meta.get("strategy") else "") + (
               f" · semente: {meta.get('seed')}" if meta and meta.get("seed") is not None else ""), small),
           Spacer(1, 6 * mm)]
    head = ["#", "Dezenas", "P/I", "Soma", "Custo (R$)"] + ([rules.extra_name] if rules.extra_name else [])
    rows = [head]
    total = 0.0
    for i, g in enumerate(games, 1):
        nums = [int(n) for n in g["numbers"]]
        ev = sum(1 for n in nums if n % 2 == 0)
        cost = float(g.get("cost") or rules.bet_cost(len(nums), len(g.get("extras") or []) if lottery == "maismilionaria" else 0))
        total += cost
        row = [str(i), " ".join(f"{n:02d}" for n in nums), f"{ev}/{len(nums) - ev}", str(sum(nums)), f"{cost:.2f}"]
        if rules.extra_name:
            row.append(", ".join(str(x) for x in (g.get("extras") or [])) or "—")
        rows.append(row)
    rows.append(["", "Total", "", "", f"{total:.2f}"] + ([""] if rules.extra_name else []))
    t = Table(rows, repeatRows=1, colWidths=None)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), GOLD),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (1, 1), (1, -1), "Courier-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f4f1e6")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]))
    els += [t, Spacer(1, 6 * mm), Paragraph(
        "Aviso: em sorteios justos todas as combinações de mesmo tamanho têm a mesma probabilidade. Estes jogos não têm "
        "chance maior de premiação; as estratégias controlam apenas a distribuição e a diversidade da carteira. "
        f"Preços de referência: confira a tabela vigente da Caixa. Jogue com responsabilidade.", small)]
    doc.build(els)
    return buf.getvalue()
