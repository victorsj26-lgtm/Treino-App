"""Catálogo de produtos que VOCÊ consegue entregar (catalogo.csv) + gerador de kits.

O agente só publica o que está aqui. Isso é o que separa este sistema de
dropshipping: o produto está com você (próprio ou consignado) ou num
fornecedor local que você retira no mesmo dia (sob_encomenda).
"""
from __future__ import annotations

import csv
from itertools import combinations
from pathlib import Path

from . import texto

COLUNAS = [
    "sku", "ativo", "nome", "marca", "modelo", "destaque", "resumo", "uso", "custo", "embalagem",
    "estoque", "modelo_negocio", "fornecedor", "prazo_dias", "peso_g", "altura_cm", "largura_cm",
    "comprimento_cm", "gtin", "fotos", "especificacoes", "conteudo_embalagem", "certificacoes",
    "atributos_ml", "termo_mercado", "grupo",
]


def _pares(valor: str) -> dict:
    """'Tensão=127V; Cor=Preto' -> {'Tensão': '127V', 'Cor': 'Preto'}"""
    saida = {}
    for parte in (valor or "").split(";"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            if k.strip() and v.strip():
                saida[k.strip()] = v.strip()
    return saida


def _num(v: str, padrao: float = 0.0) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return padrao


def carregar(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    produtos = []
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f):
            if not linha.get("sku") or str(linha.get("ativo", "1")).strip().lower() in ("0", "nao", "não", "false"):
                continue
            p = {k: (linha.get(k) or "").strip() for k in COLUNAS}
            p["custo"] = _num(p["custo"])
            p["embalagem"] = _num(p["embalagem"], 2.5)
            p["estoque"] = int(_num(p["estoque"]))
            p["prazo_dias"] = int(_num(p["prazo_dias"], 1))
            p["peso_g"] = _num(p["peso_g"])
            for c in ("altura_cm", "largura_cm", "comprimento_cm"):
                p[c] = _num(p[c])
            p["fotos"] = [x.strip() for x in p["fotos"].split("|") if x.strip()]
            p["especificacoes"] = _pares(p["especificacoes"])
            p["certificacoes"] = {k.lower(): v for k, v in _pares(p["certificacoes"]).items()}
            p["atributos_ml"] = _pares(p["atributos_ml"])
            p["modelo_negocio"] = p["modelo_negocio"] or "proprio"
            produtos.append(p)
    return produtos


def nome_curto(nome: str, n: int = 3) -> str:
    palavras = [p for p in nome.split() if p.lower() not in ("de", "da", "do", "para", "com")]
    return " ".join(palavras[:n])


def gerar_kits(produtos: list[dict], desconto: float = 0.0) -> list[dict]:
    """Combina itens do mesmo 'grupo' em kits de 2 e 3 unidades distintas.
    Kit = anúncio diferente do que todo mundo vende, ticket maior e menos guerra de preço."""
    por_grupo: dict[str, list[dict]] = {}
    for p in produtos:
        if p.get("grupo") and p["estoque"] > 0:
            por_grupo.setdefault(p["grupo"], []).append(p)
    kits = []
    for grupo, itens in por_grupo.items():
        for n in (2, 3):
            for combo in combinations(itens, n):
                nomes = " + ".join(nome_curto(i["nome"]) for i in combo)
                kit = {
                    "sku": "KIT-" + "-".join(i["sku"] for i in combo),
                    "ativo": "1",
                    "nome": f"Kit {nomes}",
                    "marca": combo[0].get("marca", ""),
                    "modelo": "",
                    "destaque": "",
                    "resumo": f"Kit com {n} itens: {nomes}",
                    "uso": " / ".join(i.get("uso", "") for i in combo if i.get("uso")),
                    "custo": round(sum(i["custo"] for i in combo) * (1 - desconto), 2),
                    "embalagem": max(i["embalagem"] for i in combo),
                    "estoque": min(i["estoque"] for i in combo),
                    "modelo_negocio": "proprio" if all(i["modelo_negocio"] == "proprio" for i in combo)
                    else "misto",
                    "fornecedor": ", ".join(sorted({i.get("fornecedor", "") for i in combo})),
                    "prazo_dias": max(i["prazo_dias"] for i in combo),
                    "peso_g": sum(i["peso_g"] for i in combo),
                    "altura_cm": max(i["altura_cm"] for i in combo),
                    "largura_cm": max(i["largura_cm"] for i in combo),
                    "comprimento_cm": sum(i["comprimento_cm"] for i in combo),
                    "gtin": "",
                    "fotos": [f for i in combo for f in i["fotos"][:2]],
                    "especificacoes": {f"{i['nome']} - {k}": v for i in combo for k, v in i["especificacoes"].items()},
                    "conteudo_embalagem": "; ".join(f"1 {i['nome']}" for i in combo),
                    "certificacoes": {k: v for i in combo for k, v in i["certificacoes"].items()},
                    "atributos_ml": {"BRAND": combo[0]["atributos_ml"].get("BRAND", "Genérica"), "MODEL": "Kit"},
                    "termo_mercado": "kit " + combo[0].get("termo_mercado", combo[0]["nome"]),
                    "grupo": grupo,
                    "eh_kit": True,
                    "componentes": [i["sku"] for i in combo],
                }
                kits.append(kit)
    return kits


def similaridade(a: str, b: str) -> float:
    ca, cb = set(texto.chave(a).split()), set(texto.chave(b).split())
    if not ca or not cb:
        return 0.0
    return len(ca & cb) / len(ca | cb)


def casar(termo: str, produtos: list[dict], minimo: float = 0.5) -> dict | None:
    melhor, nota = None, 0.0
    for p in produtos:
        s = max(similaridade(termo, p["nome"]), similaridade(termo, p.get("termo_mercado") or ""))
        if s > nota:
            melhor, nota = p, s
    return melhor if nota >= minimo else None
