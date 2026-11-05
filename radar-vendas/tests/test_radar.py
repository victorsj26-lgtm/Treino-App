import json
from pathlib import Path

import pytest

from radar import config as cfgmod
from radar.agente.agente import Agente
from radar.agente.notificar import Notificador
from radar.analise import catalogo, compliance, precificacao, score, sourcing, texto
from radar.db import Banco
from radar.demo import ColetorDemo, MLDemo
from radar.fontes.coletores import parse_reddit, parse_rss_trends
from radar.ia import anuncios, atendimento
from radar.ia.llm import IA
from radar.marketplaces.shopee import assinar

FIX = Path(__file__).parent / "fixtures"
RAIZ = Path(__file__).parent.parent


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    c = cfgmod.carregar(raiz=tmp_path)
    c.dados["caminhos"]["catalogo"] = str(RAIZ / "catalogo.exemplo.csv")
    c.dados["notificacoes"]["telegram"] = False
    return c


# ------------------------------------------------------------------ texto
def test_filtra_noticias_e_aceita_produto():
    assert not texto.parece_produto("flamengo x palmeiras")
    assert not texto.parece_produto("lakers vs celtics")
    assert texto.parece_produto("organizador de gaveta")
    assert texto.parece_produto("magnetic cable organizer")


def test_traducao_glossario():
    assert texto.traduzir_glossario("Magnetic Cable Organizer") == "organizador de cabos magnético"
    assert texto.traduzir_glossario("random words") is None


def test_chave_ignora_acento_e_ordem():
    assert texto.chave("Luminária LED sensor") == texto.chave("sensor luminaria led")


# ---------------------------------------------------------------- fontes
def test_rss_trends_descarta_esporte():
    sinais = parse_rss_trends((FIX / "trends_us.xml").read_text(), "US")
    termos = [s.termo for s in sinais]
    assert "magnetic cable organizer" in termos
    assert not any("lakers" in t for t in termos)
    s = next(s for s in sinais if s.termo == "magnetic cable organizer")
    assert s.forca == 20000 and s.termo_pt == "organizador de cabos magnético"


def test_reddit():
    sinais = parse_reddit(json.loads((FIX / "reddit.json").read_text()), "x")
    assert len(sinais) == 2  # o post do gato fica de fora


# ---------------------------------------------------------- precificação
def test_tarifa_shopee_faixas(cfg):
    cfg.dados["shopee"]["vendedor_cpf"] = False
    t, _ = precificacao.tarifa_shopee(cfg, 50.0)
    assert t == pytest.approx(50 * 0.20 + 4.50)
    t, _ = precificacao.tarifa_shopee(cfg, 150.0)
    assert t == pytest.approx(150 * 0.14 + 20)


def test_tarifa_ml_degrau_79(cfg):
    t_baixo, frete_baixo = precificacao.tarifa_ml(cfg, 50.0)
    t_alto, frete_alto = precificacao.tarifa_ml(cfg, 100.0)
    assert frete_baixo == 0 and frete_alto > 0
    assert t_baixo == pytest.approx(50 * 0.13 + 6.75)
    assert precificacao.tarifa_ml(cfg, 50.0, tarifa_api=9.99)[0] == 9.99


def test_preco_minimo_respeita_limites(cfg):
    custos = precificacao.Custos(20.0)
    for canal in ("mercadolivre", "shopee"):
        piso = precificacao.preco_minimo(cfg, canal, custos)
        r = precificacao.calcular(cfg, canal, piso, custos)
        assert r.lucro >= cfg.get("limites.lucro_minimo_por_venda")
        assert r.margem >= cfg.get("limites.margem_minima")
        assert f"{piso:.2f}".endswith(".90")


def test_preco_sugerido_nunca_abaixo_do_piso(cfg):
    preco, piso = precificacao.preco_sugerido(cfg, "mercadolivre", precificacao.Custos(30.0), preco_mercado=20.0)
    assert preco >= piso


def test_vendas_necessarias_inclui_das(cfg):
    r = precificacao.vendas_necessarias(cfg, 20.0)
    assert r["vendas_semana"] > 50  # 1000/20 + DAS rateado
    assert r["das_semana"] > 0


def test_custo_maximo_sourcing(cfg):
    teto = sourcing.custo_maximo(cfg, 60.0)
    r = precificacao.calcular(cfg, "mercadolivre", 60.0, precificacao.Custos(teto))
    assert r.lucro >= cfg.get("limites.lucro_minimo_por_venda") - 0.01
    r2 = precificacao.calcular(cfg, "mercadolivre", 60.0, precificacao.Custos(teto + 1))
    assert r2.lucro < cfg.get("limites.lucro_minimo_por_venda") or r2.margem < cfg.get("limites.margem_minima")


# ------------------------------------------------------------ compliance
@pytest.mark.parametrize("termo,orgao", [
    ("fone bluetooth", "ANATEL"), ("carregador turbo", "ANATEL"), ("disjuntor 20a", "INMETRO"),
    ("lâmpada led 9w", "INMETRO"), ("creme facial", "ANVISA"),
])
def test_compliance_exige(termo, orgao):
    assert orgao in compliance.avaliar(termo).exige


@pytest.mark.parametrize("termo", ["vape descartável", "réplica relógio", "arma de pressão"])
def test_compliance_bloqueia(termo):
    assert compliance.avaliar(termo).bloqueado


@pytest.mark.parametrize("termo", ["armário organizador", "pilha aaa", "itens de cozinha", "organizador de cabos"])
def test_compliance_sem_falso_positivo(termo):
    assert compliance.avaliar(termo).livre


def test_liberacao_com_certificado():
    ok, _ = compliance.liberado_para_publicar("fone bluetooth", {})
    assert not ok
    ok, _ = compliance.liberado_para_publicar("fone bluetooth", {"anatel": "12345-67-89"})
    assert ok


# ----------------------------------------------------------------- score
def test_score_bloqueado_zera(cfg):
    a = {"total_resultados": 100, "preco_mediano": 50, "vendas_amostra": 500}
    s, _ = score.calcular(cfg, a, [{"fonte": "semente", "pais": "BR"}], compliance={"bloqueado": True})
    assert s == 0


def test_score_lacuna_internacional(cfg):
    a = {"total_resultados": 80, "preco_mediano": 70, "vendas_amostra": 100, "pct_full": 0, "pct_loja_oficial": 0}
    s1, c1 = score.calcular(cfg, a, [{"fonte": "reddit", "pais": "US"}])
    s2, c2 = score.calcular(cfg, a, [{"fonte": "semente", "pais": "BR"}])
    assert c1["lacuna_internacional"] and not c2["lacuna_internacional"]
    assert s1 > s2


def test_percentis():
    assert score.percentis([10, 20, 30, 40, 50]) == (20, 30, 40)


# --------------------------------------------------------------- catálogo
def test_catalogo_e_kits():
    prods = catalogo.carregar(RAIZ / "catalogo.exemplo.csv")
    assert len(prods) == 4
    p = prods[0]
    assert p["custo"] == 6.5 and p["especificacoes"]["Comprimento"] == "2 m"
    kits = catalogo.gerar_kits(prods)
    assert len(kits) == 4  # 3 pares + 1 trio do grupo organizacao_cabos
    k = kits[0]
    assert k["estoque"] == min(prods[0]["estoque"], prods[1]["estoque"])
    assert k["componentes"] == ["ORG-CAB-01", "ORG-CAB-02"]


def test_casar_termo_catalogo():
    prods = catalogo.carregar(RAIZ / "catalogo.exemplo.csv")
    assert catalogo.casar("organizador de cabos", prods)["sku"] == "ORG-CAB-01"
    assert catalogo.casar("garrafa térmica", prods) is None


# ---------------------------------------------------------------- textos
def test_titulo_limpo_e_limitado():
    t = anuncios.limpar_titulo("SUPER PROMOÇÃO Organizador de Cabos FRETE GRÁTIS whatsapp 11 99999-9999", 60)
    assert len(t) <= 60
    assert "promo" not in t.lower() and "frete" not in t.lower() and "9999" not in t


def test_template_sem_ia(cfg):
    prod = catalogo.carregar(RAIZ / "catalogo.exemplo.csv")[0]
    r = anuncios.gerar(IA(cfg), prod, 60, 120, ["organizador de cabos"])
    assert len(r["titulo_ml"]) <= 60 and "Genérica" not in r["titulo_ml"]
    assert "ESPECIFICAÇÕES" in r["descricao"] and "Polietileno" in r["descricao"]
    assert "6.5" not in r["descricao"]  # custo nunca vaza


def test_atendimento(cfg):
    ia = IA(cfg)
    r = atendimento.responder(ia, "Tem estoque? emite nota fiscal?", None, 0.75)
    assert not r["escalar"] and "nota fiscal" in r["resposta"]
    r = atendimento.responder(ia, "me passa seu whatsapp", {"nome": "x"}, 0.75)
    assert r["escalar"]
    r = atendimento.responder(ia, "Serve em tomada de 20A com fio 2,5mm?", {"nome": "x"}, 0.75)
    assert r["escalar"]  # sem IA e sem dado: escala, nunca inventa


# ------------------------------------------------------------------ shopee
def test_assinatura_shopee():
    import hashlib
    import hmac
    esperado = hmac.new(b"chave", b"123/api/v2/x1700000000", hashlib.sha256).hexdigest()
    assert assinar("chave", 123, "/api/v2/x", 1700000000) == esperado


# --------------------------------------------------------- agente (e2e)
def _agente(cfg, autonomia="operar"):
    cfg.dados["autonomia"] = autonomia
    banco = Banco(":memory:")
    return Agente(cfg, banco, MLDemo(), None, ColetorDemo(), IA(cfg), Notificador(cfg))


def test_ciclo_completo_operar(cfg):
    ag = _agente(cfg)
    res = ag.ciclo_completo()
    assert all(v.startswith("OK") for v in res.values()), res
    assert ag.banco.oportunidades(5)
    publicados = ag.banco.anuncios(status="publicado")
    assert len(publicados) == 7
    # testador de tomada exige INMETRO e não pode ser publicado sem o número
    pend = ag.banco.um("SELECT * FROM anuncios WHERE sku='TST-TOM-01'")
    assert pend["status"] == "pendente" and "INMETRO" in pend["erro"]
    # kit nunca mais barato que 92% da soma dos itens
    precos = {a["sku"]: a["preco"] for a in ag.banco.anuncios()}
    assert precos["KIT-ORG-CAB-01-ORG-CAB-02"] >= 0.92 * (precos["ORG-CAB-01"] + precos["ORG-CAB-02"]) - 0.01
    # pergunta com whatsapp escalada; a simples respondida
    assert len(ag.ml.respostas) == 1
    assert any(t["tipo"] == "pergunta" for t in ag.banco.tarefas_abertas())
    assert ag.banco.pedidos_periodo(7)
    assert (cfg.caminho("relatorios") / "relatorio.html").exists()


def test_modo_sugerir_nao_publica_nem_responde(cfg):
    ag = _agente(cfg, "sugerir")
    ag.ciclo_completo()
    assert ag.ml.publicados == [] and ag.ml.respostas == [] and ag.ml.precos == []
    assert ag.banco.anuncios(status="rascunho")


def test_limite_publicacoes_por_dia(cfg):
    cfg.dados["limites"]["max_publicacoes_por_dia"] = 2
    ag = _agente(cfg)
    ag.executar("pesquisa")
    ag.executar("catalogo")
    ag.executar("publicacao")
    ag.executar("publicacao")
    assert len(ag.ml.publicados) == 2


def test_rotina_com_erro_nao_derruba(cfg):
    ag = _agente(cfg)

    def quebra():
        raise RuntimeError("falha simulada")

    ag.pesquisar = quebra  # type: ignore[method-assign]
    assert ag.executar("pesquisa").startswith("ERRO")
    assert ag.executar("relatorio").startswith("OK")


# ------------------------------------------------------------ IA (mock)
class _Bloco:
    type = "text"

    def __init__(self, t):
        self.text = t


class _Resp:
    def __init__(self, t, stop="end_turn"):
        self.content = [_Bloco(t)]
        self.stop_reason = stop


class _Msgs:
    def __init__(self, resp):
        self.resp, self.chamadas = resp, []

    def create(self, **kw):
        self.chamadas.append(kw)
        return self.resp


class _Cliente:
    def __init__(self, resp):
        self.messages = _Msgs(resp)
        self.beta = type("B", (), {"messages": _Msgs(resp)})()


def test_ia_gera_anuncio_e_sanitiza(cfg):
    ia = IA(cfg)
    saida = {"titulo_ml": "ORGANIZADOR DE CABOS ESPIRAL PRETO 2 METROS PROMOÇÃO FRETE GRÁTIS MAIS TEXTO LONGO",
             "titulo_shopee": "Organizador de cabos", "descricao": "Bom produto\nChame no whatsapp 11 9999-9999",
             "palavras_chave": ["organizador"], "faq": [{"pergunta": "Cor?", "resposta": "Preto."}]}
    ia.cliente = _Cliente(_Resp(json.dumps(saida)))
    prod = catalogo.carregar(RAIZ / "catalogo.exemplo.csv")[0]
    r = anuncios.gerar(ia, prod, 60, 120)
    chamada = ia.cliente.beta.messages.chamadas[0]
    assert chamada["model"] == cfg.get("ia.modelo")
    assert chamada["output_config"]["format"]["type"] == "json_schema"
    assert len(r["titulo_ml"]) <= 60 and "PROMO" not in r["titulo_ml"].upper()
    assert "whatsapp" not in r["descricao"].lower() and "Cor? Preto." in r["descricao"]


def test_ia_recusa_cai_no_template(cfg):
    ia = IA(cfg)
    ia.cliente = _Cliente(_Resp("", stop="refusal"))
    prod = catalogo.carregar(RAIZ / "catalogo.exemplo.csv")[0]
    r = anuncios.gerar(ia, prod, 60, 120)
    assert "ESPECIFICAÇÕES" in r["descricao"]


def test_ia_baixa_confianca_escala(cfg):
    ia = IA(cfg)
    ia.cliente = _Cliente(_Resp(json.dumps({"resposta": "Olá! Acho que sim.", "escalar": False,
                                            "motivo": "", "confianca": 0.4})))
    r = atendimento.responder(ia, "Aguenta quantos metros de cabo dentro da espiral?", {"nome": "x"}, 0.75)
    assert r["escalar"]


def test_tarefa_envio_fecha_na_entrega(cfg):
    ag = _agente(cfg)
    ag.ciclo_completo()
    envios = [t for t in ag.banco.tarefas_abertas() if t["tipo"] == "envio"]
    assert envios
    for o in ag.ml._pedidos:
        o["tags"] = ["paid", "delivered"]
    ag.executar("pedidos")
    assert not [t for t in ag.banco.tarefas_abertas() if t["tipo"] == "envio"]
