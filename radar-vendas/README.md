# Radar Vendas

Um agente que pesquisa o mercado no Brasil e lá fora, decide o que vale vender, monta os anúncios, publica, responde os compradores, reprecifica e acompanha o lucro no Mercado Livre e na Shopee.

Tudo roda com **um comando**: `python -m radar auto`.

> Antes de qualquer coisa, leia **[ESTRATEGIA.md](ESTRATEGIA.md)**. O software executa uma estratégia; sem ela é só código.

## O que ele faz sozinho

| Rotina | Frequência padrão | O que faz |
|---|---|---|
| `pesquisa` | 6 h | Junta tendências de várias fontes:<br>• Google Trends de BR, US, GB, MX e PT<br>• Reddit (subs de produtos)<br>• os mais buscados do ML<br>• seus nichos semente<br>Traduz termos estrangeiros, analisa cada termo no ML (preço p25/mediana/p75, vendas, concorrência, Full, lojas oficiais) e dá um **score de 0 a 100** |
| `catalogo` | 6 h | Casa as oportunidades com o seu `catalogo.csv`, **gera kits** automaticamente, escreve título e descrição (com IA ou modelo fixo) e calcula o preço sugerido e o **preço piso** |
| `publicacao` | 6 h | Publica no ML e na Shopee: completa atributos obrigatórios, sobe fotos e define a garantia de 90 dias (CDC). Respeita o limite diário |
| `perguntas` | 5 min | Responde compradores **só com dados do catálogo**. Desconto, contato, reclamação ou dúvida técnica sem dado vão para você no Telegram |
| `pedidos` | 10 min | Sincroniza vendas, calcula o **lucro real** (tarifa, frete, custo e imposto) e avisa o que separar e postar |
| `precos` | 12 h | Reprecifica pela mediana do mercado, por visitas e por vendas. Nunca desce abaixo do piso nem muda mais de 10% ao dia |
| `sourcing` | 24 h | Para oportunidades que ainda não têm produto, calcula o **custo máximo** que você pode pagar e gera mensagens prontas para fornecedor (consignação/atacado) |
| `relatorio` | 24 h | Relatório HTML (abre no celular) + resumo no Telegram com o progresso da meta semanal |

## O que continua sendo seu (cerca de 1–2 h/dia)

- Separar, embalar e postar. O agente avisa cada venda na hora.
- Fechar fornecedor. O agente entrega o teto de preço e a mensagem pronta.
- Cadastrar o produto no `catalogo.csv`, com fotos e números de certificação.
- Responder o que ele escalar para você.

## Instalação (Windows)

1. Instale o Python 3.12 de python.org e marque **"Add Python to PATH"**.
2. Copie a pasta `radar-vendas` para o seu computador.
3. Abra o terminal na pasta e rode:

```bash
py -3 -m venv .venv
```

```bash
.venv\Scripts\pip install -r requirements.txt
```

```bash
.venv\Scripts\python -m radar iniciar
```

```bash
.venv\Scripts\python -m radar demo
```

O comando `demo` roda o ciclo inteiro offline, com dados **simulados**, e gera `dados/demo_relatorios/relatorio.html`. Os valores da demo são fictícios.

Em Linux ou Mac, troque `.venv\Scripts\` por `.venv/bin/` e use `python3`.

## Configuração passo a passo

1. **Mercado Livre**
   - Crie um app em https://developers.mercadolivre.com.br/devcenter.
   - Use como Redirect URI o mesmo valor de `mercadolivre.redirect_uri` no `config.yaml`.
   - Coloque `ML_CLIENT_ID` e `ML_CLIENT_SECRET` no `.env`.
   - Rode `python -m radar conectar-ml` e siga as instruções. O token é renovado sozinho depois disso.
2. **Telegram** (grátis)
   - Crie um bot com @BotFather.
   - Pegue o seu chat id com @userinfobot.
   - Preencha `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` no `.env`.
3. **Claude** (opcional)
   - Coloque `ANTHROPIC_API_KEY` no `.env`.
   - Melhora títulos, descrições, FAQ, tradução de tendências e atendimento.
   - Sem chave, tudo funciona com modelos fixos.
   - É a única parte com custo por uso. Para reduzir, mude `ia.modelo` para `claude-haiku-5-5`.
4. **Shopee**
   - A API exige app aprovado no Shopee Open Platform.
   - Até ser aprovado, o agente gera `dados/rascunhos/shopee.csv` para o upload em massa da Central do Vendedor.
5. **Catálogo**
   - Edite o `catalogo.csv` (formato explicado abaixo).
6. **Tarifas**
   - Confira os valores marcados `CONFERIR` no `config.yaml` contra as páginas oficiais.
   - O ML mudou tarifas em março de 2026; a Shopee, em março e outubro de 2026.
   - No ML, quando a API responde, o agente usa a tarifa real (`listing_prices`).
7. **Rodar**
   - Comece com `autonomia: sugerir` na primeira semana.
   - Rode `python -m radar auto`.
   - Quando os rascunhos estiverem bons, mude para `autonomia: operar`.

## Rodar 24 horas

- **No PC:** `deploy\iniciar_windows.bat`. Para iniciar com o Windows, coloque um atalho em `shell:startup`. O PC precisa ficar ligado.
- **Em servidor Linux ou VM gratuita:** use `deploy/radar.service` (systemd).
- **Com Docker:**

```bash
docker compose -f deploy/docker-compose.yml up -d
```

O agente aguenta reinício: o estado fica em `dados/radar.db` e cada rotina retoma do ponto em que parou.

## Comandos

```bash
python -m radar auto                 # comando único: tudo, em ciclo, 24 h
python -m radar ciclo                # todas as rotinas uma vez
python -m radar rotina pesquisa      # uma rotina
python -m radar oportunidades -n 20  # ranking
python -m radar status               # conexões, saúde e tarefas pendentes (com número)
python -m radar concluir 12 13       # fecha tarefas (envio de pedido fecha sozinho na entrega)
python -m radar calcular 89.90 --custo 32 --canal mercadolivre
```

## catalogo.csv

Uma linha por produto. Os campos com `;` usam o formato `chave=valor; chave=valor`.

| Coluna | Exemplo | Observação |
|---|---|---|
| `sku` | ORG-CAB-01 | único |
| `ativo` | 1 | 0 desativa |
| `nome`, `marca`, `modelo`, `destaque` | Organizador de Cabos Espiral, Genérica, Espiral 2m, 2 metros | formam o título. A marca "Genérica" não entra no título |
| `resumo`, `uso` | | entram na descrição |
| `custo`, `embalagem` | 6.50, 1.50 | R$ por unidade |
| `estoque` | 30 | |
| `modelo_negocio` | proprio / consignado / sob_encomenda | `sob_encomenda` publica o prazo de postagem e avisa de quem comprar |
| `fornecedor`, `prazo_dias` | | |
| `peso_g`, `altura_cm`, `largura_cm`, `comprimento_cm` | | da embalagem |
| `gtin` | código de barras | se houver |
| `fotos` | fotos/a.jpg\|fotos/b.jpg | arquivos locais ou URLs, separados por \| |
| `especificacoes` | Tensão=127 V; Cor=Preto | **só fatos verificados**: a IA não inventa nada além disso |
| `conteudo_embalagem` | 1 espiral de 2 m | |
| `certificacoes` | inmetro=XXXX; anatel=YYYY | obrigatório para itens que exigem; sem isso o anúncio fica `pendente` |
| `atributos_ml` | BRAND=Genérica; MODEL=X | atributos obrigatórios da categoria (o agente avisa quais faltam) |
| `termo_mercado` | organizador de cabos | como o comprador busca |
| `grupo` | organizacao_cabos | itens do mesmo grupo viram kits |

## Limitações (sem rodeio)

- **Este código não foi testado contra as APIs reais.** No ambiente onde foi escrito, o acesso de rede ao ML, ao Google e ao Reddit estava bloqueado.
  - O que foi testado: toda a lógica, com 40 testes automatizados e a demo ponta a ponta com respostas simuladas no formato da documentação oficial.
  - Rode a primeira semana em `sugerir` e observe o `dados/radar.log`. Se algum endpoint tiver mudado, o erro aparece lá e no Telegram, e o resto continua rodando.
- **Busca do ML:** o endpoint `/sites/MLB/search` pode exigir token. Por isso conecte a conta (`conectar-ml`) antes da primeira pesquisa.
- **Atributos:** o ML exige atributos diferentes por categoria. O agente lista os que faltam como tarefa, mas quem preenche é você.
- **Conformidade:** a checagem é por palavra-chave. Ela evita os erros grosseiros, mas não substitui consultar a portaria do INMETRO, a regra da ANATEL ou a da ANVISA para cada item.
- **Shopee:** perguntas de comprador não têm API aberta; responda pelo app.

## Testes

```bash
pip install pytest
```

```bash
python -m pytest -q
```

## Estrutura

```
radar/
  agente/      orquestrador (agente.py), notificações, relatório
  analise/     score, precificação, compliance, catálogo/kits, sourcing, texto
  fontes/      coletores de tendência (Google Trends, Reddit, ML)
  ia/          Claude: anúncios, atendimento (com fallback sem IA)
  marketplaces/ clientes oficiais Mercado Livre e Shopee
  cli.py       comandos
  demo.py      simulação offline
deploy/        Docker, systemd, Windows
```
