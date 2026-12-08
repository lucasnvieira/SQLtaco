# SQL com alimentos

Treino de SQL com a Tabela Brasileira de Composição de Alimentos (TACO, 4ª ed., NEPA/UNICAMP).
O SQL roda no navegador com DuckDB-WASM: não há backend. 

**Veja o projeto:** https://lucasnvieira.github.io/SQLtaco/

As decisões de modelagem e de produto estão explicadas no [CHANGELOG.md](CHANGELOG.md).

## Estrutura

```
dados/bruto/taco_4a_edicao.xlsx   planilha oficial (nepa.unicamp.br/publicacoes/tabela-taco-excel/)
scripts/preparar_taco.py          limpeza e exportação
dados/taco.csv | taco.sqlite      base limpa (tabela `alimentos`)
app/index.html                    editor + correção automática
app/exercicios.js                 enunciados, dicas e queries-gabarito
app/taco_data.js                  dados embutidos (gerado pelo script)
```

## Tabela `alimentos` (valores por 100 g)

| coluna | origem na TACO |
|---|---|
| id | Número do Alimento |
| descricao | Descrição dos alimentos |
| energia_kcal | Energia (kcal) |
| proteina_g | Proteína (g) |
| lipideos_g | Lipídeos (g) |
| carboidrato_g | Carboidrato (g) |
| sodio_mg | Sódio (mg) |

Limpeza: `Tr` vira 0; `NA`, `*` e células vazias viram NULL; carboidrato negativo (4 casos, efeito do cálculo por diferença) vira 0.

## Reproduzir no seu computador

Para usar o treino, abra o [projeto publicado](https://lucasnvieira.github.io/SQLtaco/). Para rodar a aplicação localmente, execute a partir da pasta que contém este README:

```bash
python -m http.server 8765 --bind 127.0.0.1 --directory app
```

Abra http://localhost:8765. Se `python` só estiver disponível como `python3` no seu sistema, use esse comando. O `app/taco_data.js` já contém os dados do treino. O navegador precisa de conexão para carregar o DuckDB-WASM e o CodeMirror.

Para refazer os três arquivos de dados, use um ambiente virtual. Os comandos foram conferidos com Python 3.13.

No PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/preparar_taco.py dados/bruto/taco_4a_edicao.xlsx
```

No Linux ou macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/preparar_taco.py dados/bruto/taco_4a_edicao.xlsx
```

O script sobrescreve `dados/taco.csv`, `dados/taco.sqlite` e `app/taco_data.js`. Se a planilha de entrada estiver ausente, obtenha a 4ª edição na [página da TACO em Excel](https://nepa.unicamp.br/publicacoes/tabela-taco-excel/) e salve-a no caminho usado no comando.

Para adicionar exercícios, edite `app/exercicios.js`: cada um precisa de uma `solucao`, e o app compara o resultado do aluno com o dela.

## Licença

- **Código** (`app/`, `scripts/` e configurações): [MIT](LICENSE).
- **Dados** (`dados/` e `app/taco_data.js`): adaptados da TACO e **não** cobertos pela licença MIT. A reprodução é permitida desde que a fonte seja citada:

  > NEPA/UNICAMP. *Tabela Brasileira de Composição de Alimentos (TACO)*, 4ª ed. revisada e ampliada. Campinas: NEPA-UNICAMP, 2011.

Conteúdo educacional; não substitui orientação nutricional.
