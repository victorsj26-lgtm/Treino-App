"""Linha de comando.

    python -m radar iniciar          # cria config.yaml, .env e catalogo.csv
    python -m radar demo             # ciclo completo offline com dados simulados
    python -m radar conectar-ml      # autoriza sua conta do Mercado Livre
    python -m radar conectar-shopee  # autoriza sua loja Shopee (app aprovado)
    python -m radar auto             # O COMANDO ÚNICO: roda tudo, 24h, sozinho
    python -m radar ciclo            # roda todas as rotinas uma vez e sai
    python -m radar rotina pesquisa  # roda uma rotina específica
    python -m radar oportunidades    # lista o ranking
    python -m radar calcular 25.90 --custo 8 --canal shopee
    python -m radar status
    python -m radar concluir 12 13   # fecha tarefas pelo número
"""
from __future__ import annotations

import argparse
import logging
import shutil
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import config as cfgmod
from .agente.agente import Agente
from .agente.notificar import Notificador
from .analise import precificacao
from .db import Banco
from .fontes.coletores import Coletor
from .ia.llm import IA
from .marketplaces.mercadolivre import MercadoLivre
from .marketplaces.shopee import Shopee

ENV_EXEMPLO = """# Preencha e salve como .env (NUNCA envie este arquivo para o GitHub)
# Mercado Livre: https://developers.mercadolivre.com.br/devcenter  (crie um app)
ML_CLIENT_ID=
ML_CLIENT_SECRET=
# Shopee Open Platform (só após aprovação do app): https://open.shopee.com
SHOPEE_PARTNER_ID=
SHOPEE_PARTNER_KEY=
SHOPEE_REDIRECT=https://localhost/callback
# Claude (opcional - melhora anúncios, tradução de tendências e atendimento)
ANTHROPIC_API_KEY=
# Telegram (grátis): crie um bot com @BotFather e pegue seu chat id com @userinfobot
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
# Usado nas mensagens a fornecedores
RADAR_NOME=Victor
RADAR_CIDADE=
"""


def configurar_log(cfg: cfgmod.Config, verboso: bool) -> None:
    raiz = logging.getLogger()
    raiz.setLevel(logging.DEBUG if verboso else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%d/%m %H:%M:%S")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    raiz.handlers = [console]
    arq = cfg.raiz / cfg.get("notificacoes.arquivo_log", "dados/radar.log")
    arq.parent.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(arq, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    raiz.addHandler(fh)


def montar(cfg: cfgmod.Config, demo: bool = False) -> Agente:
    if demo:
        from .demo import ColetorDemo, MLDemo
        banco = Banco(cfg.raiz / "dados" / "demo.db")
        return Agente(cfg, banco, MLDemo(), None, ColetorDemo(), IA(cfg), Notificador(cfg))  # type: ignore[arg-type]
    banco = Banco(cfg.caminho("banco"))
    ml = MercadoLivre(banco, cfgmod.Config.env("ML_CLIENT_ID"), cfgmod.Config.env("ML_CLIENT_SECRET"),
                      cfg.get("mercadolivre.redirect_uri"), cfg.get("mercadolivre.site_id"),
                      usar_pkce=bool(cfg.get("mercadolivre.usar_pkce")))
    shopee = Shopee(banco, cfgmod.Config.env("SHOPEE_PARTNER_ID"), cfgmod.Config.env("SHOPEE_PARTNER_KEY"),
                    cfgmod.Config.env("SHOPEE_REDIRECT", "https://localhost/callback"),
                    cfg.get("shopee.ambiente", "producao"))
    return Agente(cfg, banco, ml, shopee if shopee.configurado else None, Coletor(), IA(cfg), Notificador(cfg))


def cmd_iniciar(cfg: cfgmod.Config, _: argparse.Namespace) -> None:
    raiz = cfg.raiz
    criados = []
    if not (raiz / "config.yaml").exists():
        shutil.copy(cfgmod.RAIZ / "config.example.yaml", raiz / "config.yaml")
        criados.append("config.yaml")
    if not (raiz / ".env").exists():
        (raiz / ".env").write_text(ENV_EXEMPLO, encoding="utf-8")
        criados.append(".env")
    if not (raiz / "catalogo.csv").exists():
        shutil.copy(cfgmod.RAIZ / "catalogo.exemplo.csv", raiz / "catalogo.csv")
        criados.append("catalogo.csv (exemplo: troque pelos seus produtos)")
    (raiz / "dados").mkdir(exist_ok=True)
    print("Criados:", ", ".join(criados) if criados else "nada (já existia tudo)")
    print("Próximos passos: preencha o .env, rode 'python -m radar demo' e depois 'python -m radar conectar-ml'.")


def cmd_conectar_ml(cfg: cfgmod.Config, _: argparse.Namespace) -> None:
    ag = montar(cfg)
    ml = ag.ml
    if not ml.configurado:
        sys.exit("Preencha ML_CLIENT_ID e ML_CLIENT_SECRET no .env primeiro.")
    print("1) Abra este link logado na sua conta de VENDEDOR e autorize:\n")
    print("   " + ml.url_autorizacao() + "\n")
    print("2) Você será redirecionado para o redirect_uri com ?code=XXXX na barra de endereço.")
    codigo = input("3) Cole aqui o valor de code: ").strip()
    if "code=" in codigo:
        codigo = codigo.split("code=")[1].split("&")[0]
    ml.trocar_codigo(codigo)
    print(f"Conectado! Usuário ML: {ml.usuario_id()}")


def cmd_conectar_shopee(cfg: cfgmod.Config, _: argparse.Namespace) -> None:
    ag = montar(cfg)
    if not ag.shopee:
        sys.exit("Preencha SHOPEE_PARTNER_ID e SHOPEE_PARTNER_KEY no .env (exige app aprovado).")
    print("Abra e autorize:\n\n   " + ag.shopee.url_autorizacao() + "\n")
    url = input("Cole a URL completa para onde foi redirecionado: ").strip()
    params = dict(p.split("=", 1) for p in url.split("?", 1)[-1].split("&") if "=" in p)
    ag.shopee.trocar_codigo(params["code"], int(params["shop_id"]))
    print("Shopee conectada.")


def cmd_auto(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    ag = montar(cfg, args.demo)
    parar = {"v": False}

    def sinal(*_: object) -> None:
        logging.getLogger("radar").info("Encerrando com segurança...")
        parar["v"] = True

    signal.signal(signal.SIGINT, sinal)
    signal.signal(signal.SIGTERM, sinal)
    ag.rodar_sempre(lambda: parar["v"])


def cmd_ciclo(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    ag = montar(cfg, args.demo)
    for nome, msg in ag.ciclo_completo().items():
        print(f"{nome:<11} {msg}")


def cmd_demo(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    (cfg.raiz / "dados" / "demo.db").unlink(missing_ok=True)
    cfg.dados["autonomia"] = "operar"
    cfg.dados["demo"] = True
    cfg.dados["notificacoes"]["telegram"] = False
    cfg.dados["caminhos"]["relatorios"] = "dados/demo_relatorios"
    cfg.dados["caminhos"]["rascunhos"] = "dados/demo_rascunhos"
    if not cfg.caminho("catalogo").exists():
        cfg.dados["caminhos"]["catalogo"] = str(cfgmod.RAIZ / "catalogo.exemplo.csv")
    ag = montar(cfg, demo=True)
    print("=== DEMONSTRAÇÃO (dados simulados, valores fictícios) ===")
    for nome in ("pesquisa", "catalogo", "publicacao", "perguntas", "pedidos", "precos", "sourcing", "relatorio"):
        print(f"{nome:<11} {ag.executar(nome)}")
    print("\nTop oportunidades:")
    for o in ag.banco.oportunidades(8):
        lac = " [lacuna internacional]" if o["componentes"].get("lacuna_internacional") else ""
        print(f"  {o['score']:5.1f}  {o['termo']}{lac}")
    print(f"\nRelatório: {cfg.caminho('relatorios') / 'relatorio.html'}")


def cmd_rotina(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    print(montar(cfg, args.demo).executar(args.nome))


def cmd_oportunidades(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    ag = montar(cfg, args.demo)
    for o in ag.banco.oportunidades(args.n):
        c = o["componentes"]
        flag = []
        if c.get("lacuna_internacional"):
            flag.append("lacuna")
        if o["compliance"].get("exige"):
            flag.append("exige " + "/".join(o["compliance"]["exige"]))
        if o["compliance"].get("bloqueado"):
            flag.append("BLOQUEADO")
        print(f"{o['score']:5.1f}  {o['termo']:<40} {o['status']:<15} {' '.join(flag)}")


def cmd_calcular(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    custos = precificacao.Custos(args.custo, args.embalagem)
    r = precificacao.calcular(cfg, args.canal, args.preco, custos, args.premium)
    print(f"Canal: {args.canal}  Preço: R$ {args.preco:.2f}")
    for k, v in r.dict().items():
        print(f"  {k:<15} {v:>10.2f}" if k != "margem" else f"  {k:<15} {v * 100:>9.1f}%")
    piso = precificacao.preco_minimo(cfg, args.canal, custos, args.premium)
    print(f"  preço mínimo (margem {cfg.get('limites.margem_minima') * 100:.0f}% e lucro "
          f"R$ {cfg.get('limites.lucro_minimo_por_venda'):.2f}): R$ {piso:.2f}")
    nec = precificacao.vendas_necessarias(cfg, r.lucro)
    if nec["vendas_semana"]:
        print(f"  Para R$ {cfg.get('meta.lucro_semanal'):.0f}/semana com esse lucro: "
              f"{nec['vendas_semana']} vendas/semana ({nec['vendas_dia']}/dia), DAS rateado R$ {nec['das_semana']}/sem")


def cmd_status(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    ag = montar(cfg, args.demo)
    print(f"Autonomia: {ag.autonomia}")
    print(f"Mercado Livre: {'conectado' if ag.ml.conectado else 'NÃO conectado'}")
    print(f"Shopee: {'conectada' if ag.shopee and ag.shopee.conectado else 'não conectada'}")
    print(f"IA: {'ativa (' + ag.ia.modelo + ')' if ag.ia.ativa else 'desligada (usando modelos fixos)'}")
    print(f"Telegram: {'ativo' if ag.notif.ativo else 'desligado'}")
    print(f"Produtos no catálogo (com kits): {len(ag.produtos())}")
    for e in ag.banco.todos("SELECT * FROM execucoes ORDER BY tarefa"):
        print(f"  {e['tarefa']:<11} {e['ultima']}  {e['resultado'][:90]}")
    tarefas = ag.banco.tarefas_abertas()
    print(f"Tarefas abertas para você: {len(tarefas)}")
    for t in tarefas[:15]:
        print(f"  #{t['id']:<4} [{t['tipo']}] {t['titulo']}")


def cmd_concluir(cfg: cfgmod.Config, args: argparse.Namespace) -> None:
    ag = montar(cfg, args.demo)
    for i in args.ids:
        ag.banco.exec("UPDATE tarefas SET status='concluida' WHERE id=?", (i,))
    print(f"{len(args.ids)} tarefa(s) concluída(s). Abertas: {len(ag.banco.tarefas_abertas())}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="radar", description="Radar Vendas - agente de vendas para marketplaces")
    p.add_argument("--config", help="caminho do config.yaml")
    p.add_argument("-v", "--verboso", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def novo(nome: str, func, ajuda: str, demo: bool = True) -> argparse.ArgumentParser:
        sp = sub.add_parser(nome, help=ajuda)
        if demo:
            sp.add_argument("--demo", action="store_true", help="usar dados simulados")
        sp.set_defaults(func=func)
        return sp

    novo("iniciar", cmd_iniciar, "cria config.yaml, .env e catalogo.csv", demo=False)
    novo("demo", cmd_demo, "demonstração offline do ciclo completo", demo=False)
    novo("conectar-ml", cmd_conectar_ml, "autoriza sua conta do Mercado Livre", demo=False)
    novo("conectar-shopee", cmd_conectar_shopee, "autoriza sua loja Shopee", demo=False)
    novo("auto", cmd_auto, "roda o agente 24h (comando único)")
    novo("ciclo", cmd_ciclo, "executa todas as rotinas uma vez")
    r = novo("rotina", cmd_rotina, "executa uma rotina")
    r.add_argument("nome", choices=["pesquisa", "catalogo", "publicacao", "perguntas", "pedidos", "precos",
                                    "sourcing", "relatorio"])
    o = novo("oportunidades", cmd_oportunidades, "lista o ranking de oportunidades")
    o.add_argument("-n", type=int, default=30)
    c = novo("calcular", cmd_calcular, "calcula lucro/preço mínimo de um produto", demo=False)
    c.add_argument("preco", type=float)
    c.add_argument("--custo", type=float, required=True)
    c.add_argument("--embalagem", type=float, default=2.5)
    c.add_argument("--canal", choices=["mercadolivre", "shopee"], default="mercadolivre")
    c.add_argument("--premium", action="store_true")
    novo("status", cmd_status, "mostra conexões, rotinas e tarefas")
    t = novo("concluir", cmd_concluir, "marca tarefas como concluídas (ids do status/relatório)")
    t.add_argument("ids", type=int, nargs="+")

    args = p.parse_args(argv)
    cfg = cfgmod.carregar(args.config)
    configurar_log(cfg, args.verboso)
    args.func(cfg, args)


if __name__ == "__main__":
    main()
