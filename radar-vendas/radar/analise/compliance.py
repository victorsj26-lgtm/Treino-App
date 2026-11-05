"""Barreira de conformidade regulatória (heurística por palavra-chave).

NÃO substitui consulta à norma/portaria. Serve para impedir que o agente
publique automaticamente produtos que exigem certificação/homologação sem que
você tenha informado o número no catálogo. Marketplaces derrubam anúncios e
podem suspender a conta por isso.

- ANATEL: produtos com radiofrequência (Bluetooth, Wi-Fi, RF, rádio) e
  carregadores de celular exigem homologação; o ML pede o código no anúncio.
- INMETRO: certificação compulsória para vários itens (plugues/tomadas,
  disjuntores, interruptores, fios e cabos, lâmpadas LED, brinquedos,
  extensões/adaptadores, entre outros). Conferir a portaria vigente do item.
- ANVISA: cosméticos, saneantes, alimentos, suplementos, produtos para saúde.
- Proibidos/alto risco: cigarro eletrônico (proibido pela ANVISA), armas,
  medicamentos, réplicas/falsificados.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .texto import sem_acentos

REGRAS: list[tuple[str, str, str]] = [
    # (órgão, nível, regex)
    ("ANATEL", "certificacao",
     r"bluetooth|wi-?fi|wireless|sem fio|smartwatch|relogio inteligente|fone|headset|earbud|"
     r"roteador|repetidor|transmissor|radio|walkie|drone|controle remoto|camera ip|camera wifi|"
     r"tomada inteligente|lampada inteligente|smart plug|smart bulb|carregador|power ?bank|"
     r"rastreador|tracker|gps|modem|antena|baba eletronica"),
    ("INMETRO", "certificacao",
     r"tomada|plugue|plug|adaptador de tomada|benjamim|extensao|filtro de linha|disjuntor|"
     r"interruptor|cabo flexivel|fio eletrico|cabo eletrico|lampada|reator|brinquedo|pelucia|"
     r"chupeta|mamadeira|capacete|panela de pressao|cadeirinha|carrinho de bebe|dps|"
     r"fusivel|reles?|chuveiro|ferro de passar|aquecedor"),
    ("ANVISA", "certificacao",
     r"cosmetico\w*|creme|serum|shampoo|maquiagem|protetor solar|suplemento|whey|creatina|vitamina|"
     r"cha|alimento|saneante|desinfetante|alcool 70|termometro clinico|oximetro|"
     r"aparelho de pressao|tens|clareador dental|lente de contato"),
    ("PROIBIDO", "bloqueio",
     r"cigarro eletronico|vape|pod descartavel|narguile eletronico|arma|municao|simulacro|"
     r"airsoft|faca tatica|soco ingles|medicamento|remedio|anabolizante|replica|falsificad\w*|"
     r"primeira linha|inspired|similar a marca|bloqueador de sinal|jammer|chip de celular|"
     r"cerol|linha chilena|fogos de artificio"),
]

COMPILADAS = [(orgao, nivel, re.compile(r"\b(?:" + rx + r")\b", re.IGNORECASE)) for orgao, nivel, rx in REGRAS]


@dataclass
class Avaliacao:
    bloqueado: bool = False
    exige: list[str] = field(default_factory=list)   # órgãos que exigem certificação
    motivos: list[str] = field(default_factory=list)

    @property
    def livre(self) -> bool:
        return not self.bloqueado and not self.exige

    def dict(self) -> dict:
        return {"bloqueado": self.bloqueado, "exige": self.exige, "motivos": self.motivos}


def avaliar(texto: str) -> Avaliacao:
    t = " " + sem_acentos(texto.lower()) + " "
    av = Avaliacao()
    for orgao, nivel, rx in COMPILADAS:
        m = rx.search(t)
        if not m:
            continue
        if nivel == "bloqueio":
            av.bloqueado = True
            av.motivos.append(f"Termo de risco/proibido: '{m.group(0).strip()}'")
        else:
            av.exige.append(orgao)
            av.motivos.append(f"{orgao}: '{m.group(0).strip()}' normalmente exige certificação/registro")
    return av


def liberado_para_publicar(texto: str, certificacoes_informadas: dict[str, str]) -> tuple[bool, list[str]]:
    """Só libera se não for proibido e se cada órgão exigido tiver número informado no catálogo."""
    av = avaliar(texto)
    if av.bloqueado:
        return False, av.motivos
    faltando = [o for o in av.exige if not (certificacoes_informadas or {}).get(o.lower())]
    if faltando:
        return False, [f"Falta número de certificação/registro {o} no catálogo" for o in faltando]
    return True, []
