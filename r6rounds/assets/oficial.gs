/**
 * R6 Rounds: a ligação do programa com a planilha.
 *
 * Projeto solto (não fica preso à planilha), implantado como "App da Web" na conta de quem usa o
 * programa. A planilha continua privada: quem conversa com ela é este script, e só com a chave.
 *   "ler"    devolve as linhas da aba "Dados das Taticas";
 *   "gravar" preenche só as células pedidas, e só se TODAS estiverem como o programa viu na leitura;
 *   "ler_homepage" e "gravar_homepage" fazem o mesmo na tabela da aba "(Scrim) Homepage", uma linha por mapa. A
 *   linha nova ganha o formato, as caixinhas e as fórmulas dos ícones da linha de cima.
 * Nenhuma regra de jogo mora aqui: tudo isso fica no programa, que se atualiza sozinho.
 *
 * A chave abaixo é uma senha: não mostre este código para ninguém.
 */
const PLANILHA = '__PLANILHA__';
const CHAVE = '__CHAVE__';

const VERSAO = 3;                      // (3: os personagens, "Atom OP" a "Kas OP")
const ABA = 'Dados das Taticas';
const ABA_HOMEPAGE = '(Scrim) Homepage';
const LINHAS_ATE_A_TABELA = 200;       // a tabela da Homepage começa embaixo das estatísticas: procura até aqui
const LINHAS_A_MAIS = 360;     // linhas em branco, depois do último time, que vão junto na leitura
const MAXIMO_DE_CELULAS = 20000;
const MAXIMO_DE_TEXTO = 300;
const ESPERA_MS = 20000;       // quanto espera outra gravação terminar
const PROCURA_MS = 5000;       // quanto procura uma linha da Homepage que o filtro não esteja escondendo
const FORMATO_DE_DATA = 'mm/dd/yy';

// As únicas colunas em que o script escreve (títulos só com letras e números, minúsculos, sem acento).
const JOGADORES = ['atom', 'gmz', 'hotancold', 'spiritz', 'kason'];
const COLUNAS_PERMITIDAS = new Set(
  // (o Tier: o programa não escreve mais nele, mas a versão 0.17.50 ainda manda, e tem que continuar funcionando)
  ['teamname', 'roundurl', 'tier', 'map', 'bomb', 'side', 'worl', 'date', 'opkoropd', 'nome',
    'atomop', 'gomezop', 'hotop', 'spiop', 'kasop'].concat(
    ...JOGADORES.map((j) => ['kills', 'died', 'objetive', 'objetivo'].map((t) => j + t))));
// Na Homepage, os títulos da tabela; os bans têm um título só para cada três ("100T BANS", com o ícone ao lado de cada um).
const TITULOS_HOMEPAGE = ['day', 'team', 'map', 'atk', 'def', 'result', 'vodlink'];
const GRUPOS_DE_BANS = ['100tbans', 'enemybans'];
const ENCHE_A_COLUNA = /ARRAYFORMULA|IMPORTRANGE|QUERY|FILTER|MAP\(|^=\s*\{/i;     // na 1ª linha da tabela: a fórmula é da coluna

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
  if (pedido.acao === 'gravar') return comTrava_(() => gravar_(pedido, abrir_));
  if (pedido.acao === 'ler_homepage') return comTrava_(lerHomepage_);
  if (pedido.acao === 'gravar_homepage') return comTrava_(() => gravar_(pedido, abrirHomepage_));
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

/** A aba "Dados das Taticas": os títulos na linha 1. */
function abrir_() {
  const p = abrirAba_(ABA);
  const colunas = p.aba.getLastColumn();
  p.titulos = colunas ? p.aba.getRange(1, 1, 1, colunas).getValues()[0].map((v) => String(lido_(p, v))) : [];
  return Object.assign(p, {
    linhaDosTitulos: 1, permitidas: COLUNAS_PERMITIDAS, colunaDeData: 'date', link: 0, homepage: false,
  });
}

function abrirAba_(nome) {
  let planilha;
  try {
    planilha = SpreadsheetApp.openById(PLANILHA);
  } catch (erro) {
    throw recusa_('interno', 'o Google não abriu a planilha: a conta que implantou o script tem que poder editar ela e ter '
      + 'dado a permissão das planilhas (' + limpo_(erro) + ')');
  }
  let aba = planilha.getSheetByName(nome);
  if (!aba) {
    const parecidas = planilha.getSheets().filter((s) => titulo_(s.getName()) === titulo_(nome));
    if (parecidas.length !== 1) throw recusa_('aba', 'não achei a aba "' + nome + '" na planilha: o nome dela mudou?');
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
  const cabecalho = p.titulos;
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

// ---------------------------------------------------------------- a tabela da Homepage

/**
 * A aba da Homepage, com a tabela achada pelos títulos (DAY, TEAM, MAP, ATK, DEF, RESULT e VOD LINK na mesma linha).
 * Os títulos dos bans saem com o lado e o número: "ATK 100T BANS 1" é o 1º nome embaixo do "100T BANS" do ATK, e
 * "ícone ..." é a coluna da fórmula do ícone, ao lado dele.
 */
function abrirHomepage_() {
  const p = abrirAba_(ABA_HOMEPAGE);
  const colunas = p.aba.getLastColumn();
  const topo = colunas ? p.aba.getRange(1, 1, Math.min(LINHAS_ATE_A_TABELA, p.aba.getMaxRows()), colunas).getValues()
    .map((linha) => linha.map((v) => String(lido_(p, v)))) : [];
  const i = topo.findIndex((linha) => {
    const nomes = linha.map(titulo_);
    return TITULOS_HOMEPAGE.every((t) => nomes.includes(t));
  });
  if (i < 0) {
    throw recusa_('cabecalho', 'não achei a tabela da aba "' + ABA_HOMEPAGE + '" (uma linha com os títulos DAY, TEAM, MAP, '
      + 'ATK, DEF, RESULT e VOD LINK)');
  }
  // A tabela vai do DAY até a última caixinha (OPK & OPD, Bomb Stats...). Mais à direita, na mesma linha, estão as listas
  // dos ícones, com os títulos "ATK" e "DEF": ficam sem título aqui.
  const crus = topo[i].map(titulo_);
  const primeira = crus.indexOf('day');
  const link = crus.indexOf('vodlink', primeira);
  const lista = crus.findIndex((t, j) => j > link && (t === 'atk' || t === 'def'));
  let ultima = (lista < 0 ? crus.length : lista) - 1;
  while (!crus[ultima]) ultima--;
  const titulos = topo[i].map((t, j) => (j >= primeira && j <= ultima ? t : ''));
  const cabecalho = titulos.slice();
  const icones = [];
  const achados = [];
  let lado = '';
  cabecalho.forEach((texto, j) => {
    const nome = titulo_(texto);
    if (nome === 'atk' || nome === 'def') lado = nome;
    if (!GRUPOS_DE_BANS.includes(nome) || !lado) return;
    const seis = cabecalho.slice(j, j + 6);
    if (seis.length < 6 || seis.slice(1).some((t) => titulo_(t))) {
      throw recusa_('cabecalho', 'os bans da Homepage não estão mais em 3 pares de nome e ícone: as colunas mudaram');
    }
    achados.push(lado + nome);
    for (let k = 0; k < 3; k++) {
      titulos[j + 2 * k] = lado.toUpperCase() + ' ' + texto.trim() + ' ' + (k + 1);
      titulos[j + 2 * k + 1] = 'ícone ' + titulos[j + 2 * k];
      icones.push(j + 2 * k + 2);
    }
  });
  const nomes = titulos.map(titulo_);
  const permitidas = new Set(TITULOS_HOMEPAGE);
  for (const l of ['atk', 'def']) {
    for (const g of GRUPOS_DE_BANS) for (const n of [1, 2, 3]) permitidas.add(l + g + n);
  }
  if (achados.length !== 4 || new Set(achados).size !== 4
      || [...permitidas].some((t) => nomes.filter((x) => x === t).length !== 1)) {
    throw recusa_('cabecalho', 'as colunas da tabela da Homepage mudaram: falta uma, ou há duas com o mesmo título');
  }
  Object.assign(p, {
    titulos: titulos, linhaDosTitulos: i + 1, permitidas: permitidas, colunaDeData: 'day', homepage: true,
    link: link + 1, icones: icones, primeiraColuna: primeira + 1, colunas: ultima + 1,
  });
  // Uma cópia que se atualiza sozinha: o IMPORTRANGE de cima enche a tabela, e escrever no meio dela a apaga
  if (p.aba.getRange(i + 1, 1, 1, colunas).getFormulas()[0].some((f) => /IMPORTRANGE/i.test(f))) {
    throw recusa_('formula', 'esta planilha é uma cópia que se atualiza sozinha: o script não escreve nela');
  }
  return p;
}

/** As linhas da tabela, até a última com alguma coisa (fora as colunas de fórmula e as caixinhas). */
function lerHomepage_() {
  const p = abrirHomepage_();
  const primeira = p.linhaDosTitulos + 1;
  const linhas = linhasDaTabela_(p);
  const usadas = colunasUsadas_(p);
  const formulas = [];
  p.aba.getRange(p.linhaDosTitulos, 1, linhas.length + 1, p.colunas).getFormulas().forEach((linha, i) => linha.forEach(
    (f, j) => {
      if (f && usadas[j]) formulas.push([p.linhaDosTitulos + (i === 1 && ENCHE_A_COLUNA.test(f) ? 0 : i), j + 1]);
    }));
  return {
    ok: true, versao: VERSAO, aba: p.aba.getName(), cabecalho: p.titulos, titulo: p.linhaDosTitulos, primeira: primeira,
    linhas: linhas, maximo: p.aba.getMaxRows(), formulas: formulas,
  };
}

function colunasUsadas_(p) {
  return p.titulos.map((t) => p.permitidas.has(titulo_(t)) || titulo_(t) === 'tier');     // (na Homepage ele não é permitido)
}

function linhasDaTabela_(p) {
  const quantas = p.aba.getMaxRows() - p.linhaDosTitulos;
  if (quantas < 1) return [];
  const usadas = colunasUsadas_(p);
  const area = p.aba.getRange(p.linhaDosTitulos + 1, 1, quantas, p.colunas);
  const linhas = area.getValues().map((linha) => linha.map((v) => lido_(p, v)));
  let ultima = linhas.length;
  while (ultima > 0 && !linhas[ultima - 1].some((v, j) => usadas[j] && String(v).trim() !== '')) ultima--;
  if (!ultima) return [];
  const links = p.aba.getRange(p.linhaDosTitulos + 1, p.link, ultima, 1).getRichTextValues();
  return linhas.slice(0, ultima).map((linha, i) => {
    linha[p.link - 1] = enderecoDoLink_(links[i][0], linha[p.link - 1]);
    return linha;
  });
}

/** O endereço do link da célula ("Link" -> "https://..."); sem link, o texto dela. */
function enderecoDoLink_(rico, texto) {
  if (!rico) return texto;
  if (rico.getLinkUrl()) return rico.getLinkUrl();
  const partes = rico.getRuns().map((r) => r.getLinkUrl()).filter((u) => u);
  return partes.length ? partes.join(' ') : texto;
}

/**
 * As linhas novas têm que ser as primeiras livres, seguidas e vazias, e vir com o dia. Se a aba acabou, ganha linhas
 * em branco no fim.
 */
function conferirNovas_(p, novas, celulas) {
  if (!novas.length) return;
  const livre = p.linhaDosTitulos + 1 + linhasDaTabela_(p).length;
  if (novas.some((linha, i) => linha !== livre + i)) {
    throw recusa_('mudou', 'a tabela da Homepage mudou depois da leitura: a primeira linha livre agora é a ' + livre);
  }
  const comDia = new Set(celulas.filter((c) => c.ehData).map((c) => c.linha));
  if (novas.some((linha) => !comDia.has(linha))) throw recusa_('valor', 'uma linha nova da Homepage veio sem o dia');
  const faltam = novas[novas.length - 1] - p.aba.getMaxRows();
  if (faltam > 0) p.aba.insertRowsAfter(p.aba.getMaxRows(), faltam);
}

/**
 * Tudo o que as linhas novas copiam, lido ANTES da última conferência da planilha: depois dela só se grava. O modelo é
 * a última linha com os 12 ícones, o link e as caixinhas que o filtro não esteja escondendo (o Google não copia linha
 * escondida); sem nenhuma assim, a última com os 12 ícones: a linha começada à mão pode não ter o resto.
 */
function lerModelo_(p, novas, celulas) {
  const topo = p.linhaDosTitulos + 1;
  const largura = p.colunas - p.primeiraColuna + 1;
  const formulas = p.aba.getRange(topo, 1, p.aba.getMaxRows() - topo + 1, p.colunas).getFormulas();
  const comIcones = formulas.map((f, i) => i + topo).filter((n) => p.icones.every((c) => formulas[n - topo][c - 1]));
  const depois = p.aba.getRange(topo, p.link, formulas.length, p.colunas - p.link + 1);
  const [valores, regras] = [depois.getValues(), depois.getDataValidations()];
  const inteira = (n) => String(valores[n - topo][0]).trim() !== '' && regras[n - topo].some(ehCaixinha_);
  const procura = comIcones.filter((n) => !inteira(n)).concat(comIcones.filter(inteira));
  const filtrada = comIcones.length && p.aba.getFilter();
  const fim = Date.now() + PROCURA_MS;
  p.modelo = 0;
  while (procura.length && !p.modelo && Date.now() < fim) {
    const linha = procura.pop();
    if (!filtrada || !p.aba.isRowHiddenByFilter(linha)) p.modelo = linha;
  }
  p.escondido = !!filtrada && !p.modelo;
  if (novas.length) {
    const area = p.aba.getRange(novas[0], p.primeiraColuna, novas.length, largura);
    p.regras = area.getDataValidations();
    p.formulas = novas.map((n) => formulas[n - topo]);
  }
  // A linha que ele começou à mão (só o dia e o time, por exemplo) pode não ter as fórmulas dos ícones, e a coluna do
  // nome do ban fica escondida: sem o ícone, não se vê o ban. Cada ban gravado nela ganha a fórmula ao lado, se a célula
  // estiver vazia (``conferirPlanilha_``).
  p.semIcone = celulas.filter((c) => p.icones.includes(c.coluna + 1) && !novas.includes(c.linha)
    && !formulas[c.linha - topo][c.coluna]).map((c) => ({ linha: c.linha, coluna: c.coluna + 1 }));
  p.caixinhas = [];
  if (!p.modelo) return;
  p.caixinhas = p.aba.getRange(p.modelo, p.primeiraColuna, 1, largura).getDataValidations()[0]
    .map((regra, j) => (ehCaixinha_(regra) ? p.primeiraColuna + j : 0)).filter((c) => c);
  p.altura = p.aba.getRowHeight(p.modelo);
  p.linkModelo = p.aba.getRange(p.modelo, p.link).getRichTextValue();
}

function ehCaixinha_(regra) {
  return !!regra && String(regra.getCriteriaType()) === 'CHECKBOX';
}

/** Deixa as linhas novas como o modelo: o formato, as caixinhas (desmarcadas), a altura e as fórmulas dos ícones. */
function prepararNovas_(p, novas) {
  if (!novas.length || !p.modelo) return;
  const largura = p.colunas - p.primeiraColuna + 1;
  const tipos = SpreadsheetApp.CopyPasteType;
  const de = p.aba.getRange(p.modelo, p.primeiraColuna, 1, largura);
  const para = p.aba.getRange(novas[0], p.primeiraColuna, novas.length, largura);
  de.copyTo(para, tipos.PASTE_FORMAT, false);
  de.copyTo(para, tipos.PASTE_DATA_VALIDATION, false);
  for (const c of p.icones) {
    p.aba.getRange(p.modelo, c).copyTo(p.aba.getRange(novas[0], c, novas.length, 1), tipos.PASTE_FORMULA, false);
  }
  for (const c of p.caixinhas) p.aba.getRange(novas[0], c, novas.length, 1).setValues(novas.map(() => [false]));
  p.aba.setRowHeights(novas[0], novas.length, p.altura);
}

function porIcones_(p) {
  if (!p.modelo) return;
  for (const { linha, coluna } of p.semIcone) {
    p.aba.getRange(p.modelo, coluna).copyTo(p.aba.getRange(linha, coluna), SpreadsheetApp.CopyPasteType.PASTE_FORMULA,
      false);
  }
}

/** A gravação falhou: as linhas novas voltam a ser o que eram, vazias ou só com os ícones e as caixinhas. */
function limparNovas_(p, novas) {
  if (!novas.length) return;
  tentar_(() => {
    const area = p.aba.getRange(novas[0], p.primeiraColuna, novas.length, p.colunas - p.primeiraColuna + 1);
    area.clearDataValidations();
    for (let c = p.primeiraColuna; c <= p.colunas; c++) {
      if (!p.comFormulaNoTitulo.has(c)) p.aba.getRange(novas[0], c, novas.length, 1).clearContent();
    }
    novas.forEach((linha, i) => p.icones.filter((c) => p.formulas[i][c - 1]).forEach(
      (c) => p.aba.getRange(linha, c).setFormula(p.formulas[i][c - 1])));
    area.setDataValidations(p.regras);
    p.valores.forEach((linha, i) => linha.forEach((v, j) => {
      if (v === false) p.aba.getRange(novas[i], p.primeiraColuna + j).setValues([[false]]);
    }));
    SpreadsheetApp.flush();
  });
}

/** O que dizer dos ícones e das caixinhas que não chegaram às linhas ("" se estão lá). Um erro aqui não desfaz nada. */
function avisoDosIcones_(p, novas) {
  const copie = ': tire o filtro e copie da linha de cima';
  if (!p.modelo) {
    if (!p.escondido || !(novas.length || p.semIcone.length)) return '';
    return 'as linhas da Homepage ficaram sem os ícones dos bans' + (novas.length ? ' e as novas, sem as caixinhas' : '')
      + ' (a tabela está filtrada?)' + copie;
  }
  if (!novas.length) return '';
  const formulas = p.aba.getRange(novas[0], 1, novas.length, p.colunas).getFormulas();
  const faltam = [formulas.every((linha) => p.icones.every((c) => linha[c - 1])) ? '' : 'sem os ícones dos bans',
    p.caixinhas.length ? '' : 'sem as caixinhas'].filter((f) => f);
  return faltam.length ? 'as linhas novas da Homepage entraram ' + faltam.join(' e ') + copie : '';
}

/**
 * O filtro da tabela acaba na última linha de antes, e as novas ficariam de fora na hora de ordenar pelo dia: refaz o
 * filtro até elas, com as mesmas escolhas. Devolve um aviso se não deu ("" se está tudo certo).
 */
function estenderFiltro_(p, novas) {
  const filtro = novas.length ? p.aba.getFilter() : null;
  if (!filtro) return '';
  const area = filtro.getRange();
  const [linha, coluna, largura, ate] = [area.getRow(), area.getColumn(), area.getNumColumns(), area.getLastRow()];
  const ultima = novas[novas.length - 1];
  if (ate >= ultima || linha !== p.linhaDosTitulos) return '';
  const aviso = 'o filtro da Homepage vai só até a linha ' + ate + ': estenda até a ' + ultima + ' antes de ordenar';
  if (ate !== novas[0] - 1) return aviso;
  const refazer = (fim) => {
    const novo = p.aba.getRange(linha, coluna, fim - linha + 1, largura).createFilter();
    const perdidas = escolhas.map((e, j) => j).filter(
      (j) => escolhas[j] && !tentar_(() => novo.setColumnFilterCriteria(coluna + j, escolhas[j])));
    SpreadsheetApp.flush();
    return perdidas.length ? 'o filtro da Homepage perdeu a escolha da coluna ' + perdidas.map(
      (j) => p.titulos[coluna + j - 1].replace(/\s+/g, ' ').trim() || coluna + j).join(', ') + ': escolha de novo' : '';
  };
  let escolhas = [];
  let tirando = false;
  try {
    escolhas = Array.from({ length: largura }, (_, j) => filtro.getColumnFilterCriteria(coluna + j));
    tirando = true;
    filtro.remove();
    return refazer(ultima);
  } catch (erro) {
    let perdeu = 'confira se as escolhas dele ainda estão lá';
    tentar_(() => {
      const meio = p.aba.getFilter();
      if (meio && meio.getRange().getLastRow() !== ate) meio.remove();
      if (!p.aba.getFilter()) perdeu = refazer(ate);
    });
    let ficou = !tirando;
    if (!tentar_(() => { ficou = !!p.aba.getFilter(); }) && tirando) {
      return 'o filtro da Homepage pode ter saído: confira e, se preciso, crie de novo em Dados > Criar um filtro';
    }
    return ficou ? [aviso, perdeu].filter((a) => a).join('; ')
      : 'o filtro da Homepage saiu e não consegui pôr de volta: crie de novo em Dados > Criar um filtro';
  }
}

// ---------------------------------------------------------------- gravação

/**
 * {"titulos": {"3": "Round URL", ...}, "celulas": [[linha, coluna, antes, depois], ...],
 *  "conferir": [[linha, coluna, valor], ...], "novas": [464, 465]}
 * "conferir" (opcional) são células que têm que estar como o programa viu, mas em que não se escreve: o
 * time, o dia, o mapa e o número do round de cada linha. Pega a linha que mudou de lugar depois da leitura.
 * "novas" (só na Homepage) são as linhas que o programa acrescenta embaixo da última.
 */
function gravar_(pedido, abrir) {
  const titulos = pedido.titulos || {};
  const celulas = lista_(pedido.celulas, 4).map(
    (c) => ({ linha: c[0], coluna: c[1], antes: c[2] === null ? '' : c[2], depois: c[3] === null ? '' : c[3] }));
  const conferir = lista_(pedido.conferir || [], 3).map(
    (c) => ({ linha: c[0], coluna: c[1], antes: c[2] === null ? '' : c[2] }));
  if (!celulas.length) return { ok: true, gravadas: 0, nao_conferidas: [] };
  if (celulas.length > MAXIMO_DE_CELULAS) {
    throw recusa_('valor', 'células demais num envio só (' + celulas.length + ')');
  }
  const novas = pedido.novas || [];
  if (!Array.isArray(novas) || novas.some((n) => !Number.isInteger(n))) throw recusa_('valor', 'pedido de gravação torto');
  const p = abrir();
  if (novas.length && !p.homepage) throw recusa_('valor', 'linha nova só na Homepage');
  conferirLugares_(p, titulos, celulas, conferir, novas);
  conferirValores_(p, titulos, celulas);
  conferirNovas_(p, novas, celulas);
  if (p.homepage) lerModelo_(p, novas, celulas);
  conferirPlanilha_(p, celulas, conferir, novas);

  // Daqui para baixo grava. O Google guarda as gravações e só recusa um valor (lista fechada, célula
  // protegida) no flush: por isso ele fica dentro do try.
  let naoConferidas;
  try {
    if (p.homepage) {
      prepararNovas_(p, novas);
      porIcones_(p);
    }
    escrever_(p, celulas, (c) => c.gravar);
    acertarDatas_(p, celulas);
    naoConferidas = diferentes_(p, celulas, 'depois');
  } catch (erro) {
    const resposta = desfazer_(p, celulas, erro);
    if (p.homepage) {
      if (p.modelo) p.semIcone.forEach((c) => tentar_(() => p.aba.getRange(c.linha, c.coluna).clearContent()));
      tentar_(() => SpreadsheetApp.flush());
      limparNovas_(p, novas);
    }
    throw resposta;
  }
  const feito = { ok: true, gravadas: celulas.length, nao_conferidas: naoConferidas };
  if (p.homepage) {                        // (já está tudo gravado: daqui em diante nada pode virar erro)
    const avisos = [novas.length ? 'não consegui ver se o filtro da Homepage chega até a linha ' + novas[novas.length - 1]
      : '', ''];
    tentar_(() => { avisos[0] = estenderFiltro_(p, novas); });
    tentar_(() => { avisos[1] = avisoDosIcones_(p, novas); });
    feito.aviso = avisos.filter((a) => a).join('; ');
  }
  return feito;
}

function lista_(valor, tamanho) {
  if (!Array.isArray(valor) || valor.some((c) => !Array.isArray(c) || c.length !== tamanho
      || !Number.isInteger(c[0]) || !Number.isInteger(c[1]))) {
    throw recusa_('valor', 'pedido de gravação torto');
  }
  return valor;
}

/** As colunas têm que ser permitidas e ter hoje o título que o programa viu; as linhas têm que existir. */
function conferirLugares_(p, titulos, celulas, conferir, novas) {
  const maximo = Math.max(p.aba.getMaxRows(), ...novas);
  const cabecalho = p.titulos;
  const nome = (c) => String(titulos[c.coluna] === undefined ? '' : titulos[c.coluna]);
  const lugar = (c) => [c.linha, c.coluna, ''];
  let ruins = celulas.filter((c) => !p.permitidas.has(titulo_(nome(c))));
  if (ruins.length) {
    throw recusa_('coluna', 'o script não escreve na coluna "' + nome(ruins[0]).replace(/\s+/g, ' ') + '"', ruins.map(lugar));
  }
  const todas = celulas.concat(conferir);
  ruins = todas.filter((c) => c.coluna < 1 || c.coluna > (p.colunas || cabecalho.length)
    || titulo_(cabecalho[c.coluna - 1]) !== titulo_(nome(c)));
  if (ruins.length) {
    throw recusa_('cabecalho', 'a coluna "' + nome(ruins[0]).replace(/\s+/g, ' ')
      + '" não está mais no lugar em que estava: as colunas da aba mudaram', ruins.map(lugar));
  }
  ruins = todas.filter((c) => c.linha <= p.linhaDosTitulos || c.linha > maximo);
  if (ruins.length) throw recusa_('linha', 'a linha ' + ruins[0].linha + ' não existe na aba', ruins.map(lugar));
  const vistas = new Set();
  ruins = celulas.filter((c) => vistas.size === vistas.add(c.linha + ':' + c.coluna).size);
  if (ruins.length) throw recusa_('valor', 'a mesma célula veio duas vezes no pedido', ruins.map(lugar));
}

/**
 * Só texto curto que não vira fórmula, número, true/false ou ""; data só na coluna da data (e vira número). Na
 * Homepage, o "-" sozinho é o ban que não houve, o placar "3x3" e os bans vão como texto, e na coluna do link só entra
 * um endereço do YouTube.
 */
function conferirValores_(p, titulos, celulas) {
  const ruins = [];
  for (const c of celulas) {
    c.gravar = c.depois;
    c.ehData = titulo_(titulos[c.coluna]) === p.colunaDeData && c.depois !== '';
    c.ehLink = c.coluna === p.link;
    const texto = typeof c.depois === 'string';
    if (p.homepage && !c.ehData) {
      if (c.ehLink ? !/^https:\/\/(www\.)?youtube\.com\/[^\s"<>]{1,200}$/.test(c.depois)
        : c.depois !== '-' && (!texto || !/^[^\s=+\-@'][^\n]{0,59}$/.test(c.depois) || serial_(c.depois) !== null)) ruins.push(c);
      continue;
    }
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
function conferirPlanilha_(p, celulas, conferir, novas) {
  const doTopo = p.aba.getRange(p.linhaDosTitulos, 1, 2, p.colunas || p.titulos.length).getFormulas();
  p.comFormulaNoTitulo = new Set(doTopo[0].map((f, j) => (f ? j + 1 : 0)).filter((c) => c));
  if (p.homepage) doTopo[1] = doTopo[1].map((f) => (ENCHE_A_COLUNA.test(f) ? f : ''));       // (as outras são só da célula)
  // (uma área só, com as linhas novas inteiras: o que alguém digitar é visto na mesma leitura)
  const pontas = novas.length ? [{ linha: novas[0], coluna: p.primeiraColuna },
    { linha: novas[novas.length - 1], coluna: p.colunas }] : [];
  const area = area_(p, celulas.concat(conferir, pontas, p.semIcone || []));
  const formulas = area.intervalo.getFormulas();
  let foraDaLista = [];                // (lista que não dá para ler, ex.: aba apagada: a planilha é que decide)
  tentar_(() => {
    foraDaLista = foraDaLista_(p, celulas.filter((c) => typeof c.depois === 'string' && c.depois !== '' && !c.ehData
      && !c.ehLink));
  });
  const ricos = links_(p, celulas);
  SpreadsheetApp.flush();              // (a leitura de baixo não pode vir da memória do script)
  const valores = area.intervalo.getValues();
  p.valores = novas.map((n) => valores[n - area.linha].slice(p.primeiraColuna - area.coluna));
  novasVazias_(p, novas);
  const agora = (c) => valores[c.linha - area.linha][c.coluna - area.coluna];
  p.semIcone = (p.semIcone || []).filter((c) => agora(c) === '');
  const lido = (c) => (c.ehLink ? enderecoDoLink_(ricos.get(c.linha), lido_(p, agora(c))) : lido_(p, agora(c)));
  const mudaram = celulas.concat(conferir).filter((c) => lido(c) !== c.antes);
  if (mudaram.length) {
    throw recusa_('mudou', 'a planilha mudou depois da leitura (célula ' + endereco_(mudaram[0]) + ')',
      mudaram.map((c) => [c.linha, c.coluna, lido(c)]));
  }
  // Uma fórmula na linha 1 enche a aba para baixo e para a direita (IMPORTRANGE), e uma na linha 2, a coluna
  // (ARRAYFORMULA): as células de baixo parecem valor comum, e escrever numa delas quebra a fórmula.
  if (!p.homepage && doTopo[0].some((f) => f)) {
    throw recusa_('formula', 'esta planilha é uma cópia que se atualiza sozinha (a linha 1 vem de uma fórmula): o '
      + 'script não escreve nela');
  }
  const comFormula = celulas.filter((c) => formulas[c.linha - area.linha][c.coluna - area.coluna]
    || doTopo[0][c.coluna - 1] || doTopo[1][c.coluna - 1]);
  if (comFormula.length) {
    throw recusa_('formula', 'a célula ' + endereco_(comFormula[0]) + ' vem de uma fórmula: o script não escreve nela',
      comFormula.map((c) => [c.linha, c.coluna, c.antes]));
  }
  if (foraDaLista.length) {
    throw recusa_('valor', 'a lista da célula ' + endereco_(foraDaLista[0]) + ' não tem "' + foraDaLista[0].depois + '"',
      foraDaLista.map((c) => [c.linha, c.coluna, c.antes]));
  }
  for (const c of celulas) {
    c.cru = agora(c);
    if (c.ehLink) c.rico = ricos.get(c.linha);
  }
}

/**
 * A linha nova tem que estar vazia de ponta a ponta: o que houver nela seria apagado. Só não conta a fórmula de ícone que
 * já estava lá (a de cima entra no lugar), a coluna que vem de uma fórmula do título e a caixinha desmarcada.
 */
function novasVazias_(p, novas) {
  novas.forEach((linha, i) => p.valores[i].forEach((v, j) => {
    const coluna = p.primeiraColuna + j;
    if (v === '' || v === false || p.comFormulaNoTitulo.has(coluna)
        || (p.icones.includes(coluna) && p.formulas[i][coluna - 1])) return;
    const onde = endereco_({ linha: linha, coluna: coluna });
    if (p.permitidas.has(titulo_(p.titulos[coluna - 1])) && String(v).trim() !== '') {
      throw recusa_('mudou', 'alguém escreveu na célula ' + onde + ' da Homepage depois da leitura', [[linha, coluna, '']]);
    }
    throw recusa_('valor', 'a linha ' + linha + ' da Homepage, a primeira livre, tem alguma coisa na célula ' + onde + ': '
      + (v === true ? 'desmarque a caixinha' : 'apague') + ' e envie de novo');
  }));
}

/** Os textos com link das células da coluna do link: linha -> RichTextValue (null se a célula não tem texto). */
function links_(p, celulas) {
  const doLink = celulas.filter((c) => c.ehLink);
  const ricos = new Map();
  for (const grupo of linhasSeguidas_(doLink)) {
    const area = area_(p, grupo);
    area.intervalo.getRichTextValues().forEach((linha, i) => ricos.set(area.linha + i, linha[0]));
  }
  return ricos;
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
  for (const r of retangulos_(celulas.filter((c) => !c.ehLink))) {
    p.aba.getRange(r.linha, r.coluna, r.linhas.length, r.linhas[0].length)
      .setValues(r.linhas.map((linha) => linha.map(valor)));
  }
  for (const c of celulas.filter((d) => d.ehLink)) escreverLink_(p, c, valor(c));
  SpreadsheetApp.flush();
}

/** O link vai no texto "Link", com a mesma letra do link da linha de cima. Outro valor é a volta do que havia. */
function escreverLink_(p, c, url) {
  const celula = p.aba.getRange(c.linha, c.coluna);
  if (url !== c.gravar) {
    if (c.rico) celula.setRichTextValue(c.rico);
    else celula.setValues([[deVolta_(p, c.cru)]]);
    return;
  }
  const modelo = p.modelo ? p.linkModelo : c.rico;
  const novo = SpreadsheetApp.newRichTextValue().setText('Link').setLinkUrl(url);
  if (modelo && modelo.getText()) novo.setTextStyle(modelo.getTextStyle());
  celula.setRichTextValue(novo.build());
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
    const topo = p.linhaDosTitulos + 1;
    const coluna = p.aba.getRange(topo, r.coluna, p.aba.getMaxRows() - topo + 1, 1).getValues();
    let modelo = coluna.length - 1;
    while (modelo >= 0 && !ehData_(coluna[modelo][0])) modelo--;
    p.aba.getRange(r.linha, r.coluna, r.linhas.length, r.linhas[0].length)
      .setNumberFormat(modelo < 0 ? FORMATO_DE_DATA : p.aba.getRange(modelo + topo, r.coluna).getNumberFormat());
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

/** Faz sem parar no erro (a conferência que vem depois é que diz se deu certo). Devolve se não houve erro. */
function tentar_(fazer) {
  try {
    fazer();
    return true;
  } catch (erro) {
    return false;
  }
}

/** As células que agora não têm o valor pedido (campo "antes" ou "depois"): [[linha, coluna, valor], ...]. */
function diferentes_(p, celulas, campo) {
  const area = area_(p, celulas);
  const valores = area.intervalo.getValues();
  const ricos = links_(p, celulas);
  const lido = (c) => {
    const valor = lido_(p, valores[c.linha - area.linha][c.coluna - area.coluna]);
    return c.ehLink ? enderecoDoLink_(ricos.get(c.linha), valor) : valor;
  };
  return celulas.map((c) => [c, lido(c)])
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
