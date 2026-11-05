"""Persistência em SQLite (arquivo único, zero custo, roda em qualquer máquina)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ESQUEMA = """
CREATE TABLE IF NOT EXISTS sinais (
    id INTEGER PRIMARY KEY,
    fonte TEXT NOT NULL,          -- google_trends_BR, reddit, ml_trends, semente...
    termo TEXT NOT NULL,          -- termo original
    termo_pt TEXT,                -- termo de busca em português
    pais TEXT,
    forca REAL DEFAULT 1,         -- intensidade relativa do sinal na fonte
    extra TEXT,
    coletado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sinais_termo ON sinais(termo_pt);

CREATE TABLE IF NOT EXISTS analises (
    id INTEGER PRIMARY KEY,
    termo TEXT NOT NULL,
    total_resultados INTEGER,
    preco_mediano REAL,
    preco_p25 REAL,
    preco_p75 REAL,
    vendas_amostra INTEGER,
    pct_full REAL,
    pct_loja_oficial REAL,
    categoria_id TEXT,
    categoria_nome TEXT,
    em_alta_ml INTEGER DEFAULT 0,
    bruto TEXT,
    analisado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_analises_termo ON analises(termo);

CREATE TABLE IF NOT EXISTS oportunidades (
    id INTEGER PRIMARY KEY,
    termo TEXT UNIQUE NOT NULL,
    score REAL,
    componentes TEXT,
    fontes TEXT,
    compliance TEXT,
    status TEXT DEFAULT 'nova',   -- nova | com_fornecedor | descartada | anunciada
    sku_catalogo TEXT,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anuncios (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL,
    marketplace TEXT NOT NULL,    -- mercadolivre | shopee
    status TEXT NOT NULL,         -- rascunho | pendente | publicado | erro | pausado
    externo_id TEXT,
    titulo TEXT,
    descricao TEXT,
    preco REAL,
    preco_piso REAL,
    categoria_id TEXT,
    dados TEXT,
    erro TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    UNIQUE(sku, marketplace)
);

CREATE TABLE IF NOT EXISTS pedidos (
    id TEXT NOT NULL,
    marketplace TEXT NOT NULL,
    status TEXT,
    data TEXT,
    sku TEXT,
    titulo TEXT,
    quantidade INTEGER,
    valor_total REAL,
    tarifa REAL,
    frete_vendedor REAL,
    custo_produto REAL,
    lucro REAL,
    notificado INTEGER DEFAULT 0,
    bruto TEXT,
    PRIMARY KEY (id, marketplace)
);

CREATE TABLE IF NOT EXISTS perguntas (
    id TEXT NOT NULL,
    marketplace TEXT NOT NULL,
    item_id TEXT,
    texto TEXT,
    resposta TEXT,
    status TEXT,                  -- respondida | escalada | ignorada
    confianca REAL,
    data TEXT,
    PRIMARY KEY (id, marketplace)
);

CREATE TABLE IF NOT EXISTS tarefas (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,           -- sourcing | atributos | envio | pergunta | compliance
    referencia TEXT,
    titulo TEXT NOT NULL,
    detalhe TEXT,
    status TEXT DEFAULT 'aberta',
    criado_em TEXT NOT NULL,
    UNIQUE(tipo, referencia)
);

CREATE TABLE IF NOT EXISTS execucoes (
    tarefa TEXT PRIMARY KEY,
    ultima TEXT,
    resultado TEXT
);

CREATE TABLE IF NOT EXISTS kv (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
"""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_data(texto: str) -> datetime:
    dt = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Banco:
    def __init__(self, caminho: str | Path):
        self.caminho = str(caminho)
        if self.caminho != ":memory:":
            Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.caminho, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(ESQUEMA)
        self.con.commit()

    # ---------------- utilitários genéricos ----------------
    def exec(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        cur = self.con.execute(sql, tuple(params))
        self.con.commit()
        return cur

    def todos(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, tuple(params)).fetchall()]

    def um(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        r = self.con.execute(sql, tuple(params)).fetchone()
        return dict(r) if r else None

    # ---------------- kv (tokens, estado) ----------------
    def kv_get(self, chave: str, padrao: Any = None) -> Any:
        r = self.um("SELECT valor FROM kv WHERE chave=?", (chave,))
        return json.loads(r["valor"]) if r else padrao

    def kv_set(self, chave: str, valor: Any) -> None:
        self.exec(
            "INSERT INTO kv(chave, valor) VALUES(?, ?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
            (chave, json.dumps(valor, ensure_ascii=False)),
        )

    # ---------------- sinais ----------------
    def add_sinal(self, fonte: str, termo: str, termo_pt: str | None, pais: str | None,
                  forca: float = 1.0, extra: dict | None = None) -> None:
        self.exec(
            "INSERT INTO sinais(fonte, termo, termo_pt, pais, forca, extra, coletado_em) VALUES(?,?,?,?,?,?,?)",
            (fonte, termo, termo_pt, pais, forca, json.dumps(extra or {}, ensure_ascii=False), agora()),
        )

    def sinais_recentes(self, horas: int = 72) -> list[dict]:
        limite = (datetime.now(timezone.utc) - timedelta(hours=horas)).isoformat(timespec="seconds")
        return self.todos("SELECT * FROM sinais WHERE coletado_em >= ?", (limite,))

    # ---------------- análises ----------------
    def add_analise(self, termo: str, a: dict) -> None:
        self.exec(
            """INSERT INTO analises(termo,total_resultados,preco_mediano,preco_p25,preco_p75,vendas_amostra,
               pct_full,pct_loja_oficial,categoria_id,categoria_nome,em_alta_ml,bruto,analisado_em)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (termo, a.get("total_resultados"), a.get("preco_mediano"), a.get("preco_p25"), a.get("preco_p75"),
             a.get("vendas_amostra"), a.get("pct_full"), a.get("pct_loja_oficial"), a.get("categoria_id"),
             a.get("categoria_nome"), int(bool(a.get("em_alta_ml"))),
             json.dumps(a.get("bruto", {}), ensure_ascii=False), agora()),
        )

    def ultima_analise(self, termo: str, max_horas: int | None = None) -> dict | None:
        r = self.um("SELECT * FROM analises WHERE termo=? ORDER BY id DESC LIMIT 1", (termo,))
        if r and max_horas is not None:
            if datetime.now(timezone.utc) - parse_data(r["analisado_em"]) > timedelta(hours=max_horas):
                return None
        return r

    # ---------------- oportunidades ----------------
    def upsert_oportunidade(self, termo: str, score: float, componentes: dict, fontes: list[str],
                            compliance: dict) -> None:
        self.exec(
            """INSERT INTO oportunidades(termo, score, componentes, fontes, compliance, atualizado_em)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(termo) DO UPDATE SET score=excluded.score, componentes=excluded.componentes,
               fontes=excluded.fontes, compliance=excluded.compliance, atualizado_em=excluded.atualizado_em""",
            (termo, score, json.dumps(componentes, ensure_ascii=False), json.dumps(fontes, ensure_ascii=False),
             json.dumps(compliance, ensure_ascii=False), agora()),
        )

    def oportunidades(self, limite: int = 50, status: str | None = None) -> list[dict]:
        sql = "SELECT * FROM oportunidades"
        params: list[Any] = []
        if status:
            sql += " WHERE status=?"
            params.append(status)
        sql += " ORDER BY score DESC LIMIT ?"
        params.append(limite)
        saida = []
        for r in self.todos(sql, params):
            for campo in ("componentes", "fontes", "compliance"):
                r[campo] = json.loads(r[campo] or "null")
            saida.append(r)
        return saida

    # ---------------- anúncios ----------------
    def upsert_anuncio(self, sku: str, marketplace: str, **campos: Any) -> None:
        existente = self.um("SELECT id FROM anuncios WHERE sku=? AND marketplace=?", (sku, marketplace))
        if "dados" in campos and not isinstance(campos["dados"], str):
            campos["dados"] = json.dumps(campos["dados"], ensure_ascii=False)
        campos["atualizado_em"] = agora()
        if existente:
            sets = ", ".join(f"{k}=?" for k in campos)
            self.exec(f"UPDATE anuncios SET {sets} WHERE id=?", [*campos.values(), existente["id"]])
        else:
            campos.setdefault("status", "rascunho")
            campos["criado_em"] = campos["atualizado_em"]
            cols = ["sku", "marketplace", *campos.keys()]
            ph = ",".join("?" for _ in cols)
            self.exec(f"INSERT INTO anuncios({','.join(cols)}) VALUES({ph})", [sku, marketplace, *campos.values()])

    def anuncios(self, marketplace: str | None = None, status: str | None = None) -> list[dict]:
        sql, params = "SELECT * FROM anuncios WHERE 1=1", []
        if marketplace:
            sql += " AND marketplace=?"
            params.append(marketplace)
        if status:
            sql += " AND status=?"
            params.append(status)
        linhas = self.todos(sql + " ORDER BY id", params)
        for r in linhas:
            r["dados"] = json.loads(r["dados"] or "{}")
        return linhas

    def publicacoes_hoje(self) -> int:
        hoje = datetime.now(timezone.utc).date().isoformat()
        r = self.um("SELECT COUNT(*) n FROM anuncios WHERE status='publicado' AND substr(atualizado_em,1,10)=?",
                    (hoje,))
        return r["n"] if r else 0

    # ---------------- pedidos ----------------
    def upsert_pedido(self, p: dict) -> bool:
        """Retorna True se o pedido é novo."""
        novo = self.um("SELECT 1 FROM pedidos WHERE id=? AND marketplace=?", (p["id"], p["marketplace"])) is None
        cols = ["id", "marketplace", "status", "data", "sku", "titulo", "quantidade", "valor_total", "tarifa",
                "frete_vendedor", "custo_produto", "lucro", "bruto"]
        vals = [p.get(c) if c != "bruto" else json.dumps(p.get("bruto", {}), ensure_ascii=False) for c in cols]
        upd = ", ".join(f"{c}=excluded.{c}" for c in cols[2:])
        self.exec(
            f"INSERT INTO pedidos({','.join(cols)}) VALUES({','.join('?' for _ in cols)}) "
            f"ON CONFLICT(id, marketplace) DO UPDATE SET {upd}",
            vals,
        )
        return novo

    def pedidos_periodo(self, dias: int) -> list[dict]:
        limite = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat(timespec="seconds")
        return self.todos(
            "SELECT * FROM pedidos WHERE data >= ? AND status NOT IN ('cancelled','cancelado','CANCELLED')",
            (limite,),
        )

    # ---------------- perguntas ----------------
    def pergunta_existe(self, pid: str, marketplace: str) -> bool:
        return self.um("SELECT 1 FROM perguntas WHERE id=? AND marketplace=?", (pid, marketplace)) is not None

    def add_pergunta(self, **p: Any) -> None:
        cols = list(p.keys())
        self.exec(
            f"INSERT OR REPLACE INTO perguntas({','.join(cols)}) VALUES({','.join('?' for _ in cols)})",
            list(p.values()),
        )

    # ---------------- tarefas humanas ----------------
    def add_tarefa(self, tipo: str, referencia: str, titulo: str, detalhe: str = "") -> bool:
        cur = self.exec(
            "INSERT OR IGNORE INTO tarefas(tipo, referencia, titulo, detalhe, criado_em) VALUES(?,?,?,?,?)",
            (tipo, referencia, titulo, detalhe, agora()),
        )
        return cur.rowcount > 0

    def tarefas_abertas(self) -> list[dict]:
        return self.todos("SELECT * FROM tarefas WHERE status='aberta' ORDER BY id")

    # ---------------- agendamento ----------------
    def ultima_execucao(self, tarefa: str) -> datetime | None:
        r = self.um("SELECT ultima FROM execucoes WHERE tarefa=?", (tarefa,))
        return parse_data(r["ultima"]) if r and r["ultima"] else None

    def marcar_execucao(self, tarefa: str, resultado: str) -> None:
        self.exec(
            "INSERT INTO execucoes(tarefa, ultima, resultado) VALUES(?,?,?) "
            "ON CONFLICT(tarefa) DO UPDATE SET ultima=excluded.ultima, resultado=excluded.resultado",
            (tarefa, agora(), resultado[:2000]),
        )
