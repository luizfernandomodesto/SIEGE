# R6 Rounds: W/L de cada round a partir do VOD

Ferramenta para analistas de Rainbow Six Siege: recebe o link de uma live/VOD
no YouTube (público, não listado ou **privado com a sua conta**) ou um arquivo
de vídeo e devolve, para cada partida, uma letra por linha:

```
W
L
L
L
L
L
W
W
L
L
W
W
```

O resultado já sai separado por partida (com o nome do mapa), pronto para colar
na coluna da planilha.

Foi feita para a live com a **grade do Discord** (até 5 telas dos jogadores,
às vezes menos, e normalmente várias partidas no mesmo link), mas também
funciona com o vídeo de um POV só.

## Como funciona

No fim de cada round o jogo mostra no centro da tela:

```
      YOUR TEAM                         YOUR TEAM
     WON ROUND 1                      LOST ROUND 11
  ENEMIES ELIMINATED          YOUR TEAM HAS BEEN ELIMINATED
```

O cabeçalho é **"YOUR TEAM" nos dois casos**, sempre na cor do próprio time:
quem decide é **WON** ou **LOST**. O brilho colorido atrás do texto tem a cor
de quem venceu.

Depois de cada round aparece o placar, que diz sozinho a que round pertence
(nós + eles = rounds jogados):

```
YOUR TEAM    6
ENEMY TEAM   5      (+ nome do mapa: VILLA)
```

1. Baixa só a trilha de vídeo (sem áudio) em 1080p: a janela, sempre, desde a 0.17.40; na linha de comando o
   padrão é 720 (1080 com os kills). ~1,4 GB para 1h40 de live em 720p, o dobro em 1080p.
2. **Acha as telas da grade sozinho** (fundo preto do Discord) e refaz isso a
   cada poucos segundos, porque gente entra e sai da call. Nome de jogador que a
   live escreve em letras grandes por cima da grade, atravessando o vão entre
   duas telas, não esconde mais essas telas (5F 10/28, mapa 3).
3. Olha 2 quadros por segundo de cada tela com um filtro rápido que procura a
   linha de letras brancas grandes do banner. Só esses quadros passam pelo OCR
   (RapidOCR, roda na CPU).
4. Lê o número do round e o verbo (WON/LOST) em cada tela. **Cada tela vota uma
   vez**; quando 3 telas concordam, para de ler aquele round (economiza tempo).
   Se o verbo estiver encoberto, usa o motivo ("ENEMIES ELIMINATED" = vitória,
   "YOUR TEAM HAS BEEN ELIMINATED" = derrota) e, em último caso, a cor do brilho
   comparada com outros rounds da mesma tela.
5. **Confere tudo pelo placar**: o placar que aparece depois do round e o da
   tela entre rounds ("ROUND 6 / YOUR TEAM 4 | 1 ENEMY TEAM / NO BAN PHASE",
   ou "ROLE SWAP"; às vezes sem esse texto grande), que **não** é contada como
   round: ela é reconhecida pela linha "YOUR TEAM a | b ENEMY TEAM" embaixo do
   "ROUND N", e nenhum banner de resultado tem isso. O placar diz de que lado
   o ponto foi somado: se o banner ficou em dúvida, ou nem apareceu, o placar decide.
   Se banner e placar discordam, o round vai para "Conferir".
6. Separa as partidas (o round volta para 1; uma partida tem no máximo 12
   rounds; na linha de comando, `--max-rounds`), lê o nome do mapa no placar e,
   se ainda faltar algum round, reanalisa só aquele trecho. O que mesmo assim
   não for resolvido aparece como `?` e entra na lista de "Conferir manualmente".
7. **Bans.** Com os rounds montados, volta à escolha de operador (do 10º ao 75º
   segundo depois de cada banner) e lê os ícones dos operadores banidos que
   ficam no HUD, ao lado do placar: a fileira de cima é sempre o **nosso** time
   e a de baixo o adversário; o bloco 2x2 são os bans dos rounds 1 e 7 (o da
   esquerda é o primeiro), a coluna da direita o dos rounds 4 e 10. Cada tela
   com o HUD inteiro vota quadro a quadro, ícone por ícone, contra os 78 ícones
   de operador e os de "sem ban" (espada no ataque, torre na defesa, sai `-`).
   O 3º ban de cada tempo só é lido nas escolhas dos rounds 4-6 e 10-12 (antes
   dele, a vaga ainda está vazia). Quem defendeu primeiro sai dos próprios
   ícones (a fileira de cima tem atacantes quando nós defendemos). O que não
   apareceu no vídeo fica `?`, e também o ban com menos de 3 leituras a favor
   (uma leitura solta pode confundir ícones parecidos, como YIN e ZOF).
   Para assim que as leituras concordam (em geral
   uma escolha de operador por tempo basta); 3 escolhas seguidas sem nenhum
   HUD legível encerram aquele tempo. Os bans não mudam nenhum W/L: são lidos depois.
   Só telas com o HUD em tamanho normal são lidas (jogador com a área de
   exibição reduzida fica de fora). **Numa live de uma tela só** (o jogo na tela
   toda), a área reduzida é lida: quando o HUD não dá leitura na tela inteira, o
   programa recorta o centro (91,5% da largura e 75% da altura), estica de volta
   e procura de novo. Em 8 dos 9 vídeos de uma tela só de dezembro (7 lives) o
   jogo está assim, e nenhum ícone de ban era lido (105 escolhas de operador, 0
   leituras): só saíam os bans da tela de revelação, e os outros ficavam "?" (58
   de 252). Nas fotos gravadas dos 9 vídeos, com o recorte os bans batem com o
   gabarito em 20 de 21 mapas (251 de 252 bans; antes, 8 mapas e 188 bans). Para
   valer, a live precisa ser analisada de novo (as leituras antigas não têm
   nenhum ícone gravado). Lives em 1080p têm as telas reduzidas
   para o tamanho das de 720p antes da leitura. O bloco de bans aparece em
   dois tamanhos (o das lives de novembro e um maior, com as colunas mais
   afastadas, o das lives de junho): cada tela é lida nos dois e vale o que
   ficar mais parecido. Ícones que o emblema confunde com outro (ACE/SLE,
   THE/BLI, ECH/ROO, CAS/LES, VAL/ORY, CLA/JAG, BLI/THE, DOK/YIN, PUL/ROO, CAP/GRIM, THA/YIN...) também têm um molde
   tirado do próprio HUD; o molde feito só com telas de um tamanho do bloco só vale nesse
   tamanho, menos os de DOK e THO (feitos com lives de junho, acertam também nas de agosto).
   O HUD é procurado com uma referência tirada de uma live de novembro; nas de
   junho, uma segunda referência (média de telas de junho) dá a nota no mesmo
   lugar, com mínimo um pouco mais alto (0,65 em vez de 0,60).
   **Tela de revelação do ban** ("THERMITE ⊘ NO BAN", o nome em letras grandes
   logo depois da fase de ban dos rounds 1, 4, 7 e 10; à esquerda o nosso ban, à
   direita o deles): é procurada durante a varredura principal (nenhum quadro a
   mais) e lida com OCR. Só vale com os dois lados reconhecidos (nome de operador
   ou "NO BAN", um atacante e um defensor) e lida em pelo menos 2 quadros/telas;
   aí **o nome revelado ganha dos ícones na vaga, por mais leituras que eles
   tenham**, e ela também decide de que lado cada time baniu. A fase sai do banner de antes (a revelação que vem
   logo depois do banner do round 3 é a do round 4; depois de uma pausa, ela vale
   até 5:30 antes do fim do round da fase). No round 1 e no 7 (2 bans de
   cada time) os dois nomes revelados ficam nas 2 primeiras vagas, na ordem dos
   ícones (cada leitura da revelação vale 10 deles nessa conta) ou, se eles não
   mostram, na ordem em que foram revelados (nesses rounds
   o jogo revela um ban de cada time por vez: duas telas seguidas). Os ícones com os
   mesmos 2 operadores trocados não mudam a ordem da revelação (veja "Sala refeita sem
   aparecer no vídeo", mais abaixo). Num mapa com
   remake em que o jogo novo conta os rounds de outro jeito (o round 8 da partida é o
   round 2 dele), o jogo novo refaz as fases de ban com a numeração dele. Nos ícones,
   daquele tempo em diante só os das escolhas de operador do jogo novo dizem quem foi
   banido, se elas foram lidas. Na revelação: a da fase de ban do começo do
   jogo novo (entre o último banner antes do remake e o 1º do jogo novo) não dá para
   pôr numa fase da partida e não conta; a de antes do remake naquele tempo só conta se
   a do jogo novo não apareceu (aí o jogo novo repetiu os bans: DZ ACAD 7/13 Chalet,
   WC 7/30 Kafe; quando ela aparece, pode ter outros: SSG 8/30 Villa); e as seguintes
   do jogo novo caem na fase certa da partida (o round 4 dele é o 10 da partida) e contam.
   Recriada com o placar (o jogo novo segue a numeração), só não conta a revelação
   entre o banner de antes e o do round refeito. **Ordem dos bans na sala recriada:** quem
   recria a sala com o placar de antes põe os bans à mão, os mesmos operadores, mas às vezes
   em outra ordem. A regra, decidida pelo analista em 23/12:
   - os mesmos operadores, em outra ordem: vale a ordem da **sala inicial** (C9 5/29 Fortress:
     SNA, GLA, MON antes da queda e MON, SNA, GLA na sala nova; sai SNA, GLA, MON);
   - operador diferente: vale a sala nova;
   - a ordem da sala inicial não apareceu no vídeo: vale a da sala nova.

   A ordem inicial é a da tela de revelação, que é o próprio ban sendo feito. Os ícones do HUD só a
   dizem quando os 2 bans do round 1 (ou do 7) não apareceram nela: a sala pode ter sido refeita antes
   do round 2 sem o lobby aparecer no vídeo (SSG 5/26 Chalet: GRIM e SNA na revelação do round 1, SNA e
   GRIM nos ícones dos rounds 2 a 5 e GRIM e SNA de novo na sala do round 5; sai GRIM, SNA, LIO).
   Com um só dos 2 bans na revelação, não dá para saber se ele foi o 1º ou o 2º: a vaga dele sai dos
   ícones da sala inicial e, se eles não foram lidos, vale a ordem da sala nova.
   Nas lives de treino a ordem dos mesmos operadores mudou em 10 mapas, e nos 10 a planilha tinha a da sala
   nova (num deles, o WC 5/22 Clubhouse, o programa já dava a inicial, porque não leu a sala do round 6).

   É conferido por tempo do mapa e por time, e vale também para o jogo novo que recomeçou do
   round 1. Quando a sala inicial caiu antes do 3º ban, ou só parte dela foi lida, bastam
   2 bans na ordem: na sala posta à mão o outro é o que sobra; na que refez a fase de bans,
   só se os 2 primeiros forem os mesmos (SSG 8/30 Villa: SNA e ACE antes, SNA e HIB no jogo
   novo: outros operadores, vale a nova). Até a 0.17.52 valia sempre a ordem da sala nova.
   Para isso o programa lê a escolha de operador das duas salas (em geral 5 a 15 s a mais de
   análise na live com sala recriada, até uns 40 s; nada nas outras), e o relatório avisa: "a sala
   foi recriada com os mesmos bans em outra ordem (...); vale a da sala inicial".

   **Sala refeita sem aparecer no vídeo:** a sala também pode ser refeita sem o lobby aparecer, e aí
   o programa não vê sala recriada nenhuma (5F 8/26 Kafe: a revelação do round 1 mostrou GRIM e depois
   SNAKE, o fim do round 1 só veio 7 minutos depois, sem lobby no meio, e os ícones mostram SNA, GRIM).
   A regra é a mesma, pela resposta do analista em 23/12 ("o certo é grim primeiro e depois snake"): se
   a revelação do round 1 (ou do 7) mostrou os 2 bans do time, um depois do outro, e os ícones mostram
   os mesmos 2 operadores trocados, vale a ordem da revelação (sai GRIM, SNA, ACE), e o relatório avisa:
   "os ícones mostram os mesmos bans da tela de revelação em outra ordem (...), e não se viu a sala
   ser recriada neste tempo; vale a ordem da revelação". Fica a ordem dos ícones, como antes, com operador
   diferente nos ícones (não dá para saber se é ícone mal lido ou sala refeita com outro ban), com um
   nome só na revelação (não dá para saber se ele foi o 1º ou o 2º) e sem revelação. Nas lives de
   treino, em todas as fileiras em que a revelação mostrou os 2 bans a ordem dela é a da planilha; os
   ícones com os mesmos 2 trocados, sem sala recriada à vista, só apareceram neste mapa. Não custa
   tempo de análise: usa só o que já foi lido.

   **Tela de revelação parada:** uma
   revelação de verdade fica no máximo uns 10 s numa tela; o mesmo par de nomes por
   mais de 20 s na mesma tela é a tela de alguém congelada (CAG 7/5 Border: "KAID |
   SOLID SNAKE" por 4 minutos), e esse par não conta naquela fase. Nomes curtos
   (IQ) são lidos com folga dos lados, e o "1"/"0" que o OCR às vezes vê no lugar
   de "I"/"O" vale como letra (WC 7/29: "10" era IQ). O
   `bans/leitura.txt` tem uma linha por revelação lida, e a pasta `bans/` uma
   foto de cada (e de até 6 telas que pareciam revelação mas não deram dois nomes).
8. **Kills e mortes** (caixinha "Ler kills e mortes" na janela; `--kills` na linha
   de comando). Com os rounds montados, lê o **kill feed** (as linhas "quem matou
   → quem morreu" no canto de cima à direita) de cada tela, dentro de cada round,
   e conta para cada jogador do nosso time (Atom, GMZ, Hotancold, Spiritz, Kason)
   quantas kills fez e se morreu. **Precisa da live em 1080p**: com a caixinha
   marcada o vídeo é baixado em 1080 (a janela baixa sempre em 1080; em 720 o texto
   do feed fica pequeno e borrado demais; reduzindo a Lair do Liquid 11/3 para
   720p, 41 de 60 kills saem certos em vez de 60). É uma passada própria a 2
   quadros por segundo, com todos os quadros decodificados, só dentro dos mapas:
   a análise demora bem mais (a 1 quadro por segundo já erra kills).
   Como funciona: em cada tela, mede onde fica o feed (borda direita e linha de
   baixo; o tamanho do HUD é de cada jogador; uma linha parada no lugar, de live
   congelada, não conta mais que uma linha de verdade) e escolhe, entre os moldes
   dos 5 nomes tirados da Lair do Liquid 11/3 (um jogo por jogador), o que melhor
   bate com as linhas já vistas naquela tela, entre os da escala que a posição do
   feed indica (3 escalas de HUD: passo entre as linhas de 8,7, 9,5 e 11 px; a
   posição do feed depende da escala); acompanha cada linha do
   feed enquanto ela sobe e dá nota a cada nome como vítima (encostado no ícone,
   à direita) e como quem matou (à esquerda), conferindo que é uma palavra inteira.
   O jogador que aparece como **YOU** na própria tela é achado por eliminação (o
   nome que quase não aparece naquela tela e aparece bastante nas outras). A
   mesma linha vista em várias telas é uma kill só; duas linhas iguais na mesma
   tela são duas (multikill); uma tela sozinha só vale com leitura bem nítida. A
   mesma linha lida com nomes diferentes em telas diferentes (as linhas que nascem
   juntas, sem nenhuma tela com duas delas) fica com o nome lido em mais telas.
   Quem morreu vale com nota 0,75; com 0,70 a 0,75 também vale, se o nome tiver
   folga para o 2º e aparecer em 2+ telas (em junho o texto sai menos nítido).
   **Consenso entre telas:** a mesma linha com o mesmo nome do time na frente em 3
   telas ou mais vale mesmo com notas mais baixas (0,60 como vítima, 0,58 como quem
   matou), se nenhum outro nome aparecer em tantas telas. Numa linha sem ninguém do
   time, o nome na frente muda de uma tela para outra. Em 17 lives de junho, o
   primeiro duelo foi de 421 para 441 certos em 528. No
   primeiro duelo, entre duas linhas que nascem quase juntas, vale a ordem nas telas
   que mostram as duas (a que nasceu antes, ou a de cima no mesmo quadro). Quando
   duas linhas entram juntas numa tela e a de cima (a mais velha) só foi lida nela,
   com nota a partir de 0,68, ela também entra nessa ordem; se for ela o primeiro
   duelo, a kill ou a morte dela conta. A linha que ficou só 1 s na tela não é o primeiro
   duelo do round que tem outra, a não ser que ela apareça no mesmo quadro em 3 telas ou
   mais, com o nome nítido em pelo menos uma (desde a 0.17.53).
   Linha com um nosso dos dois lados (teamkill) conta a morte, não a kill. A mesma
   nota como vítima e como quem matou, em 2 leituras ou mais da linha, é a mesma
   janela, no lugar de quem matou: aí vale quem matou. **Fogo amigo nosso
   (desde a 0.17.15):** a regra do analista é que o TK do nosso time como 1ª kill
   do round é o OPD de quem morreu pelo TK, e nunca kill de quem matou. Quando a
   linha "nosso [arma] nosso" é firme (os dois nomes com 0,75 ou mais em 2 telas,
   ou nítidos numa tela só), a mesma linha lida em outra tela como kill de quem
   matou (a vítima abaixo do mínimo, mas ainda na frente como vítima; ou qualquer
   kill dele, se nenhuma tela tem duas linhas juntas) também vira a morte da
   vítima: antes, a maioria entre as telas podia dar a kill e o OPK a quem matou.
   Abaixo disso não muda nada: na morte de um dos nossos, o nick do adversário que
   matou às vezes parece o molde de outro dos nossos (0,60 a 0,75; nas lives de
   treino em grade, 891 linhas assim, nenhuma firme). Com a sigla antiga de um dos
   dois (janela de transferências), o molde ".100T" não passa e a grade continua
   sem ver o fogo amigo (o aviso de jogador quase sem kill nem morte, abaixo). O
   fogo amigo deles não aparece nos moldes (não tem nome nosso): na grade ele não
   é visto. Cada
   kill vai para o round em que aconteceu (do fim do round anterior até o banner
   dele), menos nos primeiros 75 s depois do banner do round anterior (escolha de
   operador e preparação: o primeiro duelo de verdade mais cedo, em junho, veio 84 s
   depois do banner; até a 0.17.52, o round de mais de 7 min ficava sem essa pausa) ou
   30 s depois da tela de abertura. Com essas três regras, o
   primeiro duelo de junho foi de 441 para 468 certos em 528 (27 a mais, nenhum a
   menos). Round sem banner fica sem kills, e o seguinte também, se a tela de
   abertura dele não apareceu. Finalizar um derrubado aparece no feed com o nome
   de quem finalizou (o jogo dá a kill a quem derrubou): diferenças pequenas
   assim ficam. Conferido em duas lives de novembro/dezembro: Lair do Liquid
   11/3 (60 de 60 kills e 60 de 60 mortes) e Kafe do DZ 12/10 (58/60 e 60/60);
   as duas ficam em `tests/kills_reais` e nenhuma versão pode acertar menos. Junto
   delas, o Chalet do C9 6/29, o Consulate do SSG 6/16 parte 1 e o do M80 6/15
   (junho, gabarito só do primeiro duelo: 11, 11 e 11 de 12).
   Lives antigas (maio), com outro visual do feed e tags diferentes nos nomes
   (Kason.SSG, Hotancold.M80), ainda não saem certas. Não muda nenhum W/L nem ban.
   **Nick com outra tag:** os moldes dos nomes têm a tag (Atom.100T, GMZ.100T...).
   Se um jogador sai com no máximo 2 kills+mortes num mapa com 8+ rounds lidos
   (nas lives conferidas, o menor é 8), a janela avisa que os kills dele na
   planilha estão faltando: ou o nick dele no feed está diferente (confira na
   escolha de operadores), ou o feed não foi lido direito. As linhas do feed vão
   recortadas no `kills_linhas.npz`, para a leitura aprender o nick novo (sem esse
   aviso, o arquivo não é gravado nas lives em grade).
   **Nicks aprendidos pelas mortes (grade, desde a 0.17.43):** depois da decisão de
   sempre, cada morte nossa decidida (pelo feed ou pelos ícones da barra) rotula a
   linha nascida junto em cada tela; com 4 linhas ou mais de um jogador numa tela, o
   nick dele nessa live (com a tag que for: Kason.SSG, Hotancold.M80, borrado) vira um
   molde da tela, e quem matou por esse molde só é procurado logo antes da vítima. Essa
   leitura com os nicks aprendidos só completa a de sempre: a kill que ela acha sem
   nenhuma kill nossa a até 1,5 s (de quem estava vivo, sem passar de 5 no round) e a
   morte de quem ainda não tinha morrido. Nada do que a leitura de sempre decidiu sai.
   Ela vai para o `leituras.json.gz` ("leitura_rotulada"); as leituras antigas a ganham
   pelos recortes do `kills_linhas.npz`. **Desde a 0.17.44** ela também troca o nome de
   um evento da leitura de sempre, quando dá o mesmo tipo (kill ou morte) a até 1 s com
   outro nome, num evento só, e: não tem também o nome de antes nessa hora; em nenhuma
   tela a linha dela é outra linha (2 kills juntas); o nome novo tem nota 0,70 ou mais
   nas linhas dela e 0,08 de folga sobre o de antes; a morte tem o nick aprendido em
   alguma tela; quem matou estava vivo e a vítima nova ainda não tinha morrido.
   **O lado de cada linha pela cor (grade, desde a 0.17.44):** na tela com a cor do
   time medida (regra das cores, abaixo), a diferença entre a caixinha de quem matou e
   a da vítima, na direção do nosso time, dá o lado da linha: perto de +1, kill nossa;
   de -1, morte nossa; de 0, os dois do mesmo time (o adversário matando o adversário).
   Com ele, a kill da conta do round (lida numa tela só) e a morte que só a leitura
   com os nicks aprendidos deu podem ser o 1º duelo: muitas vezes elas são a 1ª linha
   do round com o nick mal lido nas outras telas. A kill só com a linha física na cor
   de kill nossa (mediana entre as telas de 0,5 para cima); a morte só na cor de morte
   nossa (-0,5 para baixo) e sem ícone de outro nosso apagando de 3 s antes até meio
   segundo depois dela. Se uma delas mais cedo ficou de fora, o 1º duelo fica o de
   antes. A kill que valeu pela linha física noutra tela também pode ser o 1º duelo.
   **A mensagem "Friendly Fire" das lives de maio (grade, desde a 0.17.45):** o molde
   geral das mensagens não pega a frase "Friendly Fire turned off until Action Phase"
   do desenho de maio (caixa escura atrás, nota 0,55-0,69), e ela virava kill e 1º duelo
   (FaZe 5/3 Chalet round 7, ainda na dronagem, quase 2 minutos antes da 1ª kill).
   Quando um tipo de mensagem tem poucos candidatos na live, o molde da live sai dos
   120 recortes de maior nota acima de 0,55, fora das linhas que já são outra mensagem
   (FaZe 5/3 +198 linhas, SSG 5/21 +128, Tryout 5/7 +104, todas a frase).
   **A mensagem que a tela não teve tempo de aprender (grade, desde a 0.17.53):** a tela que
   dura um round só (a grade muda de arrumação e volta) não repete as mensagens o bastante para
   ter o molde dela, e a frase passava como nick. No 5F 7/7 Bank round 1, "Friendly Fire turned
   off until Action Phase" virava kill e OPK do Kason, o round ia a 6 kills e a trava das 5
   tirava a do Hotancold, que era de verdade. Agora a kill ou a morte em que a rede (abaixo) leu
   todas as linhas e não vê nenhum nome nosso (tudo abaixo de 0,10) não conta; a linha em que
   os moldes leem dois dos nossos (fogo amigo) fica, porque mensagem só tem um nome. Nas kills de
   verdade do treino, a mais fraca dá 0,23; nas mensagens, no máximo 0,07. Em 2195 rounds de
   treino mudam 4, e nos 4 a linha era uma mensagem do jogo. A regra só vale para o jogador que a
   rede lê na live (3 linhas ou mais, com outra tela junto): se ele estiver com um nick novo, que
   ela não conhece, as kills e as mortes dele continuam contando pelos moldes e pelos nicks
   aprendidos.
   **Leitor de nomes por rede neural (grade, desde a 0.17.46):** uma rede pequena
   (`r6rounds/assets/leitor_linhas.onnx`, ONNX Runtime na CPU) lê a fileira inteira do
   feed e dá quem matou e a vítima (os 5 nomes nossos ou "outro"); treinada só com lives
   de treino e os rótulos que o programa já dava com segurança (nunca o gabarito, nenhuma
   live da prova cega). Ela entra na segunda leitura da tela quando dá bem mais leituras
   seguras que os moldes, e só fala com 0,70 na linha. O rótulo que só ela deu precisa de
   outra tela na mesma linha (o mesmo rótulo, ou a rede dando o nome ali com 0,40), e não
   vale na linha velha da mesma tela achada de novo, no relâmpago (vista 2 vezes), na
   linha que as telas olhando o feed não viram nascer, nem como kill de quem já morreu no
   round. Com 0,70 de "outro" como quem matou, ela tira o nome nosso dos moldes.
   **Telas atrasadas (desde a 0.17.46):** algumas telas chegam 2 a 4 s depois das outras,
   e a mesma kill nascia em dois grupos de telas. A kill igual a uma contada até 4 s
   antes, sem tela em comum, com as telas da contada olhando o feed sem linha nova sem
   rótulo ou com o mesmo rótulo na hora dela, e sem linha com o mesmo rótulo antes nas
   telas dela, é a mesma linha atrasada (volta a contar só no round que precisa dela).
   **Kill dupla (grade, desde a 0.17.47):** duas kills do mesmo jogador em menos de 1,5 s
   caem no mesmo grupo; contam duas se 2 telas ou mais mostram duas linhas dele vivas
   juntas, nascidas a 0,5 s ou mais uma da outra, fora a linha velha empurrada para a 2ª
   fileira no instante em que some outra da mesma tela. **Fogo amigo nosso (desde a
   0.17.47):** a kill com as duas caixinhas da mesma cor (lado abaixo de 0,25) em 2 telas
   ou mais, medidas na linha física com mais linhas do evento, não conta. **Fogo amigo
   sem a cor (grade, desde a 0.17.57):** sem a cor da linha (leituras de antes da 0.17.30,
   ou a linha empurrada logo para a 2ª fileira), decide a rede dos nomes nas 3 telas ou
   mais que mostram a mesma linha, se nenhuma lê a kill com certeza: com outro dos nossos
   como vítima (média de 0,45, 0,50 em 2 telas e 0,70 numa, e uma tela lendo os dois nomes
   na mesma linha), que não morre em outra linha nem mata depois, é a morte dele, e não
   kill; com a nota dividida entre dois dos nossos em quem matou (nenhuma tela com 0,50, e
   o 2º nome com metade ou mais da nota do 1º) e as telas lendo bem as outras linhas (0,80
   em 3 de cada 4 das 20 mais perto: com a imagem borrada a nota também se divide), é o
   adversário matando o adversário, e não é de ninguém (antes da nossa 1ª linha do round, sai
   o aviso para conferir). Vale também
   para a linha que nasce no banner ou logo depois dele. O evento que junta duas linhas, a do
   fogo amigo e uma kill do mesmo jogador logo depois, conta uma kill. **Pausa longa
   (desde a 0.17.47):** quando a tela de abertura do round vem bem depois do fim da pausa
   de 75 s, a janela do round começa nela. **Morte só pelo ícone, round perdido por
   eliminação (desde a 0.17.47):** a morte do evento que a rede lê como de quem só tem o
   ícone (0,50 com 0,25 de folga, 3 telas) troca de nome; a linha fora de eventos antes do
   1º evento, com a vítima ausente pela rede (0,40, 2 telas, vista 5 vezes, sem quem matou
   nosso), ordena o 1º duelo.
   **O feed é igual em todas as telas (desde a 0.17.48):** a rede passa a ler as linhas de
   todas as telas, e a mesma linha vista em outra tela confirma ou corrige. O nome em que os
   moldes têm pouca folga (0,15) vira o da rede quando a linha nítida de outra tela diz o
   mesmo; a tela borrada que lê o papel trocado (quem matou no lugar da vítima) perde para
   duas nítidas; a linha que só uma tela leu conta quando a rede tem certeza dos dois papéis
   (0,85 e 0,75) e não conta quando 3 telas olhando o feed não viram linha nova nenhuma. A
   linha que uma tela perde e acha de novo some junto com a velha das outras: é a mesma.
   **Fim do round (desde a 0.17.48):** a kill com linha nova em 3 telas até 1,5 s depois do
   banner conta, e a última do round que o feed mostra só por 1 s conta quando os moldes e a
   rede leem os dois quem matou. **Round sem banner (desde a 0.17.48):** o trecho entre dois
   banners é lido inteiro, e o round escondido acaba 10 s antes da tela de abertura do
   seguinte (ou na maior pausa do feed, de 80 s ou mais, quando ela não foi lida). Desde a 0.17.61 isso
   vale também para o round 1 (Weibo 31/10 Border: o navegador na frente das telas no fim dele fazia o programa
   pular os rounds 1 e 2 inteiros). O round 2 é lido, e o 1, sem o fim no vídeo, sai com kills "?" e as que
   apareceram no aviso; o 2 também sai "?" se uma parte da ação dele ficou tapada. **Quem sai
   do jogo (desde a 0.17.48):** "X has left the game" com o round valendo conta como morte do
   X, e nunca como 1º duelo.
   Desde a 0.17.60 a frase é procurada em 10 larguras, porque a imagem de um jogador pode vir esticada: assim ela
   vale com 2 telas (SSG 21/5 Labs round 3, o Hotancold, que saía vivo). Só vale para vídeo rodado de novo.
   **A mesma linha não conta duas vezes (desde a 0.17.48):** cada linha fica uns 5,5 s no feed.
   A que reaparece antes disso é a mesma (uma mensagem do jogo passou na frente, a tela
   piscou); a que nasce quando a anterior já viveu inteira é outra kill. Desde a 0.17.53, duas
   outras são a mesma: a que some junto com a linha inteira da kill contada, vista noutra tela em
   que nada de novo entrou; e a de uma kill que nas outras telas entrou no lugar de um aviso do
   jogo (a linha delas nasceu com o aviso, 1 s ou mais antes de o nome aparecer). Elas só voltam no
   round ganho em que falta uma kill, e, se uma tela mostra as duas ao mesmo tempo, são duas.
   **O fim de uma linha não é outra kill (desde a 0.17.60):** um aviso grande do jogo ("YOUR TEAM DROPPED THE
   DEFUSER") passa por cima do feed, e uma leitura vê só o começo da linha e a outra só o fim. O pedaço que some 5 s
   depois de a linha ter entrado, que nasce logo que a de antes acaba e que não empurra nada para cima é a mesma
   kill (Tryout 5/5, Chalet round 12 e Labs round 10). **A linha empurrada no fim do round (desde a 0.17.60):** duas
   linhas que entram com meio segundo entre elas são duas, também quando a segunda empurra a primeira para cima antes
   de o nome dela ser lido no lugar de sempre (WC 22/5 Labs round 4, TL 3/11 Villa round 10).
   **Mais de 5 kills (desde a 0.17.48):** o round que passa de 5 perde as kills com menos provas,
   até caber.
   Desde a 0.17.49 isso é uma trava no fim de todos os caminhos (grade, tela única, TAB, envio
   para a oficial): nenhum round sai com mais de 5 kills nossas, e o que perdeu uma leva aviso.
   **Duas kills na mesma linha (grade, desde a 0.17.53):** quando uma linha some e outra entra no
   lugar dela no mesmo instante, o rastreio vê uma linha só, mais comprida que uma vida (5,5 s). A
   rede lê também a segunda metade ("emendas_lidas" no `leituras.json.gz`; precisa dos recortes que
   existem desde a 0.17.48). A 2ª kill conta com 0,70 numa tela e 0,45 em 2, sem outra kill do mesmo
   jogador a até 4,5 s (nem a de outro dos nossos na mesma hora, lida só nas outras telas), por último
   no round e nunca como 1º duelo. **Morte na linha da própria kill
   (desde a 0.17.53):** a morte que só os nicks aprendidos leram não conta se metade das linhas dela
   (tela, hora e fileira) já é a kill do mesmo jogador.
   **As telas juntas (grade, desde a 0.17.53):** com a tela pequena (a lista de canais do Discord
   aberta, telas de uns 500 px) nenhuma tela lê o nome com certeza, mas a rede de todas aponta o mesmo.
   A linha que nasce em 3 telas ou mais na mesma hora vale quando a rede delas, junta (a média
   geométrica), dá um nome nosso com 0,45, bem na frente dos outros nossos e de "outro", e o adversário
   na outra ponta. Ela só entra se nenhum evento do round já tem essa linha (nem com outro dos nossos, visto
   a até 4 s só em outras telas, que podem estar atrasadas), e antes da kill da conta do round, que
   completava os 5 com o nome errado de uma tela só (CAG 11/4 Villa round 10).
   **Quem sai no último round (desde a 0.17.49):** no último round do mapa, quem estava vivo e
   saiu continua vivo; nos outros conta como morto. **Mortes deles sem kill nossa (desde a
   0.17.49, `r6rounds/feeddeles.py`):** fogo amigo, queda ou explosivo do outro time é achado
   no feed, entra na conta do round e o aviso diz a hora. **Round refeito no remake (desde a
   0.17.49):** o que acabou sem duelo porque o outro time saiu usa as kills do refeito; o que o
   placar prova que foi jogado de novo, também quando o original teve kill (desde a 0.17.53). A
   morte que só os ícones da barra deram não conta: o ícone de quem sai também apaga.
   **Round sem leitura do feed:** se nada nosso (nem kill, nem morte) foi lido no round e uma
   parte dele ficou sem leitura, ou o começo dele não está no vídeo, as kills saem "?" na
   planilha, nunca 0, e o aviso diz o trecho que faltou. O mesmo no round que acabou pela
   bomba ou pelo tempo: jogado até o fim sem nenhuma kill ou morte nossa, foi a leitura que
   falhou.
   **Grade que muda de tamanho (desde a 0.17.49):** as telas pequenas (até uns 450 px) também
   são lidas, e a kill que está na tela na hora da troca conta uma vez só.
   **Round quase sem leitura (desde a 0.17.53):** as kills também saem "?" no round com alguma
   linha nossa, mas com quase toda a ação sem tela lida (o aviso diz as kills que apareceram no
   resto), e no que não tem nenhuma linha do feed (a live de uma tela só). O Died só sai TRUE
   para quem se sabe que morreu. O round lido em que ninguém nosso matou continua com 0.
   **Bomb (desde a 0.17.48):** na defesa, a faixa embaixo dos cards da escolha de operador
   (vale a última escolha do time, vista em 2 leituras); no ataque, o aviso que aparece no
   meio de todas as telas quando alguém do time acha a bomb. O nome é comparado com os das 4
   bombs do mapa daquele round; sem folga entre a 1ª e a 2ª, não vale.
   **Bomb não achada (desde a 0.17.53):** sai "?", na defesa e no ataque, para você achar com o
   Ctrl+F. Vazia, só a do round que não está no vídeo e a da live analisada antes da 0.17.48.
   **O aviso que some num instante (desde a 0.17.53):** no Packer 8/19 Border round 7 (29:17) o
   "BOMBS FOUND" ficou menos de meio segundo. Duas telas com a mesma bomb ao mesmo tempo já bastam,
   mesmo num quadro só. Se só uma tela leu, ou se a mensagem "X has found the bombs" está no kill
   feed e nenhuma leu, o programa abre o vídeo de novo só naqueles segundos e lê todos os quadros
   (uns 3 a 10 s por trecho). Aí uma tela só vale com a mensagem no feed na mesma hora; sem a
   mensagem, só duas telas juntas, ou a tela cheia com o aviso por 1 segundo.
   **A lista das bombs no ataque (desde a 0.17.53, `r6rounds/bomblist.py`):** quando o jogo mostra
   só "BOMBS FOUND", sem dizer qual (SSG 17/8), a bomb sai da aba LOCATIONS, a tela que abre quando
   alguém vai trocar o ponto de entrada ou o personagem: o losango fica na frente da bomb achada. A
   bomb com o cadeado não pode ser a do round, e o programa nunca a escolhe; se três das quatro
   estão trancadas, é a que sobrou. Para a bomb do próprio round, a falta do cadeado não quer dizer
   nada. O aviso com o nome da bomb continua mandando; se ele e a lista não combinam, sai "?" com o
   motivo nas observações do round (no `relatorio.html`). Só vale para vídeo rodado de novo: as
   pastas antigas não têm essa leitura.
   **O cadeado dos rounds seguintes (desde a 0.17.58):** a bomb de um round que perdemos no ataque
   fica com o cadeado nos 2 rounds seguintes da mesma metade do mapa. Quando ninguém achou a bomb e
   o round sairia "?", ela sai desses cadeados, e a observação do round diz de qual lista veio. Só
   é escrita quando sobra uma bomb possível e todas as listas lidas daquela metade combinam (aqui a
   falta de um cadeado também conta, se a metade tem pelo menos um). A lista que tranca um round com
   W/L "?", ou jogado em outra sala (remake), não diz bomb nenhuma, e a bomb lida na tela nunca muda.
   **O cadeado na defesa (desde a 0.17.59):** a mesma regra do nosso lado. Na defesa quem tranca é o
   round que ganhamos: a bomb dele fica com o cadeado nos 2 rounds seguintes, na lista "OBJECTIVE
   LOCATION" (a dos votos) da aba LOCATIONS. O round de defesa ganho que sairia "?" ganha a bomb desses
   cadeados, com as mesmas garantias. Os votos da lista não são lidos: a bomb do próprio round continua
   saindo da faixa embaixo dos cards. Só vale para vídeo rodado de novo.
   Nos dois lados, desde a 0.17.59, o cadeado tem que aparecer em 2 telas ao mesmo tempo, ou na lista de
   2 rounds da metade: a opção de trancar pode estar desligada na partida, e um ícone mal lido numa tela
   só daria a bomb errada.
   **Bomb em dúvida (desde a 0.17.50):** sai "?" quando a faixa da defesa foi vista e não dá para
   saber qual bomb ficou: uma tela só da grade no fim da escolha, telas que discordam, ou "RANDOM"
   até o fim. Desde a 0.17.52 o "?" vai para a oficial, para você achar e conferir. O round com as
   kills do refeito no remake também usa a bomb do refeito.
   **Personagens (desde a 0.17.53, `r6rounds/personagens.py`):** na defesa, o personagem de cada
   jogador nosso sai dos cards da escolha de operador: o nome do personagem em letras grandes e o
   nick na plaquinha de baixo, em todas as telas. Vale a última escolha, como na bomb. Vai nas 5
   últimas colunas da planilha ("Atom Personagem"...). "?" = visto, mas em dúvida: uma tela só da
   grade no fim da escolha, telas que discordam, ou o card vazio até o fim. No ataque a tela da
   escolha nunca vale para o personagem, porque na dronagem ainda dá para trocar: dela só sai a
   ordem dos jogadores. O personagem sai dos 5 ícones do lado do placar, lidos na fase de ação (o
   relógio em "2:xx" ou "1:xx", `r6rounds/na_acao.py`), somando as telas. Sai com a sigla que o
   analista usa nos bans ("mir", "aza"; o Sens é "sen" e a Sentry, "sent") e vai também para a
   planilha oficial, em "Atom OP" a "Kas OP".
   **De quem é cada ícone, também sem os nicks (desde a 0.17.56, `r6rounds/donos_barra.py`):** o 5º
   ícone de cada tela é o do dono dela, e o dono o kill feed já deu. Então o personagem de cada
   jogador está na tela dele, e os outros quatro lugares saem comparando as telas entre si, com as
   mortes do round (o ícone que apaga é o de quem morreu). Completa o que os nicks não deram e
   confere o resto: se as duas contas dizem personagens diferentes, sai "?". É também o que lê os
   personagens das lives já rodadas, pela caixa-preta (`r6rounds/personagens_lives.py`). Desde a 0.17.60, a tela
   congelada de quem está caindo da partida não vira outra fase de ação: duas ações a menos de 45 s são a mesma. Fica "?" o
   round em que a grade mudou de lugar e o kill feed não disse de quem são as telas novas.
   **O ícone novo do Doc (desde a 0.17.59):** o jogo trocou o desenho do Doc em dezembro. O programa
   conhece os dois, nos bans e na barra de cima, e o novo só ganha um lugar quando é o que bate melhor de
   todos: nos vídeos de antes, tudo sai como saía.
   **O ícone do dono da tela e a marca do desativador (desde a 0.17.58):** o jogo põe um fundo claro no
   ícone do dono da tela, e a marca amarela de quem carrega o desativador tampa um canto do ícone. As
   duas coisas derrubavam a nota do personagem certo, e ele saía "?" (Packer 17/12: o Nomad do GMZ no
   Border round 12 e o Capitão do Hotancold no Chalet round 3). Agora há moldes para o ícone com o fundo
   claro, o canto da marca sai da conta, e quem ainda ficou em dúvida é olhado de novo sem as telas em que
   o ícone não se parece com ninguém. Nas telas novas sem dono conhecido, a cor da conta do jogador e o
   ícone que apaga na morte dele também servem de prova; se as provas não combinam, sai "?". Live que já
   tem algum personagem na planilha não é refeita no envio, para não passar por cima do que está escrito.
   **Grade que muda de lugar:** a posição de cada tela é a da primeira caixa
   achada (a caixa varia uns pixels de quadro a quadro, e o feed precisa ficar
   sempre no mesmo lugar dentro do recorte). Quando a tela inteira muda de lugar
   (as quatro bordas andando juntas, 6 px ou mais, em 3 quadros seguidos), o
   recorte vai junto. No SSG 6/16 parte 1, a grade subiu 24 px depois do round 1
   e o feed deixou de ser lido até o fim. No M80 6/15, a primeira posição durou
   pouco, e quase tudo saiu "Gomez".
   **Jogadores que trocam de lugar entre si (desde a 0.17.58):** a medida do feed é a de cada jogador, não
   a do lugar na grade. Quando uma tela some por mais de 30 s, ou a grade é rearrumada, e ela volta, ela é medida de
   novo, e só troca de medida se a nova for a de outra tela da live. No Packer 17/12, três jogadores voltaram em outra ordem
   entre o 2º e o 3º mapa, e no Lair round 11 uma linha cortada ao meio contou duas vezes. A mesma linha em
   duas fileiras vizinhas conta uma vez só quando outras duas telas a mostram sozinha, e o "YOU" na tela do
   próprio jogador vale como a segunda tela da kill dele. A troca entre dois jogadores com a medida quase
   igual não é vista.
   **A grade que troca no meio do round (desde a 0.17.60):** quando o Discord troca de grade ou enche a janela com a
   tela de um jogador (modo foco), a linha que duas telas leem com o nome nítido já vale, a tela que some não apaga a
   linha que estava nela, e a kill que entrou com nenhuma tela lida é achada nas linhas que ainda estão no feed quando
   as telas voltam (FaZe 3/5 Chalet round 2, Tryout 5/5 Labs round 1). A linha achada só na volta das telas sai com a
   hora "?". No vídeo rodado de novo, o programa também tenta ler a tela em foco.
   **A grade de outro tamanho (desde a 0.17.53, `r6rounds/regua.py`):** quando alguém cai ou fecha a
   tela, o Discord rearruma a grade por um ou dois minutos, e as telas novas não juntam as 30 linhas
   que a medida do feed pede: nada do que passava nelas era lido (SR 8/31 Bank round 4, sem o primeiro
   duelo; em 47 lives, 180 telas e 503 minutos). No fim da passada, a tela que ficou sem medida herda a
   do mesmo jogador, medida em outra tela da live, e os quadros dela, já guardados, são lidos. Quem é o
   jogador sai da ordem das telas na grade (a mesma nas duas), e uma prova da própria tela tem de
   confirmar: o nick do card na escolha de operador ou uma linha do feed que cai na medida. Se sobra mais
   de uma medida possível, ou se as linhas da grade desmentem a ordem (quem caiu voltou no fim, ou entrou
   uma tela de fora), ela continua sem leitura; a que se mediu sozinha nunca troca de medida. Cada prova
   vale só no trecho da live em que apareceu, e só ele é lido ("regua_trechos"): a mesma posição da grade
   de 4 é de um jogador num trecho e de outro no seguinte, quando quem saiu é outro (visto em 4 de 21
   telas de treino com card em mais de um trecho). O Hotancold e o Kason têm a mesma medida: a tela de um
   deles é lida, mas de quem é o "YOU" dela só o card diz. A medida que a tela nova empresta de outra pela
   imagem, no meio da passada, agora também tem de cair a até 2 px de onde o tamanho da caixa diz
   (`BORROW_OFF`); senão é recusada. A linha que estava no feed na hora da troca
   aparece nas duas grades: vale a da tela que se mediu, para a kill não contar duas vezes
   ("linhas_repetidas"). A "tela cheia" que aparecia por 5 a 10 s na
   troca de grade, sem existir, também acabou. As linhas vistas nas telas que ficaram sem medida vão para
   o `leituras.json.gz` ("linhas_sem_regua"), e o aviso do round diz **"a live mostrava outra coisa"**
   (navegador, menu, vídeo assistido) quando o quadro inteiro ficou sem o jogo, em vez de "o feed ficou
   sem leitura"; o trecho lido numa tela que herdou a medida não entra em nenhum dos dois, e também
   conta como lido para as kills não saírem "?" (fora dele a tela estava na grade, mas nada foi lido nela).
   Para o plant e para os ícones da barra de cima, que são olhados na live toda, o dono dela só vale se ela
   foi lida o tempo todo em que apareceu.
   **Live de uma tela só** (a tela de um jogador em tela cheia, sem a grade): o
   programa reconhece sozinha (a maior parte dos quadros é de uma tela da largura
   do vídeo), sem caixinha para marcar. Os moldes dos nomes são do tamanho de uma
   tela da grade, então nessa live cada linha do feed é recortada em resolução
   cheia e **lida pelo OCR** (`r6rounds/feedocr.py`), só a faixa do texto: "GMZ.100T
   [arma] Savage.M80" = o GMZ matou um adversário. O nick precisa vir com a tag
   depois (".100T", mesmo lido "1ooT" ou "iooT"); a linha fica encostada na
   direita, então quem morreu é o último nick, e o que vem antes de quem matou é
   outro texto da tela (o nick de um jogador flutuando no mapa). Mensagens que não
   são kill ("has found the bombs", "Friendly Fire...") ficam de fora, também
   quando o OCR troca letras ("has taund the bambs", com até 1/4 das letras
   diferentes: no DZ 12/10 Border round 7 essa mensagem virava kill do Spiritz e
   o primeiro duelo), e a mesma
   kill lida em duas linhas seguidas (o rastreio perdeu a linha e achou de novo)
   conta uma vez. **Linhas vizinhas:** o recorte de cada linha pega um pedaço da
   linha de cima e da de baixo; essas duas faixas também passam pelo OCR. Elas
   dão a leitura de uma linha rastreada cujo texto não saiu, e a linha que o
   rastreio não achou (entrou junto com outra, ou ficou atrás do placar do fim do
   round) vale quando lida igual em 2 recortes e nenhuma linha rastreada tem a
   mesma leitura por perto (M80 12/10 Fortress round 10: "Atom.100T [arma]
   Gaveni.M80" só aparece embaixo do recorte de outra linha). No M80 12/10 (18 rounds com gabarito): 61 de 62 kills e 65 de
   66 mortes (4 pelo banner, abaixo), nenhuma a mais, primeiro duelo
   certo em 17 de 18. Nas 3 lives de dezembro com gabarito dos kills (DZ 12/10,
   JJ 12/11 e M80 12/10, 66 rounds), os rounds com kills e mortes iguais ao
   gabarito foram de 49 para 54 com as leituras antigas, e para 57 com as linhas
   vizinhas (que só existem em live analisada a partir da 0.17.10). Os textos do OCR vão para o
   `leituras.json.gz` ("ocr" e "ocr_vizinhas"; desde a 0.17.49, "ocr_emendas", a segunda metade da linha que o
   rastreio emendou na kill seguinte), e a conta é refeita sem o vídeo; os dois mapas
   estão em `tests/kills_reais`. **Desde a 0.17.12:** (1) cada linha é recortada
   mais três vezes, 2,5 s, 3,5 s e 4,5 s depois de nascer, e esses recortes só
   são lidos, um de cada vez, quando os dois primeiros não deram texto (CAG 12/4
   Villa round 12: o placar aberto com o TAB no fim do round cobriu a última
   kill por uns 3 s, e a linha estava inteira antes e depois); (2) o round vai
   até 4 s depois do banner (a última kill pode entrar no feed meio segundo
   depois dele: DZ 12/10 Fortress round 4), e no último round do mapa o feed
   continua sendo acompanhado por mais 5 s, sem recomeçar; (3) cada inimigo morre uma vez por round: o mesmo jogador
   nosso "matando" o mesmo nick inimigo duas vezes em 30 s é uma kill só (os
   nicks inimigos são os lidos 3 vezes ou mais no vídeo; nick curto tem que ser
   igual, "Kyno.DZ" e "J9O.DZ" são dois, e letra diferente no meio do nick
   também são dois: só a sigla do time lida de outro jeito é o mesmo nick; CAG 12/4 Villa round 1: "REC.SCARZ"
   lido de novo como "EDREC.SCARZ" dava 6 kills no round); (4) o nick de um
   jogador nosso sozinho na linha, sem ninguém antes, é o marcador dele na tela
   e não uma morte quando o mesmo jogador mata ou morre de verdade mais de 7 s
   depois no round, e dois nicks nossos lado a lado são dois marcadores, não
   uma kill (CAG 12/4 Villa round 6). **Desde a 0.17.14:** (5) uma linha em que
   algum recorte lê uma mensagem que não é kill com o nick de um jogador nosso
   ("GMZ.100T has left the game") não dá kill nem morte desse jogador em nenhum
   recorte: a mensagem apagando sai com letras trocadas e passava por kill (DZ
   12/10 Kafe round 12: "GMztooThaseteame"), e o aviso "UBISOFT CONNECT" do fim
   da partida por cima da linha também é mensagem (JJ 12/9 Villa round 12);
   (6) dos recortes de 2,5 s, 3,5 s e 4,5 s só vale kill de um jogador nosso (o
   placar tampa a ponta esquerda, quem matou; a vítima já aparece nos primeiros
   recortes), e eles continuam sendo lidos até achar uma: uma "morte" só neles é
   a linha seguinte entrando no lugar (M80 12/10 Villa round 3: "Atom.100T" na
   ponta da linha nova virava morte do Atom). Nas 10 lives de dezembro (228 rounds com
   gabarito), refazendo as leituras da 0.17.11: rounds com kills e mortes iguais
   ao gabarito de 190 para 200 e primeiro duelo de 216 para 224, sem nenhuma
   célula de certa para errada. **Desde a 0.17.13, os números do TAB**
   (`r6rounds/tabkd.py`): em cada quadro da tela cheia, uma triagem rápida vê se o
   placar está aberto (o pente das colunas e das linhas no lugar do TAB). Quando
   está, os 20 números (eliminações e mortes das 10 linhas) são lidos por moldes
   dos dígitos (`assets/placar_digitos.npz`) e os nicks do nosso time pelo OCR. A
   leitura só vale com os 20 números com nota boa; nenhum quadro sem TAB foi
   aceito nos 1.891 do DZ 12/10 Fortress. Na grade os dígitos têm uns 3 px e não
   são lidos. Enquanto nenhuma leitura entra na conta (nicks do nosso time casados e
   a conta dos dois blocos coerente), nos quadros em que a varredura leu um placar o
   OCR procura os rótulos YOUR TEAM / ENEMY TEAM (até 10 vezes no vídeo): se o TAB
   está em outro lugar (HUD de outro tamanho) e a leitura de lá entra na conta, o
   lugar novo fica. O round é a diferença entre o TAB do fim dele (o mais adiantado
   entre 0,5 s depois do banner e o começo do round seguinte, porque ali o TAB só
   sobe; sem nenhum, o de até 1 s antes do banner, se a conta do round fecha com
   ele) e o do fim do round anterior (ou zero no round 1). A
   diferença só vale se fecha: kills e mortes não diminuem, no máximo 5 kills,
   cada jogador morre no máximo uma vez, as mortes deles batem com as nossas
   eliminações e vice-versa (menos quem morreu sozinho), e os números do meio do
   round ficam entre os dois retratos. Os kills do round só mudam quando a conta
   do feed não fecha (`killfeed.round_doubts`), a do TAB fecha, e o TAB só
   completa ou só tira kills do feed. TAB que tira de um jogador e põe em outro
   pode ser finalização (o TAB dá a kill a quem derrubou, o feed a quem
   finalizou): fica o feed, com o aviso do que o TAB mostra. As mortes ficam
   as do feed (a diferença só aparece na conferência). Desde a 0.17.49, o round
   que acabou sem o TAB aberto e com a conta aberta sai do TAB do round seguinte
   menos o que o feed leu nele, se a conta do seguinte e a dos dois juntos
   fecham; no 1º round do mapa entram também as mortes, e se a gravação começou
   no meio dele o primeiro duelo fica sem nome (foi antes do vídeo). **Fogo amigo e
   suicídio deles:** o round ganho por eliminação pode ter menos de 5 kills nossas
   (o adversário morto pelo próprio time ou sozinho: queda, o próprio explosivo).
   Quando o TAB do round mostra as 5 mortes deles e só N eliminações nossas, as
   5 - N mortes sem kill nossa entram na conta (`killfeed.unkilled_deaths`): o
   aviso deixa de ser "falta" e passa a ser "round ganho por eliminação com 4
   kills: o TAB mostra 1 morte deles sem kill nossa (fogo amigo, suicídio ou kill
   não lida?)". Só o aviso muda: a conta de um conserto pelo TAB e a do retrato de
   antes do banner continuam sem essas mortes (o TAB pode ter dado a quem derrubou
   a kill de um adversário finalizado pelo próprio time), e ninguém ganha nem perde
   kill por causa delas. A sigla do time no
   nick não decide nada (na janela de transferências o jogador só muda a sigla
   quando é anunciado). No feed, nosso matando nosso é a morte da vítima e nenhuma
   kill, e adversário matando adversário não conta. **Fogo amigo como 1ª linha do
   round (desde a 0.17.15), pela regra do analista:** (1) TK do nosso time = OPD de
   quem morreu pelo TK (DZ 12/10 Kafe round 6: "Kason.100T [arma]
   Hotancold.100T", no gabarito "Hotancold OPD"); os nossos são achados pelo nome,
   sem a sigla ("Atom.100T [arma] Kason.SSG" também é a morte do Kason). A linha do
   fogo amigo lida cortada em outro recorte, antes do fim do nick da vítima
   ("Kason.100T Hota"), é a mesma linha, não kill de quem matou. (2) TK do outro
   time "fica meio em aberto" (ele costuma pôr o OPK do próximo dos nossos que
   matou): o primeiro duelo continua o da 1ª linha com um dos nossos, e o round
   ganha o aviso "a 1ª linha do feed do round é fogo amigo deles (um adversário
   matou outro em 1:02:15): o primeiro duelo é a 1ª linha com um dos nossos;
   conferir", no resultado.txt e na coluna "Conferir kills". A linha é de fogo
   amigo deles quando nenhum recorte dela tem nick nosso, não é mensagem do feed e
   o texto tem dois nicks diferentes do elenco adversário da própria live (os
   nicks que morreram para os nossos ou mataram os nossos, lidos 3 vezes ou mais),
   em ordem, o 2º encostado no fim da linha: a sigla não decide (sem o elenco, só
   pela sigla, eram 21 linhas falsas em 6 lives de treino). Nas 7 lives de treino
   de tela única (4.091 linhas do feed) o critério não achou nenhuma linha, nem
   falsa; nenhum round dessas lives muda. As leituras vão para
   o `leituras.json.gz` ("tab": hora, nicks, números e notas de cada uma) e a
   faixa dos números de cada abertura do TAB vai para o `tab_faixas.npz`; a conta é
   refeita sem o vídeo. Depois do fim do último round do mapa, 20 s de quadros a
   mais vão só para o TAB (ele costuma abrir depois do banner). Nessas lives a barra de cima não é lida: o Objetivo
   (plant/desativação) vem do ícone do placar (TAB) ou do motivo lido no banner
   do round, sem o nome de quem foi (menos na desativação nossa, pelo replay: abaixo). Cada linha também vai recortada no
   `kills_linhas.npz`, com o ícone do
   operador de quem matou (à esquerda) e o de quem morreu (à direita), e a barra
   de cima da tela (os ícones dos operadores dos dois times, com quem já morreu).
   **Time eliminado:** round perdido com "YOUR TEAM HAS BEEN ELIMINATED" lido no
   banner (o motivo embaixo do "LOST ROUND") = os 5 morreram, mesmo quem o feed
   não mostrou (na grade e na tela cheia). O motivo só é lido em alguns rounds;
   no M80 12/10, completou a morte do Spiritz no round 12 do Fortress. O resumo do
   round diz quais mortes vieram só do banner (ou só do ícone do placar,
   abaixo). **Pelos 10 ícones da barra de cima (grade, lives rodadas na 0.17.39 ou depois):**
   quem morre fica com o ícone apagado em todas as telas no mesmo meio segundo; o 5º
   ícone nosso de cada tela é o do dono dela. Morte nossa vista assim em pelo menos 3
   telas, com o ícone do dono apagado (ou, sem dono conhecido, a única tela que perdeu a
   barra), conta mesmo sem a linha no feed; e quando a 1ª morte pelos ícones vem pelo
   menos meio segundo antes da 1ª linha do feed, do outro lado, ela dá o 1º duelo (OPD
   de quem morreu; OPK de quem tem a kill no feed a até 3 s). O OPD não é de quem o feed só
   mostra morrendo mais de 3 s depois (em 2 telas ou mais): ninguém morre duas vezes, e quem
   apagou ali foi outro, ou ele só foi derrubado (desde a 0.17.53). 3 ou mais mortes no mesmo
   meio segundo são a grade trocando de telas e não valem. O ícone do dono só dá o nome
   se caiu de uma vez (os 3 s depois até 85% dos 3 s antes): o que vai apagando devagar
   não é morte. Com 4 das 5 telas com dono conhecido, a 5ª é do nosso que sobra (esse
   nome só vale sozinho na morte). A tela que escurece inteira (3 ou mais ícones nossos
   dela apagando a até 1 s) não dá o nome pelo ícone do dono. Quem ainda tem kill no feed
   mais de 3 s depois não morreu ali: a tela de um vivo também perde a barra por uns
   segundos, e na barra medida fora do lugar o 5º ícone é o de outro. Os ícones não dão a
   morte nem o OPD dele, a não ser que a morte dele esteja no feed a até 3 s: aí a kill de
   depois é a de quem ele tinha derrubado (desde a 0.17.53). **Cada morte dos ícones é de uma
   pessoa só (desde a 0.17.53):** a tela que perdeu a barra e volta com o ícone do dono aceso
   é de um vivo, e a morte que o feed já diz de quem é (a até 3 s) não dá o nome de outro (no
   5F 8/26 Kafe, rounds 9 e 12, o Atom e o GMZ saíam mortos na morte de um companheiro). Só dá
   quando é o feed que leu o nome errado: a tela de quem ele diz continua com o ícone do dono
   aceso, a do outro volta com o dele apagado, ou as telas mostram mais mortes nossas que as
   conhecidas no round inteiro. O ícone do dono sozinho e a ordem dos ícones continuam
   valendo mais que o nome do feed. Quando o feed e os ícones
   dão OPD com nomes diferentes, vale o do ícone do dono (desde a 0.17.44: um nome só,
   não achado por eliminação, o ícone do dono apagando numa tela só e a até meio segundo
   depois da 1ª linha do feed). **A ordem dos ícones de cada tela (desde a 0.17.45):**
   a ordem não é fixa (o dono fica sempre à direita e os outros mudam de lugar), mas
   dentro de um mapa ela costuma se repetir. Os lugares (tela, ícone) que apagam juntos
   nas mortes nossas do mapa formam um grupo por jogador (lugares de telas diferentes,
   vistos juntos pelo menos 2 vezes), e cada grupo leva o nome que as mortes do feed
   dele mais votam. A morte nossa pelos ícones sem nome ganha o do grupo (com pelo menos
   2 telas e 2/3 dos lugares apagando no mesmo grupo), se ele não tem kill depois no
   round, e vale também para o OPD; esse nome não ensina o nick da tela. O resumo do round diz o que veio dos ícones. **A vítima dos ícones que o feed não tem (desde a 0.17.46):** quando a única vítima da
   1ª morte pelos ícones vem pelo menos meio segundo antes da 1ª linha do feed e não aparece
   em nenhum evento do feed do round, ela dá o OPD. **Na live de uma tela só**, o
   round perdido em que a última morte nossa no feed nasce junto com o banner
   (até 1 s antes) também é time eliminado, a não ser que o banner diga outro
   motivo: nas 3 lives de dezembro com gabarito, os 24 rounds perdidos assim
   tinham os 5 mortos, e em 3 deles faltava uma morte no feed (M80 12/10
   Fortress rounds 1 e 3, Villa round 5). A linha de uma morte antiga que
   "renasce" uma fileira abaixo junto com o banner não conta como última morte.
   Na grade essa regra não é usada.
   **Pelo ícone do placar (TAB):** quando o placar foi lido depois do round (na
   grade e na tela cheia), o ícone da célula do round na linha do tempo também
   decide. Round perdido com a **mira** (acabou na eliminação, sem plant) = os 5
   morreram, mesmo sem o motivo do banner. Round perdido com a **ampulheta** (o
   tempo acabou) = alguém estava vivo: o feed nunca é completado, nem pela regra
   da última morte. Round perdido com o **losango** (teve plant) não diz nada
   (depois do plant eles ganham explodindo, desativando ou matando os 5), a não
   ser que o plant tenha sido nosso (estávamos no ataque): aí eles desativaram,
   e a regra da última morte não é usada. Round ganho com a mira não diz
   quantas kills fizemos (o adversário pode ter matado um dos dele). O motivo
   lido no banner do próprio round vale mais que o ícone (a célula do ícone é
   pequena e pode sair trocada): com "YOUR TEAM HAS BEEN ELIMINATED" lido, os 5
   morreram mesmo com a ampulheta; com "FAILED TO PROTECT THE DEFUSER", "FAILED
   TO DISARM A BOMB" ou "FAILED TO DISABLE THE DEFUSER" lido, a mira não
   completa as mortes (alguém estava vivo). **Voto firme:** o ícone só decide
   quando pelo menos um dos placares que o leram tinha round ganho e round
   perdido nas células. Num placar com as células todas do mesmo resultado (1-0,
   3-0, 0-2...) o W/L das células não confere as colunas. Até a 0.17.10 o ícone
   saía trocado em 2,7% dessas leituras (10% no placar de depois do round 1),
   contra menos de 0,1% nos outros. Desde a 0.17.11 o espaçamento é conferido
   pelas marcas claras das 14 colunas e a coluna do round 1 pelo lugar (a umas
   5,4 colunas da borda esquerda do nome do mapa); no estudo, 0 de 432 células
   erradas no tamanho da grade. O voto deles continua fraco mesmo assim; e o
   lado só decide lido em 2 placares ou mais (um sozinho erra 3 a 4%). Nesses casos o ícone e o lado continuam
   aparecendo no `resultado.txt`, com a marca "[ícone com voto fraco: não
   decide]" (ou "lado"), e as mortes e o Objetivo ficam como sem o ícone.
   **Placar torto não vota.** O placar em que alguma célula lida tem o W/L
   diferente do round que o programa decidiu não vota em ícone nem em lado de
   nenhum round: ou a grade saiu deslocada uma coluna (cada célula mostra o
   ícone do round vizinho), ou é o placar do jogo de antes do remake. No JJ
   12/11 Labs, um placar 6-5 lido deslocado deu o losango do round 10 ao round
   11 e a 0.17.10 inventou um plant nosso ali. A exceção é o jogo recriado num
   remake que o programa não viu (sem lobby no vídeo): quando as células erradas
   são rounds refeitos às pressas que dão o mesmo placar dos jogados (no Shopify
   6/4 Bank, LLW no lugar de WLL) e pelo menos 3 células depois delas batem com
   os rounds, com W e L, votam só as células de depois. E quando um round tem placares
   conferidos (com round ganho e perdido nas células) e placares de células
   todas iguais, só os conferidos votam no ícone dele. **Placar pequeno não
   decide sozinho:** nos placares de 1 a 3 células (os de depois dos rounds 1,
   2 e 3) o ícone sai trocado muito mais, conferida a grade ou não (nas 15
   análises de dezembro com ícone: 33 de 90 células com outro ícone que o dos
   placares maiores, quase sempre o losango no lugar da mira; nos de 4 a 12
   células, nenhuma de 1.292). Com um placar de 4 células ou mais votando no
   round, só esses votam; e o ícone lido só em placares de até 3 células é
   voto fraco (aparece, não decide). As mortes completadas assim aparecem no resumo do round ("mortes só
   pelo ícone do placar") e não contam para o aviso de jogador quase sem kill
   nem morte lida. Conferido nos rounds perdidos com o ícone
   conhecido (JJ 12/11 Labs e Lair, Liquid 11/3 Lair, DZ 12/10 Kafe): os 13 com
   a mira tinham os 5 mortos, e os 5 com a ampulheta tinham 3 ou 4 (pelo
   gabarito de kills; no Lair do JJ 12/11, que não tem gabarito de kills, pelas
   mortes lidas no kill feed: round 11, mira, 5; round 7, ampulheta, 4).
   **Objetivo (plant e desativação):** na mesma passada, pela barra de cima de
   cada tela. Quando o desativador é plantado, o tempo do round vira um
   retângulo vermelho com o ícone dele, em todas as telas (do ataque e da
   defesa). Quem carrega o desativador tem um quadradinho amarelo (laranja em
   algumas lives) no canto do ícone dele na barra de cima; na tela de quem
   plantou, ele está no ícone do dono (o mais à direita do nosso time) até o
   plant, e some com ele. Na defesa nenhuma tela nossa tem o quadradinho (o plant
   foi deles), ou ele continua no mesmo lugar depois do plant (é outra coisa
   acesa no ícone, não o desativador). O plant do round é o primeiro plant nosso
   **depois da escolha de operador e da preparação**: nas lives em grade o relógio
   também fica vermelho no último segundo da fase de bans e da escolha de operador
   (uns 25 e 45 s depois do fim do round anterior; no JJ 12/11 a foto da escolha do
   round 4 de Border mostra o "0:01" vermelho nas 5 telas), e pegar o primeiro
   vermelho da janela escondia o plant de verdade (no SSG 6/16, os 5 plants
   nossos; no JJ 12/11, os 5).
   **Quem plantou**, quando mais de uma tela (ou nenhuma) parece a de quem plantou:
   (a) o lugar do ícone do dono de cada tela é aprendido nos outros plants nossos
   da mesma live (cada jogador tem a barra num lugar um pouco diferente: no JJ
   12/11, o ícone do dono fica de 2,57 a 2,95 alturas do relógio, e o segundo
   ícone de 3,35 a 4,0), e o quadradinho mais de 0,55 além desse lugar é do ícone
   de outro jogador; (b) quem já estava morto no kill feed 3 s antes do plant não
   plantou (no round 12 do Labs do JJ 12/11 o quadradinho na tela do Hotancold,
   morto 39 s antes, estava no ícone do Atom, de quem ele assistia); se só telas de
   mortos apontam para o ícone do dono, não sai nome; (c) se as telas de dois
   jogadores vivos ainda apontam para o ícone do dono, uma delas mostra o ícone do
   vizinho (que ainda cabe no lugar do dono): vale a do quadradinho mais perto do
   tempo, se ele está mais de 0,175 mais perto que o da outra; com 0,175 ou menos
   de diferença, não sai nome. Contar quadros erraria: no M80 6/21 Labs round 2 a
   tela do Spiritz, que plantou, ficou a 3,00 (4 quadros) e a do Atom a 3,23 (6
   quadros); nos 6 pares das lives de treino em grade, a de quem plantou ficou de
   0,21 a 0,62 mais perto. Antes disso (desde a 0.17.53), sai da conta a tela em
   que os números do placar põem no ícone de outro jogador o quadradinho que ainda
   cabe no lugar do dono: no WC 22/5 Labs round 6 a tela do Atom (3,20) empatava
   com a do Spiritz, que plantou (3,16), e a barra de cima não dava o nome.
   (d) Nenhuma tela apontando para o ícone do dono: por
   eliminação, se 4 telas mostram o quadradinho no ícone de outro jogador
   (sumindo no plant) e a quinta não mostra nenhum, o plant foi do dono da quinta,
   se estava vivo (round 3 de Border do JJ 12/11, o Hotancold); e se só um jogador
   nosso estava vivo, foi ele (menos quando a própria tela dele mostra o
   quadradinho em outro ícone); se as duas regras dão nomes diferentes, não sai
   nome. (e) Nenhuma das duas deu nome: por eliminação só entre os vivos. Se a
   tela de cada vivo menos um mostra o quadradinho no ícone de outro jogador,
   sumindo no plant, plantou o que sobra, se a tela dele é conhecida, não mostra o
   quadradinho em outro ícone e tem pelo menos 4 quadros antes do plant (CAG 6/28
   Lair round 7, o Kason; as telas dos mortos assistem outro e não contam). Nessa
   conta, quem o kill feed leu morrendo 2 vezes ou mais no round conta como vivo:
   só se morre uma vez, e a morte mal lida (de outro, com o nome trocado) não pode
   tirar quem plantou dos vivos. (f) **O aviso "(F) DEFUSE"** (desde a 0.17.15):
   quando a barra de cima não deu o nome, a tela de quem está plantando mostra no
   meio-baixo o aviso "(F) DEFUSE" com o ícone do desativador cercado de 4
   setinhas azuis, uns 6 a 7 s antes do plant (5F 6/3 Lair round 12, DZ 6/8 Border
   round 10 e CAG 6/28 Lair round 9: o Hotancold). O plant fica com o dono da única
   tela com o aviso em 2 quadros ou mais, de 9 s antes a 0,5 s depois do plant, se
   ele é do time e não tinha morrido no kill feed até o plant; com o aviso em duas
   telas ou mais, ou na tela sem dono conhecido, não sai nome. O aviso só preenche
   o "?": nunca troca um nome dado pela barra de cima. Os quadros com o aviso vão
   para o `leituras.json.gz` (`plant_aviso`); nas leituras de antes da 0.17.15 nada
   muda. (g) **Plant no fim do round** (desde a 0.17.16): quando o plant sai junto
   com a última kill, o round acaba antes da barra de cima mostrar o plant e só o
   ícone do placar diz que plantamos (WC 6/14 Consulate round 9: o Spiritz plantou
   no mesmo instante da kill final). Num round ganho com o ícone de plant nosso e
   sem o plant na barra de cima, o nome vem da única tela com o aviso "(F) DEFUSE"
   em 2 quadros ou mais até o fim do round (o último quadro com o aviso no máximo
   2 s antes do banner), se o dono é do time e não morreu no kill feed até ali; um
   aviso que parou antes disso não dá nome.
   Quando as regras não fecham, o round sai com o objetivo sem dono ("?"),
   nunca com um nome no chute.
   Sem achar a tela de quem plantou, o plant nosso ainda vem do fim
   do round: perdido com "FAILED TO PROTECT THE DEFUSER" (eles desativaram) ou
   ganho com "BOMB DISARMED" (o desativador terminou; nas lives conferidas, só no
   round 12 do Bank da Shopify 6/4). A desativação é o round ganho com
   "DEFUSER DISABLED"; ou, quando o motivo do banner não foi lido, o round ganho
   depois do plant deles (o retângulo vermelho em todas as telas, sem quadradinho
   nosso, pelo menos 7 s antes do fim) **com o aparelho de desativar visto em
   alguma tela**: depois do plant a defesa só ganha desativando (SSG 6/16, round 6
   do Labs; trechos CAG 6/28 e M80 6/23). Sem o aparelho visto, nada é marcado
   (no M80 6/15, round 4 do Labs e round 2 do Consulate ficam sem objetivo). Se só um
   jogador nosso estava vivo, é dele. Com 2 ou mais vivos, é de quem estava com o
   aparelho de desativar (o "rádio" com as linhas enchendo) na própria tela, em
   mais quadros (2 ou mais nos 25 s antes do fim do round); as telas de quem já
   morreu e está assistindo outro não contam. Quando a tela de quem desativa
   mostra o aparelho fraco demais para contar sozinha, o nome sai com a ajuda das
   telas dos mortos: eles assistem quem desativa e mostram o aparelho forte nos
   mesmos segundos. Vale só nos últimos 9 segundos do round (o aparelho de antes
   disso é de tentativa largada), se um único jogador vivo tem o aparelho na tela
   nesses segundos (6 quadros ou mais) e a tela de todos os vivos é conhecida;
   senão fica sem dono (SSG 6/16, round 6 do Labs: o Spiritz desativou com o GMZ
   vivo). Desde a 0.17.15, quando nem as telas dos mortos mostram o aparelho forte,
   o nome sai do aparelho fraco visto pelos dois lados: o único vivo com o aparelho
   fraco na própria tela (6 quadros ou mais nos últimos 9 segundos), com os mortos
   vendo o aparelho fraco nos mesmos segundos (2 quadros ou mais das telas deles a
   até 1 s de um quadro dele), os outros vivos com menos de 2 quadros, nenhuma tela
   sem dono conhecido com 2 ou mais e a tela de todos os vivos conhecida (M80 6/21
   Labs round 10, o Atom; SSG 6/16 pt 2 Border round 9, o Spiritz). E quando, pelo
   ícone e pelo kill feed, ninguém nosso estava vivo (ganhar desativando com todos
   mortos é contradição: no C9 6/29 Bank round 4 o ícone do Atom, que desativou,
   ficou um pouco escuro no fim e a tela dele parecia a de quem só assiste), vale
   o kill feed, só se ele deixa exatamente 1 vivo: é dele. Com 2 ou mais vivos no
   feed, fica sem dono (a tela de um morto cuja morte o feed não leu mostraria o
   aparelho de quem ele assiste).
   **De quem é cada tela:** pela barra de cima. O ícone do dono da tela é o mais
   à direita do nosso time, do lado do placar; enquanto ele está vivo o ícone fica
   aceso, e escurece no momento em que ele morre. Cada morte nossa no kill feed
   que bate com o ícone de uma tela só escurecendo dá um voto: a tela fica com o
   jogador que tiver 2 votos ou mais (e o dobro do segundo), e a última tela que
   sobra fica com o último nome. Desde a 0.17.15, não votam as mortes de quem o
   kill feed leu morrendo 2 vezes ou mais no mesmo round (só se morre uma vez:
   alguma delas é de outro, com o nome mal lido; no Outlast 6/4 as mortes do Kason
   e do Hotancold saíam como "Atom"); e na tela em que mortes assim saíram da
   conta, o feed está trocando nomes ali: o dono precisa de 2 votos a mais que o
   segundo (ou ser o único com votos). Sem saber de quem é a tela de quem plantou ou
   desativou, o round sai com o objetivo **sem dono** ("?" nas 5 colunas). Visto
   nos trechos SR 6/22, DZ Acad 6/11 e 5F 6/3 (plant nosso), C9 6/29, M80 6/23 e
   CAG 6/28 (desativação nossa) e M80 9/6 (plant deles). No JJ 12/11 (os 3
   mapas, 36 rounds conferidos pelo analista): os 5 plants nossos com o nome
   certo (Border round 3 Hotancold, Labs round 10 GMZ e round 12 Atom, Lair
   round 8 GMZ e round 9 Hotancold) e nenhum Objetivo nos outros 31 rounds; a
   leitura dos três mapas está em `tests/objetivo_reais` e nenhuma versão pode acertar menos
   (`tests/test_objetivo_reais.py`). No SSG 6/16 e no M80 6/15 o analista
   conferiu os 8 rounds com Objetivo, um a um, e os 8 saem com o nome certo
   (SSG 6/16: Consulate round 4 Spiritz e round 5 Hotancold, Fortress rounds 2 e
   3 Hotancold, Labs round 8 GMZ, todos plant, e Labs round 6 desativação do
   Spiritz; M80 6/15: Consulate round 8 plant do Kason e Labs round 5
   desativação do Spiritz); também estão em `tests/objetivo_reais` (os outros
   rounds dessas duas lives não foram conferidos um a um e não são cobrados).
   **O ícone do placar (TAB) diz o que aconteceu, a barra de cima diz quem.**
   Na linha do tempo do placar, o **losango** aparece em todo round em que o
   desativador foi plantado (mesmo que o round acabe na eliminação depois); a
   **mira** e a **ampulheta** garantem que ninguém plantou. Com o ícone e o
   nosso lado lidos: mira ou ampulheta = nenhum Objetivo no round, mesmo que a
   barra de cima tenha visto um vermelho; losango no ataque = o plant foi nosso
   (se a barra de cima não achou o plant de ninguém, sai sem dono, "?");
   losango na defesa com o round ganho = desativação nossa; losango na defesa
   com o round perdido = plant deles, nada nosso. O nome continua vindo só da
   barra de cima. O motivo lido no banner do próprio round ("DEFUSER DISABLED"
   num round ganho, "FAILED TO PROTECT THE DEFUSER" num perdido, "BOMB
   DISARMED" num ganho) vale mais que o ícone: com ele lido, o ícone não é
   usado. **Na live de uma tela só**, em que a barra de cima não é lida, o
   Objetivo sai do ícone ou desse motivo do banner: vazio (ninguém) ou sem dono
   ("?" nas 5 colunas). Desde a 0.17.15, a desativação nossa (defesa ganha com o
   losango ou "DEFUSER DISABLED") ganha o nome pelo replay que o jogo passa logo
   depois do banner (a marca "REPLAY" em cima à direita e o card "WATCHING
   Atom.100T" embaixo à esquerda): só com 3 leituras ou mais do mesmo jogador
   nosso (e 80% das leituras do card), vivo no kill feed; senão continua "?"
   (no ataque o replay não mostra quem plantou; as leituras vão para o
   `leituras.json.gz` e o recorte do card para o `replay_cartoes.npz`). Na grade o mesmo card
   preenche o "?" quando aparece em 2 telas ou mais, e nunca troca um nome: se der outro, o
   resultado.txt avisa ("conferir: o replay dá o ..."). Desde a 0.17.58, se sobra um só vivo
   porque o ícone de outro apagou sem a morte dele no kill feed, e o aparelho está na tela desse
   outro, não na do que sobrou (que também não mostra o aviso amarelo de desativar), o nome não
   sai da barra de cima: é o do replay, ou "?" (DZ 12/1 Kafe round 1). **Na grade**, desde a
   0.17.15, o dono de cada tela é verificado de novo em cada trecho dela: a grade de 4 telas
   nunca é planejada, é alguém que caiu ou fechou a tela, e as telas novas quase não têm
   mortes para dizer de quem são. Toda rearrumação da grade (5 telas viram 4 e voltam, a tela
   cheia no meio, uma grade nova) começa um trecho novo de cada tela que volta, mesmo no mesmo
   lugar e por pouco tempo (a partir de 3 quadros seguidos sem a tela, 2 s: sumiços de até 1,5 s
   são juntados), porque os jogadores podem voltar em outra ordem; sem outra grade vista no
   meio, só o sumiço de mais de 30 s começa trecho novo. Na escolha de
   operador, o card mais à direita da fileira de cards do nosso time é sempre o do dono da
   tela; o nick dele é lido (só o nome-base: Kason.SSG é o Kason; "YOU" nunca vira nome) e
   gravado no `leituras.json.gz` (`dono_card`, mais os trechos de cada tela em `presenca`). A
   tela sem dono ganha o do card com 2 leituras do mesmo jogador no trecho (3 na tela pequena
   da grade de 5; na mesma escolha de operador, o recorte igual a um já lido não é lido de novo
   nem conta outra vez, mas a tela congelada em duas escolhas seguidas conta nas duas), pelo
   menos uma delas bem parecida com o nick (um nick de fora do time, como o de um reserva, não
   vira um dos 5 só pelo tamanho), e o dobro do 2º nome, se as mortes do trecho não apontam
   outro e nenhuma outra tela que esteve junto com ela por 10 s ou mais já é dele (pelo dono da
   live ou pelo card, mesmo um card que sozinho não deu dono à outra tela); o trecho cujo card
   ou cujas mortes contradizem o dono da live fica sem dono ("?"), nunca com outro nome. Cada
   round usa o dono de cada tela nos trechos por onde passaram os quadros que decidem (de 9 s
   antes do plant a 3 s depois dele; na desativação, dos 24 s antes do banner, ou de 6 s antes
   da 1ª morte nossa do round se ela vem antes, a 1 s depois do banner): se o dono da
   tela muda de um desses trechos para outro, ou se a hora cai no vão de uma rearrumação com
   donos diferentes antes e depois, a tela fica sem dono naquele round. Quando isso muda o nome,
   o resultado.txt diz por quê, só com as telas que pesaram ("tela 3: dono Spiritz pelo card
   da escolha de operador", "tela 2: dono não conferido — o card do trecho dá Kason, não
   Atom"). Nas leituras de antes da 0.17.15 nada muda. Round sem placar lido depois dele (muitas vezes o último
   do mapa) e sem esse motivo no banner fica como antes; o mesmo vale para o
   ícone de voto fraco (acima, "Voto firme"). O lado troca depois do round 6,
   como no placar, e a prorrogação fica sem lado.

**Mapa repetido é a mesma partida.** Nunca há mapa repetido num vídeo; se o
mesmo mapa aparece de novo é um **remake**: os rounds de antes continuam valendo
e os da partida recriada (que recomeça do round 1) vêm em seguida. A saída dos
jogadores às vezes gera um "WON/LOST ROUND N" falso, sempre no round
imediatamente antes do remake. Ele só é descartado com três evidências: o
lobby apareceu antes do remake, não apareceu a tela do round seguinte depois
dele (depois de um round verdadeiro ela sempre aparece) **e** o mapa passaria
de 12 rounds. Nos outros casos o round
fica e é marcado para conferir. O mapa sai marcado "teve REMAKE".

A partida recriada às vezes não volta do 0x0: o adversário pode recriar com
outro placar (ex.: 3x0 quando estava 9x2). Se a tela "ROUND N" da partida nova
mostra um número que cabe no que faltava (o jogo novo voltou no round 4 e,
somado ao que já foi jogado, não passa de 12), os rounds dela continuam a
partida: o primeiro round jogado depois do remake é o seguinte ao último antes
dele (SSG 8/30, Border: 11 rounds, remake 3x0, o round jogado depois virou o 12).

Sem a tela do lobby no vídeo, quem prova que a sala foi recriada é o placar (desde a
0.17.58): a partida parou no meio da 2ª metade, a contagem voltou para trás no mesmo mapa
e o placar com que a sala nova abriu é o dos rounds já jogados dessa metade. No Shopify
18/12, a Villa parava no round 7, e os rounds 8 a 12 sumiam. Quando não dá para provar, o
relatório avisa que o mapa pode estar incompleto e diz quais rounds ficaram de fora.

Depois de sair da partida, às vezes os jogadores assistem ao vídeo da própria
partida. Um único banner depois do lobby, sem nenhuma tela "ROUND N" do jogo
(nem antes nem depois dele), não é remake nem round novo: é ignorado e fica
listado no relatório (SR 8/31, Fortress: jogaram até o 11, desistiram do
remake no lobby, e o "ROUND 12" era o vídeo da partida).

**Conferir com os gabaritos.** Em "Gabaritos", clique em **Adicionar
planilhas...** e escolha quantas planilhas de gabarito quiser (dá para escolher
várias de uma vez). O programa reconhece sozinho o tipo de cada aba pelos títulos
e mostra na lista ("W/L, 120 mapa(s)", "bans, 369 mapa(s)", "kills e OPK/OPD,
241 mapa(s)"; "bans e placar final" quando a tabela de mapas tem a coluna RESULT);
uma mesma planilha pode ter abas de vários tipos. Planilha que não é gabarito não entra (aviso na
hora); **Tirar** tira uma, **Tirar todas** limpa a lista.

**Gabarito direto do Google Sheets.** Em vez de um arquivo, clique em **Link do
Google...** e cole o link da planilha. Ela precisa estar compartilhada por link
(no Google Sheets: Compartilhar > Acesso geral > "Qualquer pessoa com o link",
Leitor). O programa baixa a planilha inteira (todas as abas, só os valores) a
cada vídeo que termina, então o que você preencher durante a fila já vale para os
vídeos seguintes. Sem internet, usa a última cópia baixada e avisa no registro de
quando ela é. Se a planilha deixar de estar compartilhada, o aviso diz o que fazer
(e a cópia antiga não é usada). Na lista aparece "planilha do Google (…" com o
fim do código do link; o link inteiro não vai para o `gabarito.txt`.

Com a planilha do Google, as planilhas antigas podem sair da lista (**Tirar**).
Se ficarem, não atrapalham: o mesmo mapa (dia, mapa e adversário) em duas
planilhas é conferido com o da planilha do Google (entre dois arquivos, com o do
escolhido por último), e os mapas que só estão nas antigas continuam valendo. O
mapa com os bans numa planilha e o placar final em outra fica com os dois. Times
de nome parecido no mesmo dia e mapa ("LOS" e "LOS Academy") ficam cada um com o
seu quando uma das planilhas tem a linha dos dois; se uma só tem o "LOS" e a
outra só o "LOS Academy", o programa os toma pelo mesmo time escrito de dois
jeitos. O
mesmo link com outra aba aberta é a mesma planilha (não entra duas vezes).

Se a planilha oficial não pode ficar aberta para quem tem o link, faça uma cópia
que se atualiza sozinha: numa planilha nova, uma aba para cada gabarito, com
`=IMPORTRANGE("link da planilha oficial"; "Nome da aba!A1:AZ")` na célula A1
(com os títulos; o intervalo tem que ir até a última coluna usada: na planilha
única, a Homepage vai até o RESULT, o placar final, que fica depois dos bans, e a
"Dados das Taticas" até as colunas de cada jogador; A1:AZ cobre as duas), clique
em "Permitir acesso" e compartilhe por link só essa cópia. Ela acompanha a oficial com alguns minutos de atraso; a oficial continua
fechada.

**A planilha única (abas "(Scrim) Homepage" e "Dados das Taticas").** Um link só
traz os gabaritos todos: W/L, kills e primeiro duelo da "Dados das Taticas" (um
round por linha) e, da tabela de mapas da "(Scrim) Homepage", os bans (título
DAY | TEAM | MAP | ... | 100T BANS | ENEMY BANS ..., com as siglas nas colunas
ocultas: do ataque, nossos bans de defensores e os deles de atacantes; da defesa,
nossos de atacantes e os deles de defensores) e o placar final do mapa (a coluna
RESULT da mesma linha). As colunas "Ban 1 Nosso"... da
"Dados das Taticas" não são usadas, nem os links de VOD da planilha: os vídeos da
fila continuam vindo do que você cola ou importa. Conferido com as planilhas
antigas: bans iguais em 364 de 369 mapas (os outros 5 foram corrigidos na
planilha nova), kills e primeiro duelo iguais em todos os rounds que as antigas
tinham.

- **W/L**: um round por linha, Team Name | Round Number | Mapa | W OR L | Date
  (os títulos podem estar em qualquer ordem, e em português também).
- **Bans**: um mapa por linha, DAY | TEAM | MAP e, a partir da primeira coluna
  com "BANS" no título, os 12 bans: nossos 3 de defensores, os 3 deles de
  atacantes, nossos 3 de atacantes e os 3 deles de defensores, seja qual for o
  lado em que se começou (a mesma ordem das colunas de bans do programa).
  Maiúsculas e minúsculas tanto faz; `-` = não baniu; `?` ou em branco = não
  conferido. Pode haver colunas entre os grupos (o placar de cada lado) e uma
  coluna vazia entre um ban e outro (a dos ícones): cada um dos quatro títulos com
  "BANS" tem 3 bans, em colunas seguidas ou uma sim, uma não (o mesmo jeito nos
  quatro: vale o que acha mais siglas nas linhas de mapa; uma anotação solta, um
  ban ainda em branco em todos os mapas ou uma cópia cortada antes do último ban
  não desalinham os outros). Tabela com número do round (um round por linha) nunca
  é lida como gabarito de bans.
- **Placar final**: na mesma tabela dos bans (um mapa por linha), a coluna
  **RESULT** (ou Resultado, Placar, Score), com o placar do mapa e o seu time
  primeiro: "7x5" = ganhou de 7 a 5 ("7 X 5" também vale; "7-5" e "7:5" só em
  célula de texto, porque digitados numa célula comum a planilha os transforma em
  data e hora). Célula preenchida com outra coisa ("8x7 OT", uma data) deixa o mapa
  "sem conferência" e o aviso diz o que ela tem; "0x0", "0", "-", "?" e "x" contam
  como em branco. É conferido com o **Placar final** do programa (os W contra os L do mapa), no
  mesmo dia, mapa e adversário dos bans: o programa acha a linha do mapa e tira
  dela os bans e o placar. Linha só com o placar (bans ainda em branco) já é
  conferida; o que a linha do mapa não tem fica "sem conferência" (nunca vem da
  linha de outro time ou de outro dia). O mesmo mapa duas vezes no dia contra o
  mesmo time (duas linhas com bans diferentes) fica sem a conferência do placar
  quando só uma das linhas tem o RESULT. Round que o
  programa deixou com "?" ou não achou faz o placar sair ERROU. Planilha de bans
  sem essa coluna continua valendo só para os bans.
- **Kills** (a aba "Dados das Taticas"): um round por linha, Team Name | Round
  Number | Map | W OR L | Date | OPK OR OPD | Nome e, para cada jogador, Kills |
  Died | Objetivo (Atom, GMZ, Hotancold, Spiritz, Kason), com o OP e o 1vX de
  cada um no fim. OPK OR OPD e
  Nome são o primeiro duelo do round: o jogador nosso que fez a primeira
  kill (OPK) ou que foi a primeira morte (OPD). Os kills só são conferidos nos
  mapas que têm algum kill ou morte marcado (as linhas ainda não assistidas vêm
  com as caixinhas desmarcadas), e o primeiro duelo, nos rounds com OPK ou OPD
  ("Not in the VOD" e "Not Played" ficam de fora). Só confere os vídeos
  analisados com "Ler kills e mortes". As colunas são achadas pelos títulos, em
  qualquer ordem (OP antes de Died, 1vX no fim...). Round em que o primeiro duelo
  não fecha com os kills (OPK de quem não tem kill, OPD de quem não morreu) tem os
  kills pela metade ou errados: só o primeiro duelo dele é conferido. Jogador com
  mais de 5 kills num round é o total do mapa digitado num round só: o mapa fica
  sem a conferência dos kills (o primeiro duelo continua). Mais de 5 kills do time
  num round, com cada jogador em 5 ou menos, tira só aquele round.
  **Objetivo** (a caixinha de quem plantou ou desativou no round): conferido à
  parte, em todo round do mapa, sempre (desde a 0.17.14). Round que o analista
  não preencheu, planilha sem as colunas do Objetivo ou mapa sem a partida na
  planilha de kills contam como "ninguém plantou nem desativou". Só três marcas:
  **ACERTOU** quando os dois dizem o mesmo (ninguém nos dois, ou o mesmo
  jogador; plant e desativação valem igual: a planilha só tem a caixinha), e
  também quando o programa viu o plant ou a desativação sem saber de quem foi
  ("?") num round em que o gabarito tem o nome de alguém; **ERROU** com jogador
  errado, ou plant do gabarito que o programa não viu ("ERROU: não lido" no
  round sem o Objetivo lido); **CONFERIR** (não é erro: a caixinha pode só não
  ter sido marcada) quando o programa tem um plant ou uma desativação e o
  gabarito ninguém: a bola laranja na janela, e "CONFERIR: Kason Objetivo" (ou
  "CONFERIR: ?") em laranja na planilha; esses rounds não entram na conta dos
  acertos. Round em que o programa não leu o Objetivo (numa tela só, o último
  do mapa costuma ficar sem o ícone) e em que o gabarito não tem nome é acerto.
  Round que não está no vídeo (NOT IN THE VOD) fica fora da conferência dos
  kills, do primeiro duelo e do Objetivo (o W/L dele continua conferido).

Depois de cada vídeo, o programa procura a mesma partida: mesmo mapa, mesmo
adversário (o do título do vídeo; por nome, abreviação ou iniciais: "C9" acha
"Cloud9") e mesma data (a de publicação da live, ou a da lista para as lives do
Japão; 1 dia de diferença é aceito); gabarito de
outro time nunca é usado. Ele
mostra **ACERTOU** (verde) ou **ERROU** (vermelho) antes de cada mapa, e
**bans ACERTOU / bans ERROU** quando há gabarito de bans, o **Placar** (o placar
final) quando a planilha tem a coluna RESULT, e o mesmo para os
**kills** e o **OP** (primeiro duelo) com a planilha de kills, e para o **Obj**
(Objetivo: quem plantou ou desativou). Desde a 0.17.14 a tabelinha tem sempre as
6 colunas (W/L, Placar, Bans, Kills, OP, Obj), em todo vídeo conferido: — = sem
gabarito daquilo para o mapa. O Obj nunca fica com —: ✔ também quando ninguém
plantou nem desativou no programa e no gabarito (ou o gabarito não tem o
round); **● laranja** = o programa tem um plant ou uma desativação que o
gabarito não tem (para conferir: não é erro); clique para ver o que
ficou diferente (rounds, o placar: "programa 6x6, gabarito 7x5", ou quais bans:
"Nosso DEF 2: programa WAM, gabarito MAV"), o que também fica no `gabarito.txt`. Rounds em branco no gabarito não são
conferidos. Ban que o programa não viu (`?`) e o gabarito tem conta como erro,
como o round que o programa não achou. As planilhas de gabarito nunca entram
na análise: elas só são lidas depois, para comparar.

Ao lado de **Abrir planilha geral** (desde a 0.17.23) fica o resumo da fila: quantos
vídeos estão na fila, quantos já foram analisados (e quantos mapas saíram deles), quantos
esperam e quantos deram erro; e, com algum mapa conferido, a mesma tabelinha somada: em cada
coluna (W/L, Placar, Bans, Kills, OP, Obj), quantos mapas acertaram (✔), erraram (✘) e, no
Obj, ficaram com a bola laranja (●). Parar o mouse no título da coluna mostra também quantos
ficaram sem gabarito.

Embaixo dele, **Relógio das kills** (desde a 0.17.53) faz a planilha com a hora e o adversário de cada kill e de cada morte
nossa de um conjunto já rodado (ver "O relógio de cada kill"). Desde a 0.17.56, ele lê também os personagens do nosso time nas lives de
antes da 0.17.53 com a caixa-preta (as rodadas desde a 0.17.49, com várias telas): eles não entram nessa planilha, e vão para
a oficial no **Enviar para a oficial**.

O mapa na planilha pode estar em inglês, abreviado ou em português: "Club",
"Clube" e "Casa de Campo" = Clubhouse; "Labs" = Nighthaven Labs; "Covil" = Lair;
"Banco", "Fronteira", "Fortaleza", "Chalé", "Vila", "Café" etc. Mapa que fica sem
gabarito mostra o motivo no `gabarito.txt` e, quando a planilha tem jogos contra
o mesmo time naqueles dias, quais mapas ela tem (com aviso para nome de mapa que o
programa não conhece). Foi assim que apareceu o "Club" da Falcons 11/04: Bank e
Fortress saíam ACERTOU e o Club, igual ao gabarito, ficava sem conferir.

Se a planilha de gabaritos não for encontrada (foi movida, renomeada ou está
aberta noutro programa), o programa avisa ao começar a fila (escolher a
planilha agora, analisar sem conferir ou não começar) e mostra "Gabarito NÃO
conferido" no quadro de cada vídeo, com o motivo. Ao escolher a planilha de
novo em "Gabaritos", os vídeos que já terminaram são conferidos na hora.

Abreviações de times que o programa conhece. Nos títulos e na planilha de
gabaritos tanto faz a abreviação ou o nome; nas planilhas do programa sai o nome
completo. Um time da lista nunca é confundido com outro da lista: "DZ" não pega o
gabarito da DarkZero Academy.

| Abreviação | Time |
|---|---|
| SR | SHOPIFY (ou Shopify Rebellion) |
| 4F, FF, 4FUN | PACKER |
| 5F | FIVE FEARS |
| C9 | CLOUD9 |
| WC | WILDCARD |
| FLC | FALCONS |
| TL | TEAM LIQUID |
| DZ | DARKZERO |
| DZ AC, DZ ACAD | DARKZERO AC (ou DarkZero Academy) |
| OL | OUTLAST |
| FX | FLUXO |
| CAG | CYCLOPS |
| HKM, HKKM | HAKIKIMORI |
| ALX | AELIX |
| ADAK, WBG | WEIBO |
| BFX | FEARX (ou BNK FearX) |

Se o título tem algo solto depois do time ("x 5f dbnhdbhcbhb"), vale o time
da lista do começo do nome ("5f" → FIVE FEARS), a não ser que a palavra
seguinte seja de outro time do clube ("TL ACADEMY" fica como está).

A planilha é lida só depois da
análise, para comparar: ela nunca entra na análise.

**Remake e partida nova só com o lobby.** Para recriar a partida (ou começar
outra), os jogadores voltam ao lobby da partida personalizada (PLAY / BACK /
CUSTOM GAME / ENEMY TEAM / YOUR TEAM). Quando a numeração dos rounds volta para
trás ou se repete, o programa procura essa tela no vídeo naquele trecho (só
ali, então quase não custa tempo). Não bastam as palavras: vale o arranjo do
lobby (BACK no canto, CUSTOM GAME no centro, os dois times nas pontas), visto
em dois momentos diferentes. Lobby encontrado: é partida nova ou remake, e o
relatório mostra em que ponto do vídeo ele apareceu, com a imagem da tela
(lobby antes do primeiro round do mapa = partida criada; no meio = REMAKE). Sem lobby: foi número
de round mal lido (ex.: "ROUND 11" lido como "ROUND 1"), e o round é só
renumerado, sem REMAKE e sem descartar nada. Exceção: partida nova depois de
mais de 7 minutos sem nenhum banner é aceita mesmo sem ver o lobby (troca de
mapa). Para voltar ao comportamento antigo: `--sem-lobby`.

**Remake só da 2ª metade.** Os lados trocam depois do round 6. Com remake
depois disso, o jogo novo costuma recriar só a 2ª metade: refaz às pressas os
rounds já jogados dela (ex.: o 7 e o 8, voltando a 1-1) e segue, e o round N do
jogo novo é o round 6+N (vai só até o 6). O programa trata assim todo remake
depois do round 6 em que o jogo novo volta direto no round seguinte aos já
jogados da 2ª metade (ex.: 9 rounds jogados, jogo novo voltando no "ROUND 4").
Se o jogo novo recomeça do round 1, é remake da 2ª metade só se o placar dele
bater com os rounds já jogados dela. Os rounds refeitos não contam de novo: vale
o resultado original, e eles ficam em "Descartados". A exceção é o último round de
antes do remake que acabou sem duelo, porque o outro time saiu do jogo: dele nada
conta, e as kills, as mortes, o primeiro duelo, o Objetivo, a bomb, os personagens
e o link são os do refeito. Desde a 0.17.53, vale também quando eles saem ainda na
escolha de operador, antes de a ação poder começar. Essa exceção é só da grade: na live de
uma tela só, o round fica com o que o feed do original mostrou.

**Último round de antes do remake jogado de novo (desde a 0.17.53).** Se o placar
prova que ele não valeu, dele nada conta: as kills, as mortes, o primeiro duelo, o
Objetivo, a bomb, os personagens e o link são os do refeito. A prova é o jogo novo
abrir com o placar de antes do round (a tela "ROUND N" em 2 ou mais telas da grade,
sem nenhum placar com menos rounds antes dela), com o round logo em seguida, e a
tela do round seguinte nunca ter aparecido no jogo de antes. DZ ACAD 7/13, Chalet
round 9: alguém caiu, todos saíram, e o "WON ROUND 9" de 28:47 veio da saída; o jogo
novo abriu em 2-0 (os rounds 7 e 8) em 34:41, e o round de verdade acabou em 38:44.
Sem essa prova (o round 7 refeito, que não tem placar na abertura), vale o refeito só
quando o feed do original foi lido e não tem kill nem morte nossa. Se o feed do refeito
não foi lido (leitura antiga, vídeo em tela cheia), as kills continuam as da tentativa
abandonada, e a coluna "Conferir kills" avisa. O round seguinte sem banner lido (o 10
dessa live) é lido a partir do fim do refeito.

**Placar recriado errado.** Num remake, quem recria a partida pode errar o
placar (ex.: 1-2 em vez de 2-1). Nesses casos sempre valem os rounds analisados
no vídeo, não o placar nem a linha do tempo do jogo recriado: o placar do jogo
recriado passa a contar só a diferença, a partir do placar certo, e o round do
remake ganha a observação "o jogo novo voltou com o placar 1-2, mas os rounds
7-9 tinham ficado 2-1: valem os resultados originais".

**Remake sem round falso.** Se os jogadores saem no começo de um round e nenhum
banner falso aparece, a prova do remake é a tela "ROUND N" aparecendo de novo,
com o lobby no meio: o round N recomeçou (mesmo que o placar recriado esteja
diferente; aí vale o dos rounds analisados).

**O link do round 1 depois de uma partida abandonada (desde a 0.17.59).** Se a partida começou, foi
abandonada e refeita, o link do round 1 abre na que valeu: nada do que veio antes do último lobby, nem da
ação que começou e não chegou ao banner, conta para achar o começo (nem os bans, nem a tela "ROUND N", nem
o começo do vídeo). Sem ban nem "ROUND N" lidos depois do lobby, o começo é a última vez que as telas
mostraram o lobby com os dois times (C9 2/12, Labs: abria na partida abandonada, 3 minutos antes). Só vale
para vídeo rodado de novo.

**O link do round 1 com pausa nos bans ou escolha de 30 segundos (desde a 0.17.60).** O começo do round 1 sai da
revelação dos bans ou do relógio. Numa pausa a revelação só vem quando ela acaba (WC 22/5 Fortress: 52 s depois de o
relógio do primeiro ban zerar), então vale a hora em que esse relógio zeraria, menos 26 s. E em treino a escolha de
operador pode contar 30 s em vez de 45 (Tryout 5/5): ela não é mais confundida com a dronagem, o que fazia a partida
parecer refeita e levava o link para a frente. Quando o relógio já aparece parado desde o começo (TL 3/11 Villa), o
link do round 1 ainda sai atrasado.

**Replay / highlight na tela.** Se um jogador assiste a um replay ou highlight
(até do mesmo jogo), os banners dele aparecem no vídeo. Ao vivo, dois banners de
rounds diferentes nunca vêm com menos de 1 minuto entre eles, e cada round
aparece em várias telas da grade; banner colado em outro e visto numa tela só é
ignorado. Também não é remake um round "jogado de novo" que aparece numa tela
só quando o original apareceu em várias, a não ser que a tela de abertura prove que
ele foi jogado de novo (veja "Remake com o placar recriado"). Os ignorados ficam listados
no relatório. (Em vídeo de uma POV só essa regra não vale.)
Highlight assistido **ainda no lobby** (5F 6/8, Lair: "WON ROUND 5" um minuto
depois do lobby, visto em 3 telas do highlight): se o primeiro banner depois do
lobby não é do round 1, o programa olha se o lobby ainda estava na tela (em
outra POV) junto com o banner. Se estava, ninguém está jogando: o banner é
ignorado (sair do lobby, carregar, escolher operador e a preparação levam bem
mais de 1 minuto). Mesmo sem ver o lobby junto com o banner (5F 6/8 na 0.14.11:
o lobby em 50:59 e 53:08, o "WON ROUND 5" em 52:05): banner menos de 2 minutos
depois de o lobby aparecer, com outro número que não o round 1 (ou a sequência
dele, para os rounds refeitos às pressas num remake) nem a continuação da partida
de antes (recriada com o placar, ela segue a numeração; no 5F 6/8 o Kafe já tinha
acabado no round 12), é ignorado. Nas lives gravadas, o primeiro banner de verdade
veio no mínimo 3 minutos depois do lobby.
Highlight **antes do mapa começar sem o lobby à vista** (CAG 7/5: "ATTACKERS WON
ROUND 2" numa tela, depois o Labs começa com "LOST ROUND 1" em 3 telas): banner
visto numa tela só, que não continua a sequência, e logo depois um banner visto
em várias telas com número menor (e confirmado pelo round seguinte), sem lobby no
meio: o de uma tela só é ignorado. Ao vivo o número nunca volta sem lobby.
**Mapa fantasma**: um "mapa" com só 1 ou 2 banners, cada um visto numa tela só, e
nenhum placar com o nome do mapa (Zakkilla 7/15: uma live da Twitch de R6 aberta
na tela de alguém entre dois mapas) é ignorado.
**Round 13 depois do 12** (SSG 7/31: um jogador demorou para sair e "ganhou" o
round 13 sozinho): numa partida de 12, banner do round 13 logo depois do round 12
não é round nem mapa novo, é ignorado. O mesmo vale para o **round 12 de novo**
logo depois do fim, sem lobby no meio (OL 9/7: 1 minuto depois do fim do Labs, os
jogadores viam o vídeo da partida, com "WON ROUND 12" em 3 telas): um mapa novo
não chega ao round 12 em minutos, e sem lobby não houve remake.
**Banner de espectador** ("ATTACKERS WON ROUND 10", "DEFENDERS WON ROUND 8"):
no jogo de quem está jogando, o banner diz "WON/LOST ROUND N", do ponto de vista
do time. O banner com o lado na frente é o de quem assiste (vídeo de campeonato,
replay, live de outro time na tela) e não diz se o nosso time ganhou: é sempre
ignorado (5F 9/28, Kafe: um vídeo de campeonato antigo virava o round 10; SSG 9/22
pt 1, Bank: uma live assistida virava os rounds 15 e 16). Nas 59 lives conferidas
com as leituras gravadas, nenhum banner assim era do jogo ao vivo.

**A própria live aberta no navegador (desde a 0.17.61).** Quem grava abre a live no YouTube no meio da partida e volta
a um round já jogado, às vezes do mapa anterior: o banner antigo aparece em todas as telas da live dentro do navegador,
e nada nele é diferente do verdadeiro. No TL 1/11 Chalet, o "LOST ROUND 12" do mapa anterior, visto durante o round 5,
tomou o lugar do round 12 de verdade. O que decide é a contagem: um banner que pula rounds, quando logo depois a
contagem continua de onde estava, sem lobby no meio, só foi assistido. Ele não vale se não houve tempo para os rounds
pulados (um round não acaba em menos de 110 s: de 4.813 pares das lives guardadas, 4 vieram em menos). Se houve tempo,
ou se a partida recomeçou de verdade, o banner fica. O que foi só assistido também não corta mais o trecho do
kill feed, dos personagens, da bomb nem do TAB do round seguinte.

**Último round do mapa.** Se depois do último round encontrado aparece a tela
do round seguinte (ex.: "ROUND 12 / 2 | 9"), o programa reanalisa os minutos
seguintes atrás do banner que escapou. Também reanalisa quando o mapa acaba
perto do total, mas antes (ex.: 11 rounds de 12): no último round às vezes só um
jogador fica na partida, e o banner aparece numa tela só (ele vale). Esse trecho
é visto com 12 quadros por segundo (a varredura usa 2, a reanálise comum 1): quem
sai da partida logo depois do banner tira a tela da grade, e o banner pode ficar
só uma fração de segundo (Arial 7/10, Kafe: 0,13 s).

**Linha do tempo do placar.** O placar (o mesmo do TAB, que também aparece
depois de cada round) tem no topo, ao lado do nome do mapa, uma célula por
round na cor de quem venceu: em cima = nós, embaixo = eles. Ela só é usada
quando bate com os números do placar, e para cada round valem as leituras feitas
logo depois dele. Assim ela confere cada round e resolve os que ficaram em
dúvida, inclusive os de antes do começo da gravação.

**TAB aberto na fase de bans, na escolha de operador ou na preparação.** Nessas
telas a barra de cima também diz "YOUR TEAM a | b ENEMY TEAM", e havia dois
"YOUR TEAM" na tela: o placar ficava sem leitura (M80 10/12, Fortress, 3-3).
Agora, se o par de rótulos de sempre não der placar, o programa tenta os pares
com a cara do placar (um rótulo logo em cima do outro, na mesma coluna e da
mesma largura). Por um desses pares ele lê o placar, o nome do mapa e o ícone,
mas não a linha do tempo de W e L (no fundo claro dessas telas ela sai com
células a mais ou na fileira errada), e o 0-0 continua sem leitura.

**Remake com o placar recriado.** Às vezes a partida é recriada já com o placar
(ex.: 2-1) e segue do round em que parou. A saída dos jogadores pode gerar um
"WON/LOST ROUND N" falso e um placar falso por alguns segundos; quando o mesmo
round N aparece de novo minutos depois, com o lobby no meio, o primeiro é descartado e o placar
entre os dois é ignorado. Como o lobby recriado pode mostrar os rounds antigos
em outra ordem, a linha do tempo dele só vale para os rounds jogados depois.
O link, as kills, o 1º duelo, a bomb e os personagens são os do round jogado de
novo, a partir da tela "ROUND N" que vem depois do lobby: nada da tentativa
abandonada conta. A prova de que ele foi jogado de novo é essa tela em 2 ou mais
telas da grade: aí vale mesmo com o banner lido numa tela só (SSG 17/8, Kafe round
5: o falso em 2 telas em 15:04, o de verdade em uma em 21:21). O placar seguinte,
se foi lido, tem de ter só o ponto desse banner a mais; sem ele (o último round do
mapa não tem a tela "ROUND N+1"), a tela de abertura basta. Se o banner de verdade
não foi lido em tela nenhuma (5F 7/7, Labs round 3), o falso sai do mesmo jeito, e o
resultado vem do placar, ou fica "?" se ele não foi lido. No último round do mapa, sem
o banner de verdade, o programa não troca nada (a tela pode ser de uma partida assistida
depois): a observação do round pede para conferir.

**Gravação que começou com a partida em andamento.** Toda partida começa em
0-0, então o primeiro placar que aparece no vídeo diz o que aconteceu antes:
3-0 significa que os rounds 1, 2 e 3 foram W (0-3: L L L). Se for misto (ex.:
2-1), a ordem vem da linha do tempo do placar; se ela não for lida, esses
rounds saem como `?`. Nas planilhas esses rounds ficam com "NOT IN THE VOD" na
coluna Observação (o Resultado continua só com a letra), para ficar claro que
não estão no vídeo; no botão "Copiar W/L" de um mapa (uma coluna só) vai do lado da
letra (`L NOT IN THE VOD`); na janela aparecem com `*`.

Round sem banner no começo do mapa só é "NOT IN THE VOD" se nada no vídeo mostrar
esse round ainda por jogar. Se um placar lido mostra o round N ainda não jogado
(ex.: TAB 0-0 antes do "LOST ROUND 1" que não foi lido), o round está no vídeo:
o resultado vem do placar e a observação fica "banner não encontrado no vídeo".
Round decidido pelo placar sem banner também ganha uma segunda procura curta pelo
banner, no minuto antes da tela "ROUND N+1".
A tela "ROUND N+1" do round seguinte também prova que o round N terminou no vídeo
(ela aparece ~11 s depois do banner): vista pelo menos 30 s depois do começo do
vídeo, o round N não é "NOT IN THE VOD", mesmo sem o banner lido (SSG 9/20,
Fortress: "LOST ROUND 1" em 2:37 não lido, "ROUND 2 / 0 | 1" lida em 2:48; SR 9/3,
Border). Live que começa com a partida em andamento (pt 2) não tem essa tela dos
rounds de antes.

**Jogo recriado sem o lobby no vídeo.** Se a numeração volta (ex.: "WON ROUND 2"
depois do round 7) sem lobby encontrado, os números são corrigidos pela
sequência, mantendo a distância entre os lidos: 2, 3, 5, 6 depois do round 7 viram
8, 9, 11, 12 (o 4 do jogo novo não foi lido, então o 10 fica sem banner). Com 2 ou
mais rounds assim, é remake: os placares do jogo novo (que contam desde o começo
dele) são somados ao placar de antes do round em que ele voltou, e decidem o round
sem banner (DZ 9/15, Villa: a tela "ROUND 5 / 2 | 2" do jogo novo + o 4-2 de
antes = 6-4 depois do round 10, que foi L).

**As telas não precisam estar sincronizadas.** Os rounds são identificados pelo
número do banner e pela soma do placar, não pelo horário de cada tela.

## Instalação (Windows)

1. Abra a página de **[Releases](https://github.com/luizfernandomodesto/SIEGE/releases/latest)**
   (logado no GitHub) e baixe o **`R6Rounds-Setup-….exe`** em "Assets".
2. Abra o arquivo. Se aparecer "O Windows protegeu o computador", clique em
   **Mais informações → Executar assim mesmo** (o instalador não tem assinatura
   digital paga, por isso o aviso).
3. Siga o instalador. **Não precisa instalar Python nem mais nada**: Python,
   OCR, ffmpeg, yt-dlp e Deno já vêm dentro. Não pede senha de administrador.
4. Abra o **R6 Rounds** pelo menu Iniciar (ou pelo atalho na área de trabalho).

## Atualização automática

A partir da versão 0.6.0, ao abrir, o programa confere se há versão nova na
página de Releases. Se houver, pergunta se pode atualizar: baixa o instalador,
instala sozinho (sem perguntas) e abre de novo. Também dá para conferir na hora
no botão **Verificar atualização**. (Quem está numa versão anterior à 0.6.0
precisa instalar a 0.6.0 manualmente uma vez.) O yt-dlp embutido (o que baixa
do YouTube) se atualiza sozinho a cada análise.

Logo depois de atualizar, o antivírus pode prender por alguns segundos um
arquivo novo do programa ("O arquivo já está sendo usado por outro processo").
Desde a 0.13.10 o programa espera e abre de novo sozinho (até 6 vezes, 3 s
entre elas) em vez de fechar com erro.

O repositório é público: a atualização não precisa de nada. Um token colado
quando ele era privado pode ficar (se vencer, o programa tenta sem ele).

**Se o repositório voltar a ser privado:** o GitHub só mostra os Releases de um
repositório privado para quem tem acesso, então o programa precisa de um *token
de leitura*, colado uma única vez (ele pede na primeira vez que abrir):

1. No GitHub, logado: foto do perfil → **Settings** → **Developer settings** →
   **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Nome: `R6 Rounds`; validade: a que preferir (ex.: 1 ano).
3. **Repository access** → *Only select repositories* → `SIEGE`.
4. **Permissions** → *Repository permissions* → **Contents: Read-only** (só isso).
5. **Generate token**, copie e cole na janela do R6 Rounds.

Esse token só consegue *ler* este repositório; fica guardado em
`%APPDATA%\R6 Rounds\config.json`.

## O que fica no seu PC

| Onde | O quê | Quando some |
|---|---|---|
| `%LOCALAPPDATA%\Programs\R6 Rounds` | o programa | ao desinstalar (cada atualização substitui os arquivos, sem restos) |
| `Documentos\R6 Rounds\resultados` | os resultados (`mapaN.txt`, relatório, imagens dos banners) | só se você apagar: são seus |
| `%LOCALAPPDATA%\R6 Rounds\videos` | o vídeo baixado, durante a análise | sempre, ao terminar, também se der erro; sobras de análises interrompidas são apagadas na próxima abertura, se tiverem mais de 6 horas |
| pasta temporária do Windows | o instalador de uma atualização | na abertura seguinte do programa |
| `%APPDATA%\R6 Rounds\config.json` | suas opções, o token do GitHub e a ligação com a planilha oficial (o link, o endereço do script e a chave). Ao lado ficam uma cópia (`config.json.bak`), usada se ele estragar, e o estragado (`config_estragado.json`) | ao desinstalar |
| `%APPDATA%\R6 Rounds\regioes_tiers.json` | o Tier e a região de cada time, da aba "Regiões e Tiers". Ao lado fica a cópia da vez anterior (`regioes_tiers.json.bak`) | ao desinstalar |

## Uso

1. Cole o link da live na tabela **Fila de vídeos** (ou clique em **Arquivo...**
   para um vídeo do computador). Para analisar vários, clique em
   **+ Adicionar vídeo** e cole o próximo link na linha nova; eles são
   analisados em ordem (dá para adicionar mais enquanto a fila roda).
   **Scrim nova** (desde a 0.17.62): a caixinha à esquerda do link. Marque nos
   vídeos de scrim que ainda não está na planilha: o **Enviar para a oficial**
   também põe os mapas dela na Homepage (veja "Scrim nova" mais abaixo). Ela
   começa desmarcada, e dá para mudar mesmo com o vídeo já pronto.
   **Uso do computador:** "Leve" (o padrão) analisa um vídeo por vez e usa no
   máximo um terço do processador (12 núcleos: 4), com prioridade baixa: o PC
   fica folgado, mas a fila demora mais (cerca de 2 a 2,5 vezes). "Rápido" usa o
   computador todo: em PC com 6 núcleos ou mais, dois vídeos são analisados ao
   mesmo tempo e as linhas do log levam o número do vídeo na fila (`[3] ...`).
   O resultado de cada vídeo é o mesmo nos dois.
   Cada linha mostra a situação (na fila, baixando, analisando, pronto, erro) e
   pode ter seu próprio trecho (início/fim). Um vídeo com erro não para a fila:
   clique em "Erro" para ver o motivo.
   **Nome do conjunto** (em cima da fila, ex.: "julho"; obrigatório desde a
   0.17.16: sem ele a fila não começa): os resultados de todos os vídeos da fila
   ficam juntos em `resultados\julho\`, com a planilha geral do conjunto, em
   **subpastas de 4 em 4 vídeos**: `julho_parte_1`, `julho_parte_2`... Cada
   vídeo entra na subpasta da vez quando a análise dele termina (na ordem em que
   os vídeos ficam prontos, não na ordem da fila). Vídeo que dá erro antes de
   gravar os arquivos não ocupa lugar: a pasta dele sai e a vaga fica para o
   próximo que terminar. Quando os 4 vídeos de uma subpasta terminam (com o
   gabarito e as planilhas), o log avisa "Parte 1 do conjunto pronta (4 vídeos):
   ... Pode mandar essa pasta." e a subpasta ganha uma cópia do `registro.txt`
   (com o log dos vídeos dela, erros incluídos): é só zipar e mandar a subpasta,
   sem escolher vídeo por vídeo. Um vídeo cuja conferência com o gabarito dá
   erro depois de gravar os arquivos fica na subpasta (a linha dele mostra o
   erro). No fim da fila, a última subpasta fica pronta mesmo com menos de 4
   vídeos; rodando a fila de novo no mesmo conjunto, os vídeos novos vão para
   uma subpasta nova, e um vídeo analisado de novo volta para a subpasta em que
   já estava, que no fim da fila é avisada "pronta de novo ... Pode mandar essa
   pasta de novo.". Nome repetido não é aceito. (Pela linha de comando,
   `--conjunto` continua opcional e sem subpastas.)
   **Muitos vídeos de uma vez:** clique em **Importar planilha...** e escolha
   uma planilha com um link por linha (Excel .xlsx, Google Sheets baixado como
   .xlsx ou .csv, .ods, .csv ou .txt; vale também o link "por trás" do texto da
   célula). **Vídeo repetido** não é analisado duas vezes: links do mesmo vídeo
   com outro horário (`...?si=...&t=3064` e `...?si=...&t=6505`) contam como um
   só; na planilha ele entra uma vez, e se for digitado de novo na fila a linha
   fica "Repetido (= linha N)".
   **Data do vídeo** (gabarito e planilhas): o dia em que a live começou, no
   horário do seu PC. As 10 lives jogadas no Japão (31/10 a 05/11) já estão no
   programa com a data certa de cada uma (Weibo 31/10; LOS e Team Liquid 01/11;
   LOS e Virtus Pro 02/11; FearX e Team Liquid 03/11; Cyclops e FaZe 04/11;
   Falcons 05/11), pelo link: não há nada para marcar. Nenhum outro vídeo é do
   Japão. A live do Arial com "07/10" no título foi no dia 12/07 (a data do
   gabarito): ela também já está no programa com a data certa.
   **Round com o resultado fixado** (uma live só, pelo link): no Shopify 6/4,
   Bank, o vídeo mostra "WON ROUND 12" (8x4) e o resultado que vale é derrota
   (7x5). Nessa live o programa lê o vídeo, e depois troca a letra desse round
   para L: o mapa sai 7x5 e a conferência com os gabaritos acerta. O
   `resultado.txt`, o relatório e o `rounds.csv` avisam "resultado fixado pelo
   analista para esta live: L (o vídeo mostra W)"; kills, mortes e Objetivo do
   round continuam os do vídeo. Na planilha geral (refeita ao clicar em "Abrir
   planilha geral" e ao fim de cada análise) vale também para a pasta dessa live
   analisada em versão antiga; a planilha e o relatório da própria pasta só mudam
   analisando o vídeo de novo.
   **Ban dado pelo analista** (uma live só, pelo link): no Outlast 7/9, Lair, a sala
   foi recriada com a Mira no lugar do Kaid. Vale o Kaid no mapa inteiro, sem alerta.
2. Vídeo **privado** não precisa de nada na janela: o programa tenta sozinho (veja
   "Vídeos privados" abaixo). Basta estar logado no YouTube no Firefox.
3. Clique em **Analisar fila**. Quando cada vídeo termina, aparece em
   "Resultados" cada partida com o placar e, na frente dela, os botões de copiar
   as colunas daquele mapa, uma linha por round: **Copiar OPK/OPD** (OPK OR OPD e
   Nome do primeiro duelo, 2 colunas, nessa ordem), **Copiar W/L**, **Copiar data**
   e **Copiar Killfeed / objetivos** (as colunas X a AL da `planilha.xlsx`: Kills,
   Died e Objetivo de cada jogador). Clique na célula do round 1 na planilha e cole
   (Ctrl+V). Os dois dos kills só aparecem com "Ler kills e mortes"; botão apagado =
   nada para copiar naquele mapa (passe o mouse para ver o porquê). Se a janela for
   estreita para eles caberem na frente do mapa, descem para a linha de baixo dele.
   Ao lado deles, **Enviar para a Homepage** manda só aquele mapa. Embaixo dos mapas:
   **Abrir planilha**, **Enviar para a oficial** e **Enviar todos para a Homepage**
   (veja "Enviar para a planilha oficial" abaixo), **Abrir relatório** e
   **Abrir pasta**.
4. **Abrir relatório** mostra a imagem do banner de cada round, o placar e o
   link para aquele momento do vídeo.
5. A aba **Alertas (N)** mostra o que o programa desconfiou em cada vídeo (veja
   "A aba Alertas" logo abaixo).
6. Embaixo dos botões de cada vídeo sai o **veredito da live**: "Conferida: pode enviar para a oficial" ou "Olhe N rounds antes
   de enviar", com a lista dos rounds (veja "O veredito da live").

Os resultados ficam em `Documentos\R6 Rounds\resultados`.

**Modo escuro:** o botão com a lua, no alto da janela (ao lado de "Verificar
atualização"), deixa a janela escura; no modo escuro ele vira um sol, que volta
para o claro. A escolha fica salva para a próxima vez. Os dois modos têm a
mesma proporção: botões, campos e caixas do escuro têm o tamanho que têm no claro.
A caixa de marcar é a mesma nos dois: quadradinho com ✓ (no escuro era um X).

## A aba "Alertas" (desde a 0.17.62)

Quando um vídeo termina, o programa confere a conta de cada round e guarda o que não fecha. A aba mostra, por vídeo e mapa: o
round, o quê (Kills, Bomb, 1º duelo...), o que ele leu, por que desconfiou e a hora no vídeo. A conferência só marca: nenhum
valor lido muda por causa dela.

- **"?"**: o programa não soube. A célula vai com "?" para a oficial, e a resposta você dá lá. A bomb nunca é deduzida: a que não
  apareceu, ou a que não é daquele mapa, é sempre "?".
- **conferir**: ele leu, e alguma conta estranhou (por exemplo, 6 mortes deles no round, ou uma kill bem depois da morte de quem
  matou). O valor lido vai para a oficial; confira aquele round no vídeo.
- **só para saber**: vem escondido. Marque a caixinha para ver. Desde a 0.17.64, o round em que a partida foi recriada (remake) e
  que não tem outra dúvida, com o W/L confirmado pelo placar, fica aqui.

Desde a 0.17.63, na live em grade, o programa também **relê o kill feed linha por linha** ("quem matou > quem morreu"), com os dez
nomes do vídeo e sem olhar o que já tinha decidido, e compara. Onde as duas leituras não dizem o mesmo, sai um "conferir" com as
duas e o segundo do vídeo: "O programa contou 3 kills do Kason; relendo o feed linha por linha, vejo 2 (...)". Vale para kills,
mortes, 1º duelo e fogo amigo deles na abertura do round. Quando as duas dizem o mesmo, a kill ou a morte que o programa só tinha
visto numa tela, ou com a cor estranha, fica "só para saber". Desde a 0.17.66, quando a releitura é firme (os dois nomes certos, em
mais de uma tela, e o resto do round igual), ele **corrige sozinho** a kill que faltou e o 1º duelo com a ordem trocada, e deixa um
"só para saber" com o que mudou e o link. Kill a mais e morte continuam só como "conferir". Se a live inteira ou algum round não
deu para reler, sai um "conferir" dizendo isso. Na live de uma tela só a releitura não é feita.

Clique num alerta para ler por extenso. **Dois cliques** (ou **Abrir no YouTube**) abrem o vídeo naquele ponto. Alerta com setinha
vale para mais de um round: abra a setinha para ir a cada um. **Já vi** tira o alerta da contagem do título da aba (o "N" conta os
"?" e os "conferir" que você ainda não viu); clique de novo para desfazer. **Abrir uma pasta...** mostra os alertas de um conjunto
já rodado. Pasta de antes da 0.17.62 não tem alertas gravados: rode o vídeo de novo para ter.

Os alertas ficam no `alertas.json` da pasta do vídeo e no fim do `resultado.txt`; o que você já viu, no `alertas_vistos.json`. A
`planilha.xlsx` ganhou a última coluna, **Em dúvida**, com o que vai como "?" para a oficial.

### A IA grátis do Google (0.17.66)

No fim de cada análise de grade, a IA do Google (Gemini, plano grátis) lê às cegas os recortes do kill feed de cada mapa. O programa
compara as kills e as mortes do nosso time, round a round, e a diferença vira alerta: "conferir" quando ela viu um lance a mais (ou quando o lance que
ela não viu também não aparece na segunda leitura do programa), e "só para saber" quando só falta lance na leitura dela. **A IA nunca muda um valor**, e o "?" do
programa continua "?" (o alerta mostra o que ela leu).

- **Ligar:** na aba Alertas, embaixo, cole a chave e clique em **Testar chave**, uma vez em cada PC. **Como pegar a chave** ensina e abre
  a página do Google. Nunca clique em "Set up billing" lá, nem use a chave de um
  projeto que já tenha cobrança: o programa não tem como saber se a chave é da cota grátis, e nesse caso o Google cobraria.
- **O que vai para o Google:** os recortes do kill feed, o segundo dentro do round, o número da tela e o número do round. Mais nada.
  Os nicks dos dois times aparecem nos recortes. No plano grátis, o Google pode usar o que recebe para melhorar os produtos dele, e gente
  de lá pode ver: os termos dele pedem para não mandar nada confidencial.
- **A chave** fica só neste PC (`%APPDATA%\R6 Rounds\ia_google.json`), fora da pasta de resultados. Não a mande para ninguém.
- **Cota:** um pedido por mapa. Quando a de um modelo acaba, o programa passa ao próximo; quando acabam todas, diz quais mapas ficaram sem
  a IA. Ela volta à meia-noite do horário do Pacífico. Os mapas com kills em dúvida vão primeiro. O pedido que volta
  com erro (Google ocupado) também gasta a cota: só mais um modelo é pedido, e se ele cair também a live para. Com a fila parada, o
  programa tenta de novo uns 10, 30 e 60 minutos depois da última falha, começando pelos modelos que não caíram, e aí desiste (a que só espera a cota do dia, sem
  limite). Se um mapa passar, o resto da live segue normal e a espera volta para o começo.
- **Conferir uma pasta...** faz o mesmo em lives já rodadas (ou `python -m r6rounds --conferir-com-ia PASTA`), e tem o botão **Parar**. Mudam
  o `alertas.json` e o `ia_google.txt` da pasta do vídeo (as respostas ficam em `ia_google_respostas.json`); a `planilha.xlsx` e o
  `resultado.txt` ficam como estavam. Se a live for analisada de novo no meio, nada é gravado nela.
- Live de uma tela só fica de fora: ela ainda não foi medida com a IA.
- **Trocar os modelos (0.17.75):** quando o Google aposenta um modelo, tira do plano grátis ou ele recusa o pedido, o resumo da live diz qual é
  (isso não é "a cota acabou"). O botão **Ajustar modelos...** abre o `ajustes.txt` deste PC. Escreva `modelos = nome1, nome2` na ordem que
  quiser (`padrão` é a lista do programa), salve e clique em **Testar chave**, que confere os nomes. Com erro no arquivo, o programa avisa e
  usa a lista dele. O nome estar na lista do Google não prova que o modelo lê bem: confira os alertas da primeira live. A live que ficou
  sem a IA por falta de modelo não é tentada de novo sozinha: use **Conferir uma pasta...**.

## O veredito da live (desde a 0.17.66)

No fim de cada live o programa diz uma de duas coisas:

- **"Conferida: pode enviar para a oficial"**: nenhum alerta à vista, nenhuma célula "?" ou em branco, e tudo foi conferido.
- **"Olhe N rounds antes de enviar"**: com a lista curta, um round por linha, e o que olhar em cada um. O clique abre o YouTube no
  ponto. A lista junta os alertas ("?" e "conferir") e as células que vão "?" para a oficial, sem repetir o round.

O que ele não teve como conferir sai em **"Não conferido: ..."**, e aí ele nunca diz que pode enviar: live de uma tela só, kill feed
que não foi relido, round que não está no vídeo, personagens, bombs, bans ou relógio das kills que não foram lidos, ou uma conta que deu
erro. O nome de adversário que ficou "?" na Kill Timings é só um aviso: não segura a live.

O **Já vi** da aba Alertas tira o round da lista. A célula "?" sem alerta não tem "Já vi": continua na lista. O veredito está também
no alto do `resultado.txt` e na aba "Alertas" da `planilha.xlsx`. O botão **Enviar para a oficial** usa a mesma conta: com round
para olhar, ele mostra a lista e pergunta antes. **Enviar uma pasta para a oficial** diz quais vídeos ainda não estão prontos. Pasta
de antes da 0.17.66 não tem veredito: é enviada como antes. O veredito não muda nenhum valor lido.

## Enviar para a planilha oficial

O botão **Enviar para a oficial**, em cada vídeo pronto, preenche a aba "Dados das Taticas" da
planilha do time com o que o programa leu. **Enviar uma pasta para a oficial**, embaixo de "Abrir
planilha geral", faz o mesmo com todos os vídeos de uma pasta de resultados (também os de outro dia).

- **Primeiro a prévia** (desde a 0.17.67): o clique só lê a planilha e mostra o que vai ser preenchido, também na "Kill Timings"
  e, na scrim nova, na Homepage: "Nada foi gravado ainda. Confira e clique em Gravar." Só o botão **Gravar** põe alguma coisa na
  planilha. Antes de gravar, ele lê de novo: se a planilha mudou e o que ia ser gravado já não é o que você viu, nada é gravado e
  a prévia aparece outra vez. Fechar a janela na prévia não grava nada.
- **Desfazer** (desde a 0.17.67): veja "Desfazer um envio".
- **Célula vazia**: é preenchida (time, link do round, mapa, bomb, lado, W/L, data,
  OPK/OPD, nome e kills, mortes, Objetivo e personagem de cada jogador).
- **Qual bloco é o do mapa** (desde a 0.17.62, sempre pelo **mapa, pela data e pelo adversário**; a data é a de publicação do
  vídeo): se os três batem, é ele, também quando você já digitou as strats. Se só uma parte bate, ele mostra as linhas e
  pergunta. Se nada bate, é um mapa que não está na planilha: veja "Scrim nova".
- **Célula com outra coisa**: não é mexida. Aparece numa lista, com o que está na planilha e o que o
  programa leu, e só é trocada a que você marcar. Dois cliques na linha abrem o vídeo no começo do
  round. "Marcar todas" deixa de fora os links, os rounds "Not Played" e o Objetivo que você já marcou: esses
  se marcam pela caixinha do grupo.
- **Kills** (desde a 0.17.52): quem não matou leva **0**, também no round que você preencheu e deixou em branco. O que é
  diferente do que está na planilha é uma pergunta só por round (na planilha "GMZ 2, Spiritz 1, Kason 2"; no programa
  "Atom 1, GMZ 2, Spiritz 1, Kason 1"): troca o round inteiro ou não troca nada. O programa nunca grava kills que façam o
  round passar de 5. Se você já tinha digitado mais que isso, ele não aumenta.
- **Round sem nenhuma kill e nenhuma morte** está vazio, e o programa o preenche. O **Objetivo** que você já marcou nele
  fica: se o programa não achou ninguém, não pergunta nada; se viu outro jogador, aparece em "Objetivo já marcado".
- **Personagens** (desde a 0.17.53): **Atom OP**, **Gomez OP**, **Hot OP**, **Spi OP** e **Kas OP** ganham a sigla do
  personagem, como nos bans ("mir", "aza", "grim"...; o Sens é "sen" e a Sentry, "sent"). Onde você já escreveu outro
  personagem, é uma pergunta só por round (na planilha "Atom mir, Kason ela"; no programa "Atom aza, Kason mir"), só com os
  jogadores que mudam: dois jogadores nunca têm o mesmo personagem, e trocar um sem o outro deixaria o round errado. Maiúscula
  não faz diferença. Se dois jogadores do round ficam com a mesma sigla (uma que você escreveu e uma do programa, ou uma de
  cada vídeo da partida), uma está errada, e a janela manda conferir esse round no vídeo. Com dois vídeos da mesma partida,
  o que um soube serve para o outro. Pasta de uma versão antiga, que não lia os personagens: clique em **Relógio das kills**
  para ela antes (desde a 0.17.56), e eles são lidos da caixa-preta; se faltar, a janela avisa. Sem a caixa-preta, ou na live de
  uma tela só, nada vai para essas colunas. **Para os
  personagens irem, o código que está no Google tem que ser o da 0.17.53** (veja "Atualizar o código que está no
  Google", mais embaixo). Com o antigo eles não vão, e a janela avisa.
- **"?" no que o programa não soube** (desde a 0.17.52), para você achar e conferir no vídeo:
  - as **5 kills** do round em que a conta não fecha ("falta 1 kill", "perdido por eliminação com 5 kills") ou em que
    elas não foram lidas ("kills não lidas: ..."). A janela diz o que ele leu;
  - o **Objetivo** dos 5 quando houve um plant ou uma desativação sem saber de quem, ou quando ele não foi lido;
  - a **Bomb** que não foi achada, na defesa ou no ataque (o ataque desde a 0.17.53), e o **W/L** que não foi lido;
  - o **personagem** que ele viu em dúvida ou não achou (desde a 0.17.53).

  O "?" das kills e do Objetivo só entra no round vazio: onde você já pôs alguma kill ou morte, nada seu é trocado por "?".
  O da Bomb e o do personagem entram em toda célula vazia deles nos rounds do vídeo, também nos que você já preencheu; a bomb
  e o personagem que você escreveu nunca são trocados por "?".
  Para achar, use Editar > Localizar e substituir (Ctrl+H) com `?` e marque "Corresponder todo o conteúdo da
  célula": sem isso, a busca para também nos links do YouTube, que têm "?" no endereço. Não aperte "Substituir". O
  Objetivo volta a ser caixinha quando você apaga o "?". Se depois você enviar uma leitura em que o programa já sabe,
  ela entra no lugar do "?".
- **1º duelo não lido** fica em branco, com aviso: as listas da planilha não aceitam "?" em OPK/OPD e Player.
- **Dúvida sobre qual é o mapa na planilha** (outro dia, o espaço que só tem o time e o dia, time que nunca apareceu, W/L,
  lados, duelos ou links que não batem, os mesmos W/L em outro mapa do dia): nada dele é gravado antes da sua resposta. Quando
  há um bloco que pode ser o dele, são duas respostas: "É este bloco (linhas X a Y)" ou "Não é: é scrim nova, usar espaço
  novo". O mesmo mapa jogado duas vezes no dia contra o mesmo time também: se os W/L dizem que pode ser outra partida, a segunda
  resposta põe os rounds num espaço novo (desde a 0.17.67). Quando mais de um bloco pode ser o dele, você marca qual (desde a 0.17.67), e a pergunta mostra uma célula sua de
  cada um para você reconhecer. O bloco de outro time nunca é oferecido. Se a dúvida é a mesma em todos os mapas da live, a
  pergunta aparece uma vez só, e a resposta vale para todos. A única exceção é a live que vira a meia-noite: o bloco do
  mesmo time e mapa no dia vizinho, com 9 ou mais W/L conferidos e no máximo 1 diferente, é usado sem perguntar.
- **Célula que a planilha não aceita** (o valor não está na lista dela, ou ela é protegida): nada daquele
  vídeo é gravado, a janela diz qual é a célula, e os outros vídeos seguem. Se ela só não aceita o "?", ou só os
  personagens, vai todo o resto do vídeo, e a janela diz o que não foi.
- **A planilha em inglês** (desde a 0.17.53): valem os títulos novos (Player, Objective, Ban 1 100T, Ban 1 Enemy) e os antigos (Nome,
  Objetivo...), e "Attack" e "Ataque" são o mesmo lado. O programa escreve o Side na língua que a aba já usa. O nome da aba pode
  ser "Dados das Taticas" ou "Round Data" (só um dos dois): troque o nome só depois de colar o código da 0.17.53 no Google.
- **O Tier** é o que você disse do time na aba "Regiões e Tiers" (desde a 0.17.67), só em célula vazia. Sem isso, fica para você.
- **O Strat fica para você**, e também a **Bomb** e o **personagem** que ficaram com "?".
  Bans, HIGHLIGHT e "1vX" nunca são tocados.

Antes de gravar, o programa confere que cada célula ainda está como ele viu; se alguém mexeu no meio
do caminho, ele lê a planilha de novo. O que foi gravado fica no `enviado_oficial.csv` da pasta do vídeo.

### Scrim nova (desde a 0.17.62)

Para a scrim que ainda não está na planilha, marque a caixinha **Scrim nova**, à esquerda do link. Ao clicar em **Enviar para a
oficial**, o programa:

1. procura o bloco de cada mapa pelo mapa, pela data e pelo adversário. As strats podem já estar digitadas: então ele completa só o
   que está vazio nesse bloco. O que você digitou (bomb, lado, strat) fica, e o que for diferente aparece na lista;
2. se nada bate, usa um **espaço novo**: o primeiro bloco em branco depois de tudo o que está preenchido. Um bloco em branco no
   meio da aba nunca é usado, porque pode ser de outra scrim;
3. depois da "Dados das Taticas" (e da "Kill Timings"), abre a janela da **Homepage** com os mapas do vídeo. Linha nova entra
   com o nome do time escrito como na "Dados das Taticas", vai para o lugar dela pela data, e a janela diz qual é.
   Mapa que já está lá não ganha outra linha.

Se um mapa do vídeo ainda espera a sua resposta, ou se deu erro, a Homepage só vai depois, e a janela diz qual mapa está
segurando (desde a 0.17.67). Com a caixinha **desmarcada**, um mapa
que não está na planilha vira a pergunta "é scrim nova?", com uma resposta só; o sim marca o vídeo, e a Homepage vai junto. Enviar
duas vezes não repete nada.

Com a caixinha desmarcada, o programa também olha a Homepage, sem mexer nela (desde a 0.17.67): se falta lá um mapa da live, ou parte
dele, a janela diz qual e lembra do botão "Enviar para a Homepage".

### A hora de cada kill: a aba "Kill Timings" (desde a 0.17.53)

Depois da "Dados das Taticas", o mesmo botão preenche a aba **Kill Timings** da planilha oficial: uma linha por kill nossa, por
morte nossa e por plant, na ordem da "Dados das Taticas" (por data e adversário). As colunas são Date, Team, Map, Round, Side,
W/L, Bomb, Player, Event ("Kill", "Died" ou "Plant"), **Opponent** (o adversário do duelo), **Clock** (o que o relógio do round
marcava), **Post-plant** (o tempo desde o plant, porque depois dele o relógio some da tela) e Link (o vídeo uns 5 segundos antes).
As duas da hora ficam separadas para a média não misturar uma com a outra. Se a aba não existir, o programa a cria.

- **Opponent:** na linha "Kill", quem o nosso jogador matou; na "Died", quem o matou; na "Plant", vazio. O nick sai como está no
  kill feed, com a sigla do time ("Kyno.DZ", "Spiker.SR"). O "Kyno" que uma versão anterior escreveu é completado sozinho para
  "Kyno.DZ"; o contrário nunca acontece. Em cada partida um adversário tem um nome só. Ver "O adversário de cada kill".

- **Bomb com "?":** quando o nome do bombsite não foi visto, preencha só a Bomb da "Dados das Taticas": a de todas as linhas
  desse round na "Kill Timings" aparece sozinha (desde a 0.17.58, com o código novo no Google). O que está nessa célula é uma
  fórmula. Se você escrever por cima dela, o que você escreveu fica (desde a 0.17.67). Quando a Bomb da "Dados das Taticas" tiver
  outro nome, o próximo envio daquela live pergunta qual vale, em **Relógio das kills**. O "?" que um código antigo deixou como texto não acompanha: envie
  aquela live de novo com o código novo, e ele passa a acompanhar.
- **O mesmo mapa contra o mesmo time duas vezes no dia:** a fórmula não sabe de qual das duas partidas é o round, e mostra "?" nas
  duas, até onde já mostrava o nome. O próximo envio de uma delas põe nas duas os nomes que estão na "Dados das Taticas". A Bomb
  que você preencher depois disso entra no envio seguinte (a janela avisa).

- **As kills e as mortes são as da "Dados das Taticas"**, com o que você corrigiu lá. O programa só dá a hora. A que ele não viu
  fica "?" no Clock, e, quando as kills de lá não são as que ele leu, a janela diz em qual round e o que é diferente.
- **Sozinho, ele preenche** a linha que está sem a hora ou com "?", põe a linha que falta e deixa o round na ordem do relógio. O
  round novo entra no lugar da data dele. Side, W/L e Link seguem a "Dados das Taticas". A Bomb também, menos a que você escreveu
  aqui: essa é uma pergunta.
- **A hora que já está lá só muda se você marcar.** Quando a do programa é outra (1 segundo é a mesma), ou quando a kill dela não
  está mais na "Dados das Taticas", é uma pergunta só por round, em **Relógio das kills**. Se o mesmo round também tem pergunta das
  kills, resolva essa primeiro ("Marcar todas" já deixa a do relógio de fora): trocadas as kills, a hora vai atrás.
- **Round que espera:** o que está com as kills "?" ou em branco na "Dados das Taticas", e o do mapa que ainda espera a sua
  confirmação. A janela diz quais são e por quê. Resolva e envie de novo.
- **O plant deles** tem Player "Enemy". O nosso leva quem está no Objetivo da "Dados das Taticas"; sem ninguém marcado lá, "?", e o
  nome entra no envio de depois de você marcar.
- **A aba que já existia** ganha a coluna "Opponent" logo depois de "Event" no primeiro envio: ela entra vazia na coluna J, e o
  que estava dali para a direita (Clock, Post-plant, Link e as suas colunas) anda uma coluna. Nada é apagado, e a janela avisa.
  As fórmulas da própria planilha acompanham sozinhas; um lugar de fora que leia a aba por letra de coluna (um IMPORTRANGE, por
  exemplo) não acompanha e precisa ser ajustado. Se a planilha não deixar criar a coluna (aba protegida) ou já houver uma
  "Opponent" em outro lugar, os horários não são gravados e a janela diz o motivo. Se você mesmo já criou a coluna no lugar
  certo, com o título "Opponent" ou "Oponente", ela é usada.
- **Você pode** ordenar e filtrar a aba e escrever nas colunas à direita do Link: o programa acha o round em qualquer lugar e nunca
  apaga uma linha com algo seu do lado. Com a aba ordenada de outro jeito, os rounds novos vão para o fim dela. Comentário do Google
  o programa não vê: o que você quer guardar ao lado de uma kill vai numa coluna à direita do Link ou numa nota (Inserir > Nota).
- **Durante o envio, não ordene a aba nem ponha ou tire linhas dela.** O programa confere tudo antes e depois de gravar, mas não tem
  como trancar a planilha: se alguém ordenar bem no instante da gravação, a janela avisa e diz como voltar.
- **Live já rodada, de antes da 0.17.53:** clique primeiro em **Relógio das kills** para a pasta do conjunto, e depois em **Enviar
  uma pasta para a oficial**. Só entram os horários e, onde estiver vazio, os personagens; o resto fica como está. Sem isso, a janela avisa, e a aba não ganha "?".

Um problema nesta aba nunca atrapalha a "Dados das Taticas", que já foi gravada: vira um aviso, e **Tentar de novo** manda só o
que faltou. As linhas gravadas ficam no `enviado_relogio.csv` da pasta do vídeo.

### Desfazer um envio (desde a 0.17.67)

Depois de gravar, a janela do envio tem o botão **Desfazer este envio**. Para um envio de antes, use **Desfazer um envio**, na janela
principal: ele mostra os envios da pasta dos resultados, do mais novo para o mais antigo (**Procurar em outra pasta...** acha os
que você enviou de outro lugar). A planilha volta a ter o que tinha antes, nas três abas de uma vez:

- **Cada célula que o envio preencheu ou trocou** volta ao que era. A linha é achada pelo time, pela data, pelo mapa, pelo round e pelo
  link, mesmo que tenha mudado de lugar.
- **O que alguém mudou depois do envio fica como está**, e a janela diz o que ficou. Isso vale também para a Bomb digitada na
  "Kill Timings".
- **Homepage**: a linha que o envio criou sai. Se alguém escreveu nela depois, fica inteira.
- **A mesma partida enviada duas vezes**: desfaça primeiro o envio mais novo. Se você começar pelo mais velho, a janela diz qual vem
  antes, e nada muda.
- **O mesmo mapa contra o mesmo time duas vezes no dia**: só as linhas da partida daquele envio voltam. O programa separa as duas pelo
  ponto do vídeo.
- **O Google caiu e não respondeu se gravou**: o envio também fica na lista. Na dúvida sobre de quem é uma célula, ela fica como está,
  e a janela diz qual.
- **Célula protegida, ou o Google falhou**: o resto volta, a janela diz o que faltou, e o envio continua na lista. Clique em
  **Tentar de novo**.

Só dá para desfazer os envios feitos a partir da 0.17.67, com a mesma planilha ligada. **O código que está no Google tem que ser o
da 0.17.67**: com o antigo, a janela diz "Não desfiz nada" e o botão **Ligação com a planilha...** leva aos passos.

### O outro botão: a Homepage (desde a 0.17.51)

Estes botões só mexem na aba "(Scrim) Homepage", e o **Enviar para a oficial** só mexe na "Dados das
Taticas" e na "Kill Timings" (no vídeo marcado como scrim nova, a Homepage vai em seguida). Você escolhe os mapas que vão:

- **Enviar para a Homepage**, na linha de cada mapa: vai só aquele mapa.
- **Enviar todos para a Homepage**, embaixo dos mapas do vídeo: vão todos os do vídeo.
- **Enviar uma pasta para a Homepage**: a janela mostra os mapas da pasta e a linha em que cada um entra, e
  nada vai antes de você marcar os que quer e clicar em **Enviar os mapas marcados**. "Marcar os sem dúvida"
  marca de uma vez os que não têm pergunta.

Cada mapa vira uma linha:

- **Mapa que ainda não está lá** entra na primeira linha livre depois da última preenchida: data, time,
  mapa, ATK e DEF ("3x3"), os 12 bans, RESULT ("7x5") e o "Link" do vídeo no começo do mapa. A linha
  nova ganha também o formato, as caixinhas e as fórmulas dos ícones dos bans da última linha completa.
- **Depois de gravada, a linha nova vai para o lugar dela pela data** (desde a 0.17.67): do dia mais novo para o mais antigo, e no
  mesmo vídeo o último mapa fica em cima. Só as linhas que o programa pôs mudam de lugar entre as suas, e nada fora da tabela
  muda. Na dúvida elas ficam no fim, e a janela diz por quê: a tabela já estava fora de ordem, há linha sem o dia, DAY com hora ou
  com fórmula, alguma coisa escrita ao lado da tabela, ou linha escondida à mão. Arrumou? Envie de novo, que elas vão. O filtro
  da tabela sai por uns segundos e volta igual.
- **Mapa que já está lá** (pelo link; ou pela data, time e mapa) só ganha o que estiver vazio na linha dele.
  O que tem outra coisa aparece na lista, em **Placar**, **Bans** e **Link do mapa**, e só troca o que você
  marcar.
- **Ban que não deu para ler vai como "?"**, e a janela diz qual. Quem não baniu vai como "-".
- **O placar fica em branco na dúvida**, e a janela avisa: ATK, DEF e RESULT quando falta o W/L de algum round;
  só ATK e DEF quando falta o lado de algum round; o RESULT quando o programa tem menos de 12 rounds.
- **O Tier e a Region** são os que você disse na aba "Regiões e Tiers" (desde a 0.17.67), só em célula vazia. Sem isso, ficam para
  você.
- **As caixinhas (OPK & OPD, Bomb Stats...) ficam para você.** A linha nova ganha as caixinhas desmarcadas.
- **Time que nunca apareceu na Homepage, ou dúvida sobre a linha** (também a linha que só tem o dia, ou o dia e o time, sem o
  mapa): nada do mapa é gravado antes da sua resposta. Vídeo sem data e mapa sem nome não vão: a janela diz o motivo.
- **O que você apagar da planilha não volta sozinho** quando você confirma outro mapa na mesma janela.

O que foi gravado fica no `enviado_homepage.csv` da pasta do vídeo.

### O Tier e a região de cada time: a aba "Regiões e Tiers" (desde a 0.17.67)

Você diz uma vez o Tier e a região de cada time, e todo envio preenche o que valia **no dia do jogo**: o Tier na "Dados das Taticas"
e na Homepage, e a Region na Homepage, se ela tiver essa coluna. Só entra em célula vazia, e não mexe em fórmula.

- **Os times vêm da planilha** quando você abre a aba (**Atualizar da planilha** lê de novo). O que ainda não está nela entra em **Time
  que ainda não está na planilha**.
- **Dois menus por time**: o Tier (1, 2 ou 3) e a região. Ao lado de cada um, a data em que começou a valer: mês/dia/ano. Em branco é
  "sempre foi assim". Escolhida a região, o time vai para o grupo dela.
- **O time mudou de Tier ou de região**: escolha o novo no menu. O programa pergunta se mudou num dia (os jogos de antes continuam com o
  antigo) ou se estava errado. **Períodos...** mostra todos.
- **Vários de uma vez**: marque os times, escolha em cima e clique em **Pôr nos marcados**.
- **Usar os Tiers da planilha...** aproveita os Tiers que você já escreveu na Homepage. Ele mostra a lista e pergunta antes.
- **Preencher jogos antigos...** preenche as células vazias dos jogos que já estão na planilha. Ele mostra a conta e pergunta antes.
  O que já está escrito não muda.
- **Tudo é guardado na hora**, no `regioes_tiers.json`, ao lado das configurações do programa. Se outro programa estiver segurando o
  arquivo, a aba diz que ainda não está guardado.

O Tier e a Region da Homepage precisam do código da 0.17.67 no Google. Com o antigo, a aba avisa, e o ⚙ da primeira aba abre os passos.

### Atualizar o código que está no Google

**Quem ligou o programa à planilha antes da coluna "Opponent" precisa colar o código de novo, uma vez**: no ⚙, clique em **Copiar o
código** e em **Abrir o Google Apps Script**; abra o projeto que você já criou (e não um novo), apague tudo, cole e salve;
depois, **Implantar > Gerenciar implantações > lápis > Nova versão > Implantar**. O endereço não muda. Enquanto isso, com os
títulos da planilha em inglês (Player, Objective), o código de antes da 0.17.53 não grava, porque não conhece essas colunas.
Com os títulos antigos, ele funciona como sempre, só sem os personagens; e nenhum código antigo grava a hora das kills (a janela
avisa). Com o código de antes da 0.17.67, as linhas novas da Homepage ficam no fim da tabela, o Tier e a Region dela não vão, e não
dá para desfazer um envio.
Com o código de antes da 0.17.51, o "Enviar para a Homepage" também não vai. Depois de colar, envie de novo o que tinha ido sem eles: só eles entram,
o resto fica como está.

### Ligar o programa à planilha

**Uma vez só, uns 5 minutos.** A planilha continua privada: quem mexe nela é um script do
Google criado na sua conta, que só responde ao programa. O primeiro clique em **Enviar para a oficial**
abre os passos (depois, o botão ⚙ abre a mesma janela):

1. Cole o link da planilha oficial (a do time, onde vocês escrevem, e não a cópia que o programa usa de
   gabarito) e clique em **Copiar o código**.
2. Clique em **Abrir o Google Apps Script** e entre com a conta que edita a planilha. Apague o que
   estiver no editor, cole o código (Ctrl+V) e salve (Ctrl+S).
3. **Implantar > Nova implantação**; na engrenagem, **App da Web**; "Executar como": **Eu**; "Quem pode
   acessar": **Qualquer pessoa** (não é "Qualquer pessoa com Conta do Google"). Clique em **Implantar**.
4. **Autorizar acesso**. O Google avisa que o app não foi verificado, porque o script é seu: clique em
   **Avançado** e em **Acessar (não seguro)**. Se aparecer uma caixinha, marque; depois, **Continuar** ou
   **Permitir**. A tela fala de todas as suas planilhas porque o Google não tem permissão para uma só: o
   código só abre a do link que você colou.
5. Copie a **URL** do App da Web (termina em `/exec`), cole no programa e clique em **Testar e salvar**.
   O teste só lê: diz quantos rounds e quantos mapas estão preenchidos e as próximas linhas livres.

O que você colou não se perde (0.17.67): fica guardado ao testar, ao copiar o código e ao fechar a janela, mesmo errado, e ela
abre de novo preenchida, com o motivo. A ligação que funciona só é trocada quando a nova passa no teste; se desistir da nova,
clique em **Ficar com a ligação de antes**. Já ligado, o ⚙ abre uma janela curta: não precisa fazer nada nela.

**Em outro PC**, não faça os passos de novo e não cole um código novo no Google: ele desligaria o primeiro PC. Clique em
**Já liguei em outro PC**, abra o projeto que você já criou, copie o código que está lá, clique em **Pegar o código copiado**,
cole a mesma URL e clique em **Testar e salvar**. Os dois ficam ligados. Se o código que está no Google for antigo, a janela diz e
mostra como trocar: pode copiar o código deste PC, que a chave é a mesma.

**Testar numa cópia antes.** No Google, abra a oficial e faça Arquivo > Fazer uma cópia. No ⚙ > **Ver os passos**, ponha o link da
cópia, clique em **Copiar o código**, cole num projeto **novo** do Apps Script, faça a Nova implantação, cole a URL nova no passo 6 e
clique em **Testar e salvar**. O teste da ligação e a prévia mostram o nome da planilha: é ali que se vê em qual vai. Mande com
**Enviar uma pasta** uma cópia da pasta do vídeo posta fora da pasta dos resultados (na Área de Trabalho, por exemplo): assim as marcas
do teste não ficam na de verdade. Para voltar, feche as janelas de envio, ponha o link da oficial, copie o código, cole no projeto
**antigo**, faça a "Nova versão", cole no passo 6 a URL do projeto antigo e clique em **Testar e salvar**. Se outro PC já estava
ligado, copiar o código assim o desliga: antes, use **Já liguei em outro PC** para pegar o código do projeto antigo, e só então
**É a primeira vez que ligo** e **Copiar o código**. Um envio feito numa planilha nunca é desfeito em outra.

"Qualquer pessoa" quer dizer que o endereço responde sem login; sem a chave que vai dentro do código, ele
não lê nem grava nada. O código e o endereço valem como senha: não mostre em live nem em print. Se
apareceram: no Apps Script, **Implantar > Gerenciar implantações > Arquivar**, depois **Nova implantação**,
e cole o endereço novo no programa. Só o **Arquivar** desliga de vez.

| Se o programa disser | O que fazer |
|---|---|
| As configurações do programa ainda não abriram | Outro programa (o antivírus, por exemplo) está segurando o `config.json`. Não faça os passos de novo: espere um pouco e tente de novo |
| O Google pediu para entrar na conta | Implantar > Gerenciar implantações > lápis: "Quem pode acessar" tem que ser **Qualquer pessoa** e "Executar como", **Eu** |
| Não há script no endereço | Use a URL do App da Web, que termina em `/exec` (não a da página do editor nem a que termina em `/dev`) |
| A chave não é a do script, ou o app está sem o código | Se você ligou outro PC depois deste, use **Já liguei em outro PC**. Se não, copie o código de novo, cole no mesmo projeto, salve e faça Implantar > Gerenciar implantações > lápis > Versão: **Nova versão** > Implantar |
| A planilha é uma cópia que se atualiza sozinha | O link é o da cópia de gabarito: cole o da oficial no passo 1, copie o código de novo e faça a "Nova versão" da linha de cima |
| O Google não abriu a planilha | A conta do script tem que poder editar a planilha, com a permissão das planilhas marcada |
| A primeira linha livre da Homepage tem alguma coisa | Apague o que está na célula que a janela mostra (ou desmarque a caixinha) e envie de novo |
| Não achei a aba | As abas têm que se chamar "Dados das Taticas" (ou "Round Data", com o código da 0.17.53), com os títulos na linha 1, e "(Scrim) Homepage", com os títulos (DAY, TEAM, MAP...) na linha de cima do primeiro mapa |
| Os títulos da aba "Kill Timings" não são os do programa | Deixe os títulos como estavam (Date, Team, Map, Round, Side, W/L, Bomb, Player, Event, Opponent, Clock, Post-plant, Link), na linha 1. Sem a "Opponent", o programa a cria. As suas colunas ficam à direita deles |
| Uma aba parece ser a dos horários com outro nome | Escreva exatamente "Kill Timings" no nome dela. O programa não cria outra: os horários ficariam divididos em duas |
| Alguém ordenou a aba "Kill Timings" enquanto o programa gravava | No Google, Arquivo > Histórico de versões: volte para a versão de antes do envio (a planilha inteira volta, também o que alguém escreveu depois) e envie de novo, sem mexer na aba até o fim |
| O Google parou no meio e deixou linhas em branco na "Kill Timings" | Os horários foram. Pode apagar as linhas que a janela diz |
| O código que está no Google é de uma versão antiga, ou de antes dos personagens, da hora das kills, da coluna "Opponent" ou da Bomb que acompanha a "Dados das Taticas" | No ⚙, copie o código de novo, abra o projeto que você já criou (e não um novo), cole por cima do antigo, salve e faça Implantar > Gerenciar implantações > lápis > Versão: **Nova versão** > Implantar |

## Rodar pelo código-fonte (avançado)

Precisa do [Python 3.10+](https://www.python.org/downloads/) (marque "Add
python.exe to PATH"). No Windows, `instalar.bat` instala as dependências e
`analisar.bat` roda a versão de linha de comando. Também dá para abrir a mesma
janela do instalador com `python -m r6rounds.gui`.

```bash
python -m r6rounds "https://www.youtube.com/live/-dLtCbLEPeI"
```

Vídeo **privado** (usa o login do YouTube do navegador):

```bash
python -m r6rounds "LINK" --navegador firefox
```

Só um trecho do vídeo (por exemplo, só a segunda partida):

```bash
python -m r6rounds "LINK" --inicio 53:00 --fim 1:40:00
```

Todas as opções: `python -m r6rounds --help`. Se o yt-dlp reclamar de
"JavaScript runtime", instale o Deno: `winget install --id=DenoLand.Deno`.

### Vídeos privados

- **A janela não pergunta nada** (desde a 0.17.40): o programa tenta baixar um jeito
  depois do outro, até um funcionar: **sem login** (vídeo público ou não listado), com o
  **login do Firefox**, com o arquivo **cookies.txt** e com o login do **Chrome**, do
  **Edge**, do **Brave** e do **Opera** (só os navegadores instalados). Só passa para o
  próximo quando o YouTube pede login ("Sign in to confirm you're not a bot", vídeo
  privado) ou quando não dá para ler o login daquele jeito; outro erro vai direto para a tela.
- O jeito que funcionou vai primeiro no próximo vídeo e fica guardado para a próxima vez
  (o `registro.txt` diz com qual foi baixado quando não foi o de sempre).
- O mais garantido é o **Firefox logado no YouTube**, com a conta que vê o vídeo. **No
  Windows o Chrome e o Edge costumam falhar**: eles não deixam outros programas lerem o
  login, nem com o navegador fechado.
- **cookies.txt:** com o YouTube aberto e logado, exporte os cookies com a extensão "Get
  cookies.txt LOCALLY" e salve como `Documentos\R6 Rounds\cookies.txt` (ao lado da pasta
  `resultados`); o cookies.txt escolhido numa versão antiga continua valendo. Na linha de
  comando: `--cookies cookies.txt` ou `--navegador firefox` forçam um jeito só.
  **Esse arquivo dá acesso à sua conta: não compartilhe nem envie para o Git.**

## O que sai

Em `Documentos\R6 Rounds\resultados\<conjunto>\<conjunto>_parte_N\<nome do vídeo>\` (pelo
código-fonte: `resultados/`; pela linha de comando, `resultados\<nome do vídeo>\`, ou
`resultados\<conjunto>\<nome do vídeo>\` com `--conjunto`):

| Arquivo | Conteúdo |
|---|---|
| `planilha.xlsx` | Planilha com 23 colunas (A a W): **Adversário**, **Round**, **Side** (o seu lado no round: "Ataque" ou "Defesa", pelos rótulos ATK/DEF do placar do TAB, que troca depois do round 6; no mapa em que nenhum placar deu o lado, ou em que só um deu, vem da fase de bans: no tempo em que você defende, os seus bans são atacantes; vazio na prorrogação e no mapa sem o lado do placar e sem pelo menos 4 bans lidos, e, no mapa recriado (remake) em que o placar só deu o lado num dos dois jogos, nos rounds do outro jogo; vale também para o round que não está no vídeo), **Mapa**, **Resultado** (só a letra: W, L ou ?), **Data**, **Placar final** (só na última linha de cada partida, na visão do seu time: vitórias x derrotas, "5x7" = perdeu de 7 a 5), **Observação** ("NOT IN THE VOD" para round antes do começo da gravação, "REMAKE" no round em que a partida recriada começou), **Gabarito** (ACERTOU em verde / ERROU em vermelho, round a round, quando há gabarito daquele round: é o Resultado contra o W OR L da planilha de gabaritos), **Gabarito placar** (na linha do Placar final: ACERTOU, ou "ERROU: gabarito 7x5" com o placar da planilha de gabaritos, a coluna RESULT da linha do mapa; o Placar final errado fica em vermelho), os **12 bans** do mapa, só na última linha dele (a do placar final), com a sigla de 3 letras do operador, na ordem da planilha de gabarito dos bans, seja qual for o lado em que se começou: **Nosso DEF 1-3** (os defensores que nós banimos), **Deles ATK 1-3** (os atacantes que eles baniram), **Nosso ATK 1-3** e **Deles DEF 1-3** (cada grupo na ordem em que os bans foram feitos); `-` = não baniu, `?` = não deu para ler (não apareceu, ou menos de 3 leituras a favor); e **Gabarito bans** (ACERTOU em verde, ou "ERROU: Nosso DEF 2, Deles ATK 1" em vermelho com as colunas erradas, e esses bans em vermelho), quando há gabarito dos bans daquele mapa. Com os kills lidos ("Ler kills e mortes"), mais 20 colunas: **Atom Kills**, **Atom Died**, **Atom Objetivo**, **GMZ Kills**, **GMZ Died**, **GMZ Objetivo**, ... (Hotancold, Spiritz, Kason): o número de kills, TRUE/FALSE se morreu e TRUE/FALSE se plantou ou desativou o desativador no round ("?" nos 5 quando houve plant ou desativação nossa sem saber quem), em todo round lido (vazio = não lido); **Gabarito kills** (ACERTOU, ou "ERROU: Atom Kills, GMZ Died" com as colunas erradas, que ficam em vermelho); **OPK OR OPD** e **Nome**, nessa ordem, como na planilha de gabaritos (o primeiro duelo do round, pela primeira linha do kill feed: o jogador nosso que matou primeiro, OPK, ou que morreu primeiro, OPD; o GMZ sai "Gomez", como na planilha de kills), **Gabarito OP**, **Gabarito objetivo** (ACERTOU, também quando ninguém plantou nem desativou nos dois; "ERROU: Kason Objetivo" com as colunas erradas, que ficam em vermelho; "CONFERIR: Kason Objetivo" ou "CONFERIR: ?", em laranja, quando o programa tem um plant ou uma desativação que o gabarito não tem; o round que o gabarito não preencheu conta como "ninguém", e o plant sem dono ("?") num round com nome no gabarito é ACERTOU; vazio só no round que não está no vídeo) e **Conferir kills** (vazio quando a conta do round fecha; senão o aviso, em vermelho, de que os kills do round não podem estar certos: "6 kills do time no round (o máximo é 5)", "round ganho por eliminação com 4 kills (falta 1)" ou "round perdido por eliminação com 5 kills do time"; não muda nenhum número, só avisa onde olhar. Na live de uma tela só, quando o TAB mostra que os 5 adversários morreram e as kills que faltam são mortes deles sem kill nossa, o aviso é "round ganho por eliminação com 4 kills: o TAB mostra 1 morte deles sem kill nossa (fogo amigo, suicídio ou kill não lida?)"; e, desde a 0.17.15, quando a 1ª linha do feed do round é um adversário matando outro, "a 1ª linha do feed do round é fogo amigo deles (...): o primeiro duelo é a 1ª linha com um dos nossos; conferir" (o OPK OR OPD e o Nome continuam os da 1ª linha com um dos nossos). Desde a 0.17.13, também "kills pelo TAB: Spiritz 1 (o feed leu 2)" no round em que o TAB consertou os kills, "TAB do round: ..." quando ele não consertou, e "o começo do round não está no vídeo" no primeiro round gravado de um mapa que começou antes da gravação, sem a tela de abertura nem o placar antes do banner). Depois dele, desde a 0.17.48, a **Bomb** do round, escrita como na planilha do analista ("(Chalet) Bar"): na defesa, a que está embaixo da tela na escolha de operador; no ataque, a do aviso que aparece no meio da tela quando o time acha a bomb ou, sem o nome nele, a que tem o losango na lista da tela de escolha ("?" quando ela não foi achada, na defesa ou no ataque; vazia no round que não está no vídeo e na live analisada antes da 0.17.48). Depois, **Link do round**: o vídeo no YouTube no começo daquele round (vazio em arquivo do PC e no round de antes da gravação). As 5 últimas, desde a 0.17.53, são o personagem de cada jogador: **Atom Personagem**, **GMZ Personagem**, **Hotancold Personagem**, **Spiritz Personagem** e **Kason Personagem**, com a sigla dos bans em minúsculas ("mir", "jag"...; Sens = "sen", Sentry = "sent"); `?` = visto, mas em dúvida; vazio = não lido. Adversário, mapa e data repetidos em cada linha; uma linha por round, um mapa depois do outro (2 mapas de 12 rounds = 24 linhas), com uma linha preta grossa embaixo do último round de cada mapa. Com a planilha de gabaritos escolhida, os mapas saem **na ordem do gabarito** (cada mapa leva os seus rounds junto; mapa sem gabarito vai para o fim); o `rounds.csv` e o `resultado.txt` continuam na ordem do vídeo. O adversário sai do título da live (o nome antes da data, ou depois se não houver nada antes: "SR 6/22" → SHOPIFY, "11 - 4 - CAG" → CAG, "vs WC - 7/30" → WILDCARD; as abreviações conhecidas viram o nome completo); a data é a de publicação da live no YouTube (não a do título), no padrão internacional AAAA-MM-DD. O Mapa sai como na planilha do analista: **Labs** (e não "Nighthaven Labs", que continua na janela, no relatório e no `rounds.csv`). Na janela, na frente de cada mapa, os botões de copiar colunas desta planilha (só daquele mapa, uma linha por round, com os mesmos valores): **Copiar OPK/OPD** (OPK OR OPD e Nome, as colunas AN e AO), **Copiar W/L** (a letra, com "NOT IN THE VOD" do lado quando for o caso), **Copiar data** e **Copiar Killfeed / objetivos** (as 15 colunas de X a AL: Kills, Died e Objetivo de cada jogador; vazias nos rounds não lidos); e embaixo **Abrir planilha**. Com os kills lidos, a planilha tem uma segunda aba, **Relógio das kills** (também na geral): ver "O relógio de cada kill" |
| `planilha_geral.xlsx` (na pasta `resultados` e na do conjunto) | Todos os vídeos já analisados juntos, nas mesmas colunas, **da data mais antiga para a mais nova** (vídeo sem data no fim); refeita a cada vídeo que termina. Com as planilhas de gabarito escolhidas, as colunas Gabarito, Gabarito placar, Gabarito bans, Gabarito kills, Gabarito OP e Gabarito objetivo são conferidas de novo para todos os vídeos, até os analisados em versões antigas (os da 0.14.0, com os bans na ordem dos tempos, são lidos na ordem nova). Na janela: **Abrir planilha geral** (o botão Copiar planilha geral saiu na 0.17.23) |
| `relogio_das_kills.xlsx` (na pasta escolhida) | Só com o botão **Relógio das kills**: o que o relógio do round marcava em cada kill e em cada morte nossa das lives já rodadas (ver "O relógio de cada kill") |
| `relogio.json` | Só depois do botão **Relógio das kills**: o relógio de cada tela, lido da caixa-preta da live, e a hora de cada kill, para não ler de novo (o envio para a oficial usa este arquivo) |
| `nomes.json` | Só depois do botão **Relógio das kills** ou do envio de uma pasta para a oficial, nas lives de antes da 0.17.56: o nome do adversário em cada kill e em cada morte, para não ler de novo |
| `personagens.json` | Só depois do botão **Relógio das kills**, nas lives de antes da 0.17.53: os ícones da barra de cima lidos da caixa-preta e o personagem de cada jogador em cada round (o envio para a oficial usa este arquivo) |
| `enviado_oficial.csv` | Só depois de um envio com **Enviar para a oficial**: cada célula que o programa gravou na planilha oficial (quando, linha, mapa, round, coluna, antes, depois e situação). Aberto no Excel na hora do envio, o resto vai para `enviado_oficial_2.csv` |
| `enviado_relogio.csv` | O mesmo, das linhas que o programa gravou na aba "Kill Timings": quando, mapa, round, jogador, evento, relógio, pós-plant, link e situação |
| `enviado_homepage.csv` | O mesmo, para o **Enviar para a Homepage** |
| `desfazer_envio.jsonl` | O diário dos envios deste vídeo (o que cada célula tinha antes e o que ganhou), para o **Desfazer um envio**. Sem ele, o envio não pode ser desfeito. Não leva o link nem a chave da planilha |
| `mapa1.txt`, `mapa2.txt`... | Uma letra por linha (`W`, `L` ou `?`) de cada partida, para colar na planilha |
| `resultado.txt` | Todas as partidas (com o mapa), placar, bans e a lista do que conferir. Com "Ler kills e mortes", traz em cada round uma linha por kill e por morte nossa, com o adversário, a hora do relógio e o link do vídeo (ver "O relógio de cada kill"). Quando o placar (TAB) aparece no vídeo, traz também **como cada round acabou**, pelo ícone da linha do tempo do placar (mira = kills, losango = objetivo, ampulheta = tempo), e o **nosso lado** no round (ATK/DEF, pelos rótulos ao lado das fileiras), com quantos placares leram aquilo: "round 5: W  ATK  objetivo: plantamos e ganhamos o round  (9 de 9 placares)". Objetivo + DEF + W = desativamos; objetivo + ATK = o plant foi nosso (ganhamos depois do plant se W, eles desativaram se L); objetivo + DEF + L = o plant foi deles; kills ou tempo = ninguém plantou (o losango aparece sempre que houve plant, mesmo quando o round acaba na última kill). Não muda W/L, mapa nem ban; com "Ler kills e mortes", entra na conta das mortes e do Objetivo (ver "Pelo ícone do placar"). No fim, **"Conferir os kills (a conta do round não fecha)"**: os rounds em que os kills lidos não podem estar certos (mais de 5 kills do time, round ganho por eliminação com menos de 5, round perdido por eliminação com 5), os consertados pelo TAB e o round cujo começo não está no vídeo, com a hora do vídeo em que o round acaba. Na live de uma tela só com o TAB lido (desde a 0.17.13), cada mapa traz a **"Conferência pelo TAB"**: em cada round com o TAB do fim dele e o do round anterior, "igual ao kill feed", "TAB diferente: Spiritz 2 kills (feed 1)" (o feed vale) ou o que ele consertou |
| `relatorio.html` | Os bans de cada mapa (por tempo, nosso e deles) e a tabela com a imagem de cada banner, o placar depois do round (✓ quando o placar confirmou), quantas telas concordaram e um link para aquele momento no vídeo |
| `rounds.csv` | Tudo em planilha (abre direto no Excel): mapa, round, placar, momento, link, como foi decidido e, nas duas últimas colunas, a causa do round (kills, objetivo ou tempo) e o nosso lado (ATK/DEF) lidos no placar |
| `banners/` | Recorte do banner de cada round |
| `bans/` | O que o programa viu atrás dos bans: `leitura.txt` (uma linha por escolha de operador examinada: tamanho das telas, o quanto o HUD pareceu com o de referência, quantas leituras; e uma por tela de revelação lida) e fotos do vídeo inteiro nas 2 primeiras escolhas de operador de cada tempo, mais uma foto de cada tela de revelação (`revelacao_...jpg`). Se os bans de uma live falharem, mande o zip com esta pasta |
| `leituras.json.gz` | O que a análise leu (cada banner, placar (com o ícone de cada round da linha do tempo e o nosso lado, quando lidos), lobby e ícone de ban; com "Ler kills e mortes", as linhas do kill feed e, em cada plant, os quadradinhos da barra de cima de cada tela). Mande junto quando conferir uma live: com ele, a live vira teste para as próximas versões |
| `kills_linhas.npz` | Com "Ler kills e mortes", nas lives de uma tela só e, desde a 0.17.18, em todas as em grade. Na grade, cada linha do feed de cada tela, do tamanho em que é lida: é dela que sai o nome do adversário de cada kill. Na tela cheia: cada linha do kill feed recortada da tela cheia em resolução cheia, com os ícones de operador das duas pontas (2 recortes por linha, uns 5 KB cada; são esses que o OCR lê), com o segundo, a tela e a linha do `leituras.json.gz` de cada recorte, e a barra de cima da tela no momento de cada linha (em cores, metade da resolução, uns 40 KB). Fica com umas dezenas de MB por live. Com ele dá para melhorar a leitura do feed dessas lives sem o vídeo. Mande junto com a pasta |
| `caixa_preta/<live>.zip` (na pasta do conjunto, fora das subpastas) | A caixa-preta do vídeo (0.17.49 em diante, `r6rounds/caixapreta.py`): três vídeos pequenos com os momentos que importam, tirados dos quadros que a análise já lê. `feed.mkv`: a barra de cima e o kill feed de cada tela em resolução cheia (a cada 2,5 s com linha no feed, 10 s sem, 1,5 s em volta do banner), a escolha de operador e, quando o dono de uma tela morre, o card da morte ("KILLED BY"); `quadro.mkv`: o quadro inteiro pela metade nesses momentos; `geral.mkv`: a live inteira, pequena, um quadro a cada 30 s, nos banners e nos textos que não foram lidos. `indice.json` diz a hora de cada quadro e onde cada tela está. Uns 15 a 25 MB numa live de 3 mapas (mais nas mais longas, na proporção). O programa não usa para decidir nada do W/L, dos bans e das kills: serve para ver ou ler de novo, sem o vídeo, o que a leitura não guardou, e dela sai a hora das kills no botão **Relógio das kills** (`readings.load_black_box`). Se não der para gravar (disco com menos de 200 MB livres, ffmpeg que não abre), só sai um aviso no registro. Fica fora das subpastas para o zip delas não dobrar de tamanho: não precisa mandar, só a da live em que ela for pedida |
| `lobby_fotos.npz`, `tab_grade.npz` | Só na live em grade, e só quando o vídeo mostra: o recorte do lobby de antes de cada mapa e os placares do TAB abertos em alguma tela, com os nicks do outro time. Servem para conferir o nome do adversário em cada kill |
| `bans_icones.npz` | O recorte do bloco de bans de cada leitura dos ícones (em cinza, só as 6 vagas; uns 1,5 KB por leitura, 2 a 4 MB por live). Com ele dá para testar moldes novos dos ícones na live inteira sem o vídeo: um molde só entra numa versão se não piorar nenhuma live gravada. Mande junto com a pasta quando conferir os bans |
| `registro.txt` (na pasta do conjunto, com uma cópia em cada subpasta quando ela fica pronta) | O log da fila (o mesmo da janela), de todas as vezes que a fila rodou. Se um vídeo der erro, o motivo está aqui: mande junto (a cópia da subpasta já vai no zip dela) |

O programa sempre apaga o vídeo baixado no fim. Pelo
código-fonte os vídeos ficam em `videos/` e são reaproveitados numa segunda
rodada; use `--apagar-video` para não guardar.

### O relógio de cada kill (desde a 0.17.53)

Para cada kill nossa e cada morte nossa, o programa diz o que o relógio do round marcava na hora:

```
Spiritz matou Kyno.DZ 2:20
Spiritz matou Nuers.DZ 2:00
Spiritz morreu para Kyno.DZ 1:30
```

- **Onde aparece:** no `resultado.txt` (uma linha por kill e por morte, em cada round, com o link do vídeo ao lado desde a
  0.17.56), no `relatorio.html` (na linha do round: clique na kill para abrir o vídeo) e na segunda aba da `planilha.xlsx` e da `planilha_geral.xlsx`, **Relógio das kills**: uma
  linha para cada kill, morte e plant, com Data, Adversário, Mapa, Round, Lado, Resultado, Jogador, Evento (Kill, Morreu,
  Plant ou Kills do round), Opponent (o adversário daquele duelo), Relógio e Link. A primeira aba e os botões de copiar não mudam.
- **O link abre no duelo**, uns 5 segundos antes de a linha entrar no kill feed. Na aba, ele abre com um clique (desde a 0.17.56). Na
  kill sem a hora do vídeo, ele abre no começo do round.
- **O número de linhas é sempre o das colunas Kills e Died.** Quem matou 2 e morreu tem 3 linhas. A kill ou a morte sem hora
  sai com "?": a que veio da conta do TAB, a morte que só o fim do round mostrou, a que as telas mostram em horas diferentes, a linha que só
  apareceu depois do banner do round, e, na live de uma tela só, a linha que já podia estar no feed quando ele apareceu na tela.
- **Round com as kills "?" na planilha** (quase nada do feed foi lido): a primeira linha dele é "kills do round: ?" (na aba,
  Jogador "?", Evento "Kills do round" e Relógio "?"), e embaixo vêm só as kills e mortes que apareceram, com a hora. Ctrl+F em
  "?" acha todas.
- **Round jogado de novo no remake:** a hora e o link são os do round que valeu. Se o feed dele não foi lido, as kills da planilha
  ainda são as da tentativa abandonada, e a hora delas sai "?".
- **De onde sai a hora:** da tela em que a linha apareceu no kill feed, com o relógio dessa mesma tela. As telas da grade
  chegam com atrasos diferentes, então a hora de uma não serve para a outra. Com várias telas, vale a hora em que elas
  concordam. Pode ficar 1 segundo diferente do que você vê: o programa olha o feed duas vezes por segundo.
- **Depois do plant** o jogo esconde o relógio. A kill e a morte saem com o tempo desde o plant: "plant +0:12" é 12 segundos
  depois dele. O plant também tem a linha dele, com o relógio de quando foi plantado: "Kason plant 0:38"; "Adversário plant"
  quando foram eles; "? plant" quando foi nosso e não deu para saber de quem.
  Desde a 0.17.60 ele tem hora também quando acaba o round na mesma hora, antes de o tempo virar vermelho (Tryout 5/5 Border
  round 8), e quando a última leitura do relógio foi uns segundos antes dele (JJ 9/12 Bank round 1).
- Live rodada antes desta versão não tem a hora: na planilha geral, as kills dela saem com "?". Para ter a hora delas, o botão
  abaixo.
- A hora que você escrever no lugar de um "?" na aba da `planilha.xlsx` da live ("1:05") vale na `planilha_geral.xlsx` e no botão
  abaixo.

**O adversário de cada kill (coluna "Opponent").** Sai do kill feed do próprio vídeo: o nick do outro lado da linha, com a sigla
do time, como aparece na tela ("Kyno.DZ"). Não existe lista de nomes no programa, e um vídeo não usa o que saiu em outro: o
jogador que troca de nick sai com o nick daquele dia. Você não aponta nem confirma nada.

- **Na grade** (desde a 0.17.56, `r6rounds/nomegrade.py`) a letra tem poucos pixels, então nenhuma linha é lida sozinha: o programa junta todas as linhas
  do vídeo, descobre quais são os 5 jogadores que mais se repetem do outro lado, lê o nome de cada um na soma das linhas dele, e
  só então diz de quem é cada linha. Cada jogador sai escrito de um jeito só no vídeo inteiro.
- **Na live de uma tela só** a letra é grande, e o nick lido é conferido contra os 5 adversários que o TAB mostrou naquele mapa. A
  grafia do TAB também é conferida, letra por letra, com o que o kill feed diz e com a imagem (`r6rounds/nomeunica.py`; "DOMan" no TAB
  era "DDMan.CAG"): se os dois não concordam e a imagem não decide, fica a melhor leitura.
- **O lobby e o TAB ajudam na grade** quando o vídeo mostra (`r6rounds/lobbynomes.py` e `r6rounds/tabnomes.py`): o lobby com os 5 nicks confirmados dá a grafia; o TAB aberto em
  alguma tela derruba o nome de quem não estava naquele mapa. Nenhum dos dois é preciso.
- **Na dúvida, "?"**: linha mal lida, dois nomes disputando, kill que veio só da conta do TAB, morte sem autor no feed, ou o
  mesmo adversário "morrendo" duas vezes no round. O programa não chuta. A live em que ele não separa bem os 5 jogadores fica
  com "?" em tudo, ou nos nomes que não leu bem.
- **Um nome só por jogador em cada partida** (`oponente.one_name`): uma letra pode sair errada, mas "DOMan" e "DDMan" nunca ficam na
  mesma partida. Vale na live nova, na já rodada, nos dois vídeos da mesma partida (grade e tela única) e na aba "Kill Timings",
  onde vale o jeito que já está lá, também nos rounds que não estão naquele envio: a letra que você corrigir numa linha passa para a
  partida toda. Os dois são o mesmo jogador se mudam uma letra (duas, num nome comprido), se
  aparecem trocados nos mesmos lances, ou se a partida ficaria com 6 adversários. O nome de outro jogador nunca é trocado assim.
- **"TK"** quando foi entre dois jogadores nossos.
- Na aba "Kill Timings", o nome de outro jogador que você escrever fica: o programa só preenche a célula vazia ou "?" e, quando o
  dele é outro, pergunta antes. No round com uma pergunta, os nomes que faltam entram, e o resto fica como está até você responder.
- **Lives já rodadas** ganham o nome sem rodar o vídeo de novo, pelo botão abaixo ou no envio de uma pasta. Ele sai das fotos do
  kill feed que ficaram no `kills_linhas.npz` da live, e leva de 1 a 2 minutos por live em grade, só na primeira vez (o que foi
  lido fica no `nomes.json`). A live em grade de antes de essas fotos existirem fica com "?".
- **A tela que só existe por um round (desde a 0.17.60):** quando alguém cai e a grade do Discord muda, a tela nova tem
  poucas linhas para medir a letra dela. Depois de ler o vídeo todo, o programa mede com o que há e só escolhe entre os
  nomes já lidos na partida (SSG 21/5 Labs round 3, FearX 3/11). As lives já rodadas são lidas de novo, uma vez, no
  próximo envio.
- **Medido na 0.17.56:** em 31 lives em grade com linhas conferidas uma a uma (contra a mesma partida em tela única, ou a olho), 2.636
  nomes certos, 74 "?" e nenhum errado. Nas 54 lives em grade de treino, 90% das kills e das mortes têm nome; nas 18 da prova cega, 89%.
  A live borrada fica quase toda com "?", e nela uma letra de um nick ainda pode sair trocada (o jogador é o certo).
- O nome não muda nada do resto: W/L, placar, kills, mortes, primeiro duelo, objetivo e bans são os mesmos.

**As lives já rodadas: o botão "Relógio das kills"** (embaixo de "Abrir planilha geral"). Escolha a pasta de um conjunto (ou uma
subpasta dele, ou a de uma live). O programa grava nela a `relogio_das_kills.xlsx`, com as mesmas colunas da aba, e abre a
planilha.

- **Nada é baixado.** O nome do adversário sai das fotos do kill feed, e a hora sai da caixa-preta de cada live (`<conjunto>/caixa_preta/<live>.zip`, nas rodadas desde a 0.17.49):
  ela tem a barra de cima de cada tela, com o relógio. Com a live já rodada nesta versão, vale a aba da planilha dela.
- **As kills e as mortes são as que já estão na planilha da live**, com o que você já corrigiu. O programa só procura a hora de
  cada uma. A que não casar com uma linha do feed sai com "?".
- **Sem a caixa-preta** as kills aparecem do mesmo jeito, com "?" e o link do começo do round, e no fim a janela diz quais lives
  são. O mesmo com a caixa-preta estragada ou que parou de gravar no meio. A live de uma tela só ainda tem uma chance: as fotos
  da barra de cima no `kills_linhas.npz`.
- **Feche a `relogio_das_kills.xlsx` no Excel antes.** Com ela aberta o programa avisa logo no começo; se ela for aberta no meio,
  "Tentar de novo" só grava, sem ler as lives outra vez.
- Dá para cancelar no meio. O que já foi lido fica no `relogio.json` de cada live, e na próxima vez a caixa-preta dela não é lida
  de novo (vale também se você já apagou a caixa-preta). Nenhum arquivo que já estava na pasta muda.
- **Para a planilha oficial:** depois deste botão, **Enviar uma pasta para a oficial** põe as horas e os adversários na aba "Kill Timings" (ver
  "A hora de cada kill").
- Na linha de comando: `python -m r6rounds --relogio-das-kills resultados/setembro`.

## Dicas e limitações

- **Confira o `relatorio.html`.** Cada round tem a imagem do banner e o
  placar; as linhas destacadas em amarelo são as que merecem uma olhada.
- O jogo deve estar em **inglês** (é o que estava no seu exemplo). Também tenta
  reconhecer textos em português e espanhol, mas isso não foi testado.
- A janela baixa sempre em 1080 (na linha de comando, `--qualidade`): em 720 o
  download é metade, mas as telas da grade têm metade dos pixels.
- Se a detecção automática das telas atrapalhar (layout muito diferente), use
  `--area x,y,largura,altura` para analisar só um retângulo, em frações da tela.
  Ex.: `--area 0,0.165,0.333,0.33` = tela de cima à esquerda da grade de 5.
- Desempenho: o programa mede o intervalo entre quadros-chave do vídeo e, se
  for de ~2 s (o normal em lives do YouTube), decodifica só esses quadros (~7x
  mais leve), e o ffmpeg decodifica os próximos enquanto a análise trabalha no
  atual. O OCR usa 2 núcleos e o ffmpeg até 4, para não travar o PC; a mesma
  imagem não é lida duas vezes e o placar só é procurado logo depois do banner.
  Cada tela tem até 4 tentativas de OCR por round. Um aviso comprido no meio da
  tela (15 letras ou mais: "YOUR TEAM DROPPED THE DEFUSER", "ACTIVATED DEFUSER
  FOUND") tem as tentativas dele e não gasta as do banner, que muitas vezes vem
  logo depois: antes o aviso gastava tudo e o banner ficava sem leitura (SSG
  8/30, SR 9/3, SSG 9/20; há um teste com o trecho real da SSG 8/30). E,
  enquanto o round não tem banner lido, texto que volta à mesma tela depois de
  um vão sem texto (1 segundo ou mais, com pelo menos um quadro lido sem texto
  no meio: lendo só os quadros-chave, a cada 2 s, são 4 s) é outro texto, e as
  tentativas de texto do tamanho do banner recomeçam (as do aviso comprido não;
  no máximo 3 vezes por tela no round): no DZ 12/10 Fortress, atacando,
  "DEFUSER PICKED UP" e "YOUR TEAM DROPPED THE DEFUSER", um depois do outro,
  gastavam as tentativas, e o "WON ROUND 1", 1,5 s depois, ficava sem OCR
  (rounds 1 a 3 sem banner, sem placar e sem kills; há um teste com o trecho
  real). Nos 15 minutos do trecho são 127 OCRs de banner em vez de 112; nos
  trechos da SSG 9/20 e da SR 9/3, nenhum a mais. E a imagem igual a uma já
  lida na mesma tela no último minuto não é lida de novo nem gasta tentativa
  (até a 0.17.10, só a igual à última lida: com dois avisos se alternando na
  tela parada, cada volta de um aviso já lido gastava uma tentativa do banner).
  Limite conhecido, que não é desta versão: depois de um banner lido, se
  continuar aparecendo texto do tamanho do banner na tela, sem pausa de mais de
  8 s, até o banner seguinte, o seguinte fica sem leitura.
  Quando várias telas do mesmo quadro precisam de OCR (o banner, ou o aviso
  "ENEMIES PLANTED THE DEFUSER" que aparece no mesmo lugar, em 2 ou 3 telas),
  elas são lidas ao mesmo tempo por leitores auxiliares (2 por análise num PC de
  12 núcleos, 1 com 8, nenhum com 6). A varredura continua decidindo tela por
  tela, na mesma ordem: só pega a leitura pronta, e o resultado é o mesmo (os
  testes conferem o gabarito congelado com 0 e com 2 auxiliares).
  Regra para mudanças de velocidade: o resultado tem que sair idêntico. Os
  vídeos de teste têm um "gabarito congelado" (todas as decisões de cada
  round) e uma mudança que altere qualquer decisão não passa nos testes.
  O download baixa 4 pedaços do vídeo ao mesmo tempo (se falhar, tenta do jeito
  simples) e, na fila, o próximo vídeo já vai baixando enquanto o atual é
  analisado. Em PC com 6 núcleos ou mais, a fila analisa **dois vídeos ao mesmo
  tempo** (cada um com o seu leitor de OCR): uma análise sozinha deixa boa parte
  do processador parada, e duas juntas terminam a fila ~1,5-2x mais rápido. Cada
  vídeo é analisado do mesmo jeito (há um teste que roda duas análises juntas e
  exige o resultado idêntico ao da análise sozinha). Isso é o modo "Rápido"; no
  "Leve" (o padrão) vai um vídeo por vez, sem leitores auxiliares, o ffmpeg e o
  OpenCV com 2 núcleos, o programa (e o ffmpeg) presos a um terço dos núcleos e
  com prioridade abaixo do normal; há um teste que exige o gabarito congelado
  também no modo leve. No disco ficam no máximo 3
  vídeos baixados ao mesmo tempo (2 em análise + o próximo). O log mostra o andamento do download (porcentagem, MB e
  velocidade) e os avisos de pedaço que o YouTube recusou. Download que fica
  5 minutos sem receber nada é interrompido e tentado de novo do jeito simples;
  se parar de novo, o vídeo fica com erro e a fila segue. **Vídeo incompleto:**
  arquivo baixado com menos que a duração do vídeo no YouTube (mais de 30 s ou
  1% a menos), ou, no download rápido, com um pedaço que o YouTube não entregou,
  é apagado e baixado de novo do jeito simples. Leitura do vídeo que para antes do fim do arquivo é
  tentada de novo sem a placa de vídeo, do ponto onde parou; parando de novo, o
  vídeo fica com ERRO dizendo onde a leitura parou, e o arquivo é apagado. No M80
  6/15 (0.17.2), só os primeiros minutos da live foram lidos e o resultado saiu
  "Nenhum round encontrado", sem erro nenhum. No fim do `resultado.txt` (e do log) aparece quanto tempo levou
  cada etapa e quantas leituras de texto foram feitas. Desde a 0.17.17, o log (`registro.txt`) tem
  também a linha "etapas (leitura do vídeo)": por etapa (varredura, lobby, reanálise, bans, kills),
  quantas passadas do ffmpeg, se ele decodificou pela placa de vídeo ("GPU d3d11va", por exemplo)
  ou pelo processador ("CPU (sem GPU)"), quanto tempo a análise ficou esperando o próximo quadro e
  a CPU do ffmpeg e do Python. Serve para ver onde o tempo vai no PC do analista; nenhuma decisão
  usa isso (o ffmpeg só passa a escrever o que fez num arquivo temporário).
  Para forçar a decodificação de todos os quadros: `--decodificar-tudo`.
- Enquanto a fila roda, o Windows não entra em suspensão automática (a tela
  ainda pode apagar). Suspender de propósito ou fechar a tampa do notebook
  ainda para o processo.
- `--sem-placar` pula a leitura do placar (mais rápido, menos conferência).
- `--sem-bans` pula a leitura dos bans (as 12 colunas de bans ficam vazias).
- Bans: o ícone do HUD tem uns 8 pixels de altura em 720p. Numa grade de 5
  telas ele ainda é lido, mas operador com ícone muito parecido com outro pode
  trocar; quando o vencedor de uma vaga teve menos da metade das leituras, o
  relatório avisa. Em 1080 (o padrão da janela; `--qualidade 1080` na linha de comando) o
  ícone fica maior.
  Se saírem `?` ("não foram lidos"), a pasta `bans/` do vídeo mostra o que foi visto.
- O último round de uma partida só é encontrado se aparecer o banner ou o
  placar dele: confira se a quantidade de rounds bate.

## Desenvolvimento

O instalador é gerado pelo GitHub Actions (`.github/workflows/windows-installer.yml`)
numa máquina Windows, quando a versão ainda não foi publicada (os outros envios
passam só pelo `gate-rapido.yml`: lint e testes leves): roda os testes, empacota com PyInstaller
(`packaging/r6rounds.spec`), roda o autoteste do programa empacotado
(`R6Rounds.exe --selftest`), cria o instalador com Inno Setup
(`packaging/installer.iss`), instala, roda o autoteste de novo e publica em
Releases. Para gerar no seu próprio Windows: `packaging/build_windows.ps1`.

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

`tests/data/` tem os dois prints reais da grade e recortes deles (5 banners
"WON ROUND 1", 3 "LOST ROUND 11" e 2 placares 6-5 em Villa). Para os testes de
ponta a ponta:

- `tests/make_grid_video.py` gera uma live sintética da grade do Discord com 3
  partidas, telas dessincronizadas, troca de 5 para 4 telas, placar entre os
  rounds, um round ilegível em todas as telas, um round sem banner e uma tela
  travada;
- `tests/make_synthetic_video.py` gera um vídeo de um POV só com 2 mapas.

`tests/lives_reais/` tem as lives reais conferidas pelo analista, e toda versão
nova tem que continuar acertando todas (`tests/test_lives_reais.py`): as
`.json.gz` são as leituras gravadas pela análise (`leituras.json.gz`, com o
resultado conferido) e a montagem dos rounds é refeita com elas; as `.csv` são
o `rounds.csv` de lives analisadas antes disso, e a montagem é refeita a partir
dos banners e placares de cada round. Os bans dessas lives são refeitos das
escolhas gravadas em cada leitura; desde a 0.15.1 a análise também grava o
recorte dos ícones (`bans_icones.npz`, `bans.icon_block`), e com ele a leitura
pode ser refeita com outros moldes, nos mesmos pixels (`bans.reread`). O que tem que ficar igual é o resultado
(mapa e W/L de cada round); a forma de detectar pode mudar. Para colocar uma
live conferida nos testes: `python tests/add_live.py <zip da pasta> <nome>`
(com `--certo Mapa=WLWL...` para um mapa que a execução errou, `--mapa-falso 3`
para um mapa que não existiu e `--sem-leitura Kafe=12:W` para um round cujo
banner a análise não leu: fica anotado, porque nenhuma montagem das leituras
consegue dar esse round).
