"""Geração de título, descrição e perguntas frequentes para anúncios.

Regra de ouro: o texto só pode usar fatos do catálogo. Nada de inventar
especificação técnica, certificação, garantia ou compatibilidade.
"""
from __future__ import annotations

import re

from .llm import IA

SISTEMA = """Você é um redator de anúncios para Mercado Livre e Shopee no Brasil.
Regras obrigatórias:
- Use SOMENTE as informações do produto fornecidas. Se um dado não foi informado, não mencione.
- Nunca invente medidas, potência, tensão, material, certificação, garantia ou compatibilidade.
- Título: comece pelo nome do produto (o que é), depois marca/modelo, depois o atributo
  mais buscado. Sem caixa alta total, sem emojis, sem "promoção", "frete grátis", "barato"
  ou símbolos. Respeite o limite de caracteres.
- Descrição em texto puro (sem HTML, sem links, sem telefone/e-mail/redes sociais, que os
  marketplaces proíbem), com seções curtas: O que é, Para que serve, Especificações,
  Conteúdo da embalagem, Dúvidas frequentes.
- Português do Brasil, linguagem direta."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "titulo_ml": {"type": "string"},
        "titulo_shopee": {"type": "string"},
        "descricao": {"type": "string"},
        "palavras_chave": {"type": "array", "items": {"type": "string"}},
        "faq": {"type": "array", "items": {
            "type": "object",
            "properties": {"pergunta": {"type": "string"}, "resposta": {"type": "string"}},
            "required": ["pergunta", "resposta"], "additionalProperties": False}},
    },
    "required": ["titulo_ml", "titulo_shopee", "descricao", "palavras_chave", "faq"],
    "additionalProperties": False,
}

PROIBIDOS = re.compile(r"(frete gr[aá]tis|promo[cç][aã]o|barato|oferta|imperd[ií]vel|"
                       r"https?://|www\.|@|whats\s?app|\(\d{2}\)\s?\d|\b\d{4,5}-\d{4}\b)", re.IGNORECASE)


def limpar_titulo(titulo: str, limite: int) -> str:
    t = PROIBIDOS.sub("", titulo)
    t = re.sub(r"[^\w\sà-úÀ-Ú\-/,.+]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -,+")
    if t.isupper():
        t = t.title()
    if len(t) <= limite:
        return t
    corte = t[:limite].rsplit(" ", 1)[0]
    return corte.strip(" -,+")


def limpar_descricao(texto: str) -> str:
    linhas = [ln for ln in texto.splitlines() if not re.search(r"https?://|www\.|@|whats\s?app", ln, re.I)]
    return "\n".join(linhas).strip()


def _fatos(produto: dict) -> str:
    campos = []
    for k, v in produto.items():
        if v in (None, "", [], {}) or k in ("custo", "fornecedor", "fotos", "estoque", "modelo_negocio",
                                           "prazo_dias", "embalagem"):
            continue
        campos.append(f"- {k}: {v}")
    return "\n".join(campos)


def template(produto: dict, limite_ml: int, limite_shopee: int, palavras: list[str] | None = None) -> dict:
    """Gerador sem IA: estruturado, honesto e dentro das regras dos marketplaces."""
    nome = produto["nome"]
    marca = produto.get("marca") or ""
    if marca.lower() in ("genérica", "generica", "sem marca", "nobrand"):
        marca = ""
    modelo = produto.get("modelo") or ""
    destaque = produto.get("destaque") or ""
    base = " ".join(x for x in [nome, marca, modelo, destaque] if x)
    especs = produto.get("especificacoes") or {}
    linhas_esp = "\n".join(f"- {k}: {v}" for k, v in especs.items()) or "- Consulte as fotos do anúncio"
    conteudo = produto.get("conteudo_embalagem") or f"1 {nome}"
    descricao = (
        f"{nome.upper()}\n\n"
        f"O QUE É\n{produto.get('resumo') or nome}.\n\n"
        f"PARA QUE SERVE\n{produto.get('uso') or 'Veja as especificações abaixo.'}\n\n"
        f"ESPECIFICAÇÕES\n{linhas_esp}\n\n"
        f"CONTEÚDO DA EMBALAGEM\n- {conteudo}\n\n"
        f"DÚVIDAS FREQUENTES\n"
        f"- Envio: postagem em até {produto.get('prazo_dias') or 1} dia(s) útil(eis) após a confirmação do pagamento.\n"
        f"- Nota fiscal: emitida em todas as vendas.\n"
    )
    if produto.get("certificacoes"):
        cert = "; ".join(f"{k.upper()} {v}" for k, v in produto["certificacoes"].items())
        descricao += f"\nCERTIFICAÇÕES\n- {cert}\n"
    return {
        "titulo_ml": limpar_titulo(base, limite_ml),
        "titulo_shopee": limpar_titulo(" ".join([base, *(palavras or [])]), limite_shopee),
        "descricao": descricao,
        "palavras_chave": palavras or [],
        "faq": [],
    }


def gerar(ia: IA, produto: dict, limite_ml: int = 60, limite_shopee: int = 120,
          termos_mercado: list[str] | None = None, titulos_concorrentes: list[str] | None = None) -> dict:
    prompt = (
        f"Produto (fatos do catálogo):\n{_fatos(produto)}\n\n"
        f"Termos que compradores buscam: {', '.join(termos_mercado or []) or 'não informado'}\n"
        f"Títulos de concorrentes bem posicionados (só referência de palavras-chave, não copie):\n"
        + "\n".join(f"- {t}" for t in (titulos_concorrentes or [])[:8])
        + f"\n\nLimites: titulo_ml até {limite_ml} caracteres; titulo_shopee até {limite_shopee}."
          "\nGere também até 6 FAQ que um comprador perguntaria, respondidas só com os fatos acima."
    )
    r = ia.json(SISTEMA, prompt, ESQUEMA)
    if not r:
        return template(produto, limite_ml, limite_shopee, termos_mercado)
    r["titulo_ml"] = limpar_titulo(r["titulo_ml"], limite_ml)
    r["titulo_shopee"] = limpar_titulo(r["titulo_shopee"], limite_shopee)
    r["descricao"] = limpar_descricao(r["descricao"])
    if r["faq"]:
        r["descricao"] += "\n\nDÚVIDAS FREQUENTES\n" + "\n".join(
            f"- {f['pergunta']} {f['resposta']}" for f in r["faq"])
    return r
