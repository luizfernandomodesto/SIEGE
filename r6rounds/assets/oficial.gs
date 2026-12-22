/**
 * R6 Rounds: a ligação do programa com a planilha.
 *
 * Projeto solto (não fica preso à planilha), implantado como "App da Web" na conta de quem usa o
 * programa. A planilha continua privada: quem conversa com ela é este script, e só com a chave.
 *   "ler"    devolve as linhas da aba;
 *   "gravar" preenche só as células pedidas, e só se TODAS estiverem como o programa viu na leitura.
 * Nenhuma regra de jogo mora aqui: tudo isso fica no programa, que se atualiza sozinho.
 *
 * A chave abaixo é uma senha: não mostre este código para ninguém.
 */
const PLANILHA = '__PLANILHA__';
const CHAVE = '__CHAVE__';

const VERSAO = 1;
const ABA = 'Dados das Taticas';
const LINHAS_A_MAIS = 360;     // linhas em branco, depois do último time, que vão junto na leitura
const MAXIMO_DE_CELULAS = 20000;
const MAXIMO_DE_TEXTO = 300;
const ESPERA_MS = 20000;       // quanto espera outra gravação terminar
const FORMATO_DE_DATA = 'mm/dd/yy';

// As únicas colunas em que o script escreve (títulos só com letras e números, minúsculos, sem acento).
const JOGADORES = ['atom', 'gmz', 'hotancold', 'spiritz', 'kason'];
const COLUNAS_PERMITIDAS = new Set(
  ['teamname', 'roundurl', 'tier', 'map', 'bomb', 'side', 'worl', 'date', 'opkoropd', 'nome'].concat(
    ...JOGADORES.map((j) => ['kills', 'died', 'objetive', 'objetivo'].map((t) => j + t))));

/** O endereço aberto no navegador: não diz nada da planilha. */
function doGet() {
  return ContentService.createTextOutput('ok');
}

function doPost(e) {
  let resposta;
  try {
    resposta = atender_(e && e.postData ? e.postData.contents : '');
  } catch (erro) {
    resposta = erro && erro.recusa
      ? erro.recusa
      : { ok: false, erro: 'interno', mensagem: 'o script do Google parou: ' + limpo_(erro), diferentes: [] };
  }
  return ContentService.createTextOutput(JSON.stringify(resposta)).setMimeType(ContentService.MimeType.JSON);
}

function atender_(corpo) {
  let pedido = null;
  try {
    pedido = JSON.parse(corpo);
  } catch (erro) {
    pedido = null;                    // sem corpo ou torto: a mesma resposta de quem não tem a chave
  }
  if (!pedido || typeof pedido !== 'object' || !chaveCerta_(pedido.chave)) {
    throw recusa_('chave', 'a chave do programa não é a deste script');
  }
  if (pedido.acao === 'ler') return comTrava_(ler_);
  if (pedido.acao === 'gravar') return comTrava_(() => gravar_(pedido));
  throw recusa_('interno', 'este script é de uma versão antiga e não conhece o pedido do programa');
}

/** Um pedido de cada vez. A leitura também espera: no meio de uma gravação, veria um mapa pela metade. */
function comTrava_(fazer) {
  const trava = LockService.getScriptLock();
  if (!trava.tryLock(ESPERA_MS)) {
    throw recusa_('ocupado', 'outra gravação está em andamento nesta planilha: tente de novo daqui a pouco');
  }
  try {
    return fazer();
  } finally {
    trava.releaseLock();
  }
}

function chaveCerta_(chave) {
  if (CHAVE.length < 32 || typeof chave !== 'string' || chave.length !== CHAVE.length) return false;
  let diferenca = 0;
  for (let i = 0; i < CHAVE.length; i++) diferenca |= chave.charCodeAt(i) ^ CHAVE.charCodeAt(i);
  return diferenca === 0;
}

/** Erro com a resposta pronta: nada foi gravado (a não ser que "desfeito" venha false). */
function recusa_(codigo, mensagem, diferentes, extra) {
  const erro = new Error(codigo);
  erro.recusa = Object.assign({ ok: false, erro: codigo, mensagem: mensagem, diferentes: diferentes || [] }, extra);
  return erro;
}

/** A mensagem de um erro do Google, sem a chave, sem o id da planilha e sem endereços. */
function limpo_(erro) {
  let texto = String((erro && erro.message) || erro);
  for (const segredo of [CHAVE, PLANILHA]) texto = texto.split(segredo).join('...');
  return texto.replace(/https?:\/\/\S+/g, '...').slice(0, 200);
}

// ---------------------------------------------------------------- leitura

function abrir_() {
  let planilha;
  try {
    planilha = SpreadsheetApp.openById(PLANILHA);
  } catch (erro) {
    throw recusa_('interno', 'o Google não abriu a planilha: a conta que implantou o script tem que poder editar ela e ter '
      + 'dado a permissão das planilhas (' + limpo_(erro) + ')');
  }
  let aba = planilha.getSheetByName(ABA);
  if (!aba) {
    const parecidas = planilha.getSheets().filter((s) => titulo_(s.getName()) === titulo_(ABA));
    if (parecidas.length !== 1) throw recusa_('aba', 'não achei a aba "' + ABA + '" na planilha: o nome dela mudou?');
    aba = parecidas[0];
  }
  const formatadas = new Map();
  const fuso = planilha.getSpreadsheetTimeZone() || Session.getScriptTimeZone();
  return {
    aba: aba,
    /** Data no fuso da PLANILHA (o do script pode ser outro). Poucas datas diferentes: guarda as já feitas. */
    data: (quando, formato) => {
      const chave = formato + quando.getTime();
      if (!formatadas.has(chave)) formatadas.set(chave, Utilities.formatDate(quando, fuso, formato));
      return formatadas.get(chave);
    },
  };
}

function ler_() {
  const p = abrir_();
  const maximo = p.aba.getMaxRows();
  const cabecalho = lerCabecalho_(p);
  const time = cabecalho.findIndex((t) => titulo_(t) === 'teamname');
  if (time < 0) throw recusa_('cabecalho', 'não achei a coluna "Team Name" na linha 1 da aba "' + ABA + '"');
  let linhas = [];
  const formulas = [];
  if (maximo >= 2) {
    const times = p.aba.getRange(2, time + 1, maximo - 1, 1).getValues();
    let ultimo = times.length;
    while (ultimo > 0 && String(times[ultimo - 1][0]).trim() === '') ultimo--;
    const quantas = Math.min(maximo - 1, ultimo + LINHAS_A_MAIS);
    linhas = p.aba.getRange(2, 1, quantas, cabecalho.length).getValues().map((linha) => linha.map((v) => lido_(p, v)));
    const permitidas = cabecalho.map((t) => COLUNAS_PERMITIDAS.has(titulo_(t)));
    p.aba.getRange(1, 1, quantas + 1, cabecalho.length).getFormulas().forEach((linha, i) => linha.forEach((f, j) => {
      // (na linha 2, enche a coluna toda; na 1, pode encher a aba toda: é uma cópia de outra planilha)
      if (f && (i === 0 || permitidas[j])) formulas.push([i + 1, j + 1]);
    }));
  }
  return {
    ok: true, versao: VERSAO, aba: p.aba.getName(), cabecalho: cabecalho, primeira: 2, linhas: linhas,
    maximo: maximo, formulas: formulas,
  };
}

function lerCabecalho_(p) {
  const colunas = p.aba.getLastColumn();
  return colunas ? p.aba.getRange(1, 1, 1, colunas).getValues()[0].map((v) => String(lido_(p, v))) : [];
}

/** O valor de uma célula como o programa vê: número, true/false, texto, "" (vazia) ou data "AAAA-MM-DD". */
function lido_(p, valor) {
  if (valor === null || valor === undefined) return '';
  if (ehData_(valor)) return p.data(valor, 'yyyy-MM-dd');
  return ['number', 'boolean', 'string'].includes(typeof valor) ? valor : String(valor);
}

function ehData_(valor) {
  return Object.prototype.toString.call(valor) === '[object Date]';
}

/** Título só com letras e números, minúsculo e sem acento ("Round \nNumber" -> "roundnumber"). */
function titulo_(texto) {
  return String(texto).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

// ---------------------------------------------------------------- gravação

/**
 * {"titulos": {"3": "Round URL", ...}, "celulas": [[linha, coluna, antes, depois], ...],
 *  "conferir": [[linha, coluna, valor], ...]}
 * "conferir" (opcional) são células que têm que estar como o programa viu, mas em que não se escreve: o
 * time, o dia, o mapa e o número do round de cada linha. Pega a linha que mudou de lugar depois da leitura.
 */
function gravar_(pedido) {
  const titulos = pedido.titulos || {};
  const celulas = lista_(pedido.celulas, 4).map(
    (c) => ({ linha: c[0], coluna: c[1], antes: c[2] === null ? '' : c[2], depois: c[3] === null ? '' : c[3] }));
  const conferir = lista_(pedido.conferir || [], 3).map(
    (c) => ({ linha: c[0], coluna: c[1], antes: c[2] === null ? '' : c[2] }));
  if (!celulas.length) return { ok: true, gravadas: 0, nao_conferidas: [] };
  if (celulas.length > MAXIMO_DE_CELULAS) {
    throw recusa_('valor', 'células demais num envio só (' + celulas.length + ')');
  }
  const p = abrir_();
  conferirLugares_(p, titulos, celulas, conferir);
  conferirValores_(titulos, celulas);
  conferirPlanilha_(p, celulas, conferir);

  // Daqui para baixo grava. O Google guarda as gravações e só recusa um valor (lista fechada, célula
  // protegida) no flush: por isso ele fica dentro do try.
  let naoConferidas;
  try {
    escrever_(p, celulas, (c) => c.gravar);
    acertarDatas_(p, celulas);
    naoConferidas = diferentes_(p, celulas, 'depois');
  } catch (erro) {
    throw desfazer_(p, celulas, erro);
  }
  return { ok: true, gravadas: celulas.length, nao_conferidas: naoConferidas };
}

function lista_(valor, tamanho) {
  if (!Array.isArray(valor) || valor.some((c) => !Array.isArray(c) || c.length !== tamanho
      || !Number.isInteger(c[0]) || !Number.isInteger(c[1]))) {
    throw recusa_('valor', 'pedido de gravação torto');
  }
  return valor;
}

/** As colunas têm que ser permitidas e ter hoje o título que o programa viu; as linhas têm que existir. */
function conferirLugares_(p, titulos, celulas, conferir) {
  const maximo = p.aba.getMaxRows();
  const cabecalho = lerCabecalho_(p);
  const nome = (c) => String(titulos[c.coluna] === undefined ? '' : titulos[c.coluna]);
  const lugar = (c) => [c.linha, c.coluna, ''];
  let ruins = celulas.filter((c) => !COLUNAS_PERMITIDAS.has(titulo_(nome(c))));
  if (ruins.length) {
    throw recusa_('coluna', 'o script não escreve na coluna "' + nome(ruins[0]).replace(/\s+/g, ' ') + '"', ruins.map(lugar));
  }
  const todas = celulas.concat(conferir);
  ruins = todas.filter((c) => c.coluna < 1 || c.coluna > cabecalho.length
    || titulo_(cabecalho[c.coluna - 1]) !== titulo_(nome(c)));
  if (ruins.length) {
    throw recusa_('cabecalho', 'a coluna "' + nome(ruins[0]).replace(/\s+/g, ' ')
      + '" não está mais no lugar em que estava: as colunas da aba mudaram', ruins.map(lugar));
  }
  ruins = todas.filter((c) => c.linha < 2 || c.linha > maximo);
  if (ruins.length) throw recusa_('linha', 'a linha ' + ruins[0].linha + ' não existe na aba', ruins.map(lugar));
  const vistas = new Set();
  ruins = celulas.filter((c) => vistas.size === vistas.add(c.linha + ':' + c.coluna).size);
  if (ruins.length) throw recusa_('valor', 'a mesma célula veio duas vezes no pedido', ruins.map(lugar));
}

/** Só texto curto que não vira fórmula, número, true/false ou ""; data só na coluna Date (e vira número). */
function conferirValores_(titulos, celulas) {
  const ruins = [];
  for (const c of celulas) {
    c.gravar = c.depois;
    c.ehData = titulo_(titulos[c.coluna]) === 'date' && c.depois !== '';
    const texto = typeof c.depois === 'string';
    if (c.ehData) {
      c.gravar = texto ? serial_(c.depois) : null;
      if (c.gravar === null) ruins.push(c);
    } else if (texto ? c.depois.length > MAXIMO_DE_TEXTO || /^\s*[=+\-@]/.test(c.depois) || serial_(c.depois) !== null
      : typeof c.depois !== 'boolean' && !Number.isFinite(c.depois)) {
      ruins.push(c);
    }
  }
  if (ruins.length) {
    throw recusa_('valor', 'valor que o script não grava na célula ' + endereco_(ruins[0]),
      ruins.map((c) => [c.linha, c.coluna, c.antes]));
  }
}

/**
 * Célula sem fórmula, com o valor que o programa viu e, se ela tem uma lista fechada, com valor da lista.
 * Os valores são lidos por último: quem estiver digitando na planilha só passa despercebido no instante entre
 * essa leitura e a gravação (o Google não tem um "só grave se ainda for isto").
 */
function conferirPlanilha_(p, celulas, conferir) {
  const doTopo = p.aba.getRange(1, 1, 2, p.aba.getLastColumn()).getFormulas();
  const area = area_(p, celulas.concat(conferir));
  const formulas = area.intervalo.getFormulas();
  let foraDaLista = [];                // (lista que não dá para ler, ex.: aba apagada: a planilha é que decide)
  tentar_(() => {
    foraDaLista = foraDaLista_(p, celulas.filter((c) => typeof c.depois === 'string' && c.depois !== '' && !c.ehData));
  });
  const valores = area.intervalo.getValues();
  const agora = (c) => valores[c.linha - area.linha][c.coluna - area.coluna];
  const mudaram = celulas.concat(conferir).filter((c) => lido_(p, agora(c)) !== c.antes);
  if (mudaram.length) {
    throw recusa_('mudou', 'a planilha mudou depois da leitura (célula ' + endereco_(mudaram[0]) + ')',
      mudaram.map((c) => [c.linha, c.coluna, lido_(p, agora(c))]));
  }
  // Uma fórmula na linha 1 enche a aba para baixo e para a direita (IMPORTRANGE), e uma na linha 2, a coluna
  // (ARRAYFORMULA): as células de baixo parecem valor comum, e escrever numa delas quebra a fórmula.
  if (doTopo[0].some((f) => f)) {
    throw recusa_('formula', 'esta planilha é uma cópia que se atualiza sozinha (a linha 1 vem de uma fórmula): o '
      + 'script não escreve nela');
  }
  const comFormula = celulas.filter((c) => formulas[c.linha - area.linha][c.coluna - area.coluna]
    || doTopo[1][c.coluna - 1]);
  if (comFormula.length) {
    throw recusa_('formula', 'a célula ' + endereco_(comFormula[0]) + ' vem de uma fórmula: o script não escreve nela',
      comFormula.map((c) => [c.linha, c.coluna, c.antes]));
  }
  if (foraDaLista.length) {
    throw recusa_('valor', 'a lista da célula ' + endereco_(foraDaLista[0]) + ' não tem "' + foraDaLista[0].depois + '"',
      foraDaLista.map((c) => [c.linha, c.coluna, c.antes]));
  }
  for (const c of celulas) c.cru = agora(c);
}

/**
 * Lista fechada que RECUSA o que não está nela (a que só avisa aceita). Só separa o que com certeza não
 * está na lista, sem olhar maiúscula nem espaço: na dúvida quem decide é a planilha, na gravação.
 */
function foraDaLista_(p, celulas) {
  const listas = new Map();
  const fora = [];
  const simples = (v) => String(v).trim().toLowerCase();
  for (const grupo of linhasSeguidas_(celulas)) {
    const area = area_(p, grupo);
    const regras = area.intervalo.getDataValidations();
    grupo.forEach((c) => {
      const regra = regras[c.linha - area.linha][c.coluna - area.coluna];
      if (!regra || regra.getAllowInvalid()) return;
      const tipo = String(regra.getCriteriaType());
      const origem = regra.getCriteriaValues()[0];
      let aceitos = null;
      if (tipo === 'VALUE_IN_LIST') {
        aceitos = origem.map(simples);
      } else if (tipo === 'VALUE_IN_RANGE') {
        const chave = origem.getSheet().getName() + '!' + origem.getA1Notation();
        if (!listas.has(chave)) listas.set(chave, [].concat(...origem.getValues()).map(simples));
        aceitos = listas.get(chave);
      }
      if (aceitos && !aceitos.includes(simples(c.depois))) fora.push(c);
    });
  }
  return fora;
}

/** Separa as células em grupos de linhas seguidas: dois mapas longe um do outro não fazem ler as linhas do meio. */
function linhasSeguidas_(celulas) {
  const grupos = [];
  let ultima = -1;
  for (const c of celulas.slice().sort((a, b) => a.linha - b.linha)) {
    if (c.linha > ultima + 1) grupos.push([]);
    grupos[grupos.length - 1].push(c);
    ultima = c.linha;
  }
  return grupos;
}

/** Grava em retângulos cheios: nenhuma célula fora das pedidas é tocada. Termina com tudo na planilha. */
function escrever_(p, celulas, valor) {
  for (const r of retangulos_(celulas)) {
    p.aba.getRange(r.linha, r.coluna, r.linhas.length, r.linhas[0].length)
      .setValues(r.linhas.map((linha) => linha.map(valor)));
  }
  SpreadsheetApp.flush();
}

/**
 * A data é gravada como número de série (dias desde 30/12/1899: não depende de fuso nem de idioma). Numa
 * célula sem formato de data ela apareceria como "46204": põe o formato da última data da mesma coluna.
 */
function acertarDatas_(p, celulas) {
  const datas = celulas.filter((c) => c.ehData);
  if (!datas.length) return;
  const area = area_(p, datas);
  const valores = area.intervalo.getValues();
  const semFormato = datas.filter((c) => !ehData_(valores[c.linha - area.linha][c.coluna - area.coluna]));
  if (!semFormato.length) return;
  const formatos = area.intervalo.getNumberFormats();
  for (const c of semFormato) c.formatoDeAntes = formatos[c.linha - area.linha][c.coluna - area.coluna];
  for (const r of retangulos_(semFormato)) {
    const coluna = p.aba.getRange(2, r.coluna, p.aba.getMaxRows() - 1, 1).getValues();
    let modelo = coluna.length - 1;
    while (modelo >= 0 && !ehData_(coluna[modelo][0])) modelo--;
    p.aba.getRange(r.linha, r.coluna, r.linhas.length, r.linhas[0].length)
      .setNumberFormat(modelo < 0 ? FORMATO_DE_DATA : p.aba.getRange(modelo + 2, r.coluna).getNumberFormat());
  }
  SpreadsheetApp.flush();
}

/**
 * A gravação falhou no meio: volta cada célula que mudou para o valor de antes e confere. Devolve o erro
 * a mostrar, com "desfeito" (false: sobrou célula com o valor novo, listada em "diferentes").
 */
function desfazer_(p, celulas, motivo) {
  const falha = limpo_(motivo);
  const citada = celulas.find((c) => new RegExp('\\b' + endereco_(c) + '\\b').test(falha));
  const onde = citada ? ' na célula ' + endereco_(citada) : '';
  let sobraram = null;
  for (const deUmaEmUma of [false, true]) {
    try {
      tentar_(() => SpreadsheetApp.flush());         // o que ficou na fila da gravação que falhou
      const mudadas = new Set(diferentes_(p, celulas, 'antes').map((d) => d[0] + ':' + d[1]));
      const voltar = celulas.filter((c) => mudadas.has(c.linha + ':' + c.coluna));
      for (const r of deUmaEmUma ? voltar.map((c) => [c]) : retangulos_(voltar).map((q) => [].concat(...q.linhas))) {
        tentar_(() => escrever_(p, r, (c) => deVolta_(p, c.cru)));
      }
      for (const c of celulas.filter((d) => d.formatoDeAntes !== undefined)) {
        tentar_(() => p.aba.getRange(c.linha, c.coluna).setNumberFormat(c.formatoDeAntes));
      }
      SpreadsheetApp.flush();
      sobraram = diferentes_(p, celulas, 'antes');
    } catch (erro) {
      sobraram = null;
    }
    if (sobraram && !sobraram.length) {
      return recusa_('interno', 'a planilha recusou a gravação' + onde + ' e nada ficou gravado (' + falha + ')',
        citada ? [[citada.linha, citada.coluna, citada.antes]] : [], { desfeito: true });
    }
  }
  return recusa_('interno', 'a planilha recusou a gravação no meio' + onde + ' e não deu para desfazer tudo: '
    + (sobraram ? sobraram.length + ' célula(s) ficaram com outro valor' : 'confira as linhas do envio')
    + ' (' + falha + ')', sobraram || [], { desfeito: false });
}

/** O valor cru de antes, pronto para gravar de volta com o mesmo tipo. */
function deVolta_(p, cru) {
  if (ehData_(cru)) {
    const partes = p.data(cru, 'yyyy-MM-dd HH:mm:ss').split(' ');
    const [h, m, s] = partes[1].split(':').map(Number);
    const dias = serial_(partes[0], true);
    return dias + (h * 3600 + m * 60 + s) / 86400;
  }
  return typeof cru === 'string' && /^[=+\-@']/.test(cru) ? "'" + cru : cru;       // texto continua texto
}

function tentar_(fazer) {
  try {
    fazer();
  } catch (erro) {
    // a conferência que vem depois é que diz se deu certo
  }
}

/** As células que agora não têm o valor pedido (campo "antes" ou "depois"): [[linha, coluna, valor], ...]. */
function diferentes_(p, celulas, campo) {
  const area = area_(p, celulas);
  const valores = area.intervalo.getValues();
  return celulas.map((c) => [c, lido_(p, valores[c.linha - area.linha][c.coluna - area.coluna])])
    .filter(([c, agora]) => agora !== c[campo]).map(([c, agora]) => [c.linha, c.coluna, agora]);
}

/** O menor retângulo que tem todas as células (para ler de uma vez só). */
function area_(p, celulas) {
  let [linha, coluna, ateLinha, ateColuna] = [Infinity, Infinity, 0, 0];
  for (const c of celulas) {
    linha = Math.min(linha, c.linha);
    coluna = Math.min(coluna, c.coluna);
    ateLinha = Math.max(ateLinha, c.linha);
    ateColuna = Math.max(ateColuna, c.coluna);
  }
  return {
    linha: linha, coluna: coluna,
    intervalo: p.aba.getRange(linha, coluna, ateLinha - linha + 1, ateColuna - coluna + 1),
  };
}

/** Junta as células vizinhas em retângulos cheios: {linha, coluna, linhas: [[célula, ...], ...]}. */
function retangulos_(celulas) {
  const emOrdem = celulas.slice().sort((a, b) => a.linha - b.linha || a.coluna - b.coluna);
  const pedacos = [];
  for (const c of emOrdem) {
    const ultimo = pedacos[pedacos.length - 1];
    const vizinha = ultimo && ultimo[ultimo.length - 1];
    if (vizinha && vizinha.linha === c.linha && vizinha.coluna === c.coluna - 1) ultimo.push(c);
    else pedacos.push([c]);
  }
  const prontos = [];
  const abertos = new Map();         // colunas do pedaço -> o retângulo que ainda pode crescer para baixo
  for (const pedaco of pedacos) {
    const colunas = pedaco[0].coluna + ':' + pedaco.length;
    const acima = abertos.get(colunas);
    if (acima && acima.linha + acima.linhas.length === pedaco[0].linha) {
      acima.linhas.push(pedaco);
    } else {
      const novo = { linha: pedaco[0].linha, coluna: pedaco[0].coluna, linhas: [pedaco] };
      abertos.set(colunas, novo);
      prontos.push(novo);
    }
  }
  return prontos;
}

/** "2026-07-01" -> 46204 (dias desde 30/12/1899); null se não é um dia do calendário entre 2000 e 2100. */
function serial_(texto, qualquerAno) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(texto);
  if (!m) return null;
  const dia = new Date(Date.UTC(+m[1], m[2] - 1, +m[3]));
  if (dia.toISOString().slice(0, 10) !== texto) return null;
  if (!qualquerAno && (+m[1] < 2000 || +m[1] > 2100)) return null;
  return Math.round((dia.getTime() - Date.UTC(1899, 11, 30)) / 86400000);
}

/** {linha: 12, coluna: 28} -> "AB12". */
function endereco_(celula) {
  let letras = '';
  for (let n = celula.coluna; n > 0; n = Math.floor((n - 1) / 26)) {
    letras = String.fromCharCode(65 + (n - 1) % 26) + letras;
  }
  return letras + celula.linha;
}
