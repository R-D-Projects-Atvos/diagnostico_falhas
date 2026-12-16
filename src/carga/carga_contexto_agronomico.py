# -*- coding: utf-8 -*-
"""
Contexto agronomico de cada talhao com resultado de falha: tudo o que o PIMS
registra entre a colheita anterior e o voo de falhas.

Grava duas tabelas no SQL Server:

  EVENTOS_AGRONOMICOS   a linha do tempo - uma linha por talhao, data e
                        operacao, com a area executada e os insumos com dose
  CONTEXTO_AGRONOMICO   o resumo - uma linha por talhao: preparo, correcao,
                        plantio (frente, sistema, muda), qualidade da muda e
                        do plantio, produtos do sulco e tratos ate o voo

Origem: PIMS no BigQuery (dl-bq-prd.cdc_processed_pims), pela mesma conexao
do carga_status_report.py.

  PA_OS_EXECUT + PA_OS_HE + OPERACOES   operacoes executadas por talhao
  INSU_LOCAL + INSUMOS + GRUINSUMOS     insumo aplicado, dose real por ha
  APT_PLANT_HE / APT_PLANT_DE           boletim de plantio e origem da muda
  HISTPREPRO + ESTAGIOS                 estagio e TCH do talhao de origem; o
                                        registro 'E' (encerramento) e a data
                                        da colheita anterior do proprio talhao
  APT_CTRQLD_HE / DE                    avaliacao de qualidade: corte de
                                        muda (363, 484) na origem e plantio
                                        (474, 805) no proprio talhao

Os talhoes e a data de plantio sao os da Status_Report_VANT; a data do voo
vem da VW_RELATORIO_FALHAS. As regras (grupos de operacao, janela, fases)
estao em src/processamento/contexto_agronomico.py.

Substituicao total das duas tabelas, com as protecoes do protecao.py.

Uso:
  propy -u src\\carga\\carga_contexto_agronomico.py            (simula)
  propy -u src\\carga\\carga_contexto_agronomico.py --gravar   (grava)
  propy -u src\\carga\\carga_contexto_agronomico.py --talhao 41022100010025
        (simula e mostra a linha do tempo de um talhao)

Codigo de saida: 0 = ok | 1 = nada gravado (conferencia ou erro)

Geotecnologia / Cartografia - Atvos
"""

import collections
import datetime
import functools
import os
import sys

import arcpy

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(AQUI, "..", "processamento"))
from protecao import motivo_para_nao_gravar, regravar  # noqa: E402
import contexto_agronomico as ca  # noqa: E402

print = functools.partial(print, flush=True)
arcpy.env.overwriteOutput = True

# ---------------------------------------------------------------------------
# CONFIGURACAO
# ---------------------------------------------------------------------------

SDE = r"D:\GEO\TALHOES\SQLServer-10-gisdb(atvospublicador).sde"
TB_EVENTOS = SDE + r"\ATVOSPUBLICADOR.EVENTOS_AGRONOMICOS"
TB_CONTEXTO = SDE + r"\ATVOSPUBLICADOR.CONTEXTO_AGRONOMICO"
STATUS_REPORT = "ATVOSPUBLICADOR.Status_Report_VANT"
VIEW = "ATVOSPUBLICADOR.VW_RELATORIO_FALHAS"

# a mesma conexao do carga_status_report.py: so funciona na conta do Joao
BQ = (r"C:\Users\joao.fgromboni\OneDrive - Atvos\Documentos\ArcGIS\Projects"
      r"\gdb_atvos\BigQuery-dl-bq-prd-gold_arcgis.sde")
PIMS = "`dl-bq-prd.cdc_processed_pims.%s`"

# talhoes por consulta: a lista vai dentro do SQL, e o driver do ArcGIS
# recusa texto muito grande
LOTE = 600

# operacoes da avaliacao de qualidade (APT_CTRQLD) e indicadores usados;
# nomes em PIMSCS_OPERXINDIC
OPS_QLD_MUDA = (363, 484)        # corte de cana muda (proprio e terceiro)
OPS_QLD_PLANTIO = (474, 805)     # plantio (proprio e terceiro)
IND_MUDA = {101: "ADER_COMPRIMENTO", 102: "ADER_UMA_GEMA",
            107: "GEMAS", 108: "GEMAS_DANIF"}
IND_PLANTIO = {104: "GEMAS", 128: "T_HA", 101: "ADER_VAO",
               108: "ADER_SULCO", 151: "ADER_COBRICAO"}

CAMPOS_EVENTO = [
    ("CHAVESIG", "TEXT", 14), ("DATA", "DATE", None),
    ("DIAS_DO_PLANTIO", "LONG", None), ("FASE", "TEXT", 20),
    ("GRUPO", "TEXT", 30), ("CD_OPERACAO", "LONG", None),
    ("OPERACAO", "TEXT", 60), ("AREA_HA", "DOUBLE", None),
    ("INSUMOS", "TEXT", 1000), ("DATA_CARGA", "DATE", None),
]

CAMPOS_CONTEXTO = [
    ("CHAVESIG", "TEXT", 14), ("DT_PLANTIO", "DATE", None),
    ("JANELA_INICIO", "DATE", None), ("JANELA_INICIO_FONTE", "TEXT", 10),
    ("JANELA_FIM", "DATE", None), ("JANELA_FIM_FONTE", "TEXT", 10),
    ("N_EVENTOS", "LONG", None),
    # preparo
    ("PREP_DT_INICIO", "DATE", None), ("PREP_DT_FIM", "DATE", None),
    ("PREP_DIAS_ATE_PLANTIO", "LONG", None), ("PREP_OPERACOES", "TEXT", 600),
    ("CORRECAO", "TEXT", 2000), ("ROTACAO", "TEXT", 300),
    ("N_DESSECACOES", "LONG", None), ("CONSERVACAO", "TEXT", 600),
    # plantio e muda
    ("DT_PLANTIO_FIM", "DATE", None), ("N_BOLETINS", "LONG", None),
    ("AREA_PLANTADA_HA", "DOUBLE", None), ("FRENTE", "TEXT", 120),
    ("SISTEMA", "TEXT", 120), ("VARIEDADE", "TEXT", 120),
    ("ESPACAMENTO", "TEXT", 60), ("MUDA_T_HA", "DOUBLE", None),
    ("MUDA_ESTAGIO", "TEXT", 40), ("MUDA_ESTAGIOS", "TEXT", 200),
    ("MUDA_TCH_ORIGEM", "DOUBLE", None), ("MUDA_ORIGENS", "TEXT", 1000),
    ("MUDA_N_AVALIACOES", "LONG", None),
    ("MUDA_ADER_COMPRIMENTO", "DOUBLE", None),
    ("MUDA_ADER_UMA_GEMA", "DOUBLE", None),
    ("MUDA_GEMAS_DANIF_PCT", "DOUBLE", None),
    ("PLANT_N_AVALIACOES", "LONG", None), ("PLANT_GEMAS_AMOSTRA", "DOUBLE", None),
    ("PLANT_T_HA_MEDIDA", "DOUBLE", None), ("PLANT_ADER_VAO", "DOUBLE", None),
    ("PLANT_ADER_SULCO", "DOUBLE", None), ("PLANT_ADER_COBRICAO", "DOUBLE", None),
    # sulco e tratos
    ("SULCO_PRODUTOS", "TEXT", 2000), ("HERB_DIAS_APOS_PLANTIO", "LONG", None),
    ("HERB_PRODUTOS", "TEXT", 1000), ("TRATOS_ATE_VOO", "TEXT", 1000),
    ("DATA_CARGA", "DATE", None),
]

# ---------------------------------------------------------------------------


def como_data(v):
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    texto = str(v).strip()
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y %I:%M:%S %p",
                    "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def como_num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def chave_pims(f, s, t):
    return (str(f).strip(), str(s).strip(), str(t).strip())


def executar(con, sql):
    r = con.execute(sql)
    if not isinstance(r, list):
        return []
    if r and not isinstance(r[0], list):
        return [r]
    return r


# ---------------------------------------------------------------------------
# leitura
# ---------------------------------------------------------------------------


def ler_talhoes():
    """{chave_pims: {'CHAVESIG', 'PLANTIO', 'VOO'}} - talhoes com plantio
    na Status_Report_VANT."""
    con = arcpy.ArcSDESQLExecute(SDE)
    voos = {}
    for chave, voo in executar(con, "SELECT CHAVESIG, DT_VOO FROM %s WHERE DT_VOO IS NOT NULL" % VIEW):
        voos[str(chave).strip()] = como_data(voo)
    talhoes = {}
    sql = ("SELECT Layer, CD_UPNIVEL1, CD_UPNIVEL2, CD_UPNIVEL3, DT_PLANTIO FROM %s "
           "WHERE DT_PLANTIO IS NOT NULL" % STATUS_REPORT)
    for layer, f, s, t, plantio in executar(con, sql):
        chave = str(layer).strip()
        talhoes[chave_pims(f, s, t)] = {"CHAVESIG": chave, "PLANTIO": como_data(plantio),
                                        "VOO": voos.get(chave)}
    return talhoes


def lista_sql(lote):
    """Os talhoes do lote como tabela dentro do SQL, com a janela larga de
    cada um - o corte fino (colheita, voo) e feito depois, em Python."""
    itens = []
    for (f, s, t), d in lote:
        ini = d["PLANTIO"] - datetime.timedelta(days=ca.DIAS_ANTES_MAXIMO)
        fim = max(d["VOO"] or d["PLANTIO"], d["PLANTIO"]) + datetime.timedelta(
            days=ca.DIAS_DEPOIS_SEM_VOO)
        itens.append("STRUCT('%s' AS f, '%s' AS s, '%s' AS t, DATE '%s' AS dp, "
                     "DATE '%s' AS ini, DATE '%s' AS fim)" % (f, s, t, d["PLANTIO"], ini, fim))
    return "alvo AS (SELECT * FROM UNNEST([%s]))" % ", ".join(itens)


SQL_EXECUCOES = """
WITH {alvo}
SELECT a.f, a.s, a.t, DATE(e.dt_ini_oper), h.cd_operacao, ANY_VALUE(o.de_operacao),
       SUM(e.qt_area_execut)
FROM {EX} e
JOIN alvo a ON TRIM(e.cd_upnivel1) = a.f AND TRIM(e.cd_upnivel2) = a.s
           AND TRIM(e.cd_upnivel3) = a.t AND DATE(e.dt_ini_oper) BETWEEN a.ini AND a.fim
JOIN {HE} h ON h.instancia = e.instancia AND h.no_os = e.no_os
LEFT JOIN {OP} o ON o.cd_operacao = h.cd_operacao
GROUP BY 1, 2, 3, 4, 5
"""

SQL_INSUMOS = """
WITH {alvo}
SELECT a.f, a.s, a.t, DATE(i.dt_operacao), i.cd_operacao, ANY_VALUE(o.de_operacao),
       ANY_VALUE(n.de_insumo), AVG(i.qt_dos_real), ANY_VALUE(n.cd_unimed)
FROM {IL} i
JOIN alvo a ON TRIM(i.cd_upnivel1) = a.f AND TRIM(i.cd_upnivel2) = a.s
           AND TRIM(i.cd_upnivel3) = a.t AND DATE(i.dt_operacao) BETWEEN a.ini AND a.fim
LEFT JOIN {OP} o ON o.cd_operacao = i.cd_operacao
LEFT JOIN {IN} n ON n.cd_insumo = i.cd_insumo
GROUP BY 1, 2, 3, 4, 5, i.cd_insumo
"""

# a colheita nao passa pelas OS: a data dela e o encerramento da safra no
# historico do talhao
SQL_COLHEITAS = """
WITH {alvo}
SELECT DISTINCT a.f, a.s, a.t, DATE(h.dt_historico)
FROM {HP} h
JOIN alvo a ON TRIM(h.cd_upnivel1) = a.f AND TRIM(h.cd_upnivel2) = a.s
           AND TRIM(h.cd_upnivel3) = a.t AND DATE(h.dt_historico) BETWEEN a.ini AND a.dp
WHERE h.cd_hist = 'E'
"""

SQL_BOLETINS = """
WITH {alvo}
SELECT a.f, a.s, a.t, h.instancia, h.no_boletim, DATE(h.dt_plantio), h.qt_area,
       fr.de_fren_plan, sp.de_sist_plan, v.de_varied, CAST(h.cd_espacam AS STRING)
FROM {PH} h
JOIN alvo a ON TRIM(h.cd_upnivel1) = a.f AND TRIM(h.cd_upnivel2) = a.s
           AND TRIM(h.cd_upnivel3) = a.t
           AND DATE(h.dt_plantio) BETWEEN DATE_SUB(a.dp, INTERVAL 7 DAY)
                                      AND DATE_ADD(a.dp, INTERVAL {DIAS_BOL} DAY)
LEFT JOIN {FR} fr ON fr.cd_fren_plan = h.cd_fren_plan
LEFT JOIN {SP} sp ON sp.cd_sist_plan = h.cd_sist_plan
LEFT JOIN {VA} v ON v.cd_varied = h.cd_varied
WHERE h.fg_replantio = 'P'
"""

SQL_ORIGENS = """
WITH {alvo},
bol AS (
  SELECT a.f, a.s, a.t, h.instancia, h.no_boletim, DATE(h.dt_plantio) dpb
  FROM {PH} h
  JOIN alvo a ON TRIM(h.cd_upnivel1) = a.f AND TRIM(h.cd_upnivel2) = a.s
             AND TRIM(h.cd_upnivel3) = a.t
             AND DATE(h.dt_plantio) BETWEEN DATE_SUB(a.dp, INTERVAL 7 DAY)
                                        AND DATE_ADD(a.dp, INTERVAL {DIAS_BOL} DAY)
  WHERE h.fg_replantio = 'P')
SELECT b.f, b.s, b.t, b.dpb, TRIM(d.cd_upnivel1), TRIM(d.cd_upnivel2), TRIM(d.cd_upnivel3),
       SUM(d.qt_peso_med * d.qt_cargas), ANY_VALUE(e.de_estagio), ANY_VALUE(hp.qt_tch)
FROM bol b
JOIN {PD} d ON d.instancia = b.instancia AND d.no_boletim = b.no_boletim
LEFT JOIN {HP} hp ON hp.cd_safra = d.cd_safra AND hp.cd_upnivel1 = d.cd_upnivel1
             AND hp.cd_upnivel2 = d.cd_upnivel2 AND hp.cd_upnivel3 = d.cd_upnivel3
             AND hp.cd_hist = 'S'
LEFT JOIN {ES} e ON e.cd_estagio = hp.cd_estagio
GROUP BY 1, 2, 3, 4, 5, 6, 7
"""

# avaliacoes de qualidade: uma linha por boletim de avaliacao e indicador
SQL_QUALIDADE = """
SELECT TRIM(h.cd_upnivel1), TRIM(h.cd_upnivel2), TRIM(h.cd_upnivel3), DATE(h.dt_amostra),
       h.instancia, h.no_boletim, d.cd_indicador, AVG(d.vl_analise)
FROM {QH} h
JOIN {QD} d ON d.instancia = h.instancia AND d.no_boletim = h.no_boletim
WHERE h.cd_operacao IN ({OPS}) AND d.cd_indicador IN ({INDS})
  AND DATE(h.dt_amostra) >= DATE '{DESDE}'
  AND TRIM(h.cd_upnivel1) IN ({FAZENDAS})
GROUP BY 1, 2, 3, 4, 5, 6, 7
"""


def tabelas():
    nomes = {"EX": "PIMSCS_PA_OS_EXECUT", "HE": "PIMSCS_PA_OS_HE",
             "OP": "PIMSCS_OPERACOES", "IL": "PIMSCS_INSU_LOCAL",
             "IN": "PIMSCS_INSUMOS", "PH": "PIMSCS_APT_PLANT_HE",
             "PD": "PIMSCS_APT_PLANT_DE", "HP": "PIMSCS_HISTPREPRO",
             "ES": "PIMSCS_ESTAGIOS", "FR": "PIMSCS_FREN_PLANT",
             "SP": "PIMSCS_SISTPLAN", "VA": "PIMSCS_VARIEDADES",
             "QH": "PIMSCS_APT_CTRQLD_HE", "QD": "PIMSCS_APT_CTRQLD_DE"}
    return {k: PIMS % v for k, v in nomes.items()}


def avaliacoes(con, ops, indicadores, fazendas, desde):
    """{chave_pims: [(data, {nome_indicador: valor})]} - uma por boletim."""
    sql = SQL_QUALIDADE.format(
        OPS=", ".join(map(str, ops)), INDS=", ".join(map(str, indicadores)),
        DESDE=desde, FAZENDAS=", ".join("'%s'" % f for f in sorted(fazendas)),
        **tabelas())
    por_boletim = {}
    for f, s, t, data, inst, bol, ind, valor in executar(con, sql):
        k = (chave_pims(f, s, t), como_data(data), inst, bol)
        por_boletim.setdefault(k, {})[indicadores[int(ind)]] = como_num(valor)
    saida = collections.defaultdict(list)
    for (chave, data, _, _), valores in por_boletim.items():
        saida[chave].append((data, valores))
    return saida


def ler_pims(talhoes):
    """Le o PIMS por lotes de talhoes. Devolve um dicionario por fonte,
    indexado pela chave_pims do talhao de destino."""
    con = arcpy.ArcSDESQLExecute(BQ)
    t = tabelas()
    fontes = {n: collections.defaultdict(list)
              for n in ("execucoes", "insumos", "boletins", "origens", "colheitas")}
    itens = sorted(talhoes.items())
    for i in range(0, len(itens), LOTE):
        lote = itens[i:i + LOTE]
        alvo = lista_sql(lote)
        print("  lote %d-%d de %d" % (i + 1, i + len(lote), len(itens)))
        for f, s, tl, d, cd, nome, area in executar(con, SQL_EXECUCOES.format(alvo=alvo, **t)):
            fontes["execucoes"][chave_pims(f, s, tl)].append(
                (como_data(d), int(cd), nome, como_num(area)))
        for f, s, tl, d, cd, nome, insumo, dose, un in executar(con, SQL_INSUMOS.format(alvo=alvo, **t)):
            fontes["insumos"][chave_pims(f, s, tl)].append(
                (como_data(d), int(cd), nome, insumo, como_num(dose), un))
        for f, s, tl, d in executar(con, SQL_COLHEITAS.format(alvo=alvo, **t)):
            fontes["colheitas"][chave_pims(f, s, tl)].append(como_data(d))
        for f, s, tl, inst, bol, d, area, fr, sp, va, esp in executar(
                con, SQL_BOLETINS.format(alvo=alvo, DIAS_BOL=ca.DIAS_BOLETINS_DEPOIS, **t)):
            fontes["boletins"][chave_pims(f, s, tl)].append({
                "DATA": como_data(d), "AREA": como_num(area), "FRENTE": (fr or "").strip(),
                "SISTEMA": (sp or "").strip(), "VARIEDADE": (va or "").strip(),
                "ESPACAMENTO": (esp or "").strip()})
        for f, s, tl, d, fo, so, to, kg, est, tch in executar(
                con, SQL_ORIGENS.format(alvo=alvo, DIAS_BOL=ca.DIAS_BOLETINS_DEPOIS, **t)):
            fontes["origens"][chave_pims(f, s, tl)].append({
                "DATA": como_data(d), "CHAVE_ORIGEM": chave_pims(fo, so, to),
                "ORIGEM": "%s-%s-%s" % (fo, so, to), "KG": como_num(kg),
                "ESTAGIO": (est or "").strip() or None, "TCH": como_num(tch)})

    menor = min(d["PLANTIO"] for d in talhoes.values())
    desde = menor - datetime.timedelta(days=ca.DIAS_QUALIDADE_MUDA + 30)
    destino = {k[0] for k in talhoes}
    origem = {o["CHAVE_ORIGEM"][0] for lst in fontes["origens"].values() for o in lst}
    print("  avaliacoes de qualidade do plantio")
    fontes["qld_plantio"] = avaliacoes(con, OPS_QLD_PLANTIO, IND_PLANTIO, destino, desde)
    print("  avaliacoes de qualidade do corte de muda (%d fazendas de origem)" % len(origem))
    fontes["qld_muda"] = avaliacoes(con, OPS_QLD_MUDA, IND_MUDA, origem, desde) if origem else {}
    return fontes


# ---------------------------------------------------------------------------
# montagem
# ---------------------------------------------------------------------------


def montar(talhoes, fontes, agora):
    eventos, contextos = [], []
    for chave, d in sorted(talhoes.items(), key=lambda kv: kv[1]["CHAVESIG"]):
        plantio = d["PLANTIO"]
        execucoes = fontes["execucoes"].get(chave, [])
        colheitas = fontes["colheitas"].get(chave, []) + [
            x[0] for x in execucoes if ca.grupo_da_operacao(x[2]) == ca.COLHEITA]
        ini, f_ini, fim, f_fim = ca.janela(plantio, colheitas, d["VOO"])
        evs = ca.montar_eventos(plantio, ini, fim, execucoes, fontes["insumos"].get(chave, []))
        if f_ini != "COLHEITA":
            evs = ca.sem_ciclo_anterior(evs)

        origens = fontes["origens"].get(chave, [])
        qld_muda = []
        vistos = set()
        for o in origens:
            for data, valores in fontes["qld_muda"].get(o["CHAVE_ORIGEM"], []):
                marca = (o["CHAVE_ORIGEM"], data, tuple(sorted(valores.items())))
                if marca in vistos or not o["DATA"]:
                    continue
                if 0 <= (o["DATA"] - data).days <= ca.DIAS_QUALIDADE_MUDA:
                    vistos.add(marca)
                    qld_muda.append(valores)
        de, ate = ca.DIAS_QUALIDADE_PLANTIO
        qld_plantio = [v for data, v in fontes["qld_plantio"].get(chave, [])
                       if de <= (data - plantio).days <= ate]

        ctx = {"CHAVESIG": d["CHAVESIG"], "DT_PLANTIO": plantio,
               "JANELA_INICIO": ini, "JANELA_INICIO_FONTE": f_ini,
               "JANELA_FIM": fim, "JANELA_FIM_FONTE": f_fim, "N_EVENTOS": len(evs),
               "DATA_CARGA": agora}
        ctx.update(ca.resumo_preparo(plantio, evs))
        ctx.update(ca.resumo_plantio(fontes["boletins"].get(chave, []), origens,
                                     qld_muda, qld_plantio))
        ctx.update(ca.resumo_tratos(evs))
        contextos.append(ctx)
        for e in evs:
            e = dict(e, CHAVESIG=d["CHAVESIG"], DATA_CARGA=agora)
            e["OPERACAO"] = e["OPERACAO"][:60]
            e["INSUMOS"] = e["INSUMOS"][:1000]
            eventos.append(e)
    return eventos, contextos


# ---------------------------------------------------------------------------
# gravacao e conferencia
# ---------------------------------------------------------------------------


def criar(tabela, campos):
    if arcpy.Exists(tabela):
        return
    pasta, nome = os.path.split(tabela)
    nome = nome.split(".")[-1]
    print("criando %s" % nome)
    arcpy.management.CreateTable(pasta, nome)
    for campo, tipo, tam in campos:
        if tam:
            arcpy.management.AddField(tabela, campo, tipo, field_length=tam)
        else:
            arcpy.management.AddField(tabela, campo, tipo)
    arcpy.management.AddIndex(tabela, ["CHAVESIG"], "IDX_%s_CHAVE" % nome[:10])


def contar(tabela):
    return int(arcpy.management.GetCount(tabela)[0]) if arcpy.Exists(tabela) else 0


def pct(n, total):
    return "%d (%.0f%%)" % (n, 100.0 * n / total) if total else "0"


def mostrar_cobertura(contextos):
    n = len(contextos)
    print("\n=== cobertura (%d talhoes) ===" % n)
    regras = [
        ("janela comeca na colheita", lambda c: c["JANELA_INICIO_FONTE"] == "COLHEITA"),
        ("janela termina no voo", lambda c: c["JANELA_FIM_FONTE"] == "VOO"),
        ("com preparo do solo", lambda c: c["PREP_DT_FIM"] is not None),
        ("com correcao do solo", lambda c: bool(c["CORRECAO"])),
        ("com boletim de plantio", lambda c: c["N_BOLETINS"] > 0),
        ("com origem da muda", lambda c: c["MUDA_T_HA"] is not None),
        ("com estagio da muda", lambda c: c["MUDA_ESTAGIO"] not in (None, "sem estagio")),
        ("com avaliacao do corte de muda", lambda c: c["MUDA_N_AVALIACOES"] > 0),
        ("com avaliacao do plantio", lambda c: c["PLANT_N_AVALIACOES"] > 0),
        ("com produtos no sulco", lambda c: bool(c["SULCO_PRODUTOS"])),
        ("com herbicida apos o plantio", lambda c: c["HERB_DIAS_APOS_PLANTIO"] is not None),
    ]
    for rotulo, regra in regras:
        print("  %-34s %s" % (rotulo, pct(sum(1 for c in contextos if regra(c)), n)))


def mostrar_grupos(eventos):
    print("\n=== operacoes por grupo ===")
    por = collections.defaultdict(collections.Counter)
    for e in eventos:
        por[e["GRUPO"]][e["OPERACAO"]] += 1
    for grupo, cont in sorted(por.items(), key=lambda kv: -sum(kv[1].values())):
        print("  %-22s %6d  ex.: %s" % (grupo, sum(cont.values()),
                                        ", ".join(n for n, _ in cont.most_common(6))))


def mostrar_talhao(chavesig, eventos, contextos):
    ctx = next((c for c in contextos if c["CHAVESIG"] == chavesig), None)
    if not ctx:
        print("\ntalhao %s nao encontrado" % chavesig)
        return
    print("\n=== %s ===" % chavesig)
    for campo, _, _ in CAMPOS_CONTEXTO:
        if ctx.get(campo) not in (None, "", 0) and campo != "DATA_CARGA":
            print("  %-24s %s" % (campo, ctx[campo]))
    print("  linha do tempo:")
    for e in eventos:
        if e["CHAVESIG"] == chavesig:
            print("    %s %+5dd  %-20s %-30s %s" % (e["DATA"], e["DIAS_DO_PLANTIO"], e["GRUPO"],
                                                  e["OPERACAO"], e["INSUMOS"][:90]))


def carregar(gravar, talhao=None):
    print("=" * 64)
    print(" CONTEXTO AGRONOMICO - %s"
          % ("GRAVACAO" if gravar else "SIMULACAO (use --gravar para gravar)"))
    print("=" * 64)
    talhoes = ler_talhoes()
    if talhao:
        talhoes = {k: v for k, v in talhoes.items() if v["CHAVESIG"] == talhao}
    print("talhoes com plantio na Status_Report_VANT: %d (com voo: %d)"
          % (len(talhoes), sum(1 for d in talhoes.values() if d["VOO"])))
    if not talhoes:
        print("NADA FOI GRAVADO: nenhum talhao")
        return 1

    fontes = ler_pims(talhoes)
    agora = datetime.datetime.now()
    eventos, contextos = montar(talhoes, fontes, agora)
    print("\neventos: %d | talhoes: %d" % (len(eventos), len(contextos)))
    mostrar_grupos(eventos)
    mostrar_cobertura(contextos)
    if talhao:
        mostrar_talhao(talhao, eventos, contextos)
        return 0

    motivo = (motivo_para_nao_gravar(len(contextos), contar(TB_CONTEXTO))
              or motivo_para_nao_gravar(len(eventos), contar(TB_EVENTOS)))
    if motivo:
        print("\nNADA FOI GRAVADO: %s" % motivo)
        return 1
    if not gravar:
        print("\nSIMULACAO: nada gravado.")
        return 0

    criar(TB_EVENTOS, CAMPOS_EVENTO)
    criar(TB_CONTEXTO, CAMPOS_CONTEXTO)
    for tabela, campos, linhas in ((TB_CONTEXTO, CAMPOS_CONTEXTO, contextos),
                                   (TB_EVENTOS, CAMPOS_EVENTO, eventos)):
        nomes = [c[0] for c in campos]
        print("regravando %s..." % os.path.basename(tabela))
        regravar(tabela, nomes, [[linha.get(n) for n in nomes] for linha in linhas])
    print("gravado: %d talhoes, %d eventos" % (contar(TB_CONTEXTO), contar(TB_EVENTOS)))
    return 0


if __name__ == "__main__":
    alvo = None
    if "--talhao" in sys.argv:
        alvo = sys.argv[sys.argv.index("--talhao") + 1]
    sys.exit(carregar("--gravar" in sys.argv, alvo))
