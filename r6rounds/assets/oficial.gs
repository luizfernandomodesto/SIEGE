/**
 * R6 Rounds: a ligação do programa com a planilha.
 *
 * Projeto solto (não fica preso à planilha), implantado como "App da Web" na conta de quem usa o
 * programa. A planilha continua privada: quem conversa com ela é este script, e só com a chave.
 *   "ler"    devolve as linhas da aba "Dados das Taticas" (ou "Round Data", o nome dela em inglês);
 *   "gravar" preenche só as células pedidas, e só se TODAS estiverem como o programa viu na leitura;
 *   "ler_homepage" e "gravar_homepage" fazem o mesmo na tabela da aba "(Scrim) Homepage", uma linha por mapa. A
 *   linha nova ganha o formato, as caixinhas e as fórmulas dos ícones da linha de cima;
 *   "ler_relogio" e "gravar_relogio" cuidam só da aba "Kill Timings" (uma linha por kill, morte ou plant), que o
 *   script cria se ela não existe. Não mexem nas outras: da "Dados das Taticas", só olham os títulos, para a fórmula que
 *   mostra a Bomb dela enquanto a daqui é "?".
 * Nenhuma regra de jogo mora aqui: tudo isso fica no programa, que se atualiza sozinho.
 *
 * A chave abaixo é uma senha: não mostre este código para ninguém.
 */
const PLANILHA = '__PLANILHA__';
const CHAVE = '__CHAVE__';

const VERSAO = 5;                      // (3: os personagens e a aba "Kill Timings"; 4: a coluna "Opponent" dela; 5: a Bomb
                                       // com "?" nela acompanha a da "Dados das Taticas")
const ABAS_DOS_ROUNDS = ['Dados das Taticas', 'Round Data'];       // a mesma aba, com o nome velho ou com o novo
const ABA_HOMEPAGE = '(Scrim) Homepage';
const ABA_RELOGIO = 'Kill Timings';
const LINHAS_ATE_A_TABELA = 200;       // a tabela da Homepage começa embaixo das estatísticas: procura até aqui
const LINHAS_A_MAIS = 360;     // linhas em branco, depois do último time, que vão junto na leitura
const MAXIMO_DE_CELULAS = 20000;
const MAXIMO_DE_TEXTO = 300;
const ESPERA_MS = 20000;       // quanto espera outra gravação terminar
const PROCURA_MS = 5000;       // quanto procura uma linha da Homepage que o filtro não esteja escondendo
const FORMATO_DE_DATA = 'mm/dd/yy';
const FORMATO_DE_RELOGIO = '[h]:mm';   // 2:20 é guardado como duas horas e vinte, igual ao que o analista digita

// As únicas colunas em que o script escreve (títulos só com letras e números, minúsculos, sem acento). A aba foi traduzida em
// 23/12: "Nome" virou "Player" e "Objetivo", "Objective".
const JOGADORES = ['atom', 'gmz', 'hotancold', 'spiritz', 'kason'];
const COLUNAS_PERMITIDAS = new Set(
  // (o Tier: o programa não escreve mais nele, mas a versão 0.17.50 ainda manda, e tem que continuar funcionando)
  ['teamname', 'roundurl', 'tier', 'map', 'bomb', 'side', 'worl', 'date', 'opkoropd', 'nome', 'player',
    'atomop', 'gomezop', 'hotop', 'spiop', 'kasop'].concat(
    ...JOGADORES.map((j) => ['kills', 'died', 'objetive', 'objetivo', 'objective'].map((t) => j + t))));
// Na Homepage, os títulos da tabela; os bans têm um título só para cada três ("100T BANS", com o ícone ao lado de cada um).
const TITULOS_HOMEPAGE = ['day', 'team', 'map', 'atk', 'def', 'result', 'vodlink'];
const GRUPOS_DE_BANS = ['100tbans', 'enemybans'];
// A aba dos horários: as 13 primeiras colunas são do programa, e da 14ª em diante é tudo do analista. "serve" é outro
// formato que ele pode ter escolhido para a coluna sem atrapalhar; "outros", outros títulos que valem. A aba de antes da
// versão 4 não tem a "Opponent": ela é lida assim mesmo, e a coluna entra na primeira gravação (criarColuna_).
const TEXTO_CURTO = /^[^\s=+\-@'][^\n]{0,59}$/;
const RELOGIO = /^[0-3]:[0-5]\d$/;
// (só as páginas de vídeo: "youtube.com/redirect" leva a qualquer outro site)
const LINK_DO_YOUTUBE = /^https:\/\/((www\.|m\.)?youtube\.com\/(watch\?|live\/|shorts\/|clip\/)|youtu\.be\/)[^\s"<>]{1,200}$/;
const curto_ = (v) => typeof v === 'string' && TEXTO_CURTO.test(v);
const OUTRA_DATA = /^(?=.*d)(?=.*y)/i;
const OUTRO_RELOGIO = /^\[?hh?\]?:mm(:ss)?( am\/pm)?$/i;
const COLUNAS_DO_RELOGIO = [
  { titulo: 'Date', largura: 105, formato: FORMATO_DE_DATA, serve: OUTRA_DATA, vale: (v) => serial_(v) !== null },
  { titulo: 'Team', largura: 150, negrito: true, formato: '@', vale: curto_ },
  { titulo: 'Map', largura: 135, negrito: true, formato: '@', vale: curto_ },
  { titulo: 'Round', largura: 110, formato: '0', vale: (v) => Number.isInteger(v) && v >= 1 && v <= 15 },
  { titulo: 'Side', largura: 95, formato: '@', vale: (v) => v === '' || curto_(v) },
  { titulo: 'W/L', largura: 90, formato: '@', vale: (v) => ['W', 'L', '?', ''].includes(v) },
  { titulo: 'Bomb', largura: 220, esquerda: true, formato: '@', vale: (v) => v === '' || curto_(v) },
  { titulo: 'Player', largura: 130, formato: '@', vale: curto_ },
  { titulo: 'Event', largura: 120, formato: '@', vale: (v) => ['Kill', 'Died', 'Plant'].includes(v) },
  { titulo: 'Opponent', largura: 140, formato: '@', outros: ['Oponente'], vale: (v) => v === '' || curto_(v) },
  { titulo: 'Clock', largura: 130, formato: FORMATO_DE_RELOGIO, serve: OUTRO_RELOGIO,
    vale: (v) => v === '' || v === '?' || (typeof v === 'string' && RELOGIO.test(v)) },
  { titulo: 'Post-plant', largura: 150, formato: FORMATO_DE_RELOGIO, serve: OUTRO_RELOGIO,
    vale: (v) => v === '' || (typeof v === 'string' && RELOGIO.test(v)) },
  { titulo: 'Link', largura: 380, esquerda: true, formato: 'General', serve: /^/,
    vale: (v) => v === '' || (typeof v === 'string' && LINK_DO_YOUTUBE.test(v)) },
];
const LARGURA_DO_RELOGIO = COLUNAS_DO_RELOGIO.length;
const LINHA_VAZIA = COLUNAS_DO_RELOGIO.map(() => '');
const [COL_DATA, COL_ROUND, COL_BOMB, COL_JOGADOR, COL_EVENTO, COL_OPONENTE, COL_RELOGIO, COL_POS, COL_LINK] = [0, 3, 6, 7, 8,
  9, 10, 11, 12];
const COLUNAS_DE_ANTES = COLUNAS_DO_RELOGIO.filter((c, j) => j !== COL_OPONENTE);
// Da aba dos rounds, o que a fórmula da Bomb usa (formulaDaBomb_). Na dos horários, Date, Team, Map e Round são A, B, C e D
const COLUNAS_DA_BOMB = ['date', 'teamname', 'map', 'roundnumber', 'bomb'];
const LIGADA = '=Bomb';                // no lugar do valor dela, ao comparar duas leituras: ele muda sozinho
const DEU_ERRO = /^#[A-Z]/;            // o que a célula mostra quando a fórmula dá erro (#N/A, #REF!, #ERROR!...)
// Quantas colunas do programa a aba tem agora (p.semColuna: ainda sem a "Opponent").
const largura_ = (p) => LARGURA_DO_RELOGIO - (p.semColuna ? 1 : 0);
// A linha em que Date, Team ou Map não são os da de cima (sem ";" nem ",": o separador muda com o idioma da planilha)
const COMECO_DE_MAPA = '=($A2<>"")*(($A2<>$A1)+($B2<>$B1)+($C2<>$C1))>0';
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
  if (pedido.acao === 'ler_relogio') return comTrava_(lerRelogio_);
  if (pedido.acao === 'gravar_relogio') return comTrava_(() => gravarRelogio_(pedido));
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

/** A aba dos rounds, "Dados das Taticas" ou "Round Data": os títulos na linha 1. */
function abrir_(planilha) {
  const p = abrirAba_(ABAS_DOS_ROUNDS, planilha || abrirPlanilha_());
  const colunas = p.aba.getLastColumn();
  p.titulos = colunas ? p.aba.getRange(1, 1, 1, colunas).getValues()[0].map((v) => String(lido_(p, v))) : [];
  return Object.assign(p, {
    linhaDosTitulos: 1, permitidas: COLUNAS_PERMITIDAS, colunaDeData: 'date', link: 0, homepage: false,
  });
}

function abrirPlanilha_() {
  try {
    return SpreadsheetApp.openById(PLANILHA);
  } catch (erro) {
    throw recusa_('interno', 'o Google não abriu a planilha: a conta que implantou o script tem que poder editar ela e ter '
      + 'dado a permissão das planilhas (' + limpo_(erro) + ')');
  }
}

/** A aba, por um dos nomes dela. Com duas (o nome velho e o novo), não dá para saber em qual gravar. */
function abrirAba_(nomes, planilha) {
  const achadas = [].concat(...nomes.map((nome) => {
    const exata = planilha.getSheetByName(nome);
    const parecidas = exata ? [] : planilha.getSheets().filter((s) => titulo_(s.getName()) === titulo_(nome));
    return exata ? [exata] : parecidas.length === 1 ? parecidas : [];
  }));
  if (!achadas.length) {
    throw recusa_('aba', 'não achei a aba "' + nomes.join('" (ou "') + (nomes.length > 1 ? '")' : '"')
      + ' na planilha: o nome dela mudou?');
  }
  if (achadas.length > 1) {
    throw recusa_('aba', 'a planilha tem as abas "' + achadas.map((s) => s.getName()).join('" e "') + '", e não sei em qual '
      + 'gravar: deixe só a dos rounds com um desses nomes');
  }
  return { aba: achadas[0], data: datas_(planilha) };
}

/** Data no fuso da PLANILHA (o do script pode ser outro). Poucas datas diferentes: guarda as já feitas. */
function datas_(planilha) {
  const formatadas = new Map();
  const fuso = planilha.getSpreadsheetTimeZone() || Session.getScriptTimeZone();
  return (quando, formato) => {
    const chave = formato + quando.getTime();
    if (!formatadas.has(chave)) formatadas.set(chave, Utilities.formatDate(quando, fuso, formato));
    return formatadas.get(chave);
  };
}

function ler_() {
  const p = abrir_();
  const maximo = p.aba.getMaxRows();
  const cabecalho = p.titulos;
  const time = cabecalho.findIndex((t) => titulo_(t) === 'teamname');
  if (time < 0) throw recusa_('cabecalho', 'não achei a coluna "Team Name" na linha 1 da aba "' + p.aba.getName() + '"');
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
  const p = abrirAba_([ABA_HOMEPAGE], abrirPlanilha_());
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
 * filtro até elas (na aba dos horários, até o fim dela), com as mesmas escolhas. Devolve um aviso se não deu ("" se está
 * tudo certo).
 */
function estenderFiltro_(p, novas) {
  const filtro = novas.length ? p.aba.getFilter() : null;
  if (!filtro) return '';
  const area = filtro.getRange();
  const [linha, coluna, largura, ate] = [area.getRow(), area.getColumn(), area.getNumColumns(), area.getLastRow()];
  const ultima = novas[novas.length - 1];
  if (ate >= ultima || linha !== p.linhaDosTitulos) return '';
  const qual = 'o filtro da ' + (p.homepage ? 'Homepage' : 'aba "' + ABA_RELOGIO + '"');
  const aviso = qual + ' vai só até a linha ' + ate + ': estenda até a ' + ultima + ' antes de ordenar';
  if (p.homepage && ate !== novas[0] - 1) return aviso;
  const refazer = (fim) => {
    const novo = p.aba.getRange(linha, coluna, fim - linha + 1, largura).createFilter();
    const perdidas = escolhas.map((e, j) => j).filter(
      (j) => escolhas[j] && !tentar_(() => novo.setColumnFilterCriteria(coluna + j, escolhas[j])));
    SpreadsheetApp.flush();
    return perdidas.length ? qual + ' perdeu a escolha da coluna ' + perdidas.map(
      (j) => String(p.titulos[coluna + j - 1] || '').replace(/\s+/g, ' ').trim() || coluna + j).join(', ') + ': escolha de novo' : '';
  };
  let escolhas = [];
  let tirando = false;
  try {
    escolhas = Array.from({ length: largura }, (_, j) => filtro.getColumnFilterCriteria(coluna + j));
    tirando = true;
    filtro.remove();
    return refazer(p.homepage ? ultima : p.aba.getMaxRows());
  } catch (erro) {
    let perdeu = 'confira se as escolhas dele ainda estão lá';
    tentar_(() => {
      const meio = p.aba.getFilter();
      if (meio && meio.getRange().getLastRow() !== ate) meio.remove();
      if (!p.aba.getFilter()) perdeu = refazer(ate);
    });
    let ficou = !tirando;
    if (!tentar_(() => { ficou = !!p.aba.getFilter(); }) && tirando) {
      return qual + ' pode ter saído: confira e, se preciso, crie de novo em Dados > Criar um filtro';
    }
    return ficou ? [aviso, perdeu].filter((a) => a).join('; ')
      : qual + ' saiu e não consegui pôr de volta: crie de novo em Dados > Criar um filtro';
  }
}

// ---------------------------------------------------------------- a aba "Kill Timings"

/** A aba dos horários, com os títulos conferidos ("aba" vazio se ela ainda não existe: só aí olha os títulos das outras). */
function abrirRelogio_() {
  const planilha = abrirPlanilha_();
  const aba = planilha.getSheetByName(ABA_RELOGIO);
  const p = { planilha: planilha, aba: aba, data: datas_(planilha), linhaDosTitulos: 1, homepage: false };
  const titulos = (folha) => folha.getRange(1, 1, 1, folha.getMaxColumns()).getValues()[0].map((v) => String(lido_(p, v)));
  const nomes = (c) => [c.titulo].concat(c.outros || []).map(titulo_);
  const saoOs = (vistos, colunas) => colunas.every((c, j) => nomes(c).includes(titulo_(vistos[j] || '')));
  const saoOsDela = (vistos) => saoOs(vistos, COLUNAS_DO_RELOGIO) || saoOs(vistos, COLUNAS_DE_ANTES);
  if (!aba) {
    // (com outro nome e os mesmos títulos é ela: criar outra deixaria os horários divididos em duas)
    const parecida = planilha.getSheets().find((s) => titulo_(s.getName()) === titulo_(ABA_RELOGIO)
      || (s.getMaxColumns() >= LARGURA_DO_RELOGIO && saoOsDela(titulos(s))));
    if (parecida === undefined) return p;
    throw recusa_('aba', 'a aba "' + parecida.getName() + '" parece ser a dos horários com outro nome: escreva '
      + 'exatamente "' + ABA_RELOGIO + '" no nome dela e envie de novo');
  }
  p.titulos = titulos(aba);
  if (!saoOsDela(p.titulos)) {
    // (a coluna nova sem o título: o Google falhou no meio de criarColuna_)
    if (saoOs(p.titulos.map((t, j) => (j === COL_OPONENTE && !t.trim() ? COLUNAS_DO_RELOGIO[j].titulo : t)),
      COLUNAS_DO_RELOGIO)) {
      throw recusa_('cabecalho', 'a coluna ' + letra_(COL_OPONENTE + 1) + ' da aba "' + ABA_RELOGIO + '" está sem título: '
        + 'escreva "Opponent" no alto dela e envie de novo');
    }
    throw recusa_('cabecalho', 'os títulos da aba "' + ABA_RELOGIO + '" não são os do programa: as primeiras colunas têm '
      + 'que ser ' + COLUNAS_DO_RELOGIO.map((c) => c.titulo).join(', ') + ', nesta ordem (sem a "Opponent", o programa a '
      + 'cria). Volte os títulos, ou mude o nome dessa aba para o programa criar outra');
  }
  p.semColuna = !saoOs(p.titulos, COLUNAS_DO_RELOGIO);
  // (uma "Opponent" dele em outro lugar: criar a segunda deixaria os nomes divididos em duas)
  const solta = p.semColuna ? p.titulos.findIndex((t) => nomes(COLUNAS_DO_RELOGIO[COL_OPONENTE]).includes(titulo_(t))) : -1;
  if (solta >= 0) {
    throw recusa_('cabecalho', 'a aba "' + ABA_RELOGIO + '" já tem uma coluna "' + p.titulos[solta] + '" fora do lugar (a '
      + 'coluna ' + letra_(solta + 1) + '): ponha essa coluna logo depois de "Event", ou mude o título dela, e envie de novo');
  }
  return p;
}

/**
 * O que a fórmula da Bomb usa da aba dos rounds, já escrito para ela: as colunas, achadas pelos títulos. null se falta a aba ou
 * uma das colunas, ou se há duas iguais: aí o "?" vai como texto. (Se o Google falha aqui, é um erro como outro qualquer: nada
 * foi gravado ainda.)
 */
function ligacao_(p) {
  if (p.ligacao === undefined) {
    let dados = null;
    try {
      dados = abrir_(p.planilha);
    } catch (erro) {
      if (!erro || !erro.recusa) throw erro;
    }
    const titulos = dados ? dados.titulos.map(titulo_) : [];
    const achadas = COLUNAS_DA_BOMB.map((t) => titulos.map((x, j) => (x === t ? letra_(j + 1) : '')).filter((x) => x));
    p.ligacao = achadas.some((a) => a.length !== 1) ? null : {
      colunas: achadas.map(([c]) => "'" + dados.aba.getName().replace(/'/g, "''") + "'!$" + c + ':$' + c),
      // (o separador muda com o idioma da planilha: a vírgula em inglês, o ponto e vírgula nos outros)
      separador: /^en/i.test(String(p.planilha.getSpreadsheetLocale())) ? ',' : ';',
    };
    p.ligada = p.ligacao && semLinha_(formulaDaBomb_(p, 2)).texto;
  }
  return p.ligacao;
}

/**
 * A Bomb da linha dada, da aba dos horários: a do mesmo Date, Team, Map e Round na aba dos rounds, e "?" se não há um round
 * assim (ou há dois: o mesmo mapa duas vezes no dia). Preenchida lá, ela aparece aqui.
 */
function formulaDaBomb_(p, linha) {
  const { colunas, separador: s } = p.ligacao;
  const pares = ['$A', '$B', '$C', '$D'].map((c, i) => [colunas[i], c + linha]);
  return '=IF(COUNTIFS(' + pares.map((x) => x.join(s)).join(s) + ')=1' + s + 'INDEX(' + colunas[4] + s + 'MATCH(1' + s + 'INDEX('
    + pares.map((x) => '(' + x.join('=') + ')').join('*') + s + '0)' + s + '0))&""' + s + '"?")';
}

/** A fórmula sem o que o Google pode escrever de outro jeito (espaço, aspa da aba, separador), e à parte as linhas que ela usa. */
function semLinha_(formula) {
  const linhas = new Set();
  const texto = formula.replace(/"[^"]*"|[\s';]/g, (t) => (t[0] === '"' ? t : t === ';' ? ',' : '')).toUpperCase()
    .replace(/(\$[A-Z]+)(\d+)/g, (_, coluna, linha) => {
      linhas.add(linha);
      return coluna + '#';
    });
  return { texto: texto, linhas: [...linhas] };
}

/** Da fórmula que o script põe na Bomb, a linha que ela usa; 0 se não é ela, inteira. A de outra pessoa continua sendo dela. */
function nossa_(p, formula) {
  if (!/^=\s*IF\s*\(\s*COUNTIFS\s*\(/i.test(formula) || !ligacao_(p)) return 0;
  const { texto, linhas } = semLinha_(formula);
  return linhas.length === 1 && texto === p.ligada ? Number(linhas[0]) : 0;
}

/** A linha com a marca no lugar da Bomb. */
function marcada_(linha) {
  return linha.map((v, j) => (j === COL_BOMB ? LIGADA : v));
}

/**
 * São mais de 10 mil linhas, quase iguais às de cima (o mesmo round): o valor que se repete vai como null. "sem_formula": as
 * linhas em que a Bomb é um "?" de texto e podia ser a fórmula (as do código de antes dela): o programa manda regravar.
 */
function lerRelogio_() {
  const p = abrirRelogio_();
  if (!p.aba) return { ok: true, versao: VERSAO, existe: false };
  const foto = fotografar_(p, 2, p.aba.getMaxRows() - 1);
  const linhas = [];
  let acima = LINHA_VAZIA;
  foto.linhas.forEach((linha, i) => {
    if (vazia_(linha)) return;
    linhas.push([i + 2].concat(linha.map((v, j) => (v !== '' && v === acima[j] ? null : v))));
    acima = linha;
  });
  const soltas = foto.linhas.map((linha, i) => (linha[COL_BOMB] === '?' && !foto.ligadas[i] ? i + 2 : 0)).filter((n) => n);
  return {
    ok: true, versao: VERSAO, existe: true, cabecalho: COLUNAS_DO_RELOGIO.map((c) => c.titulo), linhas: linhas,
    livre: livre_(foto), sem_coluna: p.semColuna, sem_formula: soltas.length && ligacao_(p) ? soltas : [],
  };
}

function vazia_(linha) {
  return linha.every((v) => v === '');
}

/** A primeira linha livre: a de baixo da última com alguma coisa nas colunas do programa. */
function livre_(foto) {
  let quantas = foto.linhas.length;
  while (quantas > 0 && vazia_(foto.linhas[quantas - 1])) quantas--;
  return quantas + 2;
}

/**
 * As 13 colunas de um pedaço da aba (na aba sem a "Opponent", ela vem vazia no lugar dela). "linhas" é como o programa vê (a
 * data "AAAA-MM-DD", o relógio "2:20", o link o endereço dele, e uma fórmula o texto dela); "crus" e "ricos" servem para pôr
 * tudo de volta. O texto que a célula mostra e o link escondido nela são lentos de ler: só são pedidos nas colunas em que alguma
 * célula precisa. "ligadas": onde a Bomb é a nossa fórmula (nossa_). Ela não conta como fórmula: em "linhas" vai o que ela
 * mostra, e em "marcadas", para comparar com outra leitura, a marca.
 */
function fotografar_(p, primeira, quantas) {
  if (quantas < 1) return { crus: [], formulas: [], ricos: [], linhas: [], ligadas: [], marcadas: [] };
  const area = p.aba.getRange(primeira, 1, quantas, largura_(p));
  const abrir = (matriz) => (p.semColuna
    ? matriz.map((l) => l.slice(0, COL_OPONENTE).concat([''], l.slice(COL_OPONENTE))) : matriz);
  const crus = abrir(area.getValues());
  const formulas = abrir(area.getFormulas());
  const ligadas = formulas.map((linha) => nossa_(p, linha[COL_BOMB]));
  ligadas.forEach((ligada, i) => { if (ligada) formulas[i][COL_BOMB] = ''; });
  const coluna = (j) => p.aba.getRange(primeira, j + 1 - (p.semColuna && j > COL_OPONENTE ? 1 : 0), quantas, 1);
  const mostrados = {};
  const mostrado = (i, j) => {
    mostrados[j] = mostrados[j] || coluna(j).getDisplayValues();
    return mostrados[j][i][0];
  };
  let ricos = [];
  const linhas = crus.map((linha, i) => linha.map((v, j) => {
    if (formulas[i][j]) return formulas[i][j];
    if (v === '') return '';
    // (levada para outra linha com recortar e colar, a fórmula ainda mostra a de antes: não vale)
    if (j === COL_BOMB && ligadas[i]) return ligadas[i] !== primeira + i || DEU_ERRO.test(v) ? '?' : String(v);
    if (j === COL_RELOGIO || j === COL_POS) return horaLida_(v, typeof v === 'string' ? v : mostrado(i, j));
    if (j === COL_DATA && ehData_(v)) return p.data(v, 'yyyy-MM-dd');
    if (j === COL_ROUND && (typeof v === 'number' || /^\d\d?$/.test(v))) return Number(v);
    if (j !== COL_LINK || ehEndereco_(v)) return typeof v === 'string' ? v : mostrado(i, j);
    if (!ricos.length) ricos = coluna(j).getRichTextValues();
    return String(enderecoDoLink_(ricos[i][0], mostrado(i, j)));
  }));
  const marcadas = linhas.map((linha, i) => (ligadas[i] ? marcada_(linha) : linha));
  return { crus: crus, formulas: formulas, ricos: ricos, linhas: linhas, ligadas: ligadas, marcadas: marcadas };
}

function ehEndereco_(valor) {
  return typeof valor === 'string' && /^https?:\/\//.test(valor);
}

/**
 * "2:20", do jeito que a célula mostra: o Google guarda duas horas e vinte, e o valor chega aqui como uma hora de 30/12/1899,
 * que muda com o fuso. Se ela não mostra uma hora, porque ele trocou o formato, vale o número. O resto vai como está escrito.
 * (No formato "Hora" de uma planilha em inglês, 2:20 aparece como "2:20:00 AM", e 0:41 como "12:41:00 AM".)
 */
function horaLida_(valor, texto) {
  const m = /^0*(\d+):(\d\d)(?::00)?(?:\s?([AP])M)?$/i.exec(texto.trim());
  if (m) return (m[3] ? Number(m[1]) % 12 + (/p/i.test(m[3]) ? 12 : 0) : Number(m[1])) + ':' + m[2];
  const minutos = typeof valor === 'number' ? valor * 1440 : NaN;
  const inteiro = Math.round(minutos);
  if (!(inteiro > 0 && inteiro < 1440 && Math.abs(minutos - inteiro) < 1e-6)) return texto;
  return Math.floor(inteiro / 60) + ':' + String(inteiro % 60).padStart(2, '0');
}

/**
 * {"versao_da_aba": "nova", "existe" ou "sem_coluna" (existe, ainda sem a "Opponent": ela entra antes de gravar), "livre": N,
 *  "novas": [{"depois_de": linha, "acima": [13 valores], "abaixo": [13 valores], "linhas": [[13 valores], ...]}, ...],
 *  "trocas": [{"antes": [[linha, 13 valores], ...], "depois": [[13 valores], ...]}, ...]}
 * As novas entram embaixo da linha dada (1: logo embaixo do título), entre as duas que o programa viu ali. Cada troca é um
 * round, com as linhas dele como o programa viu e as que ficam no lugar. "livre" é a primeira linha livre da leitura. O mesmo
 * pedido mandado duas vezes já não acha as linhas, as vizinhas ou a livre como eram, e é recusado.
 *
 * Tudo ou nada, e nenhuma linha com alguma coisa é apagada: (1) confere tudo; (2) abre as linhas que faltam, em branco, de
 * baixo para cima; (3) lê a aba de novo, e só segue se nada mudou; (4) grava, lê de volta e, se algo falhar, volta tudo;
 * (5) com tudo certo na aba, tira as que sobraram, que a essa altura estão em branco. O que falhar em (5) é só um aviso.
 */
function gravarRelogio_(pedido) {
  const lista = (valor) => (Array.isArray(valor) ? valor : []);
  if ((pedido.novas && !Array.isArray(pedido.novas)) || (pedido.trocas && !Array.isArray(pedido.trocas))) throw torto_();
  const blocos = lista(pedido.novas).map(blocoDoPedido_);
  const trocas = lista(pedido.trocas).map((t) => {
    const antes = linhasDoPedido_(t && t.antes, true);
    // (o que ele escreveu na "Opponent" deste round fica como está, mesmo que o script não gravasse um valor assim. A Bomb
    // também: com a fórmula, ela é o que ele escreveu na outra aba)
    const dele = new Map([COL_OPONENTE, COL_BOMB].map((j) => [j, antes.map((l) => String(l[1 + j]).trim())]));
    return { antes: antes, depois: linhasDoPedido_(t && t.depois, false, dele) };
  });
  const antes = [].concat(...trocas.map((t) => t.antes));
  const quantas = antes.length + trocas.concat(blocos).reduce((n, x) => n + (x.depois || x.linhas).length, 0);
  if (!quantas) return { ok: true, gravadas: 0, primeiras: [], aviso: '' };
  if (quantas * LARGURA_DO_RELOGIO > MAXIMO_DE_CELULAS) {
    throw recusa_('valor', 'linhas demais num envio só (' + quantas + ')');
  }
  const nova = pedido.versao_da_aba === 'nova';
  const umRound = (linhas) => linhas.length && linhas.every((l) => iguais_(l.slice(0, 4), linhas[0].slice(0, 4)));
  if (!['nova', 'existe', 'sem_coluna'].includes(pedido.versao_da_aba) || !Number.isInteger(pedido.livre) || pedido.livre < 2
      || (nova && (trocas.length || pedido.livre !== 2)) || blocos.some((b) => b.depoisDe >= pedido.livre)
      || trocas.some((t) => !umRound(t.antes.map((l) => l.slice(1))) || !umRound(t.depois))
      || antes.some((l) => vazia_(l.slice(1))) || new Set(antes.map((l) => l[0])).size !== antes.length) {
    throw torto_();
  }
  const p = abrirRelogio_();
  if (nova === !!p.aba) {
    throw recusa_('mudou', 'a aba "' + ABA_RELOGIO + '" ' + (nova ? 'já existe' : 'não está mais na planilha'));
  }
  if (!nova) {
    if ((pedido.versao_da_aba === 'sem_coluna') !== p.semColuna) {
      throw recusa_('mudou', 'a aba "' + ABA_RELOGIO + '" mudou depois da leitura: a coluna "Opponent" '
        + (p.semColuna ? 'saiu' : 'já está lá'));
    }
    const criou = p.semColuna;
    if (criou) criarColuna_(p, pedido.livre, blocos, trocas);
    const feito = escreverRelogio_(p, pedido.livre, blocos, trocas);
    if (criou) {
      feito.aviso = ['a aba "' + ABA_RELOGIO + '" ganhou a coluna "Opponent" depois de "Event" (a coluna '
        + letra_(COL_OPONENTE + 1) + '): o que estava dali para a direita andou uma coluna', feito.aviso]
        .filter((a) => a).join('; ');
    }
    return feito;
  }
  try {
    criarRelogio_(p);
    return escreverRelogio_(p, 2, blocos, []);
  } catch (erro) {
    // (alguém já escreveu na aba nova: ela fica, com os títulos, e o programa lê de novo)
    if (erro && erro.recusa && erro.recusa.erro === 'mudou') throw erro;
    throw semAAba_(p, erro);
  }
}

/**
 * A aba de antes da coluna "Opponent": com a leitura do programa ainda valendo, põe a coluna logo depois de "Event". O que
 * está dali para a direita (Clock, Post-plant, Link e as colunas do analista) anda uma coluna, sem perder nada.
 */
function criarColuna_(p, livre, blocos, trocas) {
  conferirRelogio_(p, fotografar_(p, 2, p.aba.getMaxRows() - 1), livre, blocos, trocas);
  const coluna = COL_OPONENTE + 1;
  try {
    p.aba.insertColumnAfter(coluna - 1);
    SpreadsheetApp.flush();
  } catch (erro) {
    throw recusa_('interno', 'a planilha não deixou criar a coluna "Opponent" na aba "' + ABA_RELOGIO + '" (ela é '
      + 'protegida?), e nada foi gravado (' + limpo_(erro) + ')', [], { desfeito: true });
  }
  p.semColuna = false;
  try {
    SpreadsheetApp.flush();
    const linhas = p.aba.getMaxRows();
    p.aba.getRange(1, coluna - 1, linhas, 1).copyTo(p.aba.getRange(1, coluna, linhas, 1),
      SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
    p.aba.getRange(2, coluna, linhas - 1, 1).setNumberFormat(COLUNAS_DO_RELOGIO[COL_OPONENTE].formato);
    p.aba.getRange(1, coluna, 1, 1).setValues([[COLUNAS_DO_RELOGIO[COL_OPONENTE].titulo]]);
    p.aba.setColumnWidth(coluna, COLUNAS_DO_RELOGIO[COL_OPONENTE].largura);
    SpreadsheetApp.flush();
  } catch (erro) {
    tentar_(() => SpreadsheetApp.flush());
    throw recusa_('interno', 'a coluna nova da aba "' + ABA_RELOGIO + '" ficou pela metade, e nada mais foi gravado: escreva '
      + '"Opponent" no alto da coluna ' + letra_(coluna) + ' e envie de novo (' + limpo_(erro) + ')', [], { desfeito: false });
  }
}

function torto_() {
  return recusa_('valor', 'pedido de gravação torto');
}

/** Umas linhas novas: onde entram, as duas vizinhas como o programa as viu ("vistas") e as linhas. */
function blocoDoPedido_(bloco) {
  const de = bloco && bloco.depois_de;
  if (!Number.isInteger(de) || de < 1) throw torto_();
  const vistas = linhasDoPedido_([[de].concat(bloco.acima), [de + 1].concat(bloco.abaixo)].slice(de === 1 ? 1 : 0), true);
  const linhas = linhasDoPedido_(bloco.linhas, false);
  if (!linhas.length) throw torto_();
  return { depoisDe: de, vistas: vistas, linhas: linhas };
}

/**
 * As linhas do pedido, com cada valor conferido pela regra da coluna dele (nas que o programa viu, só o tipo). "dele": os
 * "Opponent" e as Bomb que já estão nas linhas que saem, e que por isso podem voltar (menos o que começa como fórmula).
 */
function linhasDoPedido_(linhas, comNumero, dele) {
  if (linhas === undefined || linhas === null) return [];
  const tamanho = LARGURA_DO_RELOGIO + (comNumero ? 1 : 0);
  if (!Array.isArray(linhas) || linhas.some((l) => !Array.isArray(l) || l.length !== tamanho
      || l.some((v) => !['string', 'number'].includes(typeof v)) || (comNumero && !(Number.isInteger(l[0]) && l[0] > 1)))) {
    throw torto_();
  }
  if (comNumero) return linhas;
  for (const linha of linhas) {
    const ruim = linha.findIndex((v, j) => !COLUNAS_DO_RELOGIO[j].vale(v)
      && !(dele && dele.has(j) && dele.get(j).includes(v) && !/^=/.test(v)));
    if (ruim >= 0) {
      throw recusa_('valor', 'valor que o script não grava na coluna "' + COLUNAS_DO_RELOGIO[ruim].titulo + '" da aba "'
        + ABA_RELOGIO + '"');
    }
    if (linha[COL_RELOGIO] !== '' && linha[COL_POS] !== '') {
      throw recusa_('valor', 'cada linha dos horários tem o relógio ou o tempo depois do plant, e não os dois');
    }
  }
  return linhas;
}

function iguais_(a, b) {
  return a.length === b.length && a.every((v, j) => v === b[j]);
}

/** A aba nova, no fim da planilha, com o estilo da "Dados das Taticas" e a primeira linha de cada mapa destacada. */
function criarRelogio_(p) {
  p.aba = p.planilha.insertSheet(ABA_RELOGIO, p.planilha.getNumSheets());
  p.titulos = COLUNAS_DO_RELOGIO.map((c) => c.titulo);
  const linhas = p.aba.getMaxRows();
  const borda = SpreadsheetApp.BorderStyle;
  const topo = p.aba.getRange(1, 1, 1, LARGURA_DO_RELOGIO);
  const resto = p.aba.getRange(2, 1, linhas - 1, LARGURA_DO_RELOGIO);
  topo.setValues([p.titulos]).setBackground('#ffd966').setFontWeight('bold').setFontSize(17).setHorizontalAlignment('center')
    .setBorder(true, true, true, true, true, true, '#000000', borda.SOLID_THICK);
  resto.setFontSize(10).setHorizontalAlignment('center')
    .setBorder(null, null, true, null, null, true, '#cccccc', borda.SOLID)
    .setBorder(null, true, null, true, true, null, '#000000', borda.SOLID_THICK);
  COLUNAS_DO_RELOGIO.forEach((c, j) => {
    const coluna = p.aba.getRange(2, j + 1, linhas - 1, 1).setNumberFormat(c.formato);
    if (c.negrito) coluna.setFontWeight('bold');
    if (c.esquerda) coluna.setHorizontalAlignment('left');
    p.aba.setColumnWidth(j + 1, c.largura);
  });
  p.aba.setFrozenRows(1);
  p.aba.setFrozenColumns(4);
  p.aba.setHiddenGridlines(true);
  p.aba.setConditionalFormatRules([SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied(COMECO_DE_MAPA)
    .setBackground('#fff2cc').setRanges([resto]).build()]);
  p.aba.getRange(1, 1, linhas, LARGURA_DO_RELOGIO).createFilter();
  SpreadsheetApp.flush();
}

/** A gravação falhou na aba que acabou de ser criada: tira a aba. Devolve o erro a mostrar. */
function semAAba_(p, motivo) {
  const falha = motivo && motivo.recusa ? motivo.recusa.mensagem : limpo_(motivo);
  let saiu = false;
  tentar_(() => {                      // (o Google pode ter criado a aba e caído antes de responder: ela está lá, em branco)
    p.aba = p.aba || p.planilha.getSheetByName(ABA_RELOGIO);
    saiu = !p.aba;
  });
  for (let vez = 0; vez < 2 && !saiu; vez++) {
    tentar_(() => SpreadsheetApp.flush());
    tentar_(() => {
      p.planilha.deleteSheet(p.aba);
      SpreadsheetApp.flush();
    });
    tentar_(() => { saiu = !p.planilha.getSheetByName(ABA_RELOGIO); });
  }
  return recusa_('interno', saiu ? 'não deu para criar a aba "' + ABA_RELOGIO + '", e nada ficou gravado (' + falha + ')'
    : 'a aba "' + ABA_RELOGIO + '" ficou pela metade: apague essa aba e envie de novo (' + falha + ')', [], { desfeito: saiu });
}

function escreverRelogio_(p, livre, blocos, trocas) {
  const foto = fotografar_(p, 2, p.aba.getMaxRows() - 1);
  conferirRelogio_(p, foto, livre, blocos, trocas);
  const plano = planejar_(p, foto, livre, blocos, trocas);
  const gravadas = blocos.concat(trocas).reduce((n, x) => n + (x.linhas || x.depois).length, 0);
  if (!plano.escritas.length) return { ok: true, gravadas: gravadas, primeiras: [], aviso: '' };       // já está tudo assim
  try {
    abrirLinhas_(p, plano);
    mesmaAba_(p, foto, plano);
  } catch (erro) {
    const brancas = fecharLinhas_(p, plano);
    if (erro && erro.recusa) throw erro;
    throw recusa_('interno', 'a planilha não deixou pôr linhas na aba "' + ABA_RELOGIO + '", e nada foi gravado' + brancas
      + ' (' + limpo_(erro) + ')', [], { desfeito: true });
  }
  let ficou;
  try {
    escreverLinhas_(p, plano.escritas);
    ficou = comoFicou_(p, foto, plano);
    if (ficou.faltam) throw new Error('linhas trocadas de lugar');
    if (ficou.ruim) throw new Error('a célula ' + endereco_(ficou.ruim) + ' ficou com outro valor');
  } catch (erro) {
    throw desfazerRelogio_(p, foto, plano, erro);
  }
  // Já está tudo gravado: daqui em diante nada pode virar erro.
  if (ficou.mexeram) {
    return { ok: true, gravadas: gravadas, primeiras: [], aviso: 'alguém mudou as linhas da aba "' + ABA_RELOGIO
      + '" de lugar enquanto o programa gravava: não se perdeu nada, mas pode ter ficado linha em branco no meio' };
  }
  const sobras = apagarVazias_(p, plano.sobras);
  const agora = (linha) => linha - sobras.sairam.filter((s) => s < linha).length;
  const avisos = [sobras.ficaram.map(([linha, motivo]) => 'a linha ' + agora(linha) + ' da aba "' + ABA_RELOGIO
    + '" ficou em branco: ' + motivo).join('; ')];
  if (plano.sobras.length) {
    tentar_(() => {
      if (!faltam_(ficou.certas, fotografar_(p, 2, p.aba.getMaxRows() - 1).linhas, deQuem_)) return;
      avisos.push('alguém mexeu na aba "' + ABA_RELOGIO + '" enquanto o programa gravava, e pode ter saído uma linha que não '
        + 'era para sair: confira (no Google, Arquivo > Histórico de versões)');
    });
  }
  if (plano.presos.length) {
    avisos.push('na aba "' + ABA_RELOGIO + '", há algo seu ao lado das kills, e por isso não ficou na ordem do relógio '
      + (plano.presos.length > 1 ? 'nenhum round das linhas ' : 'o round da linha ')
      + plano.presos.map(agora).sort((a, b) => a - b).join(', '));
  }
  if (plano.cresceu) {
    let filtro = 'não consegui ver se o filtro da aba "' + ABA_RELOGIO + '" chega até a última linha';
    tentar_(() => { filtro = estenderFiltro_(p, [agora(plano.ultima)]); });
    avisos.push(filtro);
  }
  tentar_(() => SpreadsheetApp.flush());
  return {
    ok: true, gravadas: gravadas, primeiras: plano.primeiras.map((e) => agora(e.linha)),
    aviso: avisos.filter((a) => a).join('; '),
  };
}

/**
 * As linhas das trocas e as vizinhas das novas têm que estar como o programa viu, e a primeira livre tem que ser a mesma. (A
 * Bomb da nossa fórmula, não: se ela mudou, foi porque ele preencheu a outra aba, e nesta ninguém mexeu.)
 */
function conferirRelogio_(p, foto, livre, blocos, trocas) {
  const topo = p.aba.getRange(1, 1, 1, largura_(p)).getFormulas()[0];
  if (topo.some((f) => f) || (foto.formulas[0] || []).some((f) => ENCHE_A_COLUNA.test(f))) {
    throw recusa_('formula', 'a aba "' + ABA_RELOGIO + '" vem de uma fórmula: o script não escreve nela');
  }
  const antes = [].concat(...trocas.map((t) => t.antes));
  const mudaram = [].concat(...antes.concat(...blocos.map((b) => b.vistas)).map((linha) => (foto.linhas[linha[0] - 2]
    || LINHA_VAZIA).map((v, j) => [linha[0], j + 1, v])
    .filter((d, j) => d[2] !== linha[j + 1] && !(j === COL_BOMB && foto.ligadas[linha[0] - 2]))));
  if (mudaram.length) {
    const onde = endereco_({ linha: mudaram[0][0], coluna: mudaram[0][1] });
    throw recusa_('mudou', 'a aba "' + ABA_RELOGIO + '" mudou depois da leitura (célula ' + onde + ')', mudaram);
  }
  if (livre_(foto) !== livre) {
    throw recusa_('mudou', 'a aba "' + ABA_RELOGIO + '" mudou depois da leitura: a primeira linha livre agora é a '
      + livre_(foto));
  }
  const comFormula = antes.find((linha) => foto.formulas[linha[0] - 2].some((f) => f));
  if (comFormula) {
    throw recusa_('formula', 'a linha ' + comFormula[0] + ' da aba "' + ABA_RELOGIO + '" tem uma fórmula nas '
      + largura_(p) + ' primeiras colunas: o script não escreve nela');
  }
}

/**
 * O que gravar em cada linha, com os números já contando as que entram: "escritas" ({linha, valores, formatos, ligada: a Bomb
 * vai como fórmula, soBomb: só a célula dela muda, antes: o que estava na linha}), "entram" ([linha, quantas entram embaixo
 * dela], de baixo para cima), "sobras" (as que ficam em branco e saem), "primeiras" (a primeira escrita de cada bloco novo) e
 * "presos" (uma linha de cada round que não pôde ser posto na ordem do relógio).
 */
function planejar_(p, foto, livre, blocos, trocas) {
  const maximo = p.aba.getMaxRows();
  const anotadas = anotadas_(p, [].concat(...trocas.map((t) => t.antes.map((l) => l[0]))));
  const entram = new Map();
  const escritas = [];
  const presos = [];
  const entrar = (linha, valores, continua) => {
    entram.set(linha, (entram.get(linha) || 0) + 1);
    escritas.push({ de: linha, embaixo: entram.get(linha), valores: valores, continua: continua });
  };
  for (const troca of trocas) {
    const antes = troca.antes.slice().sort((a, b) => a[0] - b[0]);
    const { pares, emOrdem, preso } = casar_(antes, troca.depois, anotadas);
    if (preso) presos.push(antes[0]);
    // A Bomb que as fórmulas deste round mostram, ou mostravam na leitura: se o programa só a repete, a linha gravada fica com a
    // fórmula, também a que entra agora (com um texto numa só, o round teria dois nomes quando ele trocasse a da outra aba)
    const mostram = [].concat(...antes.filter((l) => foto.ligadas[l[0] - 2])
      .map((l) => [l[1 + COL_BOMB], foto.linhas[l[0] - 2][COL_BOMB]].map((v) => String(v).trim())));
    const continua = (valores) => iguais_(valores.slice(0, 4), antes[0].slice(1, 5)) && mostram.includes(valores[COL_BOMB]);
    let embaixo = antes[antes.length - 1][0];
    troca.depois.forEach((valores, j) => {
      const velha = antes[pares[j]];
      if (!velha) return entrar(embaixo, valores, continua(valores));
      if (emOrdem) embaixo = velha[0];
      // (o "?" de texto, de um código de antes, passa a ser a fórmula mesmo que nada mais mude na linha)
      const soBomb = iguais_(velha.slice(1), valores);
      if (soBomb && (valores[COL_BOMB] !== '?' || foto.ligadas[velha[0] - 2] || !ligacao_(p))) return;
      escritas.push({ de: velha[0], valores: valores, continua: continua(valores), soBomb: soBomb });
    });
    antes.filter((_, i) => !pares.includes(i))
      .forEach((l) => escritas.push({ de: l[0], valores: LINHA_VAZIA, sobra: true }));
  }
  let ultima = livre - 1;
  const primeiras = blocos.map((bloco) => {
    const primeira = escritas.length;
    // (a aba sem nenhuma linha já tem as em branco dela, com o estilo; fora isso, a linha entra e fica com o da de cima)
    for (const valores of bloco.linhas) {
      ultima++;
      if (livre === 2 && ultima <= maximo) escritas.push({ de: ultima, valores: valores });
      else entrar(livre === 2 ? maximo : bloco.depoisDe, valores);
    }
    return escritas[primeira];
  });
  const mais = [...entram];
  const deCima = (linha) => linha + mais.filter((m) => m[0] < linha).reduce((n, m) => n + m[1], 0);
  const [topo, quantas] = pedaco_(escritas.length ? escritas.map((e) => Math.max(2, e.de)) : [2]);
  const formatos = p.aba.getRange(topo, 1, quantas, LARGURA_DO_RELOGIO).getNumberFormats();
  for (const e of escritas) {
    const tinha = formatos[Math.max(2, e.de) - topo];
    const i = e.de - 2;
    e.linha = deCima(e.de) + (e.embaixo || 0);
    e.formatos = COLUNAS_DO_RELOGIO.map((c, j) => (c.serve && c.serve.test(tinha[j]) ? tinha[j] : c.formato));
    if (!e.embaixo) {
      const rico = foto.ricos.length ? foto.ricos[i][0] : null;
      e.antes = { crus: foto.crus[i], formatos: tinha, linha: foto.marcadas[i], ligada: foto.ligadas[i] > 0, rico: rico };
    }
    e.ligada = !e.sobra && (e.valores[COL_BOMB] === '?' || !!e.continua) && !!ligacao_(p);     // (as outras, texto)
    if (e.ligada) e.formatos[COL_BOMB] = 'General';         // (no formato de texto, a fórmula vira texto)
  }
  return {
    escritas: escritas, entram: mais.sort((a, b) => b[0] - a[0]), maximo: maximo, primeiras: primeiras,
    presos: presos.map((l) => deCima(l[0])), sobras: escritas.filter((e) => e.sobra).map((e) => e.linha),
    ultima: ultima + trocas.reduce((n, t) => n + Math.max(0, t.depois.length - t.antes.length), 0),
    cresceu: blocos.length > 0 || mais.length > 0,
  };
}

/** [a primeira, quantas até a última] das linhas dadas. */
function pedaco_(linhas) {
  const primeira = linhas.reduce((a, b) => Math.min(a, b));
  return [primeira, linhas.reduce((a, b) => Math.max(a, b)) - primeira + 1];
}

/**
 * Das linhas dadas, as com alguma coisa do analista: escrita à direita das 13 colunas, ou numa nota. O que ele escreveu é
 * daquela kill, e não do lugar. (A fórmula não conta: ela faz a conta da linha, seja qual for a kill.)
 */
function anotadas_(p, linhas) {
  if (!linhas.length) return new Set();
  const [primeira, quantas] = pedaco_(linhas);
  const largura = Math.max(LARGURA_DO_RELOGIO, p.aba.getLastColumn());
  const area = p.aba.getRange(primeira, 1, quantas, largura);
  const notas = area.getNotes();
  let tem = (i) => notas[i].some((n) => n);
  if (largura > LARGURA_DO_RELOGIO) {
    const direita = p.aba.getRange(primeira, LARGURA_DO_RELOGIO + 1, quantas, largura - LARGURA_DO_RELOGIO);
    const [valores, formulas, soNota, daColuna] = [direita.getValues(), direita.getFormulas(), tem, deFormula_(p, largura)];
    tem = (i) => soNota(i) || valores[i].some((v, j) => escrita_(v) && !formulas[i][j] && !daColuna[LARGURA_DO_RELOGIO + j]);
  }
  return new Set(linhas.filter((linha) => tem(linha - primeira)));
}

/** De cada coluna: ela vem de uma fórmula só, no alto (ARRAYFORMULA)? O que ela mostra em cada linha não foi escrito ali. */
function deFormula_(p, largura) {
  const topo = p.aba.getRange(1, 1, Math.min(2, p.aba.getMaxRows()), largura).getFormulas();
  return topo[0].map((_, j) => topo.some((linha) => ENCHE_A_COLUNA.test(linha[j])));
}

/** Célula com alguma coisa (a caixinha desmarcada não conta). */
function escrita_(valor) {
  return valor !== '' && valor !== false;
}

/**
 * Para cada linha de "depois", qual de "antes" vira ela (-1: entra uma nova). Só sobra linha se são menos, e só entra se são
 * mais. Com as linhas juntas, elas ficam na ordem de "depois", a do relógio ("emOrdem"). Se isso deixaria o que o analista
 * escreveu do lado de outra kill ("preso"), ou se elas estão espalhadas (ele ordenou a aba por outra coluna), cada kill fica
 * na linha em que já está, e as que faltam entram embaixo da última.
 */
function casar_(antes, depois, anotadas) {
  const mesmas = (i, j, colunas) => colunas.every((c) => antes[i][c + 1] === depois[j][c]);
  const mesmaKill = (i, j) => mesmas(i, j, [COL_JOGADOR, COL_EVENTO]);
  const mesmaHora = (i, j) => mesmas(i, j, [COL_RELOGIO, COL_POS]);
  const mesmoOponente = (i, j) => !['', '?'].includes(depois[j][COL_OPONENTE]) && mesmas(i, j, [COL_OPONENTE]);
  const nota = (i, j) => (iguais_(antes[i].slice(1), depois[j]) ? 8 : mesmaKill(i, j) ? (mesmaHora(i, j) ? 6 : 4)
    : mesmaHora(i, j) && mesmas(i, j, [COL_EVENTO]) ? 2 : 0) + (mesmaKill(i, j) && mesmoOponente(i, j) ? 0.5 : 0)
    + (anotadas.has(antes[i][0]) ? 1 : 0);
  // (com o adversário já escrito na linha, "a mesma kill" é também a do mesmo adversário)
  const doMesmo = (i, j) => mesmaKill(i, j) && (['', '?'].includes(antes[i][COL_OPONENTE + 1]) || mesmas(i, j, [COL_OPONENTE]));
  const juntas = antes[antes.length - 1][0] - antes[0][0] === antes.length - 1;
  if (juntas) {
    const pares = casarEmOrdem_(antes.length, depois.length, nota);
    const perdida = antes.some((linha, i) => anotadas.has(linha[0]) && depois.some((_, j) => doMesmo(i, j))
      && !(pares.includes(i) && doMesmo(i, pares.indexOf(i))));
    if (!perdida) return { pares: pares, emOrdem: true, preso: false };
  }
  const pares = depois.map(() => -1);
  const todos = [].concat(...antes.map((_, i) => depois.map((__, j) => [nota(i, j), i, j])));
  for (const [, i, j] of todos.sort((a, b) => b[0] - a[0] || a[1] - b[1] || a[2] - b[2])) {
    if (pares[j] < 0 && !pares.includes(i)) pares[j] = i;
  }
  return { pares: pares, emOrdem: false, preso: juntas };
}

/**
 * Os pares que não trocam a ordem de "depois", com a maior soma das notas. A primeira linha de "depois" sempre fica numa que
 * já existe (a que entra vai embaixo de uma do round, nunca embaixo do título).
 */
function casarEmOrdem_(n, m, nota) {
  // somas[i][j]: a melhor soma das notas da linha i e da j em diante
  const somas = Array.from({ length: n + 1 }, () => Array(m + 1).fill(-Infinity));
  const opcoes = (i, j) => [[i < n && j < m ? nota(i, j) + somas[i + 1][j + 1] : -Infinity, 1, 1],
    [n > m && i < n ? somas[i + 1][j] : -Infinity, 1, 0], [m > n && j > 0 && j < m ? somas[i][j + 1] : -Infinity, 0, 1]];
  const melhor = (i, j) => opcoes(i, j).reduce((a, b) => (b[0] > a[0] ? b : a));
  somas[n][m] = 0;
  for (let i = n; i >= 0; i--) for (let j = m; j >= 0; j--) if (i < n || j < m) somas[i][j] = melhor(i, j)[0];
  const pares = Array(m).fill(-1);
  for (let i = 0, j = 0; i < n || j < m;) {
    const [, di, dj] = melhor(i, j);
    if (di && dj) pares[j] = i;
    i += di;
    j += dj;
  }
  return pares;
}

/** Abre as linhas em branco que faltam, de baixo para cima (assim os números das de cima não mudam). */
function abrirLinhas_(p, plano) {
  for (const [linha, quantas] of plano.entram) {
    if (linha > 1) {
      p.aba.insertRowsAfter(linha, quantas);
      continue;
    }
    // Logo embaixo do título: o estilo é o de uma linha de baixo (a segunda, porque a primeira tem a borda do título)
    p.aba.insertRowsBefore(2, quantas);
    const colunas = p.aba.getMaxColumns();
    const de = p.aba.getRange(Math.min(quantas + 3, p.aba.getMaxRows()), 1, 1, colunas);
    const tipos = SpreadsheetApp.CopyPasteType;
    for (const tipo of [tipos.PASTE_FORMAT, tipos.PASTE_CONDITIONAL_FORMATTING]) {
      de.copyTo(p.aba.getRange(2, 1, quantas, colunas), tipo, false);
    }
  }
  SpreadsheetApp.flush();
}

/** Não deu para gravar: tira de novo as linhas em branco que entraram. Devolve o que dizer das que ficaram ("" se nenhuma). */
function fecharLinhas_(p, plano) {
  tentar_(() => SpreadsheetApp.flush());
  let entraram = 0;
  const sei = tentar_(() => { entraram = p.aba.getMaxRows() - plano.maximo; });
  const abertas = [];
  for (const par of plano.entram) {      // (se o Google parou no meio, as que entraram são as primeiras: de baixo para cima)
    if (entraram < par[1]) break;
    entraram -= par[1];
    abertas.push(par);
  }
  const linhas = [].concat(...abertas.map(([linha, quantas]) => {
    const acima = abertas.filter((a) => a[0] < linha).reduce((n, a) => n + a[1], 0);
    return Array.from({ length: quantas }, (_, i) => linha + acima + i + 1);
  }));
  const ficaram = apagarVazias_(p, linhas).ficaram.length;
  if (!sei) return ' (podem ter ficado linhas em branco no meio)';
  return ficaram ? ' (só ficou linha em branco no meio: ' + ficaram + ')' : '';
}

/** A última leitura antes de gravar: a aba inteira tem que ser a da foto, com as linhas que entraram em branco. */
function mesmaAba_(p, foto, plano) {
  const vazia = LINHA_VAZIA.map(cru_);
  const cruas = (linhas, ligada) => linhas.map((linha, i) => (ligada(i) ? marcada_(linha.map(cru_)) : linha.map(cru_)));
  const esperados = comAsQueEntraram_(cruas(foto.crus, (i) => foto.ligadas[i]), plano, vazia);
  SpreadsheetApp.flush();              // (a leitura de baixo não pode vir da memória do script)
  const linhas = p.aba.getMaxRows() - 1;
  const formulas = foto.ligadas.some((l) => l) ? p.aba.getRange(2, COL_BOMB + 1, linhas, 1).getFormulas() : [];
  const agora = cruas(p.aba.getRange(2, 1, linhas, LARGURA_DO_RELOGIO).getValues(),
    (i) => formulas.length > 0 && nossa_(p, formulas[i][0]));
  const mudou = agora.findIndex((linha, i) => !iguais_(linha, esperados[i] || vazia));
  if (mudou >= 0 || agora.length < esperados.length) {
    throw recusa_('mudou', 'alguém mexeu na aba "' + ABA_RELOGIO + '" depois da leitura'
      + (mudou < 0 ? '' : ' (perto da linha ' + (mudou + 2) + ')'));
  }
}

/** As linhas da foto (a primeira é a 2) com as em branco que entraram. */
function comAsQueEntraram_(linhas, plano, vazia) {
  const todas = linhas.slice();
  for (const [linha, quantas] of plano.entram) todas.splice(linha - 1, 0, ...Array(quantas).fill(vazia));
  return todas;
}

/**
 * Entre a última leitura e a gravação ninguém segura a aba: quem a ordenar bem ali faz os horários caírem em linhas de outros
 * rounds. Por isso ela é lida inteira depois de gravar. "mexeram": uma linha que o script não gravou agora é de outra kill
 * (o que ele digitar nas outras colunas de um round não conta); "faltam": das linhas que tinham que estar na aba, quantas não
 * estão em lugar nenhum dela; "ruim": a primeira célula gravada que ficou com outro valor.
 */
function comoFicou_(p, foto, plano) {
  const certas = comAsQueEntraram_(foto.marcadas, plano, LINHA_VAZIA);
  const gravadas = new Set(plano.escritas.map((e) => e.linha - 2));
  plano.escritas.forEach((e) => { certas[e.linha - 2] = e.ligada ? marcada_(e.valores) : e.valores; });
  const agora = fotografar_(p, 2, p.aba.getMaxRows() - 1).marcadas;
  const mexeram = certas.some((linha, i) => !gravadas.has(i) && !vazia_(linha) && deQuem_(linha) !== deQuem_(agora[i]));
  const ruim = plano.escritas.map((e) => ({
    linha: e.linha, coluna: 1 + certas[e.linha - 2].findIndex((v, j) => v !== (agora[e.linha - 2] || LINHA_VAZIA)[j]),
  })).find((c) => c.coluna);
  return { certas: certas, mexeram: mexeram, faltam: mexeram ? faltam_(certas, agora, String) : 0, ruim: ruim };
}

/** De que kill é a linha (o round, o jogador e o evento), sem os horários e o resto. */
function deQuem_(linha) {
  return String([0, 1, 2, COL_ROUND, COL_JOGADOR, COL_EVENTO].map((c) => (linha || LINHA_VAZIA)[c]));
}

/** Das linhas de "certas", quantas não estão em lugar nenhum de "agora". */
function faltam_(certas, agora, chave) {
  const ha = new Map();
  agora.map(chave).forEach((linha) => ha.set(linha, (ha.get(linha) || 0) + 1));
  return certas.filter((linha) => !vazia_(linha)).map(chave).filter((linha) => {
    ha.set(linha, (ha.get(linha) || 0) - 1);
    return ha.get(linha) < 0;
  }).length;
}

function cru_(valor) {
  return ehData_(valor) ? 'data ' + valor.getTime() : typeof valor + ' ' + valor;
}

/** O valor do pedido como vai para a célula: a data e o relógio são números; o texto fica texto pelo formato "@". */
function paraACelula_(valor, j) {
  if (valor === '') return '';
  if (j === COL_DATA) return serial_(valor);
  if ((j !== COL_RELOGIO && j !== COL_POS) || valor === '?') return valor;
  const [m, s] = valor.split(':').map(Number);
  return (m * 60 + s) / 1440;          // (2:20 é guardado como duas horas e vinte, igual ao que ele digita)
}

/**
 * Grava as 13 colunas das linhas ("soBomb": só a da Bomb), em pedaços de linhas seguidas. O formato vai antes: é ele que segura o texto. A fórmula da
 * Bomb leva o número da linha em que ela está: se alguém ordenar a aba ou puser linhas no meio, o Google muda o número junto.
 */
function escreverLinhas_(p, escritas) {
  for (const grupo of linhasSeguidas_(escritas.filter((e) => e.soBomb))) {
    p.aba.getRange(grupo[0].linha, COL_BOMB + 1, grupo.length, 1).setNumberFormats(grupo.map((e) => [e.formatos[COL_BOMB]]))
      .setValues(grupo.map((e) => [formulaDaBomb_(p, e.linha)]));
  }
  for (const grupo of linhasSeguidas_(escritas.filter((e) => !e.soBomb))) {
    const area = p.aba.getRange(grupo[0].linha, 1, grupo.length, LARGURA_DO_RELOGIO);
    if (grupo.some((e) => !e.antes || !iguais_(e.formatos, e.antes.formatos))) {
      area.setNumberFormats(grupo.map((e) => e.formatos));
    }
    area.setValues(grupo.map((e) => e.valores.map((v, j) => (j === COL_BOMB && e.ligada ? formulaDaBomb_(p, e.linha)
      : paraACelula_(v, j)))));
  }
  SpreadsheetApp.flush();
  soltarBombas_(p, escritas.filter((e) => e.ligada));
}

/** A fórmula que o Google não aceitou, ou que deu erro, vira o "?" de sempre: ela não pode barrar os horários. */
function soltarBombas_(p, ligadas) {
  if (!ligadas.length) return;
  const [primeira, quantas] = pedaco_(ligadas.map((e) => e.linha));
  const area = p.aba.getRange(primeira, COL_BOMB + 1, quantas, 1);
  const [formulas, valores] = [area.getFormulas(), area.getValues()];
  const ruins = ligadas.filter((e) => {
    const [formula, valor] = [formulas, valores].map((coluna) => coluna[e.linha - primeira][0]);
    // (qualquer outra coisa nela é sinal de que alguém trocou as linhas de lugar: quem olha isso é comoFicou_)
    return nossa_(p, formula) ? DEU_ERRO.test(valor) : !formula && nossa_(p, String(valor));
  });
  for (const e of ruins) {
    e.ligada = false;
    e.formatos[COL_BOMB] = COLUNAS_DO_RELOGIO[COL_BOMB].formato;
    p.aba.getRange(e.linha, COL_BOMB + 1).setNumberFormat(e.formatos[COL_BOMB]).setValues([[e.valores[COL_BOMB]]]);
  }
  if (ruins.length) SpreadsheetApp.flush();
}

/** As células das linhas que agora não têm o valor esperado: [[linha, coluna, valor], ...]. Lê tudo de uma vez. */
function outrosValores_(p, escritas, esperado) {
  if (!escritas.length) return [];
  const [primeira, quantas] = pedaco_(escritas.map((e) => e.linha));
  const foto = fotografar_(p, primeira, quantas);
  return [].concat(...escritas.map((e) => foto.linhas[e.linha - primeira].map((v, j) => [e.linha, j + 1, v])
    .filter((d, j) => foto.marcadas[e.linha - primeira][j] !== esperado(e)[j])));
}

/**
 * A gravação falhou no meio: cada linha volta a ter o que tinha (as que entraram ficam em branco e saem) e tudo é
 * conferido. Devolve o erro a mostrar, com "desfeito" (false: sobrou célula com o valor novo, listada em "diferentes").
 * Se alguém trocou as linhas de lugar no meio da gravação, voltar pelo número da linha estragaria outras: fica como está.
 */
function desfazerRelogio_(p, foto, plano, motivo) {
  const falha = limpo_(motivo);
  let mexeram = false;
  tentar_(() => {
    SpreadsheetApp.flush();
    mexeram = comoFicou_(p, foto, plano).mexeram;
  });
  if (mexeram) {
    return recusa_('mexeram', 'alguém ordenou a aba "' + ABA_RELOGIO + '", ou pôs ou tirou linhas dela, enquanto o programa '
      + 'gravava, e linhas de outros rounds podem ter se perdido: volte a aba para como estava antes do envio (no Google, '
      + 'Arquivo > Histórico de versões) e envie de novo, sem mexer nela até o fim', [], { desfeito: false });
  }
  let sobraram = null;
  for (const grupos of [linhasSeguidas_(plano.escritas), plano.escritas.map((e) => [e])]) {
    tentar_(() => SpreadsheetApp.flush());               // o que ficou na fila da gravação que falhou
    grupos.forEach((grupo) => tentar_(() => voltarLinhas_(p, grupo)));
    try {
      SpreadsheetApp.flush();
      sobraram = outrosValores_(p, plano.escritas, (e) => (e.antes ? e.antes.linha : LINHA_VAZIA));
    } catch (erro) {
      sobraram = null;
    }
    if (sobraram && !sobraram.length) {
      return recusa_('interno', 'a planilha recusou a gravação na aba "' + ABA_RELOGIO + '" e nada ficou gravado'
        + fecharLinhas_(p, plano) + ' (' + falha + ')', [], { desfeito: true });
    }
  }
  return recusa_('interno', 'a planilha recusou a gravação no meio, na aba "' + ABA_RELOGIO + '", e não deu para desfazer '
    + 'tudo: ' + (sobraram ? sobraram.length + ' célula(s) ficaram com outro valor' : 'confira as linhas do envio')
    + ' (' + falha + ')', sobraram || [], { desfeito: false });
}

function voltarLinhas_(p, grupo) {
  const area = p.aba.getRange(grupo[0].linha, 1, grupo.length, LARGURA_DO_RELOGIO);
  const ligada = (e, j) => j === COL_BOMB && !!e.antes && e.antes.ligada;        // (a fórmula volta como fórmula)
  area.setNumberFormats(grupo.map((e) => (e.antes || e).formatos.map((f, j) => (ligada(e, j) ? 'General' : f))));
  area.setValues(grupo.map((e) => LINHA_VAZIA.map((_, j) => (ligada(e, j) ? formulaDaBomb_(p, e.linha)
    : e.antes ? comoEstava_(p, e.antes, j) : ''))));
  for (const e of grupo) {             // (o "Link" clicável que ele tenha posto no lugar do endereço)
    const rico = e.antes && !ehEndereco_(e.antes.crus[COL_LINK]) && e.antes.rico;
    if (rico && rico.getText()) p.aba.getRange(e.linha, COL_LINK + 1).setRichTextValue(rico);
  }
  SpreadsheetApp.flush();
}

/** O valor de antes, pronto para gravar de volta com o mesmo tipo. */
function comoEstava_(p, antes, j) {
  const cru = antes.crus[j];
  if (typeof cru === 'string') {       // texto continua texto
    return cru === '' || ehEndereco_(cru) || antes.formatos[j] === '@' ? cru : "'" + cru;
  }
  if ((j === COL_RELOGIO || j === COL_POS) && RELOGIO.test(antes.linha[j])) return paraACelula_(antes.linha[j], j);
  return deVolta_(p, cru);
}

/**
 * O único lugar em que o script apaga linhas: só as que estão em branco de ponta a ponta (a caixinha desmarcada não conta), de
 * baixo para cima, cada uma lida de novo logo antes de sair. Devolve {sairam: [linha, ...], ficaram: [[linha, por que],
 * ...]}, com os números de antes.
 */
function apagarVazias_(p, linhas) {
  if (!linhas.length) return { sairam: [], ficaram: [] };
  const colunas = p.aba.getMaxColumns();
  const mudou = 'alguém mexeu na aba durante a gravação';
  const motivos = new Map();
  let sairam = [];
  tentar_(() => {
    const [primeira, quantas] = pedaco_(linhas);
    const area = p.aba.getRange(primeira, 1, quantas, colunas);
    const [notas, formulas, valores] = [area.getNotes(), area.getFormulas(), area.getValues()];
    const daColuna = deFormula_(p, colunas);
    for (const linha of linhas) {
      const i = linha - primeira;
      if (valores[i].slice(0, LARGURA_DO_RELOGIO).some(escrita_)) motivos.set(linha, mudou);
      else if (notas[i].some(escrita_) || formulas[i].some(escrita_) || valores[i].some((v, j) => escrita_(v) && !daColuna[j])) {
        motivos.set(linha, 'tem algo seu à direita dela (ou uma nota), e por isso não foi apagada');
      }
    }
    const vazias = linhas.filter((linha) => !motivos.has(linha)).sort((a, b) => b - a);
    const havia = p.aba.getMaxRows();
    const foram = vazias.filter((linha) => tentar_(() => {
      if (p.aba.getRange(linha, 1, 1, colunas).getValues()[0].some((v, j) => escrita_(v) && !daColuna[j])) {
        motivos.set(linha, mudou);
        throw new Error(mudou);
      }
      p.aba.deleteRow(linha);
    }));
    tentar_(() => SpreadsheetApp.flush());
    const menos = havia - p.aba.getMaxRows();
    sairam = menos === foram.length ? foram : vazias.slice(0, Math.max(0, menos));
  });
  const porque = (linha) => motivos.get(linha) || 'o Google não deixou apagar';
  return {
    sairam: sairam,
    ficaram: linhas.filter((l) => !sairam.includes(l)).sort((a, b) => a - b).map((l) => [l, porque(l)]),
  };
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
  return letra_(celula.coluna) + celula.linha;
}

/** 28 -> "AB". */
function letra_(coluna) {
  let letras = '';
  for (let n = coluna; n > 0; n = Math.floor((n - 1) / 26)) {
    letras = String.fromCharCode(65 + (n - 1) % 26) + letras;
  }
  return letras;
}
