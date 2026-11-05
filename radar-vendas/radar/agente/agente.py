"""Orquestrador: o agente que roda todas as rotinas, em ciclo, 24h.

Rotinas (intervalos em config.yaml > agenda):
  pesquisa   - coleta tendências BR + exterior, analisa no ML, calcula score
  catalogo   - casa oportunidades com seu catálogo, gera kits e rascunhos de anúncio
  publicacao - publica rascunhos aprovados (só em autonomia "operar")
  perguntas  - responde compradores (ou escala para você)
  pedidos    - sincroniza vendas, calcula lucro real, avisa o que postar
  precos     - reprecifica dentro do piso de margem
  sourcing   - para oportunidades sem produto: teto de custo + mensagem a fornecedor
  relatorio  - relatório HTML + resumo no Telegram
"""
from __future__ import annotations

import csv
import json
import logging
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from ..analise import catalogo as cat
from ..analise import compliance, precificacao, score, sourcing, texto
from ..config import Config
from ..db import Banco
from ..fontes.coletores import Coletor, Sinal
from ..http import ErroHTTP
from ..ia import anuncios, atendimento
from ..ia.llm import IA
from ..marketplaces.mercadolivre import MercadoLivre
from ..marketplaces.shopee import Shopee
from . import relatorio
from .notificar import Notificador

log = logging.getLogger("radar.agente")

ESQUEMA_TRADUCAO = {
    "type": "object",
    "properties": {"itens": {"type": "array", "items": {
        "type": "object",
        "properties": {"original": {"type": "string"}, "termo_pt": {"type": "string"},
                       "eh_produto_fisico": {"type": "boolean"}},
        "required": ["original", "termo_pt", "eh_produto_fisico"], "additionalProperties": False}}},
    "required": ["itens"],
    "additionalProperties": False,
}


class Agente:
    def __init__(self, cfg: Config, banco: Banco, ml: MercadoLivre, shopee: Shopee | None,
                 coletor: Coletor, ia: IA, notificador: Notificador):
        self.cfg = cfg
        self.banco = banco
        self.ml = ml
        self.shopee = shopee
        self.coletor = coletor
        self.ia = ia
        self.notif = notificador
        self._tendencias_ml: set[str] = set()

    # ================================================================ util
    @property
    def autonomia(self) -> str:
        return self.cfg.get("autonomia", "sugerir")

    def produtos(self) -> list[dict]:
        base = cat.carregar(self.cfg.caminho("catalogo"))
        return base + cat.gerar_kits(base)

    def _produto_por_sku(self, sku: str) -> dict | None:
        return next((p for p in self.produtos() if p["sku"] == sku), None)

    # ============================================================ pesquisa
    def _traduzir_pendentes(self, sinais: list[Sinal]) -> None:
        pendentes = [s for s in sinais if not s.termo_pt]
        if not pendentes or not self.ia.ativa:
            return
        lista = "\n".join(f"- {s.termo} | contexto: {s.extra.get('titulo', '')[:120]}" for s in pendentes[:60])
        r = self.ia.json(
            "Você converte tendências estrangeiras em termos de busca de produto usados por compradores "
            "brasileiros no Mercado Livre (2 a 5 palavras, português). Marque eh_produto_fisico=false para "
            "notícias, pessoas, eventos, serviços, apps, filmes e jogos.",
            f"Itens:\n{lista}", ESQUEMA_TRADUCAO)
        if not r:
            return
        mapa = {i["original"].strip().lower(): i for i in r["itens"]}
        for s in pendentes:
            i = mapa.get(s.termo.strip().lower())
            if i and i["eh_produto_fisico"]:
                s.termo_pt = texto.normalizar(i["termo_pt"])

    def analisar_mercado(self, termo: str) -> dict:
        cache = self.banco.ultima_analise(termo, max_horas=12)
        if cache:
            cache["bruto"] = json.loads(cache.get("bruto") or "{}")
            return cache
        try:
            r = self.ml.buscar(termo, self.cfg.get("pesquisa.resultados_por_busca", 50))
        except Exception as e:  # noqa: BLE001 - HTTP 401/403 sem token, rede caída etc.
            status = getattr(e, "status", type(e).__name__)
            log.warning("Busca ML falhou para '%s' (%s). Verifique a internet e rode: python -m radar conectar-ml",
                        termo, status)
            return {"termo": termo, "total_resultados": None}
        itens = r.get("results", [])
        precos = [float(i["price"]) for i in itens if i.get("price")]
        p25, med, p75 = score.percentis(precos)
        vendas = sum(int(i.get("sold_quantity") or 0) for i in itens)
        n = len(itens) or 1
        cats = Counter(i.get("category_id") for i in itens if i.get("category_id"))
        analise = {
            "termo": termo,
            "total_resultados": (r.get("paging") or {}).get("total", len(itens)),
            "preco_mediano": med, "preco_p25": p25, "preco_p75": p75,
            "vendas_amostra": vendas,
            "pct_full": sum(1 for i in itens if (i.get("shipping") or {}).get("logistic_type") == "fulfillment") / n,
            "pct_loja_oficial": sum(1 for i in itens if i.get("official_store_id")) / n,
            "categoria_id": cats.most_common(1)[0][0] if cats else None,
            "em_alta_ml": texto.chave(termo) in self._tendencias_ml,
            "bruto": {"titulos": [i.get("title") for i in itens[:10]]},
        }
        self.banco.add_analise(termo, analise)
        return analise

    def pesquisar(self) -> str:
        p = self.cfg.get("pesquisa")
        sinais: list[Sinal] = self.coletor.sementes(p["nichos_semente"])
        sinais += self.coletor.google_trends(p["paises_google_trends"])
        sinais += self.coletor.reddit(p["subreddits"])
        try:
            tend = self.ml.tendencias()
            sinais += self.coletor.ml_trends(tend)
            self._tendencias_ml = {texto.chave(t["keyword"]) for t in tend if t.get("keyword")}
        except Exception as e:  # noqa: BLE001
            log.warning("Tendências do ML indisponíveis: %s", e)
        self._traduzir_pendentes(sinais)
        for s in sinais:
            self.banco.add_sinal(s.fonte, s.termo, s.termo_pt, s.pais, s.forca, s.extra)

        grupos: dict[str, list[dict]] = defaultdict(list)
        nomes: dict[str, str] = {}
        for s in self.banco.sinais_recentes(72):
            if not s["termo_pt"]:
                continue
            k = texto.chave(s["termo_pt"])
            if k:
                grupos[k].append(s)
                nomes.setdefault(k, texto.normalizar(s["termo_pt"]))

        def prioridade(k: str) -> tuple:
            fontes = {x["fonte"] for x in grupos[k]}
            return (len(fontes), sum(1 for x in grupos[k] if x["pais"] not in ("BR", None)))

        escolhidos = sorted(grupos, key=prioridade, reverse=True)[: p["max_termos_por_ciclo"]]
        produtos = self.produtos()
        falhas_seguidas = 0
        for k in escolhidos:
            termo = nomes[k]
            analise = self.analisar_mercado(termo)
            if analise.get("total_resultados") is None:
                falhas_seguidas += 1
                if falhas_seguidas >= 3:
                    raise RuntimeError("Busca do Mercado Livre indisponível (3 falhas seguidas). "
                                       "Verifique internet e rode: python -m radar conectar-ml")
                continue
            falhas_seguidas = 0
            comp = compliance.avaliar(termo).dict()
            match = cat.casar(termo, produtos)
            valor, comps = score.calcular(self.cfg, analise, grupos[k], match["custo"] if match else None, comp)
            self.banco.upsert_oportunidade(termo, valor, comps, sorted({x["fonte"] for x in grupos[k]}), comp)
            if match:
                self.banco.exec("UPDATE oportunidades SET sku_catalogo=?, status=CASE WHEN status='nova' "
                                "THEN 'com_fornecedor' ELSE status END WHERE termo=?", (match["sku"], termo))
        top = self.banco.oportunidades(3)
        return f"{len(sinais)} sinais, {len(escolhidos)} termos analisados. Top: " + \
            ", ".join(f"{o['termo']}={o['score']}" for o in top)

    # ============================================================ catálogo
    def preparar_anuncios(self) -> str:
        produtos = self.produtos()
        if not produtos:
            self.banco.add_tarefa("catalogo", "vazio", "Cadastre produtos no catalogo.csv",
                                  "O agente só anuncia o que você consegue entregar. Veja catalogo.exemplo.csv "
                                  "e a aba de sourcing do relatório para saber o que buscar.")
            return "catálogo vazio"
        canais = [m for m in ("mercadolivre", "shopee") if self.cfg.get(f"{m}.ativo")]
        criados = 0
        for prod in produtos:
            if prod["estoque"] <= 0 and prod["modelo_negocio"] != "sob_encomenda":
                continue
            termo = prod.get("termo_mercado") or prod["nome"]
            analise = self.analisar_mercado(termo)
            texto_comp = " ".join([prod["nome"], termo, " ".join(prod["especificacoes"].keys())])
            liberado, motivos = compliance.liberado_para_publicar(texto_comp, prod["certificacoes"])
            for canal in canais:
                atual = self.banco.um("SELECT status FROM anuncios WHERE sku=? AND marketplace=?", (prod["sku"], canal))
                if atual and atual["status"] in ("publicado", "pausado"):
                    continue
                custos = precificacao.Custos(prod["custo"], prod["embalagem"])
                try:
                    preco, piso = precificacao.preco_sugerido(self.cfg, canal, custos, analise.get("preco_mediano"))
                except ValueError:
                    continue
                if prod.get("eh_kit"):
                    preco = max(preco, self._preco_kit(prod, canal))
                if not analise.get("preco_mediano"):
                    motivos_canal = motivos + ["Sem dados de mercado (busca ML indisponível): preço não validado"]
                elif analise.get("preco_p75") and piso > analise["preco_p75"] * 1.15:
                    motivos_canal = motivos + [f"Piso R$ {piso:.2f} muito acima do mercado "
                                               f"(p75 R$ {analise['preco_p75']:.2f}): custo alto demais"]
                else:
                    motivos_canal = motivos
                textos = anuncios.gerar(self.ia, prod, self.cfg.get("mercadolivre.titulo_max"),
                                        self.cfg.get("shopee.titulo_max"), [termo],
                                        analise.get("bruto", {}).get("titulos"))
                status = "rascunho" if not motivos_canal else "pendente"
                titulo = textos["titulo_ml"] if canal == "mercadolivre" else textos["titulo_shopee"]
                self.banco.upsert_anuncio(
                    prod["sku"], canal, status=status, titulo=titulo, descricao=textos["descricao"],
                    preco=preco, preco_piso=piso, categoria_id=analise.get("categoria_id"),
                    erro="; ".join(motivos_canal) or None,
                    dados={"termo": termo, "faq": textos.get("faq", []), "palavras": textos.get("palavras_chave", [])})
                if motivos_canal:
                    self.banco.add_tarefa("compliance", f"{prod['sku']}:{canal}", f"Liberar {prod['sku']} ({canal})",
                                          "\n".join(motivos_canal))
                criados += 1
                self._exportar_rascunho(prod, canal, titulo, textos["descricao"], preco)
        return f"{criados} rascunhos atualizados ({len(produtos)} produtos incl. kits)"

    def _preco_kit(self, kit: dict, canal: str) -> float:
        """Kit não pode sair mais barato que a soma dos itens: alvo = 92% da soma."""
        soma = 0.0
        for sku in kit.get("componentes", []):
            item = self._produto_por_sku(sku)
            if not item:
                continue
            a = self.analisar_mercado(item.get("termo_mercado") or item["nome"])
            p, _ = precificacao.preco_sugerido(self.cfg, canal, precificacao.Custos(item["custo"], item["embalagem"]),
                                               a.get("preco_mediano"))
            soma += p
        return precificacao._arredondar_psicologico(soma * 0.92) if soma else 0.0

    def _exportar_rascunho(self, prod: dict, canal: str, titulo: str, descricao: str, preco: float) -> None:
        pasta = self.cfg.caminho("rascunhos")
        pasta.mkdir(parents=True, exist_ok=True)
        arq = pasta / f"{canal}.csv"
        linhas = {}
        if arq.exists():
            with open(arq, encoding="utf-8", newline="") as f:
                linhas = {r["sku"]: r for r in csv.DictReader(f)}
        linhas[prod["sku"]] = {
            "sku": prod["sku"], "titulo": titulo, "preco": f"{preco:.2f}", "estoque": prod["estoque"],
            "peso_g": prod["peso_g"], "altura_cm": prod["altura_cm"], "largura_cm": prod["largura_cm"],
            "comprimento_cm": prod["comprimento_cm"], "gtin": prod["gtin"], "fotos": "|".join(prod["fotos"]),
            "descricao": descricao,
        }
        with open(arq, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(next(iter(linhas.values())).keys()))
            w.writeheader()
            w.writerows(linhas.values())

    # =========================================================== publicação
    def _corpo_ml(self, anuncio: dict, prod: dict) -> tuple[dict | None, list[str]]:
        categoria = anuncio.get("categoria_id")
        if not categoria:
            pred = self.ml.prever_categoria(anuncio["titulo"])
            categoria = pred and pred.get("category_id")
        if not categoria:
            return None, ["Categoria não identificada"]
        atributos = [{"id": k, "value_name": v} for k, v in prod["atributos_ml"].items()]
        if prod.get("gtin"):
            atributos.append({"id": "GTIN", "value_name": prod["gtin"]})
        informados = {a["id"] for a in atributos}
        faltando = []
        for a in self.ml.atributos_categoria(categoria):
            tags = a.get("tags") or {}
            if (tags.get("required") or tags.get("catalog_required")) and a["id"] not in informados:
                if a["id"] == "GTIN":
                    continue  # tratado pelo ML com motivo de ausência quando aplicável
                faltando.append(f"{a['id']} ({a.get('name')})")
        if faltando:
            return None, ["Atributos obrigatórios faltando no catálogo (coluna atributos_ml): " + ", ".join(faltando)]
        fotos = []
        for f in prod["fotos"]:
            if f.startswith("http"):
                fotos.append({"source": f})
            else:
                caminho = Path(f) if Path(f).is_absolute() else self.cfg.raiz / f
                fotos.append({"id": self.ml.subir_imagem(caminho)})
        if not fotos:
            return None, ["Produto sem fotos (coluna fotos)"]
        termos = [{"id": "WARRANTY_TYPE", "value_name": "Garantia do vendedor"},
                  {"id": "WARRANTY_TIME", "value_name": "90 dias"}]
        if prod["modelo_negocio"] == "sob_encomenda" and prod["prazo_dias"] > 1:
            termos.append({"id": "MANUFACTURING_TIME", "value_name": f"{prod['prazo_dias']} dias"})
        corpo = {
            "title": anuncio["titulo"],
            "category_id": categoria,
            "price": anuncio["preco"],
            "currency_id": "BRL",
            "available_quantity": max(prod["estoque"], 1),
            "buying_mode": "buy_it_now",
            "condition": "new",
            "listing_type_id": self.cfg.get("mercadolivre.tipo_anuncio"),
            "pictures": fotos,
            "attributes": atributos,
            "sale_terms": termos,
            "shipping": {"mode": "me2", "local_pick_up": False,
                         "free_shipping": anuncio["preco"] >= self.cfg.get("mercadolivre.tarifas.limite_custo_fixo")},
        }
        return corpo, []

    def publicar(self) -> str:
        if self.autonomia != "operar":
            n = len(self.banco.anuncios(status="rascunho"))
            if n:
                self.notif.enviar(f"{n} anúncios prontos em rascunho. Revise o relatório e mude "
                                  f"autonomia para 'operar' quando quiser publicação automática.")
            return f"autonomia={self.autonomia}: nada publicado ({n} rascunhos)"
        limite = int(self.cfg.get("limites.max_publicacoes_por_dia")) - self.banco.publicacoes_hoje()
        feitos, erros = 0, 0
        for a in self.banco.anuncios(status="rascunho"):
            if feitos >= limite:
                break
            prod = self._produto_por_sku(a["sku"])
            if not prod:
                continue
            try:
                if a["marketplace"] == "mercadolivre" and self.ml.conectado:
                    corpo, problemas = self._corpo_ml(a, prod)
                    if problemas:
                        self.banco.upsert_anuncio(a["sku"], "mercadolivre", status="pendente", erro="; ".join(problemas))
                        self.banco.add_tarefa("atributos", f"{a['sku']}:ml", f"Completar {a['sku']} no catálogo",
                                              "\n".join(problemas))
                        continue
                    item = self.ml.criar_anuncio(corpo, a["descricao"])
                    self.banco.upsert_anuncio(a["sku"], "mercadolivre", status="publicado", externo_id=item["id"],
                                              categoria_id=corpo["category_id"], erro=None,
                                              dados={**a["dados"], "link": item.get("permalink")})
                    self.notif.enviar(f"✅ Publicado no ML: {a['titulo']} — R$ {a['preco']:.2f}\n{item.get('permalink', '')}")
                    feitos += 1
                elif a["marketplace"] == "shopee" and self.shopee and self.shopee.conectado:
                    item = self._publicar_shopee(a, prod)
                    self.banco.upsert_anuncio(a["sku"], "shopee", status="publicado", externo_id=str(item.get("item_id")),
                                              erro=None)
                    self.notif.enviar(f"✅ Publicado na Shopee: {a['titulo']} — R$ {a['preco']:.2f}")
                    feitos += 1
            except Exception as e:  # noqa: BLE001
                erros += 1
                self.banco.upsert_anuncio(a["sku"], a["marketplace"], status="erro", erro=str(e)[:500])
                log.error("Falha ao publicar %s em %s: %s", a["sku"], a["marketplace"], e)
        return f"{feitos} publicados, {erros} erros"

    def _publicar_shopee(self, a: dict, prod: dict) -> dict:
        assert self.shopee
        imagens = [self.shopee.subir_imagem(Path(f) if Path(f).is_absolute() else self.cfg.raiz / f)
                   for f in prod["fotos"] if not f.startswith("http")]
        if not imagens:
            raise RuntimeError("Shopee exige fotos locais (arquivos) para upload")
        categoria = self.shopee.sugerir_categoria(a["titulo"])
        corpo = {
            "original_price": a["preco"], "description": a["descricao"], "item_name": a["titulo"],
            "seller_stock": [{"stock": max(prod["estoque"], 1)}], "weight": round(prod["peso_g"] / 1000, 3) or 0.1,
            "item_sku": prod["sku"], "category_id": categoria, "image": {"image_id_list": imagens[:9]},
            "logistic_info": [{"logistic_id": c, "enabled": True} for c in self.shopee.canais_logistica()],
            "dimension": {"package_height": int(prod["altura_cm"] or 5), "package_width": int(prod["largura_cm"] or 10),
                          "package_length": int(prod["comprimento_cm"] or 15)},
            "brand": {"brand_id": 0, "original_brand_name": prod.get("marca") or "NoBrand"},
            "condition": "NEW",
        }
        return self.shopee.criar_anuncio(corpo)

    # ============================================================ perguntas
    def perguntas(self) -> str:
        if not self.ml.conectado:
            return "ML não conectado"
        mapa = {a["externo_id"]: a["sku"] for a in self.banco.anuncios("mercadolivre") if a["externo_id"]}
        respondidas = escaladas = 0
        conf_min = float(self.cfg.get("limites.confianca_minima_resposta"))
        for q in self.ml.perguntas_pendentes():
            qid = str(q["id"])
            if self.banco.pergunta_existe(qid, "mercadolivre"):
                continue
            sku = mapa.get(q.get("item_id"))
            prod = self._produto_por_sku(sku) if sku else None
            r = atendimento.responder(self.ia, q.get("text", ""), prod, conf_min)
            pode_responder = self.autonomia == "operar" and not r["escalar"]
            if pode_responder:
                self.ml.responder(qid, r["resposta"])
                respondidas += 1
                status = "respondida"
            else:
                escaladas += 1
                status = "escalada"
                sugestao = f"\nSugestão: {r['resposta']}" if r["resposta"] else ""
                self.banco.add_tarefa("pergunta", qid, f"Responder pergunta no ML ({sku or q.get('item_id')})",
                                      f"Pergunta: {q.get('text')}\nMotivo: {r['motivo']}{sugestao}")
                self.notif.enviar(f"❓ Pergunta para você responder ({sku or q.get('item_id')}):\n"
                                  f"{q.get('text')}{sugestao}", urgente=True)
            self.banco.add_pergunta(id=qid, marketplace="mercadolivre", item_id=q.get("item_id"),
                                    texto=q.get("text"), resposta=r["resposta"], status=status,
                                    confianca=r["confianca"], data=q.get("date_created"))
        return f"{respondidas} respondidas, {escaladas} escaladas"

    # ============================================================== pedidos
    def pedidos(self) -> str:
        novos = 0
        mapa = {a["externo_id"]: a["sku"] for a in self.banco.anuncios("mercadolivre") if a["externo_id"]}
        if self.ml.conectado:
            desde = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S.000-00:00")
            for o in self.ml.pedidos_recentes(desde):
                item = (o.get("order_items") or [{}])[0]
                item_id = (item.get("item") or {}).get("id")
                sku = item.get("item", {}).get("seller_sku") or mapa.get(item_id)
                qtd = int(item.get("quantity") or 1)
                prod = self._produto_por_sku(sku) if sku else None
                tarifa = float(item.get("sale_fee") or 0) * qtd
                envio = (o.get("shipping") or {}).get("id")
                frete = self.ml.custo_envio(envio) if envio else 0.0
                custo = (prod["custo"] + prod["embalagem"]) * qtd if prod else 0.0
                total = float(o.get("total_amount") or 0)
                imposto = total * precificacao.aliquota_imposto(self.cfg)
                p = {"id": str(o["id"]), "marketplace": "mercadolivre", "status": o.get("status"),
                     "data": o.get("date_created"), "sku": sku, "titulo": (item.get("item") or {}).get("title"),
                     "quantidade": qtd, "valor_total": total, "tarifa": tarifa, "frete_vendedor": frete,
                     "custo_produto": custo, "lucro": round(total - tarifa - frete - custo - imposto, 2), "bruto": o}
                tags = o.get("tags") or []
                if "delivered" in tags or "shipped" in tags or o.get("status") == "cancelled":
                    self.banco.exec("UPDATE tarefas SET status='concluida' WHERE tipo='envio' AND referencia=?",
                                    (p["id"],))
                if self.banco.upsert_pedido(p) and o.get("status") == "paid" and "shipped" not in tags:
                    novos += 1
                    origem = ""
                    if prod and prod["modelo_negocio"] in ("sob_encomenda", "misto"):
                        origem = f"\n⚠️ Comprar no fornecedor: {prod['fornecedor']}"
                    self.notif.enviar(f"💰 NOVA VENDA ML: {qtd}x {p['titulo']} — R$ {total:.2f} "
                                      f"(lucro est. R$ {p['lucro']:.2f}){origem}\nSeparar, embalar e postar.",
                                      urgente=True)
                    self.banco.add_tarefa("envio", p["id"], f"Enviar pedido {p['id']} ({qtd}x {sku})",
                                          f"Produto: {p['titulo']}{origem}")
        if self.shopee and self.shopee.conectado:
            desde_ts = int(time.time()) - 15 * 86400  # API limita a janela a 15 dias
            for o in self.shopee.pedidos_recentes(desde_ts):
                itens = o.get("item_list") or [{}]
                sku = itens[0].get("item_sku") or itens[0].get("model_sku")
                qtd = sum(int(i.get("model_quantity_purchased") or 1) for i in itens)
                prod = self._produto_por_sku(sku) if sku else None
                total = float(o.get("total_amount") or 0)
                tarifa, _ = precificacao.tarifa_shopee(self.cfg, total / max(qtd, 1))
                custo = (prod["custo"] + prod["embalagem"]) * qtd if prod else 0.0
                p = {"id": o["order_sn"], "marketplace": "shopee", "status": o.get("order_status"),
                     "data": datetime.fromtimestamp(o.get("create_time", time.time()), timezone.utc).isoformat(),
                     "sku": sku, "titulo": itens[0].get("item_name"), "quantidade": qtd, "valor_total": total,
                     "tarifa": tarifa * qtd, "frete_vendedor": 0.0, "custo_produto": custo,
                     "lucro": round(total - tarifa * qtd - custo, 2), "bruto": o}
                if self.banco.upsert_pedido(p) and o.get("order_status") == "READY_TO_SHIP":
                    novos += 1
                    self.notif.enviar(f"💰 NOVA VENDA Shopee: {qtd}x {p['titulo']} — R$ {total:.2f}", urgente=True)
        return f"{novos} vendas novas"

    # =============================================================== preços
    def precos(self) -> str:
        if self.autonomia != "operar" or not self.ml.conectado:
            return "reprecificação desligada (requer autonomia=operar e ML conectado)"
        var_max = float(self.cfg.get("limites.max_variacao_preco_dia"))
        ajustes = 0
        vendas_7d = Counter(p["sku"] for p in self.banco.pedidos_periodo(7))
        for a in self.banco.anuncios("mercadolivre", "publicado"):
            analise = self.analisar_mercado(a["dados"].get("termo") or a["titulo"])
            mediana = analise.get("preco_mediano")
            if not mediana:
                continue
            atual = a["preco"]
            vendeu = vendas_7d.get(a["sku"], 0)
            eh_kit = a["sku"].startswith("KIT-")
            if vendeu >= 5:
                alvo = atual * 1.03            # vendendo bem: testa subir
            elif vendeu == 0 and self.ml.visitas(a["externo_id"]) > 50:
                alvo = atual * 0.96            # visita sem venda: preço provavelmente acima
            elif eh_kit:
                continue                       # kit não segue a mediana de outro produto
            else:
                alvo = mediana * 0.97
            alvo = max(min(alvo, atual * (1 + var_max)), atual * (1 - var_max))
            alvo = precificacao._arredondar_psicologico(alvo) if alvo > a["preco_piso"] else a["preco_piso"]
            if abs(alvo - atual) / atual < 0.02:
                continue
            self.ml.atualizar_preco(a["externo_id"], alvo)
            self.banco.upsert_anuncio(a["sku"], "mercadolivre", preco=alvo)
            ajustes += 1
            log.info("Preço %s: %.2f -> %.2f (mediana %.2f, vendas7d %s)", a["sku"], atual, alvo, mediana, vendeu)
        return f"{ajustes} preços ajustados"

    # ============================================================= sourcing
    def sourcing(self) -> str:
        nome = Config.env("RADAR_NOME", "Victor")
        cidade = Config.env("RADAR_CIDADE", "minha cidade")
        pasta = self.cfg.raiz / "dados" / "sourcing"
        pasta.mkdir(parents=True, exist_ok=True)
        criadas = 0
        for o in self.banco.oportunidades(40, status="nova"):
            if o["score"] < 45 or (o["compliance"] or {}).get("bloqueado"):
                continue
            analise = self.banco.ultima_analise(o["termo"])
            if not analise:
                continue
            plano = sourcing.plano(self.cfg, o, analise, nome, cidade)
            if not plano:
                continue
            cert = (o["compliance"] or {}).get("exige") or []
            aviso = (f"\nATENÇÃO: exige {'/'.join(cert)}. Só compre com nota fiscal e número de "
                     f"certificação/homologação do fornecedor.\n") if cert else ""
            detalhe = (f"Preço de mercado (mediana ML): R$ {plano['preco_mercado']:.2f}\n"
                       f"Você pode pagar NO MÁXIMO: R$ {plano['custo_maximo']:.2f} por unidade{aviso}\n"
                       f"Onde procurar:\n- " + "\n- ".join(plano["onde_procurar"]) +
                       f"\n\n--- Mensagem para consignação ---\n{plano['mensagem_consignacao']}"
                       f"\n--- Mensagem para atacado ---\n{plano['mensagem_atacado']}")
            (pasta / f"{texto.sem_acentos(o['termo']).replace(' ', '_')[:60]}.txt").write_text(detalhe, encoding="utf-8")
            if self.banco.add_tarefa("sourcing", o["termo"],
                                     f"Achar fornecedor: {o['termo']} (score {o['score']:.0f}, teto R$ {plano['custo_maximo']:.2f})",
                                     detalhe):
                criadas += 1
            if criadas >= 5:
                break
        return f"{criadas} novas tarefas de sourcing"

    # ============================================================ relatório
    def relatorio(self) -> str:
        arq = relatorio.gerar_html(self.cfg, self.banco, self.cfg.caminho("relatorios"))
        self.notif.enviar(relatorio.texto_curto(self.cfg, self.banco))
        return f"relatório em {arq}"

    # ============================================================== ciclo
    def rotinas(self) -> dict[str, Callable[[], str]]:
        return {
            "pesquisa": self.pesquisar,
            "catalogo": self.preparar_anuncios,
            "publicacao": self.publicar,
            "pedidos": self.pedidos,
            "perguntas": self.perguntas,
            "precos": self.precos,
            "sourcing": self.sourcing,
            "relatorio": self.relatorio,
        }

    def executar(self, nome: str) -> str:
        inicio = time.monotonic()
        try:
            resultado = self.rotinas()[nome]()
            msg = f"OK em {time.monotonic() - inicio:.0f}s: {resultado}"
            falhas = 0
        except Exception as e:  # noqa: BLE001 - o agente não pode morrer
            log.error("Rotina %s falhou: %s\n%s", nome, e, traceback.format_exc())
            msg = f"ERRO: {e}"
            falhas = int(self.banco.kv_get(f"falhas_{nome}", 0)) + 1
            if falhas == 3:
                self.notif.enviar(f"Rotina '{nome}' falhou 3 vezes seguidas: {e}", urgente=True)
        self.banco.kv_set(f"falhas_{nome}", falhas)
        self.banco.marcar_execucao(nome, msg)
        log.info("[%s] %s", nome, msg)
        return msg

    def ciclo_completo(self) -> dict[str, str]:
        return {nome: self.executar(nome) for nome in self.rotinas()}

    def rodar_sempre(self, parar: Callable[[], bool] = lambda: False, passo_s: int = 30) -> None:
        agenda = self.cfg.get("agenda")
        self.notif.enviar(f"🤖 Radar Vendas iniciado (autonomia: {self.autonomia}).")
        while not parar():
            agora = datetime.now(timezone.utc)
            for nome in self.rotinas():
                ultima = self.banco.ultima_execucao(nome)
                if ultima is None or agora - ultima >= timedelta(minutes=int(agenda[nome])):
                    self.executar(nome)
                    if parar():
                        return
            time.sleep(passo_s)
