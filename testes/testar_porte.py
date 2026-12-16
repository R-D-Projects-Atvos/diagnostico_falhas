# -*- coding: utf-8 -*-
"""
Testes da pagina de avaliacao de porte: quais avaliacoes entram, qual
liberou o voo, o corte e o nome da foto no cache. Nenhum toca no banco nem
no Portal.

Uso: propy -u testes\\testar_porte.py
"""

import datetime
import os
import shutil
import sys
import tempfile

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, os.path.join(RAIZ, "carga"))
sys.path.insert(0, os.path.join(RAIZ, "relatorio"))
import bloco_porte as bp  # noqa: E402
import carga_fotos_porte as cf  # noqa: E402

falhas = []


def confere(nome, condicao):
    print("  %-4s %s" % ("ok" if condicao else "FALHA", nome))
    if not condicao:
        falhas.append(nome)


d = datetime.date
dt = datetime.datetime

print("nome da foto e anexo")
gid = "{F3343236-3080-4A91-9E41-274357C77653}"
confere("carga e relatorio dao o mesmo nome", cf.nome_do_arquivo(gid) == bp.nome_do_arquivo(gid)
        == "F3343236-3080-4A91-9E41-274357C77653.jpg")
confere("id vazio nao vira arquivo", bp.nome_do_arquivo(None) is None)
confere("prefere a foto da pergunta", cf.escolher_anexo([
    {"id": 1, "contentType": "image/jpeg", "keywords": ""},
    {"id": 2, "contentType": "image/jpeg", "keywords": "foto_campo"}]) == 2)
confere("anexo que nao e imagem fica de fora",
        cf.escolher_anexo([{"id": 1, "contentType": "application/pdf"}]) is None)

print("quais avaliacoes entram")
regs = [
    {"CHAVESIG": "31042300070001", "SETOR": "0007", "TALHAO": "1", "DT_PLANTIO": d(2026, 4, 1), "DT_VOO": dt(2026, 11, 9, 10)},
    {"CHAVESIG": "31042300070002", "SETOR": "0007", "TALHAO": "2", "DT_PLANTIO": d(2026, 4, 1), "DT_VOO": dt(2026, 11, 9, 10)},
    {"CHAVESIG": "31042300060001", "SETOR": "0006", "TALHAO": "1", "DT_PLANTIO": d(2026, 4, 1), "DT_VOO": None},
]


def linha(id_av, chave, data, apto, obs=None, retorno=None):
    return {"ID_AVALIACAO": id_av, "CHAVESIG": chave, "DT_AVALIACAO": data, "PILOTO": "Elton",
            "PORTE_ADEQUADO": "sim" if apto else "nao", "OBS_CAMPO": obs, "PREVISAO_RETORNO": retorno}


linhas = [
    linha("A", "31042300070001", dt(2026, 10, 8), False, "Aguardando", dt(2026, 10, 22)),
    linha("A", "31042300070002", dt(2026, 10, 8), False, "Aguardando", dt(2026, 10, 22)),
    linha("B", "31042300070001", dt(2026, 10, 27), True),
    linha("B", "31042300070002", dt(2026, 10, 27), True),
    linha("C", "31042300070001", dt(2026, 11, 20), True),     # depois do voo
    linha("D", "31042300070002", dt(2025, 12, 1), True),      # antes do plantio
    linha("E", "31042300060001", dt(2026, 9, 9), True),       # talhao sem voo
    linha("F", "31042300070002", dt(2026, 10, 20), True),     # aprovada, mas nao a ultima
]
avals = bp.selecionar(regs, linhas, {"A": 2, "B": 5, "E": 1, "F": 1})
ids = [a["ID"] for a in avals]
confere("fora da janela do plantio ao voo saem", ids == ["E", "A", "F", "B"])
por_id = {a["ID"]: a for a in avals}
confere("liberou o voo = ultima aprovada antes dele", por_id["B"]["LIBEROU"] and not por_id["F"]["LIBEROU"])
confere("talhao sem voo nao marca liberou", not por_id["E"]["LIBEROU"])
confere("talhao 1 do setor 6 nao se confunde com o do 7", por_id["E"]["TALHOES"] == [("0006", "1")])
confere("dias ate o voo", por_id["B"]["DIAS_ATE_VOO"] == 13 and por_id["E"]["DIAS_ATE_VOO"] is None)
confere("talhoes de fora do relatorio contados", por_id["B"]["FORA"] == 3 and por_id["A"]["FORA"] == 0)
confere("nao apto traz retorno e observacao", por_id["A"]["RETORNO"] == d(2026, 10, 22) and por_id["A"]["OBS"] == "Aguardando")
confere("texto com setores", bp.texto_talhoes([("0007", "1"), ("0007", "2")], True) == "<b>1, 2</b> (setor 7)")
confere("texto sem setores", bp.texto_talhoes([("0007", "1")], False) == "<b>1</b>")

print("corte em seis cartoes")
muitas = [{"ID": str(i), "DATA": d(2026, 9, i + 1), "LIBEROU": i == 0} for i in range(9)]
ficam, ocultas = bp.cortar(muitas, 6)
confere("fica a que liberou mesmo sendo a mais antiga", ficam[0]["ID"] == "0" and ocultas == 3)
confere("depois as mais recentes, em ordem de data", [a["ID"] for a in ficam] == ["0", "4", "5", "6", "7", "8"])

print("pagina")
tmp = tempfile.mkdtemp()
try:
    fotos = os.path.join(tmp, "fotos")
    os.makedirs(fotos)
    open(os.path.join(fotos, bp.nome_do_arquivo("B")), "wb").write(b"jpg")
    html = bp.bloco(regs, tmp, leitor=lambda c: (linhas, {}), pasta_fotos=fotos)
    confere("foto copiada para a pasta do relatorio", os.path.isfile(os.path.join(tmp, "porte_4.jpg")))
    confere("cartao sem foto avisa", html.count("sem foto no cache") == 3)
    confere("sem avaliacao a pagina sai", bp.bloco(regs, tmp, leitor=lambda c: ([], {})) == "")

    def quebra(c):
        raise RuntimeError("sem banco")
    confere("sem banco a pagina sai e nada quebra", bp.bloco(regs, tmp, leitor=quebra) == "")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
if falhas:
    print("%d FALHA(S): %s" % (len(falhas), "; ".join(falhas)))
    sys.exit(1)
print("tudo certo")
