// Google de mentira para o teste de r6rounds/assets/oficial.gs (veja test_oficial_rede.py).
//
// Lê da entrada {"codigo", "planilha", "pedidos", "falhas"}, roda o script de verdade contra uma planilha
// inventada e escreve {"respostas", "planilha", "tocadas", "chamadas", "ordem", "apagadas", "abertas"}. Imita o que importa do Google:
//  - a gravação fica numa fila e só vai para a planilha no flush (ou na leitura seguinte): é ali que um valor
//    recusado pela validação vira exceção, com o que veio antes na fila já gravado;
//  - o texto é entendido como se fosse digitado ("=..." vira fórmula, "12" vira número, "2026-07-01" vira data);
//  - data é um número de série com formato de data; getValues devolve um Date na meia-noite do fuso da PLANILHA;
//  - o texto com link (RichTextValue) perde o link quando alguém escreve por cima; a cópia de uma fórmula muda as linhas
//    dela; o filtro não cresce sozinho quando o script escreve embaixo dele, e a linha que ele esconde não é copiada;
//  - na célula com formato de texto ("@") nada é entendido: o que se escreve fica como texto. "2:20" digitado em outra célula é
//    2 h 20. A célula de hora ou de duração volta do getValues como um Date de 30/12/1899 no fuso da planilha;
//  - a linha inserida embaixo de outra (insertRowsAfter) herda o formato dela, e a inserida em cima (insertRowsBefore), o da
//    que desceu; inserir ou apagar no meio do filtro ou da formatação condicional muda o tamanho deles, e inserir na beirada,
//    não. A aba nova tem 1000 linhas e 26 colunas (ou "nova": {linhas, colunas} da planilha);
//  - a ordenação (Range.sort) leva o valor, a fórmula, o link, a regra e o formato da célula, muda as linhas da fórmula como a
//    cópia, não garante a ordem de quem empata (aqui, ao contrário), não mexe nas linhas que o filtro ("escondidas") ou alguém
//    ("escondidas_a_mao") esconde, e recusa célula mesclada ("mescladas": [[l, c, nl, nc]]) ou protegida;
//  - a fórmula com COUNTIFS (a da Bomb) é calculada de verdade a cada leitura, com o separador do "idioma" da planilha, e o
//    número das linhas dela anda quando entram, saem ou são ordenadas linhas. As outras mostram o valor que o teste deu.
'use strict';
const vm = require('vm');

const entrada = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const planilha = entrada.planilha;     // {fuso, abas: [{nome, linhas: [[célula, ...], ...], arrays: [coluna, ...]}]}
const falhas = entrada.falhas || {};
const chamadas = {};
const tocadas = [];
const apagadas = [];                   // os valores de cada linha apagada
const abertas = [];                    // o nome de cada aba pedida
const ordem = [];
const caida = () => {                  // {chamada, seguidas}: a planilha cai a partir da n-ésima chamada
  const n = falhas.queda;
  return !!n && ordem.length >= n.chamada && ordem.length < n.chamada + n.seguidas;
};
const contar = (nome) => {
  chamadas[nome] = (chamadas[nome] || 0) + 1;
  ordem.push(nome);
  if (falhas.morre === ordem.length) {  // o Google corta o script antes da n-ésima chamada: fica o que já foi escrito, sem resposta
    require('fs').writeFileSync(1, JSON.stringify({ respostas: [], planilha, tocadas, chamadas, ordem, apagadas, abertas }));
    process.exit(0);
  }
  if (nome !== 'releaseLock' && caida()) throw new Error('Service error: Spreadsheets');       // (a trava é outro serviço)
  const m = falhas.do_metodo;          // {nome, vez, seguidas}: só esse método cai, da vez-ésima vez em diante
  if (m && !m.feito && m.nome === nome && chamadas[nome] >= m.vez && chamadas[nome] < m.vez + (m.seguidas || 1)) {
    throw new Error('Service error: Spreadsheets');
  }
  const e = falhas.edicao;             // {antes_da, l, c, v, aba}: outra pessoa digita antes da n-ésima chamada
  if (e && e.antes_da === ordem.length) {
    const alvo = planilha.abas[e.aba || 1].linhas[e.l - 1][e.c - 1];
    delete alvo.f;
    alvo.v = e.v;
    if (e.n) alvo.n = e.n;
  }
  const x = falhas.mexe;               // {antes_da, aba, ordena: coluna} ou {..., insere: linha}: outra pessoa muda as linhas de lugar
  if (x && x.antes_da === ordem.length) {     // ("insere" com "celulas": {coluna: célula}: a linha entra já escrita, e o filtro cresce)
    const linhas = planilha.abas[x.aba].linhas;
    if (x.insere && x.celulas) {
      linhas.splice(x.insere - 1, 0, linhas[x.insere - 1].map((c, j) => ({ ...celula(x.celulas[j + 1] || { v: '' }), n: c.n })));
      mexeram(planilha.abas[x.aba], x.insere - 1, 1);
    } else if (x.apaga) {
      linhas.splice(x.apaga - 1, 1);
      mexeram(planilha.abas[x.aba], x.apaga - 1, -1);
    } else if (x.insere) {
      linhas.splice(x.insere - 1, 0, linhas[x.insere - 1].map((c) => ({ n: c.n, v: '' })));
      for (const linha of linhas) mudarLinhas(linha, (l) => (l >= x.insere ? l + 1 : l));
    } else {
      const chave = (l) => (l[x.ordena - 1].v === '' ? '~' : String(l[x.ordena - 1].v));      // (a em branco vai para o fim)
      const antes = new Map(linhas.map((linha, i) => [linha, i]));
      linhas.push(...linhas.splice(1).sort((a, b) => (chave(a) < chave(b) ? -1 : chave(a) > chave(b) ? 1 : 0)));
      linhas.forEach((linha, i) => mudarLinhas(linha, (l) => l + i - antes.get(linha)));
    }
  }
};

// célula: valor simples, ou {v, f (fórmula), n (formato), regra: {tipo, valores, avisa}, protegida, link (endereço ou
// [[texto, endereço], ...]), estilo (do texto), nota, cor (qualquer outra coisa do formato), peso, fundo, tamanho, alinhada, bordas}
const FORMATO = ['n', 'cor', 'peso', 'fundo', 'tamanho', 'alinhada', 'bordas'];
const celula = (c) => (c !== null && typeof c === 'object' ? c : { v: c === null ? '' : c });
for (const aba of planilha.abas) aba.linhas = aba.linhas.map((l) => l.map(celula));

const EPOCA = Date.UTC(1899, 11, 30);
const ehFormatoDeData = (n) => /[ydhs]/i.test(n || '');       // (data, hora ou duração: "General", "0" e "@" não têm nenhuma)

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
  if (formato === 'HH:mm:ss') return `${p.hour}:${p.minute}:${p.second}`;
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

// O que a célula mostra (só os formatos que o teste usa)
function mostrar(c) {
  if (typeof c.v === 'boolean') return c.v ? 'TRUE' : 'FALSE';
  if (typeof c.v !== 'number') return c.v;
  const n = c.n || 'General';
  if (!ehFormatoDeData(n)) return String(c.v);
  const dois = (x) => String(x).padStart(2, '0');
  const dia = new Date(EPOCA + Math.floor(c.v) * 86400000);
  const s = Math.round(c.v * 86400);
  const h = Math.floor(s / 3600);
  const pronto = {
    '[m]:ss': () => Math.floor(s / 60) + ':' + dois(s % 60),
    '[h]:mm': () => h + ':' + dois(Math.floor(s / 60) % 60),
    '[hh]:mm:ss': () => dois(h) + ':' + dois(Math.floor(s / 60) % 60) + ':' + dois(s % 60),
    'h:mm': () => (h % 24) + ':' + dois(Math.floor(s / 60) % 60),
    'hh:mm': () => dois(h % 24) + ':' + dois(Math.floor(s / 60) % 60),
    'h:mm:ss am/pm': () => ((h % 12) || 12) + ':' + dois(Math.floor(s / 60) % 60) + ':' + dois(s % 60) + (h % 24 < 12 ? ' AM' : ' PM'),
    'h:mm:ss': () => (h % 24) + ':' + dois(Math.floor(s / 60) % 60) + ':' + dois(s % 60),
    'mm/dd/yy': () => dois(dia.getUTCMonth() + 1) + '/' + dois(dia.getUTCDate()) + '/' + String(dia.getUTCFullYear()).slice(2),
    'dd/mm/yyyy': () => dois(dia.getUTCDate()) + '/' + dois(dia.getUTCMonth() + 1) + '/' + dia.getUTCFullYear(),
    'yyyy-mm-dd': () => dia.toISOString().slice(0, 10),
  }[n.toLowerCase()];
  if (!pronto) throw new Error('formato não imitado: ' + n);
  return pronto();
}

// ---- a fórmula da Bomb: IF, COUNTIFS, INDEX, MATCH, "=", "*" e "&", com colunas inteiras de outra aba

const CALCULADA = /COUNTIFS\(/i;
const erroDeFormula = (qual) => Object.assign(new Error(qual), { qual });
const ehLista = (x) => Array.isArray(x);
const emIngles = () => /^en/.test(planilha.idioma || 'en_US');

/** Os números de linha da fórmula de cada célula passam por "novo" (0: a linha saiu). */
function mudarLinhas(celulas, novo) {
  for (const c of celulas) {
    if (!c.f || !CALCULADA.test(c.f)) continue;
    c.f = c.f.replace(/(\$[A-Z]{1,3})(\d+)\b/g, (_, col, l) => (novo(Number(l)) ? col + novo(Number(l)) : '#REF!'));
  }
}

function avaliar(aba, formula) {
  const pedacos = formula.slice(1).match(
    /"(?:[^"]|"")*"|'(?:[^']|'')*'|\$?[A-Z]{1,3}:\$?[A-Z]{1,3}\b|\$?[A-Z]{1,3}\d+\b|[A-Za-z]\w*|\d+|\s+|./g).filter((x) => x.trim());
  const separador = emIngles() ? ',' : ';';
  let i = 0;
  const pegar = (esperado) => {
    if (esperado !== undefined && pedacos[i] !== esperado) throw erroDeFormula('#ERROR!');
    return pedacos[i++];
  };
  const operador = (sinal, dentro, fazer) => () => {        // (uma lista só entra na conta dentro de um INDEX)
    let a = dentro();
    while (pedacos[i] === sinal) {
      pegar();
      const [x, y] = [a, dentro()];
      a = (lista) => {
        const [p, q] = [x(lista), y(lista)];
        if (!ehLista(p) && !ehLista(q)) return fazer(p, q);
        if (!lista) throw erroDeFormula('#VALUE!');
        return (ehLista(p) ? p : q).map((_, n) => fazer(ehLista(p) ? p[n] : p, ehLista(q) ? q[n] : q));
      };
    }
    return a;
  };
  const simples = (v) => (typeof v === 'string' ? v.toLowerCase() : v);
  const produto = operador('*', () => atomo(), (a, b) => Number(a) * Number(b));
  const junto = operador('&', produto, (a, b) => String(a) + String(b));
  const conta = operador('=', junto, (a, b) => simples(a) === simples(b));      // ("1907" e 1907 são diferentes)
  function atomo() {
    const t = pegar();
    if (t === undefined) throw erroDeFormula('#ERROR!');
    if (t === '(') {
      const dentro = conta();
      pegar(')');
      return dentro;
    }
    if (t[0] === '"') return () => t.slice(1, -1).replace(/""/g, '"');
    if (/^\d+$/.test(t)) return () => Number(t);
    if (pedacos[i] === '(' && /^[A-Z]+$/i.test(t)) return funcao(t.toUpperCase());
    let onde = aba;
    let nome = t;
    if (pedacos[i] === '!') {
      const dela = t[0] === "'" ? t.slice(1, -1).replace(/''/g, "'") : t;
      onde = planilha.abas.find((a) => a.nome === dela);
      pegar();
      nome = pegar();
      if (!onde) throw erroDeFormula('#REF!');
    }
    const m = /^\$?([A-Z]{1,3})(?::\$?([A-Z]{1,3})|(\d+))$/.exec(nome || '');
    if (!m || (m[2] && m[2] !== m[1])) throw erroDeFormula('#ERROR!');
    const c = [...m[1]].reduce((n, l) => n * 26 + l.charCodeAt(0) - 64, 0) - 1;
    if (m[3]) return () => ((onde.linhas[m[3] - 1] || [])[c] || { v: '' }).v;
    return () => onde.linhas.map((linha) => (linha[c] || { v: '' }).v);
  }
  function funcao(nome) {
    pegar('(');
    const partes = [conta()];
    while (pedacos[i] === separador) { pegar(); partes.push(conta()); }
    pegar(')');
    if (nome === 'IF') return () => (partes[0]() ? partes[1]() : partes[2]());
    if (nome === 'COUNTIFS') {
      // (o critério é um texto: "1907" acha o texto e o número. Vazio não acha nada)
      const bate = (v, criterio) => criterio !== '' && String(simples(v)) === String(simples(criterio));
      return () => partes[0]().filter((_, n) => partes.every((x, k) => k % 2 || bate(x()[n], partes[k + 1]()))).length;
    }
    if (nome === 'MATCH') {
      return (lista) => {
        const achada = partes[1](lista).indexOf(partes[0]());
        if (partes[2]() !== 0) throw new Error('MATCH não imitado');
        if (achada < 0) throw erroDeFormula('#N/A');
        return achada + 1;
      };
    }
    if (nome === 'INDEX') return () => { const n = partes[1](); return n ? partes[0](true)[n - 1] : partes[0](true); };
    throw erroDeFormula('#NAME?');
  }
  const tudo = conta();
  if (i !== pedacos.length) throw erroDeFormula('#ERROR!');
  return tudo();
}

function calcular() {
  for (const aba of planilha.abas) {
    for (const linha of aba.linhas) {
      for (const c of linha) {
        if (!c.f || !CALCULADA.test(c.f)) continue;
        try {
          c.v = avaliar(aba, c.f);
        } catch (erro) {
          if (!erro.qual) throw erro;
          c.v = erro.qual;
        }
      }
    }
  }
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
  delete alvo.link;
  delete alvo.estilo;
  if (typeof valor !== 'string' || alvo.n === '@') { alvo.v = valor; return; }
  if (valor.startsWith('=')) {
    // (em inglês, o ponto e vírgula digitado vira vírgula)
    alvo.f = CALCULADA.test(valor) && emIngles() ? valor.replace(/("[^"]*"|'[^']*')|;/g, (_, texto) => texto || ',') : valor;
    alvo.v = '#FORMULA';
    return;
  }
  if (valor.startsWith("'")) { alvo.v = valor.slice(1); return; }
  if (/^(true|false)$/i.test(valor)) { alvo.v = /^true$/i.test(valor); return; }
  if (/^-?\d+(\.\d+)?$/.test(valor)) { alvo.v = Number(valor); return; }
  const iso = /^(\d{4})-(\d\d)-(\d\d)$/.exec(valor);
  if (iso) {
    alvo.v = (Date.UTC(+iso[1], iso[2] - 1, +iso[3]) - EPOCA) / 86400000;
    alvo.n = 'yyyy-mm-dd';
    return;
  }
  const hora = /^(\d{1,3}):(\d\d)(?::(\d\d))?$/.exec(valor);        // "2:20" são duas horas e vinte
  if (hora) {
    alvo.v = (hora[1] * 3600 + hora[2] * 60 + Number(hora[3] || 0)) / 86400;
    if (!ehFormatoDeData(alvo.n)) alvo.n = hora[3] ? 'h:mm:ss' : 'h:mm';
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
  esvaziar();
}

function esvaziar() {
  let feitos = 0;                       // (tirar da frente da fila a cada passo era quase todo o tempo dos testes grandes)
  try {
    while (feitos < fila.length) {
      const passo = fila[feitos++];
      const onde = endereco(passo.l, passo.c);
      const alvo = passo.aba.linhas[passo.l - 1][passo.c - 1];
      let erro = null;
      if (passo.falha) erro = passo.falha;
      else if (alvo.protegida) {                          // (o Google não diz qual célula)
        erro = 'You are trying to edit a protected cell or object. Please contact the spreadsheet owner to remove protection '
          + 'if you need to edit.';
      }
      else if (passo.formato === undefined && !passo.fazer && recusa(alvo, passo.valor)) {
        erro = 'The data you entered in cell ' + onde + ' violates the data validation rules set on this cell.';
      }
      if (erro) { fila.length = 0; throw new Error(erro); }
      tocadas.push([passo.l, passo.c]);
      if (passo.fazer) passo.fazer(alvo);
      else if (passo.formato !== undefined) alvo.n = passo.formato; else digitar(alvo, passo.valor);
    }
  } finally {
    fila.splice(0, feitos);
  }
  calcular();
}

// O estilo do texto: só o nome dele importa. 'comum' é o link sem cor dita (a planilha o mostra azul, e quem o copia fica com o preto).
class Estilo {
  constructor(nome) { this.nome = nome; }
  isUnderline() { return this.nome === 'azul sublinhado'; }
  getForegroundColor() { return { comum: null, preto: '#000000' }[this.nome] === undefined ? '#ffffff' : { comum: null, preto: '#000000' }[this.nome]; }
  copy() {
    const pedido = {};
    return {
      setForegroundColor(cor) { pedido.cor = cor; return this; },
      setUnderline(sim) { pedido.sub = sim; return this; },
      build: () => new Estilo(pedido.cor === '#1155cc' && pedido.sub === true ? 'azul sublinhado' : 'torto'),
    };
  }
}

class Rico {
  constructor(texto, partes, estilo) { Object.assign(this, { texto, partes, estilo }); }
  getText() { return this.texto; }
  getTextStyle() { return new Estilo(this.estilo || 'comum'); }
  getLinkUrl() { return this.partes.length === 1 ? this.partes[0][1] || null : null; }
  getRuns() { return this.partes.map(([t, u]) => new Rico(t, [[t, u]], this.estilo)); }
}

function ricoDe(c) {
  if (typeof c.v !== 'string') return null;            // (número, data e caixinha não têm texto com link)
  return new Rico(c.v, Array.isArray(c.link) ? c.link : [[c.v, c.link || null]], c.estilo);
}

const novoRico = () => ({
  setText(texto) { this.texto = texto; return this; },
  setLinkUrl(url) { this.url = url; this.estilo = 'azul do Google'; return this; },
  setTextStyle(estilo) { this.estilo = estilo.nome; return this; },
  build() { return new Rico(this.texto, [[this.texto, this.url || null]], this.estilo); },
});

/** Copiar uma fórmula N linhas para baixo muda as linhas sem "$" dela. */
const descer = (f, n) => f.replace(/("[^"]*")|(\$?\b[A-Z]{1,3})(\$?)(\d+)\b/g,
  (tudo, texto, col, preso, l) => (texto || preso ? tudo : col + (Number(l) + n)));

class Filtro {
  constructor(aba) { this.aba = aba; }
  getRange() { const f = this.aba.filtro; return new Intervalo(this.aba, f.l, f.c, f.nl, f.nc); }
  getColumnFilterCriteria(c) { contar('getColumnFilterCriteria'); return (this.aba.filtro.criterios || {})[c] || null; }
  setColumnFilterCriteria(c, e) {
    contar('setColumnFilterCriteria');
    if (falhas.escolha > 0) { falhas.escolha--; throw new Error('Service error: Spreadsheets'); }
    this.aba.filtro.criterios[c] = e;
    return this;
  }
  remove() { contar('removeFilter'); this.aba.filtro = null; }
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
  getRow() { return this.l; }
  getColumn() { return this.c; }
  getLastRow() { return this.l + this.nl - 1; }
  getNumColumns() { return this.nc; }
  getRichTextValues() { contar('getRichTextValues'); flush(); return this.mapa(ricoDe); }
  getRichTextValue() { return this.getRichTextValues()[0][0]; }
  setRichTextValue(rico) {
    contar('setRichTextValue');
    return this.porRicos([[rico]]);
  }
  setRichTextValues(ricos) {
    contar('setRichTextValues');
    if (ricos.length !== this.nl || ricos.some((l) => l.length !== this.nc)) {
      throw new Error('The number of rows or columns in the data does not match the range.');
    }
    return this.porRicos(ricos);
  }
  porRicos(ricos) {
    if (ricos.some((l) => l.some((r) => !(r instanceof Rico)))) {
      throw new Error('The parameters (null) do not match the method signature.');
    }
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, falha: falhas.link, fazer: (alvo) => {
      const rico = ricos[l - this.l][c - this.c];
      delete alvo.f;
      alvo.v = rico.texto;
      alvo.estilo = rico.estilo;
      alvo.link = rico.partes.length === 1 ? rico.partes[0][1] || undefined : rico.partes;
      if (falhas.troca_link && alvo.link) alvo.link += falhas.troca_link;
    } }));
    return this;
  }
  copyTo(para, tipo, transposto) {
    contar('copyTo ' + tipo);
    // (uma linha repetida para baixo, ou um pedaço copiado para outro do mesmo tamanho)
    if (transposto !== false || (this.nl !== 1 && this.nl !== para.nl) || para.nc !== this.nc) throw new Error('cópia não imitada');
    if (escondida(this.aba, this.l)) return;
    if (tipo === 'PASTE_CONDITIONAL_FORMATTING') {        // a regra da linha copiada passa a valer também na de destino
      for (const r of this.aba.condicional || []) {
        if (this.l < r.l || this.l >= r.l + r.nl) continue;
        const ate = Math.max(r.l + r.nl, para.l + para.nl);
        r.l = Math.min(r.l, para.l);
        r.nl = ate - r.l;
      }
      return;
    }
    para.mapa((_, l, c) => {
      const de = this.aba.linhas[this.l - 1 + (this.nl === 1 ? 0 : l - para.l)][this.c - 1 + c - para.c];
      fila.push({ aba: para.aba, l, c, falha: (falhas.copia || {})[tipo], fazer: (alvo) => {
        const troca = (nome) => { if (de[nome] === undefined) delete alvo[nome]; else alvo[nome] = de[nome]; };
        if (tipo === 'PASTE_FORMAT') FORMATO.forEach(troca);
        else if (tipo === 'PASTE_DATA_VALIDATION') troca('regra');
        else if (tipo === 'PASTE_FORMULA') { digitar(alvo, de.f ? descer(de.f, l - this.l) : de.v); }
      } });
    });
  }
  getMergedRanges() {
    contar('getMergedRanges'); flush();
    return (this.aba.mescladas || []).filter(([l, c, nl, nc]) => l < this.l + this.nl && l + nl > this.l && c < this.c + this.nc
      && c + nc > this.c);
  }
  sort({ column, ascending }) {
    contar('sort');
    esvaziar();
    if (column < this.c || column >= this.c + this.nc) throw new Error('The sort column is outside the range.');
    const presa = (l) => escondida(this.aba, l) || (this.aba.escondidas_a_mao || []).includes(l);
    const lugares = Array.from({ length: this.nl }, (_, i) => this.l + i).filter((l) => !presa(l));
    const pedaco = (l) => this.aba.linhas[l - 1].slice(this.c - 1, this.c - 1 + this.nc);
    if (this.getMergedRanges().length || lugares.some((l) => pedaco(l).some((c) => c.protegida))) {
      throw new Error('You are trying to edit a protected cell or object.');
    }
    const chave = (l) => this.aba.linhas[l - 1][column - 1].v;
    const compara = (a, b) => {
      const [x, y] = [chave(a), chave(b)];
      if (x === '' || y === '') return (x === '') - (y === '') || b - a;              // (a vazia vai para o fim)
      return (x < y ? -1 : x > y ? 1 : 0) * (ascending ? 1 : -1) || b - a;
    };
    let nova = lugares.slice().sort(compara);
    if (falhas.sort === 'errada') { falhas.sort = null; nova = nova.reverse(); }          // (uma vez: sai em outra ordem)
    const celulas = nova.map((l) => pedaco(l).map((c) => ({ ...c })));
    lugares.forEach((l, i) => celulas[i].forEach((c, j) => {
      if (c.f) c.f = descer(c.f, l - nova[i]);
      this.aba.linhas[l - 1][this.c - 1 + j] = c;
    }));
    if (falhas.sort === 'sem resposta') { falhas.sort = null; throw new Error('Service error: Spreadsheets'); }
    return this;
  }
  clearContent() {
    contar('clearContent');
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, fazer: (alvo) => digitar(alvo, '') }));
    return this;
  }
  clearDataValidations() {
    contar('clearDataValidations');
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, fazer: (alvo) => { delete alvo.regra; } }));
    return this;
  }
  setDataValidations(regras) {
    contar('setDataValidations');
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, fazer: (alvo) => {
      const regra = regras[l - this.l][c - this.c];
      if (regra) alvo.regra = regra.crua; else delete alvo.regra;
    } }));
    return this;
  }
  setFormula(f) {
    contar('setFormula');
    fila.push({ aba: this.aba, l: this.l, c: this.c, fazer: (alvo) => digitar(alvo, f) });
    return this;
  }
  createFilter() {
    contar('createFilter');
    if (this.aba.filtro) throw new Error("You can't create a filter in a sheet that already has a filter.");
    if (falhas.filtro > 0) { falhas.filtro--; throw new Error('Service error: Spreadsheets'); }
    this.aba.filtro = { l: this.l, c: this.c, nl: this.nl, nc: this.nc, criterios: {} };
    return new Filtro(this.aba);
  }
  getValue() { return this.getValues()[0][0]; }
  getValues() {
    contar('getValues'); flush();
    return this.mapa((c) => (typeof c.v === 'number' && ehFormatoDeData(c.n) ? novaData(instante(c.v)) : c.v));
  }
  getDisplayValues() { contar('getDisplayValues'); flush(); return this.mapa(mostrar); }
  getNotes() { contar('getNotes'); flush(); return this.mapa((c) => c.nota || ''); }
  pintar(metodo, fazer) {
    contar(metodo);
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, fazer }));
    return this;
  }
  setFontWeight(peso) { return this.pintar('setFontWeight', (alvo) => { alvo.peso = peso; }); }
  setFontSize(n) { return this.pintar('setFontSize', (alvo) => { alvo.tamanho = n; }); }
  setBackground(cor) { return this.pintar('setBackground', (alvo) => { alvo.fundo = cor; }); }
  setHorizontalAlignment(lado) { return this.pintar('setHorizontalAlignment', (alvo) => { alvo.alinhada = lado; }); }
  setBorder(...lados) {
    const [cor, estilo] = lados.splice(6);
    if (lados.length !== 6 || lados.some((x) => x !== true && x !== null) || !cor || !estilo) throw new Error('borda não imitada');
    return this.pintar('setBorder', (alvo) => {
      const nova = { ...alvo.bordas };
      if (lados[1] || lados[4]) nova.lados = `${cor} ${estilo}`;
      if (lados[2] || lados[5]) nova.embaixo = `${cor} ${estilo}`;
      alvo.bordas = nova;
    });
  }
  setNumberFormats(formatos) {
    contar('setNumberFormats');
    if (formatos.length !== this.nl || formatos.some((l) => l.length !== this.nc)) {
      throw new Error('The number of rows or columns in the data does not match the range.');
    }
    this.mapa((_, l, c) => fila.push({ aba: this.aba, l, c, formato: formatos[l - this.l][c - this.c] }));
    return this;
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
      crua: c.regra,
      getAllowInvalid: () => !!c.regra.avisa,
      getCriteriaType: () => ({ toString: () => c.regra.tipo }),
      getCriteriaValues: () => (c.regra.tipo === 'VALUE_IN_RANGE' ? [{
        getSheet: () => ({ getName: () => 'Listas' }), getA1Notation: () => 'A1:A9',
        getValues: () => c.regra.intervalo.map((v) => [v]),
      }, true] : [c.regra.valores, true]),
    } : null));
  }
}

const escondida = (aba, l) => !!aba.filtro && (aba.escondidas || []).includes(l);

/** Outra pessoa pôs ou tirou linhas: além do que "andar" muda, as fórmulas da aba (as que o teste não calcula) andam junto. */
function mexeram(aba, depois, n) {
  andar(aba, depois, n);
  const novo = (l) => (l <= depois ? l : n < 0 && l <= depois - n ? 0 : l + n);
  for (const c of aba.linhas.flat()) {
    if (!c.f || CALCULADA.test(c.f)) continue;
    c.f = c.f.replace(/("[^"]*")|(![$A-Z0-9:]+)|(\$?\b[A-Z]{1,3}\$?)(\d+)\b/g, (tudo, texto, fora, col, l) => (
      texto || fora ? tudo : novo(Number(l)) ? col + novo(Number(l)) : '#REF!'));
  }
}

/** Depois da linha dada entram (n > 0) ou saem (n < 0, a partir da seguinte) linhas: o que é preso ao número da linha anda. */
function andar(aba, depois, n) {
  const novo = (l) => (l <= depois ? l : n < 0 && l <= depois - n ? 0 : l + n);
  for (const linha of aba.linhas) mudarLinhas(linha, novo);
  for (const quais of ['escondidas', 'escondidas_a_mao']) if (aba[quais]) aba[quais] = aba[quais].map(novo).filter((l) => l);
  if (aba.alturas) {
    aba.alturas = Object.fromEntries(Object.entries(aba.alturas).map(([l, a]) => [novo(Number(l)), a]).filter(([l]) => l));
  }
  for (const f of [aba.filtro, ...(aba.condicional || [])]) {
    if (!f) continue;
    const ate = f.l + f.nl - 1;
    if (depois < f.l) f.l += n;                           // (o teste nunca apaga a primeira linha deles)
    else if (depois < ate) f.nl += n > 0 ? n : -Math.min(-n, ate - depois);
  }
}

/** Entram n linhas depois da dada, com o formato da linha "modelo". */
function porLinhas(aba, metodo, depois, n, modelo) {
  contar(metodo);
  esvaziar();
  if (!(depois >= 1 && n >= 1) || modelo > aba.linhas.length) throw new Error('Those rows are out of bounds.');
  aba.linhas.splice(depois, 0, ...Array.from({ length: n }, () => aba.linhas[modelo - 1]).map((linha) => linha.map((c) => {
    const nova = { v: '' };
    for (const nome of FORMATO) if (c[nome] !== undefined) nova[nome] = c[nome];
    return nova;
  })));
  andar(aba, depois, n);
  const m = falhas.do_metodo;                             // {..., feito: true}: as linhas entram, e só a resposta se perde
  if (m && m.feito && m.nome === metodo && chamadas[metodo] === m.vez) throw new Error('Service error: Spreadsheets');
}

/** Entra uma coluna depois da dada, com o formato da que está à esquerda; o que é preso ao número da coluna anda. */
function porColuna(aba, depois) {
  contar('insertColumnAfter');
  esvaziar();
  if (!(depois >= 1 && depois <= aba.linhas[0].length)) throw new Error('Those columns are out of bounds.');
  if (falhas.coluna) throw new Error('You are trying to edit a protected cell or object.');
  aba.linhas.forEach((linha) => {
    const nova = { v: '' };
    for (const nome of FORMATO) if (linha[depois - 1][nome] !== undefined) nova[nome] = linha[depois - 1][nome];
    linha.splice(depois, 0, nova);
  });
  const andou = (c) => (c <= depois ? c : c + 1);
  const chaves = (o) => o && Object.fromEntries(Object.entries(o).map(([c, v]) => [andou(Number(c)), v]));
  aba.larguras = chaves(aba.larguras);
  if (aba.arrays) aba.arrays = aba.arrays.map(andou);
  for (const f of [aba.filtro, ...(aba.condicional || [])]) {
    if (!f) continue;
    if (depois < f.c) f.c += 1;
    else if (depois < f.c + f.nc - 1) f.nc += 1;
  }
  if (aba.filtro) aba.filtro.criterios = chaves(aba.filtro.criterios);
}

function apagarLinhas(aba, l, n) {
  esvaziar();
  if (!(l >= 1 && n >= 1) || l + n - 1 > aba.linhas.length) throw new Error('Those rows are out of bounds.');
  if (n >= aba.linhas.length - (aba.congeladas || 0)) {
    throw new Error('Sorry, it is not possible to delete all non-frozen rows.');
  }
  if (aba.linhas.slice(l - 1, l - 1 + n).some((linha) => linha.some((c) => c.protegida))) {
    throw new Error('You are trying to edit a protected cell or object. Please contact the spreadsheet owner to remove '
      + 'protection if you need to edit.');
  }
  apagadas.push(...aba.linhas.splice(l - 1, n).map((linha) => linha.map((c) => c.v)));
  andar(aba, l - 1, -n);
}

const abaFalsa = (aba) => ({
  aba,
  getName: () => aba.nome,
  getMaxRows: () => aba.linhas.length,
  getMaxColumns: () => aba.linhas[0].length,
  getLastRow: () => aba.linhas.reduce((n, l, i) => (l.some((c) => c.v !== '' || c.f) ? i + 1 : n), 0),
  getLastColumn: () => Math.max(0, ...aba.linhas.map((l) => l.reduce((m, c, j) => (c.v !== '' || c.f ? j + 1 : m), 0))),
  getRange: (l, c, nl, nc) => new Intervalo(aba, l, c, nl, nc),
  getFilter: () => {
    contar('getFilter');
    if (falhas.getFilter && ordem.includes('setValues')) throw new Error('Service Spreadsheets failed while accessing document');
    return aba.filtro ? new Filtro(aba) : null;
  },
  isRowHiddenByFilter: (l) => { contar('isRowHiddenByFilter'); return escondida(aba, l); },
  isRowHiddenByUser: (l) => { contar('isRowHiddenByUser'); return (aba.escondidas_a_mao || []).includes(l); },
  getRowHeight: (l) => (aba.alturas || {})[l] || 21,
  setRowHeights: (l, n, altura) => {
    contar('setRowHeights');
    aba.alturas = aba.alturas || {};
    for (let i = 0; i < n; i++) aba.alturas[l + i] = altura;
  },
  insertRowsAfter: (depois, n) => porLinhas(aba, 'insertRowsAfter', depois, n, depois),
  insertRowsBefore: (antes, n) => porLinhas(aba, 'insertRowsBefore', antes - 1, n, planilha.antes_herda_de_cima ? antes - 1 : antes),
  deleteRow: (l) => { contar('deleteRow'); apagarLinhas(aba, l, 1); },
  insertColumnAfter: (depois) => porColuna(aba, depois),
  setFrozenRows: (n) => { contar('setFrozenRows'); aba.congeladas = n; },
  setFrozenColumns: (n) => { contar('setFrozenColumns'); aba.colunas_congeladas = n; },
  setHiddenGridlines: (sim) => { contar('setHiddenGridlines'); aba.sem_grade = sim; },
  setConditionalFormatRules: (regras) => { contar('setConditionalFormatRules'); aba.condicional = regras.map((r) => ({ ...r })); },
  setColumnWidth: (c, largura) => { contar('setColumnWidth'); aba.larguras = { ...aba.larguras, [c]: largura }; },
});

const contexto = vm.createContext({
  SpreadsheetApp: {
    openById: (id) => {
      contar('openById');
      if (falhas.abrir) throw new Error(falhas.abrir.replace('{id}', id));
      return {
        getName: () => planilha.titulo || '',
        getSheetByName: (nome) => {
          abertas.push(nome);
          const a = planilha.abas.find((x) => x.nome === nome);
          return a ? abaFalsa(a) : null;
        },
        getSheets: () => planilha.abas.map(abaFalsa),
        getNumSheets: () => planilha.abas.length,
        insertSheet: (nome, lugar) => {
          contar('insertSheet');
          esvaziar();
          if (planilha.abas.some((x) => x.nome.toLowerCase() === nome.toLowerCase())) {
            throw new Error('A sheet with the name "' + nome + '" already exists. Please enter another name.');
          }
          const { linhas, colunas } = planilha.nova || { linhas: 1000, colunas: 26 };
          const a = { nome, linhas: Array.from({ length: linhas }, () => Array.from({ length: colunas }, () => ({ v: '' }))) };
          planilha.abas.splice(lugar === undefined ? 1 : lugar, 0, a);      // (sem o lugar, entra depois da aba ativa)
          if (falhas.criou) throw new Error('Service error: Spreadsheets');      // (criou, e só a resposta se perde)
          return abaFalsa(a);
        },
        deleteSheet: (folha) => {
          contar('deleteSheet');
          esvaziar();
          const i = planilha.abas.indexOf(folha.aba);
          if (i < 0) throw new Error('The sheet does not exist.');
          planilha.abas.splice(i, 1);
        },
        getSpreadsheetTimeZone: () => planilha.fuso,
        getSpreadsheetLocale: () => planilha.idioma || 'en_US',
      };
    },
    flush: flush,
    newRichTextValue: novoRico,
    newConditionalFormatRule: () => ({
      whenFormulaSatisfied(formula) { this.formula = formula; return this; },
      setBackground(fundo) { this.fundo = fundo; return this; },
      setRanges([area]) { this.area = area; return this; },
      build() { return { formula: this.formula, fundo: this.fundo, l: this.area.l, c: this.area.c, nl: this.area.nl, nc: this.area.nc }; },
    }),
    BorderStyle: { SOLID: 'SOLID', SOLID_THICK: 'SOLID_THICK' },
    CopyPasteType: { PASTE_FORMAT: 'PASTE_FORMAT', PASTE_FORMULA: 'PASTE_FORMULA', PASTE_DATA_VALIDATION: 'PASTE_DATA_VALIDATION',
      PASTE_CONDITIONAL_FORMATTING: 'PASTE_CONDITIONAL_FORMATTING' },
  },
  Utilities: { formatDate: (d, fuso, formato) => { contar('formatDate'); return formatar(d, fuso, formato); } },
  // (o que o script guarda fica na planilha do teste, para valer no pedido seguinte)
  PropertiesService: {
    getScriptProperties: () => ({
      setProperty: (nome, texto) => { planilha.guardados = { ...planilha.guardados, [nome]: String(texto) }; },
      getProperty: (nome) => ((planilha.guardados || {})[nome] === undefined ? null : planilha.guardados[nome]),
      deleteProperty: (nome) => { if (planilha.guardados) delete planilha.guardados[nome]; },
    }),
  },
  Session: { getScriptTimeZone: () => 'Etc/GMT' },
  LockService: {
    getScriptLock: () => ({
      tryLock: () => { contar('tryLock'); return !falhas.ocupado; },
      releaseLock: () => {
        contar('releaseLock');
        if (caida()) fila.length = 0;                       // a planilha não voltou: o que estava na fila se perdeu
        if (fila.length) throw new Error('soltou a trava sem flush');
      },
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
esvaziar();
process.stdout.write(JSON.stringify({ respostas, planilha, tocadas, chamadas, ordem, apagadas, abertas }));
