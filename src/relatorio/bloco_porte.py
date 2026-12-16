# -*- coding: utf-8 -*-
"""
Pagina "Avaliacao de porte": cada avaliacao do piloto entre o plantio e o
voo dos talhoes do relatorio, com a foto que ele tirou no talhao.

O veredito, a observacao, a previsao de retorno e a foto sao da AVALIACAO,
nao do talhao: 40%% das avaliacoes cobrem mais de um talhao, e todos levam
o mesmo veredito. Por isso a pagina mostra um cartao por avaliacao, com os
talhoes que ela cobre - e nao uma linha por talhao com a foto repetida.

A foto vem do cache gravado pelo src/carga/carga_fotos_porte.py; sem ela o
cartao sai so com os dados. Sem nenhuma avaliacao, a pagina nao entra no
relatorio.

Geotecnologia / Cartografia - Atvos
"""

import datetime
import html
import os
import re
import shutil

SDE = r"D:\GEO\TALHOES\SQLServer-10-gisdb(atvospublicador).sde"
TB_PORTE = os.path.join(SDE, "ATVOSPUBLICADOR.STG_PORTE_AVALIACAO")
PASTA_FOTOS = r"D:\GEO\FALHAS\fotos_porte"
CAMPOS = ["ID_AVALIACAO", "CHAVESIG", "DT_AVALIACAO", "PILOTO", "PORTE_ADEQUADO",
          "OBS_CAMPO", "PREVISAO_RETORNO"]
MAX_CARTOES = 6

CSS = """
.porte-intro{font-size:10px;color:#6B7378;margin-bottom:10px;line-height:1.5}
.porte-grade{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.porte{border:1px solid #D8DEE2;border-radius:3px;overflow:hidden;break-inside:avoid;page-break-inside:avoid;display:flex;flex-direction:column}
.porte.liberou{border:2px solid #22475A}
.porte-foto{height:62mm;background:#EDF1F3;display:flex;align-items:center;justify-content:center}
.porte-foto img{width:100%%;height:100%%;object-fit:cover;display:block}
.porte-foto .sem{font-size:9.5px;color:#7C8991}
.porte-txt{padding:8px 10px;font-size:10px;line-height:1.45}
.porte-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:4px}
.porte-data{font-size:13px;font-weight:bold}
.porte-lib{font-size:8.5px;font-weight:bold;color:#22475A;text-transform:uppercase;letter-spacing:.5px;margin-bottom:3px}
.porte-txt .r{color:#6B7378}
.porte-obs{margin-top:4px;font-style:italic;color:#2F3336}
.porte-rodape{font-size:9.5px;color:#6B7378;margin-top:10px}
""".replace("%%", "%")


def esc(v):
    return html.escape(str(v)) if v not in (None, "") else "&mdash;"


def como_data(v):
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    texto = str(v).strip()
    for formato in ("%m/%d/%Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def dmy(d):
    return d.strftime("%d/%m/%Y") if d else "&mdash;"


def nome_do_arquivo(id_avaliacao):
    """O mesmo nome que a carga grava (carga_fotos_porte.nome_do_arquivo)."""
    limpo = re.sub(r"[^0-9A-Za-z-]", "", str(id_avaliacao or "")).upper()
    return (limpo + ".jpg") if limpo else None


# ---------------------------------------------------------------------------


def ler(chaves):
    """(linhas dos talhoes do relatorio, {ID_AVALIACAO: total de talhoes})."""
    import arcpy

    if not chaves or not arcpy.Exists(TB_PORTE):
        return [], {}
    onde = "CHAVESIG IN (%s)" % ", ".join("'%s'" % c for c in sorted(chaves))
    with arcpy.da.SearchCursor(TB_PORTE, CAMPOS, onde) as cur:
        linhas = [dict(zip(CAMPOS, l)) for l in cur]
    ids = sorted({l["ID_AVALIACAO"] for l in linhas if l["ID_AVALIACAO"]})
    totais = {}
    for i in range(0, len(ids), 300):
        onde = "ID_AVALIACAO IN (%s)" % ", ".join("'%s'" % x for x in ids[i:i + 300])
        with arcpy.da.SearchCursor(TB_PORTE, ["ID_AVALIACAO", "CHAVESIG"], onde) as cur:
            for id_av, chave in cur:
                totais.setdefault(id_av, set()).add(chave)
    return linhas, {k: len(v) for k, v in totais.items()}


def selecionar(registros, linhas, totais):
    """Avaliacoes que contam para os talhoes do relatorio: entre o plantio e
    o voo de cada talhao (sem voo, qualquer uma depois do plantio). Antes do
    plantio e de outro ciclo; depois do voo nao explica o voo.

    Devolve a lista de avaliacoes em ordem de data, cada uma com os talhoes
    do relatorio que cobre, quantos fora dele, os dias ate o voo e se foi a
    que liberou o voo (a ultima aprovada antes dele, a mesma regra da
    VW_RELATORIO_FALHAS)."""
    por_chave = {r["CHAVESIG"]: r for r in registros}
    avals = {}
    for l in linhas:
        r = por_chave.get(l["CHAVESIG"])
        dt = como_data(l["DT_AVALIACAO"])
        if not r or not dt or not l["ID_AVALIACAO"]:
            continue
        plantio, voo = como_data(r.get("DT_PLANTIO")), como_data(r.get("DT_VOO"))
        if (plantio and dt < plantio) or (voo and dt > voo):
            continue
        a = avals.setdefault(l["ID_AVALIACAO"], {
            "ID": l["ID_AVALIACAO"], "DATA": dt, "PILOTO": l["PILOTO"],
            "APTO": (l["PORTE_ADEQUADO"] or "").strip().lower() == "sim",
            "OBS": (l["OBS_CAMPO"] or "").strip(),
            "RETORNO": como_data(l["PREVISAO_RETORNO"]),
            "TALHOES": [], "DIAS_ATE_VOO": None, "LIBEROU": False})
        a["TALHOES"].append(chave_rotulo(r))
        if voo:
            dias = (voo - dt).days
            a["DIAS_ATE_VOO"] = dias if a["DIAS_ATE_VOO"] is None else min(a["DIAS_ATE_VOO"], dias)

    # a que liberou o voo de cada talhao
    for chave, r in por_chave.items():
        if not como_data(r.get("DT_VOO")):
            continue
        aptas = [a for a in avals.values() if a["APTO"] and chave_rotulo(r) in a["TALHOES"]]
        if aptas:
            max(aptas, key=lambda a: a["DATA"])["LIBEROU"] = True

    saida = sorted(avals.values(), key=lambda a: (a["DATA"], a["ID"]))
    for a in saida:
        a["TALHOES"] = sorted(set(a["TALHOES"]), key=lambda t: (t[0].zfill(6), t[1].zfill(6)))
        a["FORA"] = max(totais.get(a["ID"], 0) - len(a["TALHOES"]), 0)
    return saida


def chave_rotulo(r):
    """(setor, talhao) - o numero do talhao sozinho repete entre setores da
    mesma fazenda (310423 tem talhao 1 no setor 6 e no 7)."""
    return (str(r.get("SETOR") or "").strip(), str(r["TALHAO"]).strip())


def texto_talhoes(talhoes, varios_setores):
    """'1, 2' ou, com mais de um setor no relatorio, '1, 2 (setor 7)'."""
    if not varios_setores:
        return ", ".join("<b>%s</b>" % esc(t) for _, t in talhoes)
    por_setor = {}
    for setor, t in talhoes:
        por_setor.setdefault(setor, []).append(t)
    return "; ".join("<b>%s</b> (setor %s)" % (", ".join(esc(t) for t in ts), esc(int(s) if s.isdigit() else s))
                     for s, ts in por_setor.items())


def cortar(avals, maximo=MAX_CARTOES):
    """Com mais avaliacoes que cabem, ficam as que liberaram o voo e, depois,
    as mais recentes - sempre em ordem de data."""
    if len(avals) <= maximo:
        return avals, 0
    prioridade = sorted(avals, key=lambda a: (not a["LIBEROU"], -a["DATA"].toordinal()))
    ficam = {id(a) for a in prioridade[:maximo]}
    return [a for a in avals if id(a) in ficam], len(avals) - maximo


# ---------------------------------------------------------------------------


def cartao(a, foto, varios_setores=False):
    if foto:
        imagem = '<img src="%s" alt="Foto da avaliacao de porte de %s">' % (foto, dmy(a["DATA"]))
    else:
        imagem = '<div class="sem">sem foto no cache</div>'
    tag = ('<span class="tag t-ok">&#10003; Apto</span>' if a["APTO"]
           else '<span class="tag t-cr">&#10007; Nao apto</span>')
    talhoes = "talhao" if len(a["TALHOES"]) == 1 else "talhoes"
    linhas = ['<div><span class="r">%s</span> %s%s</div>' % (
        talhoes.capitalize(), texto_talhoes(a["TALHOES"], varios_setores),
        (" <span class='r'>+ %d de outra area</span>" % a["FORA"]) if a["FORA"] else "")]
    linhas.append('<div><span class="r">Piloto</span> %s</div>' % esc(a["PILOTO"]))
    if a["DIAS_ATE_VOO"] is not None:
        linhas.append('<div><span class="r">Ate o voo</span> %d dias</div>' % a["DIAS_ATE_VOO"])
    else:
        linhas.append('<div><span class="r">Ate o voo</span> sem voo registrado</div>')
    if not a["APTO"]:
        linhas.append('<div><span class="r">Retorno previsto</span> %s</div>' % dmy(a["RETORNO"]))
    if a["OBS"]:
        linhas.append('<div class="porte-obs">&ldquo;%s&rdquo;</div>' % esc(a["OBS"]))
    return """
    <div class="porte%s">
      <div class="porte-foto">%s</div>
      <div class="porte-txt">
        %s
        <div class="porte-top"><span class="porte-data">%s</span>%s</div>
        %s
      </div>
    </div>""" % (" liberou" if a["LIBEROU"] else "", imagem,
                 '<div class="porte-lib">Liberou o voo</div>' if a["LIBEROU"] else "",
                 dmy(a["DATA"]), tag, "".join(linhas))


def bloco(registros, pasta, leitor=ler, pasta_fotos=PASTA_FOTOS):
    """HTML da pagina, ou "" sem nenhuma avaliacao (a pagina sai do
    relatorio). Nunca levanta erro: o relatorio sai mesmo sem o porte."""
    try:
        linhas, totais = leitor({r["CHAVESIG"] for r in registros})
        avals = selecionar(registros, linhas, totais)
    except Exception as erro:
        print("  AVISO: avaliacao de porte nao lida (%s)" % erro)
        return ""
    if not avals:
        print("  porte: nenhuma avaliacao entre o plantio e o voo")
        return ""
    avals, ocultas = cortar(avals)

    varios = len({chave_rotulo(r)[0] for r in registros}) > 1
    cartoes, com_foto = "", 0
    for n, a in enumerate(avals, 1):
        foto = None
        origem = os.path.join(pasta_fotos, nome_do_arquivo(a["ID"]) or "")
        if os.path.isfile(origem):
            foto = "porte_%d.jpg" % n
            shutil.copyfile(origem, os.path.join(pasta, foto))
            com_foto += 1
        cartoes += cartao(a, foto, varios)

    cobertos = {t for a in avals for t in a["TALHOES"]}
    sem = [chave_rotulo(r) for r in registros if chave_rotulo(r) not in cobertos]
    rodape = []
    if ocultas:
        rodape.append("%d avaliacao(oes) mais antiga(s) nao mostrada(s)." % ocultas)
    if sem:
        rodape.append("Sem avaliacao de porte registrada entre o plantio e o voo: "
                      "talhao(oes) %s." % texto_talhoes(sem, varios).replace("<b>", "").replace("</b>", ""))
    print("  porte: %d avaliacao(oes), %d com foto" % (len(avals), com_foto))
    return """
    <div class="porte-intro">Cada cartao e uma avaliacao do piloto no Survey123, entre o
    plantio e o voo de falhas. O veredito, a observacao e a foto valem para todos os
    talhoes listados nela. Em destaque, a avaliacao que liberou o voo: a ultima
    aprovada antes dele.</div>
    <div class="porte-grade">%s</div>
    %s""" % (cartoes, ('<div class="porte-rodape">%s</div>' % " ".join(rodape)) if rodape else "")
