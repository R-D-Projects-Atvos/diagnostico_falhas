# -*- coding: utf-8 -*-
"""
Pagina "Contexto agronomico" do relatorio de falhas: o que aconteceu em cada
talhao entre a colheita anterior e o voo - preparo, correcao, plantio, muda,
qualidade e tratos.

Um cartao por talhao, do de maior falha para o de menor. No alto do cartao,
a linha do tempo em faixas (uma por grupo de operacao) na MESMA escala de
dias para todos os talhoes da fazenda: quem preparou mais cedo, quem plantou
depois, quem levou o herbicida mais tarde aparece pela posicao, sem ler
data. Embaixo, a muda, a avaliacao do plantio e os produtos em etiquetas.

Le as tabelas gravadas pelo src/carga/carga_contexto_agronomico.py
(CONTEXTO_AGRONOMICO e EVENTOS_AGRONOMICOS). Sem elas, a pagina sai com o
aviso de que o contexto nao foi carregado - o resto do relatorio nao depende
disto.

E contexto, nao diagnostico: a pagina mostra o que foi feito, sem apontar
causa. As associacoes medidas em dez/2026 (muda de 3o corte, rebolo fora do
padrao, poucas gemas no sulco) sao fracas e confundidas com a unidade.

Geotecnologia / Cartografia - Atvos
"""

import datetime
import html
import os
import re

SDE = r"D:\GEO\TALHOES\SQLServer-10-gisdb(atvospublicador).sde"
TB_CONTEXTO = os.path.join(SDE, "ATVOSPUBLICADOR.CONTEXTO_AGRONOMICO")
TB_EVENTOS = os.path.join(SDE, "ATVOSPUBLICADOR.EVENTOS_AGRONOMICOS")

# cartoes completos, dos talhoes de maior falha; os demais viram uma linha
# no fim da pagina
MAX_CARTOES = 8
# a linha do tempo nao recua mais que isso antes do plantio: preparo de
# reforma raramente passa de 6 meses, e recuar mais espreme o que importa
DIAS_ANTES_NO_GRAFICO = 180
# grupos e cores das faixas, na ordem de cima para baixo. As cores sao os seis
# primeiros tons da paleta categorica de referencia, na ordem dela (validada
# para daltonismo entre vizinhos); a faixa com rotulo e a segunda pista, entao
# a cor nunca identifica o grupo sozinha
FAIXAS = [
    ("Preparo do solo", "Preparo", "#257de0"),
    ("Correcao do solo", "Correcao", "#f47230"),
    ("Controle de daninhas", "Daninhas", "#00b894"),
    ("Rotacao", "Rotacao", "#f2a600"),
    ("Plantio", "Plantio", "#ee7fac"),
    ("Tratos", "Tratos", "#008a17"),
]
# etiquetas de produto por bloco; o resto vira "+N". A dose fica na dica (e
# no PIMS): na etiqueta ela dobrava o tamanho e tirava a leitura
MAX_ETIQUETAS = 8
# a mesma janela do DIAS_QUALIDADE_MUDA da carga, so para a legenda
DIAS_QUALIDADE_MUDA = 60

# geometria da linha do tempo (px do SVG; o SVG escala para a largura do cartao)
LARG, ROT, FAIXA, GAP, EIXO, MARGEM_DIR = 520, 52, 12, 3, 16, 16

TINTA, TINTA_2, GRADE, SUPERFICIE = "#2F3336", "#6B7378", "#E7EEF2", "#FFFFFF"

CAMPOS_CONTEXTO = [
    "CHAVESIG", "DT_PLANTIO", "JANELA_INICIO", "JANELA_INICIO_FONTE",
    "JANELA_FIM", "JANELA_FIM_FONTE", "PREP_DT_INICIO", "PREP_DT_FIM",
    "PREP_DIAS_ATE_PLANTIO", "PREP_OPERACOES", "CORRECAO", "ROTACAO",
    "N_DESSECACOES", "DT_PLANTIO_FIM", "FRENTE", "SISTEMA", "MUDA_T_HA",
    "MUDA_ESTAGIO", "MUDA_ESTAGIOS", "MUDA_TCH_ORIGEM", "MUDA_ORIGENS",
    "MUDA_N_AVALIACOES", "MUDA_ADER_COMPRIMENTO", "MUDA_ADER_UMA_GEMA",
    "MUDA_GEMAS_DANIF_PCT", "PLANT_N_AVALIACOES", "PLANT_GEMAS_AMOSTRA",
    "PLANT_T_HA_MEDIDA", "PLANT_ADER_VAO", "PLANT_ADER_SULCO",
    "PLANT_ADER_COBRICAO", "SULCO_PRODUTOS", "HERB_DIAS_APOS_PLANTIO",
    "HERB_PRODUTOS", "DATA_CARGA",
]
CAMPOS_EVENTO = ["CHAVESIG", "DATA", "DIAS_DO_PLANTIO", "FASE", "GRUPO",
                 "OPERACAO", "AREA_HA", "INSUMOS"]

TRACO = "&mdash;"

# palavras de classe que nao ajudam a reconhecer o produto na etiqueta
CLASSE_PRODUTO = re.compile(
    r"^(INSETICIDA|HERBICIDA|NEMATICIDA|FUNGICIDA|FERTILIZANTE|INOCULANTE|"
    r"ADJUVANTE|REGULADOR|CRESC|ADITIVO|AGRICOLA|CORRETIVO|LIQ|GRAN|SOL|PO|"
    r"ORGAN|INORG|FAR|FARE)\s+")


# ---------------------------------------------------------------------------
# formatacao
# ---------------------------------------------------------------------------


def esc(v):
    return html.escape(str(v)) if v not in (None, "") else TRACO


def num(v, casas=1, sufixo=""):
    if v is None or v == "":
        return TRACO
    try:
        v = float(v)
    except (TypeError, ValueError):
        return esc(v)
    return (("%%.%df" % casas) % v).replace(".", ",") + sufixo


def dmy(v, ano=True):
    if not v or not hasattr(v, "strftime"):
        return TRACO
    return v.strftime("%d/%m/%y" if ano else "%d/%m")


def como_data(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    texto = str(v or "").strip()
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y %I:%M:%S %p",
                    "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def falha(r):
    """Percentual do talhao para ordenar: o SQL pode devolver texto ou nulo."""
    try:
        return float(r.get("FALHA_PCT"))
    except (TypeError, ValueError):
        return -1.0


def produto_curto(texto):
    """'INSETICIDA FIPRONIL 800G/KG 0,5 KG/ha' -> ('FIPRONIL 800G/KG',
    '0,5 KG/ha'). A dose fica para a dica, a etiqueta mostra o produto."""
    texto = texto.strip()
    m = re.match(r"^(.*?)\s+(\d[\d,.]*\s+\S+/ha)$", texto)
    nome, dose = (m.group(1), m.group(2)) if m else (texto, "")
    curto = nome
    while CLASSE_PRODUTO.match(curto):
        curto = CLASSE_PRODUTO.sub("", curto, count=1)
    return (curto or nome)[:30], dose


def etiquetas(texto, classe=""):
    itens = [i for i in (texto or "").split("; ") if i.strip()]
    if not itens:
        return "<span class='mini'>nenhum apontado</span>"
    saida = ""
    for item in itens[:MAX_ETIQUETAS]:
        curto, _ = produto_curto(item)
        saida += "<span class='chip %s' title='%s'>%s</span>" % (
            classe, esc(item), esc(curto))
    if len(itens) > MAX_ETIQUETAS:
        saida += "<span class='chip mais'>+%d</span>" % (len(itens) - MAX_ETIQUETAS)
    return saida


def medidor(rotulo, valor):
    """Barra de 0 a 100% para aderencia (fracao 0-1). Sem cor de semaforo: o
    padrao de cada indicador e da area de qualidade, nao deste relatorio."""
    if valor is None:
        return ("<div class='med'><span>%s</span><div class='trilho'></div>"
                "<b class='mini'>sem dado</b></div>" % rotulo)
    p = max(0.0, min(100.0, 100.0 * float(valor)))
    return ("<div class='med'><span>%s</span><div class='trilho'>"
            "<div class='enche' style='width:%.0f%%'></div></div><b>%.0f%%</b></div>"
            % (rotulo, p, p))


# ---------------------------------------------------------------------------
# leitura
# ---------------------------------------------------------------------------


def ler(chaves):
    """({chavesig: contexto}, {chavesig: [eventos]}) - vazio sem as tabelas."""
    import arcpy

    if not chaves or not arcpy.Exists(TB_CONTEXTO):
        return {}, {}
    lista = ", ".join("'%s'" % c for c in sorted(chaves))
    onde = "CHAVESIG IN (%s)" % lista
    contextos = {}
    with arcpy.da.SearchCursor(TB_CONTEXTO, CAMPOS_CONTEXTO, onde) as cur:
        for linha in cur:
            d = dict(zip(CAMPOS_CONTEXTO, linha))
            contextos[d["CHAVESIG"].strip()] = d
    eventos = {}
    if arcpy.Exists(TB_EVENTOS):
        with arcpy.da.SearchCursor(TB_EVENTOS, CAMPOS_EVENTO, onde,
                                   sql_clause=(None, "ORDER BY CHAVESIG, DATA")) as cur:
            for linha in cur:
                d = dict(zip(CAMPOS_EVENTO, linha))
                eventos.setdefault(d["CHAVESIG"].strip(), []).append(d)
    return contextos, eventos


# ---------------------------------------------------------------------------
# linha do tempo em faixas
# ---------------------------------------------------------------------------


def escala(contextos, eventos, registros):
    """(dia_min, dia_max) comum a todos os cartoes, em dias do plantio,
    arredondado para multiplos de 30."""
    menor, maior = 0, 30
    for r in registros:
        c = contextos.get(r["CHAVESIG"])
        if not c:
            continue
        dias = [e["DIAS_DO_PLANTIO"] for e in eventos.get(r["CHAVESIG"], [])
                if e["GRUPO"] in {g for g, _, _ in FAIXAS}]
        voo = dias_voo(r, c)
        if voo is not None:
            dias.append(voo)
        if dias:
            menor, maior = min(menor, min(dias)), max(maior, max(dias))
    menor = max(menor, -DIAS_ANTES_NO_GRAFICO)
    return -30 * ((-menor + 29) // 30), 30 * ((maior + 29) // 30)


def dias_voo(r, c):
    voo = como_data(r.get("DT_VOO"))
    plantio = como_data(c["DT_PLANTIO"])
    if voo and plantio and voo >= plantio:
        return (voo - plantio).days
    return None


def faixas_usadas(eventos, ordem):
    """So as faixas com alguma operacao na fazenda - as mesmas em todos os
    cartoes, para que a mesma altura seja sempre o mesmo grupo."""
    grupos = {e["GRUPO"] for r in ordem for e in eventos.get(r["CHAVESIG"], [])}
    return [f for f in FAIXAS if f[0] in grupos] or FAIXAS[:1]


def svg_linha_do_tempo(r, c, eventos, dmin, dmax, faixas):
    altura = EIXO + len(faixas) * (FAIXA + GAP) + 4
    util = LARG - ROT - MARGEM_DIR

    def x(dia):
        dia = max(dmin, min(dmax, dia))
        return ROT + util * (dia - dmin) / float(dmax - dmin)

    partes = []
    # grade de 30 em 30 dias e rotulos do eixo
    for dia in range(dmin, dmax + 1, 30):
        partes.append("<line x1='%.1f' x2='%.1f' y1='%d' y2='%d' stroke='%s'/>"
                      % (x(dia), x(dia), EIXO - 3, altura - 4, GRADE))
        rot = "plantio" if dia == 0 else "%+d" % dia
        partes.append("<text x='%.1f' y='%d' text-anchor='middle' class='ex'>%s</text>"
                      % (x(dia), EIXO - 6, rot))
    # faixas
    for i, (grupo, rotulo, cor) in enumerate(faixas):
        y = EIXO + i * (FAIXA + GAP)
        partes.append("<text x='0' y='%d' class='fx'>%s</text>" % (y + FAIXA - 3, rotulo))
        partes.append("<rect x='%d' y='%d' width='%d' height='%d' rx='2' fill='#F4F7F8'/>"
                      % (ROT, y, util, FAIXA))
    # marcas: uma por dia e grupo; fora da escala vira seta na borda
    vistos = {}
    for e in eventos:
        idx = next((i for i, f in enumerate(faixas) if f[0] == e["GRUPO"]), None)
        if idx is None:
            continue
        chave = (idx, e["DIAS_DO_PLANTIO"])
        vistos.setdefault(chave, []).append(e)
    for (idx, dia), evs in sorted(vistos.items()):
        cor = faixas[idx][2]
        y = EIXO + idx * (FAIXA + GAP) + FAIXA / 2.0
        dica = "; ".join("%s %s%s" % (dmy(como_data(ev["DATA"])), ev["OPERACAO"],
                                       (" - " + ev["INSUMOS"]) if ev["INSUMOS"] else "")
                         for ev in evs)
        if dia < dmin:
            partes.append("<path d='M%.1f %.1f l6 -4 v8 z' fill='%s'><title>%s</title></path>"
                          % (ROT + 1, y, cor, esc(dica)))
            continue
        partes.append("<circle cx='%.1f' cy='%.1f' r='4.5' fill='%s' stroke='%s' "
                      "stroke-width='1.5'><title>%s</title></circle>"
                      % (x(dia), y, cor, SUPERFICIE, esc(dica)))
    # plantio e voo atravessam as faixas
    partes.append("<line x1='%.1f' x2='%.1f' y1='%d' y2='%d' stroke='%s' stroke-width='1.5'/>"
                  % (x(0), x(0), EIXO - 3, altura - 2, TINTA))
    voo = dias_voo(r, c)
    if voo is not None:
        partes.append("<line x1='%.1f' x2='%.1f' y1='%d' y2='%d' stroke='%s' "
                      "stroke-width='1.5' stroke-dasharray='3 2'/>"
                      % (x(voo), x(voo), EIXO - 3, altura - 2, TINTA))
        perto_da_borda = x(voo) > LARG - 60
        partes.append("<text x='%.1f' y='%d' text-anchor='%s' class='ex voo'>voo D+%d</text>"
                      % (x(voo) + (-3 if perto_da_borda else 3), altura + 1,
                         "end" if perto_da_borda else "start", voo))
    return ("<svg class='lt' viewBox='0 0 %d %d' role='img' aria-label='Linha do tempo "
            "do talhao %s'>%s</svg>" % (LARG, altura + 4, esc(r["TALHAO"]), "".join(partes)))


# ---------------------------------------------------------------------------
# cartao
# ---------------------------------------------------------------------------

CLASSE_STATUS = {"Dentro da meta": "t-ok", "Atencao": "t-at", "Critico": "t-cr"}


def bloco_muda(c):
    estagios = c["MUDA_ESTAGIOS"] or ""
    linhas = ("<div class='kv'><span>Estagio</span><b>%s</b></div>"
              "<div class='kv'><span>Muda apontada</span><b>%s t/ha</b></div>"
              "<div class='kv'><span>TCH da origem</span><b>%s</b></div>"
              % (esc(c["MUDA_ESTAGIO"]), num(c["MUDA_T_HA"]), num(c["MUDA_TCH_ORIGEM"], 0)))
    if estagios and ";" in estagios:
        linhas += "<div class='mini'>%s</div>" % esc(estagios)
    if c["MUDA_N_AVALIACOES"]:
        linhas += (medidor("Comprimento do rebolo", c["MUDA_ADER_COMPRIMENTO"])
                   + medidor("Rebolo com 1 gema", c["MUDA_ADER_UMA_GEMA"])
                   + "<div class='mini'>gemas danificadas %s &middot; %d avaliacao(oes) do "
                     "corte</div>" % (num(c["MUDA_GEMAS_DANIF_PCT"], 1, "%"),
                                      c["MUDA_N_AVALIACOES"]))
    else:
        linhas += "<div class='mini sem'>corte da muda sem avaliacao de qualidade</div>"
    return linhas


def bloco_plantio(c):
    linhas = ("<div class='kv'><span>Frente</span><b>%s</b></div>"
              "<div class='kv'><span>Sistema</span><b>%s</b></div>"
              % (esc(c["FRENTE"]), esc(c["SISTEMA"])))
    if c["PLANT_N_AVALIACOES"]:
        linhas += ("<div class='kv'><span>Gemas na amostra</span><b>%s</b></div>"
                   "<div class='kv'><span>Muda medida</span><b>%s t/ha</b></div>"
                   % (num(c["PLANT_GEMAS_AMOSTRA"], 0), num(c["PLANT_T_HA_MEDIDA"])))
        linhas += (medidor("Vao sem muda", c["PLANT_ADER_VAO"])
                   + medidor("Profundidade do sulco", c["PLANT_ADER_SULCO"])
                   + medidor("Cobricao", c["PLANT_ADER_COBRICAO"]))
    else:
        linhas += "<div class='mini sem'>plantio sem avaliacao de qualidade</div>"
    return linhas


def correcao_curta(texto):
    """'T - APL CALCARIO 2,0T: CORRETIVO ... 2 TON/ha (16/02/26); ...' ->
    so os produtos, para as etiquetas."""
    produtos = []
    for parte in (texto or "").split(" ("):
        if ": " in parte:
            produtos.extend(parte.split(": ", 1)[1].split("; "))
        else:
            nome = parte.split(")")[-1].strip("; ").strip()
            if nome:
                produtos.append(nome)
    return "; ".join(p for p in produtos if p and not re.match(r"^\d\d/\d\d/\d\d", p))


def bloco_miniatura(miniatura):
    """Recorte do ortomosaico no talhao (PDF de falhas da Bem Agro)."""
    if not miniatura:
        return ("<div class='c-col'><div class='c-tit'>Imagem do voo</div>"
                "<div class='mini sem'>sem imagem da Bem Agro</div></div>")
    nome, voo = miniatura
    return ("<div class='c-col'><div class='c-tit'>Imagem do voo</div>"
            "<img class='mini-orto' src='%s' alt='Ortomosaico do talhao'>"
            "<div class='mini'>voo de %s &middot; falhas pela Bem Agro</div></div>"
            % (esc(nome), dmy(como_data(voo))))


def cartao(r, c, eventos, dmin, dmax, faixas, miniatura=None):
    status = r.get("STATUS_META") or ""
    herb = c["HERB_DIAS_APOS_PLANTIO"]
    if c["JANELA_INICIO_FONTE"] == "COLHEITA":
        inicio = "colheita anterior em %s" % dmy(
            como_data(c["JANELA_INICIO"]) - datetime.timedelta(days=1))
    else:
        inicio = "colheita anterior nao encontrada no PIMS"
    prep = (("preparo ate D-%s" % c["PREP_DIAS_ATE_PLANTIO"]) if c["PREP_DT_FIM"]
            else "sem preparo do solo apontado")
    return """
    <div class="cartao">
      <div class="c-cab">
        <div><b class="c-tal">Talhao %s</b>
          <span class="mini">plantio %s &middot; %s</span></div>
        <div class="c-dir"><span class="c-falha">%s</span><span class="tag %s">%s</span></div>
      </div>
      %s
      <div class="c-corpo">
        <div class="c-col"><div class="c-tit">Muda</div>%s</div>
        <div class="c-col"><div class="c-tit">Plantio</div>%s</div>
        %s
      </div>
      <div class="c-prod">
        <div class="pr"><span class="pr-r">Correcao</span><div>%s</div></div>
        <div class="pr"><span class="pr-r">Sulco</span><div>%s</div></div>
        <div class="pr"><span class="pr-r">Herbicida%s</span><div>%s</div></div>
      </div>
      <div class="mini c-rod">Muda de %s &middot; %s</div>
    </div>""" % (
        esc(r["TALHAO"]), dmy(como_data(c["DT_PLANTIO"])), prep,
        num(r.get("FALHA_PCT"), 1, "%"), CLASSE_STATUS.get(status, "t-na"), esc(status),
        svg_linha_do_tempo(r, c, eventos, dmin, dmax, faixas),
        bloco_muda(c), bloco_plantio(c), bloco_miniatura(miniatura),
        etiquetas(correcao_curta(c["CORRECAO"]), "ch-cor"),
        etiquetas(c["SULCO_PRODUTOS"], "ch-sul"),
        (" D+%d" % herb) if herb is not None else "",
        etiquetas(c["HERB_PRODUTOS"], "ch-her") if herb is not None
        else "<span class='mini'>nenhum apontado</span>",
        esc(c["MUDA_ORIGENS"]), inicio)


def legenda(faixas):
    itens = "".join("<span class='lg'><i style='background:%s'></i>%s</span>" % (cor, rot)
                    for _, rot, cor in faixas)
    return ("<div class='legenda'>%s<span class='lg'><i class='ln'></i>plantio</span>"
            "<span class='lg'><i class='ln tr'></i>voo de falhas</span></div>" % itens)


def bloco(registros, miniaturas=None):
    """HTML do corpo da pagina. Nunca levanta erro: o contexto e acessorio."""
    try:
        contextos, eventos = ler({r["CHAVESIG"] for r in registros})
    except Exception as erro:  # o relatorio sai mesmo sem o contexto
        print("  AVISO: contexto agronomico nao lido (%s)" % erro)
        contextos, eventos = {}, {}
    if not contextos:
        return ("<div class='vazio'>Contexto agronomico nao carregado para estes "
                "talhoes. Rode o carga_contexto_agronomico.py.</div>")
    ordem = [r for r in sorted(registros, key=lambda r: -falha(r))
             if r["CHAVESIG"] in contextos]
    dmin, dmax = escala(contextos, eventos, ordem)
    faixas = faixas_usadas(eventos, ordem)
    miniaturas = miniaturas or {}
    cartoes = "".join(cartao(r, contextos[r["CHAVESIG"]], eventos.get(r["CHAVESIG"], []),
                             dmin, dmax, faixas, miniaturas.get(r["CHAVESIG"]))
                      for r in ordem[:MAX_CARTOES])
    resto = ordem[MAX_CARTOES:]
    nota_resto = ""
    if resto:
        nota_resto = ("<p class='mini'>Sem cartao, por terem falha menor: talhoes %s.</p>"
                      % ", ".join("%s (%s)" % (esc(r["TALHAO"]), num(r.get("FALHA_PCT"), 1, "%"))
                                  for r in resto))
    sem = [r for r in registros if r["CHAVESIG"] not in contextos]
    if sem:
        nota_resto += ("<p class='mini'>Sem registro no PIMS: talhoes %s.</p>"
                       % ", ".join(esc(r["TALHAO"]) for r in sem))
    carga = max((c["DATA_CARGA"] for c in contextos.values() if c["DATA_CARGA"]),
                default=None)
    return """
    <div class="topo-ctx">
      <p class="mini" style="max-width:150mm">Cada ponto e uma operacao apontada no PIMS,
        em dias antes e depois do plantio, na mesma escala para todos os talhoes.
        Conservacao (terraco, carreador) e logistica ficam de fora. Passe o mouse no
        ponto ou na etiqueta para ver data, produto e dose. Medidores: %% das
        amostras dentro do padrao. Qualidade da muda: avaliacao do corte no talhao de
        origem ate %d dias antes do plantio. Carregado em %s.</p>
      %s
    </div>
    <div class="cartoes">%s</div>
    %s""" % (DIAS_QUALIDADE_MUDA, dmy(carga), legenda(faixas), cartoes, nota_resto)


CSS = """
.topo-ctx{display:flex;justify-content:space-between;align-items:flex-end;gap:14px;margin-bottom:10px}
.mini{font-size:8.5px;color:#6B7378}
.mini.sem{margin:4px 0;font-style:italic}
.legenda{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:9px;color:#2F3336;max-width:120mm;justify-content:flex-end}
.lg i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:-1px}
.lg i.ln{width:2px;height:11px;border-radius:0;background:#2F3336}
.lg i.ln.tr{background:repeating-linear-gradient(#2F3336 0 3px,transparent 3px 5px)}
.cartoes{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.cartao{border:1px solid #D8DEE2;border-radius:4px;padding:8px 10px;break-inside:avoid;page-break-inside:avoid}
.c-cab{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px;gap:8px}
.c-tal{font-size:12px;color:#22475A;margin-right:6px}
.c-dir{display:flex;align-items:center;gap:6px;white-space:nowrap}
.c-falha{font-size:15px;font-weight:bold;color:#2F3336}
svg.lt{width:100%;height:auto;display:block;margin:2px 0 6px}
svg.lt text{font-family:Tahoma,Verdana,sans-serif}
svg.lt .ex{font-size:8px;fill:#6B7378}
svg.lt .voo{fill:#2F3336}
svg.lt .fx{font-size:8.5px;fill:#2F3336}
.c-corpo{display:grid;grid-template-columns:1fr 1fr 0.95fr;gap:12px;border-top:1px solid #EDF1F3;padding-top:6px}
img.mini-orto{width:100%;max-height:40mm;object-fit:contain;display:block;border:1px solid #E1E7EB;border-radius:3px;background:#fff;margin-bottom:2px}
.c-prod{border-top:1px solid #EDF1F3;margin-top:6px;padding-top:5px}
.pr{display:grid;grid-template-columns:22mm 1fr;gap:4px;align-items:start;margin-bottom:2px}
.pr-r{font-size:8.5px;letter-spacing:.5px;text-transform:uppercase;color:#33657F;font-weight:bold;padding-top:2px}
.c-tit{font-size:8.5px;letter-spacing:1px;text-transform:uppercase;color:#33657F;font-weight:bold;margin:3px 0 3px}
.kv{display:flex;justify-content:space-between;font-size:9.5px;line-height:1.5}
.kv span{color:#6B7378}
.med{display:grid;grid-template-columns:1fr 40px 28px;align-items:center;gap:5px;font-size:8.5px;color:#6B7378;margin-top:2px;white-space:nowrap}
.med b{font-size:9px;color:#2F3336;text-align:right}
.trilho{height:5px;background:#EDF1F3;border-radius:3px;overflow:hidden}
.enche{height:5px;background:#33657F;border-radius:3px}
.chip{display:inline-block;font-size:8.5px;line-height:1.3;padding:1px 6px;margin:0 3px 3px 0;border-radius:8px;background:#F1F4F6;color:#2F3336;border:1px solid #E1E7EB}
.chip i{font-style:normal;color:#6B7378;margin-left:4px}
.chip.mais{background:#fff;color:#6B7378}
.c-rod{border-top:1px solid #EDF1F3;margin-top:5px;padding-top:4px}
"""
