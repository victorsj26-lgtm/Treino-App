"""Cliente da API oficial do Mercado Livre (developers.mercadolivre.com.br).

Usa somente endpoints oficiais. Scraping de páginas do ML viola os termos de uso
e não é feito aqui.

Configuração: crie um app em https://developers.mercadolivre.com.br/devcenter
e coloque ML_CLIENT_ID e ML_CLIENT_SECRET no .env. Depois rode:
    python -m radar conectar-ml
"""
from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from ..db import Banco
from ..http import ClienteHTTP, ErroHTTP

log = logging.getLogger("radar.ml")

API = "https://api.mercadolibre.com"
AUTH = "https://auth.mercadolivre.com.br/authorization"


class MercadoLivre:
    def __init__(self, banco: Banco, client_id: str | None, client_secret: str | None,
                 redirect_uri: str, site_id: str = "MLB", http: ClienteHTTP | None = None,
                 usar_pkce: bool = False):
        self.banco = banco
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.site = site_id
        self.http = http or ClienteHTTP()
        self.usar_pkce = usar_pkce

    # ------------------------------------------------------------------ OAuth
    @property
    def configurado(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def conectado(self) -> bool:
        return bool(self.banco.kv_get("ml_tokens"))

    def url_autorizacao(self) -> str:
        params = {"response_type": "code", "client_id": self.client_id, "redirect_uri": self.redirect_uri}
        if self.usar_pkce:
            verificador = secrets.token_urlsafe(64)[:96]
            desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
            self.banco.kv_set("ml_pkce", verificador)
            params.update(code_challenge=desafio, code_challenge_method="S256")
        return f"{AUTH}?{urlencode(params)}"

    def trocar_codigo(self, codigo: str) -> dict:
        dados = {
            "grant_type": "authorization_code",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": codigo.strip(),
            "redirect_uri": self.redirect_uri,
        }
        if self.usar_pkce:
            dados["code_verifier"] = self.banco.kv_get("ml_pkce")
        tok = self.http.requisitar("POST", f"{API}/oauth/token", data=dados,
                                   headers={"Accept": "application/json"}).json()
        self._salvar_tokens(tok)
        return tok

    def _salvar_tokens(self, tok: dict) -> None:
        tok["expira_em"] = time.time() + int(tok.get("expires_in", 21600)) - 300
        self.banco.kv_set("ml_tokens", tok)

    def _token(self) -> str | None:
        tok = self.banco.kv_get("ml_tokens")
        if not tok:
            return None
        if time.time() >= tok.get("expira_em", 0):
            log.info("Renovando token do Mercado Livre")
            novo = self.http.requisitar("POST", f"{API}/oauth/token", data={
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": tok["refresh_token"],
            }, headers={"Accept": "application/json"}).json()
            self._salvar_tokens(novo)
            tok = self.banco.kv_get("ml_tokens")
        return tok["access_token"]

    def _headers(self, obrigatorio: bool = False) -> dict:
        token = self._token()
        if not token and obrigatorio:
            raise RuntimeError("Mercado Livre não conectado. Rode: python -m radar conectar-ml")
        return {"Authorization": f"Bearer {token}"} if token else {}

    def get(self, caminho: str, params: dict | None = None, auth: bool = False) -> Any:
        return self.http.get_json(f"{API}{caminho}", params=params, headers=self._headers(auth))

    def post(self, caminho: str, json: Any) -> Any:
        return self.http.requisitar("POST", f"{API}{caminho}", json=json, headers=self._headers(True)).json()

    def put(self, caminho: str, json: Any) -> Any:
        return self.http.requisitar("PUT", f"{API}{caminho}", json=json, headers=self._headers(True)).json()

    def usuario_id(self) -> int:
        uid = self.banco.kv_get("ml_user_id")
        if not uid:
            uid = self.get("/users/me", auth=True)["id"]
            self.banco.kv_set("ml_user_id", uid)
        return uid

    # ------------------------------------------------------------ Pesquisa
    def tendencias(self, categoria: str | None = None) -> list[dict]:
        caminho = f"/trends/{self.site}" + (f"/{categoria}" if categoria else "")
        return self.get(caminho)

    def buscar(self, termo: str, limite: int = 50) -> dict:
        return self.get(f"/sites/{self.site}/search", {"q": termo, "limit": limite})

    def prever_categoria(self, termo: str) -> dict | None:
        r = self.get(f"/sites/{self.site}/domain_discovery/search", {"q": termo, "limit": 1})
        return r[0] if r else None

    def atributos_categoria(self, categoria_id: str) -> list[dict]:
        return self.get(f"/categories/{categoria_id}/attributes")

    def tarifa_real(self, preco: float, categoria_id: str, tipo: str = "gold_special") -> float | None:
        """Tarifa de venda oficial calculada pelo próprio ML."""
        try:
            r = self.get(f"/sites/{self.site}/listing_prices",
                         {"price": preco, "category_id": categoria_id, "listing_type_id": tipo})
        except ErroHTTP as e:
            log.debug("listing_prices indisponível: %s", e)
            return None
        if isinstance(r, list):
            r = next((x for x in r if x.get("listing_type_id") == tipo), r[0] if r else {})
        valor = r.get("sale_fee_amount")
        return float(valor) if valor is not None else None

    # --------------------------------------------------------- Anúncios
    def subir_imagem(self, caminho: Path) -> str:
        with open(caminho, "rb") as f:
            r = self.http.requisitar("POST", f"{API}/pictures/items/upload",
                                     files={"file": (caminho.name, f)}, headers=self._headers(True)).json()
        return r["id"]

    def criar_anuncio(self, corpo: dict, descricao: str) -> dict:
        item = self.post("/items", corpo)
        try:
            self.post(f"/items/{item['id']}/description", {"plain_text": descricao})
        except ErroHTTP as e:
            log.warning("Anúncio %s criado mas a descrição falhou: %s", item["id"], e)
        return item

    def atualizar_preco(self, item_id: str, preco: float) -> dict:
        return self.put(f"/items/{item_id}", {"price": round(preco, 2)})

    def pausar(self, item_id: str) -> dict:
        return self.put(f"/items/{item_id}", {"status": "paused"})

    def meus_itens(self) -> list[str]:
        r = self.get(f"/users/{self.usuario_id()}/items/search", {"limit": 100}, auth=True)
        return r.get("results", [])

    def item(self, item_id: str) -> dict:
        return self.get(f"/items/{item_id}", auth=True)

    def visitas(self, item_id: str, dias: int = 7) -> int:
        try:
            r = self.get(f"/items/{item_id}/visits/time_window", {"last": dias, "unit": "day"}, auth=True)
            return int(r.get("total_visits", 0))
        except ErroHTTP:
            return 0

    # --------------------------------------------------------- Operação
    def perguntas_pendentes(self) -> list[dict]:
        r = self.get("/questions/search", {"seller_id": self.usuario_id(), "status": "UNANSWERED",
                                           "api_version": 4, "sort_fields": "date_created",
                                           "sort_types": "ASC"}, auth=True)
        return r.get("questions", [])

    def responder(self, pergunta_id: int | str, texto: str) -> dict:
        return self.post("/answers", {"question_id": int(pergunta_id), "text": texto[:2000]})

    def pedidos_recentes(self, desde_iso: str) -> list[dict]:
        r = self.get("/orders/search", {"seller": self.usuario_id(), "order.date_created.from": desde_iso,
                                        "sort": "date_desc", "limit": 50}, auth=True)
        return r.get("results", [])

    def custo_envio(self, envio_id: int | str) -> float:
        """Quanto o vendedor pagou de frete nesse envio (0 se não houver)."""
        try:
            r = self.get(f"/shipments/{envio_id}/costs", auth=True)
        except ErroHTTP:
            return 0.0
        senders = r.get("senders") or []
        return float(sum(s.get("cost", 0) or 0 for s in senders))
