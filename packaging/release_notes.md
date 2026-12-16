## Novidades nesta versão

- **Quem desativou sai pelo replay (live de uma tela só):** na defesa ganha pela desativação, o programa lê o card "WATCHING Atom.100T" do replay que passa logo depois do banner e põe o nome na coluna Objetivo (antes ficava "?").
- **Quem plantou ou desativou na grade de 5 telas:** regras novas (o quadradinho mais perto quando duas telas apontam para o dono, eliminação entre os vivos, o aparelho de desativar fraco, o kill feed com 1 só vivo e o aviso "(F) DEFUSE" na tela de quem planta). Nas lives de treino, 12 rounds que saíam "?" agora saem com o nome certo.
- **Dono de cada tela pelo card da escolha de operador** (o card mais à direita do nosso time é o do dono da tela). Quando a grade se rearruma (alguém cai e 5 telas viram 4, e voltam), o dono é conferido de novo; na dúvida a tela fica sem dono, nunca com outro nome.
- **Kill feed (live de uma tela só):** 2 kills seguidas do mesmo jogador em que a 1ª linha desce no feed agora contam as duas (C9 5/12 Clubhouse round 11 e CAG 4/12 STATS 2 Clubhouse round 5, Spiritz).
- **Fogo amigo (TK):** TK nosso na 1ª linha do round dá OPD para quem morreu. Na live de uma tela só, TK deles na 1ª linha vira aviso para conferir, e "ganho por eliminação com 4 kills" com o TAB mostrando 1 morte deles sem kill nossa diz "(fogo amigo, suicídio ou kill não lida?)".
- **Nenhum round piorou** contra a 0.17.14 em todas as lives com gabarito: só mudaram rounds de errado ou "?" para o certo.
- **Prova cega (32 lives):** a nota não mudou; 1 round saiu do "?" para o nome certo (SESH 6/16 Fortress round 8, o plant do Hotancold).
- **Outras lives (88):** kills 189 → 191 de 212 rounds de dezembro e 12 objetivos com o nome certo no lugar do "?".
- O replay, o aviso "(F) DEFUSE" e o dono pelo card só valem nas lives analisadas nesta versão.

### Detalhes da 0.17.15

- **Replay da desativação (live de uma tela só).** Na defesa ganha com o losango ou "DEFUSER
  DISABLED", o jogo passa o replay de quem desativou (a marca "REPLAY" em cima à direita e o card
  "WATCHING Atom.100T" embaixo à esquerda). O nome só vale com 3 leituras ou mais do mesmo jogador
  nosso (80% das leituras do card), vivo no kill feed; senão continua "?". No ataque o replay não
  mostra quem plantou, então ali nada muda. Na grade, o nome continua vindo da barra de cima.
- **Grade: quem plantou ou desativou.** Regras novas, que só preenchem o "?" (nunca trocam um nome):
  - duas telas de jogadores vivos apontando para o ícone do dono (uma delas mostra o do vizinho):
    vale a do quadradinho mais perto, se a diferença passa de 0,175 (M80 6/21 Labs round 2, o
    Spiritz; CAG 6/28 Border round 1, o Hotancold);
  - eliminação entre os vivos: se a tela de cada vivo menos um mostra o quadradinho no ícone de
    outro jogador, plantou o que sobra (CAG 6/28 Lair round 7, o Kason). Quem o kill feed leu
    morrendo 2 vezes no round conta como vivo (só se morre uma vez);
  - desativação com o aparelho fraco na tela de quem desativa: vale quando as telas dos mortos
    também mostram o aparelho fraco nos mesmos segundos e só um vivo tem o aparelho (M80 6/21 Labs
    round 10, o Atom; SSG 6/16 pt 2 Border round 9, o Spiritz);
  - desativação com ninguém vivo pelas telas (contradição: alguém desativou): vale o kill feed, só
    se ele deixa exatamente 1 dos nossos vivo (C9 6/29 Bank round 4, o Atom);
  - o aviso "(F) DEFUSE" com o ícone do desativador, que aparece na tela de quem está plantando
    uns 6 a 7 s antes do plant (5F 6/3 Lair round 12, DZ 6/8 Border round 10 e CAG 6/28 Lair
    round 9: o Hotancold). Com o aviso em duas telas, ou numa tela sem dono, não sai nome. Esse só
    vale nas lives analisadas nesta versão.
- **Grade: dono de cada tela.** Na escolha de operador, o card mais à direita da fileira do
  nosso time é sempre o do dono da tela. O programa lê só o nome-base do nick (Kason.SSG é o
  Kason: a tag do time não conta, porque muda na janela de transferências). Toda vez que a grade
  se rearruma (5 telas viram 4 e voltam, a tela cheia no meio, mesmo que por 2 s), cada tela que
  volta começa um trecho novo e o dono é conferido de novo nele; a tela que só pisca, sem outra
  grade no meio, continua no mesmo trecho. A tela sem dono ganha o do card com 2 leituras do
  mesmo jogador (3 na grade de 5), se as mortes do trecho não apontam outro e nenhuma outra tela
  já é dele. Se o card ou as mortes contradizem o dono, ou se o dono muda bem na hora do plant ou
  da desativação, a tela fica sem dono naquele round, nunca com outro nome. O resultado.txt diz
  por quê ("tela 3: dono Spiritz pelo card da escolha de operador"). Para dizer de quem é a tela
  pelas mortes, quem o kill feed leu morrendo 2 vezes no round (nome trocado) não conta, e nessa
  tela o dono precisa de 2 votos de folga (Outlast 6/4 Consulate round 1: a tela do Hotancold).
  Custa cerca de 1 minuto numa live em grade de 3 horas; nada na tela única.
- **Kill feed: duas kills seguidas do mesmo jogador (live de uma tela só).** Quando a linha da 1ª
  kill desce uma posição no feed e a 2ª entra no lugar dela, o programa achava que era a mesma
  linha repetida. Agora conta as duas. Consertou o C9 5/12 Clubhouse round 11 e o CAG 4/12 STATS 2
  Clubhouse round 5 (as duas do Spiritz; no CAG, o TAB deixa de dar a kill ao Kason, e o resumo do
  round mostra "TAB diferente: Spiritz 2 kills (feed 3); Kason 1 kill (feed 0)"). É uma regra
  geral do feed, não exceção.
- **Fogo amigo (TK).** TK nosso: a vítima morre, e ninguém nosso ganha kill. Se é a 1ª linha do
  round, o primeiro duelo é OPD de quem morreu (como você faz). Na live de uma tela só, TK deles na
  1ª linha: o primeiro duelo continua sendo a 1ª linha com um dos nossos e o round ganha o aviso
  "a 1ª linha do feed do round é fogo amigo deles (um adversário matou outro em 1:02:15): o
  primeiro duelo é a 1ª linha com um dos nossos; conferir". Os adversários são reconhecidos pelos
  nicks vistos na live, não pela tag.
- **"Ganho por eliminação com 4 kills"** na tela única, quando o TAB mostra que os 5 adversários
  morreram e só 4 por kill nossa, agora diz "o TAB mostra 1 morte deles sem kill nossa (fogo
  amigo, suicídio ou kill não lida?)". Não muda nenhum número.
- **Prova cega.** O CAG 4/12 STATS 2 saiu da prova cega e virou treino (você deixou a decisão
  comigo); a prova cega de dezembro fica com o 5F 3/12 e o DZ 7/12. Na prova cega mudou só 1
  round: SESH 6/16 Fortress round 8, plant que saía "?" e agora sai Hotancold, como no gabarito
  (a nota fica igual, porque o "?" já contava como certo). Com o CAG ainda na prova cega, mudaria
  também o Clubhouse round 5 dele (kills, errado → certo).
- **Nenhum round piorou.** Refiz com a 0.17.14 e com esta versão todos os lotes que você rodou
  (as lives com gabarito, dezembro na 0.17.12 e na 0.17.14) e mais 237 leituras de outras pastas,
  e comparei round a round, célula por célula, com a planilha de hoje: nenhuma célula saiu de certa
  para errada (W/L, placar, bans, kills, primeiro duelo e objetivo). Mudaram só os 2 rounds de
  kills acima, o round da prova cega acima e 12 objetivos de treino que saíam "?" e agora saem com
  o nome certo (5F 6/3 Bank r8 e r10; C9 6/16 Border r11; M80 6/21 Labs r2 e r10; Outlast 6/4
  Consulate r1; SSG 6/16 pt2 Border r9; WC 6/14 Kafe r2; C9 6/29 Bank r4; CAG 6/28 Lair r7, Lair r9
  e Border r1). Nas outras pastas, mudaram também alguns rounds de cópias antigas das mesmas lives,
  todos de "?" para o nome certo. Analisei também 27 vídeos reais (24 recortes curtos e 3 trechos
  longos, de 15 a 52 minutos) com as duas versões: o resultado não mudou em nenhum. A nota, separada (planilha de hoje):
  - **Prova cega (32 lives):** W/L 88 de 89 mapas; bans 46 de 47 mapas (563 de 564 escolhas);
    kills 31 de 36 rounds (dezembro); primeiro duelo 228 de 258 rounds; objetivo 1.046 de 1.051
    rounds. Igual à 0.17.14.
  - **Outras lives (88):** W/L 234 de 236 mapas; bans 128 de 140 mapas (1.662 de 1.680
    escolhas); kills 191 de 212 rounds (dezembro; 189 na 0.17.14); primeiro duelo 712 de 818
    rounds; objetivo 2.882 de 2.883 rounds.
  - Estes números não dá para comparar direto com os das notas da 0.17.14: a planilha de hoje tem
    mais gabaritos, o CAG 4/12 STATS 2 passou da prova cega para as outras lives (por isso, na
    prova cega, bans, kills e primeiro duelo contam menos mapas e rounds que lá) e o objetivo agora
    conta todos os rounds (nas notas da 0.17.14 contei só os que a 0.17.13 já conferia). Com a
    0.17.14 medida na planilha de hoje, a nota é a mesma, menos os kills das outras lives (189).

### Versão 0.17.14

- **A tabelinha da janela tem sempre as 6 colunas** (W/L, Placar, Bans, Kills, OP e Obj), em
  todas as lives, como você pediu (o 5F 12/3 mostrava só 3). ✔ = de acordo com o gabarito,
  ✘ = diferente, — = sem gabarito daquilo para o mapa.
- **Coluna Obj com as suas regras: só ✔, ✘ ou ● laranja, nunca —.**
  - ✔: o programa e o gabarito batem no round (ninguém plantou nem desativou nos dois, ou o
    mesmo jogador). **Plant ou desativação que o programa viu sem saber de quem foi, num round
    em que o gabarito tem alguém, agora conta como certo** (antes ficava "?").
  - ● laranja: o programa marca um plant ou uma desativação num round que o gabarito não tem.
    A bola agora é laranja (antes era amarelo escuro), na janela e na planilha (CONFERIR).
  - ✘: o gabarito tem alguém e o programa diz outro jogador, ninguém, ou não leu o round.
  - Round sem nada no gabarito, ou mapa que não está na planilha de kills, conta como
    "ninguém plantou nem desativou".
- **Rounds fora do vídeo (NOT IN THE VOD) não são conferidos** nos kills, no primeiro duelo
  nem no objetivo. No CAG 12/4 (2º vídeo) Kafe, os rounds 1 a 4 saíam como erro ("kill feed
  não lido").
- **3 rounds de kills que a 0.17.12 passou a errar estão consertados** (achei refazendo os
  lotes de dezembro). São regras gerais, que valem para qualquer live, não exceções desses
  vídeos:
  - **DZ 12/10 Kafe round 12:** a mensagem "GMZ.100T has left the game", apagando, foi lida
    "GMztooThaseteame" e virou kill do GMZ. Agora, se algum recorte da linha lê uma mensagem
    que não é kill com o nick de um jogador nosso, a linha não dá kill nem morte dele.
  - **JJ 12/9 Villa round 12:** a mesma mensagem com o aviso "UBISOFT CONNECT" do fim da
    partida por cima ("GMZ.1OOThRISOFTCONNECT") virava kill do GMZ. Esse aviso entrou na lista
    das mensagens que não são kill.
  - **M80 12/10 Villa round 3:** a leitura de 3,5 s depois pegou a linha seguinte entrando no
    lugar, com "Atom.100T" na ponta, e dava uma morte ao Atom (ele fez as 5 kills do round).
    As leituras de 2,5 s, 3,5 s e 4,5 s existem porque o placar tampa a ponta esquerda da
    linha, que é quem matou. Agora elas só valem para kill de um jogador nosso.
  - Para usar os consertos, analise de novo as lives de uma tela só.
- **Prova cega**, que você aprovou: 33 das lives com gabarito ficam separadas só para medir
  (1 de cada 4, sorteadas pelo id do vídeo dentro de cada mês; a lista está no `CLAUDE.md` do
  projeto). Nenhuma regra é ajustada olhando os rounds delas. A nota desta versão, separada:
  - **Prova cega (33 lives):** W/L 78 de 79 mapas; bans 48 de 49 mapas (587 de 588
    escolhas); kills 48 de 56 rounds (dezembro); primeiro duelo 247 de 278 rounds; objetivo
    245 de 275 rounds (os que a 0.17.13 já conferia).
  - **Outras lives (86):** W/L 208 de 210 mapas; bans 123 de 135 mapas (1.602 de 1.620
    escolhas); kills 172 de 192 rounds (dezembro); primeiro duelo 682 de 762 rounds; objetivo
    670 de 749 rounds.
  - Na 0.17.13 (contando também sem os rounds fora do vídeo) a nota era a mesma, menos os kills
    das outras lives (169 de 192) e o objetivo (240 de 275 e 662 de 749): a diferença são os 3
    consertos acima e os 13 "?" que agora contam como certos.
- **Nenhum round piorou.** Refiz com esta versão todas as lives com gabarito e os lotes de
  dezembro (0.17.11 e 0.17.12) e comparei com a 0.17.13 round a round, célula por célula: nos
  números da planilha só mudaram os 3 rounds acima, os três para o certo, e nenhuma
  conferência saiu de certa para errada (W/L, placar, bans, kills, primeiro duelo e
  objetivo). Os rounds de objetivo que antes ficavam sem conferência agora são conferidos:
  2.878 ✔, 31 ● laranja e 1 ✘ (SSG 8/30 Border round 1: o gabarito tem um plant e o programa
  não leu o objetivo no round).

### Versão 0.17.13

- **O programa agora lê os números do placar (TAB)** nas lives de uma tela só. Toda vez que
  o jogador abre o TAB, o programa lê as eliminações e as mortes de cada um dos 5 jogadores e
  dos 5 adversários. Uma leitura só vale se os 20 números saem com nota boa. Os kills e mortes
  de cada round saem da diferença entre o TAB do fim do round e o do fim do round anterior.
  - **Só os rounds em que a conta do kill feed não fecha mudam** (os "desconfiômetros": mais
    de 5 kills, round ganho por eliminação com menos de 5, perdido por eliminação com 5). E só
    quando a conta do TAB fecha e o TAB só completa ou só tira kills do feed.
  - **No resto vale o kill feed**, como você pediu: o TAB dá a kill a quem derrubou e o feed a
    quem finalizou, então os dois podem divergir. As mortes ficam sempre as do feed.
  - **Limite conhecido:** se a kill que faltou no feed foi uma finalização, o TAB a põe em
    quem derrubou. É o caso que você disse para abstrair. Quando você analisar de novo, eu
    comparo com o gabarito, round a round, o resultado com e sem o TAB. Se algum round piorar,
    eu restrinjo o conserto.
  - **Exemplo:** no CAG 12/4 Villa round 1 o feed leu 6 kills (o Spiritz com 2), e o TAB
    mostra 1 do Spiritz: o round fica com 5 kills, igual ao gabarito.
  - **Onde aparece:** a coluna **Conferir kills** traz "kills pelo TAB: Spiritz 1 (o feed
    leu 2)". O `resultado.txt` ganha, em cada mapa, a "Conferência pelo TAB", round a round:
    "igual ao kill feed", "TAB diferente: ..." ou o que ele consertou.
  - **Quando dá para conferir:** só quando o jogador abriu o TAB depois do round e depois do
    round anterior. No trecho da DZ 12/10 Fortress que você mandou, os 4 rounds foram
    conferidos e deram iguais ao feed.
  - **TAB fora do lugar de sempre** (HUD de outro tamanho ou a tela deslocada): o programa
    acha o TAB pelos rótulos YOUR TEAM / ENEMY TEAM e passa a ler os números no lugar novo.
    Leitura de lugar errado (a coluna ao lado, os nicks cortados) não entra na conta.
  - **Tempo:** a análise fica em torno de 1 s mais longa por minuto de vídeo, uns 3 minutos
    numa live de 3 horas.
- **Para usar o TAB, analise de novo** as lives de uma tela só (as de dezembro com gabarito
  primeiro). As pastas analisadas antes não têm as leituras do TAB e continuam como estavam.
- **CAG 12/4, 2º vídeo, Kafe:** os rounds 1 a 4 voltam a sair "NOT IN THE VOD" (a gravação
  começa no round 5, como você confirmou). A 0.17.12 errava por causa do TAB 0-0 do Clubhouse,
  35 minutos depois, que entrava como se fosse do começo do Kafe.
  - O round 5 agora é lido. Como a gravação começa no meio dele, a coluna Conferir kills avisa:
    "o começo do round não está no vídeo: kills e primeiro duelo só do que aparece".
  - Em todos os lotes que você rodou, só esse round recebe o aviso. No SSG 6/3 Chalet a
    gravação também começa no meio do mapa, mas o placar aparece antes do round, e ele fica
    sem aviso.
- **Nenhum round piorou.** Refiz com esta versão todos os lotes que você rodou (dezembro na
  0.17.10, 0.17.11 e 0.17.12, junho na 0.17.10 e 0.17.11) e comparei round a round, célula
  por célula: nas leituras antigas (sem TAB), a única mudança é o Kafe acima.

### Versão 0.17.12

- **Para ver as correções do kill feed, analise de novo** as lives de uma tela só de dezembro:
  elas entram na hora da análise do vídeo. Pasta analisada em versão antiga continua valendo,
  com o resultado de antes: na planilha geral, a conferência do Objetivo dela já sai pela
  regra nova; o "Conferir kills" só aparece nas lives analisadas a partir desta versão.
- **Nenhum round piorou.** Refiz as 10 lives de dezembro que você rodou na 0.17.11 com esta
  versão e comparei round a round, célula por célula, com o gabarito (228 rounds com kills):
  os rounds com kills e mortes iguais ao gabarito foram de **190 para 200**, e o primeiro
  duelo de **216 para 224**. Nenhuma célula saiu de certa para errada; W/L, placar, bans e
  Objetivo saem idênticos. Nas 29 lives de junho, também nada piorou. Esta passa a
  ser regra de toda versão: nunca errar o que a anterior acertava.
- **O placar (TAB) tampando o kill feed** (CAG 12/4 Villa round 12, o trecho que você mandou):
  a última kill do round aparecia inteira antes de o placar abrir e depois de fechar, mas o
  programa lia a linha só em dois instantes, e nos dois o placar estava na frente (ele ficou
  aberto uns 3 s). Agora, quando as duas primeiras leituras não dão texto, a linha é lida de
  novo 2,5 s, 3,5 s e 4,5 s depois de aparecer. No seu trecho o Atom passou de 1 para 2
  kills, como no gabarito.
- **Round com 6 kills** (CAG 12/4 Villa round 1, o outro trecho): a mesma kill do Spiritz era
  contada duas vezes, porque a linha subiu no feed e o nick do inimigo foi lido de outro jeito
  ("REC.SCARZ" e "EDREC.SCARZ"). Agora cada inimigo morre uma vez por round: o mesmo jogador
  nosso matando o mesmo nick duas vezes em 30 s é uma kill só. Nicks parecidos de inimigos
  diferentes continuam contando separado ("Kyno.DZ" e "J9O.DZ"): só a sigla do time lida de
  outro jeito conta como o mesmo nick.
- **Primeiro duelo inventado pelo marcador do jogador** (CAG 12/4 Villa round 6): o nick de
  um jogador nosso que aparece sozinho na tela, sem ninguém antes, era lido como morte dele,
  e dois nicks nossos lado a lado como uma kill. Agora isso não conta quando o mesmo jogador
  mata ou morre de verdade mais tarde no round.
- **A última kill do round** entra no feed até meio segundo depois do "WON ROUND" (DZ 12/10
  Fortress round 4): nas lives de uma tela só o round agora vai até 4 s depois do banner, e
  no último round do mapa o feed continua sendo acompanhado por mais 5 s.
- **"Desconfiômetros" dos kills**, como você sugeriu: o programa avisa quando a conta dos kills
  de um round não fecha. São três avisos: mais de 5 kills do time no round; round ganho por
  eliminação com menos de 5 kills; round perdido por eliminação com 5 kills. Eles aparecem na
  coluna nova **Conferir kills** (a última da planilha, em vermelho), na linha do round no
  `resultado.txt` e numa lista no fim dele, com a hora do vídeo. Em dezembro, dos 26 rounds
  ainda errados o aviso pega 14, e não marca nenhum dos rounds certos. Por enquanto ele só
  avisa onde olhar: não muda nenhum número.
- **Coluna Obj (Objetivo) sempre aparece**, como você pediu:
  - ✔ quando ninguém plantou nem desativou no programa e no gabarito, e quando o jogador é o
    mesmo nos dois;
  - **● bola amarela** quando o programa tem um plant ou uma desativação e o gabarito não tem
    nenhum no round (na planilha: "CONFERIR: Kason Objetivo", em amarelo);
  - ✘ quando o jogador é outro, ou quando o gabarito tem um plant que o programa não viu;
  - "?" quando o programa viu o plant e não sabe de quem foi (as lives de uma tela só), e —
    só quando o Objetivo não foi lido no mapa.
  Antes a coluna só era conferida nos mapas com alguma caixinha de Objetivo marcada no
  gabarito, e sumia nos outros.
- **Ainda errado, para você saber** (precisam do vídeo ou do próximo passo, a leitura dos
  números do placar): JJ 12/11 Labs (a live em grade, 4 de 12 rounds de kills), e 16 rounds
  das lives de uma tela só, a maior parte o último round do mapa ou uma kill que o feed não
  mostrou inteira.

### Versão 0.17.11

- **Para ver tudo isto, analise de novo** as lives de uma tela só de dezembro, o JJ 12/11 (a
  live em grade) e o SSG 6/16 parte 1: as regras novas entram na hora da análise do vídeo.
  Pasta analisada em versão antiga continua abrindo, com o resultado de antes.
- **Botões de copiar na frente de cada mapa**, como no seu desenho. Cada um copia colunas da
  `planilha.xlsx` só daquele mapa, uma linha por round: clique na célula do round 1 na sua
  planilha e cole (Ctrl+V).
  - **Copiar OPK/OPD**: OPK OR OPD e Nome do primeiro duelo (2 colunas, nessa ordem, a mesma
    da sua planilha de gabaritos; vazias onde o kill feed não foi lido). Na planilha do programa
    as duas trocaram de lugar para ficar nessa ordem também (antes era Nome e depois OPK OR
    OPD);
  - **Copiar W/L**: a letra de cada round (é o antigo "Copiar"; round antes do começo do vídeo
    vai como "L NOT IN THE VOD");
  - **Copiar data**: a data da live em cada round (AAAA-MM-DD);
  - **Copiar Killfeed / objetivos**: as 15 colunas de Kills, Died e Objetivo de Atom, GMZ,
    Hotancold, Spiritz e Kason, com os mesmos valores da planilha. São as que você chamou de V
    a AJ: com as duas colunas novas desta versão (Side e Gabarito placar, logo abaixo) elas
    passaram a ser **X a AL**.

  Saíram o "Copiar tudo (21 colunas)", o "Copiar kills (colunas I a AF)" e o "Copiar Nome
  (coluna D)". Embaixo dos mapas ficam Abrir planilha, Abrir relatório e Abrir pasta. Os dois
  botões dos kills só aparecem com "Ler kills e mortes"; botão apagado = nada para copiar
  naquele mapa (o mouse em cima diz o porquê). Com a janela estreita, os botões descem para a
  linha de baixo do mapa em vez de ficarem cortados; e, se nem assim a tabelinha de ✔/✘ couber
  (a janela na largura mínima com todas as colunas de conferência), os espaços entre as colunas
  encolhem para ela caber (com a letra do tamanho normal cabe; se ainda assim alguma coluna
  ficar para fora, é só alargar a janela). O "Copiar planilha geral" continua lá (agora são 23
  colunas, com a Side e o Gabarito placar).
- **"Labs" nas planilhas**, como na sua (antes saía "Nighthaven Labs"): na planilha de cada
  vídeo e na planilha geral, até nos vídeos analisados antes. A conferência com o gabarito
  aceita os dois nomes. A janela, o relatório e o `rounds.csv` continuam com o nome do jogo.
- **Coluna "Side" nas planilhas, entre Round e Mapa**: "Ataque" ou "Defesa", o seu lado em
  cada round, como na sua planilha. Vem dos rótulos ATK/DEF do placar (TAB), que o programa
  lê desde a 0.17.10; o lado troca depois do round 6 e vale também para o round que não está
  no vídeo. No mapa em que o placar não deu o lado (nenhum placar com os rótulos, ou um só,
  que é voto fraco: de 2 mapas assim, num deles o lado saiu trocado), a Side vem da fase de
  bans: no tempo em que você defende, os seus bans são atacantes, e é esse mesmo lado que já
  põe os bans nas colunas certas da planilha. Conferi com a coluna Side da sua planilha nas
  suas rodadas de junho e de dezembro: os 101 mapas analisados saem com a Side preenchida (98
  pelo placar e 3 pelos bans: DZ 12/10 Kafe, DZ 12/7 Bank e Packer 6/5 Lair) e, nos rounds em
  que a sua planilha tem o lado, 1.071 de 1.071 iguais. O Border do JJ 12/11 entra duas vezes
  nessa conta, porque está nos dois vídeos (o da grade e o de uma tela só): são 100 partidas
  e 1.059 linhas diferentes da sua planilha, todas iguais. Fica vazia na prorrogação e no mapa
  sem o lado do placar e sem pelo menos 4 bans lidos (e, num mapa recriado em que o placar só
  deu o lado num dos dois jogos, nos rounds do outro jogo; não aconteceu em nenhuma das suas
  lives). A coluna entra nas análises feitas com
  esta versão (a planilha de um vídeo analisado antes continua sem ela, e na planilha geral
  as linhas dele ficam com a Side vazia).
- **"Gabarito placar": o placar final conferido com a sua planilha.** Do lado do "Gabarito"
  (o ACERTOU/ERROU de cada round, que é o Resultado contra o "W OR L" da "Dados das Taticas"),
  a planilha ganhou a coluna **Gabarito placar**, na linha do último round do mapa, a mesma do
  **Placar final**. Ela compara o placar final do programa com a coluna **RESULT** da tabela de
  mapas da "(Scrim) Homepage", na linha do mesmo dia, mapa e adversário (a mesma procura dos
  bans: o programa acha a linha do mapa e tira dela os bans e o placar; o que ela não tem fica
  "sem conferência", nunca vem da linha de outro time ou de outro dia). Sai "ACERTOU" ou
  "ERROU: gabarito 7x5", e o placar errado fica em vermelho. O placar é
  sempre o seu time primeiro ("5x7" = perdeu de 7 a 5), como no RESULT. Round que o programa
  deixou com "?" ou não achou faz o placar sair ERROU; mapa sem placar na planilha fica "sem
  conferência". Na janela entra a coluna **Placar** (✔/✘) entre o W/L e os Bans, e o
  `gabarito.txt` ganha a linha "placar final: ACERTOU, 7x5" ou "ERROU, programa 8x4, gabarito
  7x5". A planilha geral confere o placar de todos os vídeos, até os analisados antes. A
  coluna é achada pelo título (RESULT), não pela letra: mudar colunas de lugar não quebra.
  RESULT preenchido que o programa não entende ("8x7 OT", ou o "7-5" que a planilha transforma
  em data) sai "sem conferência" dizendo o que a célula tem, mesmo que nenhum placar da coluna
  tenha sido entendido; "0x0", "0", "-", "?" e "x" contam como em branco. O
  mesmo mapa duas vezes no dia contra o mesmo time (duas linhas com bans diferentes) fica sem
  a conferência do placar quando só uma das linhas tem o RESULT: não dá para saber de qual
  jogo é. Com mais de uma planilha de gabarito, o placar de um time não vai para a linha de
  outro de nome parecido ("LOS" e "LOS Academy") quando uma das planilhas tem a linha dos
  dois; se uma só tem o "LOS" e a outra só o "LOS Academy", o programa os toma pelo mesmo
  time escrito de dois jeitos.
  Nas suas rodadas: dezembro 24 de 24 mapas; junho 77 de 77 com a exceção do Shopify 6/4, logo
  abaixo (pelo que o vídeo mostra seriam 76: no Bank o vídeo dá 8x4 e a sua planilha 7x5).
- **Shopify 6/4, Bank, round 12: derrota, só nessa live** (a exceção que você pediu). O vídeo
  mostra "WON ROUND 12" e o programa lê isso certo (8x4), mas o resultado que vale é o da sua
  planilha: derrota, 7x5. Agora, só nesse link e só nesse round, o programa troca a letra para
  L depois de a análise terminar: o Bank sai 7x5, o W/L e o Placar da conferência saem
  ACERTOU, e o `resultado.txt`, o relatório e o `rounds.csv` avisam "resultado fixado pelo
  analista para esta live: L (o vídeo mostra W)". Na janela, a mesma frase aparece no
  andamento do vídeo. Kills, mortes, primeiro duelo e Objetivo do round continuam os do vídeo,
  e nenhum outro vídeo muda. A **planilha geral** já sai certa com a pasta que você analisou
  antes (ela é refeita quando você clica em "Abrir planilha geral" e ao fim de cada análise):
  L no round 12, 7x5 e, com os gabaritos, ACERTOU. A pasta é reconhecida pelo nome (ele
  termina no código do vídeo): se você a renomear, ela volta a sair W e 8x4. A `planilha.xlsx`
  e o relatório da pasta antiga só mudam analisando esse vídeo de novo.
- **Ordem das colunas da planilha agora**: A Adversário, B Round, C Side, D Mapa, E Resultado,
  F Data, G Placar final, H Observação, I Gabarito, J Gabarito placar, K a V os 12 bans, W
  Gabarito bans, X a AL Kills/Died/Objetivo dos 5 jogadores, AM Gabarito kills, AN OPK OR OPD,
  AO Nome, AP Gabarito OP, AQ Gabarito objetivo. Planilha de vídeo feita em versão antiga
  continua sendo lida (as colunas são achadas pelo título).
- **Você mudou colunas de lugar na planilha online: nada quebrou.** O programa acha cada
  coluna dos gabaritos pelo título, não pela letra. Li a planilha de antes e a de agora e
  comparei gabarito por gabarito: nenhum mapa perdeu conferência e, entre os que já estavam,
  o único que mudou foi o M80 12/10 Villa, que você completou. Dezembro com a planilha de
  agora: W/L 24 de 24 mapas,
  bans 24 de 24, kills 121 de 148 rounds e primeiro duelo 137 de 149 (iguais na sua rodada da
  0.17.10 e nesta versão); Objetivo 68 de 73 na rodada da 0.17.10 e 71 de 75 refazendo a conta
  com as regras desta versão.
- **Junho, na rodada que você fez com a 0.17.10** (27 lives, 77 mapas; só conferi com a sua
  planilha depois da análise):
  - W/L: 76 de 77 na sua rodada. O que faltava é o Shopify 6/4, Bank, round 12: o vídeo mostra
    "WON ROUND 12" e "BOMB DISARMED" em 2 telas (3:04:09) e o resultado que vale é derrota. Com
    a exceção desta versão (acima), 77 de 77.
  - Bans: 71 de 77, os mesmos 6 de antes: GLAZ no lugar de MONTAGNE (5F 6/3 Lair, CAG 6/14
    Border, CAG 6/28 Lair), GLAZ no lugar de CAPITÃO (Outlast 6/4 Kafe), CASTLE no lugar de MUTE
    (SSG 6/16 parte 2, Border), ícones de uns 8 px que se parecem no HUD de junho; e o SSG 6/3
    Chalet, em que a gravação começa no round 7 e os bans do 1º tempo não estão no vídeo.
  - Primeiro duelo: 697 de 828 (84%). Nas 20 lives que eu já usava para medir, 548 de 618
    (88,7%), como antes. O que puxa para baixo são lives que entraram agora, principalmente
    Shopify 6/4 (11 de 36) e Outlast 6/4 (21 de 36): nelas o próprio programa avisou que o
    Hotancold e o Kason (Shopify) e o Kason (Outlast) quase não foram lidos no kill feed. Nos
    recortes do feed os nicks estão normais (Hotancold.100T, Kason.100T): é a leitura do
    programa nessas telas. Fica para a próxima versão, com os recortes que a análise gravou
    (não precisa do vídeo).
  - Refazendo a conta de junho na 0.17.11 (com as leituras que você mandou, 921 rounds): nenhum
    W/L, kill, morte ou primeiro duelo muda. Mudam 5 rounds: a desativação do SSG 6/16 Labs
    round 6 ganha o nome do Spiritz; no Shopify 6/4 Bank o round 2 deixa de pegar o ícone de um
    round refeito às pressas (fica sem ícone); e o ícone dos rounds 1 e 2 do SSG 6/16 Consulate
    e do round 1 do Shopify Bank passa a voto fraco (só placares de até 3 células o leram).
- **DZ 12/10, Fortress: rounds 1 a 3 sem banner.** No trecho que você mandou (59:47 a 1:10:54),
  atacando, a tela mostra "DEFUSER PICKED UP", depois "YOUR TEAM DROPPED THE DEFUSER" e, 1,5 s
  depois, o "WON ROUND 1". Cada tela tem um número de tentativas de OCR por round, e os dois
  avisos gastavam todas: o banner ficava sem leitura. Sem banner, os rounds 1 a 3 saíram só pelo
  placar e sem kills. Agora, enquanto o round não tem banner lido, texto que volta à tela depois
  de 1 segundo ou mais sem texto (com pelo menos um quadro sem texto no meio) ganha tentativas
  novas, no máximo 3 vezes por tela no round. E, para uma imagem que já foi lida não gastar
  tentativa de novo, a varredura passou a lembrar tudo o que leu em cada tela no último minuto
  (antes, só a última imagem): a revisão desta versão achou que, sem isso, a regra nova podia
  perder um banner que a 0.17.10 lia (tela parada, avisos se alternando e o banner logo em
  seguida). No trecho que você mandou, os banners dos rounds 1 a 3 passam a ser lidos (o do
  round 4 já era) e os rounds 1 a 4 ganham kills. Os rounds 1 e 3 batem com o seu
  gabarito, jogador por jogador e no primeiro duelo. Ficam 3 erros, todos de leitura do kill
  feed e não do banner (vou atrás deles na próxima versão):
  - round 2: o nome "Hotancold.100T" que aparece no mapa (o marcador do colega) foi lido como
    uma linha do feed, e o primeiro duelo saiu Hotancold no lugar do Atom;
  - round 2: a linha "GMZ → Fultz" ficou embaixo de outra no mesmo recorte e não foi lida
    (GMZ com 2 kills em vez de 3);
  - round 4: a última kill (Kason → njr) aparece meio segundo depois do banner e ficou de fora.

  O custo: nesse trecho de 15 minutos, 127 leituras de OCR de banner em vez de 112; nos
  trechos da SSG 9/20 e da SR 9/3 (os do aviso comprido), nenhuma a mais. Nesses dois e nos
  trechos da SSG 8/30 e do 5F 10/28, os banners lidos são os mesmos de antes.

  Também medi em trechos simulados (a varredura de verdade, com telas inventadas e um OCR de
  mentira). Em 15.000 trechos, a 0.17.11 lê 2.234 rounds que a 0.17.10 não lia e deixa de ler
  2 que ela lia; em outros 6.000, com aviso na tela quase o tempo todo, lê 2.467 a mais e
  deixa de ler 98. Os que ela deixa de ler têm todos a mesma causa, que não é desta versão:
  depois de um banner lido, se continuar aparecendo texto do tamanho do banner naquela tela,
  sem nenhuma pausa de mais de 8 segundos, até o banner seguinte, o seguinte fica sem leitura.
  Como agora mais banners são lidos, isso acontece mais vezes. Nos 5 trechos de vídeo de
  verdade que tenho aqui não acontece; fica anotado para a próxima versão.
- **TAB aberto na fase de bans, na escolha de operador ou na preparação** (M80 10/12,
  Fortress, 3-3). Nessas telas a barra de cima também diz "YOUR TEAM a | b ENEMY TEAM", e com
  dois "YOUR TEAM" na tela o placar ficava sem leitura. Agora o programa acha o par de rótulos
  com a cara do placar (um logo em cima do outro, na mesma coluna e da mesma largura) e lê o
  placar, o nome do mapa e o ícone de cada round. A linha do tempo de W e L dessas telas fica
  de fora (no fundo claro ela sai com células a mais), e o 0-0 continua sem leitura. Vale para
  a live de uma tela só e para cada tela da grade.
- **Placar 1-0, 0-1, 0-2... em tela cheia** (M80 10/12, Fortress, 0-1). Num placar com todos os
  rounds do mesmo resultado, o W/L não confere as colunas, e o programa achava as colunas com o
  espaçamento 1,5 vez maior: o ícone saía "?" e o lado ficava sem ler. Agora o espaçamento é
  conferido pelas marcas claras das 14 colunas, e a coluna do round 1 pelo lugar (fica a umas
  5,4 colunas da borda esquerda do nome do mapa). No print do 0-1 ele lê o round 1 como L,
  losango e DEF em todos os tamanhos de tela. Num estudo com 633 leituras desses placares, as
  células erradas caíram de 28 para 1 e o lado errado de 21 para 1. O ícone desses placares
  continua com voto fraco (aparece, não decide); o lado lido neles conta no voto, e com 2
  placares iguais o lado decide.
- **Plant inventado pelo ícone do placar (JJ 12/11, Labs, round 11).** Na rodada que você fez
  na 0.17.10, o Objetivo do Labs saiu 11 de 12: no round 11 o programa disse que alguém do time
  plantou, e ninguém plantou. O motivo: um placar 6-5 foi lido com a linha do tempo deslocada
  uma coluna, e a célula do round 11 mostrou o losango do round 10 (o plant do GMZ). Agora
  **placar torto não vota**: se alguma célula lida tem o W/L diferente do round que o programa
  decidiu, aquele placar não vota em ícone nem em lado de nenhum round (ou a grade saiu
  deslocada, ou é o placar do jogo de antes do remake). A exceção é o placar de um jogo
  recriado num remake que o programa não viu (sem lobby no vídeo), como no Shopify 6/4 Bank
  de junho: depois do W e do WL, o placar passou a mostrar LLW nos rounds 1 a 3 (refeitos às
  pressas, o mesmo 1-2 de WLL) e, do round 4 em diante, os rounds jogados. Quando os rounds
  refeitos dão o mesmo placar e pelo menos 3 células depois deles batem com os rounds (com W
  e L), votam só essas células. Para um placar torto não passar por jogo recriado, a exceção
  ainda pede três coisas: placares de pelo menos 2 momentos diferentes do jogo mostrando o
  mesmo começo refeito; todos os rounds de depois decididos (sem "?"); e que as células não
  batam também deslocadas de 1 a 3 colunas (num fim de mapa que alterna W e L, a grade
  deslocada duas colunas bate por acaso). Sem essa exceção, o Bank inteiro perdia o ícone e o
  lado, e os rounds 7 e 11, perdidos na eliminação, ficavam sem as 5 mortes. O que ela não
  cobre (raro, fica para a próxima versão): se os rounds refeitos saírem na mesma ordem dos
  jogados, ou com o fim igual (WLL refeito como LWL), o placar de depois do remake não mostra
  que aquelas células são de rounds refeitos, e elas votam com o ícone deles. Num mapa
  recriado sem o lobby no vídeo, vale conferir o Objetivo dos rounds de antes do remake.
- **Placar pequeno não decide sozinho.** Medi nas 15 análises de dezembro que têm o ícone: nos
  placares de 1 a 3 células (os de depois dos rounds 1, 2 e 3), 33 de 90 células tinham outro
  ícone que o dos placares maiores (32 vezes o losango no lugar da mira); nos de 4 a 12
  células, nenhuma de 1.292. Agora, quando um round tem placar de 4 células ou mais votando,
  só esses votam no ícone dele; e o ícone lido só em placares de até 3 células aparece com a
  marca "[ícone com voto fraco: não decide]". Entre os que votam, os de grade conferida (com
  round ganho e perdido nas células) continuam valendo mais que os de células todas iguais.
- **O que muda nos 10 vídeos da sua rodada** (288 rounds, refazendo a conta com as leituras
  que você mandou): 4 rounds. JJ 12/11 Labs round 11: o plant inventado some (fica sem
  Objetivo, como no gabarito). DZ 12/7 Bank rounds 1 e 2: o ícone era losango com voto fraco e
  passa a mira com voto firme (o placar 6-1 leu a mira; os 1-0, 2-0 e 3-0, o losango). DZ 12/7
  Lair round 2: ganha a mira (antes dava empate: os dois placares 2-0 e o placar do jogo
  recriado para o último round liam losango, e os 3 placares maiores, a mira). Nesses 3 rounds
  do DZ 12/7 o Objetivo passa de "não lido" para "ninguém". Kills, mortes e primeiro duelo
  ficam iguais nos 288. Essa conta usa as leituras gravadas: as três mudanças de cima, que são
  da leitura do vídeo, só aparecem analisando de novo.
- **Quem desativou, com dois vivos (SSG 6/16, Labs, round 6: Spiritz).** Você mostrou nos
  prints: quem já morreu assiste a um colega vivo, e a tela dele mostra o aparelho de desativar
  desse colega. O programa já dava o nome quando só um jogador estava vivo (M80 6/15 Labs round
  5, Spiritz). Agora, com mais de um vivo, ele dá o nome quando as telas dos mortos mostram o
  aparelho forte nos últimos 9 segundos do round e uma única tela de jogador vivo mostra o
  aparelho nesses mesmos segundos (6 quadros ou mais). Se dois vivos têm o aparelho na tela, se
  falta saber de quem é alguma tela ou se o aparelho só apareceu antes disso (tentativa
  largada), continua sem nome. Refazendo a conta nas 337 leituras guardadas (10.554 rounds), a
  única mudança é essa desativação ganhar o nome do Spiritz.
  - Correção do que eu escrevi na 0.17.10: a desativação do M80 6/15 Labs round 5 já saía com
    o nome do Spiritz (ele era o único vivo), não "sem nome".
- **Sua planilha nova: W/L certo nos 24 mapas das 10 lives de dezembro**, inclusive nos 14 que
  ainda não tinham gabarito. As 10 lives viraram teste (`tests/lives_reais`, o W/L de cada
  mapa): nenhuma versão sai se uma delas mudar de resultado. Entra também o remake do DZ 12/7
  Bank, que você confirmou (os rounds 2 a 6 do jogo recriado contados como 8 a 12).
- **Os 8 rounds de Objetivo que você conferiu viraram teste** (`tests/objetivo_reais`): SSG
  6/16 Consulate round 4 (Spiritz plantou) e round 5 (Hotancold plantou), Fortress rounds 2 e 3
  (Hotancold plantou), Labs round 6 (Spiritz desativou) e round 8 (GMZ plantou); M80 6/15
  Consulate round 8 (Kason plantou) e Labs round 5 (Spiritz desativou). A leitura do JJ 12/11
  desta rodada (a primeira com o ícone do placar gravado) também virou teste, com os 5 plants e
  os outros 31 rounds sem Objetivo: nenhuma versão sai se um deles mudar.

### Versão 0.17.10

- **Para ver tudo isto, analise de novo** as lives de uma tela só de dezembro e o JJ 12/11 (a
  live em grade): os bans, as linhas vizinhas do kill feed e o ícone do placar só são lidos na
  hora da análise do vídeo. Pasta analisada em versão antiga continua abrindo, com o resultado
  de antes.
- **Ícone do placar (TAB): como cada round acabou.** Na linha do tempo do placar, cada round
  jogado tem um ícone: **mira** = acabou na eliminação, sem plant; **losango** = o desativador
  foi plantado no round (mesmo que o round acabe na eliminação depois); **ampulheta** = o tempo
  acabou. O programa agora lê esse ícone e os rótulos "ATK"/"DEF" (o nosso lado) em todo placar
  que ele já lia, e mostra no `resultado.txt`, round a round, com quantos placares leram aquilo:

      round 3: L  ATK  tempo (ninguém plantou)  (12 de 12 placares)
      round 5: W  ATK  objetivo: plantamos e ganhamos o round  (8 de 8 placares)

  O `rounds.csv` ganhou as colunas `causa` e `lado` no fim, e o `relatorio.html` a coluna Causa.
  Nenhum W/L, mapa ou ban muda por causa dele. Com "Ler kills e mortes", ele entra em duas contas:
  - **Mortes.** Round perdido com a mira = os 5 morreram, mesmo quem o kill feed não mostrou.
    Round perdido com a ampulheta = alguém estava vivo: o programa não completa as mortes.
    Round ganho com a mira não diz nada sobre as kills (o adversário pode ter matado um dos
    dele). Nos rounds perdidos com o ícone conhecido (JJ 12/11 Labs e Lair, Liquid 11/3 Lair,
    DZ 12/10 Kafe): os 13 com a mira tinham os 5 mortos, e os 5 com a ampulheta tinham 3 ou 4
    (pelo gabarito de kills; no Lair do JJ 12/11, que não tem gabarito de kills, pelas mortes
    que o programa leu no kill feed).
  - **Objetivo.** Mira ou ampulheta = ninguém plantou nem desativou. Losango no ataque = o
    plant foi nosso; losango na defesa com o round ganho = desativação nossa; losango na defesa
    com o round perdido = plant deles. O ícone diz o que aconteceu; o nome de quem plantou
    continua vindo da barra de cima das telas (sem ela, sai "?" nas 5 colunas).
  - **O que está escrito no banner vale mais que o ícone.** Quando o programa lê no banner do
    round "DEFUSER DISABLED", "FAILED TO PROTECT THE DEFUSER" ou "BOMB DISARMED", ele fica com
    isso nessas duas contas e não usa o ícone daquele round (a célula do ícone é pequena e pode
    sair trocada). O round perdido com "YOUR TEAM HAS BEEN ELIMINATED" lido no banner continua
    sendo os 5 mortos, com qualquer ícone. E com "FAILED TO DISARM A BOMB" ou "FAILED TO
    DISABLE THE DEFUSER" lido, a mira não completa as mortes (alguém estava vivo).
  - **O ícone só decide com voto firme.** Num placar em que todos os rounds têm o mesmo
    resultado (1-0, 3-0, 0-2...) o programa não consegue conferir se achou as colunas no lugar
    certo, e o ícone saiu trocado em 2,7% das leituras (10% no placar de depois do round 1),
    contra menos de 0,1% nos outros placares. Por isso o ícone só entra nas mortes e no
    Objetivo quando pelo menos um placar com round ganho e round perdido leu a mesma coisa; e
    o lado, quando 2 placares ou mais leram. Fora disso o ícone e o lado aparecem no
    `resultado.txt` com a marca "[ícone com voto fraco: não decide]" (ou "lado"), e as duas
    contas ficam como eram sem ele. Custo: um mapa que termina 7-0 ou 0-7 não tem nenhuma
    decisão pelo ícone. Nas 3 análises de mapa inteiro que eu tenho, nada muda.
  - O resumo do round diz de onde vieram as mortes que o kill feed não mostrou ("mortes só
    pelo banner" ou "mortes só pelo ícone do placar"), e essas mortes não contam mais para o
    aviso de jogador quase sem kill nem morte lida (nick com outra tag). Até a 0.17.9, 3
    rounds perdidos com o time eliminado lido no banner já faziam o aviso sumir.
  - **Limite:** a célula de um round só aparece nos placares abertos depois dele. Round sem
    placar lido depois (muitas vezes o último do mapa) fica como antes. O lado troca depois do
    round 6, como no placar; a prorrogação fica sem lado.
  - Medido em 53 rounds de 9 vídeos: o voto dos placares deu o ícone certo nos 53 (em 47
    deles com voto firme, que é o que decide; nos outros 6 o ícone só aparece), no tamanho
    da grade em 1080p, reduzido para 720p e ampliado para o de uma tela só. Nas duas fotos do
    placar que você mandou (Labs 6-5 e Lair 9-3) leu os ícones e o lado como você descreveu.
    Ainda não foi testado num vídeo de verdade de uma tela só com o TAB aberto.
- **Objetivo (quem plantou ou desativou) nas lives em grade.** Na 0.17.9 o programa não achava
  nenhum plant nosso no JJ 12/11. O motivo: o relógio também fica vermelho no último segundo da
  fase de bans e da escolha de operador, e o programa pegava esse primeiro vermelho no lugar do
  plant de verdade. Agora o plant do round é o primeiro plant nosso depois da escolha de
  operador e da preparação. No JJ 12/11 (os 3 mapas, 36 rounds que você conferiu): os 5 plants
  nossos saem com o nome certo (Border round 3 Hotancold, Labs round 10 GMZ e round 12 Atom,
  Lair round 8 GMZ e round 9 Hotancold) e os outros 31 rounds sem Objetivo nenhum. Regras novas
  para o nome:
  - **Quem já morreu não plantou.** Jogador com a morte no kill feed 3 s ou mais antes do plant
    fica de fora (Labs round 12: o Hotancold tinha morrido 39 s antes; o plant foi do Atom).
  - **O lugar do ícone do dono de cada tela é aprendido** nos outros plants nossos da mesma
    live; quadradinho mais longe que isso está no ícone de outro jogador.
  - **Por eliminação:** 4 telas com o quadradinho no ícone de outro jogador e a quinta sem
    nenhum = plant do dono da quinta (Border round 3, Hotancold). E, com só um jogador nosso
    vivo, o plant é dele.
  - Quando as regras não fecham, o round sai com o Objetivo sem dono ("?" nas 5 colunas),
    nunca com um nome no chute. Isso inclui o caso de as telas de dois jogadores vivos
    apontarem para quem plantou: uma delas é a do vizinho, e não dá para saber qual.
  - **Desativação com o motivo do banner não lido:** round ganho depois do plant deles, com o
    aparelho de desativar visto em alguma tela, conta como desativação nossa (SSG 6/16 Labs
    round 6).
  - Ainda sem conferência do Objetivo (não há gabarito): o SSG 6/16 (5 plants com nome e 1
    desativação sem nome) e o M80 6/15 (Consulate round 8, plant do Kason; Labs round 5,
    desativação sem nome). Se algum estiver errado, avise.
- **Gabarito do Objetivo.** A planilha de kills já tem a caixinha de Objetivo de cada jogador;
  agora o programa confere, à parte dos kills e do primeiro duelo: coluna nova **Gabarito
  objetivo** no fim da planilha do vídeo e da planilha geral, linha "Mapa N, objetivo: ACERTOU,
  12 de 12 round(s)" no `gabarito.txt` e no `resultado.txt`, e coluna **Obj** (✔/✘) na
  tabelinha da janela.
  - Só são conferidos os mapas em que você marcou algum Objetivo (nos outros a caixinha
    desmarcada é só "não preenchido": sai "sem conferência"). Num mapa conferido, round com
    kills marcados e sem Objetivo = ninguém plantou nem desativou.
  - Quando o programa viu o plant e não sabe de quem foi ("?"), não é acerto nem erro: sai
    "?: Hotancold", com o nome do gabarito.
  - Round em que o programa não leu o Objetivo (numa tela só, o último round do mapa costuma
    ficar sem o ícone) só conta como erro se o gabarito tem um nome nele.
- **Lives de uma tela só: bans.** Nessas lives o jogo ocupa a tela inteira e a lista de bans
  fica num pedaço menor da tela do que na grade; o programa procurava no lugar errado e não
  lia nenhum ícone de ban. Só saíam os bans mostrados na tela de revelação, e os outros ficavam
  "?" (58 dos 252 bans, em 13 dos 21 mapas, em 8 dos 9 vídeos de dezembro). Agora, quando não
  acha no lugar de sempre, procura também no lugar da tela cheia. Nas fotos guardadas desses 9
  vídeos: 20 de 21 mapas com os 12 bans certos (251 de 252 bans; antes, 8 mapas e 188 bans).
  As lives em grade não mudam.
- **Lives de uma tela só: kills e mortes.** Nas 3 lives de dezembro com gabarito de kills (DZ
  12/10, JJ 12/11 e M80 12/10, 66 rounds), os rounds com kills e mortes iguais ao gabarito
  foram de 49 para 57 (54 só com as regras novas, e mais 3 com as linhas vizinhas, que pedem
  analisar a live de novo). No M80 12/10: 65 de 66 mortes (eram 62) e 61 de 62 kills (62 com
  as linhas vizinhas). O que mudou:
  - **Linhas vizinhas.** No recorte de cada linha do kill feed aparece um pedaço da linha de
    cima e da de baixo; agora esses pedaços também são lidos. Eles recuperam a linha que entrou
    junto com outra ou ficou atrás do placar do fim do round (só em live analisada a partir
    desta versão).
  - **Time eliminado pela última morte.** Round perdido em que a última morte nossa aparece no
    feed junto com o banner = os 5 morreram (nos 24 rounds perdidos assim, com gabarito, os 5
    estavam mortos, e em 3 faltava uma morte no feed). Vale só na tela cheia, e o ícone do
    placar manda quando foi lido.
  - **Mensagens do jogo** ("has found the bomb", "Friendly fire is now active") lidas tortas
    pelo OCR não viram mais kill.
  - **Objetivo.** A barra de cima não é lida nessas lives: o Objetivo sai do ícone do placar ou
    do motivo lido no banner do round ("DEFUSER DISABLED", "FAILED TO PROTECT THE DEFUSER",
    "BOMB DISARMED"), vazio (ninguém) ou sem dono ("?"). Sem um nem outro, fica como antes
    (não lido).
- Nos mapas com kills conferidos que viraram teste (`tests/kills_reais`): kills e primeiro
  duelo iguais, mortes de 206 para 209 certas (as 3 a mais são do M80 12/10, de uma tela só: as
  mesmas da conta acima). Nos mapas em grade nada muda. Primeiro duelo de junho igual (468 de
  528).

### Versão 0.17.9

- **Primeiro duelo mais certo.** Nas lives de junho com gabarito do primeiro duelo, os acertos
  foram de 441 para 468 em 528 rounds (27 a mais, nenhum a menos). No M80 6/15, de 28 para 30
  em 36. Três regras novas:
  - **Nada nos primeiros 75 s depois do banner** (antes eram 30 s): é a escolha de operador e a
    preparação. No M80 6/15 Consulate round 9, uma "kill do Atom" lida 45 s depois do banner
    virava o primeiro duelo; o de verdade era a morte do GMZ, 2 minutos depois. Em junho, o
    primeiro duelo de verdade mais cedo veio 84 s depois do banner. Depois da tela de abertura
    do round continuam valendo 30 s.
  - **A mesma nota como vítima e como quem matou é quem matou.** Quando o nome sai com a mesma
    nota dos dois lados em 2 leituras ou mais da linha, é a mesma janela, no lugar de quem
    matou, e a kill virava morte. Exemplo: Arial 6/15 Lair round 2, que saía "Gomez OPD" no lugar de "Atom OPK".
  - **Duas linhas que entram juntas numa tela.** A de cima (a mais velha), mesmo lida só nessa
    tela, agora conta para saber qual veio primeiro. No M80 6/15 Fortress round 5, a morte do
    Kason entrou junto com a do Spiritz e o programa dava "Spiritz OPD"; agora dá "Kason OPD",
    como no gabarito. Quando essa linha é o primeiro duelo, a kill ou a morte dela também conta.
- Nos mapas de kills conferidos (`tests/kills_reais`): kills iguais, mortes de 205 para 206
  certas (DZ 12/10 Kafe), primeiro duelo de 72 para 74. Nenhum W/L ou ban muda.
- Nas 9 lives de uma tela só de dezembro, muda 1 round em 252: no CAG 12/4 Kafe round 9 some
  uma "morte do Atom" lida na preparação (53 s depois do banner, antes do "Friendly fire is
  now active").
- **Sem a caixinha "Apagar o vídeo baixado".** O vídeo baixado agora é sempre apagado no fim
  da análise, também se der erro. O que sobrar de uma análise interrompida (programa fechado no
  meio) é apagado quando o programa abrir de novo, depois de 6 horas.

### Versão 0.17.8

- **ADAK é o Weibo.** A live do Japão de 31/10 tem "ADAK" no título, e a planilha chama o time de
  Weibo. Agora os 4 mapas dela (Fortress, Lair, Clubhouse e Border) são conferidos com o gabarito
  do Weibo: W/L igual nos 4.
- **Arial 07/10 é de 12/07.** O título da live diz 07/10, mas a partida foi em 12/07 (a data da
  planilha). A data certa já está no programa, pelo link da live, como nas lives do Japão. Os 3
  mapas (Kafe, Chalet e Consulate) passam a ser conferidos: W/L igual nos 3. Na planilha geral, a
  live analisada antes também passa a sair com 12/07.
- **"BOMB DISARMED" é plant nosso.** O round ganho com "BOMB DISARMED" (plantamos e o desativador
  terminou) agora marca o plant nosso no Objetivo, mesmo quando não deu para achar a tela de quem
  plantou (aí sai "?"). Nas lives conferidas ele aparece uma vez só: Shopify 6/4 Bank round 12.
- Nenhum resultado de W/L, bans ou kills muda.

### Versão 0.17.7

- **Gabarito direto do Google Sheets.** Em "Gabaritos", o botão novo **Link do Google...** aceita o
  link de uma planilha do Google Sheets compartilhada por link ("Qualquer pessoa com o link",
  Leitor). Não precisa mais baixar uma cópia a cada vez.
  - A planilha é baixada inteira (todas as abas, só os valores) a cada vídeo que termina: o que você
    preencher durante a fila já vale para os vídeos seguintes.
  - Sem internet, a conferência usa a última cópia baixada, e o registro diz de quando ela é.
  - Se a planilha não estiver compartilhada por link, o aviso diz o que fazer, e a cópia antiga não
    é usada.
  - A planilha oficial pode continuar fechada: use uma cópia com IMPORTRANGE só das abas de gabarito
    (passo a passo no README) e compartilhe por link só a cópia.
  - Como sempre, a planilha só é lida depois da análise, para conferir.
  - As planilhas antigas podem continuar na lista: o mesmo mapa em duas planilhas é conferido com o
    da planilha do Google (entre dois arquivos, com o do escolhido por último). Antes, o mapa
    repetido ficava sem conferência ("mais de um gabarito"). O mesmo link com outra aba aberta
    não entra duas vezes.
  - A janela usa a cópia já baixada para mostrar a lista e a planilha geral: não fica esperando a
    internet nem o download que a fila esteja fazendo. Sem internet, a fila tenta baixar de novo só
    depois de 2 minutos (e não a cada leitura).
- **A planilha única de gabaritos.** O link da planilha com as abas "(Scrim) Homepage" e "Dados das
  Taticas" traz os três gabaritos de uma vez.
  - W/L, kills e primeiro duelo vêm da "Dados das Taticas" (o OP agora fica entre Kills e Died, e o
    1vX no fim: as colunas são achadas pelos títulos).
  - Os bans vêm da tabela de mapas da Homepage, das colunas ocultas com as siglas (as do lado têm o
    ícone e saem vazias). Antes, essa tabela saía com um ban sim, outro não, e as colunas "Ban 1
    Nosso"... da "Dados das Taticas" (todas #REF!) viravam milhares de "mapas" de bans; agora elas
    são ignoradas. Nos quatro grupos de bans vale o jeito (colunas seguidas ou uma sim, uma não) que
    acha mais siglas nas linhas de mapa: uma anotação numa coluna de ícone, um ban ainda em branco
    em todos os mapas ou uma cópia com IMPORTRANGE cortada antes do último ban não desalinham os
    outros.
  - No passo a passo do IMPORTRANGE (README), o intervalo agora vai até a coluna AZ: com A1:AF, o
    último ban da Homepage e o 1vX da "Dados das Taticas" ficavam de fora.
  - Conferido com as planilhas antigas: bans iguais em 364 de 369 mapas (os outros 5 foram corrigidos
    na nova: Packer 8/19 Villa, Maxouou 10/26 e Zakkilla, agora 7/16); kills e primeiro duelo iguais
    em todos os rounds que as antigas tinham.
  - W/L conferido com as 87 lives dos testes: 233 mapas iguais.
  - Gabarito de kills que não fecha não é conferido, para uma leitura certa não sair ERROU. Nas lives
    de maio:
    - G2 5/5 Chalet e Falcons 5/5 Labs e Lair têm as mortes marcadas, os kills em branco e, no round
      12, o total do mapa (Spiritz 12, por exemplo). Jogador com mais de 5 kills num round não
      existe: os kills desses mapas ficam de fora (o primeiro duelo continua).
    - Five Fears 6/8 Kafe round 2 tem 6 kills do time (cada jogador com 3 ou menos): sai só esse
      round.
    - 35 rounds (em 10 mapas) têm o OPK de quem não tem kill (ou o OPD de quem não morreu). Neles só
      o primeiro duelo é conferido: ele é o mesmo das planilhas antigas, e os kills de maio entraram
      depois.
  - Os links de VOD da planilha não são usados.
- A planilha de gabaritos é lida de novo só quando muda (a planilha inteira leva alguns segundos).
- **Modo escuro: caixa de marcar com ✓.** No modo escuro, as caixas ("Apagar o vídeo baixado", "Ler
  kills e mortes") apareciam marcadas com um X. Agora são o mesmo quadradinho com ✓ do modo claro.
- Nenhum resultado de análise muda.

### Versão 0.17.6

- **M80 6/15 (analisado na 0.17.5): agora lido inteiro.** W/L e bans certos nos 3 mapas (Consulate,
  Fortress com remake e Nighthaven Labs). O primeiro duelo acertou 25 de 36 rounds.
- **Primeiro duelo nas lives de junho: consenso entre telas.** Nas lives de junho (telas de 624 px), o
  texto do kill feed bate pouco com os moldes dos nomes, e muita linha de verdade sai com nota 0,60
  a 0,75 em todas as telas. Só valia o que passava do mínimo em alguma tela. Agora, quando a
  mesma linha do feed tem o mesmo nome do time na frente em 3 telas ou mais (0,60 como vítima, 0,58
  como quem matou), e nenhum outro nome aparece em tantas telas, ela vale. Numa linha sem ninguém do
  time, o nome na frente muda de uma tela para outra.
  - M80 6/15 Consulate round 12: a morte do Spiritz (o primeiro duelo, pelo gabarito) saía com 0,77,
    0,69 e 0,64 em 3 telas. Só a de 0,77 passava, numa tela só, e não contava.
  - M80 6/15: primeiro duelo de 25 para 28 de 36. Refazendo a conta com as leituras gravadas de 17
    lives de junho, com o gabarito do primeiro duelo: de 421 para 441 de 528 (21 rounds a mais certos,
    1 a menos: Arial 6/15 mapa 1 round 6).
  - Kills e mortes nessas lives sobem um pouco (uns 2% a mais). Não dá para conferir, porque o
    gabarito de kills de junho só tem o primeiro duelo. As lives de novembro e dezembro (Liquid 11/3 e
    DZ 12/10, com kills e mortes no gabarito) não mudam.
  - O Consulate do M80 6/15 entrou nos testes (10 de 12 primeiros duelos), e o do SSG 6/16 parte 1
    agora exige 11 de 12 (eram 10).
  - Para ver isso nas suas planilhas, analise de novo as lives de junho.
- Nenhum W/L nem ban muda.

### Versão 0.17.5

- **M80 6/15: o download pelo login do Firefox agora também tenta o jeito simples.** Na 0.17.4 a M80
  6/15 deu "ERROR: fragment 5 not found, unable to continue". O login do navegador escolhido não
  funcionou, o programa passou para o login do Firefox e baixou do jeito rápido. Faltou o pedaço 5 do
  vídeo e o erro foi direto para a tela, sem tentar o download simples (que só existia sem o
  Firefox). Agora o Firefox também tenta o rápido e, se falhar, o simples. Na 0.17.2, provavelmente
  esse mesmo pedaço faltando é que fez a live ser lida só nos primeiros minutos.
  - Se o download simples também falhar, a mensagem diz que o YouTube não entregou o vídeo inteiro e
    pede para tentar de novo em alguns minutos.
  - Para o M80 6/15, é só analisar de novo.

### Versão 0.17.4

- **Vídeo lido só no começo agora dá erro claro, em vez de "Nenhum round encontrado".** No M80 6/15,
  a análise leu só os primeiros minutos da live: a varredura levou 9 segundos (nas outras lives,
  5 a 6 minutos), não achou nenhum banner e terminou como se estivesse tudo certo.
  - Depois do download, o programa confere se o arquivo tem a duração do vídeo no YouTube. Se veio
    menor, apaga o arquivo e baixa de novo do jeito simples. No download rápido, um pedaço do vídeo
    que o YouTube não entrega nem tentando de novo também faz baixar de novo do jeito simples (antes
    o arquivo saía com um buraco).
  - Se a leitura do vídeo parar antes do fim do arquivo, o programa tenta de novo sem a placa de
    vídeo, do ponto onde parou. Se parar de novo, o vídeo aparece com ERRO dizendo em que minuto a
    leitura parou, e o arquivo é apagado para a próxima análise baixar de novo.
  - Para o M80 6/15, é só analisar de novo.
- **SSG 6/16 parte 1 (analisado na 0.17.2):** a grade subiu perto dos 5:45 e o recorte foi junto. W/L e
  bans certos nos 3 mapas, primeiro duelo certo em 32 de 36 rounds (antes, depois do round 1 quase
  nada do feed era lido). O Consulate entrou nos testes do primeiro duelo.

### Versão 0.17.3

- **Kills e mortes nas lives de uma tela só.** Até aqui, na live com a tela de um jogador em tela
  cheia (sem a grade do Discord), os kills saíam "não lidos". Com os recortes do M80 10/12 que você
  mandou, a leitura dessas lives ficou pronta: cada linha do kill feed é lida pelo OCR (o texto
  "GMZ.100T [arma] Savage.M80" diz quem matou e quem morreu).
  - M80 10/12, nos 18 rounds com gabarito (12 do Fortress e 6 do Villa): 61 de 62 kills e 62 de
    66 mortes certas, nenhum kill nem morte a mais, e o primeiro duelo certo em 17 de 18 rounds.
  - As 4 mortes e o kill que faltam não aparecem em nenhuma linha do feed que o programa achou
    (no round 1 do Fortress, por exemplo, a morte do Hotancold, que foi o primeiro duelo).
  - O nick de um jogador flutuando no mapa, à esquerda da linha do feed, não confunde mais a
    leitura: vale o que está encostado na direita.
  - O Objetivo (quem plantou ou desativou) ainda não é lido nessas lives.
- **Sua ideia do motivo do round:** quando o banner diz "YOUR TEAM HAS BEEN ELIMINATED", os 5
  morreram, mesmo quem o kill feed não mostrou. Vale na grade e na tela cheia. O motivo só é lido
  em alguns rounds (na maioria, o OCR do banner não pega a linha de baixo), então ajuda pouco por
  enquanto: no M80 10/12 completou a morte do Spiritz no round 12 do Fortress, e nas 3 lives com
  gabarito de kills não mudou nada. O "ENEMIES ELIMINATED" (5 adversários mortos) não diz quem
  matou, então não entra na conta.
- **Janela:** quando um vídeo não tem nenhum round achado, o aviso "Nenhum round encontrado" agora
  aparece inteiro. Antes os botões ficavam por cima dele e sobrava só "do vídeo." (o seu M80 6/15).
- Para ter os kills do M80 10/12, analise de novo com "Ler kills e mortes". Nenhum W/L nem ban
  muda. Nas lives em grade, só mudam as mortes dos rounds com "YOUR TEAM HAS BEEN ELIMINATED" lido
  no banner (os kills e o primeiro duelo continuam iguais).

### Versão 0.17.2

- **Kills de lives em que a grade do Discord muda de lugar.** Você conferiu que no SSG 6/16 parte 1
  e no M80 6/15 os nicks são os de sempre (.100T): o problema não era a tag. Nas duas, as telas da
  grade mudaram de lugar na live (subiram 24 px), e o programa continuava recortando cada tela na
  primeira posição em que a achou. Com isso o kill feed saía do lugar esperado dentro do recorte.
  - SSG 6/16 parte 1: no round 1 do Consulate, 97% dos nomes do feed foram lidos; depois que a grade
    subiu, só 1% a 6% até o fim da live (os mapas inteiros sem kill nem morte).
  - M80 6/15: a primeira posição durou pouco. Três telas ficaram sem nenhuma linha do feed, e as
    outras duas ficaram com o molde dos nomes de outro jogador: quase tudo saiu "Gomez", errado.
  - Agora, quando a tela inteira muda de lugar, o recorte vai junto. Num trecho real com a grade
    movida 24 px de propósito, a leitura voltou a sair igual à do vídeo sem mexer (só se perdem os
    poucos segundos da troca). Nos 7 trechos que você mandou, em que a grade não se move, a leitura
    sai idêntica à de antes.
  - O aviso de jogador quase sem kill nem morte agora diz as duas possibilidades: nick com outra tag
    (confira na escolha de operadores) ou feed não lido direito.
- Para ter os kills dessas duas lives, analise de novo com "Ler kills e mortes". Nenhum W/L nem ban
  muda.

### Versão 0.17.1

- **Objetivo: agora sai o nome de quem plantou ou desativou nas lives inteiras.** Na 0.17.0 quase
  todo round com objetivo nosso saía "?", porque o programa não sabia de quem era cada tela. Nos 20
  vídeos de junho, o jeito antigo (o "YOU" ao lado do nick) achou o dono de só 2 telas.
  - **De quem é cada tela:** na barra de cima, o ícone do dono da tela é o mais à direita do nosso
    time, do lado do placar. Enquanto ele está vivo o ícone fica aceso, e escurece no momento em que
    ele morre. Cada morte nossa no kill feed em que só uma tela escurece dá um voto para aquele
    jogador naquela tela. A tela fica com quem tiver 2 votos ou mais (e o dobro do segundo), e a
    última que sobra fica com o último nome. Nos trechos que você mandou, as 11 mortes do kill feed
    caíram na tela certa, nenhuma na errada.
  - **Desativação com 2 ou mais vivos:** vai para quem estava com o aparelho de desativar (o
    "rádio" com as linhas enchendo, como você explicou) na própria tela. As telas de quem já morreu
    e está assistindo outro jogador não contam (pela barra de cima: o ícone do dono está apagado).
  - Conferido com o que você confirmou: Atom desativou no C9 6/29 e no CAG 6/28, e GMZ no M80 6/23.
  - Quando não dá para ter certeza de quem é a tela, continua saindo "?", para preencher à mão.
- As leituras da live (`leituras.json`) guardam também a barra do dono de cada tela ("dono") e o
  aparelho de desativar ("desarme"): mudanças futuras nessa regra podem ser conferidas sem o vídeo.
  Lives lidas na 0.17.0 refazem o Objetivo só com "Ler kills e mortes" de novo.
- Nenhum outro resultado muda (W/L, bans, kills, mortes e primeiro duelo continuam iguais).

### Versão 0.17.0

- **Coluna Objetivo: quem plantou ou desativou o desativador em cada round.** Na planilha, do lado
  do Died de cada jogador (Atom Objetivo, GMZ Objetivo...), TRUE para quem plantou ou desativou e
  FALSE para os outros. O "Copiar kills (colunas I a AF)" agora também preenche o Objetivo da
  planilha de kills. Lido com "Ler kills e mortes", na mesma passada do kill feed, pela barra de cima
  de cada tela:
  - Plant: na hora do plant, o tempo do round vira o retângulo vermelho com o ícone do desativador.
  - Quem plantou: quem carrega o desativador tem um quadradinho amarelo no ícone dele na barra de
    cima. Na tela de quem plantou, ele fica no ícone do dono da tela (o mais à direita do nosso time)
    até o plant, e some com ele. Na defesa nenhuma tela nossa tem o quadradinho (o plant foi deles).
  - Quem desativou: o round ganho com "DEFUSER DISABLED" vai para o único jogador nosso vivo naquela
    hora (pelo kill feed).
  - Quando não dá para saber quem (2 ou mais vivos na desativação, ou a tela de quem plantou fora da
    grade), o round sai com "?" nas 5 colunas (vazio no "Copiar kills"), para preencher à mão.
  - Conferido nos trechos que você baixou: plant nosso no SR 6/22 round 4, DZ Acad 6/11 round 11 e
    5F 6/3 round 2; plant deles no M80 9/6 round 2 e nos dois de desativação (C9 6/29 round 4 e
    M80 6/23 round 3).
- Lives analisadas antes desta versão ficam com o Objetivo vazio: para ter a coluna, analise de novo
  com "Ler kills e mortes".
- Nenhum outro resultado muda (W/L, bans, kills, mortes e primeiro duelo continuam iguais).

### Versão 0.16.6

- **Aviso de nick com outra tag no kill feed.** A leitura dos kills reconhece o nick inteiro, com a tag
  (Atom.100T, GMZ.100T, Hotancold.100T, Spiritz.100T, Kason.100T). Em maio, com Hotancold.M80 e
  Kason.SSG, os kills e mortes dos dois não eram reconhecidos, e a planilha saía sem eles, sem aviso.
  - Agora, se um jogador sai com no máximo 2 kills+mortes num mapa (nas lives conferidas, o menor é
    8), a janela avisa qual jogador e qual mapa, e que o nick dele no feed deve estar diferente.
  - Nesse caso, as linhas do feed vão recortadas no `kills_linhas.npz` (também nas lives em grade),
    para a leitura aprender o nick novo sem o vídeo. Rode uma live de maio com "Ler kills e mortes" e
    mande a pasta: com ela dá para montar a leitura que aceita qualquer tag, e aí uma troca de tag no
    futuro não deixa a planilha sem os kills.
- Nenhum resultado de análise muda (W/L, bans e kills continuam iguais; o que muda é o aviso).

### Versão 0.16.5

- **Live de uma tela só: o `kills_linhas.npz` agora leva os ícones de operador e a barra de cima.**
  Pela sua dica: cada linha do kill feed tem o ícone do operador de quem matou à esquerda e o de
  quem morreu à direita, e na barra de cima o dono da tela é o ícone mais à direita do time dele
  (como na escolha de operadores), com quem já morreu marcado.
  - O recorte de cada linha ficou mais largo, para pegar os dois ícones mesmo com nomes compridos.
  - Junto com cada linha vai a barra de cima da tela naquele momento (em cores), para ligar os
    ícones do feed aos operadores de cada time, saber quem é o dono da tela e conferir as mortes.
  - O arquivo fica maior (umas dezenas de MB por live de uma tela só). Nas lives em grade ele não
    é gravado.
- **Modo escuro com a mesma proporção do claro.** Trocando o sol pela lua (ou o contrário), a janela
  mudava de proporção: no escuro, os botões e caixas ficavam mais altos (cada linha da fila uns 6 px),
  e a fila, as opções e o "Analisar fila" desciam. Agora o modo escuro mede os tamanhos do claro e usa
  os mesmos; o título das molduras ("Fila de vídeos", "Resultados") também fica na borda, como no claro.
- Nenhum resultado de análise muda (W/L, bans e kills das lives em grade continuam iguais).

### Versão 0.16.4

- **Janela mais limpa:** saíram os avisos entre parênteses que já eram óbvios: o texto embaixo do
  título, o do "Nome do conjunto", o "(um link por linha...)" da fila, o do "Uso do computador" e o
  dos gabaritos. O botão do sol/lua agora fica alinhado com o "Verificar atualização".
- **Janela baixa: quem encolhe é a lista de vídeos, não os resultados.** Diminuindo a altura da
  janela, a lista de vídeos encolhe primeiro (até umas 2 linhas, com barra de rolagem), depois o
  log, e só então os resultados. Sobrando altura, ela vai toda para os resultados, que também
  começam maiores.
- Nenhum resultado de análise muda (é só a janela).

### Versão 0.16.3

- **Live de uma tela só (a tela de um jogador em tela cheia, sem a grade).** O programa reconhece
  sozinho esse tipo de live (a maior parte dos quadros vem de uma tela da largura do vídeo): não
  precisa marcar nada, e a mesma versão continua lendo as lives em grade de 5 telas.
  - W/L e bans: iguais aos da grade. No M80 10/12 (de uma tela só, na 0.16.1), o W/L bate com o
    gabarito de kills em todo round em que os 5 nossos morreram, e as telas de revelação deram 8 dos
    12 bans de cada mapa. Os ícones de ban no HUD ainda não são lidos em tela cheia.
  - **Kills: saem "não lidos" nessas lives**, com o aviso na janela, em vez de 0 kill e 0 morte em todo
    round (como saiu no M80 10/12: nenhum dos 18 rounds com gabarito certo). A leitura do feed foi
    montada com o texto do tamanho de uma tela da grade, e em tela cheia ela não funciona. No
    gabarito.txt, o mapa sai "kills não lidos: live de uma tela só", e não ERROU.
  - Para montar essa leitura, cada linha do feed agora sai recortada em resolução cheia no
    `kills_linhas.npz`, na pasta do vídeo. Rode de novo o M80 10/12 de uma tela só, com "Ler kills e
    mortes" marcado, e mande a pasta (com esse arquivo): com o gabarito de kills dele (Fortress e
    Villa, 18 rounds), dá para montar e conferir a leitura sem o vídeo.
- **Botão "Copiar Nome (coluna D)"** na janela, ao lado do "Copiar kills (colunas I a AF)": copia o
  jogador do primeiro duelo de cada round (o GMZ sai "Gomez"), um por linha, nas mesmas linhas do
  "Copiar kills". Na planilha de kills, clique na coluna D (Nome) do round 1 e cole (Ctrl+V).
- Nenhum W/L, ban ou kill de live em grade muda.

### Versão 0.16.2

- **Primeiro duelo de junho: o C9 29/06 refeito na 0.16.1 foi de 10 para 17 de 24 certos** (a escolha
  do perfil do HUD na escala certa: as 5 telas agora pegam 5 perfis diferentes, com o passo certo).
  Com as duas regras novas abaixo, chega a **20 de 24**:
  - **Morte com nota um pouco mais baixa.** Em junho, o nome de quem morreu sai com nota 0,70 a 0,75
    em várias telas (o mínimo era 0,75). Agora vale também com 0,70, se o nome tiver folga para o 2º
    mais parecido e aparecer em 2 telas ou mais (numa tela só, continua precisando de leitura nítida).
    C9 29/06 Chalet round 5: a morte do GMZ, que só passava em 1 tela, agora é o primeiro duelo
    (Gomez OPD), como no gabarito.
  - **Duas linhas quase juntas: vale a ordem dentro das telas.** Quando duas linhas do feed nascem
    no mesmo segundo, o programa olha as telas que mostram as duas: a que nasceu antes (ou, no
    mesmo quadro, a de cima) é a primeira. C9 29/06 Chalet round 9: as mortes do Kason e do Spiritz
    nasciam juntas em telas diferentes; nas telas com as duas, a do Spiritz era a de cima (Spiritz
    OPD, como no gabarito).
  - Refazendo a conta com as leituras antigas de junho (as 6 lives da 0.16.0, ainda com os perfis
    errados): de 62 para 67 de 84. Liquid 03/11 e DZ 10/12 continuam iguais (kills, mortes e os 24
    primeiros duelos).
  - **O Chalet do C9 29/06 virou teste** (`tests/kills_reais`): 10 de 12 primeiros duelos, e nenhuma
    versão pode acertar menos.
  - Os 4 que ficam no C9: Bank round 6 (Hotancold OPK, gabarito Kason OPK), Chalet 7 (Atom OPK,
    gabarito Hotancold OPK), Chalet 11 (Atom OPK, gabarito Kason OPD: a morte do Kason só sai nítida
    em 1 tela) e Lair 12 (Gomez OPD, gabarito Atom OPK).
- **Zakkilla:** com o gabarito como você padronizou ("Zakkilla", 16/07), o vídeo "vs ZAKKILLA - 7/15"
  (publicado em 16/07) passa a ser conferido. Não precisou mudar nada no programa: o nome é comparado
  sem diferença de maiúsculas.
- Nenhum W/L ou ban muda.

### Versão 0.16.1

- **Julho (a análise com a 0.14.12 que você mandou): W/L todos certos; bans de 507 para 524 de 528
  certos** (refazendo a conta com as leituras gravadas). As correções:
  - **Tela de revelação parada não conta mais.** CAG 05/07, Border: a tela de um jogador ficou 4
    minutos parada em "KAID | SOLID SNAKE" (83 leituras contra 10 da revelação de verdade), e o mapa
    inteiro saía com os lados trocados (11 bans errados). WC 01/07, Fortress: "HIBANA | WARDEN" do
    round 7 do Bank travada numa tela (4 errados). Uma revelação de verdade fica no máximo uns 10 s
    numa tela (medido de junho a novembro); o mesmo par de nomes por mais de 20 s na mesma tela é
    tela parada, e não conta naquela fase. Os dois mapas saem 12 de 12.
  - **Remake com o jogo novo contando do round 1.** A revelação de antes do remake volta a valer
    quando a fase de ban do jogo novo não aparece na live (o jogo novo repete os bans): DZ ACAD 13/07
    Chalet (Nosso ATK 1: MON, saía GLA) e WC 30/07 Kafe (Deles DEF 2: VAL, saía ORY). Quando ela
    aparece (SSG 30/08 Villa, que trocou ACE por HIB), continua valendo a do jogo novo.
  - **IQ na revelação.** No WC 29/07 (Bank e Lair), o OCR lia "10" ou "1Q" no lugar de "IQ", a
    revelação só valia uma vez e ficava o ícone (BLI). Agora nomes curtos são lidos com folga dos
    lados e "1"/"0" valem como "I"/"O". Isso só aparece analisando o vídeo de novo (as leituras
    gravadas já vieram com o "10"). Relendo as 1409 fotos de revelação gravadas de junho a novembro,
    só 4 mudaram, todas para IQ (conferidas na foto).
  - **Os 4 que ficam:** WC 29/07 Bank e Lair (IQ, corrigido para a próxima análise); DZ ACAD 13/07
    Chalet Deles ATK 2 (sai THE, gabarito CAP: só ícones, sem revelação); e WC 30/07 Border Nosso DEF
    3: sai WAM, o gabarito diz MIR, mas a foto da revelação (`bans/revelacao_mapa2_round04_04588s.jpg`)
    mostra **WAMAI | NOMAD**: vale conferir o gabarito.
  - Refeita a conta em 186 mapas (junho a novembro): só esses 4 mapas de julho mudam.
- **Kills: perfil do HUD escolhido na escala certa.** Nas lives de junho com telas de 624 px (M80
  23/06, OL 23/06, C9 29/06, M80 30/06, SR 30/06), o texto do feed bate menos com os moldes (notas
  0,72 a 0,78, contra 0,85 a 0,96 em novembro), e a escolha do perfil errava em 3 das 5 telas: pegava
  um perfil de outra escala (o passo entre as linhas do feed e o tamanho dos nomes errados), e os
  nomes saíam trocados (muito "GMZ" que não era dele). O primeiro duelo dessas lives acertou 60 de 84.
  Agora a posição do feed decide a escala (8,7, 9,5 ou 11 px entre as linhas) e a nota só escolhe
  entre os perfis dessa escala. Nas 2 lives de teste e no CAG 28/06 a escolha não muda. Como a escolha
  acontece lendo o vídeo, só dá para ver o efeito analisando de novo.
- **Kills: a mesma linha do feed lida com nomes diferentes em telas diferentes vira uma só.** C9 29/06
  Bank round 2: a kill do Hotancold era lida "GMZ" em 2 telas e "Hotancold" em 3, contava como duas
  kills, e o primeiro duelo saía do GMZ. Linhas que nascem juntas, sem nenhuma tela com duas delas, são
  uma linha só: vale o nome lido em mais telas. Com as leituras de junho: primeiro duelo de 60 para 62
  de 84; DZ 10/12 Kafe: kills de 57 para 58 de 60 (o teste agora exige 58); Liquid 03/11 continua 60 de
  60.
- Nenhum W/L muda.

### Versão 0.16.0

- **Gabarito dos kills: a sua aba "Dados das Taticas" é reconhecida sozinha.** Adicione a planilha em
  "Gabaritos" como as outras (aparece "kills e OPK/OPD, N mapa(s)"). Depois de cada vídeo analisado com
  "Ler kills e mortes", a planilha ganha **Gabarito kills** round a round (ACERTOU, ou "ERROU: Atom Kills,
  GMZ Died" com essas células em vermelho), e a tabelinha da janela ganha as colunas **Kills** e **OP**.
  Os kills só são conferidos nos mapas em que você marcou kills ou mortes (as linhas ainda não assistidas
  ficam com as caixinhas desmarcadas e não contam).
- **Primeiro duelo de cada round (Nome + OPK/OPD).** O programa olha a primeira linha do kill feed do
  round: se foi uma kill nossa, sai o nome de quem matou e OPK; se foi a morte de um dos nossos, o nome
  de quem morreu e OPD (o GMZ sai "Gomez", como na sua planilha). Na planilha do vídeo: colunas **Nome**,
  **OPK OR OPD** e **Gabarito OP**. Nas 2 lives com gabarito de kills que já são teste (Liquid 03/11
  Lair e DZ 10/12 Kafe), acerta os 24 rounds.
- **Linha do round anterior que volta à tela não conta mais.** No Liquid 03/11, round 10, a morte do GMZ e
  do Hotancold no fim do round 9 reapareceu 3 s depois do banner e virava o primeiro duelo do round 10.
  Nos primeiros 30 s depois do fim de um round (escolha de operador e preparação) ninguém morre: as
  linhas que aparecem ali são ignoradas. Os kills e mortes das 2 lives de teste continuam iguais
  (Liquid 60 de 60 e 60 de 60; DZ 57 de 60 e 59 de 60).
- **Copiar kills agora vai direto nas colunas I a AF** da sua planilha de kills: clique na coluna I do
  round 1 e cole. Para cada jogador vão Kills (vazio quando é 0, como você preenche), 1vX, OP, Died e
  Objetivo; 1vX, OP e Objetivo vão vazias, porque o programa não lê.
- Nenhum W/L ou ban muda.

### Versão 0.15.1

- **Bans: a análise grava o recorte dos ícones lidos (`bans_icones.npz`, na pasta do vídeo).** Até a
  0.15.0, cada leitura do HUD guardava só os 3 nomes mais parecidos de cada vaga. Agora vai junto o
  recorte do bloco de bans daquela tela (em cinza, só as 6 vagas: uns 1,5 KB por leitura, 2 a 4 MB
  por live). Com ele eu consigo testar um molde novo de ícone na live inteira, sem o vídeo, nos mesmos
  pixels que o programa leu. É o que falta para os ícones de junho que se confundem (GLAZ × MONTAGNE,
  GLAZ × CAPITÃO, CASTLE × MUTE, BLITZ × IQ): os moldes novos só entram numa versão quando eu puder
  conferir em todas as lives que eles corrigem esses bans sem estragar outros.
- **Nenhum resultado muda:** W/L, bans e kills saem iguais aos da 0.15.0.

### Versão 0.15.0

- **Kills e mortes de cada jogador, round a round.** Caixinha nova na janela: "Ler kills e mortes
  (kill feed)", que já vem marcada. O programa lê o kill feed de cada tela (as linhas "quem matou → quem
  morreu") e conta, para Atom, GMZ, Hotancold, Spiritz e Kason, quantas kills cada um fez e se morreu
  em cada round. A planilha ganha as colunas Atom Kills, Atom Died, GMZ Kills, ... (Died = TRUE/FALSE),
  e na janela o botão **Copiar kills (10 colunas)** copia essas colunas, uma linha por round, para colar
  na sua planilha.
- **Precisa da live em 1080p.** Com a caixinha marcada, o vídeo é baixado em 1080 mesmo com a qualidade
  em 720. Em 720 o texto do feed fica pequeno e borrado demais: reduzindo a Lair do Liquid 03/11 para
  720p, só 41 das 60 kills saem certas. A análise demora mais, porque o feed é lido a 2 quadros por
  segundo dentro dos mapas. Se o vídeo não estiver em 1080, a janela avisa que os kills não foram lidos.
  Desmarcando a caixinha, tudo fica como antes (720, sem kills).
- **Conferido com os gabaritos de kills que você mandou:** Liquid 03/11 (Lair), 60 de 60 kills e 60 de
  60 mortes; DZ 10/12 (Kafe), 57 de 60 kills e 59 de 60 mortes. As duas viraram teste, e nenhuma versão
  pode acertar menos. Lives antigas (maio), com outro visual do feed, ainda não saem certas.
- A coluna **Gabarito kills** fica vazia por enquanto: o programa ainda não reconhece a planilha de
  gabarito dos kills.
- **Junho (a análise com a 0.14.11 que você mandou): 2 correções.**
  - **5F 08/06: o mapa 2 sumiu.** Era o vídeo que um jogador assistia entre o Kafe e a Lair: "WON
    ROUND 5" em 3 telas, 65 s depois de o lobby aparecer. Um jogo começado no lobby estaria no round 1,
    e nenhum round ao vivo termina tão rápido (nas lives gravadas, o 1º banner de verdade veio no mínimo
    3 min depois do lobby), e o Kafe já tinha acabado no round 12. Agora o banner que vem menos de
    2 min depois do lobby é ignorado quando o número não é o round 1 (nem a sequência dele) nem a
    continuação da partida de antes (recriada com o placar). Ficam Kafe e Lair, como você conferiu.
    Essa live virou teste.
  - **M80 15/06, Fortress: ordem dos bans de defesa deles (KAI, BAN).** A partida foi recriada só com a
    2ª metade. Antes do remake eles tinham banido BANDIT e depois KAID; no jogo novo, KAID e depois
    BANDIT, que é o que o gabarito anota (como no SSG 30/08). Agora, no tempo do remake, valem só os
    ícones das escolhas de operador do jogo novo. Os 36 bans dessa live viraram teste.
- **Os outros erros de junho, sem mudança nesta versão:**
  - 5F 03/06, Bank, round 11: o vídeo mostra "LOST ROUND 11" em 3 telas e o placar 6-5 em 5 telas
    (2:38:46). Shopify 04/06, Bank, round 12: "WON ROUND 12" e "BOMB DISARMED" em 2 telas (3:04:09).
    Os dois parecem erro do gabarito: vale conferir.
  - SSG 03/06, Chalet: a gravação começa no round 7, e os bans do 1º tempo não aparecem no vídeo. Ficam
    "?".
  - GLAZ no lugar de MONTAGNE (5F 03/06 Lair, CAG 14/06 Border, CAG 28/06 Lair), GLAZ no lugar de
    CAPITÃO (Outlast 04/06 Kafe), CASTLE no lugar de MUTE (SSG 16/06 parte 2, Border) e BLITZ no lugar
    de IQ (WC 14/06 Kafe): no HUD de junho os ícones têm uns 8 px e esses se parecem. Nesses bans não
    houve tela de revelação lida. Testei moldes novos tirados das fotos de junho: eles corrigem esses,
    mas erram outros que hoje saem certos (GLAZ lido como MONTAGNE no SESH 16/06), então ficaram de
    fora.
- Nenhum outro W/L ou ban muda: as lives conferidas e os bans de agosto a dezembro continuam iguais.
- **Resultados na janela (desde a 0.14.12).** Cada mapa mostra primeiro o nome, o placar e a sequência
  de W/L. Ao lado vem uma tabelinha **W/L | Bans** com ✔ verde (acertou) ou ✘ vermelho (errou);
  clicando na marca aparece o gabarito.

### Versão 0.14.11

- **Bans: remake recriado com o placar não joga mais fora a tela de revelação.** Na análise de
  setembro (com a 0.14.10) que você mandou, 2 dos 120 bans erraram. No OL 29/09 (Villa) a partida foi
  recriada com o placar 1-0 no round 2, e o jogo novo seguiu a numeração da partida. A regra da 0.14.9
  (do remake em diante, a revelação não conta) jogou fora as revelações dos rounds 4, 7 e 10, que
  estavam certas. Agora ela só é descartada quando o jogo novo conta os rounds de outro jeito (como no
  SSG 30/08, em que o round 8 da partida era o round 2 do jogo novo).
- **Molde do HUD para o THATCHER.** No mesmo Villa, o 2º ban de ataque nosso (THATCHER) não teve
  revelação (a do round 1 era uma tela com chiado) e os ícones liam YING ou GRIM. O THATCHER agora tem
  um molde tirado do HUD das lives Liquid 03/11 e OL 29/09. Testando cada live com o molde feito só da
  outra, ele acerta 33 de 33 vagas. Das outras 4.900 vagas das fotos de junho a novembro, uma piorou
  (um GRIM lido como THATCHER numa foto; cada ban junta dezenas de leituras). Esse ban só sai certo analisando o
  OL 29/09 de novo.
- **Revelação depois de uma pausa entre os rounds.** No CAG 28/09 (Villa) a revelação do round 4
  (CASTLE | MONTAGNE) apareceu 2:39 depois do fim do round 3, porque houve uma pausa, e a regra só
  aceitava até 2:30. Aí o CASTLE saiu pelos ícones como JÄGER (no HUD o CASTLE vira um quadrado claro,
  parecido com BANDIT e PULSE). Agora a revelação também vale se vier até 5:30 antes do fim do round da
  fase. Já com as leituras gravadas, esse ban fica certo.
- Nas lives já gravadas (junho a novembro), nenhum outro ban mudou. As lives HKM 30/09, SSG 30/09 e
  CAG 28/09 viraram teste de bans, e o OL 29/09 tem um teste próprio.

### Versão 0.14.10

- **Bans: o nome revelado ganha sempre dos ícones.** Na análise de novembro (com a 0.14.8) que você
  mandou, 2 dos 276 bans erraram. No TL 01/11 (Kafe), a tela de revelação leu PULSE 11 vezes, mas os
  ícones leram ROOK 146 vezes, e como cada leitura da revelação valia 10 dos ícones, o ROOK ganhou.
  Agora o nome revelado ganha na vaga, por mais leituras de ícone que haja contra. Os ícones só
  servem para pôr na ordem os 2 nomes revelados dos rounds 1 e 7.
- **Moldes do HUD para o PULSE e o CAPITÃO.** O ícone do PULSE no HUD quase nunca era reconhecido
  (saía ROOK, LESION ou MIRA), e o do CAPITÃO saía GRIM, LION, NOMAD ou TWITCH. No Liquid 03/11 (Lair)
  a revelação do round 1 não apareceu no vídeo e o CAPITÃO deles virou GRIM. Agora os dois têm um
  molde tirado do próprio HUD das lives de novembro. Testando cada live com o molde feito só das
  outras, o PULSE passou de 1 para 14 acertos em 14 vagas e o CAPITÃO de 2 para 7 em 10. Nenhuma das
  outras 4.400 vagas das fotos de junho, agosto e novembro piorou.
- Refazendo pelas leituras gravadas, novembro fica com 275 dos 276 bans certos. O que falta é o
  CAPITÃO do Liquid 03/11, que só sai analisando esse vídeo de novo, já com o molde novo. As 8 lives
  de novembro que ficaram certas viraram teste de bans.
- **Atualização com o repositório público.** O repositório agora é público, e a atualização
  automática não precisa mais de token. Se o token que você colou antes vencer, o programa tenta de
  novo sem ele, em vez de parar de atualizar.

### Versão 0.14.9

- **Tela de revelação conferida nas lives de agosto.** Na análise do SR 31/08 e do SSG 30/08 que você
  mandou (com a 0.14.8), os 72 bans bateram com o gabarito e os W/L não mudaram. A tela de revelação
  foi achada nos rounds 1, 4, 7 e 10 de quase todos os mapas (502 leituras nas duas lives); nos
  rounds 1 e 7 o jogo revela um ban de cada time por vez, em duas telas seguidas, e as duas são lidas.
  Onde a revelação decidiu, os ícones do HUD davam o mesmo.
- **Remake: a revelação não conta no tempo em que a partida foi recriada.** No SSG 30/08 (Villa) o
  jogo novo refez só a 2ª metade, e a revelação do "round 1" dele trouxe bans deles diferentes da
  do round 7 de antes (HIBANA em vez de ACE). Daquele tempo em diante valem os ícones (que acertaram);
  o 1º tempo continua com a revelação. O resultado dessas duas lives não muda.
- As leituras dessas duas lives viraram teste: toda versão nova tem que continuar dando os 72 bans.

### Versão 0.14.8

- **Bans: a tela de revelação vale muito mais que os ícones.** Quando aparece a tela com o nome do
  operador banido em letras grandes ("THERMITE ⊘ NO BAN", depois da fase de ban dos rounds 1, 4, 7 e
  10), o programa lê os dois nomes (o nosso ban à esquerda, o deles à direita) e cada leitura dela vale
  10 leituras dos ícones pequenos do HUD. Ela também decide de que lado cada time baniu.
  - É procurada na mesma passada que acha os banners: nenhum quadro do vídeo a mais é decodificado.
    Um filtro rápido (dois nomes em branco na mesma linha, um de cada lado) e, só quando ele passa, o
    OCR dos dois nomes.
  - Só vale com os dois lados reconhecidos (um atacante e um defensor, ou "NO BAN") e em pelo menos 2
    quadros/telas. A tela de "pronto" depois da escolha de operador, que tem nomes na mesma altura,
    não passa (testado nas fotos de todas as lives que você mandou: nenhuma revelação falsa).
  - Testado com a sua imagem do Clubhouse (round 10, THERMITE e NO BAN) no tamanho de uma tela de
    live em 1080p, em 720p e menor, com o vídeo bem comprimido: lê certo em todos.
  - Nos rounds 1 e 7 (2 bans de cada time) só vi a revelação de um ban por vez, a do round 10. Se a
    desses rounds mostrar dois nomes de cada lado ao mesmo tempo, ela ainda não é lida: a pasta `bans`
    guarda uma foto de cada revelação lida e de até 6 telas que pareciam revelação mas não deram dois
    nomes. Mande o zip que eu ajusto.

### Versão 0.14.7

- **Uso do computador: "Leve" ou "Rápido"** (nova opção, embaixo de "Qualidade"). O **Leve** é o
  padrão: analisa um vídeo por vez, usa no máximo um terço do processador (no seu, 4 de 12 núcleos),
  com prioridade baixa, e a placa de vídeo decodifica um vídeo só. O PC fica folgado, mas a fila
  demora mais (cerca de 2 a 2,5 vezes). O **Rápido** é o de antes: dois vídeos ao mesmo tempo, o
  computador todo. O resultado de cada vídeo é o mesmo nos dois (há um teste que exige isso).
- **Bans das lives de agosto** (SR 31/08 e SSG 30/08, bloco de bans do tamanho de novembro): 70 dos 72
  certos na 0.14.6. Os dois que erravam:
  - SR 31/08, Lair, Nosso ATK 3: DOK saía YIN. O molde de DOK tirado do HUD só valia no bloco de
    junho; ele também acerta no de novembro (todas as leituras de DOK das fotos do SR passam a sair
    DOK, e esse molde nem foi feito com fotos do SR). O de THO também passa a valer nos dois.
  - SSG 30/08, Chalet, Deles ATK 1: BLI saía THE. BLI ganhou um molde tirado do HUD (das fotos do M80
    30/06; testando no SSG com o molde feito só com o M80, o BLI sai certo).
  - Nas fotos das 6 lives (as 4 de junho/novembro e as 2 de agosto) nenhuma leitura piorou e a LOS 01/11
    continua com os 12 bans certos. **Analise de novo o SR 31/08 e o SSG 30/08.**

### Versão 0.14.6

- **Bans: CLA não sai mais JAG.** Na análise que você mandou com a 0.14.5, as 4 lives (C9 29/06, M80
  30/06, SR 30/06 e Falcons 05/11) tiveram 143 dos 144 bans certos, e os W/L não mudaram. O que
  errava era o CLA do SR 30/06 (Border, Nosso DEF 3): o emblema do JAG fica parecido com vários
  ícones redondos do HUD, e as 181 leituras daquele tempo deram JAG. CLA, THO e SOL ganharam um
  molde tirado do próprio HUD (só no bloco de bans de junho).
- Nas fotos dessas 4 lives, a votação passa a acertar os 144. O molde de SOL, feito só com o SR, corrige
  11 leituras de SOL do C9. Os de CLA e THO saíram de uma live só cada um; nas outras lives nenhuma leitura
  mudou. A LOS 01/11 continua com os 12 bans certos. Das 4 lives, só o resultado do SR 30/06 deve
  mudar: **analise essa live de novo**.

### Versão 0.14.5

- **Bans: o que ainda errava na 0.14.4**, pelas pastas `bans` que você mandou da nova análise
  (C9 29/06, M80 30/06, SR 30/06 e Falcons 05/11):
  - **C9 29/06, 2º tempo do Bank e outros tempos com `?`**: o HUD dessas telas é um pouco diferente do
    de novembro e a nota ficava abaixo do mínimo, então nada era lido, mesmo com os ícones nítidos.
    Agora há uma segunda referência do HUD, tirada das telas de junho, que dá a nota no mesmo lugar.
    Por ela ser mais borrada, o mínimo dela é um pouco mais alto.
  - **Ícones que viravam outros**: o molde de THE puxava GLA e BB (no Bank do Falcons, o GLA saía
    THE). Os moldes do HUD foram refeitos com mais telas e mais bem alinhados, e há moldes novos de
    BB e GLA. O molde feito só com telas de um tamanho do bloco de bans (BB, GLA, DOK, THA, CAS, ECH,
    TUB e VAL de junho, TWI de novembro) só vale nesse tamanho: fora dele puxava ícones de outros
    operadores.
- Na análise que você mandou (0.14.4), essas 4 lives tiveram 132 dos 144 bans certos, com 6 `?`. Com as
  fotos da pasta `bans` delas, a votação da 0.14.5 acerta 143. Testando cada live com moldes feitos só
  com as outras 3, também 143. O que erra é um CLA do SR (Nosso DEF do
  3º mapa), lido como JAG: há poucas telas com CLA para tirar um molde. A LOS 01/11 continua com os
  12 bans certos. **Analise essas 4 lives de novo**.

### Versão 0.14.4

- **Bans lidos nas lives de junho e nas lives em 1080p.** Pelas fotos da pasta `bans` que você
  mandou (C9 29/06, M80 30/06, SR 30/06 e Falcons 05/11), eram dois problemas:
  - nas lives de junho o bloco de bans do HUD é maior e tem as colunas mais afastadas, e o
    programa procurava os ícones no lugar do de novembro;
  - em 1080p os ícones ficam com outro tamanho e a leitura não passava da nota mínima. Agora a tela
    é reduzida para o tamanho de 720p antes da leitura.

  Os dois tamanhos do bloco são lidos, e vale o que ficar mais parecido.
- **Ícones que se confundiam** ganharam um molde tirado do próprio HUD: ACE (lido como SLE), THE
  (BLI), ECH (ROO), CAS (LES), VAL (ORY), MIR, TUB, DOK, TWI e THA.
- Nas fotos dessas 4 lives (as mesmas de onde saíram os moldes), a votação acerta 121 dos 126
  bans. Testando cada live com moldes feitos só com as outras 3, acerta 116. Os 5 que erram são de tempos que
  tinham uma foto só; no vídeo inteiro cada tempo tem dezenas de leituras. A LOS 01/11 continua
  com os 12 bans certos. **Analise essas lives de novo** para ter os bans.

### Versão 0.14.3

- **Bans: menos chute.** Um ban só sai com pelo menos 3 leituras a favor; com menos, fica `?`. No
  Falcons 05/11 (Fortress), uma única leitura solta tinha virado 6 bans, 4 deles errados (ícones
  parecidos se confundem numa leitura só, como YIN e ZOF). Agora esse mapa sai `?`.
- **Pasta `bans` nos resultados de cada vídeo**, para entender quando os bans não são lidos: o
  `leitura.txt` diz, para cada escolha de operador examinada, o tamanho das telas da grade, o quanto
  o HUD pareceu com o de referência e quantas leituras deu; e há fotos do vídeo nessas escolhas de
  operador (as 2 primeiras de cada tempo). Se os bans de uma live falharem, mande o zip com essa
  pasta.
- Quando nenhum ban é lido, o resultado diz "Bans: não foram lidos" (antes: "não apareceram no
  vídeo", o que não era verdade).

### Versão 0.14.2

- **Sem a caixinha "Japão" na fila.** As 10 lives jogadas no Japão (Weibo 31/10; LOS e Team Liquid
  01/11; LOS e Virtus Pro 02/11; FearX e Team Liquid 03/11; Cyclops e FaZe 04/11; Falcons 05/11) já
  estão no programa, pelo link, cada uma com a data da sua lista. Não há nada para marcar, e nenhum
  outro vídeo é tratado como do Japão.
- Essas lives, se já foram analisadas antes, saem com a data da lista na planilha geral (e o
  gabarito é conferido com ela), sem precisar analisar de novo.
- Linha de comando: a opção `--japao` saiu.

### Versão 0.14.1

- **Gabaritos: quantas planilhas você quiser.** Em "Gabaritos", **Adicionar planilhas...** aceita
  várias de uma vez, e o programa reconhece sozinho se cada uma é de W/L (Team Name | Round Number |
  Mapa | W OR L | Date) ou de bans (DAY | TEAM | MAP | 12 bans), pelos títulos; a lista mostra o tipo
  de cada uma ("bans, 369 mapa(s)"). A planilha que você já tinha escolhido continua lá.
- **Bans conferidos com o gabarito**: depois de cada vídeo, cada mapa mostra **bans ACERTOU** ou
  **bans ERROU** (clique para ver quais: "Nosso DEF 2: programa WAM, gabarito MAV"). Na planilha, a
  coluna nova **Gabarito bans** (depois dos bans) diz ACERTOU ou "ERROU: Nosso DEF 2, Deles ATK 1", e
  os bans errados ficam em vermelho. A planilha geral é conferida de novo, até com vídeos já
  analisados. `?` ou em branco no gabarito não é conferido; ban que o programa não viu conta como erro.
- **Bans na ordem da sua planilha de gabarito**: Nosso DEF 1-3, Deles ATK 1-3, Nosso ATK 1-3, Deles
  DEF 1-3, seja qual for o lado em que se começou (antes: na ordem dos tempos). As planilhas feitas
  na 0.14.0 são lidas na ordem nova. O `resultado.txt` e o relatório também mostram nessa ordem.
- **Copiar tudo** agora copia 21 colunas (a nova Gabarito bans no fim).
- A busca dos bans gasta menos tempo em vídeo onde o HUD não aparece legível: 3 escolhas de operador
  seguidas sem nenhuma leitura encerram a busca daquele tempo (fica `?`).

### Versão 0.14.0

- **Bans de operador.** O programa agora lê os 12 bans de cada mapa nos ícones do HUD que ficam ao
  lado do placar na escolha de operador (fileira de cima = nosso time, de baixo = adversário). Eles
  saem na **última linha de cada mapa** (a do placar final), em 12 colunas depois do Gabarito: Ban 1-3
  nosso, Ban 1-3 deles (1º tempo), Ban 4-6 nosso, Ban 4-6 deles (2º tempo), com a sigla de 3 letras
  da sua planilha de ícones. `-` = o time não baniu (espada/torre no HUD); `?` = não apareceu no vídeo.
  Também aparecem no `resultado.txt` e no topo de cada mapa no relatório.
- Como o round 1 não mostra o HUD dos bans, o programa usa as escolhas de operador dos rounds
  seguintes (do 4 ao 6 e do 10 ao 12 primeiro, que já têm os 3 bans de cada tempo) e para assim que
  as leituras concordam. Na LOS 11/01 (Fortress) os 12 saem iguais ao seu gabarito de bans.
- Os bans não mudam nenhum W/L (são lidos depois da montagem dos rounds). Custam alguns segundos
  por mapa. `--sem-bans` desliga.
- **Copiar tudo** agora copia 20 colunas (as 8 de sempre e os 12 bans).

### Versão 0.13.10

- **Telas escondidas por nome de jogador escrito por cima da grade** (5F 10/28, mapa 3, Fortress,
  que saiu sem nome). A live escreve o nome de cada jogador em letras grandes por cima da grade; no
  mapa 3 a grade era 2x2 e o "HNC" atravessava o vão entre as duas telas de cima. O programa acha as
  telas pelos vãos pretos, então a fileira de cima virava um retângulo só, largo demais, e era
  descartada: só as telas de baixo eram lidas. O placar pós-round (com "FORTRESS") apareceu nas de
  cima. Agora, quando sobra um retângulo fora do formato de tela, o programa procura os vãos
  atravessados por letras e separa as telas. No trecho que você mandou, as 4 telas entram e o mapa
  sai como Fortress. Grades que já eram achadas não mudam.
- Um trecho real de 8 s da 5F 10/28 (1:52:33) virou teste.
- **Programa não fecha mais com erro logo depois de atualizar** ("DLL load failed... O arquivo já está
  sendo usado por outro processo", o erro.txt de 5/12). Logo depois da atualização, uma DLL recém-copiada
  pode ficar presa por alguns segundos (o antivírus examinando o arquivo novo). Agora, se isso acontece na
  abertura, o programa espera 3 s e abre de novo sozinho (até 6 vezes) em vez de mostrar o erro.

### Versão 0.13.9

- **"Club" na planilha de gabaritos é o Clubhouse** (Falcons 11/04: Bank e Fortress saíam ACERTOU e o
  Club, igual ao gabarito, ficava "sem gabarito"). O programa conhecia "Clubhouse", "Clube" e "Casa de
  Campo", mas não "Club": por isso nenhum Clubhouse era conferido. A planilha geral é conferida de novo
  a cada vídeo que termina, então o Club da Falcons aparece lá como ACERTOU na próxima análise.
- **Mapa sem gabarito diz o que a planilha tem**: quando há jogos contra o mesmo time naqueles dias, o
  `gabarito.txt` lista os mapas da planilha e avisa se algum nome de mapa não é conhecido.
- **Times**: "HKKM" (título da live de 10/13) também é a HAKIKIMORI; ALX = AELIX.
- 25 lives de outubro e novembro entraram nos testes das lives conferidas: agora são 104 casos.

### Versão 0.13.8

- **Banner do round 1 lido depois do aviso do desativador** (SSG 8/30, SR 9/3, SSG 9/20). Com os
  recortes, a causa apareceu: logo antes do banner vinha um aviso comprido no meio de todas as telas
  ("ACTIVATED DEFUSER FOUND", "YOUR TEAM DROPPED THE DEFUSER"). A varredura tem 4 tentativas de OCR
  por tela em cada round, e o aviso gastava todas: o "LOST ROUND 1", segundos depois, ficava sem
  leitura. Agora o aviso comprido (15 letras ou mais; o banner tem no máximo 11) tem as tentativas
  dele, e as do banner ficam para o banner. Nos três recortes o banner é lido em 3 telas já na
  varredura. Vale para qualquer round, não só o 1. O W/L não muda: esses rounds já saíam certos
  pelo placar. Custa algumas leituras de OCR a mais perto do fim dos rounds.
- Um trecho real de 15 s da SSG 8/30 (o aviso e o banner) virou teste da varredura.

### Versão 0.13.7

- **Banner de espectador não vira mais round** (5F 9/28, Kafe; SSG 9/22 pt 1, Bank). O banner com
  o lado na frente ("ATTACKERS WON ROUND 10", "DEFENDERS WON ROUND 8") é o de quem assiste: vídeo
  de campeonato, replay, live de outro time na tela. No jogo de quem joga o banner é "WON/LOST ROUND
  N", e o de espectador nem diz se o nosso time ganhou. Agora ele é sempre ignorado (fica listado no
  relatório). Nas 59 lives conferidas com as leituras gravadas, nenhum banner assim era do jogo ao vivo.
  - 5F 9/28: o Kafe sai com os 12 rounds de 1:59:56 em diante (o "round 10" era o vídeo antigo).
  - SSG 9/22 pt 1: o Bank sai `WWWWWLWLWWWW`; o remake que voltou no "round 3" (= 9) agora é
    reconhecido, e os rounds 15 e 16 da live assistida saíram.
- **Jogo recriado sem o lobby no vídeo** (DZ 9/15, Villa). O jogo novo voltou no round 7 e o "LOST
  ROUND 4" dele não foi lido; os números 2, 3, 5, 6 viravam 8, 9, 10, 11 (11 rounds). Agora a
  distância entre os números lidos é mantida (8, 9, 11, 12), os placares do jogo novo são somados ao
  placar de antes, e o round 10 sai do placar (L). O mapa sai marcado com REMAKE.
- **Round 12 de novo logo depois do fim não cria mais mapa** (OL 9/7). 1 minuto depois do fim do
  Labs, sem lobby, os jogadores viam o vídeo da partida ("WON ROUND 12" em 3 telas): virava um
  "Mapa 4" com 11 "?" e um W.
- **Round 1 que está no vídeo não sai mais como "NOT IN THE VOD"** (SSG 9/20, Fortress; SR 9/3,
  Border). O banner do round 1 não foi lido, mas a tela "ROUND 2 / 0 | 1" foi, minutos depois do
  começo do vídeo: ela aparece ~11 s depois do banner, então o round 1 terminou no vídeo. A mesma
  regra corrigiu o SSG 8/30 (Villa, round 1: a tela "ROUND 2" em 5:03).
- **Nomes de adversário**: HKM = HAKIKIMORI. Título com a data só com espaço ("vs HKM 9 30", "vs
  SSG 9 30") dava "HKM 9 30"; e "vs M80 - 9/2" dava "M" (o "80 - 9" parecia uma data).
- 27 lives de setembro entraram nos testes das lives conferidas (as perfeitas e, com o resultado
  certo, 5F 9/28, SSG 9/22 pt 1, DZ 9/15, OL 9/7, SSG 9/20 e SR 9/3): agora são 79 casos.

### Versão 0.13.6

- **Gabarito voltou a ser conferido, com aviso quando a planilha some.** Nos vídeos de agosto a
  planilha de gabaritos não estava mais na Área de Trabalho, onde tinha sido escolhida (foi movida
  ou renomeada), e o erro só aparecia no `registro.txt`: por isso sumiram o ACERTOU/ERROU da aba
  e da planilha. Agora, ao começar a fila, o programa avisa e pergunta (escolher a planilha agora,
  analisar sem conferir ou não começar), e o quadro de cada vídeo mostra "Gabarito NÃO conferido"
  com o motivo. Ao escolher a planilha de novo em **Gabaritos > Escolher planilha...**, os vídeos
  que já terminaram são conferidos na hora (aba, `gabarito.txt` e planilhas).
- **Mapas na planilha na ordem do gabarito.** Com a planilha de gabaritos escolhida, os mapas da
  `planilha.xlsx` (e da planilha geral) saem na mesma ordem do gabarito, cada um com os seus
  rounds. O `rounds.csv` e o `resultado.txt` continuam na ordem do vídeo.
- **Linha preta grossa embaixo do último round de cada mapa** nas planilhas, para separar um mapa
  do outro.
- **Vídeo da própria partida assistido depois de sair não vira round** (SR 8/31, Fortress).
  Jogaram até o 11, desistiram do remake no lobby e depois assistiram ao vídeo da partida: o
  "ROUND 12" do vídeo virava o round 12. Um único banner depois do lobby, sem nenhuma tela
  "ROUND N" do jogo nem antes nem depois dele, agora é ignorado (fica no relatório). O Fortress
  sai com os 11 rounds.
- **Remake recriado com outro placar** (SSG 8/30, Border). Estava 9x2 no round 11, houve remake e
  o adversário recriou a partida como 3x0; o round jogado depois (o 12) se perdia e o mapa
  parava no 11. Agora, quando a tela "ROUND N" da partida nova mostra que o jogo voltou num
  número que cabe no que faltava, a partida continua do round seguinte: o Border sai com os 12
  rounds.
- **Análise mais rápida, com o mesmo resultado.** Medindo os vídeos de agosto (~3 h cada): o
  download leva ~9 min e a análise ~20 min por vídeo, com 2 análises ao mesmo tempo; a partir do
  3º vídeo, cada download espera uma análise terminar, então a análise é o que segura a fila. Na
  análise, o que mais pesa é o OCR, e a maior parte dele é o aviso "ENEMIES PLANTED THE DEFUSER /
  FIND AND DISABLE THE DEFUSER", que aparece no mesmo lugar do banner em 2 ou 3 telas ao mesmo
  tempo. Agora as telas do mesmo quadro são lidas juntas, por leitores de OCR auxiliares (2 por
  análise num PC de 12 núcleos): a varredura decide tudo igual, só não espera um OCR depois do
  outro. Nos testes, a varredura ficou ~15-20% mais rápida (com 4 núcleos); com 12 núcleos deve
  ganhar mais.
- 14 lives de agosto entraram nos testes das lives conferidas (as 12 perfeitas e, com o resultado
  certo, SR 8/31 e SSG 8/30): agora são 52 casos de lives conferidas.

### Versão 0.13.5

- **Último banner do mapa que dura uma fração de segundo agora é lido** (Arial 7/10, Kafe, round
  12). No último round só o ATM ficou na partida, e ele saiu logo depois do banner: o
  "WON ROUND 12" ficou só 8 quadros (0,13 s) na tela, e a tela saiu da grade. A varredura olha 2
  quadros por segundo e a segunda procura 1: não pegaram. Agora o trecho depois do último round
  de um mapa que não fechou (sem o banner do último round, ou terminando antes do total) é
  reanalisado com 12 quadros por segundo, e esse banner é lido (testado no recorte da live que
  você mandou: o Kafe sai com os 12 rounds, o 12 = W). Isso só acontece nesses mapas (em julho, 3
  de 17 vídeos) e custa por volta de 1 minuto a mais em cada um.

### Versão 0.13.4

- **Round 13 depois do fim não cria mais mapa** (SSG 7/31). Depois do round 12 do Labs, um
  jogador demorou para sair e "ganhou" o round 13 sozinho: virava um "Mapa 3" com 1 round. Numa
  partida de 12, o round 13 logo depois do 12 agora é ignorado (fica listado no relatório).
- **Live/highlight aberto na tela de alguém não cria mais mapa** (Zakkilla 7/15: uma live da
  Twitch de R6 entre o Lair e o Border virava "Mapa 3" com `?????W`). Um mapa com só 1 ou 2
  banners, cada um visto numa tela só, e nenhum placar com o nome do mapa é ignorado.
- **Highlight antes do mapa não empurra mais a numeração** (CAG 7/5, Labs). Um highlight de
  Labs ("ATTACKERS WON ROUND 2", numa tela) antes do Labs começar virava o round 2, e o Labs
  real saía numerado do 3 em diante, com rounds trocados. Agora o banner de uma tela só,
  desmentido pelo "LOST ROUND 1" visto em 3 telas sem lobby no meio, é ignorado: o Labs sai
  com os 12 rounds dos banners (e os rounds 7 a 12 batem com o gabarito, inclusive o 12, que
  antes saía L).
- **Mapa que acaba perto do total, mas antes (ex.: 11 de 12), ganha uma segunda procura pelo
  último banner**, mesmo sem a tela do round seguinte: no fim, quando só um jogador fica na
  partida, o banner aparece numa tela só (e vale). Isso ainda não resolve a Arial 7/10 (Kafe,
  round 12): ali a segunda procura já tinha passado pelo trecho e não achou o banner, mesmo o
  leitor lendo "WON ROUND 12" no print das 49:15. Falta descobrir por quê.
- **Vídeo com erro não some mais da lista.** Ele ganha um quadro nos resultados com o erro, e
  o log da fila agora fica também em `registro.txt`, na pasta de resultados (mande junto se
  um vídeo der erro).
- 16 lives de julho entraram nos testes das lives conferidas (com as leituras reais): agora são
  37 lives conferidas.

### Versão 0.13.3

- **Round que está no vídeo não sai mais como "NOT IN THE VOD"** (SR 6/30, Bank). O vídeo
  começa no round 1, mas o banner "LOST ROUND 1" (3:32) não foi lido; o resultado (L) veio do
  placar, e o programa supôs que o round 1 era de antes da gravação. Agora, se um placar lido no
  vídeo mostra o round ainda por jogar (o TAB 0-0 em 3:24), o round está no vídeo: a observação
  fica "banner não encontrado no vídeo" e não aparece NOT IN THE VOD na planilha.
- **Segunda procura pelo banner que faltou.** Round decidido só pelo placar (sem banner) ganha
  uma procura curta no minuto antes da tela "ROUND N+1", onde o banner dele costuma estar.
- Os testes das lives conferidas agora cobram também quais rounds são NOT IN THE VOD. A SR 6/30
  entrou com as leituras reais (com o remake do Fortress), cobrando o Bank sem NOT IN THE VOD.

### Versão 0.13.2

- **Time com letras soltas depois no título.** O título "x 5f dbnhdbhcbhb" não achava o
  gabarito da Five Fears: o adversário saía "5f dbnhdbhcbhb". Agora, se o nome não é de um time
  da lista mas começa com um ("5f ..."), vale o time da lista. Se a palavra seguinte for de outro
  time do mesmo clube ("TL ACADEMY"), o nome fica como está. Vale também para os vídeos já
  analisados, na planilha geral.
- **DarkZero Academy aparece como "DARKZERO AC"** nas planilhas (DZ AC, DZ ACAD, DarkZero
  Academy e DarkZero AC continuam sendo reconhecidos), também nos vídeos já analisados.
- A live "x 5f" (6/7) entrou nos testes das lives conferidas.

### Versão 0.13.1

- **Highlight assistido no lobby não vira mais round** (5F 6/8, Lair). Antes de o Lair começar,
  um jogador assistia a um highlight com "WON ROUND 5" (lido em 3 telas do highlight) e o
  programa achou que 5 rounds já tinham sido jogados: o Lair ficou com 17 rounds e um remake que
  não existiu. Agora, quando o primeiro banner depois do lobby não é do round 1, o programa olha
  se o lobby ainda estava na tela (em outra POV) junto com o banner. Se estava, o banner é
  ignorado (aparece no relatório como ignorado) e o Lair sai com os 12 rounds certos.
- **As lives conferidas viram teste.** A pasta de cada vídeo ganha o `leituras.json.gz`: tudo
  o que a análise leu (banners, placares, lobby). Quando você conferir uma live e mandar a pasta
  zipada, ela entra nos testes com as leituras reais, e toda versão nova tem que continuar
  acertando. As 18 lives que você já tinha conferido (junho e 6/8) entraram nos testes a partir
  do `rounds.csv` delas: 48 mapas, 573 rounds.

### Versão 0.13.0

- **Fila mais rápida: dois vídeos analisados ao mesmo tempo** (em PC com 6 núcleos ou mais).
  Uma análise sozinha deixa boa parte do processador parada; com duas juntas a fila termina
  ~1,5-2x antes. O resultado de cada vídeo não muda: cada análise tem o seu leitor de OCR e um
  teste exige que duas análises juntas saiam idênticas à análise sozinha.
  - No log, cada linha leva o número do vídeo na fila (`[3] varredura 45%`), porque as linhas
    dos dois vídeos (e do download do próximo) se misturam.
  - A barra de baixo mostra os dois: "Analisando 2 vídeos de 27: vídeo 3 45%, vídeo 4 12%".
  - No disco ficam até 3 vídeos baixados (2 em análise + o próximo, que já vai baixando).
  - Em PC com menos de 6 núcleos continua um vídeo por vez.
- Vídeo que já estava baixado não mostra mais "100% (0 de 4920 MB)" no log.

### Versão 0.12.4

- **Mais abreviações de times:** CAG = CYCLOPS e DZ ACAD = DARKZERO ACADEMY (o gabarito com
  "Cyclops" e "DarkZero AC" agora é encontrado). Os vídeos já analisados são conferidos de novo
  na planilha geral.

### Versão 0.12.3

- **Remake só da 2ª metade com o placar recriado errado** (SR 6/30, Fortress). Depois de 9
  rounds o time saiu, e o jogo novo voltou direto no "ROUND 4" (= round 10), mas o adversário
  recriou a partida com 1-2 em vez de 2-1. O programa não reconheceu o remake da 2ª metade
  e somou os 3 rounds recriados como rounds novos: o mapa ficou com 15 rounds. Agora o jogo
  novo voltando direto no round seguinte aos já jogados basta para reconhecer o remake, e o
  mapa sai com os 12 rounds certos.
- **Na divergência valem os rounds analisados.** Se o placar recriado num remake não bate com
  os rounds já analisados, o programa fica com os analisados e usa o placar do jogo recriado só
  pela diferença a partir do placar certo. Vale também para o remake em que o round recomeça
  com o placar recriado. O round do remake ganha uma observação com os dois placares.

### Versão 0.12.2

- **Abreviações dos times.** O programa conhece as abreviações usadas nos títulos das lives:
  SR = SHOPIFY; 4F, FF e 4FUN = PACKER; 5F = FIVE FEARS; C9 = CLOUD9; WC = WILDCARD;
  FLC = FALCONS; TL = TEAM LIQUID; DZ = DARKZERO; DZ AC = DARKZERO ACADEMY (ou DarkZero AC);
  OL = OUTLAST; FX = FLUXO.
  - Na conferência com o gabarito, tanto faz a planilha ter a abreviação ou o nome: "SR 6/22"
    acha o gabarito do "SHOPIFY". Um time da lista nunca pega o gabarito de outro ("DZ" não
    usa o da DarkZero Academy, mesmo no mesmo dia e mapa).
  - Na coluna **Adversário** das planilhas sai o nome completo ("SHOPIFY" em vez de "SR"),
    também para os vídeos já analisados, na planilha geral.

### Versão 0.12.1

- **Andamento do download corrigido.** Em alguns vídeos a linha da fila ficava parada em
  "Baixando 100%" (log "100% de 0 MB") logo no começo, embora o download continuasse: o
  YouTube ainda não tinha informado o tamanho do vídeo. Agora a porcentagem vem dos pedaços
  já baixados e, enquanto o tamanho não é conhecido, aparecem os MB baixados
  ("Baixando 850 MB"). O log mostra também a velocidade, é atualizado pelo menos a cada 30 s
  e mostra quando o YouTube recusa um pedaço e o programa tenta de novo.
- **Download parado não trava mais a fila.** Se o download ficar 5 minutos sem receber nada,
  ele é interrompido e tentado de novo do jeito simples (a linha mostra "Baixando de novo").
  Se parar de novo, o vídeo fica com erro e a fila segue para o próximo.

### Versão 0.12.0

- **Placar final da partida.** Na última linha de cada partida, a coluna **Placar final** mostra o
  resultado na visão do seu time: vitórias x derrotas ("5x7" = perdeu de 7 a 5). Se sobrou round
  com "?", aparece junto ("6x5 (1 ?)").
- **Nova ordem das colunas**, com as 5 primeiras na mesma ordem da sua planilha de gabaritos
  (Team Name, Round Number, Mapa, W OR L, Date), para colar uma junto da outra: **Adversário |
  Round | Mapa | Resultado | Data | Placar final | Observação | Gabarito**. A planilha geral lê
  as planilhas de todas as versões anteriores e monta tudo nessa ordem, com o placar final também
  dos vídeos antigos.

### Versão 0.11.0

- **Planilhas com 7 colunas.** A coluna Resultado (C) fica só com a letra. "NOT IN THE VOD" e
  "REMAKE" (o round em que a partida recriada começou) vão para a nova coluna **Observação** (F).
  A nova coluna **Gabarito** (G) diz, round a round, se o programa ACERTOU (verde) ou ERROU
  (vermelho), quando o gabarito tem aquele round. Vale para a planilha de cada vídeo, para a
  planilha geral e para os botões de copiar.
- **Vídeos antigos também.** A planilha geral lê as planilhas das versões anteriores (com o
  "NOT IN THE VOD" junto da letra) e separa a observação. Com a planilha de gabaritos escolhida,
  ela confere a coluna Gabarito de todos os vídeos, até os já analisados. O REMAKE só aparece nos
  vídeos analisados a partir desta versão.

### Versão 0.10.0

- **Modo escuro.** Botão no alto da janela, ao lado de "Verificar atualização": a lua deixa a
  janela escura, o sol volta para o modo claro. O programa lembra a escolha na próxima vez que
  abrir. No Windows 10/11 a barra de título também fica escura.

### Versão 0.9.9

- **Caixinha "Japão" em cada vídeo da fila.** Marque nas lives jogadas no Japão: a data do
  vídeo (para o gabarito e as planilhas) passa a ser o dia no horário do Japão, já que essas
  lives começam antes da meia-noite daqui e terminam depois. Sem marcar, nada muda.

### Versão 0.9.8

- **Gabarito só do mesmo adversário.** O "SESH 6/16" deu ERROU em tudo porque foi comparado com o
  gabarito de outro time (C9, no dia 16). Agora o adversário do título tem que bater com o da
  planilha (nome ou iniciais): gabarito de outro time nunca é usado; sem gabarito do adversário,
  o mapa fica sem marca (e o motivo vai para o gabarito.txt).
- **Data = data de publicação da live**, não a do título (que às vezes vem errada). Vale também
  para a coluna Data das planilhas.

### Versão 0.9.7

- **Nome do conjunto.** Em cima da fila, "Nome do conjunto" (ex.: julho): os resultados de todos os
  vídeos da fila ficam juntos em `resultados\julho\`, com a planilha geral do conjunto (por data).
  Nome repetido não é aceito (nem com maiúsculas diferentes); o nome fica reservado assim que a
  fila começa. A planilha geral em `resultados\` junta todos os conjuntos.
- **O PC não entra em suspensão no meio da fila.** Enquanto a fila roda, o programa avisa o Windows
  que está trabalhando (como um player de vídeo faz), então a suspensão automática por inatividade
  não acontece; a tela ainda pode apagar, sem atrapalhar. Quando a fila termina, tudo volta ao
  normal. Suspender de propósito (menu Iniciar, fechar a tampa do notebook) ainda para tudo.

### Versão 0.9.6

- **Planilha geral, por data.** Além da planilha de cada vídeo, a pasta de resultados tem um
  `planilha_geral.xlsx` com todos os vídeos já analisados, da data mais antiga para a mais nova
  (mesmas 5 colunas). Ela é refeita a cada vídeo que termina. Na janela, em "Resultados": "Abrir
  planilha geral" e "Copiar planilha geral".
- **Fila com muitos vídeos não esconde mais o resto da janela.** Com uma planilha de links grande, a
  tabela da fila crescia e empurrava as opções, o botão "Analisar fila", os gabaritos e os
  resultados para fora da tela. Agora a fila mostra até ~8 vídeos e ganha barra de rolagem (a roda
  do mouse rola a fila ou os resultados, o que estiver embaixo do mouse).

### Versão 0.9.5

- **Conferir com a planilha de gabaritos.** Na janela, "Gabaritos > Escolher planilha..." (o modelo
  Team Name | Round Number | Mapa | W OR L | Date, um round por linha). Depois de cada vídeo, o
  programa procura a mesma partida (mesma data e mesmo mapa; o adversário desempata, e "C9" acha
  "Cloud9") e mostra **ACERTOU** em verde ou **ERROU** em vermelho antes de cada mapa. Clique em
  ERROU para ver os rounds diferentes; eles também ficam no `gabarito.txt` da pasta do vídeo.
  Rounds em branco no gabarito não são conferidos. A planilha só é usada para conferir, depois da
  análise: ela não entra na análise e não muda nada no resultado.
- **Data da partida certa à noite.** A data vinha do horário da live em UTC (live depois das 21h de
  Brasília caía no dia seguinte). Agora usa o fuso do seu PC e a data do título ("C9 6/16").

### Versão 0.9.4

- **O ícone da área de trabalho não sai mais do lugar ao atualizar.** O instalador recriava o atalho
  a cada atualização, e o Windows o jogava para o canto esquerdo. Agora a atualização não mexe no
  atalho (ele continua funcionando, aponta para o mesmo programa). Vale a partir desta atualização.

### Versão 0.9.3

- **Importar planilha com os links.** Botão "Importar planilha..." embaixo da fila: escolha uma
  planilha com um link de vídeo por linha (Excel .xlsx, Google Sheets baixado como .xlsx ou .csv,
  .ods, .csv, .txt). Lê o texto das células e também o link "por trás" do texto (hiperlink).
- **Resultado em planilha.** Cada vídeo gera um `planilha.xlsx` com Round | Mapa | Resultado |
  Adversário | Data, uma linha por round (2 mapas de 12 rounds = 24 linhas). O adversário sai do
  título da live ("SR 6/22" → SR, "11 - 4 - CAG" → CAG, "vs WC - 7/30" → WC) e a data é a do vídeo
  no YouTube, no padrão internacional (AAAA-MM-DD). Na janela, cada vídeo tem "Abrir planilha" e "Copiar tudo (5 colunas)" (cola direto
  no Excel / Google Sheets).
- **Sem vídeo repetido.** Links do mesmo vídeo com horário diferente (`?si=...&t=3064` e
  `?si=...&t=6505`) contam como um vídeo só: na planilha, entra uma vez; digitado na fila de novo,
  a linha fica "Repetido (= linha N)" e não é analisada duas vezes.

### Versão 0.9.2

- **"NOT IN THE VOD" só onde é verdade.** Round sem banner no começo de um mapa só é marcado como
  antes da gravação no primeiro mapa do vídeo (e se o lobby não apareceu antes dele). No "SR 6/22"
  o round 1 do Fortress estava marcado, mas o Fortress veio depois do Covil: o round está no vídeo.
- **Análise mais rápida nas lives com quadro-chave a cada 5 s** (as de vocês): o ffmpeg decodifica
  bem mais à frente da análise (antes parava a cada ~4 s de vídeo esperando a leitura de texto) e
  usa até 6 núcleos. Os quadros analisados são os mesmos: resultado idêntico ao da 0.9.1, conferido
  nos vídeos de teste nesse modo.

### Versão 0.9.1

- **Mais rápido, com resultado idêntico ao da 0.8.5.**
  - Download em 4 pedaços ao mesmo tempo (o YouTube limita a velocidade de cada conexão). Se esse
    modo falhar, o programa baixa do jeito de antes, sozinho. O arquivo baixado é o mesmo.
  - Na fila, o próximo vídeo já vai baixando enquanto o atual é analisado.
  - A análise faz as mesmas contas mais rápido (filtro dos banners 3,7x mais rápido; o vídeo é
    decodificado enquanto a análise trabalha). Nenhuma decisão muda: conferido rodando a 0.8.5 e
    esta versão nos mesmos vídeos de teste, com todos os arquivos de resultado iguais.
  - A 0.9.0 também pulava algumas leituras repetidas; isso foi tirado porque não dava para
    garantir resultado idêntico.
  - O `resultado.txt` mostra no fim quanto tempo levou cada etapa (download, varredura, lobby,
    reanálise).

### Versão 0.8.5

- **Remake só da 2ª metade.** Depois da troca de lado (round 6), o jogo recriado costuma refazer
  só a 2ª metade: no "vs WC - 7/30" o Kafe parou no começo do round 9, voltou 1-1 (rounds 7 e 8
  refeitos) e o round 3 do jogo novo era o round 9. Antes o programa achava que era a mesma partida
  separada por engano e perdia os rounds 9 a 12; agora eles entram como rounds 9-12, com REMAKE
  marcado e o lobby no relatório.
- **Placar depois do lobby é da partida seguinte.** A tela "ROUND 3 / 1 | 1" do jogo recriado
  aparece antes do primeiro banner dele e era usada na partida antiga: no Kafe isso trocou os
  rounds 2 e 3 (o banner estava certo). Agora o que aparece depois de um lobby vale só para o
  jogo recriado ou o mapa novo.

### Versão 0.8.4

- **Replay/highlight na tela não vira round.** Quando um jogador assiste a um highlight (até do
  mesmo jogo), os banners dele eram contados: no "vs WC - 7/30" isso criou um "Mapa 3" que não
  existe e um REMAKE falso no Border. Agora banner de outro round a menos de 1 minuto de outro
  banner, visto numa tela só, é ignorado (ao vivo isso é impossível), e round "jogado de novo"
  numa tela só, quando o original apareceu em várias, não é remake. Os ignorados aparecem no
  relatório, em "Descartados".

### Versão 0.8.3

- **Imagem do lobby com a legenda certa.** No relatório, o lobby antes do primeiro round de um mapa
  aparece como "partida criada" e o do meio do mapa como "REMAKE (partida recriada)".

### Versão 0.8.2

- **REMAKE falso (de novo) corrigido.** Algumas telas entre rounds ainda eram lidas como banner
  quando apareciam numa tela só, no meio da animação; agora a posição do "ROUND N" (mais alto
  que no banner) já basta para reconhecê-las. O detector de lobby ficou bem mais exigente: precisa
  do arranjo do lobby (BACK, CUSTOM GAME, os dois times) e de vê-lo em dois momentos; o relatório
  mostra a imagem de cada lobby encontrado.
- **Remake sem round falso.** A mesma tela "ROUND N" com o mesmo placar aparecendo de novo depois
  do lobby marca o remake (o round N recomeçou).
- **Último round do mapa.** Se a tela do round seguinte aparece depois do último round encontrado,
  o programa procura de novo o banner que escapou.

### Versão 0.8.1

- **Corrige o REMAKE falso em quase todo round.** Em algumas lives a tela entre rounds
  ("ROUND 6 / YOUR TEAM 2 | 3 ENEMY TEAM") aparece sem o texto grande "NO BAN PHASE" (ou com ele
  escondido atrás do placar), e ela era lida como banner de resultado: cada round aparecia duas
  vezes e o programa achava que a partida tinha sido recriada. Agora essa tela é reconhecida pela
  linha "YOUR TEAM … ENEMY TEAM" embaixo do "ROUND N" e serve só para ler o placar (inclusive
  quando o número do inimigo fica num quadro claro).
- **"NOT IN THE VOD".** Rounds jogados antes de a gravação começar (ex.: o vídeo começa com 0-3)
  saem com a letra decidida pelo placar e, do lado, "NOT IN THE VOD" (ex.: "L NOT IN THE VOD"),
  no "Copiar", no mapaN.txt e no resultado.txt. Na janela eles aparecem com "*".
- **Menos REMAKE falso.** Remake (e partida nova) agora exige a tela de lobby no vídeo entre os
  rounds. Onde a numeração volta para trás, o programa procura o lobby só naquele trecho; se ele
  não aparece, foi número de round mal lido (ex.: "ROUND 11" lido como "ROUND 1"): o round é
  renumerado, sem marcar remake e sem descartar nada. O relatório mostra em que ponto do vídeo o
  lobby apareceu.

## Como instalar

1. Baixe o arquivo **R6Rounds-Setup-….exe** abaixo, em "Assets".
2. Abra o arquivo. Se o Windows mostrar "O Windows protegeu o computador", clique em
   **Mais informações → Executar assim mesmo** (o instalador não é assinado digitalmente).
3. Siga o instalador. Não precisa instalar Python nem mais nada: vem tudo junto.
4. Abra o **R6 Rounds** pelo menu Iniciar ou pelo atalho na área de trabalho.

## Como usar

Cole o link da live (grade do Discord ou POV de um jogador), escolha o navegador se o vídeo
for privado e clique em **Analisar**. No fim, use **Copiar** em cada partida e cole na planilha.
