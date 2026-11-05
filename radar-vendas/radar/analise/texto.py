"""Normalização de texto, filtro de termos que são produto e tradução EN->PT."""
from __future__ import annotations

import re
import unicodedata

STOP_PT = {
    "de", "da", "do", "das", "dos", "para", "com", "sem", "e", "o", "a", "os", "as", "um", "uma",
    "em", "no", "na", "por", "kit", "novo", "nova", "original", "promoção", "oferta", "frete", "grátis",
}

# Termos que quase nunca são produto vendável (notícias, pessoas, esportes, política...).
NAO_PRODUTO = re.compile(
    r"\b(vs|x|jogo|partida|placar|eleição|eleicao|morre|morte|presidente|ministro|senado|stf|"
    r"campeonato|libertadores|brasileirão|brasileirao|nba|nfl|ufc|bbb|novela|série|serie|filme|"
    r"episódio|resultado|loteria|mega-sena|megasena|quina|lotofácil|horóscopo|previsão do tempo|"
    r"weather|score|game|match|election|dies|death|president|senator|lottery|vs\.|trump|lula|"
    r"bolsonaro|biden|cup|league|playoff|final|stock|ações|bitcoin|dólar|dolar|imposto de renda)\b",
    re.IGNORECASE,
)

# Pistas de que o termo é um produto físico.
PISTAS_PRODUTO = re.compile(
    r"(organizador|suporte|kit|carregador|cabo|luminária|luminaria|lâmpada|lampada|led|garrafa|"
    r"mochila|capa|película|pelicula|fone|caixa|panela|copo|térmic|termic|escova|tapete|cortina|"
    r"ferramenta|alicate|chave|furadeira|parafusadeira|multímetro|multimetro|sensor|tomada|"
    r"adaptador|extensão|extensao|filtro|ventilador|umidificador|aspirador|mop|rodo|balde|pote|"
    r"lancheira|bolsa|carteira|relógio|relogio|óculos|oculos|brinquedo|pelúcia|pelucia|massageador|"
    r"cadeira|almofada|travesseiro|lençol|lencol|toalha|organiz|gadget|holder|stand|organizer|"
    r"lamp|light|charger|cable|bottle|backpack|case|tool|kit|mat|rack|hook|shelf|storage|cleaner|"
    r"brush|massager|pillow|blanket|bag|wallet|tracker|mount|strip|bulb|socket|plug|timer|"
    r"thermometer|scale|cutter|sharpener|grinder|blender|fryer|vacuum|mop|sprayer|dispenser|"
    r"etiquetadora|lanterna|fita|abraçadeira|abracadeira|canaleta|trena|nível|nivel|testador)",
    re.IGNORECASE,
)

# Glossário EN->PT para termos comuns de produto. A IA (se ativa) cobre o resto.
GLOSSARIO = {
    "cable organizer": "organizador de cabos",
    "cable management": "organizador de cabos",
    "magnetic": "magnético",
    "phone holder": "suporte celular",
    "phone stand": "suporte celular mesa",
    "car phone mount": "suporte celular carro",
    "led strip": "fita led",
    "led strip lights": "fita led",
    "motion sensor light": "luminária led sensor presença",
    "motion sensor": "sensor de presença",
    "smart plug": "tomada inteligente",
    "power strip": "filtro de linha",
    "extension cord": "extensão elétrica",
    "outlet tester": "testador de tomada",
    "voltage tester": "detector de tensão",
    "multimeter": "multímetro digital",
    "clamp meter": "alicate amperímetro",
    "label maker": "etiquetadora",
    "flashlight": "lanterna",
    "headlamp": "lanterna de cabeça",
    "rechargeable": "recarregável",
    "drawer organizer": "organizador de gaveta",
    "under sink organizer": "organizador pia",
    "storage bins": "caixa organizadora",
    "vacuum sealer": "seladora a vácuo",
    "air fryer liners": "forma papel air fryer",
    "air fryer": "air fryer",
    "silicone": "silicone",
    "water bottle": "garrafa térmica",
    "insulated tumbler": "copo térmico",
    "tumbler": "copo térmico",
    "electric spin scrubber": "escova elétrica limpeza",
    "spin scrubber": "escova giratória limpeza",
    "lint remover": "removedor de bolinhas",
    "neck massager": "massageador pescoço",
    "massage gun": "massageador muscular",
    "posture corrector": "corretor postural",
    "resistance bands": "faixa elástica exercício",
    "mini projector": "mini projetor",
    "screwdriver set": "jogo chave de fenda",
    "insulated screwdriver": "chave de fenda isolada",
    "wire stripper": "alicate desencapador",
    "cordless": "sem fio",
    "portable": "portátil",
    "mini": "mini",
    "wall mount": "suporte parede",
    "shelf": "prateleira",
    "hooks": "ganchos",
    "adhesive": "adesivo",
    "cable clips": "presilha cabo",
    "zip ties": "abraçadeira nylon",
    "electrical tape": "fita isolante",
    "digital timer": "timer digital",
    "outlet timer": "temporizador tomada",
    "kitchen scale": "balança cozinha",
    "knife sharpener": "afiador de facas",
    "humidifier": "umidificador",
    "dehumidifier": "desumidificador",
    "pet hair remover": "removedor pelo pet",
    "car vacuum": "aspirador automotivo",
    "car organizer": "organizador carro",
    "tracker": "rastreador",
    "keychain": "chaveiro",
}


def sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    texto = texto.lower().strip()
    texto = re.sub(r"[^\w\sà-ú-]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def chave(texto: str) -> str:
    """Chave canônica para deduplicar termos (sem acento, sem stopwords, ordenado)."""
    palavras = [p for p in sem_acentos(normalizar(texto)).split() if p not in STOP_PT]
    return " ".join(sorted(set(palavras)))


def parece_produto(texto: str) -> bool:
    if not texto or len(texto) < 3 or len(texto) > 80:
        return False
    if NAO_PRODUTO.search(texto):
        return False
    return bool(PISTAS_PRODUTO.search(texto))


def traduzir_glossario(texto_en: str) -> str | None:
    """Tradução por glossário (maior correspondência primeiro). None se não houver nada."""
    t = normalizar(texto_en)
    for en in sorted(GLOSSARIO, key=len, reverse=True):
        if en in t:
            restante = t.replace(en, " ").strip()
            base = GLOSSARIO[en]
            extras = [GLOSSARIO.get(p, "") for p in restante.split() if p in GLOSSARIO]
            return normalizar(" ".join([base, *[e for e in extras if e and e not in base]]))
    return None


def termo_curto(titulo: str, max_palavras: int = 5) -> str:
    """Reduz um título longo (ex.: post do Reddit) a um termo de busca."""
    t = re.sub(r"\[.*?\]|\(.*?\)", " ", titulo)
    t = re.sub(r"https?://\S+", " ", t)
    palavras = [p for p in normalizar(t).split() if p not in STOP_PT and not p.isdigit()]
    return " ".join(palavras[:max_palavras])
