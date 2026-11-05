"""Cliente HTTP com retry, backoff e limite de taxa simples."""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger("radar.http")

USER_AGENT = "RadarVendas/1.0 (+uso pessoal; pesquisa de mercado)"


class ErroHTTP(Exception):
    def __init__(self, status: int, url: str, corpo: str):
        super().__init__(f"HTTP {status} em {url}: {corpo[:300]}")
        self.status = status
        self.url = url
        self.corpo = corpo


class ClienteHTTP:
    def __init__(self, intervalo_min: float = 0.35, tentativas: int = 4, timeout: float = 25):
        self.sessao = requests.Session()
        self.sessao.headers["User-Agent"] = USER_AGENT
        self.intervalo_min = intervalo_min
        self.tentativas = tentativas
        self.timeout = timeout
        self._ultima = 0.0

    def _espera_taxa(self) -> None:
        delta = time.monotonic() - self._ultima
        if delta < self.intervalo_min:
            time.sleep(self.intervalo_min - delta)
        self._ultima = time.monotonic()

    def requisitar(self, metodo: str, url: str, **kw: Any) -> requests.Response:
        kw.setdefault("timeout", self.timeout)
        atraso = 2.0
        ultimo_erro: Exception | None = None
        for tentativa in range(1, self.tentativas + 1):
            self._espera_taxa()
            try:
                resp = self.sessao.request(metodo, url, **kw)
            except requests.RequestException as e:  # rede
                ultimo_erro = e
                log.warning("Falha de rede (%s/%s) %s: %s", tentativa, self.tentativas, url, e)
                if tentativa >= 2:  # rede caída: não adianta insistir; a rotina tenta no próximo ciclo
                    break
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    espera = float(resp.headers.get("Retry-After", atraso))
                    log.warning("HTTP %s em %s, aguardando %.0fs", resp.status_code, url, espera)
                    ultimo_erro = ErroHTTP(resp.status_code, url, resp.text)
                    time.sleep(min(espera, 60))
                    atraso *= 2
                    continue
                if resp.status_code >= 400:
                    raise ErroHTTP(resp.status_code, url, resp.text)
                return resp
            time.sleep(atraso)
            atraso *= 2
        assert ultimo_erro is not None
        raise ultimo_erro

    def get_json(self, url: str, **kw: Any) -> Any:
        return self.requisitar("GET", url, **kw).json()

    def get_texto(self, url: str, **kw: Any) -> str:
        return self.requisitar("GET", url, **kw).text
