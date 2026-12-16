# -*- coding: utf-8 -*-
"""
Regras do contexto agronomico do talhao: o que aconteceu entre a colheita
anterior e o voo de falhas.

So funcoes puras - a leitura do PIMS e a gravacao ficam no
src/carga/carga_contexto_agronomico.py. Aqui decide-se:

- em que grupo cada operacao do PIMS cai (pelo nome: o CD_ATIV do cadastro
  mistura calcario com transporte de muda e nao serve);
- onde comeca e onde termina a janela de cada talhao;
- como os apontamentos viram a linha do tempo e o resumo.

Geotecnologia / Cartografia - Atvos
"""

import collections
import datetime
import re
import unicodedata

# ---------------------------------------------------------------------------
# PARAMETROS
# ---------------------------------------------------------------------------

# sem colheita encontrada, a janela comeca tantos dias antes do plantio; a
# reforma tipica vai de 4 a 10 meses entre a ultima colheita e o plantio
DIAS_ANTES_PADRAO = 365
# colheita mais antiga que isso e de outro ciclo (area parada, pousio longo)
DIAS_ANTES_MAXIMO = 540
# sem voo de falhas, a janela termina tantos dias depois do plantio: o voo 1
# acontece a partir de 25 DPP e quase sempre antes de 60
DIAS_DEPOIS_SEM_VOO = 60
# operacao ate tantos dias do plantio e "do plantio" (sulco, cobricao,
# herbicida de pre logo depois); antes disso e preparo, depois e trato
DIAS_FASE_PLANTIO = 7
# boletins de plantio do mesmo ciclo: o talhao grande leva dias para ser
# plantado, e o replantio de reforma pode vir semanas depois
DIAS_BOLETINS_DEPOIS = 60
# avaliacao do corte de muda na origem que vale para o plantio
DIAS_QUALIDADE_MUDA = 60
# avaliacao do plantio: amostra feita entre esses dias do plantio
DIAS_QUALIDADE_PLANTIO = (-15, 20)
# t/ha medida acima disso e erro de digitacao (ha registros de 14.586 t/ha)
LIMITE_T_HA_MEDIDA = 40.0

# grupos, na ordem em que sao testados: o primeiro que casar vale
COLHEITA = "Colheita"
GRUPOS = [
    # fora da linha do tempo: logistica e apoio nao dizem nada da lavoura, e
    # maturador e herbicida de pre-colheita sao do ciclo anterior
    # e o inibidor de florescimento, idem; LEVAN pega o nosso proprio
    # levantamento de falhas e de perimetro por VANT
    ("Ignorar", r"TRANSP|ABASTEC|LEVAN|DESLOC|VIGIA|APOIO|MOTORISTA|"
                r"CARREG|PRE COLHEITA|MATURADOR|INIBIDOR|MAPEAMENTO|"
                r"MARCACAO|PATIO|MONTAGEM REDES"),
    # corte de muda no proprio talhao tambem encerra o ciclo anterior dele
    (COLHEITA, r"CORTE CANA|COLHEITA|COLHEDORA"),
    ("Rotacao", r"ADUB\w* VERDE|MILHETO|CROTALARIA|SOJA|AMENDOIM|FEIJAO|"
                r"MUCUNA|NABO|ROTACAO DE CULTURA"),
    # 'QUEBRA LOMBO HERB + ADUBO' e trato, mesmo levando herbicida
    ("Tratos", r"QUEBRA LOMBO"),
    # antes do plantio: 'PPI PRE PLANTIO INCORPOR' e herbicida, nao plantio
    ("Controle de daninhas", r"DESSECA|HERB|PPI|CATACAO QU|CAPINA|"
                             r"ARACAO QUIMICA|PINGENT|PRE EMERG"),
    ("Plantio", r"SULCACAO|DISTRIB\w* MUDA|COBRICAO|ADENSADOR|PLANTIO"),
    ("Correcao do solo", r"CALCARIO|GESSO|FOSFATO|COMPOSTAGEM|TORTA|VINHACA|"
                         r"CORRECAO|CALAGEM|FOSFATAGEM|MATERIA ORGANICA|"
                         r"AGUA RESID"),
    # corte de soqueira (com nematicida ou conjugado) e trato de soca
    ("Tratos", r"CORTE (DE )?SOQ"),
    ("Preparo do solo", r"GRADAGEM|GRADE|\bGRAD\b|ARACAO|SUBSOLA|ESCARIF|"
                        r"ROLO|ELIMINACAO|DESTRUICAO SOQ|NIVELA|ENLEIRA|"
                        r"DESENLEIR|ROCAGEM|LIMPEZA|REMOCAO|DESTOCA|"
                        r"CATACAO|SULCADOR|ENXADA ROTATIVA|PREPARO|"
                        r"SISTEMATIZ|ESCAV"),
    ("Conservacao", r"TERRACO|CARREADOR|CARRE\b|LOMBADA|VIRGULA|CURVA|"
                    r"CACIMBA|BACIA|MURUNDU|POSTE|BASE LARGA|VIRG|EROSAO|"
                    r"CAMALEAO|DESMANCHE"),
    ("Tratos", r"QUEBRA LOMBO|INSET|INS BROC|BROCA|TRICHOGRAM|COTESIA|"
               r"TETRASTICHUS|NEMATIC|FUNGIC|ADUB|\bADB\b|FOLIAR|CULTIVO|"
               r"MOSC|BIOLOG|CIGA|SPHENOPHO|MIGDOLUS|IRRIG|FORMIG|TRIPLICE"),
]
OUTRA = "Outra"
_REGEX = [(g, re.compile(p)) for g, p in GRUPOS]

FASE_ANTES, FASE_PLANTIO, FASE_DEPOIS = "Antes do plantio", "Plantio", \
    "Depois do plantio"

# ---------------------------------------------------------------------------


def normalizar(texto):
    """Maiuscula, sem acento, sem 1a/2a/o ordinal e sem espaco repetido."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.upper().replace("º", "").replace("ª", "")
    return re.sub(r"\s+", " ", s).strip()


def grupo_da_operacao(nome):
    alvo = normalizar(nome)
    for grupo, regex in _REGEX:
        if regex.search(alvo):
            return grupo
    return OUTRA


def fase(dias_do_plantio):
    if dias_do_plantio < -DIAS_FASE_PLANTIO:
        return FASE_ANTES
    if dias_do_plantio <= DIAS_FASE_PLANTIO:
        return FASE_PLANTIO
    return FASE_DEPOIS


def janela(plantio, datas_colheita, voo):
    """(inicio, fonte_inicio, fim, fonte_fim) da linha do tempo.

    Comeca no dia seguinte a ultima colheita antes do plantio, se houver uma
    nos DIAS_ANTES_MAXIMO; senao, DIAS_ANTES_PADRAO antes. Termina no voo de
    falhas, ou DIAS_DEPOIS_SEM_VOO depois do plantio."""
    limite = plantio - datetime.timedelta(days=DIAS_ANTES_MAXIMO)
    anteriores = [d for d in datas_colheita if limite <= d < plantio]
    if anteriores:
        inicio, fonte_ini = max(anteriores) + datetime.timedelta(days=1), "COLHEITA"
    else:
        inicio = plantio - datetime.timedelta(days=DIAS_ANTES_PADRAO)
        fonte_ini = "PADRAO"
    if voo and voo >= plantio:
        fim, fonte_fim = voo, "VOO"
    else:
        fim = plantio + datetime.timedelta(days=DIAS_DEPOIS_SEM_VOO)
        fonte_fim = "PADRAO"
    return inicio, fonte_ini, fim, fonte_fim


def fmt_num(v, casas=2):
    if v is None:
        return ""
    texto = ("%%.%df" % casas) % v
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def texto_insumo(nome, dose, unidade):
    """'FIPRONIL 800G/KG 0,25 KG/ha' - sem dose, so o nome."""
    nome = re.sub(r"\s+", " ", str(nome or "").strip())
    if dose is None or dose <= 0:
        return nome
    return "%s %s %s/ha" % (nome, fmt_num(dose, 3), (unidade or "").strip())


def montar_eventos(plantio, ini, fim, execucoes, insumos):
    """Linha do tempo do talhao.

    execucoes  [(data, cd_operacao, nome, area_ha)]   (PA_OS_EXECUT)
    insumos    [(data, cd_operacao, nome_operacao, insumo, dose, unidade)]

    Uma linha por (data, operacao). O insumo vai para a operacao do mesmo
    dia; insumo sem execucao apontada vira evento proprio (ha operacao que so
    tem o lancamento do insumo). Colheita e logistica ficam de fora."""
    eventos = {}
    for data, cd, nome, area in execucoes:
        if not (ini <= data <= fim):
            continue
        grupo = grupo_da_operacao(nome)
        if grupo in ("Ignorar", COLHEITA):
            continue
        ev = eventos.setdefault((data, cd), {
            "DATA": data, "CD_OPERACAO": cd, "OPERACAO": (nome or "").strip(),
            "GRUPO": grupo, "AREA_HA": 0.0, "INSUMOS": []})
        ev["AREA_HA"] += area or 0.0
    for data, cd, nome, insumo, dose, unidade in insumos:
        if not (ini <= data <= fim):
            continue
        grupo = grupo_da_operacao(nome)
        if grupo in ("Ignorar", COLHEITA):
            continue
        ev = eventos.setdefault((data, cd), {
            "DATA": data, "CD_OPERACAO": cd, "OPERACAO": (nome or "").strip(),
            "GRUPO": grupo, "AREA_HA": None, "INSUMOS": []})
        txt = texto_insumo(insumo, dose, unidade)
        if txt and txt not in ev["INSUMOS"]:
            ev["INSUMOS"].append(txt)
    saida = []
    for ev in sorted(eventos.values(), key=lambda e: (e["DATA"], e["OPERACAO"])):
        dias = (ev["DATA"] - plantio).days
        ev["DIAS_DO_PLANTIO"] = dias
        ev["FASE"] = fase(dias)
        ev["INSUMOS"] = "; ".join(ev["INSUMOS"])
        saida.append(ev)
    return saida


def sem_ciclo_anterior(eventos):
    """Sem a colheita anterior, a janela comeca numa data fixa e pode pegar o
    fim do ciclo passado. Antes do plantio nao ha trato nem plantio da cana
    nova: o que aparecer desses grupos ali e do ciclo anterior e sai.

    O caso e comum: na reforma o talhao costuma trocar de codigo, e a
    colheita fica registrada no codigo antigo (so 28% dos talhoes plantados
    desde 10/2025 tem historico no PIMS com o mesmo codigo)."""
    return [e for e in eventos
            if not (e["FASE"] == FASE_ANTES and e["GRUPO"] in ("Tratos", "Plantio"))]


def _lista(nomes, limite=12):
    """Nomes distintos na ordem em que aparecem."""
    vistos = []
    for n in nomes:
        if n and n not in vistos:
            vistos.append(n)
    if len(vistos) > limite:
        vistos = vistos[:limite] + ["+%d" % (len(vistos) - limite)]
    return ", ".join(vistos)


def _media(valores):
    valores = [v for v in valores if v is not None]
    return sum(valores) / len(valores) if valores else None


def _mediana(valores):
    valores = sorted(v for v in valores if v is not None)
    if not valores:
        return None
    n = len(valores)
    return valores[n // 2] if n % 2 else (valores[n // 2 - 1] + valores[n // 2]) / 2


def resumo_preparo(plantio, eventos):
    antes = [e for e in eventos if e["FASE"] == FASE_ANTES]
    preparo = [e for e in antes if e["GRUPO"] == "Preparo do solo"]
    dessec = [e for e in eventos if "DESSECA" in normalizar(e["OPERACAO"])
              and e["DIAS_DO_PLANTIO"] <= DIAS_FASE_PLANTIO]
    correcao = [e for e in antes + [e for e in eventos if e["FASE"] == FASE_PLANTIO]
                if e["GRUPO"] == "Correcao do solo"]
    return {
        "PREP_DT_INICIO": preparo[0]["DATA"] if preparo else None,
        "PREP_DT_FIM": preparo[-1]["DATA"] if preparo else None,
        "PREP_DIAS_ATE_PLANTIO": (plantio - preparo[-1]["DATA"]).days if preparo else None,
        "PREP_OPERACOES": _lista(e["OPERACAO"] for e in preparo),
        "CORRECAO": "; ".join("%s%s (%s)" % (e["OPERACAO"], (": " + e["INSUMOS"]) if e["INSUMOS"] else "",
                                            e["DATA"].strftime("%d/%m/%y")) for e in correcao)[:2000],
        "ROTACAO": _lista(e["OPERACAO"] for e in antes if e["GRUPO"] == "Rotacao"),
        "N_DESSECACOES": len({e["DATA"] for e in dessec}),
        "CONSERVACAO": _lista(e["OPERACAO"] for e in antes if e["GRUPO"] == "Conservacao"),
    }


def resumo_plantio(boletins, origens, qualidade_muda, qualidade_plantio):
    """boletins  [{'AREA', 'FRENTE', 'SISTEMA', 'VARIEDADE', 'ESPACAMENTO', 'DATA'}]
    origens       [{'ORIGEM', 'KG', 'ESTAGIO', 'TCH'}]  (uma por origem e boletim)
    qualidade_muda    [{'ADER_COMPRIMENTO', 'ADER_UMA_GEMA', 'GEMAS', 'GEMAS_DANIF'}]
    qualidade_plantio [{'GEMAS', 'T_HA', 'ADER_VAO', 'ADER_SULCO', 'ADER_COBRICAO'}]"""
    area = sum(b["AREA"] or 0 for b in boletins)
    kg = sum(o["KG"] or 0 for o in origens)
    por_estagio = collections.Counter()
    por_origem = collections.OrderedDict()
    for o in origens:
        por_estagio[o["ESTAGIO"] or "sem estagio"] += o["KG"] or 0
        atual = por_origem.setdefault(o["ORIGEM"], [0.0, o["ESTAGIO"]])
        atual[0] += o["KG"] or 0
    tch = [(o["TCH"], o["KG"] or 0) for o in origens if o["TCH"]]
    peso_tch = sum(p for _, p in tch)

    def comum(campo):
        c = collections.Counter(b[campo] for b in boletins if b[campo])
        return ", ".join(v for v, _ in c.most_common(3))

    danif = [100.0 * q["GEMAS_DANIF"] / q["GEMAS"] for q in qualidade_muda
             if q.get("GEMAS") and q.get("GEMAS_DANIF") is not None]
    t_ha = [q["T_HA"] for q in qualidade_plantio
            if q.get("T_HA") is not None and 0 < q["T_HA"] <= LIMITE_T_HA_MEDIDA]
    return {
        "DT_PLANTIO_FIM": max(b["DATA"] for b in boletins) if boletins else None,
        "N_BOLETINS": len(boletins),
        "AREA_PLANTADA_HA": area or None,
        "FRENTE": comum("FRENTE"), "SISTEMA": comum("SISTEMA"),
        "VARIEDADE": comum("VARIEDADE"), "ESPACAMENTO": comum("ESPACAMENTO"),
        "MUDA_T_HA": (kg / 1000.0 / area) if kg and area else None,
        "MUDA_ESTAGIO": por_estagio.most_common(1)[0][0] if por_estagio else None,
        "MUDA_ESTAGIOS": "; ".join("%s %d%%" % (e, round(100 * p / kg))
                                   for e, p in por_estagio.most_common()) if kg else "",
        "MUDA_TCH_ORIGEM": (sum(t * p for t, p in tch) / peso_tch) if peso_tch else None,
        "MUDA_ORIGENS": "; ".join("%s (%s, %s t)" % (k, v[1] or "?", fmt_num(v[0] / 1000.0, 0))
                                  for k, v in sorted(por_origem.items(),
                                                     key=lambda kv: -kv[1][0]))[:1000],
        "MUDA_N_AVALIACOES": len(qualidade_muda),
        "MUDA_ADER_COMPRIMENTO": _media(q.get("ADER_COMPRIMENTO") for q in qualidade_muda),
        "MUDA_ADER_UMA_GEMA": _media(q.get("ADER_UMA_GEMA") for q in qualidade_muda),
        "MUDA_GEMAS_DANIF_PCT": _media(danif),
        "PLANT_N_AVALIACOES": len(qualidade_plantio),
        "PLANT_GEMAS_AMOSTRA": _media(q.get("GEMAS") for q in qualidade_plantio),
        "PLANT_T_HA_MEDIDA": _mediana(t_ha),
        "PLANT_ADER_VAO": _media(q.get("ADER_VAO") for q in qualidade_plantio),
        "PLANT_ADER_SULCO": _media(q.get("ADER_SULCO") for q in qualidade_plantio),
        "PLANT_ADER_COBRICAO": _media(q.get("ADER_COBRICAO") for q in qualidade_plantio),
    }


def resumo_tratos(eventos):
    no_plantio = [e for e in eventos if e["FASE"] == FASE_PLANTIO and e["INSUMOS"]
                  and e["GRUPO"] in ("Plantio", "Tratos")]
    produtos = []
    for e in no_plantio:
        for p in e["INSUMOS"].split("; "):
            if p not in produtos:
                produtos.append(p)
    depois = [e for e in eventos if e["FASE"] == FASE_DEPOIS]
    herb = [e for e in eventos if e["GRUPO"] == "Controle de daninhas"
            and e["DIAS_DO_PLANTIO"] >= 0]
    return {
        "SULCO_PRODUTOS": "; ".join(produtos)[:2000],
        "HERB_DIAS_APOS_PLANTIO": herb[0]["DIAS_DO_PLANTIO"] if herb else None,
        "HERB_PRODUTOS": herb[0]["INSUMOS"][:1000] if herb else "",
        "TRATOS_ATE_VOO": _lista("%s (%dd)" % (e["OPERACAO"], e["DIAS_DO_PLANTIO"])
                                 for e in depois)[:1000],
    }
