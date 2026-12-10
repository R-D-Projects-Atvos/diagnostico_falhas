# -*- coding: utf-8 -*-
"""
Materializa a tabela leve do painel de falhas: PAINEL_FALHAS_TALHAO.

Por que existe: o painel do Portal lia a VW_RELATORIO_FALHAS, que refaz a cada
consulta as juncoes com BASE_SAFRA (archiving), missoes, clima e solo - 2 a 3 s
por consulta, ~34 consultas por abertura do painel. E o Dashboards nao calcula
soma(FALHA x AREA): o indice ponderado precisa do produto ja gravado.

Mesmas linhas e mesma regra da view (uma linha por talhao da
Status_Report_VANT; geometria vigente da BASE_SAFRA; voo = missao de Falhas
nao interrompida mais recente ate a publicacao), so com os campos do painel e
com FALHA_X_AREA = FALHA_PCT * AREA_HA. Meta e limite de atencao vem do
criar_view_relatorio.py, para nao existirem dois numeros.

Substituicao total com protecao.py. Sem --gravar, so simula.

Uso:
  propy -u src\\processamento\\materializar_painel_falhas.py [--gravar] [--destino NOME]
  --destino padrao: PAINEL_FALHAS_TALHAO_CENARIO (cenario; producao so com aprovacao)

Geotecnologia / Cartografia - Atvos
"""

import datetime
import functools
import os
import sys

import arcpy

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "carga"))
from protecao import motivo_para_nao_gravar, regravar  # noqa: E402
from criar_view_relatorio import LIMITE_ATENCAO, META_PCT, SDE  # noqa: E402

print = functools.partial(print, flush=True)
arcpy.env.overwriteOutput = True

STATUS_REPORT = SDE + r"\ATVOSPUBLICADOR.Status_Report_VANT"
BASE_SAFRA = SDE + r"\ATVOSPUBLICADOR.BASE_SAFRA"
MISSAO = SDE + r"\ATVOSPUBLICADOR.STG_VOO_MISSAO"
DESTINO_PADRAO = "PAINEL_FALHAS_TALHAO_CENARIO"

# nome, tipo, tamanho, apelido
CAMPOS = [
    ("CHAVESIG", "TEXT", 20, "Chave"),
    ("UNIDADE", "TEXT", 10, "Unidade"),
    ("FAZENDA", "TEXT", 120, "Fazenda"),
    ("TALHAO", "TEXT", 20, "Talhão"),
    ("ADMINISTRACAO", "TEXT", 20, "Administração"),
    ("VARIEDADE", "TEXT", 40, "Variedade"),
    ("AREA_HA", "DOUBLE", None, "Área PIMS (ha)"),
    ("FALHA_PCT", "DOUBLE", None, "Falha (%)"),
    ("FALHA_X_AREA", "DOUBLE", None, "Falha x área"),
    ("STATUS_META", "TEXT", 20, "Situação"),
    ("DT_PLANTIO", "DATE", None, "Plantio"),
    ("DT_VOO", "DATE", None, "Voo"),
    ("DT_PUBLICACAO_PIMS", "DATE", None, "Publicação no PIMS"),
    ("ATUALIZADO_EM", "DATE", None, "Atualizado em"),
]


def status_meta(pct):
    # igual ao CASE da VW_RELATORIO_FALHAS
    if pct is None:
        return "Sem resultado"
    if pct <= META_PCT:
        return "Dentro da meta"
    if pct <= LIMITE_ATENCAO:
        return "Atencao"
    return "Critico"


def ler():
    geom = {}
    with arcpy.da.SearchCursor(BASE_SAFRA, ["Chavesig", "SHAPE@"]) as cur:
        for chave, g in cur:
            if chave:
                geom[str(chave)] = g
    sr = arcpy.Describe(BASE_SAFRA).spatialReference

    voos = {}
    with arcpy.da.SearchCursor(MISSAO, ["CHAVESIG", "DT_SAIDA", "TIPO_MISSAO", "RESULTADO_MISSAO"]) as cur:
        for chave, saida, tipo, res in cur:
            if chave and saida and tipo == "Falhas" and (res or "") != "Interrompido":
                voos.setdefault(str(chave), []).append(saida)

    agora = datetime.datetime.now()
    linhas = []
    sr_campos = ["Layer", "UNIDADE", "DE_UPNIVEL1", "CD_UPNIVEL3", "ADMIN", "VARIEDADE",
                 "Area_total", "FALHA_LINHA", "DT_PLANTIO", "DATA_AMOSTRA"]
    with arcpy.da.SearchCursor(STATUS_REPORT, sr_campos) as cur:
        for chave, unid, faz, tal, adm, var, area, pct, dt_pl, dt_pub in cur:
            chave = str(chave) if chave else None
            cand = [d for d in voos.get(chave, []) if dt_pub is None or d <= dt_pub]
            linhas.append([
                chave, unid, faz, None if tal is None else str(tal), adm, var,
                area, pct, (pct * area) if (pct is not None and area is not None) else None,
                status_meta(pct), dt_pl, max(cand) if cand else None, dt_pub, agora,
                geom.get(chave),
            ])
    return linhas, sr


def garantir_destino(destino, sr):
    caminho = SDE + "\\ATVOSPUBLICADOR." + destino
    if arcpy.Exists(caminho):
        return caminho
    print("criando %s ..." % destino)
    arcpy.management.CreateFeatureclass(SDE, destino, "POLYGON", spatial_reference=sr)
    for nome, tipo, tam, apelido in CAMPOS:
        arcpy.management.AddField(caminho, nome, tipo, field_length=tam, field_alias=apelido)
    return caminho


def main():
    gravar = "--gravar" in sys.argv
    destino = DESTINO_PADRAO
    if "--destino" in sys.argv:
        destino = sys.argv[sys.argv.index("--destino") + 1]
    print("=" * 64)
    print(" PAINEL DE FALHAS -> %s - %s" % (destino, "GRAVACAO" if gravar else "SIMULACAO"))
    print("=" * 64)

    linhas, sr = ler()
    sem_geom = sum(1 for l in linhas if l[-1] is None)
    com_res = [l for l in linhas if l[7] is not None]
    area = sum(l[6] or 0 for l in com_res)
    pond = sum(l[8] or 0 for l in com_res)
    print("talhoes: %d | sem geometria na BASE_SAFRA: %d | com resultado: %d"
          % (len(linhas), sem_geom, len(com_res)))
    if area:
        print("indice ponderado: %.2f%% sobre %.0f ha" % (pond / area, area))
    for u in sorted({l[1] for l in com_res if l[1]}):
        a = sum(l[6] or 0 for l in com_res if l[1] == u)
        p = sum(l[8] or 0 for l in com_res if l[1] == u)
        print("  %s  %.2f%%  (%.0f ha)" % (u, p / a if a else 0, a))

    caminho = SDE + "\\ATVOSPUBLICADOR." + destino
    n_antes = int(arcpy.management.GetCount(caminho)[0]) if arcpy.Exists(caminho) else 0
    motivo = motivo_para_nao_gravar(len(linhas), n_antes)
    if motivo:
        print("NADA FOI GRAVADO: %s" % motivo)
        return 1
    if not gravar:
        print("SIMULACAO: nada gravado (%d -> %d linhas)." % (n_antes, len(linhas)))
        return 0
    caminho = garantir_destino(destino, sr)
    campos = [c[0] for c in CAMPOS] + ["SHAPE@"]
    n = regravar(caminho, campos, linhas)
    print("gravado: %d linhas em %s" % (n, destino))
    return 0


if __name__ == "__main__":
    sys.exit(main())
