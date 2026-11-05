"""Carrega config.yaml + .env e expõe um objeto de configuração único."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

RAIZ = Path(__file__).resolve().parent.parent


def carregar_env(caminho: Path) -> None:
    """Loader mínimo de .env (KEY=VALUE). Não sobrescreve variáveis já definidas."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        valor = valor.strip().strip('"').strip("'")
        os.environ.setdefault(chave.strip(), valor)


def _mesclar(base: dict, extra: dict) -> dict:
    saida = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(saida.get(k), dict):
            saida[k] = _mesclar(saida[k], v)
        else:
            saida[k] = v
    return saida


class Config:
    def __init__(self, dados: dict, raiz: Path):
        self.dados = dados
        self.raiz = raiz

    def __getitem__(self, chave: str) -> Any:
        return self.dados[chave]

    def get(self, caminho: str, padrao: Any = None) -> Any:
        """Acesso por caminho pontuado: cfg.get('mercadolivre.tarifas.comissao_classico')."""
        atual: Any = self.dados
        for parte in caminho.split("."):
            if not isinstance(atual, dict) or parte not in atual:
                return padrao
            atual = atual[parte]
        return atual

    def caminho(self, chave: str) -> Path:
        p = Path(self.get(f"caminhos.{chave}"))
        return p if p.is_absolute() else self.raiz / p

    @staticmethod
    def env(nome: str, padrao: str | None = None) -> str | None:
        valor = os.environ.get(nome)
        return valor if valor not in (None, "") else padrao


def carregar(caminho_config: str | Path | None = None, raiz: Path | None = None) -> Config:
    raiz = Path(raiz) if raiz else Path(os.environ.get("RADAR_HOME", RAIZ))
    carregar_env(raiz / ".env")
    base = yaml.safe_load((RAIZ / "config.example.yaml").read_text(encoding="utf-8"))
    alvo = Path(caminho_config) if caminho_config else raiz / "config.yaml"
    usuario = {}
    if alvo.exists():
        usuario = yaml.safe_load(alvo.read_text(encoding="utf-8")) or {}
    return Config(_mesclar(base, usuario), raiz)
