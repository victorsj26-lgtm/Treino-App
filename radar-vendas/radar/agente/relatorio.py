"""Relatório HTML (abre no celular) + resumo da meta semanal."""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from ..analise import precificacao
from ..config import Config
from ..db import Banco


def resumo_meta(cfg: Config, banco: Banco) -> dict:
    pedidos = banco.pedidos_periodo(7)
    pedidos_30 = banco.pedidos_periodo(30)
    lucro = sum(p["lucro"] or 0 for p in pedidos)
    faturamento = sum(p["valor_total"] or 0 for p in pedidos)
    n = len(pedidos)
    lucro_medio = (sum(p["lucro"] or 0 for p in pedidos_30) / len(pedidos_30)) if pedidos_30 else None
    meta = float(cfg.get("meta.lucro_semanal"))
    necessidade = precificacao.vendas_necessarias(cfg, lucro_medio or 0)
    fat_anual = sum(p["valor_total"] or 0 for p in pedidos_30) * 365 / 30
    limite = float(cfg.get("meta.limite_faturamento_anual"))
    alertas = []
    if cfg.get("meta.regime_tributario") == "mei" and fat_anual > limite * 0.8:
        alertas.append(f"Faturamento anualizado R$ {fat_anual:,.0f} perto/acima do limite MEI "
                       f"(R$ {limite:,.0f}). Planeje migração para ME/Simples com seu contador.")
    return {
        "lucro_7d": round(lucro, 2),
        "faturamento_7d": round(faturamento, 2),
        "vendas_7d": n,
        "meta": meta,
        "progresso": round(lucro / meta * 100, 1) if meta else 0,
        "lucro_medio_venda": round(lucro_medio, 2) if lucro_medio else None,
        "vendas_necessarias_semana": necessidade["vendas_semana"],
        "vendas_necessarias_dia": necessidade["vendas_dia"],
        "faturamento_anualizado": round(fat_anual, 2),
        "alertas": alertas,
    }


def texto_curto(cfg: Config, banco: Banco) -> str:
    m = resumo_meta(cfg, banco)
    ops = banco.oportunidades(5)
    tarefas = banco.tarefas_abertas()
    linhas = [
        f"📊 Radar Vendas — {datetime.now():%d/%m %H:%M}",
        f"Lucro 7d: R$ {m['lucro_7d']:.2f} / R$ {m['meta']:.2f} ({m['progresso']}%)",
        f"Vendas 7d: {m['vendas_7d']} | Faturamento 7d: R$ {m['faturamento_7d']:.2f}",
    ]
    if m["vendas_necessarias_dia"]:
        linhas.append(f"Ritmo necessário: {m['vendas_necessarias_dia']} vendas/dia "
                      f"(lucro médio R$ {m['lucro_medio_venda']:.2f})")
    if ops:
        linhas.append("Top oportunidades: " + "; ".join(f"{o['termo']} ({o['score']:.0f})" for o in ops))
    if tarefas:
        linhas.append(f"Tarefas para você: {len(tarefas)} (veja o relatório)")
    linhas += m["alertas"]
    return "\n".join(linhas)


def _e(v: object) -> str:
    return html.escape(str(v if v is not None else "—"))


def gerar_html(cfg: Config, banco: Banco, destino: Path) -> Path:
    m = resumo_meta(cfg, banco)
    ops = banco.oportunidades(30)
    anuncios = banco.anuncios()
    tarefas = banco.tarefas_abertas()
    pedidos = banco.pedidos_periodo(7)
    execs = banco.todos("SELECT * FROM execucoes ORDER BY tarefa")

    def linhas_ops() -> str:
        out = []
        for o in ops:
            c = o["componentes"] or {}
            comp = o["compliance"] or {}
            badge = ""
            if c.get("lacuna_internacional"):
                badge += '<span class="tag ok">lacuna internacional</span>'
            if comp.get("bloqueado"):
                badge += '<span class="tag bad">bloqueado</span>'
            elif comp.get("exige"):
                badge += f'<span class="tag warn">exige {_e("/".join(comp["exige"]))}</span>'
            out.append(
                f"<tr><td><b>{_e(o['termo'])}</b> {badge}<br><small>{_e(', '.join(o['fontes'] or []))}</small></td>"
                f"<td class=n>{o['score']:.0f}</td><td class=n>{_e(c.get('demanda'))}</td>"
                f"<td class=n>{_e(c.get('concorrencia'))}</td><td class=n>{_e(c.get('margem'))}</td>"
                f"<td>{_e(o['status'])}</td></tr>")
        return "\n".join(out) or "<tr><td colspan=6>Sem dados ainda</td></tr>"

    def linhas_anuncios() -> str:
        return "\n".join(
            f"<tr><td>{_e(a['sku'])}</td><td>{_e(a['marketplace'])}</td><td>{_e(a['titulo'])}</td>"
            f"<td class=n>{_e(a['preco'])}</td><td class=n>{_e(a['preco_piso'])}</td>"
            f"<td>{_e(a['status'])}<br><small>{_e(a['erro'] or '')}</small></td></tr>" for a in anuncios
        ) or "<tr><td colspan=6>Nenhum anúncio ainda</td></tr>"

    def linhas_tarefas() -> str:
        return "\n".join(
            f"<details><summary><small>#{t['id']}</small> <b>[{_e(t['tipo'])}]</b> {_e(t['titulo'])}</summary>"
            f"<pre>{_e(t['detalhe'])}</pre></details>" for t in tarefas
        ) or "<p>Nenhuma tarefa pendente.</p>"

    def linhas_pedidos() -> str:
        return "\n".join(
            f"<tr><td>{_e(p['data'][:16])}</td><td>{_e(p['titulo'])}</td><td class=n>{_e(p['valor_total'])}</td>"
            f"<td class=n>{_e(p['lucro'])}</td><td>{_e(p['status'])}</td></tr>" for p in pedidos
        ) or "<tr><td colspan=5>Sem vendas nos últimos 7 dias</td></tr>"

    if cfg.get("demo"):
        m["alertas"].insert(0, "DEMONSTRAÇÃO: todos os números desta página são simulados e fictícios.")
    alertas = "".join(f'<div class="alerta">{_e(a)}</div>' for a in m["alertas"])
    corpo = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Radar Vendas</title>
<style>
:root{{--bg:#f6f7f9;--fg:#15171a;--card:#fff;--mut:#5b6470;--line:#e3e6ea;--ok:#127a3e;--warn:#9a6200;--bad:#b42318;--acc:#2456d6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111316;--fg:#e8eaed;--card:#1a1d21;--mut:#9aa3ad;--line:#2b3036;--ok:#4cc38a;--warn:#e0a84a;--bad:#f07167;--acc:#7aa2ff}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}}
main{{max-width:1100px;margin:auto;padding:16px}}
h1{{font-size:22px;margin:4px 0 2px}} h2{{font-size:17px;margin:26px 0 8px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}
.kpi b{{display:block;font-size:22px;font-variant-numeric:tabular-nums}} .kpi span{{color:var(--mut);font-size:13px}}
.bar{{height:8px;background:var(--line);border-radius:4px;overflow:hidden;margin-top:8px}}
.bar i{{display:block;height:100%;background:var(--acc)}}
.wrap{{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}}
table{{border-collapse:collapse;width:100%;font-size:14px}} th,td{{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}
th{{color:var(--mut);font-weight:600}} .n{{text-align:right;font-variant-numeric:tabular-nums}}
small{{color:var(--mut)}} .tag{{font-size:11px;padding:1px 6px;border-radius:9px;margin-left:4px;border:1px solid}}
.ok{{color:var(--ok)}} .warn{{color:var(--warn)}} .bad{{color:var(--bad)}}
.alerta{{border-left:4px solid var(--warn);background:var(--card);padding:10px;margin:10px 0}}
details{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 10px;margin:6px 0}}
pre{{white-space:pre-wrap;font-size:13px}}
</style></head><body><main>
<h1>Radar Vendas</h1><small>Gerado em {datetime.now():%d/%m/%Y %H:%M} · autonomia: {_e(cfg.get('autonomia'))}</small>
{alertas}
<div class="kpis" style="margin-top:14px">
<div class="kpi"><span>Lucro 7 dias</span><b>R$ {m['lucro_7d']:.2f}</b><span>meta R$ {m['meta']:.2f}</span>
<div class="bar"><i style="width:{min(m['progresso'],100)}%"></i></div></div>
<div class="kpi"><span>Vendas 7 dias</span><b>{m['vendas_7d']}</b><span>faturamento R$ {m['faturamento_7d']:.2f}</span></div>
<div class="kpi"><span>Lucro médio/venda (30d)</span><b>{_e(m['lucro_medio_venda'])}</b><span>R$</span></div>
<div class="kpi"><span>Vendas necessárias</span><b>{_e(m['vendas_necessarias_dia'])}/dia</b><span>{_e(m['vendas_necessarias_semana'])}/semana</span></div>
</div>
<h2>Tarefas para você ({len(tarefas)})</h2>{linhas_tarefas()}
<h2>Oportunidades (score 0-100)</h2>
<div class="wrap"><table><tr><th>Termo</th><th class=n>Score</th><th class=n>Demanda</th><th class=n>Concorr.</th><th class=n>Margem</th><th>Status</th></tr>{linhas_ops()}</table></div>
<h2>Anúncios</h2>
<div class="wrap"><table><tr><th>SKU</th><th>Canal</th><th>Título</th><th class=n>Preço</th><th class=n>Piso</th><th>Status</th></tr>{linhas_anuncios()}</table></div>
<h2>Vendas (7 dias)</h2>
<div class="wrap"><table><tr><th>Data</th><th>Produto</th><th class=n>Valor</th><th class=n>Lucro</th><th>Status</th></tr>{linhas_pedidos()}</table></div>
<h2>Saúde do agente</h2>
<div class="wrap"><table><tr><th>Rotina</th><th>Última execução (UTC)</th><th>Resultado</th></tr>
{"".join(f"<tr><td>{_e(x['tarefa'])}</td><td>{_e(x['ultima'])}</td><td><small>{_e(x['resultado'])}</small></td></tr>" for x in execs)}
</table></div>
</main></body></html>"""
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "relatorio.html"
    arq.write_text(corpo, encoding="utf-8")
    (destino / f"relatorio_{datetime.now():%Y%m%d}.html").write_text(corpo, encoding="utf-8")
    return arq
