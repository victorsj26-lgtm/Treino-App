# Estratégia: R$ 1.000/semana de lucro em marketplace, sem dropshipping

## 1. Correções antes de começar

Seu pedido tem três premissas que não fecham. É melhor acertar isso agora do que descobrir com a conta suspensa.

**"Sem investimento" não existe; "sem capital parado" existe.** Você vai ter pelo menos estes custos:
- DAS do MEI (cerca de R$ 81/mês em 2026; confira o valor do ano);
- embalagem e etiqueta;
- o tempo entre pagar o fornecedor e receber do marketplace. O Mercado Livre só libera o dinheiro depois que o comprador recebe. Por isso o modelo abaixo usa **consignação**, em que você só paga o fornecedor depois de vender, e **desapego** para gerar o primeiro caixa.

**Nenhum software vende sozinho 100% do tempo.** Alguém precisa separar, embalar e postar o produto físico. Também é preciso negociar com fornecedor, tirar foto e informar números de certificação. O agente cuida da parte repetitiva e analítica:
- pesquisa de mercado e tendências;
- score de oportunidades;
- anúncio, preço e repricing;
- respostas a perguntas e acompanhamento de vendas;
- relatório e cálculo de teto de custo para o fornecedor.

A sua parte é cerca de 1 a 2 horas por dia: tarefas que chegam no Telegram e postagem.

**R$ 1.000/semana é meta, não promessa.** Ninguém consegue garantir isso, nem eu, nem curso, nem software. O que dá para fazer é medir toda semana se você está no ritmo e cortar rápido o que não vende. O agente calcula isso para você.

### A conta da meta

| Lucro médio por venda | Vendas/semana necessárias | Vendas/dia |
|---|---|---|
| R$ 10 | ~102 | ~14,6 |
| R$ 15 | ~68 | ~9,7 |
| R$ 25 | ~41 | ~5,8 |
| R$ 40 | ~26 | ~3,6 |

A tabela já inclui o DAS rateado. Para conferir com seus números, rode `python -m radar calcular PRECO --custo CUSTO`.

Conclusão: **produto de R$ 15–30 com lucro de R$ 5 não chega na meta** sem um volume que uma pessoa sozinha não consegue embalar. O foco tem que ser:
- **ticket de R$ 60–200**;
- **kits**;
- **nicho técnico**, em que você sabe mais que o concorrente.

**Atenção ao MEI:** R$ 1.000/semana de lucro com margem de 25% equivale a cerca de R$ 200 mil/ano de faturamento. Isso passa do limite do MEI (R$ 81 mil/ano; confira o valor vigente). Se o negócio der certo, a migração para ME no Simples Nacional entra no planejamento por volta do mês 4–6. Combine com um contador. O agente avisa quando o faturamento anualizado passar de 80% do limite.

## 2. O modelo de negócio: "estoque dos outros + inteligência sua"

### 2.1 Abastecimento sem capital parado

| Modelo | Como funciona | Capital | Risco |
|---|---|---|---|
| **Consignação** (principal) | Um fabricante, confecção, artesão ou pequena indústria local deixa 10–30 peças com você. Você paga só o que vender, com acerto semanal. | Zero | Baixo |
| **Sob encomenda local** | Você anuncia com prazo de postagem de 2–3 dias e compra no distribuidor da sua cidade depois da venda. Não é dropshipping: o produto passa pela sua mão, você confere, embala e posta. | 1 giro (ou prazo do fornecedor) | Médio: falta de estoque no fornecedor gera cancelamento |
| **Desapego inicial** | Venda o que está parado em casa ou no trabalho: ferramentas, eletrônicos, sobras de obra. | Zero | Zero. Serve para criar **reputação**, que é o maior filtro do marketplace nas primeiras semanas. |

Para cada oportunidade, o agente calcula **quanto você pode pagar no máximo** ao fornecedor, a partir do preço real de mercado e das tarifas. Ele também gera a mensagem de proposta de consignação e de atacado, prontas para enviar.

### 2.2 Onde está a vantagem (o que tem de inovador aqui)

1. **Radar de lacuna internacional.** O agente cruza o que está subindo nos EUA, Reino Unido, México e Portugal (Google Trends e Reddit) com a oferta no Mercado Livre. Quando um produto é tendência lá fora e tem pouca concorrência aqui, ele recebe bônus de score. A ideia é chegar antes da onda, não depois.
2. **Gerador de kits.** Produtos do mesmo grupo no catálogo viram kits automaticamente, com ticket maior, anúncio único e menos guerra de preço. Exemplo: espiral + canaleta + velcro. O preço do kit nunca fica abaixo de 92% da soma dos itens.
3. **Barreira de conformidade.** Produto que exige ANATEL, INMETRO ou ANVISA não é publicado sem o número no catálogo, e itens proibidos são bloqueados. Isso protege a conta, que é o seu maior ativo.
4. **Seu nicho técnico.** Você é eletrotécnico. Material elétrico, ferramentas de eletricista, organização de cabos, iluminação com sensor e automação simples são categorias em que:
   - o comprador tem dúvida técnica, e você responde melhor que um revendedor genérico;
   - você já conhece distribuidores da região;
   - você sabe o que exige certificação. Disjuntor, tomada, plugue, cabo, lâmpada e DPS têm certificação compulsória do INMETRO. Itens com Wi-Fi ou Bluetooth precisam de homologação da ANATEL. Só compre com nota fiscal e número do certificado do fornecedor.

   Cuidado: não venda quadro montado nem "kit de instalação" que sugira serviço. Montagem de quadro é conjunto de manobra (ABNT NBR IEC 61439) e instalação é serviço sob ABNT NBR 5410 com responsabilidade técnica. Venda o componente certificado com informação técnica correta, não a instalação.
5. **Preço que se defende sozinho.** Todo anúncio tem um preço piso que respeita margem mínima e lucro mínimo, e o repricing nunca passa dele. A variação máxima é de 10% ao dia.

## 3. Plano de 12 semanas

**Semana 0 – estrutura (custo: DAS)**
- Abra o MEI no gov.br (é gratuito). Escolha a atividade de comércio varejista que corresponde ao que você vai vender.
- Crie a conta de vendedor no Mercado Livre com o CNPJ. Emitir NF-e evita bloqueio e passa confiança.
- Crie o app em developers.mercadolivre.com.br e o bot no Telegram (@BotFather).
- Anuncie de 5 a 10 itens de desapego manualmente para ganhar as primeiras qualificações.

**Semanas 1–2 – o agente em `autonomia: sugerir`**
- Rode `python -m radar auto` e leia o relatório todo dia.
- Feche 2–3 fornecedores, de preferência em consignação. Use as mensagens geradas em `dados/sourcing/`.
- Cadastre de 10 a 20 SKUs no `catalogo.csv`, com fotos de celular em fundo branco e luz natural.

**Semanas 3–6 – `autonomia: operar`**
- O agente publica, responde e reprecifica sozinho.
- Regras de corte, aplicadas sempre:
  - anúncio com mais de 150 visitas e 0 vendas em 14 dias: revise preço, foto e título;
  - anúncio com 0 visitas em 21 dias: pause e troque o produto;
  - produto com 5 ou mais vendas na semana: peça mais lote ao fornecedor e crie um kit com ele.

**Semanas 7–12 – escala**
- Concentre o esforço nos 20% de SKUs que dão 80% do lucro.
- Ative a Shopee. A API exige aprovação; enquanto isso, use o CSV de `dados/rascunhos/shopee.csv`.
- Avalie o Mercado Envios Flex ou o Full para os campeões de venda.
- Se o faturamento anualizado passar de 80% do limite do MEI, fale com o contador.

## 4. O que pode dar errado (e como o agente mitiga)

| Risco | Mitigação |
|---|---|
| Conta suspensa por produto irregular | Barreira de conformidade + `autonomia: sugerir` no início |
| Resposta errada ao comprador gera devolução | O agente só responde com dados do catálogo; dúvida técnica, desconto ou reclamação vão para você |
| Guerra de preço | Piso de margem, kits e nicho técnico |
| Mudança de tarifa | Tarifa real via API `listing_prices` do ML; valores do config marcados como CONFERIR |
| Fornecedor sem estoque (sob encomenda) | Prazo de postagem configurado por produto + alerta imediato de venda |
| API muda ou cai | Cada rotina é isolada; depois de 3 falhas seguidas, chega alerta no Telegram |
