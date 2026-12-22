// Google de mentira para o teste de r6rounds/assets/oficial.gs (veja test_oficial_rede.py).
//
// Lê da entrada {"codigo", "planilha", "pedidos", "falhas"}, roda o script de verdade contra uma planilha
// inventada e escreve {"respostas", "planilha", "tocadas", "chamadas", "ordem"}. Imita o que importa do Google:
//  - a gravação fica numa fila e só vai para a planilha no flush (ou na leitura seguinte): é ali que um valor
//    recusado pela validação vira exceção, com o que veio antes na fila já gravado;
//  - o texto é entendido como se fosse digitado ("=..." vira fórmula, "12" vira número, "2026-07-01" vira data);
//  - data é um número de série com formato de data; getValues devolve um Date na meia-noite do fuso da PLANILHA.
'use strict';
const vm = require('vm');

const entrada = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const planilha = entrada.planilha;     // {fuso, abas: [{nome, linhas: [[célula, ...], ...], arrays: [coluna, ...]}]}
const falhas = entrada.falhas || {};
const chamadas = {};
const tocadas = [];
const ordem = [];
const contar = (nome) => {
  chamadas[nome] = (chamadas[nome] || 0) + 1;
  ordem.push(nome);
  const e = falhas.edicao;             // {antes_da, l, c, v}: outra pessoa digita antes da n-ésima chamada
  if (e && e.antes_da === ordem.length) planilha.abas[1].linhas[e.l - 1][e.c - 1].v = e.v;
};

// célula: valor simples, ou {v, f (fórmula), n (formato), regra: {tipo, valores, avisa}, protegida}
const celula = (c) => (c !== null && typeof c === 'object' ? c : { v: c === null ? '' : c });
for (const aba of planilha.abas) aba.linhas = aba.linhas.map((l) => l.map(celula));

const EPOCA = Date.UTC(1899, 11, 30);
const ehFormatoDeData = (n) => /[yd]/i.test(n || '');

function partes(quando, fuso) {
  const f = new Intl.DateTimeFormat('en-CA', {
    timeZone: fuso, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
  return Object.fromEntries(f.formatToParts(quando).map((p) => [p.type, p.value]));
}

function formatar(quando, fuso, formato) {
  const p = partes(quando, fuso);
  const dia = `${p.year.padStart(4, '0')}-${p.month}-${p.day}`;
  if (formato === 'yyyy-MM-dd') return dia;
  if (formato === 'yyyy-MM-dd HH:mm:ss') return `${dia} ${p.hour}:${p.minute}:${p.second}`;
  throw new Error('formato não imitado: ' + formato);
}

// número de série -> o instante em que o relógio do fuso da planilha marca aquela hora
function instante(serie) {
  const relogio = EPOCA + Math.round(serie * 86400) * 1000;
  let t = relogio;
  for (let i = 0; i < 3; i++) {
    const p = partes(new Date(t), planilha.fuso);
    t += relogio - Date.UTC(+p.year, p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
  }
  return t;
}

const fila = [];
let gravacoes = 0;

function endereco(l, c) {
  let letras = '';
  for (let n = c; n > 0; n = Math.floor((n - 1) / 26)) letras = String.fromCharCode(65 + (n - 1) % 26) + letras;
  return letras + l;
}

function digitar(alvo, valor) {
  delete alvo.f;
  if (typeof valor !== 'string') { alvo.v = valor; return; }
  if (valor.startsWith('=')) { alvo.f = valor; alvo.v = '#FORMULA'; return; }
  if (valor.startsWith("'")) { alvo.v = valor.slice(1); return; }
  if (/^(true|false)$/i.test(valor)) { alvo.v = /^true$/i.test(valor); return; }
  if (/^-?\d+(\.\d+)?$/.test(valor)) { alvo.v = Number(valor); return; }
  const iso = /^(\d{4})-(\d\d)-(\d\d)$/.exec(valor);
  if (iso) {
    alvo.v = (Date.UTC(+iso[1], iso[2] - 1, +iso[3]) - EPOCA) / 86400000;
    alvo.n = 'yyyy-mm-dd';
    return;
  }
  alvo.v = valor;
}

function recusa(alvo, valor) {
  const r = alvo.regra;
  if (!r || r.avisa || valor === '') return false;
  if (r.tipo === 'CHECKBOX') return typeof valor !== 'boolean';
  const lista = r.tipo === 'VALUE_IN_RANGE' ? r.intervalo.map((l) => celula(l).v) : r.valores;
  return !lista.map(String).includes(String(valor));
}

function flush() {
  contar('flush');
  while (fila.length) {
    const passo = fila.shift();
    const onde = endereco(passo.l, passo.c);
    const alvo = passo.aba.linhas[passo.l - 1][passo.c - 1];
    let erro = null;
    if (passo.falha) erro = passo.falha;
    else if (alvo.protegida) erro = 'You are trying to edit a protected cell or object. (' + onde + ')';
    else if (passo.formato === undefined && recusa(alvo, passo.valor)) {
      erro = 'The data you entered in cell ' + onde + ' violates the data validation rules set on this cell.';
    }
    if (erro) { fila.length = 0; throw new Error(erro); }
    tocadas.push([passo.l, passo.c]);
    if (passo.formato !== undefined) alvo.n = passo.formato; else digitar(alvo, passo.valor);
  }
}

class Intervalo {
  constructor(aba, l, c, nl = 1, nc = 1) {
    if (![l, c, nl, nc].every((x) => Number.isInteger(x) && x >= 1) || l + nl - 1 > aba.linhas.length
        || c + nc - 1 > aba.linhas[0].length) throw new Error('The coordinates of the range are outside the dimensions of the sheet.');
    Object.assign(this, { aba, l, c, nl, nc });
  }
  mapa(fazer) {
    return Array.from({ length: this.nl }, (_, i) => Array.from({ length: this.nc },
      (_, j) => fazer(this.aba.linhas[this.l - 1 + i][this.c - 1 + j], this.l + i, this.c + j)));
  }
  getValues() {
    contar('getValues'); flush();
    return this.mapa((c) => (typeof c.v === 'number' && ehFormatoDeData(c.n) ? novaData(instante(c.v)) : c.v));
  }
  getFormulas() {
    contar('getFormulas'); flush();
    return this.mapa((c) => c.f || '');
  }
  getNumberFormats() { contar('getNumberFormats'); flush(); return this.mapa((c) => c.n || 'General'); }
  getNumberFormat() { return this.getNumberFormats()[0][0]; }
  setNumberFormat(n) {
    contar('setNumberFormat');
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, formato: n }));
    return this;
  }
  setValues(valores) {
    contar('setValues');
    if (valores.length !== this.nl || valores.some((l) => l.length !== this.nc)) {
      throw new Error('The number of rows or columns in the data does not match the range.');
    }
    gravacoes++;
    const falha = (falhas.gravacoes || {})[gravacoes];
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, valor: valores[l - this.l][c - this.c], falha }));
    return this;
  }
  getDataValidations() {
    contar('getDataValidations'); flush();
    return this.mapa((c) => (c.regra ? {
      getAllowInvalid: () => !!c.regra.avisa,
      getCriteriaType: () => ({ toString: () => c.regra.tipo }),
      getCriteriaValues: () => (c.regra.tipo === 'VALUE_IN_RANGE' ? [{
        getSheet: () => ({ getName: () => 'Listas' }), getA1Notation: () => 'A1:A9',
        getValues: () => c.regra.intervalo.map((v) => [v]),
      }, true] : [c.regra.valores, true]),
    } : null));
  }
}

const abaFalsa = (aba) => ({
  getName: () => aba.nome,
  getMaxRows: () => aba.linhas.length,
  getMaxColumns: () => aba.linhas[0].length,
  getLastColumn: () => Math.max(0, ...aba.linhas.map((l) => l.reduce((m, c, j) => (c.v !== '' || c.f ? j + 1 : m), 0))),
  getRange: (l, c, nl, nc) => new Intervalo(aba, l, c, nl, nc),
});

const contexto = vm.createContext({
  SpreadsheetApp: {
    openById: (id) => {
      contar('openById');
      if (falhas.abrir) throw new Error(falhas.abrir.replace('{id}', id));
      return {
        getSheetByName: (nome) => { const a = planilha.abas.find((x) => x.nome === nome); return a ? abaFalsa(a) : null; },
        getSheets: () => planilha.abas.map(abaFalsa),
        getSpreadsheetTimeZone: () => planilha.fuso,
      };
    },
    flush: flush,
  },
  Utilities: { formatDate: (d, fuso, formato) => { contar('formatDate'); return formatar(d, fuso, formato); } },
  Session: { getScriptTimeZone: () => 'Etc/GMT' },
  LockService: {
    getScriptLock: () => ({
      tryLock: () => { contar('tryLock'); return !falhas.ocupado; },
      releaseLock: () => { contar('releaseLock'); if (fila.length) throw new Error('soltou a trava sem flush'); },
    }),
    getDocumentLock: () => null,       // num projeto solto é sempre null
  },
  ContentService: {
    MimeType: { JSON: 'JSON' },
    createTextOutput: (texto) => ({ texto, tipo: 'TEXT', setMimeType(tipo) { this.tipo = tipo; return this; } }),
  },
});
vm.runInContext(entrada.codigo, contexto);
const novaData = vm.runInContext('(t) => new Date(t)', contexto);

// pedido: texto do corpo do POST; null = POST sem corpo; "GET" = aberto no navegador
const respostas = entrada.pedidos.map((corpo) => {
  const r = corpo === 'GET' ? contexto.doGet({ parameter: {} })
    : contexto.doPost(corpo === null ? undefined : { postData: { contents: corpo, type: 'application/json' } });
  return { tipo: r.tipo, texto: r.texto };
});
flush();
process.stdout.write(JSON.stringify({ respostas, planilha, tocadas, chamadas, ordem }));
