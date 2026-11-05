"""Score de oportunidade (0-100) a partir dos sinais de tendência e da análise de mercado.

Componentes (todos normalizados 0-1, pesos no config):
- demanda:      vendas visíveis na amostra do ML + presença em "mais buscados" do ML
- tendencia:    nº de fontes distintas e países onde o termo apareceu. Bônus de
                "lacuna internacional": forte lá fora e com pouca oferta no Brasil.
- concorrencia: inverso do total de anúncios e da presença de Full/lojas oficiais
- margem:       margem estimada com o custo do catálogo (ou heurística sem custo)
- ticket:       preço mediano dentro da faixa ideal configurada
"""
from __future__ import annotations

import math
from statistics import median

from ..config import Config
from . import precificacao


def _lim(x: float) -> float:
    return max(0.0, min(1.0, x))


def comp_demanda(analise: dict) -> float:
    vendas = analise.get("vendas_amostra") or 0
    base = _lim(math.log10(vendas + 1) / 4)          # 10k vendas na amostra ~ 1.0
    if analise.get("em_alta_ml"):
        base = _lim(base + 0.25)
    if not vendas and analise.get("total_resultados"):
        # API às vezes não expõe vendas: usa volume de anúncios como proxy fraco de demanda
        base = max(base, _lim(math.log10(analise["total_resultados"] + 1) / 6))
    return base


def comp_tendencia(sinais: list[dict]) -> tuple[float, bool]:
    fontes = {s["fonte"] for s in sinais}
    paises = {s.get("pais") for s in sinais if s.get("pais")}
    externos = paises - {"BR", None}
    base = _lim(len(fontes) / 4 + len(paises) / 8)
    return base, bool(externos)


def comp_concorrencia(analise: dict) -> float:
    total = analise.get("total_resultados") or 0
    if total == 0:
        return 0.9  # nada anunciado: alto potencial, mas validar demanda
    saturacao = _lim(math.log10(total) / 5)          # 100k anúncios ~ saturado
    pressao = 0.5 * (analise.get("pct_full") or 0) + 0.5 * (analise.get("pct_loja_oficial") or 0)
    return _lim(1 - (0.7 * saturacao + 0.3 * pressao))


def comp_margem(cfg: Config, analise: dict, custo: float | None) -> float:
    preco = analise.get("preco_mediano")
    if not preco:
        return 0.3
    if custo is None:
        # Sem custo conhecido: assume que dá para comprar a ~40% do preço de venda
        # (regra de bolso para atacado nacional; validar com fornecedor real).
        custo = preco * 0.40
    r = precificacao.calcular(cfg, "mercadolivre", preco, precificacao.Custos(custo))
    return _lim(r.margem / 0.35)  # 35% de margem líquida ~ nota máxima


def comp_ticket(cfg: Config, analise: dict) -> float:
    preco = analise.get("preco_mediano") or 0
    lo, hi = cfg.get("score.ticket_ideal_min"), cfg.get("score.ticket_ideal_max")
    if lo <= preco <= hi:
        return 1.0
    if preco < lo:
        return _lim(preco / lo)
    return _lim(hi / preco)


def calcular(cfg: Config, analise: dict, sinais: list[dict], custo: float | None = None,
             compliance: dict | None = None) -> tuple[float, dict]:
    tendencia, externo = comp_tendencia(sinais)
    concorrencia = comp_concorrencia(analise)
    comps = {
        "demanda": comp_demanda(analise),
        "tendencia": tendencia,
        "concorrencia": concorrencia,
        "margem": comp_margem(cfg, analise, custo),
        "ticket": comp_ticket(cfg, analise),
    }
    pesos = {k: float(cfg.get(f"score.peso_{k}")) for k in comps}
    score = sum(comps[k] * pesos[k] for k in comps) / sum(pesos.values()) * 100

    lacuna = externo and concorrencia >= 0.55
    if lacuna:
        score += 8  # bônus "chegar antes": tendência lá fora, pouca oferta aqui
    if compliance:
        if compliance.get("bloqueado"):
            score = 0
        elif compliance.get("exige"):
            score *= 0.8  # exige certificação: mais barreira, menos autonomia
    detalhes = {k: round(v, 3) for k, v in comps.items()}
    detalhes["lacuna_internacional"] = lacuna
    return round(max(0.0, min(100.0, score)), 1), detalhes


def percentis(precos: list[float]) -> tuple[float | None, float | None, float | None]:
    if not precos:
        return None, None, None
    p = sorted(precos)

    def q(f: float) -> float:
        i = (len(p) - 1) * f
        lo, hi = math.floor(i), math.ceil(i)
        return p[lo] + (p[hi] - p[lo]) * (i - lo)

    return round(q(0.25), 2), round(median(p), 2), round(q(0.75), 2)
