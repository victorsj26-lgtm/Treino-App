"""Resposta automática a perguntas de compradores.

Responde sozinho só quando a resposta está nos dados do produto. Qualquer
dúvida técnica fora do catálogo, negociação, pedido de contato externo ou
reclamação vai para você (tarefa + notificação). Responder errado gera
devolução e reclamação, o que derruba a reputação mais rápido que demorar.
"""
from __future__ import annotations

import re

from .llm import IA

SISTEMA = """Você responde perguntas de compradores no Mercado Livre em nome do vendedor.
Regras:
- Responda SOMENTE com base nos dados do produto fornecidos.
- Se a resposta não estiver nos dados, ou envolver compatibilidade/segurança elétrica não
  informada, desconto, troca de contato, ou reclamação: defina escalar=true.
- Nunca forneça telefone, e-mail, link ou rede social. Nunca prometa prazo de entrega exato
  (o prazo é calculado pelo marketplace).
- Tom cordial, até 350 caracteres, comece com "Olá!" e termine com "Agradecemos o contato!".
- confianca: 0 a 1, quão certo você está de que a resposta está correta e completa."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "resposta": {"type": "string"},
        "escalar": {"type": "boolean"},
        "motivo": {"type": "string"},
        "confianca": {"type": "number"},
    },
    "required": ["resposta", "escalar", "motivo", "confianca"],
    "additionalProperties": False,
}

# Respostas seguras sem IA para perguntas muito comuns.
REGRAS = [
    (re.compile(r"\b(tem|possui|há|ha) (em )?estoque|\bdispon[ií]vel\b|ainda tem", re.I),
     "Sim, temos disponível, pode comprar pelo anúncio."),
    (re.compile(r"nota fiscal|\bnf\b|nfe", re.I),
     "Emitimos nota fiscal em todas as vendas."),
    (re.compile(r"\b(quando|qual dia|prazo).*(chega|entrega|envi)", re.I),
     "Postamos em até 1 dia útil após a confirmação do pagamento; o prazo para o seu CEP aparece no "
     "anúncio antes de finalizar a compra."),
]

ESCALAR_SEMPRE = re.compile(r"whats|telefone|zap|e-?mail|instagram|desconto|mais barato|"
                            r"defeito|n[aã]o funciona|quebrad|devolu|reclama|procon|golpe", re.I)


def responder(ia: IA, pergunta: str, produto: dict | None, confianca_minima: float) -> dict:
    if ESCALAR_SEMPRE.search(pergunta):
        return {"resposta": "", "escalar": True, "motivo": "Assunto sensível (contato/desconto/reclamação)",
                "confianca": 0.0}
    partes = [resposta for rx, resposta in REGRAS if rx.search(pergunta)]
    # Só responde por regra se a pergunta for curta (não tem outra dúvida escondida)
    if partes and len(pergunta) <= 90:
        return {"resposta": "Olá! " + " ".join(partes) + " Agradecemos o contato!", "escalar": False,
                "motivo": "regra", "confianca": 0.9}
    if not produto:
        return {"resposta": "", "escalar": True, "motivo": "Produto não encontrado no catálogo", "confianca": 0.0}
    dados = "\n".join(f"- {k}: {v}" for k, v in produto.items()
                      if k not in ("custo", "fornecedor", "fotos") and v not in (None, "", {}, []))
    r = ia.json(SISTEMA, f"Dados do produto:\n{dados}\n\nPergunta do comprador:\n{pergunta}", ESQUEMA)
    if not r:
        return {"resposta": "", "escalar": True, "motivo": "IA indisponível", "confianca": 0.0}
    if re.search(r"https?://|www\.|@|\d{4,5}-\d{4}", r["resposta"]):
        r["escalar"], r["motivo"] = True, "Resposta continha contato/link"
    if r["confianca"] < confianca_minima:
        r["escalar"] = True
        r["motivo"] = r.get("motivo") or "Confiança baixa"
    return r
