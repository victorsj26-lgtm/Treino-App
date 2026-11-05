"""Notificações: log em arquivo + Telegram (grátis) para o que exige você."""
from __future__ import annotations

import logging

from ..config import Config
from ..http import ClienteHTTP

log = logging.getLogger("radar.notificar")


class Notificador:
    def __init__(self, cfg: Config, http: ClienteHTTP | None = None):
        self.token = Config.env("TELEGRAM_BOT_TOKEN")
        self.chat = Config.env("TELEGRAM_CHAT_ID")
        self.ativo = bool(cfg.get("notificacoes.telegram") and self.token and self.chat)
        self.http = http or ClienteHTTP(tentativas=2)
        self.enviadas: list[str] = []

    def enviar(self, texto: str, urgente: bool = False) -> None:
        prefixo = "🚨 " if urgente else ""
        mensagem = prefixo + texto
        self.enviadas.append(mensagem)
        log.info("NOTIFICAÇÃO: %s", mensagem.replace("\n", " | "))
        if not self.ativo:
            return
        try:
            self.http.requisitar("POST", f"https://api.telegram.org/bot{self.token}/sendMessage",
                                 json={"chat_id": self.chat, "text": mensagem[:4000],
                                       "disable_web_page_preview": True})
        except Exception as e:  # noqa: BLE001 - notificação nunca derruba o agente
            log.warning("Falha ao enviar Telegram: %s", e)
