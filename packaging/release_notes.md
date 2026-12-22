## Novidades nesta versão

- **Botão "Enviar para a oficial".** Em cada vídeo pronto, e "Enviar uma pasta para a oficial" embaixo da planilha geral. O que está vazio na aba "Dados das Taticas" é preenchido sozinho, na coluna e na linha certas. O que já tem outra coisa aparece numa lista, com o que está na planilha e o que o programa leu, e só troca o que você marcar. Mapa que ainda não está lá entra no espaço reservado do dia ou no primeiro bloco livre.
- Na primeira vez são uns 5 minutos para ligar com a planilha (a janela mostra os passos). Ela continua privada: quem escreve é um script do Google na sua conta, que só responde ao seu programa. O teste do final só lê.
- Na dúvida sobre qual é o mapa (outro dia, time que nunca apareceu, W/L que não batem), nada dele é gravado antes de você dizer sim. Fórmulas, bans, Strat, HIGHLIGHT, "OP" e "1vX" nunca são tocados.
- **Coluna Bomb.** Na defesa, lida embaixo da escolha de operador. No ataque, só pelo aviso "BOMBS FOUND"; sem o aviso fica vazia, como você decidiu. Sai na planilha de resultados e vai para a oficial pelo botão. Live já rodada precisa rodar de novo para ganhar a Bomb.
- Bomb contra a sua planilha: treino 282 certas, 3 diferentes e 2 sem leitura; prova cega 78 certas, nenhuma diferente e 1 sem leitura (rounds de defesa). No ataque, 8 de 8 certas nos 12 rounds de 2 vídeos conferidos; os outros 4 não têm o aviso.
- **Coluna "Link do round"**, no fim da planilha de resultados: o vídeo no começo de cada round.
- **Kills: rede nova e regras gerais.** A rede que lê as linhas do kill feed foi treinada de novo, só com lives de treino. Regras novas: a linha com pouca certeza fica com o nome que as outras telas leem; quem mata e quem morre trocados são corrigidos; a mesma linha achada de novo não vira outra kill; um round não passa de 5 kills; quem sai do jogo com o round valendo conta como morto; round sem o aviso do resultado é separado do seguinte.
- **Contra a 0.17.47, 63 lives recentes, treino:** rounds de kills inteiros 586 → 609 de 625, 1º duelo 1448 → 1460 de 1476, Kills +20 células, Died +5.
- **Prova cega** (separada): rounds de kills inteiros 192 → 220 de 239, 1º duelo 366 → 372 de 383, Kills +26 células, Died +9.
- **Lives antigas (105):** 1º duelo no treino 449 → 450 de 483; cega igual, 262 de 300.
- **Uma célula saiu de certa para errada**, no treino: SSG 5/21 Labs r3, morte do GMZ. A versão antiga acertava por acaso: lia como morte dele a mensagem "Hotancold.M80 has left the game", e o feed não mostra o GMZ morrendo. Mando o link para conferirmos. Na prova cega, nenhuma.
- Rounds com mais de 5 kills, que são impossíveis: 55 → 4, nas 168 lives. W/L, placar, bans e objetivo iguais em todas.
- Rounds sem gabarito que mudaram: 143, na planilha que mando no chat, com o link de cada um.
- As lives que você já rodou também ganham as kills novas: elas saem dos recortes e das leituras que já estão nas pastas.

### Versão 0.17.47

- **Kill dupla (grade).** Quando o mesmo jogador mata duas vezes em menos de 1,5 s, as duas linhas caíam no mesmo grupo e contavam uma kill só (WC 5/22 Labs r11, GMZ; SSG 5/21 Kafe r4, Atom). Agora contam duas se em 2 telas ou mais aparecem duas linhas dele vivas ao mesmo tempo, nascidas a meio segundo ou mais uma da outra.
- A kill anterior do mesmo jogador, empurrada para a 2ª fileira do feed quando a nova chega, não conta como a 2ª kill: o rastreio às vezes abre outra faixa para ela (FaZe 5/3 Labs r10, Kason).
- **Fogo amigo nosso não vira kill (grade).** A kill cuja linha tem as duas caixinhas (quem matou e a vítima) da mesma cor em 2 telas ou mais não conta. A cor é medida na linha física com mais linhas do evento, não na 1ª que nasceu (DZ Acad 6/11 Bank r6: o fogo amigo do Atom no Spiritz saiu, e o round volta a ter 5 kills).
- **Pausa longa entre rounds.** Quando a transmissão para entre dois rounds, a janela do round começa na tela de abertura dele, e não 75 s depois do banner anterior: uma linha da pausa virava o 1º duelo (WC 5/22 Clubhouse r3, agora o OPK do Hotancold).
- **Morte só pelo ícone no round perdido por eliminação (grade).** Quando um de vocês só tem a morte pelo ícone da barra e a linha da morte dele no feed foi lida com outro nome (Kason.SSG de maio), a linha passa a ser dele se a rede dá a vítima ausente em 3 telas.
- E a linha da morte dele que ficou fora dos eventos, antes do 1º evento, ordena o 1º duelo (FaZe 5/3 Labs r8 e Tryout 5/7 Fortress r11: OPD do Kason).
- **Contra a 0.17.46, nos mesmos espelhos, treino:** icones_parte_1: rounds de kills inteiros 76 → 77 de 96, 1º duelo 233 → 234 de 240. 10 conjuntos: rounds 433 → 436 de 477, 1º duelo 928 → 930 de 947. icones_parte_2_aaa: rounds 120 → 121 de 132, 1º duelo 129 → 130 de 132. icones_parte_2 parte 1 e icones_parte_3: iguais.
- **Prova cega** (separada, nada ajustado nela): icones_parte_1: rounds de kills inteiros 46 → 47 de 72 (1º duelo igual, 70 de 72). 10 conjuntos: rounds 102 → 104 de 143, 1º duelo 204 → 206 de 215. icones_parte_2 parte 1: rounds 31 → 32 de 36, 1º duelo 68 → 69 de 72. icones_parte_3: igual.
- **Nenhuma célula saiu de certa para errada** em nenhum conjunto, treino ou cega. W/L, placar, bans e objetivo iguais em todos.
- Rounds sem gabarito que mudaram: 4, na planilha que mando no chat, com o link de cada um (a conta de todos fecha; o DZ Acad Bank r6 passou a fechar).
- As lives que você já rodou também ganham isso: tudo sai das leituras e dos recortes que já estão nas pastas.

### Versão 0.17.46

- **Leitor de nomes por rede neural (grade).** Uma rede pequena lê a linha inteira do feed (quem matou e a vítima: os 5 nomes nossos ou "outro"). Ela lê o que os moldes não leem: nick com outra tag (Kason.SSG, Hotancold.M80), a caixa escura de maio e as lives borradas de junho.
- Ela foi treinada só com lives de treino, com os rótulos que o próprio programa já dava com segurança (nunca o gabarito e nenhuma live da prova cega). Vai dentro do programa e roda na CPU, em poucos segundos por live.
- A rede só fala quando tem certeza (0,70 na linha); senão fica a leitura de sempre. O nome que só ela leu precisa de outra tela confirmando a mesma linha (com o mesmo nome ou com a própria rede dando o nome naquela tela).
- Não valem: a linha velha da mesma tela achada de novo, a linha de relâmpago (vista 2 vezes), a linha que as telas olhando o feed não viram nascer, a kill só da rede de quem já morreu no round. Quando a rede tem certeza de que quem matou é do adversário, o nome nosso que os moldes davam sai.
- **Telas atrasadas.** Cada tela é a transmissão de um jogador, e algumas chegam 2 a 4 s depois das outras. A mesma kill nascia em dois grupos de telas e contava duas vezes (SSG 6/16 pt 2 Lair r5: Kason e Spiritz). Agora a kill igual a uma contada até 4 s antes, só em outras telas, sem linha nova nas telas da 1ª, é a mesma.
- **1º duelo pelos ícones:** quando a única vítima dos ícones vem pelo menos meio segundo antes do feed e não aparece em nenhuma linha do feed do round, ela dá o OPD. Ela nasceu de uma piora da prova cega com a rede (SSG 5/4 Bank r6) e, como manda a regra, virou regra geral conferida no treino.
- **Contra a 0.17.45, nos mesmos espelhos, treino:** icones_parte_1: Kills +34 células, Died +10, 1º duelo 202 → 233 de 240, rounds de kills inteiros 50 → 76 de 96. 10 conjuntos: Kills +50, Died +31, 1º duelo 853 → 928 de 947, rounds de kills inteiros 384 → 433 de 477.
- icones_parte_2_aaa: Kills +6, Died +1, 1º duelo 128 → 129 de 132, rounds de kills inteiros 115 → 120. icones_parte_2 parte 1: 1º duelo 52 → 56 de 60. icones_parte_3: 1º duelo 224 → 237 de 240.
- **Prova cega** (separada, nada ajustado nela): icones_parte_1: Kills +22, Died +3, 1º duelo 64 → 70 de 72, rounds de kills inteiros 33 → 46 de 72. 10 conjuntos: Kills +26, Died +12, 1º duelo 189 → 204 de 215, rounds 85 → 102 de 143. icones_parte_2 parte 1: Kills +7, 1º duelo 62 → 68 de 72, rounds 26 → 31 de 36. icones_parte_3: 1º duelo 34 → 35 de 36.
- **Duas células saem de certas para erradas, e as duas eram certas por acaso** (mando os links para você conferir): LIQUID 11/3 Lair r1, Kason (a kill que contava era a linha da morte dele lida como kill numa tela; a de verdade nasce depois da janela do round) e SSG 5/20 Fortress r3, Hotancold (prova cega: contava o fogo amigo dele).
- W/L, placar, bans e objetivo iguais em todos os conjuntos. Rounds sem gabarito que mudaram: 212 (35 da prova cega), na planilha que mando no chat, com o link de cada um.
- Em 2 desses rounds a conta passou de 5 kills: SSG 6/16 pt 2 Bank r11 (o Hotancold passa de 1 para 2, certo nos recortes; a 3ª do Spiritz já vinha errada) e DZ Acad 6/11 Bank r6 (o fogo amigo do Atom no Spiritz, no fim do round, contado como kill do Atom).
- Os 2 rounds da prova cega que a regra dos ícones acerta (SSG 5/4 Bank r6 e Fortress r7) estão na nota da cega acima.
- As lives que você já rodou também ganham isso: a rede lê os recortes do kills_linhas.npz que já estão nas pastas.

### Versão 0.17.45

- **A mensagem "Friendly Fire" nas lives de maio (grade).** No FaZe 5/3 Chalet round 7, a frase "Friendly Fire turned off until Action Phase" (1:15:26, ainda na dronagem) virava kill e 1º duelo. O molde geral das mensagens não pegava a frase no desenho de maio (caixa escura atrás).
- Agora, quando um tipo de mensagem tem poucos candidatos na live, o molde da live sai dos recortes de maior nota, fora das linhas que já são outra mensagem: FaZe 5/3 +198 linhas filtradas, SSG 5/21 +128, Tryout 5/7 +104, todas a frase. O Chalet round 7 do FaZe passa a ter o OPK do Kason, como você conferiu (1:17:13).
- Isso também tirou uma kill a mais do Hotancold no CAG 11/4 Villa round 1 (a conta do round tinha 6 kills e agora tem 5).
- **A ordem dos ícones de cada tela (grade).** Como você explicou, a ordem não é fixa (o dono sempre à direita), mas num mapa ela costuma se repetir. O programa aprende, mapa a mapa, quais lugares da barra apagam juntos nas mortes nossas, e cada grupo leva o nome que as mortes do feed mais votam (o nick mal lido, como o Kason.SSG lido "Atom", fica com o nome que sobra).
- A morte nossa dos ícones que ficava sem nome ganha o nome do grupo (pelo menos 2 telas, e 2/3 delas no mesmo grupo), se o jogador não tem kill depois no round; vale também para o 1º duelo. Esse nome não ensina o nick da tela: ensinar mudava os nicks aprendidos e piorava a leitura.
- **icones_parte_1 (espelho de hoje), contra a 0.17.44:** treino 1º duelo 199 → 202 de 240, Died +5 células, rounds de kills inteiros certos 48 → 50 de 96. **icones_parte_2_aaa:** treino Died +2 células, rounds de kills inteiros certos 113 → 115 de 132. **icones_parte_2 parte 1:** igual.
- **Nos 10 conjuntos conferidos antes:** treino 1º duelo 852 → 853 de 947; o resto igual.
- **Prova cega** (separada): icones_parte_1 1º duelo 63 → 64 de 72, Died +2 células; icones_parte_2 parte 1 e os 10 conjuntos iguais. Nenhuma célula de certa para errada em nenhum conjunto.
- W/L, placar, bans e objetivo iguais em todos os conjuntos. Rounds sem gabarito de kills que mudaram: 26 com uma morte nova pela ordem dos ícones (1 da prova cega) e o CAG 11/4 Villa round 1 (que passou a fechar a conta); nenhuma conta de round piorou. Lista na planilha que mandei no chat, com o link de cada morte nova.
- As lives que você já rodou também ganham isso: as mensagens saem dos recortes do kills_linhas.npz e a ordem dos ícones das leituras que já estão nas pastas.

### Versão 0.17.44

- **1º duelo pela cor das caixinhas (grade).** Muitas vezes o 1º duelo de verdade era uma linha que o programa já tinha, mas fora do 1º duelo: a kill da conta do round (lida numa tela só) ou a morte achada pelos nicks aprendidos, com o nick mal lido nas outras telas (Kason.SSG, Hotancold.M80, o Kason.100T borrado de junho).
- Agora cada linha ganha o seu "lado" pela cor: a caixinha de quem matou comparada com a da vítima, na cor do nosso time naquela tela. Essa linha vira o 1º duelo só com a cor de kill nossa (ou de morte nossa), e a morte só sem ícone de outro nosso apagando junto.
- A linha do adversário matando o próprio time tem as duas caixinhas da mesma cor e não passa: no SSG 6/16 pt 2 Border r11, "Raid.SSG → Dream.SSG" lida "GMZ" numa tela não tira o 1º duelo do Hotancold.
- **Nome trocado pelo nick aprendido:** a kill ou morte que a leitura com os nicks aprendidos dá com outro nome, na mesma linha, troca de nome. Só com nota firme (0,70 e 0,08 de folga), sem sinal de 2 kills juntas, e com quem matou ainda vivo.
- **OPD pelo ícone do dono:** quando o feed e os ícones dão OPD com nomes diferentes, vale o do ícone do dono, se só uma tela teve o ícone do dono apagando (FaZe 5/3 Chalet r9 e r11, Labs r8).
- A kill que valeu pela mesma linha física noutra tela também pode ser o 1º duelo.
- **10 conjuntos conferidos antes, contra a 0.17.43 (mesmo espelho):** treino 1º duelo 832 → 852 certos de 947 (+20), Kills +2 células; nenhuma célula de certa para errada.
- **icones_parte_1:** treino 1º duelo 192 → 199 de 240, Kills +2 células. **icones_parte_2 parte 1:** treino 1º duelo 51 → 52 de 60. **icones_parte_2_aaa:** igual (já estava em 128 de 132 no 1º duelo).
- **Prova cega** (separada): icones_parte_1 1º duelo 58 → 63 de 72, Died +2; 10 conjuntos 1º duelo 184 → 189 de 215, Died +2. Nenhuma célula de certa para errada.
- Três pioras cegas que apareceram no caminho foram desfeitas pela causa, com regra geral conferida no treino (ícone do dono apagando em 2 telas, ícone de outro nosso morrendo junto da morte extra, 2 kills juntas na mesma tela).
- W/L, placar, bans e objetivo iguais em todos os conjuntos. Rounds sem gabarito de kills que mudaram: 3 (a conta de cada um continua fechando igual), mandados no chat com os links.
- As lives que você já rodou também ganham isso: o lado pela cor sai dos recortes do kills_linhas.npz que já estão nas pastas.

### Versão 0.17.43

- **Kills e mortes pelos nicks aprendidos da própria live (grade).** O programa decide como sempre e depois usa as mortes que decidiu (pelo feed e pelos ícones da barra) para aprender o nick de cada um de vocês naquela live, tela por tela (Kason.SSG, Hotancold.M80, nick borrado). Com 4 mortes ou mais de um jogador numa tela, o nick dele vira um molde dessa tela.
- Com esses moldes o feed é lido de novo, e essa 2ª leitura **só completa** a de sempre: entra a kill que ela acha sem nenhuma kill nossa a até 1,5 s (de quem estava vivo, sem passar de 5 no round, e lida pelo nick aprendido de quem matou) e a morte de quem ainda não tinha morrido (essa não vira o 1º duelo). Nada do que já estava decidido sai ou muda de nome.
- **Tela que escurece inteira não dá morte pelo ícone do dono:** com 3 ou mais ícones nossos da mesma tela apagando a até 1 s, é a tela escurecendo (Tryout 5/5 Consulate r11, tela 2).
- **icones_parte_1 (espelho de hoje), contra a 0.17.42:** treino Kills +11, Died +3, 1º duelo +1, rounds de kills inteiros certos 39 → 47 de 96; nenhuma célula de certa para errada.
- **icones_parte_2 parte 1:** treino 1º duelo +1; o resto igual; nenhuma pior.
- **Nos 10 conjuntos conferidos antes:** treino Kills +10, Died +15, 1º duelo +2, rounds de kills inteiros certos 374 → 383; nenhuma célula de certa para errada. W/L, placar, bans e objetivo iguais em todos.
- **Prova cega** (separada): icones_parte_1: Kills +20, Died +5, 1º duelo +3, rounds de kills inteiros certos 20 → 33 de 72. 10 conjuntos: Kills +21, Died +12, 1º duelo +3, rounds de kills inteiros 74 → 85. Nenhuma célula de certa para errada.
- Rounds sem gabarito de kills que mudaram: 54 linhas (algumas são a mesma live em dois conjuntos), quase todas kill ou morte do Kason e do Hotancold nas lives de maio e junho; nenhum round passou a ter mais de 5 kills (o DZ Acad 6/11 Border r11 já tinha 6 na 0.17.42). Lista na planilha que mandei no chat, com o link de cada um.
- As lives que você já rodou também ganham isso: eu refaço as contas com os recortes do kills_linhas.npz que já estão nas pastas.

### Versão 0.17.42

- **Morte pelos ícones só com queda de verdade do ícone do dono.** No Tryout 5/5 Border r7 a 0.17.41 dava o Spiritz morto em 20161, e você conferiu que ele só foi nocauteado. Na tela dele, o ícone dele estava mais claro na preparação e foi apagando devagar: passou do limite sem cair. A morte de verdade cai de uma vez (a do Hotancold, na mesma hora, foi de 116 para 60 de brilho).
- Agora o ícone do dono só dá o nome de quem morreu se os 3 s depois ficarem até 85% dos 3 s antes (no brilho ou na cor).
- **O dono da 5ª tela por eliminação.** Quando 4 das 5 telas têm dono conhecido, a 5ª é do nosso que sobra. Assim o ícone dele também dá o nome de quem morreu (no SSG 5/21 e no Tryout 5/5 era o Kason). Esse nome só vale sozinho: se outro dono apagou o ícone na mesma morte, fica só o outro.
- **Nas 6 lives de treino com os ícones (icones_parte_1, partes 1 e 2):** células de Died +6 certas, 1º duelo +1, nenhuma pior; rounds de kills inteiros certos 37 → 39 de 96. O Border r7 do Tryout 5/5 fica certo, e as 9 mortes novas da 0.17.41 que você confirmou continuam.
- Sem gabarito de kills, mudou 1 round: Tryout 5/5 Nighthaven Labs r11, o Kason passa a morrer (em 13794, junto com a última kill do GMZ). A conta fecha: 5 kills, round ganho por eliminação.
- **Prova cega** (SSG 5/4 e SSG 5/20): igual à 0.17.41.
- Nos 10 conjuntos conferidos antes: igual, byte a byte.
- A lista icones_parte_2 que você está rodando na 0.17.41 vale do mesmo jeito: as leituras são as mesmas, e eu refaço as contas com elas.

### Versão 0.17.41

- **Kills e 1º duelo na grade pelos 10 ícones da barra de cima (ideia sua).** Quem morre fica com o ícone apagado em todas as telas no mesmo meio segundo. Nas lives rodadas na 0.17.39 ou depois (que gravam os ícones), o programa usa isso em duas coisas:
- **Mortes nossas que o feed não deu** (o nick com outra tag em maio, a linha não lida): o 5º ícone nosso de cada tela é o do dono dela. Se ele apagou, quem morreu foi o dono; sem dono conhecido, vale a única tela que perdeu a barra (a câmera da morte). Só vale morte vista em pelo menos 3 telas.
- **1º duelo (OPK/OPD):** quando a 1ª morte pelos ícones vem pelo menos meio segundo antes da 1ª linha do feed, e o lado dela é outro, vale ela. OPD de quem morreu (como acima, ou a morte do feed a até 3 s), OPK de quem tem a kill no feed a até 3 s. Morte do outro lado a menos de 1 s é empate e fica o do feed; sem o nome, também fica o do feed.
- 3 ou mais mortes no mesmo meio segundo não valem: é a grade trocando de telas.
- No texto do round aparece "pelos ícones da barra de cima: mortes de ..." ou "o primeiro duelo", para você saber de onde veio.
- **Nas 4 lives da icones_parte_1 (parte 1), todas de treino:** células de Died +21 certas, nenhuma pior; rounds de kills inteiros certos 20 → 24 de 72; 1º duelo 86 → 94 de 132, nenhum pior. W/L, placar, bans e objetivo: iguais.
- Rounds sem gabarito de kills que mudaram (Shopify 6/4 e Tryout 5/7): 8. Em 4 deles o 1º duelo mudou e bate com o gabarito do 1º duelo; nos outros, mortes novas pelos ícones, com a conta do round fechando.
- **Prova cega:** nenhuma live cega com os ícones gravados chegou ainda (as cegas das listas icones_parte_1/2 vêm nas próximas partes), então os números da prova cega são os da 0.17.40. Vão ser medidos quando chegarem, sem ajustar nada nelas.
- Nos 10 conjuntos conferidos antes (rodados antes da 0.17.39, sem os ícones), nada muda.
- Lives rodadas antes da 0.17.39 não têm os ícones: para usar isso nelas, é preciso rodar o vídeo de novo.

### Versão 0.17.40

- **Menos opções na janela (pedido seu).** Saíram "Vídeo privado?", "Qualidade" e "Máx. rounds por partida".
- **Login automático:** o programa tenta baixar sem login e, se o YouTube pedir login (ou não der para ler o login de um navegador), tenta o próximo jeito: login do Firefox, o arquivo cookies.txt, e o login do Chrome, do Edge, do Brave e do Opera (só os navegadores instalados). Outro erro (um pedaço do vídeo que não veio, vídeo indisponível) vai direto para a tela, como antes.
- O jeito que funcionou vai primeiro no próximo vídeo e fica guardado para a próxima vez. A escolha que você tinha em "Vídeo privado?" é o primeiro jeito tentado até lá.
- O cookies.txt é procurado em `Documentos\R6 Rounds\cookies.txt`; o que você tinha escolhido numa versão antiga continua valendo.
- **Qualidade sempre 1080** e **no máximo 12 rounds por partida.** Com "Ler kills e mortes" marcado (o seu caso), o download já era em 1080, então nada muda nos resultados.
- A lista que você está rodando na 0.17.39 vale do mesmo jeito: não precisa rodar de novo por causa desta versão.

### Versão 0.17.39

- **Kills na grade: a conta do round.** No round ganho por eliminação os 5 adversários morreram, então o time fez 5 kills. Quando o programa contava menos, a kill que só uma tela lia ficava de fora; agora ela completa a conta.
- Só vale leitura firme: a linha vista pelo menos 4,5 s, o nome com folga sobre o 2º nome e a mesma linha nascendo em pelo menos 2 outras telas. Quem matou não pode ter morrido antes, e a conta nunca passa de 5.
- Essa kill conta, mas não vira o 1º duelo (a hora dela vem de uma tela só).
- **Nos 10 conjuntos conferidos (as partes de maio/junho, dezembro e kills_0.17.36 parte 1), treino:** células de Kills +16 certas, nenhuma pior. Rounds de kills inteiros certos: 337 → 342 de 441.
- **Prova cega** (só medida, nada ajustado nela): células de Kills +15, nenhuma pior; rounds de kills inteiros certos 71 → 74 de 143.
- 1º duelo, Died, W/L, placar, bans e objetivo: iguais à 0.17.38. FearX 11/3 (kills_0.17.36 parte 2): igual.
- Um round sem gabarito que você conferiu (SSG 6/16 parte 2 Bank r3, GMZ 2 kills) fica certo: a kill achada de novo depois do banner não conta de novo.
- Rounds de treino sem gabarito de kills que mudaram: 42, todos ganhos por eliminação, com a conta subindo e nunca passando de 5 (22 fecham em 5). Na prova cega, 6.
- Nas lives já rodadas, o resultado só muda rodando o vídeo de novo.
- **Novo: o programa grava os 10 ícones da barra de cima de cada tela (ideia sua).** Os 5 nossos e os 5 deles, quadro a quadro: quem morre fica com o ícone apagado em todas as telas no mesmo instante. A próxima versão vai usar isso para o 1º duelo (OPK/OPD) e a conta das kills. Por enquanto só grava, e nenhum resultado muda por isso.
- Para isso, as lives precisam ser rodadas de novo nesta versão (a lista vai junto).

### Versão 0.17.38

- **A fila de vídeos abre vazia (pedido seu).** Até a 0.17.37 o programa guardava o 1º link da última fila e o punha de volta na linha 1 ao abrir, inclusive depois de atualizar (o Shopify 6/4 que apareceu na fila do kills_0.17.36). Agora a fila sempre começa vazia.
- Nada muda na análise: os resultados são os mesmos da 0.17.36.

### Versão 0.17.37

- **Nome do conjunto pela planilha (pedido seu).** Com o campo "Nome do conjunto" em branco, "Importar planilha..." preenche o nome com o nome do arquivo da planilha, sem a extensão ("kills_0.17.36.xlsx" vira "kills_0.17.36").
- Um nome já digitado nunca é trocado, e você pode mudar o nome preenchido antes de começar a fila. Se já existir um conjunto com esse nome, o programa avisa ao começar, como num nome digitado.
- Nada muda na análise: os resultados são os mesmos da 0.17.36.

### Versão 0.17.36

- **Kills na grade: regra das cores (ideia sua).** Numa tela, o nosso time e o adversário têm sempre cores diferentes na caixinha atrás do nick. Um nome nosso lido numa caixinha da cor do adversário é o nick de um adversário parecido com o nosso, e deixa de contar.
- A caixinha é semitransparente: com uma parede verde atrás, a roxa do nosso time fica parecida com a verde-amarela do adversário. Por isso o programa compara as duas caixinhas da mesma linha (o mesmo fundo atrás) com a diferença entre as cores dos times naquela tela, medida nas linhas que ele lê com segurança.
- A tela só usa a regra quando as cores dos dois times estão bem separadas, e só valem os recortes da linha embaixo do feed (o de uma fileira acima é pego com o feed rolando, com metade de cada linha).
- A linha lida como "um dos nossos matou outro dos nossos" com a vítima na cor do adversário não vira kill de quem matou quando outra tela lê outro nome nosso nessa linha (CAG 12/4 Kafe r3, JJ 12/9 Villa r11).
- **Só nas lives lidas a partir da 0.17.30**, que guardam os recortes do feed em cores. Nas outras, nada muda.
- Quando a linha que perdeu o nome por causa da cor deixaria as telas empatadas entre dois rótulos, o voto fraco dela não entra no desempate (SSG 6/16 parte 2 Bank r9: a morte do Hotancold, o 1º duelo, volta).
- **Nos 9 conjuntos com cor (as 5 partes da refazer_maio_junho e os 4 de dezembro), treino:** comparados com a 0.17.35, células de Kills +6 certas, Died +1, 1º duelo +4, nenhuma pior; comparados com a 0.17.34, Kills +37, Died +13, 1º duelo +31, nenhuma pior.
- Rounds de kills certos no treino: 273 (0.17.34) → 291 (0.17.35) → 295 de 383; 1º duelo certo: 621 → 648 → 652 de 743. W/L, placar, bans e objetivo iguais.
- **Prova cega** (só medida, nada ajustado nela), comparada com a 0.17.34: Kills +30 e −2, Died +15, 1º duelo +18, objetivo +1; rounds de kills certos 67 → 71 de 143; 1º duelo certo 163 → 181 de 215.
- As 2 células da cega que pioram: SSG 5/4 Chalet r12 (vem da 0.17.35) e SSG 5/20 Clubhouse r10, kills do Hotancold.
- No SSG 5/20, a regra tira (certo) o nome do Hotancold da linha da morte dele, e esse nome era, por acaso, o 3º voto da kill dele 1 s antes. Devolver esse voto piora o treino (FaZe 5/3 Chalet r11 ganha uma morte falsa do Atom).
- Rounds de treino sem gabarito de kills: 2 avisos novos na coluna Conferir kills, rounds ganhos por eliminação que passam de 5 para 4 kills. No SSG 6/16 parte 2 Border r11, a 5ª kill era falsa (duas leituras erradas do GMZ); no Tryout WEIBO 5/6 Chalet r9, a kill era do Kason e saía para o GMZ, já morto.
- Nos dois, a kill que falta de verdade nenhuma das versões acha.
- Fecham a conta: G2 5/6 Bank r7 e Clubhouse r3.
- Objetivo da cega, 5F 6/7 Border r9 (vem da 0.17.35): o feed agora lê certo a morte do Atom e a kill do Kason no fim do round, e o card WATCHING do replay dá o Kason como quem desativou, como você conferiu. O gabarito dizia Hotancold, e a 0.17.34 também, porque lia o Kason morto.
- Da 0.17.35, nos conjuntos novos: Tryout 5F 5/7 Fortress r5 e Packer 6/5 Border r6 passam a 6 kills. A kill nova é verdadeira nos dois; a que sobra já vinha da 0.17.34: no Tryout, a do Atom contada duas vezes (a linha volta quando some a mensagem "has found the bombs"); no Packer, a do Hotancold lida também como do GMZ.
- Nas lives já rodadas, o resultado só muda rodando o vídeo de novo.

### Versão 0.17.35 (não foi publicada: saiu junto com a 0.17.36)

- **Kills na grade: segunda leitura dos nomes.** Nas telas em que os moldes de sempre leem pouco (lives de maio com a caixa escura atrás da linha, lives de junho borradas, telas de outro tamanho, nick com outra tag como "Kason.SSG"), o programa relê os nomes nos recortes das linhas, com os moldes inteiros no tamanho que a própria live mostra.
- A troca é tela por tela e só onde a segunda leitura lê bem mais que a de sempre e lê bem a tela; nas outras telas fica tudo como antes. O nick com outra tag é aprendido do próprio vídeo, só de linhas em que quem matou não é um dos nossos.
- Quando as duas leituras de uma linha discordam, vale a leitura inteira mais firme, nunca um pedaço de cada (Shopify 6/4 Bank r1: a kill do Spiritz volta). O nome que só a segunda leitura dá, sem ser leitura firme, perde para 2 telas que leem outra coisa (SSG 5/26 Kafe r10).
- **Kills na grade: a mesma kill contada duas vezes pela linha achada de novo.** A linha velha que sobe no feed e é achada de novo junto com uma kill nova do mesmo jogador não conta como outra kill (Packer 5/24 Bank r6, CAG 12/4 Villa r8). Isso vale em toda live em grade, mesmo sem a segunda leitura.
- **O resultado de um vídeo novo é exatamente o da conferência.** A análise agora decide com as notas como ficam gravadas (3 casas), as mesmas de quando as leituras são refeitas; antes, uma nota no limite podia sair diferente nos dois.
- **Nos 35 lotes que você já rodou (comparados com a 0.17.34), treino:** células de Kills +39 certas e −3, Died +16 e −2, 1º duelo +60 e nenhuma pior; rounds de kills certos 476 → 496 de 607. W/L, placar, bans e objetivo iguais.
- As 5 células de treino que saem de certas para erradas são todas do SSG 8/30 Chalet r4/r6, em que o gabarito da espelho do dia estava errado (você corrigiu em 19/12). Com o gabarito corrigido sobra 1: Spiritz morreu no r4, que a 0.17.34 acertava por acaso.
- **Prova cega** (só medida, nada ajustado nela): células de Kills +40 e −3, Died +15, 1º duelo +13; rounds de kills certos 120 → 131 de 239. As 3 células que pioram estão em rounds que já estavam errados.
- Nos rounds sem gabarito de kills, a regra da kill contada duas vezes tira 1 kill de alguns rounds antigos; 8 deles ficam sem aviso na coluna Conferir kills (lista no relatório).
- Nas lives já rodadas, o resultado só muda rodando o vídeo de novo.

### Versão 0.17.34


- **Kills na grade: a última kill do round ganho por eliminação.** Ela aparece no feed junto com o banner do fim do round, e muitas vezes o nome de quem matou sai com nota baixa e quase igual nos 5 nomes. Nas lives de treino, 127 rounds ganhos por eliminação ficavam sem ela.
- Agora, no round ganho por eliminação com menos de 5 kills e sem kill lida no banner, a linha que nasce com o banner (embaixo do feed, em 3 telas ou mais, vista 6 quadros ou mais) é votada.
- O voto: em cada tela, a nota de cada nome menos a nota que esse nome costuma ter naquela tela, somada nas telas. A kill vale com o 1º nome pelo menos 0,15 à frente do 2º e na frente em 2 telas ou mais.
- Travas: não conta para quem já morreu, nem para quem tem outra kill a até 3 s (a mesma linha atrasada noutra tela), nem com um dos nossos morrendo na linha ou mensagem do jogo junto. O round nunca passa de 5 kills e essa kill não vira o 1º duelo.
- **A última kill que aparece logo depois do banner.** A linha nova que só aparece até 4,5 s depois do banner (tela atrasada) conta no round que acabou, se ele ainda precisa dela, e não vira o 1º duelo (SSG 6/16 pt 2 Bank r10, Spiritz).
- **"Provável" na coluna Conferir kills.** No round ganho por eliminação que ficou com 4 kills, com um nome à frente na linha do banner por 0,10 a 0,15, o aviso diz "falta 1; provável X às m:ss". Os kills não mudam.
- **Tela que lê bem o nome não veta mais a kill (DZ 12/14 Chalet r2, sua resposta).** Agora ela não veta quando nela o nome está na frente como quem matou e ele está na frente em 2 telas ou mais da linha. O round sai GMZ 2 e Spiritz 1, como você contou.
- **Tela única: round de antes da gravação (SR 12/16 STATS Kafe r1, sua resposta).** O round que só aparece pela tela "ROUND N+1", com a entrada na partida ("Voice chat may be monitored...") menos de 30 s antes dela, volta a NOT IN THE VOD.
- **Nos 35 lotes que você já rodou (comparados com a 0.17.33), nenhuma célula saiu de certa para errada, nem no treino nem na prova cega.** Treino: rounds de kills certos 467 → 471 de 607, células de kills 2868 → 2878 de 3035; o resto igual.
- **Prova cega** (só medida, nada ajustado nela): células de kills 1022 → 1025 de 1195; o resto igual. Nos rounds sem gabarito de kills entram 79 kills novas no treino; 47 dos rounds mudados foram conferidos nos recortes, todos certos.
- O objetivo fica igual: o SR 12/16 STATS Kafe r1 só sai da conferência como NOT IN THE VOD, como você confirmou. Nas lives que você já rodou, o resultado só muda rodando o vídeo de novo.
- Antes de publicar, a revisão achou e consertou dois casos raros que não aconteceram nas lives já rodadas: a mesma kill contada duas vezes quando a linha também é achada atrasada noutra tela, e a folga de exatamente 0,15 que podia sair ou não conforme o arredondamento das notas.

### Versão 0.17.33

- **Quem desativou, pelo replay do fim do round, agora também na grade (ensinamento seu):** o replay pós-round mostra quem desativou, com o card "WATCHING <nick>". Até aqui o programa só lia esse card na live de uma tela só.
- Na grade, o mesmo replay passa em todas as telas ao mesmo tempo. O programa lê o card em cada tela, só logo depois do banner dos rounds que ganhamos na defesa em que a desativação é possível.
- O nome só sai com o mesmo jogador lido em 2 telas ou mais (3 leituras ou mais), nenhum outro dos nossos lido, quase nenhum nick de adversário e ele vivo no kill feed. Na dúvida, continua "?". Nunca troca um nome que já existia.
- Só vale na desativação nossa, com o lado DEF firme: o replay de um round de ataque mostra outro jogador, não quem plantou (no Tryout 5/5 Border r8 o Atom plantou e o replay mostra o Hotancold).
- Nos trechos que você mandou, o Weibo 5/6 Lair r11 (Atom) e o Tryout 5/5 Lair r9 (GMZ) ganham o nome; no Tryout 5/5 Border r5 e no M80 5/26 Fortress r3 (Hotancold) o replay confirma o nome que já saía. Nos 3 trechos de controle (ZAKKILLA 7/15, 5F 7/7 Bank r3, 5F 7/1 Border r11), nenhum nome.
- **Só nas lives lidas a partir desta versão:** o card do replay é lido no vídeo, e as lives já analisadas não têm essa leitura. Para o nome sair numa live já rodada, rode o vídeo de novo.
- Custa pouco: o replay só é olhado nos rounds candidatos (3 por live nas de maio), com no máximo 60 buscas do card por vídeo, e nenhum quadro a mais quando a grade não tem 2 telas do tamanho certo.
- **Plant junto com o fim do round (Tryout 5/5 Border r8, Atom):** o Atom terminou de plantar e morreu uns 0,1 s depois, junto com o banner. O aviso de plantar estava na tela dele, mas o programa tirava o Atom porque a morte dele estava no kill feed.
- Agora só conta a morte lida até o último quadro do aviso (quem está morto assistindo não vê o aviso). E uma morte desmentida pelo próprio feed não tira ninguém: o mesmo jogador mata depois dela e morre de novo mais tarde (ninguém morre duas vezes).
- A kill lida depois da morte, sozinha, não desmente a morte: nos lotes, isso quase sempre era kill mal lida ou a armadilha do morto, que o jogo dá para ele. Nesse caso continua "?".
- No objetivo, só mudou o Tryout 5/5 Border r8, de "?" para Atom (certo).
- **Kills na grade: a mesma kill contada duas vezes.** Às vezes a linha do feed, empurrada para cima por uma linha nova, "nasce" de novo na mesma tela, e a kill contava duas vezes (round ganho com 6 kills). Agora a linha que só continua uma linha já contada, com o mesmo nome, na mesma tela e logo depois dela, é cópia e não conta. A cópia só volta quando o round ganho por eliminação precisa dela para fechar as 5.
- **Kills na grade: mensagens raras do jogo.** "X has left the game" e "X is the new Squad Leader" eram lidas como kill (Packer 5/24 Bank r8, Spiritz). O programa agora reconhece essas mensagens e não as conta.
- **Kills na grade: kill lida numa tela só.** Uma kill que só uma tela leu era descartada pelo voto entre as telas. Agora ela vale quando outra tela, de outro jeito de desenhar os nomes, mostra a mesma linha, na mesma posição e no mesmo momento, com o mesmo nome na frente.
- Essa kill tem várias travas. Ela não conta para quem já morreu no round, não decide o 1º duelo e nunca leva o round a passar de 5 kills. Também não conta quando uma tela que costuma ler bem esse jogador viu a linha e não leu a kill.
- **Kills na grade: a última linha do round, achada depois do banner (pares grade + tela única).** As telas têm atrasos diferentes. A última kill ou morte do round às vezes só aparece numa tela 3 a 4 s depois do banner, quando a janela do round já fechou (C9 12/6 Club r8, kill do GMZ). Agora a linha velha (que já tinha subido no feed) achada até 4 s depois do banner conta no round que acabou, mas não vira o 1º duelo.
- **W/L na tela única: placar lido uma vez que troca dois banners (DZ 12/14 Club r3 e r4).** Uma leitura torta do placar ("ROUND 4" lida 1-2 em vez de 2-1) ganhava dos dois banners e trocava W e L. Agora, quando os dois banners vizinhos foram lidos pelo texto (cada um com o número do round), têm resultados opostos e o placar de uma leitura só desmente os dois, essa leitura é ignorada e o round ganha o aviso "conferir".
- **Bans na tela única com a área do HUD reduzida (Shopify 12/16 Kafe, "Deles ATK 2").** Na área reduzida o HUD encolhe mais na altura que na largura, e o ícone perde até meio pixel de altura: o emblema do BB perdia para o THE. Agora, só na área reduzida, cada vaga também é comparada com o ícone 1 px mais alto, e vale a melhor nota (THE → BB). Na grade (área normal) nada muda.
- **Tela única: linha lida como kill num recorte e como morte em outro.** Agora a kill ganha quando a morte foi lida só antes da 1ª leitura da kill (a linha entrando, cortada) ou quando a "morte" é só o nick (DZ 12/14 Club r8, r10 e r12).
- **Tela única: marcador do jogador no mapa.** O nick do jogador desenhado no mapa ("GMZOOT") era lido como morte e virava o 1º duelo (DZ 12/14 Chalet r7). Agora a "morte" que é só o nick, lida em 1 recorte de uma linha que nunca esteve embaixo do feed, não conta.
- **Nos 35 lotes que você já rodou (comparados com a 0.17.32), nenhuma célula saiu de certa para errada, nem no treino nem na prova cega.** Treino: rounds de kills certos 455 → 467 de 607, 1º duelo 1693 → 1696 de 1914, W/L 304 → 305 de 307 mapas; bans e objetivo iguais. **Prova cega** (só medida, nada ajustado nela): rounds de kills 117 → 119 de 239; o resto igual.

### Versão 0.17.32

- **Adversário que o programa não conhece (pedido seu):** a live contra um time cujo nome não está na lista do programa (como era o "5 Fears" antes da 0.17.29) ficava sem conferência nenhuma, porque o nome do título não batia com o da planilha.
- Agora, quando o nome do título não se parece com nenhum time da planilha do dia antes ao dia depois, o programa confere pelo dia e pelo mapa, contra o time que a planilha tem naquele dia. Vale para W/L, placar, bans, kills, 1º duelo e objetivo, na janela, na planilha do vídeo e na geral.
- Só confere sem nenhuma dúvida. Com qualquer uma destas, o vídeo inteiro fica sem conferência, como antes:
  - o mesmo mapa contra mais de um time naquele dia (o seu exemplo: dois Bank contra dois adversários);
  - os mapas do vídeo batendo com times diferentes no dia;
  - um mapa do vídeo que não está na planilha naquele dia (o jogo do dia pode ser outro);
  - um mapa do vídeo que ficou sem nome (pode ser de outro jogo do dia);
  - o time da planilha é de outro elenco (o "TL Academy" não é conferido com a Team Liquid);
  - outro jogo, do dia antes ou do dia depois, com tantos mapas do vídeo quanto o do dia (a live pode ser de outro dia, como a que passa da meia-noite).
- As partidas que você já listou na planilha e ainda estão em branco (até sem o mapa) também contam como jogo do dia.
- O time do título que está na planilha naquele dia, mesmo escrito de outro jeito ("BDS" e "Team BDS"), é procurado como sempre, contra ele. Nunca é trocado pelo outro time do dia.
- Um time que o programa conhece (como a Team Liquid) e que não está na planilha naquele dia continua sem conferência: é outro jogo.
- O gabarito.txt de cada mapa diz o que aconteceu: "conferido pelo dia e pelo mapa, contra ..." ou o motivo de ter ficado sem conferência.
- **Medido nas lives que você já rodou, trocando o adversário do título por um nome inventado:** treino, 140 de 218 lives conferidas assim (390 mapas), todas com o mesmo gabarito que o nome certo acha; as outras 78 ficaram sem conferência por alguma dúvida. Prova cega: 48 de 81 (135 mapas), nenhuma errada.
- Com a data da live mudada um dia para trás ou para frente, nenhum mapa foi conferido com o jogo errado.
- Para a janela e a planilha do vídeo mostrarem a conferência de uma live já analisada, rode o vídeo de novo. A planilha geral já confere na próxima vez que for refeita.
- **Nos lotes que você já rodou (452 vídeos), nada mudou:** todas essas lives já acham o adversário pelo nome. W/L, placar, bans, kills, 1º duelo e objetivo saíram iguais.

### Versão 0.17.31

- **Desativação pelo aviso amarelo (aprendido com as suas respostas de maio):** o aviso de desativar ("(F)", com azul em 2 cantos; o de plantar tem 3 ou 4) só aparece na tela de quem está no desativador. Quem já morreu e está assistindo não vê.
- Agora, quando nem o único vivo nem o aparelho dão o nome, o aviso numa tela só dá. Ganharam nome as 3 que você conferiu no replay: Tryout 5/5 Border r5 (Hotancold), M80 5/26 Fortress r3 (Hotancold) e Scarz 5/27 Lair r7 (Kason).
- Medido em todos os lotes: nas 13 desativações de treino em que o aviso apareceu, ele estava sempre na tela de quem desativou, e em nenhuma outra. Com o aviso em duas telas, ou com a tela de algum vivo desconhecida, continua "?".
- **Partida recriada com os rounds na mesma ordem (Weibo 5/6 Border, M80 5/26 Border):** depois de recriar a partida, o placar mostra os rounds de antes com o losango, como se tivessem sido plantados. O programa lia esse losango e marcava desativação que não houve (as bolas laranjas em que você disse "não teve nada").
- Agora, quando placares lidos antes da recriação mostram a mira nesses rounds, os de depois só valem do round seguinte em diante. O WC 5/25 Border (prova cega) também saiu certo, sem nenhum ajuste nele.
- **Tucano 5/28:** o título "ELI - EU 05/28" agora é o Tucano, e os mapas acham a planilha.
- **Nos lotes que você já rodou (452 vídeos), nenhuma célula saiu de certa para errada.** 8 bolas laranjas viraram acerto (4 de treino; 4 da prova cega, WC 5/25 Border r1, r3, r4 e r5) e 3 desativações ganharam o nome. W/L, placar, bans, kills e 1º duelo ficaram iguais.
- As duas regras valem para as lives já lidas: rodar de novo não é preciso, a conta é refeita com as leituras gravadas.

### Versão 0.17.30

- **O programa agora grava a cor das linhas do kill feed (ideia sua):** em cada tela, o nosso time inteiro aparece numa cor e o adversário em outra (a caixinha atrás de cada nome). Até aqui o programa só guardava os recortes em cinza, e a cor se perdia.
- Agora, além do recorte em cinza, cada linha do feed ganha um recorte em cores, com 1/4 do tamanho, no arquivo dos recortes (o campo "cores"). Vale na grade e na tela cheia, também nas linhas do começo da live, antes da régua da tela sair.
- Isso serve para montar a regra das cores com os próximos lotes: se numa tela o nosso time é azul, um nome em laranja não pode ser o Kason. A regra ainda não decide nada nesta versão.
- **Nenhum resultado muda:** W/L, placar, bans, kills, 1º duelo e objetivo saem iguais. Nos lotes que você já rodou, nenhuma célula mudou. O arquivo dos recortes (kills_linhas.npz) fica cerca de 1/4 maior.
- As lives já lidas não ganham a cor: só os vídeos lidos a partir desta versão.

### Versão 0.17.29

- **Adversário com "vs" no meio do título (G2 5/6):** o título "Tryout Kason/Hotancold and Vivas vs G2 05/06" virava o adversário inteiro, "Tryout Kason/Hotancold and Vivas vs G2". Com esse nome, o programa não achava a G2 na planilha de gabaritos, e W/L, placar, bans, kills e OP ficavam sem conferência.
- Agora, com "vs" no meio, o adversário é o que vem depois dele, sem o nosso time ("G2 vs 100T" também dá G2). Duas equipes na mesma live ficam juntas ("100T vs G2 vs Falcons" dá "G2 vs Falcons"), e o gabarito de cada mapa ainda bate.
- O G2 5/6 já acha os 3 mapas (Bank, Border e Clubhouse) na planilha. Para a janela e as planilhas mostrarem a conferência, rode o vídeo de novo.
- **Outros títulos de maio:** "Tryout Kason/Hotancold and Vivas 05/05", sem "vs", não diz o adversário (a live tem G2 e Falcons). Agora vale só dia e mapa, e os 6 mapas acham a planilha.
- "5 Fears" ("...vs 5 Fears 05/07") agora é a Five Fears. O Weibo 5/6 ("...vs WEIBO 05/06") também acha os 3 mapas.
- Nenhum outro título mudou: nos 196 títulos das lives que você já rodou, o adversário saiu igual.
- A planilha geral também acerta o adversário dos vídeos já analisados com "vs" no meio do título.
- **Obj com "—" quando o mapa não está na planilha (pedido seu):** antes o Obj nunca mostrava "—", e o mapa sem gabarito contava como "ninguém plantou". Por isso o G2 5/6 mostrava ✔ e bola laranja no Obj e "—" no resto.
- Agora o Obj mostra "—" quando o mapa não está em parte nenhuma da planilha (nem W/L, nem bans e placar, nem kills). Na planilha do vídeo e na geral, a coluna "Gabarito objetivo" fica em branco.
- O mapa que está na planilha continua como antes: round em branco no gabarito, ou mapa sem os kills da partida (o 5F 3/12), conta como "ninguém".
- **Nos lotes que você já rodou (434 vídeos), nenhuma célula saiu de certa para errada.** W/L, placar, bans, kills e 1º duelo ficaram iguais. Só mudaram 424 rounds de Obj, em mapas que não estão na planilha (recortes de vídeo e um mapa sem nome): passaram a mostrar "—". **Prova cega:** nada mudou.

### Versão 0.17.28

- **Tela puxada 6 px à toa (grade, DZ Acad 6/11):** desde a 0.17.24 o programa segue a imagem de cada tela pela barra de cima do HUD (a "âncora"), para quando a tela muda de lugar e a caixa não acompanha (SSG 8/30, SR 8/31).
- Mas essa barra muda um pouco de uma fase do round para outra. Numa tela do DZ Acad 6/11 a âncora achava a barra 6 px acima, e o recorte do kill feed ia para lá e voltava, 30 vezes na live. Nesses trechos quase nenhum nome era lido: no Labs r7 o 1º duelo saiu errado (o OPK do Spiritz virou OPD do Atom).
- Agora a tela só muda de lugar pela âncora se o próprio kill feed confirmar: as linhas do feed têm que ficar mais encaixadas na régua no lugar novo do que no atual. Sem linha no feed naquele momento, a mudança espera a primeira kill.
- Conferido com os trechos de vídeo que você mandou. No DZ Acad 6/11 (round 11), com a âncora batendo 6 px acima, a tela fica no lugar e lê as mesmas linhas da leitura certa.
- No SSG 8/30 e no SR 8/31 as telas continuam indo para onde a imagem está, na primeira kill depois da mudança (antes dela, o feed só tinha avisos como "Friendly Fire is now active").
- Vale para os vídeos lidos nesta versão: as lives já lidas não mudam, porque a conta é refeita com a leitura gravada. O DZ Acad 6/11 precisa ser rodado de novo para o Labs r7 mudar. **Nos lotes que você já rodou (434 vídeos), nenhuma célula mudou.**
- Live de uma tela só: nada muda.

### Versão 0.17.27

- **"X has found the bombs" lido como kill (grade):** quando alguém acha as bombas, o jogo escreve essa mensagem no kill feed com o nick do jogador, e o programa às vezes a lia como kill ou morte de um dos nossos. Saía kill a mais, morte falsa e até 1º duelo errado (Packer 6/1 Labs r1, WC 7/29 Bank r6).
- Agora o programa aprende o desenho dessa mensagem (e do aviso "Friendly Fire") em cada live e depois em cada tela, porque o tamanho e o borrão mudam quando muda quem grava ou o OBS. Essas linhas não viram kill nem morte.
- Vale também para as lives lidas desde a 0.17.18 (as que têm os recortes do kill feed): a conta é refeita com as leituras gravadas, sem rodar de novo.
- **Dono da tela:** quando o mesmo jogador fica na frente em duas telas com o mesmo número de mortes, fica a tela em que ele ganha com mais folga (antes decidia a ordem das telas). No Shopify 6/4 Bank r12, o plant continua do Hotancold.
- **Nos lotes que você já rodou (434 vídeos), nenhuma célula saiu de certa para errada.** 19 primeiros duelos passaram de errado para certo; objetivo, kills, W/L, placar e bans ficaram iguais. **Prova cega:** nada mudou.
- Em rounds sem gabarito de kills sumiram kills e mortes falsas (conferidas uma a uma: eram a mensagem). No Outlast 6/4 Kafe r1, o Spiritz fez 2 kills e agora sai 1: antes saía 2 por sorte (a mensagem contava como a 2ª), e a 2ª de verdade foi lida em poucas telas.
- No Shopify 6/4 Border r11 o plant passou de "Hotancold" para "?": nessa live as mortes do Hotancold são lidas como "GMZ", e uma morte falsa do GMZ (a mensagem) escondia isso. Sem ela, a tela dele tem mortes do "GMZ" contra o card do Hotancold, e o programa não arrisca o nome.
- Live de uma tela só: nada muda.

### Versão 0.17.26

- **Adversário errado no título (SSG 8/17):** o título do vídeo diz "5f", mas o jogo foi contra o SSG, como você disse. O programa procurava na planilha de gabaritos um jogo contra o Five Fears em 8/17, não achava, e o vídeo ficava sem conferência de W/L, placar, kills, 1º duelo e objetivo.
- Agora há uma lista de lives com o adversário errado no título, como a do Arial 7/10 com a data errada: vale o adversário da lista na conferência, na coluna Adversário das planilhas e na planilha geral (também nas análises feitas antes desta versão). Vale só para os vídeos da lista.
- **Weibo 10/31 (Japão):** o título é "adakjdnajkndjanjdnajnd", e o apelido ADAK não era reconhecido no meio da palavra. Entrou na mesma lista.
- Nos lotes que você já rodou, os 6 mapas dessas 2 lives (72 rounds) passaram a ser conferidos: **W/L e placar certos nos 6**. Kills e 1º duelo continuam sem conferência nelas, porque foram lidas por uma versão antiga sem kills; rodando de novo, entram.
- **Nenhuma célula mudou** em nenhuma outra live (422 vídeos). **Prova cega:** nada mudou.

### Versão 0.17.25

- **Plant de quem tinha a tela piscando (SSG 7/31 Bank r7, o Hotancold, como você disse):** a tela dele piscava e não foi lida de 32 s antes do plant até o fim do round. Na hora do plant só ele e o GMZ estavam vivos, e a tela do GMZ mostrava o desativador no ícone de outro jogador. Antes saía "?" porque a tela de quem sobra precisava estar lida.
- Agora, quando todos os outros vivos são tirados pela própria tela (o quadradinho do desativador num ícone de outro, sumindo no plant), quem sobra leva o plant mesmo sem a tela dele lida. Com 2 ou mais vivos sem tela, continua "?".
- **Desativação com o aparelho fraco (faze 11/4 Fortress r11, o Hotancold, como você disse):** nos 9 s finais só a tela dele mostrava o aparelho de desativar, abaixo da nota de certeza, e as telas dos mortos não mostravam nada (não estavam assistindo ele). Antes, sem os mortos vendo junto, saía "?".
- Agora vale também o aviso amarelo "(F)" na tela dele nos mesmos segundos, em 6 quadros ou mais, e em nenhuma tela de outro vivo. Essas duas regras valem para as lives já lidas: rodar de novo não é preciso, a conta é refeita com as leituras gravadas.
- **WC 7/30 Labs r10 (o Atom) continua "?":** a tela do Atom ficou com a barra de cima menor, onde o programa quase nunca acha o desativador, e não mostrou o aviso "(F) DEFUSE" em nenhum dos 4 plants nossos daquela live. Fica para o estudo da barra menor.
- **Nenhuma célula mudou de certa para errada** em todos os lotes que você já rodou (422 vídeos). Só 2 rounds mudaram, os dois acima, de "?" para Hotancold; W/L, placar, bans, kills, primeiro duelo e os outros objetivos ficaram iguais. **Prova cega:** nada mudou.
- Live de uma tela só: nada muda.

### Versão 0.17.24

- **Tela da grade que muda de lugar (SSG 8/30 e SR 8/31):** quando a grade se rearruma, a caixa que o programa acha para uma tela às vezes fica 2 px fora da imagem (ou só vai atrás dela minutos depois). O recorte do kill feed seguia a caixa, saía da medida do feed e quase nenhum nome era lido.
- Agora cada tela guarda um pedaço da barra de cima do jogo (o placar), tirado no quadro em que o feed foi medido. Quando a caixa muda, e de tempos em tempos, o programa procura esse pedaço na imagem e põe o recorte onde a imagem está: o recorte segue a imagem, não a caixa.
- Nos trechos que você mandou, o 1º duelo do SR 8/31 Bank r1 passou de "Atom OPD" para "Hotancold OPK" (o do gabarito), e o do SSG 8/30 Chalet r4 de "Atom OPD" para "Spiritz OPD" e do Chalet r5 de nada para "Kason OPK" (as suas respostas). Esse conserto é na leitura do vídeo: só aparece rodando a live de novo.
- **Grade de passagem (3 telas grandes ou tela cheia, SR 8/31 Bank r4):** essa grade fica poucos segundos, e o feed das telas dela nunca era medido. Agora a tela nova procura, nas telas que já tinham o feed medido, a que mostra a mesma transmissão (pela barra de cima, em outro tamanho) e usa a medida dela, ajustada ao tamanho novo.
- A troca de grade também é vista uns 4 s mais cedo: 2 leituras seguidas com a mesma grade nova bastam. No trecho do SR 8/31 Bank r4, a morte do GMZ (772 s) passou a ser lida na tela do Atom da grade de 3. Essa parte também é na leitura do vídeo: só aparece rodando a live de novo.
- **Round perdido com o time eliminado:** os 5 morreram (pelo motivo no banner ou pela mira no placar), então uma morte de um dos nossos lida numa tela só, com nota abaixo da exigida para uma tela só, agora dá a hora da morte dele. Antes ela ficava de fora e a morte só vinha do ícone do placar, sem hora.
- Com a hora, essa morte pode ser o primeiro duelo. SR 8/31 Bank r4: passou de "Hotancold OPD" para "Gomez OPD", como você disse. Essa parte vale também para as lives já lidas.
- **Nenhuma célula saiu de certa para errada** em todos os lotes que você já rodou. Saíram de errado para certo 4 primeiros duelos: SR 8/31 Bank r4, SSG 8/30 Chalet r11, SSG 6/16 parte 2 Bank r2 e WC 6/14 Labs r11.
- O SSG 8/30 Chalet r7 passou de nada para "Gomez OPD", e continua errado: o gabarito é "Kason OPK", a kill do Kason antes não foi lida. Em 12 rounds de treino sem gabarito só mudou a hora de uma morte (a conta de kills e mortes é a mesma), e no M80 6/23 Bank r9 o 1º duelo foi de "Spiritz OPD" para "Kason OPD", a morte mais cedo.
- **Prova cega:** nenhuma célula com gabarito mudou. Mudaram 9 rounds sem gabarito (CAG 6/14, M80 6/15, SR 6/22 e SR 6/30): em 7 só a hora de uma morte, e no SR 6/30 o 1º duelo do Fortress r10 (de nada para "Hotancold OPD") e do Border r7 (de "Spiritz OPD" para "Kason OPD").
- Live de uma tela só: nada muda.

### Versão 0.17.23

- **Janela:** saíram os textos entre parênteses do nome do conjunto ("obrigatório; …"), da caixinha de kills ("baixa o vídeo em 1080…") e de Abrir planilha geral ("todos os vídeos do conjunto…"), e saiu o botão Copiar planilha geral. O botão Tirar de cada gabarito fica alinhado no alto da linha.
- **Resumo ao lado de Abrir planilha geral:** quantos vídeos estão na fila, quantos já foram analisados (e quantos mapas eles têm), quantos estão na espera e quantos deram erro. Os mapas dos vídeos na espera só são conhecidos depois de analisados.
- Ao lado, para cada coluna conferida (W/L, Placar, Bans, Kills, OP e Obj), quantos mapas saíram ✔ certos e ✘ errados; no Obj, também quantos têm ● bola laranja. Passando o mouse no título da coluna aparece a conta, com os mapas sem gabarito.
- **Tela que pisca (5F 7/7 Bank r3, WC 7/1 Fortress r8):** a transmissão do Hotancold no Discord alternava 4 quadros de imagem e 2 pretos, e a leitura de 1 a cada 30 quadros caía sempre no preto. A tela sumia da grade por até 1,5 min, com as kills, as mortes e o plant dele.
- Agora, quando uma tela da grade fica preta, o programa olha também o quadro 0,04 s depois; se ali tem imagem, lê esse. No trecho do 5F 7/7 Bank r3 que você mandou, a tela do Hotancold não some mais e o plant sai com o nome dele. Esse conserto é na leitura do vídeo: só aparece rodando a live de novo.
- A segunda olhada só gasta tempo enquanto a tela pisca (num Lair de 20 min com 5 telas, 6% a mais de CPU e o mesmo tempo no relógio). Tela preta de verdade (câmera desligada) é olhada de novo cada vez mais espaçado, de 30 s até 4 min. Live de uma tela só: nada muda.
- **Nenhum round mudou** em todos os lotes que você já rodou (inclusive as partes 1 e 2 do resto), porque a correção só aparece lendo o vídeo de novo. **Prova cega:** nada mudou.

### Versão 0.17.22

- **Grade que aparece no meio da troca de arranjo (ZAKKILLA 7/15):** a grade de 5 telas apareceu aos 29,5 s e, nesse primeiro quadro, as caixas das telas saíram 24 px abaixo do lugar. 5 s depois o programa achou as caixas certas, mas 3 das 5 vieram 4 a 8 px maiores, e só as 2 do mesmo tamanho iam para o lugar novo.
- As outras 3 ficavam com o recorte errado e o kill feed delas era medido fora do lugar: uma das telas de baixo não teve nenhuma linha lida na live inteira, e a do meio de cima leu nome em só 9% das linhas. O primeiro duelo dessa live saiu certo em só 4 dos 17 rounds; a conta nova sai quando ela for rodada de novo.
- Agora, enquanto o kill feed de uma tela ainda não foi medido, ela pode mudar uma vez para uma caixa até 10 px maior, nos primeiros 40 quadros desde que apareceu (ou desde a última mudança), se andou inteira para um lado (as duas bordas juntas) e o outro lado ficou parado. No trecho que você mandou, as 5 telas vão para o lugar certo aos 35–40 s e o feed das de baixo fica medido na altura normal.
- Os quadros vistos na caixa errada antes dessa mudança saem da medida. Esse conserto é na leitura do vídeo: só aparece rodando a live de novo. Depois de o feed ser medido, a regra é a de antes. As lives já lidas não mudam.

### Versão 0.17.21

- **Bans depois de um remake que refaz um round já jogado:** no DZ Acad 7/13, Chalet, o round 9 foi jogado, a partida foi recriada só com a 2ª metade e o jogo novo refez o round 9 (o "ROUND 3" dele). A fase de ban do começo do jogo novo agora termina no 1º banner do jogo novo, mesmo o de um round refeito.
- Antes, ela ia até o round 10 e pegava a revelação do round 10 (DEIMOS | CLASH), achava que o jogo novo tinha refeito os bans e jogava fora a revelação do round 7 de antes do remake: "Nosso ATK 1" saía GLA (pelos ícones). Agora sai MONTAGNE, como no gabarito.
- Só aparecia quando o banner do round 9 de antes do remake é lido (a leitura nova da parte 3 do kf_jun_nov leu; a antiga não). **Nenhuma célula saiu de certa para errada** em todos os lotes que você já rodou e nas partes 1, 2 e 3 do kf_jun_nov. **Prova cega:** nada mudou.

### Versão 0.17.20

- **Grade de 4 telas com as letras da live (o nome do jogador escrito grande na borda da tela):** as letras penduradas embaixo (ou em cima) de uma tela deixavam a caixa dela fora de 16:9, e o kill feed dessa tela nunca era lido. Agora o programa tira as fileiras de letra e lê a tela.
- Isso acontecia em pelo menos 9 lives de junho com 4 telas (5F 6/3, Packer 6/1, M80 6/21, CAG 6/28, SSG 6/3, DZ 6/8, 5F 6/8, WC 6/14, CAG 6/14) e no mapa 3 do 5F 10/28.
- Esse conserto é na leitura do vídeo: só aparece rodando a live de novo. A caixa que já era 16:9 não muda, então as lives de 5 telas e de uma tela só são lidas igual.
- **Primeiro duelo (grade):** uma linha que aparece só 1 segundo na tela (um "relâmpago"; a linha de verdade fica uns 5 s) não vira o primeiro duelo quando o round tem outra kill ou morte. Ela continua contando como kill ou morte. WC 7/1 Bank round 11: antes "Spiritz OPK" (uma linha de 1 s, 40 s antes), agora "Hotancold OPK", como no gabarito.
- **Nenhuma célula saiu de certa para errada** em todos os lotes que você já rodou (inclusive as partes 1 e 2 do kf_jun_nov). Só mudou o WC 7/1 Bank r11. **Prova cega:** nada mudou.
- Live de uma tela só: nada muda.

### Versão 0.17.19

- **Kill feed na grade de 5 telas: nomes calibrados na própria live.** Em live borrada, o nick de um jogador pode pontuar mais baixo numa tela do que nas outras (no Outlast 6/4, o Kason era lido "Atom" nas telas borradas). Agora o programa aprende, em cada live e em cada tela, quanto cada nome fica abaixo dos outros e compensa (no máximo 0,10).
- A compensação só vale nas linhas do feed em que as telas leram nomes diferentes. Ela troca ou acrescenta um nome, mas nunca apaga uma leitura que havia e nunca cria um fogo amigo (TK) que as telas não leram. Onde as telas concordam, nada muda.
- **Primeiro duelo:** 6 rounds de treino passaram de errado para certo (Outlast 6/4 Kafe r8, Chalet r9 e r10, Consulate r12; Packer 6/5 Border r10; SSG 6/16 parte 2 Bank r1).
- **Nenhuma célula saiu de certa para errada** (W/L, placar, bans, kills, mortes, primeiro duelo e objetivo) em todos os lotes que você já rodou, inclusive na parte 1 do conjunto kf_jun_nov.
- **Prova cega:** nenhuma célula com gabarito mudou (primeiro duelo 228 de 258, igual à 0.17.18). Mudaram 6 rounds sem gabarito: 1 com a conta do round agora fechando (OL 6/23 Kafe r2, que tinha 6 kills do time), 3 com a mesma conta e 2 só na hora de uma linha.
- Live de uma tela só: nada muda.

### Versão 0.17.18

- **Recortes do kill feed guardados em toda live de grade:** o `kills_linhas.npz` (as linhas do feed recortadas) agora sai em toda live de 5 telas, e não só quando um jogador fica quase sem kill nem morte. É com ele que eu monto e confiro, sem o vídeo, a leitura nova dos nomes nas lives borradas (como Shopify 6/4 e Outlast 6/4). Cada live de grade fica uns 10 a 15 MB maior.
- Nenhuma decisão muda: a análise é igual à da 0.17.17.

### Versão 0.17.17

- **Leitura do kill feed mais leve, com o mesmo resultado:** duas contas do programa trocadas por outras exatas e mais rápidas (o menor/maior canal de cor de cada pixel e a comparação dos nicks na live de uma tela só). Nenhuma decisão muda: conferido round a round em todas as lives com gabarito.
- **Registro com o tempo de cada etapa:** o `registro.txt` ganha a linha "etapas (leitura do vídeo)": quanto cada etapa levou, se o vídeo foi lido pela placa de vídeo (GPU) ou pelo processador, a espera por quadro e a CPU. Continue mandando o `registro.txt` com as subpastas: é com ele que dá para ver onde o tempo vai no seu PC.
- **Versões novas saem mais rápido:** os testes do GitHub rodam em mais máquinas ao mesmo tempo (a publicação deve levar perto de metade do tempo de antes), e 2 testes que não rodavam lá passaram a rodar.
- O resto da análise é igual ao da 0.17.16.

### Versão 0.17.16

- **Nome do conjunto obrigatório:** sem ele a fila não começa (o campo fica em cima da fila de vídeos).
- **Conjunto em subpastas de 4 em 4 vídeos** (`junho_parte_1`, `junho_parte_2`...): cada vídeo entra na subpasta da vez quando a análise dele termina, na ordem em que os vídeos ficam prontos (não na ordem da fila). Vídeo que dá erro antes de gravar os arquivos não ocupa lugar: a vaga fica para o próximo que terminar.
- **Parte pronta:** quando os 4 vídeos de uma subpasta terminam, o log avisa "Parte 1 do conjunto pronta (4 vídeos): ... Pode mandar essa pasta." e a subpasta ganha uma cópia do `registro.txt` (com o log e os erros dos vídeos dela). É só zipar e mandar a subpasta.
- No fim da fila, a última subpasta fica pronta mesmo com menos de 4 vídeos. Rodando a fila de novo no mesmo conjunto, os vídeos novos vão para uma subpasta nova; um vídeo analisado de novo volta para a subpasta dele, que no fim da fila é avisada "pronta de novo".
- A planilha geral do conjunto continua na pasta do conjunto, com os vídeos de todas as subpastas, na mesma ordem de antes.
- **Plant junto com a última kill (grade):** quando o round acaba no mesmo instante do plant, o nome sai do aviso "(F) DEFUSE" que ficou na tela de quem plantou até o fim do round (WC 6/14 Consulate round 9: Spiritz, antes "?"). O resto da análise é igual ao da 0.17.15.

### Versão 0.17.15

- **Quem desativou sai pelo replay (live de uma tela só):** na defesa ganha pela desativação, o programa lê o card "WATCHING Atom.100T" do replay que passa logo depois do banner e põe o nome na coluna Objetivo (antes ficava "?").
- **Quem plantou ou desativou na grade de 5 telas:** regras novas (o quadradinho mais perto quando duas telas apontam para o dono, eliminação entre os vivos, o aparelho de desativar fraco, o kill feed com 1 só vivo e o aviso "(F) DEFUSE" na tela de quem planta). Nas lives de treino, 12 rounds que saíam "?" agora saem com o nome certo.
- **Dono de cada tela pelo card da escolha de operador** (o card mais à direita do nosso time é o do dono da tela). Quando a grade se rearruma (alguém cai e 5 telas viram 4, e voltam), o dono é conferido de novo; na dúvida a tela fica sem dono, nunca com outro nome.
- **Kill feed (live de uma tela só):** 2 kills seguidas do mesmo jogador em que a 1ª linha desce no feed agora contam as duas (C9 5/12 Clubhouse round 11 e CAG 4/12 STATS 2 Clubhouse round 5, Spiritz).
- **Fogo amigo (TK):** TK nosso na 1ª linha do round dá OPD para quem morreu. Na live de uma tela só, TK deles na 1ª linha vira aviso para conferir, e "ganho por eliminação com 4 kills" com o TAB mostrando 1 morte deles sem kill nossa diz "(fogo amigo, suicídio ou kill não lida?)".
- **Nenhum round piorou** contra a 0.17.14 em todas as lives com gabarito: só mudaram rounds de errado ou "?" para o certo.
- **Prova cega (32 lives):** a nota não mudou; 1 round saiu do "?" para o nome certo (SESH 6/16 Fortress round 8, o plant do Hotancold).
- **Outras lives (88):** kills 189 → 191 de 212 rounds de dezembro e 12 objetivos com o nome certo no lugar do "?".
- O replay, o aviso "(F) DEFUSE" e o dono pelo card só valem nas lives analisadas nesta versão.

#### Detalhes da 0.17.15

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

### Versões anteriores

As notas das versões até a 0.17.10 estão na página de cada versão (Releases do GitHub).
