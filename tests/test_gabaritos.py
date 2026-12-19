"""Gabaritos de app/exercicios.js contra a base, no mesmo motor do app.

Parte frágil: os exercícios dependem de detalhes da base (ids fixos no prato
feito, ausência de empates nas ordenações, número de linhas citado no painel)
e da carga em CSV feita no navegador. Se algo disso quebrar, nada falha de forma
visível: o aluno só recebe "Ainda não" para uma resposta certa.

Usa duckdb==1.1.1, a versão do DuckDB embutida no @duckdb/duckdb-wasm@1.29.0
que o app carrega. A base é lida de app/taco_data.js; o CSV temporário da carga
é apagado logo depois.
"""
import json
import re
from pathlib import Path

import duckdb
import pytest

RAIZ = Path(__file__).resolve().parent.parent
HTML = (RAIZ / "app" / "index.html").read_text(encoding="utf-8")


def ler_taco_data():
    texto = (RAIZ / "app" / "taco_data.js").read_text(encoding="utf-8")
    achado = re.search(r"window\.TACO = \{colunas: (\[.*?\]), linhas: (\[.*\])\};\s*$", texto, re.S)
    return json.loads(achado.group(1)), json.loads(achado.group(2))


def ler_exercicios():
    """Lê app/exercicios.js sem executar JavaScript: o arquivo é um literal simples."""
    texto = (RAIZ / "app" / "exercicios.js").read_text(encoding="utf-8")
    blocos = re.split(r"\n  \{\n", texto.split("window.EXERCICIOS = [", 1)[1])[1:]
    exercicios = []
    for bloco in blocos:
        campo = lambda padrao: re.search(padrao, bloco, re.M | re.S).group(1)  # noqa: E731
        exercicios.append({
            "id": campo(r'^    id: "([^"]+)",'),
            "ordenado": campo(r"^    ordenado: (true|false),") == "true",
            "enunciado": campo(r"^    enunciado: `([^`]*)`,"),
            "solucao": campo(r"^    solucao: `([^`]*)`,"),
        })
    assert len(exercicios) == texto.count("\n    id: "), "algum exercício não foi lido"
    assert all("${" not in ex["solucao"] for ex in exercicios), "solucao com interpolação de JS"
    return exercicios


def csv_como_o_app(colunas, linhas):
    """Mesmo formato de tacoCSV() em app/index.html."""
    def esc(valor):
        if valor is None:
            return ""
        if isinstance(valor, str):
            return '"' + valor.replace('"', '""') + '"'
        return repr(valor)
    return "\n".join([",".join(colunas)] + [",".join(esc(v) for v in linha) for linha in linhas])


EXERCICIOS = ler_exercicios()
SQL_CARGA = re.search(r"CREATE TABLE alimentos AS\s*(SELECT \* FROM read_csv\('taco\.csv'.*?\}\))", HTML, re.S).group(1)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    colunas, linhas = ler_taco_data()
    arquivo = tmp_path_factory.mktemp("carga") / "taco.csv"
    arquivo.write_text(csv_como_o_app(colunas, linhas), encoding="utf-8")
    con = duckdb.connect()
    con.execute("SET threads = 1")  # o bundle usado no navegador roda sem threads
    try:
        con.execute("CREATE TABLE alimentos AS " + SQL_CARGA.replace("'taco.csv'", f"'{arquivo.as_posix()}'"))
    finally:
        arquivo.unlink()
    yield con, linhas
    con.close()


def normalizar(linhas, ordenado):
    linhas = [tuple(round(v, 9) if isinstance(v, float) else v for v in linha) for linha in linhas]
    return linhas if ordenado else sorted(linhas, key=repr)


# ---------- carga e painel ----------

def test_carga_do_app_preserva_todos_os_valores(base):
    con, linhas = base
    assert [list(l) for l in con.execute("SELECT * FROM alimentos ORDER BY id").fetchall()] == linhas


def test_tipos_da_tabela_iguais_aos_do_painel(base):
    con, _ = base
    painel = re.findall(r"<tr><td>(\w+)</td><td>(\w+)</td>", HTML)
    assert painel == [(nome, tipo) for nome, tipo, *_ in con.execute("DESCRIBE alimentos").fetchall()]


def test_numero_de_linhas_citado_no_painel(base):
    con, _ = base
    citado = int(re.search(r"Tabela <code>alimentos</code> · (\d+) linhas", HTML).group(1))
    assert con.execute("SELECT COUNT(*) FROM alimentos").fetchone()[0] == citado


# ---------- gabaritos ----------

@pytest.mark.parametrize("ex", EXERCICIOS, ids=[ex["id"] for ex in EXERCICIOS])
def test_gabarito_roda_e_devolve_linhas(base, ex):
    con, _ = base
    assert con.execute(ex["solucao"]).fetchall(), "gabarito sem nenhuma linha"


def test_ids_citados_nos_enunciados_tem_a_descricao_citada(base):
    con, _ = base
    citados = [(int(i), d) for ex in EXERCICIOS for d, i in re.findall(r"<i>([^<]+)</i> \(id (\d+)\)", ex["enunciado"])]
    assert citados, "nenhum id citado foi encontrado nos enunciados"
    for id_, descricao in citados:
        assert con.execute("SELECT descricao FROM alimentos WHERE id = ?", [id_]).fetchone() == (descricao,)


@pytest.mark.parametrize("ex", EXERCICIOS, ids=[ex["id"] for ex in EXERCICIOS])
def test_gabarito_nao_depende_da_ordem_fisica_das_linhas(base, ex):
    """Empates em ORDER BY, LIMIT ou ROW_NUMBER fazem o resultado mudar com a ordem de carga.

    Nesse caso, uma resposta certa do aluno pode ser recusada.
    """
    con, _ = base
    resultados = []
    for ordem in ("id", "id DESC", "hash(id)"):
        con.execute(f"CREATE TEMP TABLE alimentos AS SELECT * FROM main.alimentos ORDER BY {ordem}")
        try:
            resultados.append(normalizar(con.execute(ex["solucao"]).fetchall(), ex["ordenado"]))
        finally:
            con.execute("DROP TABLE temp.alimentos")
    assert resultados[1] == resultados[0]
    assert resultados[2] == resultados[0]
