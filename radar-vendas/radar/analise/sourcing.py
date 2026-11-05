"""Sourcing sem capital: para cada oportunidade sem produto no catálogo, o agente
calcula quanto você pode pagar no fornecedor e gera a abordagem pronta.

Modelos de abastecimento que não exigem dinheiro parado:
1. Consignação: fabricante/artesão/pequena indústria local deixa N peças com você
   e recebe só o que vender (repasse semanal). Zero capital.
2. Sob encomenda local (cross-docking): você anuncia com prazo de postagem maior
   (até o limite do marketplace), compra no atacadista/distribuidor da sua cidade
   após a venda e posta. Atenção: o ML só libera o dinheiro depois da entrega, então
   você precisa de crédito/prazo do fornecedor ou caixa para 1 giro.
3. Giro com desapego: venda itens parados da sua casa/trabalho para criar
   reputação (as primeiras vendas são as mais difíceis) e caixa inicial.
"""
from __future__ import annotations

from ..config import Config
from . import precificacao

MENSAGEM_CONSIGNACAO = """Olá, tudo bem? Meu nome é {nome}, sou vendedor no Mercado Livre e na Shopee aqui de {cidade}.

Tenho visto boa procura por {produto} e gostaria de vender o produto de vocês online, com anúncio profissional, fotos e atendimento por minha conta.

Proposta:
- Vocês me deixam um lote pequeno em consignação ({lote} unidades para teste);
- Eu pago o valor de atacado de cada unidade vendida, com acerto semanal e relatório de vendas;
- O que não vender em {dias} dias eu devolvo em perfeito estado.

O preço que viabiliza para mim é até R$ {custo_max:.2f} por unidade. Faz sentido para vocês? Posso passar aí para conversarmos.
"""

MENSAGEM_ATACADO = """Olá! Sou revendedor online (Mercado Livre/Shopee) em {cidade}. Vocês trabalham com {produto}?
Preciso de: preço de atacado, quantidade mínima, se emitem nota fiscal, e se é possível retirar no mesmo dia
(compro conforme as vendas, com frequência de vários pedidos por semana). Meu teto de compra é R$ {custo_max:.2f}/un.
"""

ONDE_PROCURAR = [
    "Fabricantes e pequenas indústrias da sua região (consignação é mais aceita por quem produz).",
    "Distribuidores de material elétrico/ferramentas que você já conhece pelo trabalho (vantagem sua).",
    "Atacadistas de utilidades e importadoras com loja física na sua cidade/capital.",
    "Artesãos e confecções locais (produto exclusivo = sem guerra de preço).",
    "Fornecedores com CNPJ e nota fiscal: sem NF você não prova procedência nem certificação.",
]


def custo_maximo(cfg: Config, preco_venda: float, marketplace: str = "mercadolivre") -> float:
    """Maior custo de compra que ainda respeita lucro e margem mínimos ao preço de mercado."""
    margem_min = float(cfg.get("limites.margem_minima"))
    lucro_min = float(cfg.get("limites.lucro_minimo_por_venda"))
    lo, hi = 0.0, preco_venda
    for _ in range(40):
        meio = (lo + hi) / 2
        r = precificacao.calcular(cfg, marketplace, preco_venda, precificacao.Custos(meio))
        if r.lucro >= lucro_min and r.margem >= margem_min:
            lo = meio
        else:
            hi = meio
    return round(lo, 2)


def plano(cfg: Config, oportunidade: dict, analise: dict, nome: str = "Victor", cidade: str = "minha cidade") -> dict | None:
    preco = analise.get("preco_mediano")
    if not preco:
        return None
    teto = custo_maximo(cfg, preco)
    if teto <= 0:
        return None
    produto = oportunidade["termo"]
    return {
        "termo": produto,
        "preco_mercado": preco,
        "custo_maximo": teto,
        "mensagem_consignacao": MENSAGEM_CONSIGNACAO.format(
            nome=nome, cidade=cidade, produto=produto, lote=10, dias=60, custo_max=teto),
        "mensagem_atacado": MENSAGEM_ATACADO.format(cidade=cidade, produto=produto, custo_max=teto),
        "onde_procurar": ONDE_PROCURAR,
    }
