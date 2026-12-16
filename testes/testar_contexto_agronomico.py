# -*- coding: utf-8 -*-
"""
Testes das regras do contexto agronomico (grupos de operacao, janela, linha
do tempo e resumos). Nenhum toca no banco.

Uso: propy -u testes\\testar_contexto_agronomico.py
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src", "processamento"))
import contexto_agronomico as ca  # noqa: E402

falhas = []


def confere(nome, condicao):
    print("  %-4s %s" % ("ok" if condicao else "FALHA", nome))
    if not condicao:
        falhas.append(nome)


d = datetime.date

print("grupos de operacao (nomes como vem do PIMS)")
esperado = {
    "GRADAGEM PESADA 1": "Preparo do solo",
    "ARAÇÃO CONVENCIONAL": "Preparo do solo",
    "ROLO FACA": "Preparo do solo",
    "SUBSOLAGEM CONVENCIONAL": "Preparo do solo",
    "GRADAGEM NIVELA C/ INSUM": "Preparo do solo",
    "T - APL CALCÁRIO 3,5T": "Correcao do solo",
    "T - APL FOSFATO PÓ": "Correcao do solo",
    "APLIC. COMPOSTAGEM - HA": "Correcao do solo",
    "APL VINHAÇA 1ª LAMINA": "Correcao do solo",
    "DESSECAÇÃO": "Controle de daninhas",
    "2ª DESSECAÇÃO": "Controle de daninhas",
    "PPI PRÉ PLANTIO INCORPOR": "Controle de daninhas",
    "1ª APL HERBICIDA": "Controle de daninhas",
    "PLANTIO": "Plantio",
    "T - PLANTIO REFORMA": "Plantio",
    "PLANTIO DE FORNECEDORES": "Plantio",
    "COBRIÇÃO C/ INSUMOS": "Plantio",
    "T - SULCAÇÃO C/ INSUMO": "Plantio",
    "DISTRIBUIÇÃO MUDAS MECANI": "Plantio",
    "PLANTIO MILHETO": "Rotacao",
    "ADUBAÇÃO VERDE": "Rotacao",
    "T - CONSTRUÇÃO TERRAÇO": "Conservacao",
    "T - CONSTR CONJUNTA VIRG": "Conservacao",
    "T -LOMBADA INTERNA 8 (UN)": "Conservacao",
    "QUEBRA LOMBO HERB + ADUBO": "Tratos",
    "T - 2ª APL AE INS BROC 15": "Tratos",
    "APL NEMATICIDA MECANIZADA": "Tratos",
    "CORTE CANA MECANIZAD CRUA": ca.COLHEITA,
    "CORTE CANA MUDA MECANIZAD": ca.COLHEITA,
    "T-TRANSP MUDA 25 a 30- KM": "Ignorar",
    "APL HERB PRÉ COLHEITA": "Ignorar",
    "T - APL MATURADOR 10": "Ignorar",
    "MONTAGEM REDES": "Ignorar",
    "T - INIBIDOR FLORESCIM 10": "Ignorar",
    "2ª LEVAN FALHAS VANT PROP": "Ignorar",
    "T - 1ª GRAD INTERMEDIÁRIA": "Preparo do solo",
    "GRAD. INTERMEDIARIA FORN": "Preparo do solo",
    "SISTEMATIZAÇÃO PES FORN": "Preparo do solo",
    "T - CONTR EROSÃO - LEVE": "Conservacao",
    "T -CONSTR CARRE INV 8 C/V": "Conservacao",
    "ADB INCORP E SUPF": "Tratos",
    "T - 1O APL INSET CIGA MEC": "Tratos",
    "T -1A APL AE TETRASTICHUS": "Tratos",
    "CORTE SOQ DESENL - NEMAT": "Tratos",
    "IRRIG. AGUA RESID 1A LAM": "Correcao do solo",
    "ROTAÇÃO DE CULTURA S/INSU": "Rotacao",
    "RECALCAMENTO": ca.OUTRA,
}
for nome, grupo in esperado.items():
    obtido = ca.grupo_da_operacao(nome)
    confere("%s -> %s (veio %s)" % (nome, grupo, obtido), obtido == grupo)

print("fases")
confere("-8 dias e antes", ca.fase(-8) == ca.FASE_ANTES)
confere("-7 dias e plantio", ca.fase(-7) == ca.FASE_PLANTIO)
confere("+7 dias e plantio", ca.fase(7) == ca.FASE_PLANTIO)
confere("+8 dias e depois", ca.fase(8) == ca.FASE_DEPOIS)

print("janela")
plantio = d(2026, 4, 22)
ini, fi, fim, ff = ca.janela(plantio, [d(2024, 10, 30), d(2025, 9, 19)], d(2026, 10, 26))
confere("comeca no dia seguinte a ultima colheita", (ini, fi) == (d(2025, 9, 20), "COLHEITA"))
confere("termina no voo", (fim, ff) == (d(2026, 10, 26), "VOO"))
ini, fi, fim, ff = ca.janela(plantio, [d(2024, 1, 1)], None)
confere("colheita antiga demais nao vale", fi == "PADRAO"
        and ini == plantio - datetime.timedelta(days=ca.DIAS_ANTES_PADRAO))
confere("sem voo, termina depois do plantio", fim == plantio + datetime.timedelta(
    days=ca.DIAS_DEPOIS_SEM_VOO) and ff == "PADRAO")
ini, fi, fim, ff = ca.janela(plantio, [], d(2026, 1, 1))
confere("voo antes do plantio e de outro ciclo", ff == "PADRAO")
ini, fi, _, _ = ca.janela(plantio, [plantio], None)
confere("colheita no dia do plantio nao conta", fi == "PADRAO")

print("linha do tempo")
execucoes = [
    (d(2026, 2, 27), 1, "ROLO FACA", 10.0),
    (d(2026, 4, 22), 474, "PLANTIO", 6.0),
    (d(2026, 4, 22), 474, "PLANTIO", 4.16),          # dois boletins no dia
    (d(2026, 3, 1), 99, "T-TRANSP MUDA 25 a 30- KM", 1.0),
    (d(2025, 1, 1), 2, "GRADAGEM PESADA 1", 10.0),   # fora da janela
]
insumos = [
    (d(2026, 4, 22), 474, "PLANTIO", "INSETICIDA FIPRONIL 800G/KG", 0.5, "KG"),
    (d(2026, 4, 22), 474, "PLANTIO", "INSETICIDA FIPRONIL 800G/KG", 0.5, "KG"),
    (d(2026, 5, 5), 240, "1ª APL HERBICIDA", "HERBICIDA CLOMAZONA 360G/L", 3.342, "L"),
]
evs = ca.montar_eventos(plantio, d(2025, 9, 20), d(2026, 10, 26), execucoes, insumos)
confere("3 eventos (fora da janela e logistica ficam de fora)", len(evs) == 3)
pl = [e for e in evs if e["CD_OPERACAO"] == 474][0]
confere("area dos boletins do mesmo dia soma", abs(pl["AREA_HA"] - 10.16) < 1e-9)
confere("insumo repetido aparece uma vez", pl["INSUMOS"] == "INSETICIDA FIPRONIL 800G/KG 0,5 KG/ha")
herb = [e for e in evs if e["CD_OPERACAO"] == 240][0]
confere("insumo sem execucao vira evento", herb["AREA_HA"] is None and herb["DIAS_DO_PLANTIO"] == 13)
confere("ordenado por data", [e["DATA"] for e in evs] == sorted(e["DATA"] for e in evs))

print("sem a colheita anterior")
antigos = ca.montar_eventos(plantio, d(2025, 4, 22), d(2026, 10, 26), [
    (d(2025, 5, 26), 7, "T - 2ª APL AÉREA COTÉSIA", 10.0),
    (d(2025, 6, 1), 8, "T - PLANTIO", 10.0),
    (d(2026, 3, 26), 9, "DESSECAÇÃO", 10.0),
    (d(2026, 6, 1), 10, "QUEBRA LOMBO C/ INSUMOS", 10.0)], [])
limpos = ca.sem_ciclo_anterior(antigos)
confere("trato e plantio antes do plantio saem", [e["CD_OPERACAO"] for e in limpos] == [9, 10])

print("resumos")
prep = ca.resumo_preparo(plantio, evs)
confere("fim do preparo e a ultima operacao de solo antes do plantio",
        prep["PREP_DT_FIM"] == d(2026, 2, 27) and prep["PREP_DIAS_ATE_PLANTIO"] == 54)
tratos = ca.resumo_tratos(evs)
confere("produtos do sulco", tratos["SULCO_PRODUTOS"] == "INSETICIDA FIPRONIL 800G/KG 0,5 KG/ha")
confere("herbicida 13 dias apos o plantio", tratos["HERB_DIAS_APOS_PLANTIO"] == 13)

boletins = [{"AREA": 6.0, "FRENTE": "Frente 1", "SISTEMA": "Mecanizado",
             "VARIEDADE": "RB985517", "ESPACAMENTO": "3", "DATA": plantio},
            {"AREA": 4.0, "FRENTE": "Frente 1", "SISTEMA": "Mecanizado",
             "VARIEDADE": "RB985517", "ESPACAMENTO": "3", "DATA": d(2026, 4, 23)}]
origens = [{"ORIGEM": "120414-1-5", "KG": 90000.0, "ESTAGIO": "3º Corte", "TCH": 70.0},
           {"ORIGEM": "120414-1-6", "KG": 30000.0, "ESTAGIO": "Planta 18M", "TCH": 110.0}]
qm = [{"ADER_COMPRIMENTO": 1.0, "ADER_UMA_GEMA": 0.0, "GEMAS": 200.0, "GEMAS_DANIF": 10.0}]
qp = [{"GEMAS": 40.0, "T_HA": 12.0}, {"GEMAS": 30.0, "T_HA": 14586.0},
      {"GEMAS": 35.0, "T_HA": 10.0}]
r = ca.resumo_plantio(boletins, origens, qm, qp)
confere("muda 12 t/ha (120 t em 10 ha)", abs(r["MUDA_T_HA"] - 12.0) < 1e-9)
confere("estagio predominante pelo peso", r["MUDA_ESTAGIO"] == "3º Corte")
confere("estagios em %", r["MUDA_ESTAGIOS"] == "3º Corte 75%; Planta 18M 25%")
confere("TCH ponderado pelo peso", abs(r["MUDA_TCH_ORIGEM"] - 80.0) < 1e-9)
confere("gemas danificadas 5%", abs(r["MUDA_GEMAS_DANIF_PCT"] - 5.0) < 1e-9)
confere("t/ha absurda descartada", r["PLANT_T_HA_MEDIDA"] == 11.0)
confere("plantio termina no ultimo boletim", r["DT_PLANTIO_FIM"] == d(2026, 4, 23))
vazio = ca.resumo_plantio([], [], [], [])
confere("sem boletim nao quebra", vazio["N_BOLETINS"] == 0 and vazio["MUDA_T_HA"] is None)

print()
if falhas:
    print("%d FALHA(S)" % len(falhas))
    sys.exit(1)
print("tudo certo")
