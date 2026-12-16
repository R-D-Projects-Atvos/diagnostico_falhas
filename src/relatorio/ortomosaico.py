# -*- coding: utf-8 -*-
"""
Imagens do ortomosaico para o relatorio: a da area na pagina 1 e a de cada
talhao nos cartoes da pagina 4.

Le a ORTOMOSAICO_TALHAO e o cache gravados pelo
src/carga/carga_ortomosaicos.py (que extrai as imagens dos PDFs de falhas da
Bem Agro). Copia as imagens para a pasta do relatorio, para o HTML e o PDF
nao dependerem de caminho de fora. Sem tabela ou sem imagem, o relatorio sai
como antes: espaco reservado na pagina 1, cartao sem miniatura.

Geotecnologia / Cartografia - Atvos
"""

import collections
import os
import shutil

SDE = r"D:\GEO\TALHOES\SQLServer-10-gisdb(atvospublicador).sde"
TB_ORTO = os.path.join(SDE, "ATVOSPUBLICADOR.ORTOMOSAICO_TALHAO")
CAMPOS = ["CHAVESIG", "PROCESSING_ID", "PROJETO", "DATA_VOO", "ARQ_TALHAO", "ARQ_AREA"]


def ler(chaves):
    """{chavesig: {campo: valor}} - vazio sem a tabela."""
    import arcpy

    if not chaves or not arcpy.Exists(TB_ORTO):
        return {}
    onde = "CHAVESIG IN (%s)" % ", ".join("'%s'" % c for c in sorted(chaves))
    saida = {}
    with arcpy.da.SearchCursor(TB_ORTO, CAMPOS, onde) as cur:
        for linha in cur:
            d = dict(zip(CAMPOS, linha))
            saida[d["CHAVESIG"].strip()] = d
    return saida


def area_principal(linhas):
    """O processamento que cobre mais talhoes do relatorio; no empate, o voo
    mais recente. Devolve (linha de referencia, talhoes cobertos, total)."""
    por_proc = collections.defaultdict(list)
    for d in linhas.values():
        if d.get("ARQ_AREA") and os.path.isfile(d["ARQ_AREA"]):
            por_proc[d["PROCESSING_ID"]].append(d)
    if not por_proc:
        return None, 0, len(linhas)
    escolhido = max(por_proc.values(),
                    key=lambda ds: (len(ds), str(ds[0].get("DATA_VOO") or "")))
    return escolhido[0], len(escolhido), len(linhas)


def preparar(registros, pasta, leitor=ler):
    """Copia as imagens para a pasta do relatorio.

    Devolve {'area': nome do arquivo ou None, 'legenda_area': texto,
             'talhoes': {chavesig: (nome do arquivo, data do voo)}}"""
    saida = {"area": None, "legenda_area": "", "talhoes": {}}
    try:
        linhas = leitor({r["CHAVESIG"] for r in registros})
    except Exception as erro:  # o relatorio sai mesmo sem imagem
        print("  AVISO: ortomosaico nao lido (%s)" % erro)
        return saida
    for chave, d in linhas.items():
        origem = d.get("ARQ_TALHAO")
        if origem and os.path.isfile(origem):
            nome = "orto_%s.jpg" % chave
            shutil.copyfile(origem, os.path.join(pasta, nome))
            saida["talhoes"][chave] = (nome, d.get("DATA_VOO"))
    ref, cobertos, total = area_principal(linhas)
    if ref:
        shutil.copyfile(ref["ARQ_AREA"], os.path.join(pasta, "orto_area.jpg"))
        saida["area"] = "orto_area.jpg"
        voo = ref.get("DATA_VOO")
        legenda = "Voo de %s &middot; projeto Bem Agro %s" % (
            voo.strftime("%d/%m/%Y") if hasattr(voo, "strftime") else "&mdash;",
            ref.get("PROJETO") or "")
        sem = len(registros) - cobertos
        if sem > 0:
            legenda += (" &middot; %d talhao(oes) do relatorio em outro voo ou sem "
                        "imagem" % sem)
        saida["legenda_area"] = legenda
    print("  ortomosaico: area %s | talhoes com imagem %d de %d"
          % ("sim" if saida["area"] else "nao", len(saida["talhoes"]), len(registros)))
    return saida
