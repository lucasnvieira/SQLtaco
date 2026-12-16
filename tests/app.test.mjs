// Testes da lógica do app (app/index.html) com node:test, sem dependências.
// Rodar: node --test tests/app.test.mjs
//
// Parte frágil: a correção automática (comparar) decide se o aluno acertou.
// Ela precisa ignorar a ordem das linhas quando o exercício não pede ordem,
// tolerar arredondamento, separar NULL de 0 e de texto e nunca colocar HTML
// do resultado do aluno na mensagem. Esse código vive no <script type="module">
// do index.html; o teste roda esse script de verdade, com o DuckDB do CDN
// trocado por um módulo local e o mínimo do navegador simulado.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath, pathToFileURL } from "node:url";

const RAIZ = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const HTML = fs.readFileSync(path.join(RAIZ, "app", "index.html"), "utf8");
const MODULO = HTML.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
const URL_DUCKDB = MODULO.match(/https:\/\/cdn\.jsdelivr\.net\/npm\/@duckdb\/duckdb-wasm@[^"]+/)[0];
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "sqltaco-teste-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));

let arquivos = 0;
function gravar(conteudo) {
  const arquivo = path.join(TMP, `modulo-${++arquivos}.mjs`);
  fs.writeFileSync(arquivo, conteudo);
  return pathToFileURL(arquivo).href;
}

function lerScriptDoApp(nome) {
  const contexto = { window: {} };
  vm.runInNewContext(fs.readFileSync(path.join(RAIZ, "app", nome), "utf8"), contexto);
  return contexto.window;
}

// DuckDB falso: o módulo carrega, mas o banco não abre (como um WASM que não baixa).
const DUCKDB_QUE_FALHA = gravar(`
export const getJsDelivrBundles = () => ({});
export const selectBundle = async () => { throw new Error("DuckDB indisponível no teste"); };
`);

// Simula o mínimo do navegador que o script do app usa.
function prepararNavegador() {
  const elementos = new Map();
  const elemento = (id) => {
    if (!elementos.has(id)) {
      elementos.set(id, Object.assign(new EventTarget(), {
        id, innerHTML: "", textContent: "", className: "", value: "", disabled: true, open: false,
        dataset: {}, style: {}, classList: { toggle: () => false },
        setAttribute() {}, focus() {}, querySelectorAll: () => [],
      }));
    }
    return elementos.get(id);
  };
  globalThis.document = { getElementById: elemento, documentElement: { dataset: {} } };
  const guardado = new Map();
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true, writable: true,
    value: { getItem: (k) => guardado.get(k) ?? null, setItem: (k, v) => guardado.set(k, String(v)) },
  });
  const editores = [];
  globalThis.CodeMirror = {
    fromTextArea: (_area, opcoes) => editores[editores.push({
      opcoes, valor: "", on() {}, getValue() { return this.valor; }, setValue(v) { this.valor = v; },
      setCursor() {}, lineCount: () => 1, focus() {},
    }) - 1],
  };
  globalThis.Worker = class {};
  const { EXERCICIOS, NIVEIS } = lerScriptDoApp("exercicios.js");
  Object.assign(globalThis, { EXERCICIOS, NIVEIS, TACO: { colunas: ["id"], linhas: [] } });
  return { elemento, editor: () => editores[0] };
}

// Roda o script do app como módulo ES, com o DuckDB trocado e as funções exportadas.
function carregarApp({ duckdb = DUCKDB_QUE_FALHA, codeMirror = true } = {}) {
  const { elemento, editor } = prepararNavegador();
  if (!codeMirror) delete globalThis.CodeMirror;
  const fonte = MODULO.replace(URL_DUCKDB, duckdb)
    + "\nexport { comparar, chave, formatarLinha, normalizarValor, tacoCSV, escapar };\n";
  const errosNoConsole = [];
  const consoleError = console.error;
  const restaurarConsole = () => { console.error = consoleError; };
  console.error = (...args) => errosNoConsole.push(args);
  const modulo = import(gravar(fonte));
  modulo.then(restaurarConsole, restaurarConsole);
  return { modulo, elemento, editor, errosNoConsole, restaurarConsole };
}

let app;
before(async () => {
  app = await carregarApp().modulo;
});

const res = (colunas, linhas) => ({ colunas, linhas });
const SEM_ORDEM = { ordenado: false };

// ---------- comparar ----------

test("aceita o mesmo resultado em outra ordem quando a ordem não importa", () => {
  const gabarito = res(["a", "b"], [["x", 1], ["y", 2]]);
  assert.equal(app.comparar(res(["a", "b"], [["y", 2], ["x", 1]]), gabarito, SEM_ORDEM), null);
});

test("exige a ordem das linhas quando o exercício é ordenado", () => {
  const gabarito = res(["a"], [["x"], ["y"]]);
  assert.equal(app.comparar(res(["a"], [["x"], ["y"]]), gabarito, { ordenado: true }), null);
  assert.match(app.comparar(res(["a"], [["y"], ["x"]]), gabarito, { ordenado: true }), /<b>ordem<\/b>/);
});

test("compara números com 1 casa por padrão e com casasDecimais quando definido", () => {
  const gabarito = res(["v"], [[10.5]]);
  assert.equal(app.comparar(res(["v"], [[10.46]]), gabarito, SEM_ORDEM), null);
  assert.notEqual(app.comparar(res(["v"], [[10.44]]), gabarito, SEM_ORDEM), null);
  const fator = res(["f"], [[1.24]]);
  assert.equal(app.comparar(res(["f"], [[1.2389]]), fator, { ordenado: false, casasDecimais: 2 }), null);
  assert.notEqual(app.comparar(res(["f"], [[1.2]]), fator, { ordenado: false, casasDecimais: 2 }), null);
});

test("NULL, zero, texto vazio e número em texto são valores diferentes", () => {
  const gabarito = res(["v"], [[null]]);
  assert.equal(app.comparar(res(["v"], [[null]]), gabarito, SEM_ORDEM), null);
  for (const outro of [0, "", "null", "∅"]) {
    assert.notEqual(app.comparar(res(["v"], [[outro]]), gabarito, SEM_ORDEM), null, `aceitou ${JSON.stringify(outro)}`);
  }
  assert.notEqual(app.comparar(res(["n"], [["7"]]), res(["n"], [[7]]), SEM_ORDEM), null);
});

test("ignora nomes de colunas e espaços nas pontas do texto", () => {
  assert.equal(app.comparar(res(["tipo"], [[" abc "]]), res(["outro"], [["abc"]]), SEM_ORDEM), null);
});

test("conta linhas repetidas", () => {
  const gabarito = res(["a"], [["x"], ["x"], ["y"]]);
  assert.notEqual(app.comparar(res(["a"], [["x"], ["y"], ["y"]]), gabarito, SEM_ORDEM), null);
});

test("avisa quando o número de colunas ou de linhas é diferente", () => {
  const gabarito = res(["a", "b"], [[1, 2]]);
  assert.match(app.comparar(res(["a"], [[1]]), gabarito, SEM_ORDEM), /<b>1 coluna\(s\)<\/b>.*<b>2<\/b>/);
  assert.match(app.comparar(res(["a", "b"], [[1, 2], [3, 4]]), gabarito, SEM_ORDEM), /<b>2 linha\(s\)<\/b>.*<b>1<\/b>/);
});

test("não coloca HTML do resultado do aluno na mensagem", () => {
  const ataque = '<img src=x onerror="alert(1)">';
  for (const ordenado of [false, true]) {
    const msg = app.comparar(res(["a"], [[ataque]]), res(["a"], [["ok"]]), { ordenado });
    assert.ok(!msg.includes("<img"), msg);
    assert.ok(msg.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"), msg);
  }
});

// ---------- carga da base ----------

test("tacoCSV escapa aspas e vírgulas e deixa NULL vazio", () => {
  globalThis.TACO = { colunas: ["id", "descricao", "valor"], linhas: [[1, 'Item "A", cru', 1.5], [2, "Item B", null]] };
  assert.equal(app.tacoCSV(), 'id,descricao,valor\n1,"Item ""A"", cru",1.5\n2,"Item B",');
});

test("o CSV da base versionada tem uma linha por alimento e 7 campos em cada", () => {
  globalThis.TACO = lerScriptDoApp("taco_data.js").TACO;
  const linhas = app.tacoCSV().split("\n");
  assert.equal(linhas.length, globalThis.TACO.linhas.length + 1);
  for (const linha of linhas) {
    const semTextos = linha.replace(/"(?:[^"]|"")*"/g, "");
    assert.equal(semTextos.split(",").length, 7, linha.slice(0, 40));
  }
});

test("normalizarValor converte BigInt e trata undefined como NULL", () => {
  assert.equal(app.normalizarValor(597n), 597);
  assert.equal(app.normalizarValor(undefined), null);
  assert.equal(app.normalizarValor(null), null);
  assert.equal(app.normalizarValor("x"), "x");
});

test("escapar neutraliza os caracteres especiais de HTML", () => {
  assert.equal(app.escapar(`<a href="x">&</a>`), "&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;");
});

// ---------- tela ----------

test("se o banco não abrir, mostra o exercício, o erro e mantém os botões desligados", async () => {
  const { modulo, elemento, errosNoConsole } = carregarApp();
  await modulo;
  assert.match(elemento("prompt").innerHTML, /Primeiro contato/);
  assert.equal(elemento("db-text").textContent, "Falha ao carregar o banco");
  assert.match(elemento("results").innerHTML, /error-box.*DuckDB indisponível no teste/);
  assert.equal(elemento("btn-check").disabled, true);
  assert.equal(errosNoConsole.length, 1);
});

// ---------- carga do DuckDB pelo CDN ----------

test("se o CDN do DuckDB não responder, a página mostra o exercício e o erro", async () => {
  const semCdn = pathToFileURL(path.join(TMP, "cdn-fora-do-ar.mjs")).href; // arquivo que não existe
  const { modulo, elemento } = carregarApp({ duckdb: semCdn });
  await modulo;
  assert.match(elemento("prompt").innerHTML, /Primeiro contato/);
  assert.equal(elemento("db-text").textContent, "Falha ao carregar o banco");
  assert.match(elemento("results").innerHTML, /error-box/);
});

test("o enunciado aparece enquanto o DuckDB ainda está baixando", async () => {
  const lento = gravar("await new Promise(() => {});\n"); // download que não termina
  const { elemento, restaurarConsole } = carregarApp({ duckdb: lento });
  await new Promise((pronto) => setTimeout(pronto, 50));
  restaurarConsole();
  assert.match(elemento("prompt").innerHTML, /Primeiro contato/);
  assert.equal(elemento("db-text").textContent, ""); // ainda carregando
});

// ---------- editor sem CodeMirror ----------

test("sem o CodeMirror do CDN, o editor vira um textarea e a página continua de pé", async () => {
  const { modulo, elemento } = carregarApp({ codeMirror: false });
  await modulo;
  assert.match(elemento("prompt").innerHTML, /Primeiro contato/);
  assert.equal(elemento("db-text").textContent, "Falha ao carregar o banco");
  const area = elemento("sql");
  assert.equal(area.value, "-- escreva sua query aqui\n");
  area.value = "SELECT 1";
  area.dispatchEvent(new Event("input"));
  assert.equal(JSON.parse(localStorage.getItem("sqltaco.rascunhos"))["primeiro-contato"], "SELECT 1");
});

// ---------- ordem da carga ----------

// DuckDB falso que funciona: registra as consultas e segura a criação da tabela.
const DUCKDB_COM_REGISTRO = gravar(`
const vazia = { schema: { fields: [] }, numRows: 0, getChildAt: () => null };
export const getJsDelivrBundles = () => ({});
export const selectBundle = async () => ({ mainWorker: "worker.js", mainModule: "duckdb.wasm" });
export class VoidLogger {}
export class AsyncDuckDB {
  async instantiate() {}
  async open() {}
  async registerFileText() {}
  async connect() {
    return {
      query: async (sql) => {
        globalThis.consultas.push(sql.trim());
        if (sql.includes("CREATE TABLE alimentos")) await globalThis.cargaLiberada;
        return vazia;
      },
    };
  }
}
`);

test("Ctrl+Enter durante a carga não roda a query do aluno antes dos gabaritos", async () => {
  let liberarCarga;
  globalThis.consultas = [];
  globalThis.cargaLiberada = new Promise((pronto) => (liberarCarga = pronto));
  const { modulo, elemento, editor } = carregarApp({ duckdb: DUCKDB_COM_REGISTRO });
  await new Promise((pronto) => setTimeout(pronto, 20)); // carga parada no CREATE TABLE
  editor().setValue("DELETE FROM alimentos");
  editor().opcoes.extraKeys["Ctrl-Enter"]();
  liberarCarga();
  await modulo;
  assert.equal(elemento("db-text").textContent, "DuckDB pronto");
  assert.ok(!globalThis.consultas.includes("DELETE FROM alimentos"), globalThis.consultas.join("\n"));
  assert.equal(globalThis.consultas.length, 2 + EXERCICIOS.length); // DROP, CREATE e um por gabarito
});
