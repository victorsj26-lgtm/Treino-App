"""Cálculo de tarifas, lucro e preço mínimo/ideal por marketplace.

Os valores de tarifa vêm do config.yaml (marcados como CONFERIR). Quando o
token do Mercado Livre está disponível, o agente consulta a tarifa real via
API (/sites/MLB/listing_prices) e ela tem prioridade sobre o config.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from ..config import Config


@dataclass
class Custos:
    custo_produto: float
    embalagem: float = 2.50
    frete_entrada: float = 0.0     # custo para buscar o produto no fornecedor (rateado)


@dataclass
class Resultado:
    preco: float
    tarifa: float
    frete_vendedor: float
    imposto: float
    custo_total: float
    lucro: float
    margem: float

    def dict(self) -> dict:
        return {k: round(v, 2) for k, v in asdict(self).items()}


def tarifa_ml(cfg: Config, preco: float, premium: bool = False, tarifa_api: float | None = None) -> tuple[float, float]:
    """Retorna (tarifa_venda, frete_pago_pelo_vendedor) no Mercado Livre."""
    t = cfg.get("mercadolivre.tarifas")
    if tarifa_api is not None:
        tarifa = tarifa_api
    else:
        comissao = t["comissao_premium"] if premium else t["comissao_classico"]
        tarifa = preco * comissao
        if preco < t["limite_custo_fixo"]:
            tarifa += t["custo_fixo_abaixo_limite"]
    frete = t["frete_vendedor_acima_limite"] if preco >= t["limite_custo_fixo"] else 0.0
    return tarifa, frete


def tarifa_shopee(cfg: Config, preco: float) -> tuple[float, float]:
    t = cfg.get("shopee.tarifas")
    faixa = next(f for f in t["faixas"] if preco <= f["ate"])
    tarifa = preco * faixa["comissao"] + faixa["fixo"]
    if cfg.get("shopee.vendedor_cpf"):
        tarifa += t.get("adicional_cpf", 0.0)
    return tarifa, 0.0  # frete grátis da Shopee já está embutido na comissão


def aliquota_imposto(cfg: Config) -> float:
    return 0.0 if cfg.get("meta.regime_tributario") == "mei" else float(cfg.get("meta.aliquota_simples", 0))


def calcular(cfg: Config, marketplace: str, preco: float, custos: Custos, premium: bool = False,
             tarifa_api: float | None = None) -> Resultado:
    if marketplace == "mercadolivre":
        tarifa, frete = tarifa_ml(cfg, preco, premium, tarifa_api)
    elif marketplace == "shopee":
        tarifa, frete = tarifa_shopee(cfg, preco)
    else:
        raise ValueError(f"marketplace desconhecido: {marketplace}")
    imposto = preco * aliquota_imposto(cfg)
    custo_total = custos.custo_produto + custos.embalagem + custos.frete_entrada + tarifa + frete + imposto
    lucro = preco - custo_total
    return Resultado(preco, tarifa, frete, imposto, custo_total, lucro, lucro / preco if preco else 0.0)


def preco_minimo(cfg: Config, marketplace: str, custos: Custos, premium: bool = False) -> float:
    """Menor preço que respeita margem mínima E lucro mínimo por venda (busca numérica,
    porque as tarifas têm degraus por faixa de preço)."""
    margem_min = float(cfg.get("limites.margem_minima"))
    lucro_min = float(cfg.get("limites.lucro_minimo_por_venda"))
    preco = max(1.0, custos.custo_produto)
    while preco < 100000:
        r = calcular(cfg, marketplace, preco, custos, premium)
        if r.lucro >= lucro_min and r.margem >= margem_min:
            return _arredondar_psicologico(preco)
        preco += 0.5 if preco < 200 else 2.0
    raise ValueError("Não foi possível encontrar preço viável")


def preco_sugerido(cfg: Config, marketplace: str, custos: Custos, preco_mercado: float | None,
                   premium: bool = False) -> tuple[float, float]:
    """(preço sugerido, preço piso). Mira levemente abaixo da mediana do mercado,
    nunca abaixo do piso."""
    piso = preco_minimo(cfg, marketplace, custos, premium)
    if not preco_mercado:
        alvo = piso * 1.25
    else:
        alvo = preco_mercado * 0.97
    return _arredondar_psicologico(max(alvo, piso)), piso


def _arredondar_psicologico(preco: float) -> float:
    """Arredonda para cima em ,90 (ex.: 47.3 -> 47.90)."""
    inteiro = int(preco)
    candidato = inteiro + 0.90
    return round(candidato if candidato >= preco else inteiro + 1.90, 2)


def vendas_necessarias(cfg: Config, lucro_medio_por_venda: float) -> dict:
    """Quantas vendas/semana para bater a meta, incluindo o DAS do MEI rateado."""
    meta = float(cfg.get("meta.lucro_semanal"))
    das_semana = float(cfg.get("meta.das_mensal", 0)) * 12 / 52 if cfg.get("meta.regime_tributario") == "mei" else 0
    if lucro_medio_por_venda <= 0:
        return {"vendas_semana": None, "vendas_dia": None, "das_semana": round(das_semana, 2)}
    vendas = (meta + das_semana) / lucro_medio_por_venda
    return {
        "vendas_semana": round(vendas, 1),
        "vendas_dia": round(vendas / 7, 1),
        "das_semana": round(das_semana, 2),
    }
