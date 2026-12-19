"""Testes de scripts/preparar_taco.py.

Parte frágil: a planilha da TACO tem cabeçalho em 3 linhas, linhas de grupo,
cabeçalhos repetidos no meio e marcadores no lugar de números ('Tr', 'NA', '*',
célula vazia). Um erro aqui muda os dados de todos os exercícios sem quebrar
nada visível. Os testes usam dados sintéticos; a base versionada só é lida.
"""
import csv
import json
import re
import sqlite3
from pathlib import Path

import openpyxl
import pytest

import preparar_taco as pt

RAIZ = Path(__file__).resolve().parent.parent
COLUNAS = list(pt.COLUNAS)


# ---------- leitura das três saídas ----------

def ler_csv(caminho):
    with open(caminho, encoding="utf-8", newline="") as f:
        linhas = list(csv.reader(f))
    assert linhas[0] == COLUNAS

    def converter(i, valor):
        if i == 0:
            return int(valor)
        if i == 1:
            return valor
        return None if valor == "" else float(valor)

    return [[converter(i, v) for i, v in enumerate(linha)] for linha in linhas[1:]]


def ler_sqlite(caminho):
    con = sqlite3.connect(Path(caminho).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        sql = f"SELECT {', '.join(COLUNAS)} FROM alimentos ORDER BY id"
        return [list(linha) for linha in con.execute(sql)]
    finally:
        con.close()


def ler_js(caminho):
    texto = Path(caminho).read_text(encoding="utf-8")
    achado = re.search(r"window\.TACO = \{colunas: (\[.*?\]), linhas: (\[.*\])\};\s*$", texto, re.S)
    assert achado, "formato inesperado do arquivo JS"
    return json.loads(achado.group(1)), json.loads(achado.group(2))


# ---------- limpar_valor: marcadores especiais da TACO ----------

@pytest.mark.parametrize("bruto", ["Tr", "tr", " Tr ", "TR"])
def test_traco_vira_zero(bruto):
    assert pt.limpar_valor(bruto) == 0.0


@pytest.mark.parametrize("bruto", [None, "", "   ", "NA", " NA ", "*", "-"])
def test_marcadores_sem_valor_viram_null(bruto):
    assert pt.limpar_valor(bruto) is None


@pytest.mark.parametrize("bruto, esperado", [
    (12, 12.0),
    (123.53489250000001, 123.53),  # ruído de ponto flutuante da planilha
    ("12,5", 12.5),                # número gravado como texto, com vírgula
    (" 3.14159 ", 3.14),
])
def test_numeros_ficam_com_2_casas(bruto, esperado):
    assert pt.limpar_valor(bruto) == esperado


@pytest.mark.parametrize("bruto", ["n/d", "1.234,5", "12 mg"])
def test_marcador_desconhecido_interrompe_com_mensagem(bruto):
    # melhor parar com mensagem clara do que gravar um valor errado
    with pytest.raises(SystemExit, match="Valor inesperado"):
        pt.limpar_valor(bruto)


# ---------- cabeçalho em 3 linhas ----------

def cabecalho_sintetico():
    """Como na planilha: rótulos quebrados em linhas, hífen de quebra e número repetido."""
    return [
        (None, None, None, "Carbo-", None, None, None, None),
        ("Número do", None, "Energia", "idrato", "Número do", "Proteína", "Lipídeos", "Sódio"),
        ("Alimento", "Descrição dos alimentos", "(kcal)", "(g)", "Alimento", "(g)", "(g)", "(mg)"),
    ]


def test_normalizar_junta_partes_tira_acento_e_hifen():
    assert pt.normalizar(("Carbo-", "idrato", "(g)")) == "carboidrato (g)"
    assert pt.normalizar((None, "Número do", "Alimento")) == "numero do alimento"
    assert pt.normalizar(("  Sódio ", "", "(mg)")) == "sodio (mg)"


def test_colunas_localizadas_pelo_texto_e_primeiro_numero_do_alimento():
    assert pt.mapear_colunas(cabecalho_sintetico()) == {
        "id": 0, "descricao": 1, "energia_kcal": 2, "proteina_g": 5,
        "lipideos_g": 6, "carboidrato_g": 3, "sodio_mg": 7,
    }


def test_coluna_ausente_interrompe_com_mensagem():
    sem_sodio = [linha[:-1] for linha in cabecalho_sintetico()]
    with pytest.raises(SystemExit, match="sodio"):
        pt.mapear_colunas(sem_sodio)


# ---------- ler_taco com planilha sintética ----------

def test_ler_taco_limpa_valores_e_pula_o_que_nao_e_alimento(tmp_path, capsys):
    planilha = tmp_path / "taco_sintetica.xlsx"
    wb = openpyxl.Workbook()
    aba = wb.active
    for linha in cabecalho_sintetico():
        aba.append(list(linha))
    for linha in [
        ("Grupo de teste", None, None, None, None, None, None, None),       # linha de grupo
        (1, "Item  A,\n cru", 100.004, 10.5, 1, "Tr", "NA", "*"),
        *cabecalho_sintetico()[1:],                                         # cabeçalho repetido
        (2, "Item B, cozido", "*", -0.03, 2, 3, None, "Tr"),               # carboidrato negativo
    ]:
        aba.append(list(linha))
    wb.save(planilha)

    assert pt.ler_taco(planilha) == [
        {"id": 1, "descricao": "Item A, cru", "energia_kcal": 100.0, "proteina_g": 0.0,
         "lipideos_g": None, "carboidrato_g": 10.5, "sodio_mg": None},
        {"id": 2, "descricao": "Item B, cozido", "energia_kcal": None, "proteina_g": 3.0,
         "lipideos_g": None, "carboidrato_g": 0.0, "sodio_mg": 0.0},
    ]
    assert "carboidrato negativo zerado: id 2 (-0.03)" in capsys.readouterr().out


# ---------- validar ----------

def alimento(**mudancas):
    base = {"id": 1, "descricao": "Item A, cru", "energia_kcal": 1.0, "proteina_g": None,
            "lipideos_g": 0.0, "carboidrato_g": 2.0, "sodio_mg": 3.0}
    return {**base, **mudancas}


def test_validar_aceita_base_coerente():
    pt.validar([alimento(id=1), alimento(id=2)])


@pytest.mark.parametrize("alimentos, mensagem", [
    ([], "Nenhum alimento"),
    ([alimento(id=1), alimento(id=1)], "duplicados"),
    ([alimento(id=2), alimento(id=1)], "fora de ordem"),
    ([alimento(descricao="")], "Descrição vazia"),
    ([alimento(sodio_mg=-1.0)], "Valor inválido"),
    ([alimento(energia_kcal=float("nan"))], "Valor inválido"),
])
def test_validar_rejeita_base_incoerente(alimentos, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        pt.validar(alimentos)


# ---------- saídas: CSV, SQLite e JS ----------

def test_tres_saidas_guardam_os_mesmos_valores(tmp_path):
    alimentos = [alimento(id=1), alimento(id=2, descricao='Item "B", assado', sodio_mg=None)]
    pt.salvar_csv(alimentos, tmp_path / "t.csv")
    pt.salvar_sqlite(alimentos, tmp_path / "t.sqlite")
    pt.salvar_js(alimentos, tmp_path / "t.js")

    esperado = [[a[c] for c in COLUNAS] for a in alimentos]
    assert ler_csv(tmp_path / "t.csv") == esperado
    assert ler_sqlite(tmp_path / "t.sqlite") == esperado
    assert ler_js(tmp_path / "t.js") == (COLUNAS, esperado)


def test_dados_versionados_iguais_nas_tres_saidas():
    colunas, linhas = ler_js(RAIZ / "app" / "taco_data.js")
    assert colunas == COLUNAS
    assert ler_csv(RAIZ / "dados" / "taco.csv") == linhas
    assert ler_sqlite(RAIZ / "dados" / "taco.sqlite") == linhas


def test_planilha_versionada_gera_o_mesmo_taco_data_js():
    alimentos = pt.ler_taco(RAIZ / "dados" / "bruto" / "taco_4a_edicao.xlsx")
    pt.validar(alimentos)
    _, linhas = ler_js(RAIZ / "app" / "taco_data.js")
    assert [[a[c] for c in COLUNAS] for a in alimentos] == linhas
