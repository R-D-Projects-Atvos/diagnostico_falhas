# -*- coding: utf-8 -*-
"""
Foto da avaliacao de porte para o relatorio: a imagem que o piloto tira no
talhao antes de liberar o voo.

Origem: o survey "Avaliacao de Porte Cana - Pilotos ATVOS" no Portal (o mesmo
que o sincronizar_surveys_vant.py le). A foto e anexo do registro PAI - uma
por avaliacao, ~0,3 MB -, nao de cada talhao: a avaliacao que cobre cinco
talhoes tem uma foto so. O relatorio junta pela ID_AVALIACAO da
STG_PORTE_AVALIACAO (o uniquerowid do pai).

Le o Portal com a sessao logada do ArcGIS Pro (GIS("pro")); por isso roda no
ciclo das 6h, na conta do Joao. O relatorio sob demanda, que roda em outras
contas, so le o cache.

Grava:
  D:\\GEO\\FALHAS\\fotos_porte\\<ID_AVALIACAO>.jpg   (1.200 px no lado maior,
        ja na orientacao certa; foto que ja existe nao e baixada de novo -
        a avaliacao nao muda depois de enviada)

Sem --gravar, so simula: mostra quantas avaliacoes tem foto e quantas
faltam no cache. --pasta troca a pasta. --limite N troca o maximo de fotos
baixadas numa execucao (0 = sem limite).

Uso:
  propy -u src\\carga\\carga_fotos_porte.py                 (simula)
  propy -u src\\carga\\carga_fotos_porte.py --gravar        (baixa)

Codigo de saida: 0 = ok | 1 = erro na leitura do Portal ou foto que falhou

Geotecnologia / Cartografia - Atvos
"""

import functools
import os
import re
import shutil
import sys
import tempfile
import time

print = functools.partial(print, flush=True)

PORTAL = "pro"
SRV_PORTE = ("https://geoportal.atvos.com/server/rest/services/Hosted/"
             "service_a170152fc3934e68be6a4fcbc6808bd8/FeatureServer/0")

PASTA_CACHE = r"D:\GEO\FALHAS\fotos_porte"
LADO = 1200
QUALIDADE_JPEG = 82
LIMITE_FOTOS = 500
LOTE = 200

# ---------------------------------------------------------------------------


def nome_do_arquivo(id_avaliacao):
    """'{F3343236-3080-...}' -> 'F3343236-3080-....jpg'. O mesmo nome e
    usado pelo relatorio (src/relatorio/bloco_porte.py)."""
    limpo = re.sub(r"[^0-9A-Za-z-]", "", str(id_avaliacao or "")).upper()
    return (limpo + ".jpg") if limpo else None


def escolher_anexo(infos):
    """O anexo que e a foto: JPEG/PNG, preferindo o da pergunta da foto.
    Devolve o id do anexo ou None."""
    fotos = [a for a in infos if str(a.get("contentType", "")).startswith("image/")]
    if not fotos:
        return None
    fotos.sort(key=lambda a: (a.get("keywords") not in ("foto_campo", "foto"), a.get("id", 0)))
    return fotos[0]["id"]


def reduzir_e_salvar(origem, destino, lado=LADO):
    from PIL import Image, ImageOps

    with Image.open(origem) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((lado, lado))
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        temporario = destino + ".tmp"
        im.save(temporario, "JPEG", quality=QUALIDADE_JPEG, optimize=True)
    os.replace(temporario, destino)


# ---------------------------------------------------------------------------


def ler_avaliacoes(gis, camada):
    """{objectid: uniquerowid} de todas as avaliacoes, em lotes."""
    ids = camada.query(where="1=1", return_ids_only=True).get("objectIds") or []
    lote = int(camada.properties.get("maxRecordCount") or 1000)
    saida = {}
    for i in range(0, len(ids), lote):
        bloco = ids[i:i + lote]
        for f in camada.query(object_ids=",".join(map(str, bloco)),
                              out_fields="objectid,uniquerowid",
                              return_geometry=False).features:
            a = f.attributes
            if a.get("uniquerowid"):
                saida[a["objectid"]] = a["uniquerowid"]
    if len(saida) != len(ids):
        print("  AVISO: %d avaliacoes sem uniquerowid" % (len(ids) - len(saida)))
    return saida


def ler_anexos(gis, camada, oids):
    """{objectid: id do anexo da foto}"""
    saida = {}
    oids = sorted(oids)
    for i in range(0, len(oids), LOTE):
        r = gis._con.post(camada.url + "/queryAttachments",
                          {"objectIds": ",".join(map(str, oids[i:i + LOTE])), "f": "json"})
        if "error" in r:
            raise RuntimeError("queryAttachments: %s" % r["error"])
        for g in r.get("attachmentGroups", []):
            anexo = escolher_anexo(g.get("attachmentInfos", []))
            if anexo is not None:
                saida[g["parentObjectId"]] = anexo
    return saida


def carregar(gravar, pasta, limite):
    from arcgis.features import FeatureLayer
    from arcgis.gis import GIS

    print("=" * 64)
    print(" FOTOS DA AVALIACAO DE PORTE - %s"
          % ("GRAVACAO" if gravar else "SIMULACAO (use --gravar para baixar)"))
    print("=" * 64)
    gis = GIS(PORTAL)
    camada = FeatureLayer(SRV_PORTE, gis=gis)
    avaliacoes = ler_avaliacoes(gis, camada)
    anexos = ler_anexos(gis, camada, avaliacoes)
    print("avaliacoes no Portal: %d | com foto: %d" % (len(avaliacoes), len(anexos)))

    pendentes = []
    for oid, anexo in anexos.items():
        nome = nome_do_arquivo(avaliacoes[oid])
        if nome and not os.path.isfile(os.path.join(pasta, nome)):
            pendentes.append((oid, anexo, nome))
    print("fotos que faltam no cache: %d" % len(pendentes))
    if not gravar:
        print("\nSIMULACAO: nada baixado.")
        return 0
    if limite:
        pendentes = pendentes[:limite]

    temporaria = tempfile.mkdtemp(prefix="fotos_porte_")
    baixadas, falhas, inicio = 0, [], time.time()
    try:
        for i, (oid, anexo, nome) in enumerate(pendentes, 1):
            try:
                destino_tmp = os.path.join(temporaria, str(oid))
                os.makedirs(destino_tmp, exist_ok=True)
                arquivos = camada.attachments.download(oid=oid, attachment_id=anexo,
                                                       save_path=destino_tmp)
                reduzir_e_salvar(arquivos[0], os.path.join(pasta, nome))
                baixadas += 1
            except Exception as erro:  # uma foto ruim nao derruba a carga
                falhas.append((nome, "%s: %s" % (type(erro).__name__, str(erro)[:80])))
            if i % 100 == 0:
                print("  %d de %d (%.0f s)" % (i, len(pendentes), time.time() - inicio))
    finally:
        shutil.rmtree(temporaria, ignore_errors=True)

    print("fotos novas: %d | falharam: %d" % (baixadas, len(falhas)))
    for nome, motivo in falhas[:10]:
        print("  %s  %s" % (nome, motivo))
    return 1 if falhas else 0


def argumento(nome, padrao=None):
    return sys.argv[sys.argv.index(nome) + 1] if nome in sys.argv else padrao


if __name__ == "__main__":
    sys.exit(carregar("--gravar" in sys.argv, argumento("--pasta", PASTA_CACHE),
                      int(argumento("--limite", LIMITE_FOTOS))))
