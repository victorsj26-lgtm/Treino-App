"""Acesso ao Claude (opcional). Sem ANTHROPIC_API_KEY o agente usa modelos fixos."""
from __future__ import annotations

import json
import logging
from typing import Any

from ..config import Config

log = logging.getLogger("radar.ia")

try:
    import anthropic
except ImportError:  # pragma: no cover - dependência opcional
    anthropic = None  # type: ignore[assignment]


class IA:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.modelo = cfg.get("ia.modelo", "claude-opus-5-5")
        self.esforco = cfg.get("ia.esforco", "low")
        self.max_tokens = int(cfg.get("ia.max_tokens", 4000))
        self.cliente = None
        if cfg.get("ia.ativo") and anthropic is not None and Config.env("ANTHROPIC_API_KEY"):
            self.cliente = anthropic.Anthropic()

    @property
    def ativa(self) -> bool:
        return self.cliente is not None

    def json(self, sistema: str, prompt: str, esquema: dict) -> dict | None:
        """Gera uma resposta JSON validada pelo esquema. Retorna None se a IA
        estiver desligada, recusar ou falhar (o chamador usa o fallback)."""
        if not self.cliente:
            return None
        params: dict[str, Any] = dict(
            model=self.modelo,
            max_tokens=self.max_tokens,
            system=sistema,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": self.esforco,
                           "format": {"type": "json_schema", "schema": esquema}},
        )
        try:
            if self.modelo in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-fable-5-1"):
                # Fallback do lado do servidor caso o modelo principal recuse.
                resp = self.cliente.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
            else:
                resp = self.cliente.messages.create(**params)
        except anthropic.BadRequestError as e:
            log.warning("IA: requisição inválida (%s). Tentando sem fallback.", e.message)
            try:
                resp = self.cliente.messages.create(**params)
            except anthropic.APIError as e2:
                log.error("IA indisponível: %s", e2)
                return None
        except anthropic.RateLimitError:
            log.warning("IA: limite de taxa atingido; usando fallback sem IA neste ciclo")
            return None
        except anthropic.APIConnectionError:
            log.warning("IA: sem conexão; usando fallback sem IA")
            return None
        except anthropic.APIError as e:
            log.error("IA: erro de API: %s", e)
            return None

        if resp.stop_reason in ("refusal", "max_tokens"):
            log.warning("IA não concluiu (stop_reason=%s)", resp.stop_reason)
            return None
        texto = next((b.text for b in resp.content if b.type == "text"), None)
        if not texto:
            return None
        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            log.warning("IA devolveu JSON inválido")
            return None
