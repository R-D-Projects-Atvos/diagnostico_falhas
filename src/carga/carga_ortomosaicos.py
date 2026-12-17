# -*- coding: utf-8 -*-
"""
Ortomosaico do voo de falhas para o relatorio: a imagem de cada talhao e a
da fazenda, extraidas dos PDFs de falhas da Bem Agro.

Por que o PDF e nao o TIF: o Orthomosaico.tif das entregas tem de 0,45 a
13,7 GB e nao traz piramides (overviews) - para um recorte pequeno seria
preciso baixar o arquivo inteiro, de 2 minutos a mais de 1 hora por voo. O
PDF de falhas tem 1 a 3 MB e ja traz o ortomosaico em JPEG (~9.300 px), com
contorno, falhas e percentual desenhados pela Bem Agro. A Bem Agro gera um
PDF por talhao (FALHAS_<talhao>.pdf) e um da area (..._TOTAL.pdf).

Origem: dl-bq-prd.bronze_bem_agro, pela conexao BigQuery do OneDrive do
Joao (so funciona na conta dele - por isso o relatorio sob demanda, que roda
em outras contas, le o cache e a tabela, nunca a Bem Agro).

  FalhasTalhao   processamento, projeto ('Falhas_<faz>_<setor>_<ddmmaa>_...')
                 e talhao
  Downloads      url de cada arquivo da entrega; baixa sem login

Grava:
  D:\\GEO\\FALHAS\\ortomosaicos\\<processamento>\\talhao_<t>.jpg e area.jpg
                 (reduzidos; arquivo que ja existe nao e baixado de novo)
  ORTOMOSAICO_TALHAO   uma linha por talhao da Status_Report_VANT com
                       imagem: o voo mais recente da Bem Agro para ele

Sem --gravar, so simula: mostra quantos talhoes tem imagem e quantos PDFs
seriam baixados. --baixar baixa sem gravar a tabela (para previa), e
--pasta troca a pasta do cache. --fazenda limita a uma fazenda. --limite N
troca o maximo de PDFs baixados numa execucao (0 = sem limite).

Uso:
  propy -u src\\carga\\carga_ortomosaicos.py                 (simula)
  propy -u src\\carga\\carga_ortomosaicos.py --gravar        (baixa e grava)
  propy -u src\\carga\\carga_ortomosaicos.py --gravar --limite 0
        (primeira carga, com o historico inteiro)

Codigo de saida: 0 = ok | 1 = nada gravado (conferencia ou erro)

Geotecnologia / Cartografia - Atvos
"""

import collections
import concurrent.futures
import datetime
import functools
import io
import os
import re
import sys
import time
import urllib.request

import arcpy

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from protecao import motivo_para_nao_gravar, regravar  # noqa: E402

print = functools.partial(print, flush=True)
arcpy.env.overwriteOutput = True

# ---------------------------------------------------------------------------
# CONFIGURACAO
# ---------------------------------------------------------------------------

SDE = r"D:\GEO\TALHOES\SQLServer-10-gisdb(atvospublicador).sde"
TB_DESTINO = SDE + r"\ATVOSPUBLICADOR.ORTOMOSAICO_TALHAO"
STATUS_REPORT = "ATVOSPUBLICADOR.Status_Report_VANT"
PASTA_CACHE = r"D:\GEO\FALHAS\ortomosaicos"

BQ = (r"C:\Users\joao.fgromboni\OneDrive - Atvos\Documentos\ArcGIS\Projects"
      r"\gdb_atvos\BigQuery-dl-bq-prd-gold_arcgis.sde")

# maior lado da imagem guardada, em px: o cartao do talhao ocupa ~40 mm e a
# imagem da area ~105 mm na pagina 1; o dobro disso cobre a impressao
LADO_TALHAO = 700
LADO_AREA = 1600
QUALIDADE_JPEG = 82
# PDFs por execucao: o ciclo das 6h nao pode ficar horas baixando o
# historico (a ~30 Mbit/s, 1.000 PDFs levam perto de uma hora)
LIMITE_DOWNLOADS = 400
TEMPO_LIMITE_S = 120
PARALELO = 6

# 'Falhas_410237_0001_111226_ ENCERRADO' -> fazenda, setor, data do voo
PROJETO = re.compile(r"(\d{6})_(\d{4})_(\d{6}(?:\d{2})?)")

CAMPOS = [
    ("CHAVESIG", "TEXT", 14), ("PROCESSING_ID", "LONG", None),
    ("PROJETO", "TEXT", 120), ("DATA_VOO", "DATE", None),
    ("CONCLUSAO", "DATE", None), ("ARQ_TALHAO", "TEXT", 200),
    ("ARQ_AREA", "TEXT", 200), ("DATA_CARGA", "DATE", None),
]

SQL = """
WITH ft AS (
  SELECT processing_id, ANY_VALUE(farm_name) projeto, TRIM(tile_name) talhao,
         MAX(completion_date) conclusao
  FROM `dl-bq-prd.bronze_bem_agro.FalhasTalhao`
  GROUP BY processing_id, TRIM(tile_name)),
dl AS (
  SELECT processing_id, file_name,
         ARRAY_AGG(url ORDER BY recordstamp DESC LIMIT 1)[OFFSET(0)] url
  FROM `dl-bq-prd.bronze_bem_agro.Downloads`
  WHERE report_name LIKE 'Falhas%' AND LOWER(file_name) LIKE '%.pdf'
  GROUP BY 1, 2),
area AS (
  SELECT processing_id, ANY_VALUE(url) url FROM dl
  WHERE UPPER(file_name) LIKE '%TOTAL%' GROUP BY 1)
SELECT ft.processing_id, ft.projeto, ft.talhao, CAST(ft.conclusao AS STRING),
       t.url, a.url
FROM ft
LEFT JOIN dl t ON t.processing_id = ft.processing_id
              AND t.file_name = CONCAT('FALHAS_', ft.talhao, '.pdf')
LEFT JOIN area a ON a.processing_id = ft.processing_id
"""

# ---------------------------------------------------------------------------


def data_do_projeto(texto):
    """'111226' ou '11122026' -> date; None se nao for data."""
    formato = {6: "%d%m%y", 8: "%d%m%Y"}.get(len(texto or ""))
    if not formato:
        return None
    try:
        data = datetime.datetime.strptime(texto, formato).date()
    except ValueError:  # strptime aceita dia de 1 digito: 991399 viraria 9/9/1399
        return None
    return data if data.year >= 2015 else None


def chave_do_projeto(projeto, talhao):
    """(chavesig, data do voo) a partir do nome do projeto e do talhao.

    'Falhas_410237_0001_111226_ ENCERRADO', '43' -> ('41023700010043', 11/12/26)
    """
    m = PROJETO.search(projeto or "")
    if not m or not str(talhao or "").strip().isdigit():
        return None, None
    fazenda, setor, data = m.groups()
    t = int(str(talhao).strip())
    if t > 9999:
        return None, None
    return "%s%s%04d" % (fazenda, setor, t), data_do_projeto(data)


def como_data(v):
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    texto = str(v).strip()[:19]
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y %I:%M:%S %p"):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def escolher(linhas, chaves):
    """{chavesig: entrega} - o voo mais recente de cada talhao que esta na
    Status_Report_VANT. Desempate pela conclusao na Bem Agro.

    linhas: [(processing_id, projeto, talhao, conclusao, url_talhao, url_area)]"""
    melhor = {}
    for pid, projeto, talhao, conclusao, url_t, url_a in linhas:
        chave, voo = chave_do_projeto(projeto, talhao)
        if chave not in chaves or not (url_t or url_a):
            continue
        item = {"CHAVESIG": chave, "PROCESSING_ID": int(pid),
                "PROJETO": (projeto or "").strip()[:120], "DATA_VOO": voo,
                "CONCLUSAO": como_data(conclusao), "TALHAO": str(talhao).strip(),
                "URL_TALHAO": url_t, "URL_AREA": url_a}
        ordem = (voo or datetime.date.min, item["CONCLUSAO"] or datetime.date.min, item["PROCESSING_ID"])
        atual = melhor.get(chave)
        if atual is None or ordem > atual[0]:
            melhor[chave] = (ordem, item)
    return {k: v[1] for k, v in melhor.items()}


def imagem_do_pdf(dados, lado=None):
    """A maior imagem da primeira pagina do PDF da Bem Agro (o ortomosaico).
    A segunda imagem e o logo.

    O ortomosaico vem em JPEG de ~9.000 px. Decodificar inteiro para reduzir
    a 700 px levava 4 a 6 s por PDF; com lado, o JPEG ja e lido reduzido
    (draft do Pillow, escala 1/2 a 1/8), em uma fracao disso."""
    from PIL import Image
    from pypdf import PdfReader

    pagina = PdfReader(io.BytesIO(dados)).pages[0]
    def objeto(v):
        return v.get_object() if v is not None else {}

    recursos = objeto(pagina.get("/Resources"))
    xobjs = objeto(recursos.get("/XObject"))
    candidatos = []
    for nome in xobjs:
        obj = xobjs[nome].get_object()
        if obj.get("/Subtype") == "/Image":
            candidatos.append((int(obj.get("/Width", 0)) * int(obj.get("/Height", 0)), obj))
    if not candidatos:
        return None
    _, obj = max(candidatos, key=lambda c: c[0])
    filtro = obj.get("/Filter")
    if filtro == "/DCTDecode" or filtro == ["/DCTDecode"]:
        imagem = Image.open(io.BytesIO(obj._data))
        if lado:
            imagem.draft("RGB", (lado, lado))
        imagem.load()
        return imagem
    # outro formato: o caminho lento, pelo pypdf
    imagens = [img.image for img in pagina.images]
    return max(imagens, key=lambda im: im.size[0] * im.size[1]) if imagens else None


def reduzir_e_salvar(imagem, destino, lado):
    imagem = imagem.convert("RGB")
    imagem.thumbnail((lado, lado))
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporario = destino + ".tmp"
    imagem.save(temporario, "JPEG", quality=QUALIDADE_JPEG, optimize=True)
    os.replace(temporario, destino)


def baixar(url):
    with urllib.request.urlopen(url, timeout=TEMPO_LIMITE_S) as resp:
        return resp.read()


def caminhos(pasta, item):
    base = os.path.join(pasta, str(item["PROCESSING_ID"]))
    return (os.path.join(base, "talhao_%s.jpg" % item["TALHAO"]),
            os.path.join(base, "area.jpg"))


def buscar_imagens(entregas, pasta, limite):
    """Baixa o que falta no cache. Devolve (baixados, falhas)."""
    pendentes = []
    for item in entregas.values():
        arq_t, arq_a = caminhos(pasta, item)
        if item["URL_TALHAO"] and not os.path.isfile(arq_t):
            pendentes.append((item["URL_TALHAO"], arq_t, LADO_TALHAO))
        if item["URL_AREA"] and not os.path.isfile(arq_a):
            pendentes.append((item["URL_AREA"], arq_a, LADO_AREA))
    # a imagem da area e a mesma para todos os talhoes do processamento
    unicos = list(collections.OrderedDict(((d, (u, d, l)) for u, d, l in pendentes)).values())
    if limite:
        unicos = unicos[:limite]
    print("PDFs a baixar nesta execucao: %d" % len(unicos))
    def um(tarefa):
        url, destino, lado = tarefa
        try:
            imagem = imagem_do_pdf(baixar(url), lado)
            if imagem is None:
                return destino, "PDF sem imagem"
            reduzir_e_salvar(imagem, destino, lado)
            return destino, None
        except Exception as erro:  # um PDF ruim nao derruba a carga
            return destino, "%s: %s" % (type(erro).__name__, str(erro)[:80])

    # o tempo e quase todo espera de rede: varios PDFs ao mesmo tempo
    baixados, falhas = 0, []
    inicio = time.time()
    with concurrent.futures.ThreadPoolExecutor(PARALELO) as pool:
        for i, (destino, motivo) in enumerate(pool.map(um, unicos), 1):
            if motivo:
                falhas.append((destino, motivo))
            else:
                baixados += 1
            if i % 100 == 0:
                print("  %d de %d (%.0f s)" % (i, len(unicos), time.time() - inicio))
    return baixados, falhas


# ---------------------------------------------------------------------------


def executar(con, sql):
    r = con.execute(sql)
    if not isinstance(r, list):
        return []
    return [r] if r and not isinstance(r[0], list) else r


def ler_chaves(fazenda=None):
    con = arcpy.ArcSDESQLExecute(SDE)
    sql = "SELECT Layer FROM %s" % STATUS_REPORT
    chaves = {str(l[0]).strip() for l in executar(con, sql) if l[0]}
    if fazenda:
        chaves = {c for c in chaves if c.startswith(fazenda)}
    return chaves


def criar():
    if arcpy.Exists(TB_DESTINO):
        return
    print("criando ORTOMOSAICO_TALHAO")
    arcpy.management.CreateTable(SDE, "ORTOMOSAICO_TALHAO")
    for campo, tipo, tam in CAMPOS:
        if tam:
            arcpy.management.AddField(TB_DESTINO, campo, tipo, field_length=tam)
        else:
            arcpy.management.AddField(TB_DESTINO, campo, tipo)
    arcpy.management.AddIndex(TB_DESTINO, ["CHAVESIG"], "IDX_ORTO_CHAVE")


def carregar(gravar, baixar_imagens, pasta, fazenda, limite):
    print("=" * 64)
    print(" ORTOMOSAICOS DOS VOOS DE FALHAS - %s"
          % ("GRAVACAO" if gravar else "SIMULACAO (use --gravar para gravar)"))
    print("=" * 64)
    chaves = ler_chaves(fazenda)
    print("talhoes na Status_Report_VANT%s: %d"
          % ((" da fazenda %s" % fazenda) if fazenda else "", len(chaves)))
    linhas = executar(arcpy.ArcSDESQLExecute(BQ), SQL)
    entregas = escolher(linhas, chaves)
    print("entregas de falhas na Bem Agro: %d linhas | talhoes com PDF: %d (%.0f%%)"
          % (len(linhas), len(entregas), 100.0 * len(entregas) / max(len(chaves), 1)))
    sem_pdf_talhao = sum(1 for e in entregas.values() if not e["URL_TALHAO"])
    if sem_pdf_talhao:
        print("  %d talhoes so com o PDF da area (sem o do talhao)" % sem_pdf_talhao)

    if gravar or baixar_imagens:
        baixados, falhas = buscar_imagens(entregas, pasta, limite)
        print("imagens novas: %d | falharam: %d" % (baixados, len(falhas)))
        for destino, motivo in falhas[:10]:
            print("  %s  %s" % (os.path.relpath(destino, pasta), motivo))
    else:
        faltam = sum(1 for e in entregas.values()
                     for arq, url in zip(caminhos(pasta, e), (e["URL_TALHAO"], e["URL_AREA"]))
                     if url and not os.path.isfile(arq))
        print("imagens que faltam no cache (contando a area repetida): %d" % faltam)

    agora = datetime.datetime.now()
    registros = []
    for e in entregas.values():
        arq_t, arq_a = caminhos(pasta, e)
        if not (os.path.isfile(arq_t) or os.path.isfile(arq_a)):
            continue
        registros.append([e["CHAVESIG"], e["PROCESSING_ID"], e["PROJETO"], e["DATA_VOO"],
                          e["CONCLUSAO"], arq_t if os.path.isfile(arq_t) else None,
                          arq_a if os.path.isfile(arq_a) else None, agora])
    print("talhoes com imagem no cache: %d" % len(registros))

    if not gravar:
        print("\nSIMULACAO: tabela nao gravada.")
        return 0
    if fazenda:
        print("\nNADA FOI GRAVADO: com --fazenda a tabela ficaria so com uma fazenda")
        return 1
    atuais = int(arcpy.management.GetCount(TB_DESTINO)[0]) if arcpy.Exists(TB_DESTINO) else 0
    motivo = motivo_para_nao_gravar(len(registros), atuais)
    if motivo:
        print("\nNADA FOI GRAVADO: %s" % motivo)
        return 1
    criar()
    regravar(TB_DESTINO, [c[0] for c in CAMPOS], registros)
    print("gravado: %d talhoes" % len(registros))
    return 0


def argumento(nome, padrao=None):
    return sys.argv[sys.argv.index(nome) + 1] if nome in sys.argv else padrao


if __name__ == "__main__":
    sys.exit(carregar("--gravar" in sys.argv, "--baixar" in sys.argv,
                      argumento("--pasta", PASTA_CACHE), argumento("--fazenda"),
                      int(argumento("--limite", LIMITE_DOWNLOADS))))
