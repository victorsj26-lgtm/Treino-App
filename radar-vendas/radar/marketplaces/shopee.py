"""Cliente da Shopee Open Platform v2 (open.shopee.com).

IMPORTANTE: a Shopee só libera a API para apps aprovados (cadastro como
desenvolvedor + app do tipo "Seller In House System"). Sem aprovação, deixe
shopee.ativo = false: o agente gera os rascunhos em dados/rascunhos/ para você
importar via "Ferramenta de Upload em Massa" da Central do Vendedor.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from ..db import Banco
from ..http import ClienteHTTP

log = logging.getLogger("radar.shopee")

HOSTS = {
    "producao": "https://partner.shopeemobile.com",
    "teste": "https://partner.test-stable.shopeemobile.com",
}


def assinar(chave: str, *partes: Any) -> str:
    base = "".join(str(p) for p in partes)
    return hmac.new(chave.encode(), base.encode(), hashlib.sha256).hexdigest()


class Shopee:
    def __init__(self, banco: Banco, partner_id: str | None, partner_key: str | None,
                 redirect_uri: str, ambiente: str = "producao", http: ClienteHTTP | None = None):
        self.banco = banco
        self.partner_id = int(partner_id) if partner_id else None
        self.partner_key = partner_key
        self.redirect_uri = redirect_uri
        self.host = HOSTS[ambiente]
        self.http = http or ClienteHTTP()

    @property
    def configurado(self) -> bool:
        return bool(self.partner_id and self.partner_key)

    @property
    def conectado(self) -> bool:
        return bool(self.banco.kv_get("shopee_tokens"))

    # ------------------------------------------------------------ Auth
    def url_autorizacao(self) -> str:
        caminho = "/api/v2/shop/auth_partner"
        ts = int(time.time())
        sign = assinar(self.partner_key, self.partner_id, caminho, ts)
        q = urlencode({"partner_id": self.partner_id, "timestamp": ts, "sign": sign, "redirect": self.redirect_uri})
        return f"{self.host}{caminho}?{q}"

    def _publico(self, caminho: str, corpo: dict) -> dict:
        ts = int(time.time())
        sign = assinar(self.partner_key, self.partner_id, caminho, ts)
        url = f"{self.host}{caminho}?{urlencode({'partner_id': self.partner_id, 'timestamp': ts, 'sign': sign})}"
        r = self.http.requisitar("POST", url, json=corpo).json()
        if r.get("error"):
            raise RuntimeError(f"Shopee {caminho}: {r.get('error')} {r.get('message')}")
        return r

    def trocar_codigo(self, codigo: str, shop_id: int) -> dict:
        tok = self._publico("/api/v2/auth/token/get",
                            {"code": codigo, "shop_id": int(shop_id), "partner_id": self.partner_id})
        tok["shop_id"] = int(shop_id)
        self._salvar(tok)
        return tok

    def _salvar(self, tok: dict) -> None:
        tok["expira_em"] = time.time() + int(tok.get("expire_in", 14400)) - 300
        self.banco.kv_set("shopee_tokens", tok)

    def _tokens(self) -> dict:
        tok = self.banco.kv_get("shopee_tokens")
        if not tok:
            raise RuntimeError("Shopee não conectada. Rode: python -m radar conectar-shopee")
        if time.time() >= tok["expira_em"]:
            novo = self._publico("/api/v2/auth/access_token/get", {
                "refresh_token": tok["refresh_token"], "shop_id": tok["shop_id"], "partner_id": self.partner_id})
            novo["shop_id"] = tok["shop_id"]
            self._salvar(novo)
            tok = self.banco.kv_get("shopee_tokens")
        return tok

    def _url_loja(self, caminho: str, extra: dict | None = None) -> str:
        tok = self._tokens()
        ts = int(time.time())
        sign = assinar(self.partner_key, self.partner_id, caminho, ts, tok["access_token"], tok["shop_id"])
        q = {"partner_id": self.partner_id, "timestamp": ts, "sign": sign,
             "access_token": tok["access_token"], "shop_id": tok["shop_id"], **(extra or {})}
        return f"{self.host}{caminho}?{urlencode(q, doseq=True)}"

    def _resp(self, r: dict, caminho: str) -> dict:
        if r.get("error"):
            raise RuntimeError(f"Shopee {caminho}: {r.get('error')} {r.get('message')}")
        return r.get("response", r)

    def get(self, caminho: str, params: dict | None = None) -> dict:
        return self._resp(self.http.get_json(self._url_loja(caminho, params)), caminho)

    def post(self, caminho: str, corpo: dict) -> dict:
        return self._resp(self.http.requisitar("POST", self._url_loja(caminho), json=corpo).json(), caminho)

    # ------------------------------------------------------------ Produtos
    def sugerir_categoria(self, nome: str) -> int | None:
        r = self.get("/api/v2/product/category_recommend", {"item_name": nome})
        ids = r.get("category_id") or []
        return ids[0] if ids else None

    def canais_logistica(self) -> list[int]:
        r = self.get("/api/v2/logistics/get_channel_list")
        return [c["logistics_channel_id"] for c in r.get("logistics_channel_list", []) if c.get("enabled")]

    def subir_imagem(self, caminho: Path) -> str:
        caminho_api = "/api/v2/media_space/upload_image"
        ts = int(time.time())
        sign = assinar(self.partner_key, self.partner_id, caminho_api, ts)
        url = f"{self.host}{caminho_api}?{urlencode({'partner_id': self.partner_id, 'timestamp': ts, 'sign': sign})}"
        with open(caminho, "rb") as f:
            r = self.http.requisitar("POST", url, files={"image": (caminho.name, f)}).json()
        return self._resp(r, caminho_api)["image_info"]["image_id"]

    def criar_anuncio(self, corpo: dict) -> dict:
        return self.post("/api/v2/product/add_item", corpo)

    def atualizar_preco(self, item_id: int, preco: float) -> dict:
        return self.post("/api/v2/product/update_price",
                         {"item_id": int(item_id), "price_list": [{"original_price": round(preco, 2)}]})

    # ------------------------------------------------------------ Pedidos
    def pedidos_recentes(self, desde_ts: int) -> list[dict]:
        r = self.get("/api/v2/order/get_order_list", {
            "time_range_field": "create_time", "time_from": desde_ts, "time_to": int(time.time()),
            "page_size": 50})
        sns = [o["order_sn"] for o in r.get("order_list", [])]
        if not sns:
            return []
        det = self.get("/api/v2/order/get_order_detail", {
            "order_sn_list": ",".join(sns[:50]),
            "response_optional_fields": "item_list,total_amount,order_status"})
        return det.get("order_list", [])
