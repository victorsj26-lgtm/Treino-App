"""Modo demonstração: roda o agente inteiro offline, com dados simulados.

Serve para você ver o fluxo completo (pesquisa -> score -> rascunhos -> vendas
-> relatório) antes de ter conta de desenvolvedor no ML. Os números da demo são
FICTÍCIOS e não devem ser usados para decisão.
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fontes.coletores import Coletor, Sinal, parse_reddit, parse_rss_trends

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def _rng(termo: str) -> random.Random:
    return random.Random(int(hashlib.md5(termo.encode()).hexdigest()[:8], 16))


class MLDemo:
    """Imita o cliente MercadoLivre com respostas determinísticas."""

    def __init__(self) -> None:
        self.conectado = True
        self.configurado = True
        self.publicados: list[dict] = []
        self.respostas: list[tuple] = []
        self.precos: list[tuple] = []
        self._pedidos: list[dict] = []

    def tendencias(self, categoria: str | None = None) -> list[dict]:
        return [{"keyword": k} for k in ("organizador de cabos", "luminária led sensor presença",
                                          "garrafa térmica", "multímetro digital")]

    def buscar(self, termo: str, limite: int = 50) -> dict:
        r = _rng(termo)
        base = r.uniform(18, 140)
        itens = []
        for i in range(min(limite, 40)):
            itens.append({
                "id": f"MLB{r.randint(10**9, 10**10)}",
                "title": f"{termo.title()} Modelo {i}",
                "price": round(base * r.uniform(0.7, 1.4), 2),
                "sold_quantity": r.choice([0, 5, 25, 50, 100, 250, 500]),
                "category_id": "MLB" + str(1000 + r.randint(0, 3)),
                "official_store_id": 1 if r.random() < 0.15 else None,
                "shipping": {"logistic_type": "fulfillment" if r.random() < 0.3 else "drop_off"},
            })
        return {"results": itens, "paging": {"total": r.choice([120, 800, 3500, 15000, 60000])}}

    def prever_categoria(self, termo: str) -> dict:
        return {"category_id": "MLB1000", "category_name": "Demo"}

    def atributos_categoria(self, categoria_id: str) -> list[dict]:
        return [{"id": "BRAND", "name": "Marca", "tags": {"required": True}},
                {"id": "MODEL", "name": "Modelo", "tags": {"required": True}}]

    def subir_imagem(self, caminho: Path) -> str:
        return "IMG-DEMO"

    def criar_anuncio(self, corpo: dict, descricao: str) -> dict:
        iid = f"MLB-DEMO-{len(self.publicados) + 1}"
        self.publicados.append({"id": iid, **corpo})
        sku_item = corpo.get("_sku")
        # Simula vendas para o relatório ficar completo
        agora = datetime.now(timezone.utc)
        for d in range(_rng(corpo["title"]).randint(1, 4)):
            self._pedidos.append({
                "id": int(_rng(iid + str(d)).random() * 10**10), "status": "paid",
                "date_created": (agora - timedelta(days=d)).isoformat(),
                "total_amount": corpo["price"],
                "order_items": [{"item": {"id": iid, "title": corpo["title"], "seller_sku": sku_item},
                                 "quantity": 1, "sale_fee": round(corpo["price"] * 0.13, 2)}],
                "shipping": {"id": None},
            })
        return {"id": iid, "permalink": f"https://produto.mercadolivre.com.br/{iid}"}

    def atualizar_preco(self, item_id: str, preco: float) -> dict:
        self.precos.append((item_id, preco))
        return {}

    def visitas(self, item_id: str, dias: int = 7) -> int:
        return 80

    def perguntas_pendentes(self) -> list[dict]:
        ids = [p["id"] for p in self.publicados]
        if not ids:
            return []
        return [
            {"id": 1001, "item_id": ids[0], "text": "Tem estoque? Emite nota fiscal?", "date_created": "2026-11-05"},
            {"id": 1002, "item_id": ids[0], "text": "Me passa seu whatsapp pra fazer mais barato?", "date_created": "2026-11-05"},
        ]

    def responder(self, pid: str, texto: str) -> dict:
        self.respostas.append((pid, texto))
        return {}

    def pedidos_recentes(self, desde_iso: str) -> list[dict]:
        return self._pedidos

    def custo_envio(self, envio_id: str) -> float:
        return 0.0


class ColetorDemo(Coletor):
    def __init__(self) -> None:  # sem HTTP
        pass

    def google_trends(self, paises: list[str]) -> list[Sinal]:
        saida = parse_rss_trends((FIXTURES / "trends_us.xml").read_text(), "US")
        saida += parse_rss_trends((FIXTURES / "trends_br.xml").read_text(), "BR")
        return saida

    def reddit(self, subs: list[str]) -> list[Sinal]:
        import json
        return parse_reddit(json.loads((FIXTURES / "reddit.json").read_text()), "shutupandtakemymoney")
