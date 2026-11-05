"""Coletores de tendência dentro e fora do Brasil.

Fontes usadas (todas gratuitas, públicas e sem scraping de páginas protegidas):
- Google Trends "Em alta" via RSS oficial, por país (BR, US, GB, MX, PT...)
- Reddit: posts mais votados da semana em subreddits de produtos (JSON público)
- Mercado Livre: /trends/MLB (mais buscados) via API oficial
- Nichos semente do config (monitoramento contínuo)

Cada coletor é independente: se uma fonte falhar, o ciclo continua com as outras.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from ..http import ClienteHTTP
from ..analise import texto

log = logging.getLogger("radar.fontes")

RSS_TRENDS = "https://trends.google.com/trending/rss?geo={pais}"
REDDIT_TOP = "https://www.reddit.com/r/{sub}/top.json?t=week&limit=40"
NS_HT = {"ht": "https://trends.google.com/trending/rss"}


@dataclass
class Sinal:
    fonte: str
    termo: str
    termo_pt: str | None
    pais: str | None
    forca: float = 1.0
    extra: dict = field(default_factory=dict)


def _trafego(valor: str | None) -> float:
    if not valor:
        return 1.0
    v = valor.replace("+", "").replace(",", "").replace(".", "").strip().upper()
    mult = 1
    if v.endswith("K"):
        mult, v = 1_000, v[:-1]
    elif v.endswith("M"):
        mult, v = 1_000_000, v[:-1]
    try:
        return float(v) * mult
    except ValueError:
        return 1.0


def parse_rss_trends(xml_texto: str, pais: str) -> list[Sinal]:
    raiz = ET.fromstring(xml_texto)
    sinais = []
    for item in raiz.iter("item"):
        titulo = (item.findtext("title") or "").strip()
        trafego = _trafego(item.findtext("ht:approx_traffic", namespaces=NS_HT))
        noticias = [n.findtext("ht:news_item_title", namespaces=NS_HT) or ""
                    for n in item.findall("ht:news_item", NS_HT)]
        contexto = " ".join([titulo, *noticias])
        if not texto.parece_produto(contexto):
            continue
        termo_pt = titulo if pais in ("BR", "PT") else texto.traduzir_glossario(titulo)
        sinais.append(Sinal(f"google_trends_{pais}", titulo, termo_pt, pais, trafego,
                            {"noticias": noticias[:3]}))
    return sinais


def parse_reddit(dados: dict, sub: str) -> list[Sinal]:
    sinais = []
    for filho in dados.get("data", {}).get("children", []):
        post = filho.get("data", {})
        titulo = post.get("title", "")
        if not texto.parece_produto(titulo[:80]) and not texto.parece_produto(texto.termo_curto(titulo)):
            continue
        curto = texto.termo_curto(titulo)
        sinais.append(Sinal("reddit", curto, texto.traduzir_glossario(titulo), "US",
                            float(post.get("score", 1)),
                            {"sub": sub, "titulo": titulo[:200], "url": "https://reddit.com" + post.get("permalink", "")}))
    return sinais


class Coletor:
    def __init__(self, http: ClienteHTTP | None = None):
        self.http = http or ClienteHTTP(tentativas=2)

    def google_trends(self, paises: list[str]) -> list[Sinal]:
        saida: list[Sinal] = []
        for pais in paises:
            try:
                xml = self.http.get_texto(RSS_TRENDS.format(pais=pais))
                saida += parse_rss_trends(xml, pais)
            except Exception as e:  # noqa: BLE001 - fonte opcional
                log.warning("Google Trends %s indisponível: %s", pais, e)
        return saida

    def reddit(self, subs: list[str]) -> list[Sinal]:
        saida: list[Sinal] = []
        for sub in subs:
            try:
                saida += parse_reddit(self.http.get_json(REDDIT_TOP.format(sub=sub)), sub)
            except Exception as e:  # noqa: BLE001
                log.warning("Reddit r/%s indisponível: %s", sub, e)
        return saida

    @staticmethod
    def sementes(termos: list[str]) -> list[Sinal]:
        return [Sinal("semente", t, t, "BR", 1.0) for t in termos]

    @staticmethod
    def ml_trends(lista: list[dict]) -> list[Sinal]:
        """Recebe o retorno de /trends/MLB (já obtido pelo cliente ML)."""
        n = len(lista) or 1
        return [Sinal("ml_trends", i["keyword"], i["keyword"], "BR", float(n - pos), {"url": i.get("url")})
                for pos, i in enumerate(lista) if i.get("keyword")]
