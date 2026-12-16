# -*- coding: utf-8 -*-
"""
Testes do ortomosaico no relatorio: chave a partir do nome do projeto da Bem
Agro, escolha do voo por talhao e da imagem da area. Nenhum toca no banco
nem baixa PDF.

Uso: propy -u testes\\testar_ortomosaico.py
"""

import datetime
import os
import shutil
import sys
import tempfile

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, os.path.join(RAIZ, "carga"))
sys.path.insert(0, os.path.join(RAIZ, "relatorio"))
import carga_ortomosaicos as co  # noqa: E402
import ortomosaico  # noqa: E402

falhas = []


def confere(nome, condicao):
    print("  %-4s %s" % ("ok" if condicao else "FALHA", nome))
    if not condicao:
        falhas.append(nome)


d = datetime.date

print("chave e data a partir do nome do projeto")
confere("projeto ENCERRADO com espaco",
        co.chave_do_projeto("Falhas_410237_0001_111226_ ENCERRADO", "43")
        == ("41023700010043", d(2026, 12, 11)))
confere("projeto com unidade na frente",
        co.chave_do_projeto("Falhas_120115_120217_0001_261026_ENCERRADO", " 5 ")
        == ("12021700010005", d(2026, 10, 26)))
confere("data com ano de 4 digitos",
        co.chave_do_projeto("Falhas_410237_0002_11122026", "7")[1] == d(2026, 12, 11))
confere("talhao nao numerico", co.chave_do_projeto("Falhas_410237_0001_111226", "A1") == (None, None))
confere("projeto sem padrao", co.chave_do_projeto("Teste qualquer", "1") == (None, None))
confere("talhao com mais de 4 digitos", co.chave_do_projeto("Falhas_410237_0001_111226", "12345") == (None, None))
confere("data invalida vira None", co.data_do_projeto("991399") is None)

print("escolha do voo por talhao")
linhas = [
    (1, "Falhas_410237_0001_011026", "43", "2026-10-05 10:00:00", "u1", "a1"),
    (2, "Falhas_410237_0001_111226", "43", "2026-12-12", "u2", "a2"),
    (3, "Falhas_410237_0001_111226", "44", None, None, None),       # sem PDF
    (4, "Falhas_410237_0001_111226", "45", None, None, "a4"),       # so area
    (5, "Falhas_999999_0001_111226", "1", None, "u5", "a5"),        # fora do relatorio
]
chaves = {"41023700010043", "41023700010044", "41023700010045"}
esc = co.escolher(linhas, chaves)
confere("fica o voo mais recente", esc["41023700010043"]["PROCESSING_ID"] == 2)
confere("talhao sem PDF fica de fora", "41023700010044" not in esc)
confere("talhao so com a area entra", esc["41023700010045"]["URL_AREA"] == "a4")
confere("talhao fora da Status_Report fica de fora", len(esc) == 2)
empate = co.escolher([(7, "Falhas_410237_0001_111226", "43", "2026-12-12", "u", "a"),
                      (8, "Falhas_410237_0001_111226", "43", "2026-12-14", "u", "a")], chaves)
confere("mesmo voo: desempata pela conclusao", empate["41023700010043"]["PROCESSING_ID"] == 8)

print("imagem da area e copia para a pasta do relatorio")
tmp = tempfile.mkdtemp()
try:
    def arq(nome):
        caminho = os.path.join(tmp, nome)
        open(caminho, "wb").write(b"jpg")
        return caminho

    area_a, area_b, t1 = arq("a.jpg"), arq("b.jpg"), arq("t1.jpg")
    base = {
        "C1": {"PROCESSING_ID": 10, "DATA_VOO": d(2026, 10, 1), "ARQ_AREA": area_a, "ARQ_TALHAO": t1, "PROJETO": "P10"},
        "C2": {"PROCESSING_ID": 10, "DATA_VOO": d(2026, 10, 1), "ARQ_AREA": area_a, "ARQ_TALHAO": None, "PROJETO": "P10"},
        "C3": {"PROCESSING_ID": 20, "DATA_VOO": d(2026, 12, 1), "ARQ_AREA": area_b, "ARQ_TALHAO": None, "PROJETO": "P20"},
    }
    ref, cobertos, total = ortomosaico.area_principal(base)
    confere("area = processamento com mais talhoes", ref["PROCESSING_ID"] == 10 and cobertos == 2 and total == 3)
    empate = {k: v for k, v in base.items() if k != "C2"}
    confere("empate: voo mais recente", ortomosaico.area_principal(empate)[0]["PROCESSING_ID"] == 20)
    sumido = {"C1": dict(base["C1"], ARQ_AREA=os.path.join(tmp, "nao_existe.jpg"))}
    confere("arquivo sumido do cache nao vira area", ortomosaico.area_principal(sumido)[0] is None)

    destino = os.path.join(tmp, "relatorio")
    os.makedirs(destino)
    regs = [{"CHAVESIG": "C1"}, {"CHAVESIG": "C2"}, {"CHAVESIG": "C3"}, {"CHAVESIG": "C4"}]
    orto = ortomosaico.preparar(regs, destino, leitor=lambda chaves: base)
    confere("area copiada", orto["area"] == "orto_area.jpg" and os.path.isfile(os.path.join(destino, "orto_area.jpg")))
    confere("miniatura so de quem tem imagem", set(orto["talhoes"]) == {"C1"})
    confere("legenda conta os talhoes de fora", "2 talhao(oes)" in orto["legenda_area"])

    def quebra(chaves):
        raise RuntimeError("sem banco")
    vazio = ortomosaico.preparar(regs, destino, leitor=quebra)
    confere("sem banco o relatorio sai sem imagem", vazio["area"] is None and vazio["talhoes"] == {})
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
if falhas:
    print("%d FALHA(S): %s" % (len(falhas), "; ".join(falhas)))
    sys.exit(1)
print("tudo certo")
