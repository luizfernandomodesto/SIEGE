"""Kill feed: quem do nosso time matou e quem morreu em cada round.

Lido depois da montagem dos rounds (não muda nenhum resultado de round nem de
ban), numa passada própria a 2 quadros por segundo só dentro dos mapas: o kill
feed precisa desses 2 quadros (a 1 quadro por segundo já erra kills), e a
varredura principal costuma ler só os quadros-chave.

Como funciona, em cada tela da grade (o kill feed de todo mundo mostra as kills
da partida inteira; as 5 telas veem as mesmas linhas):

1. Geometria do feed medida na própria live: borda direita e linha de baixo
   (``lines`` + ``measure``). O tamanho do HUD é do jogador (cada um tem a sua
   configuração), então a geometria escolhe o perfil mais parecido entre os
   gravados em ``assets/killfeed_nomes.npz`` (a escala e os moldes dos nomes).
2. Rastreio de cada linha do feed enquanto ela sobe (``_TileFeed._track``):
   o texto (top-hat) da linha é procurado nas posições de cima no quadro seguinte.
3. Notas dos 5 nomes do nosso time em cada observação da linha: como vítima
   (encostado no ícone, à direita) e como quem matou (à esquerda), com a
   checagem de que é uma palavra inteira (``obs_scores``). Mais a nota do
   'YOU' (o próprio nome escondido na tela do dono).
4. Decisão (``decide``, só com as notas gravadas, sem o vídeo): rótulo de cada
   linha, kills e mortes juntadas entre as telas (a mesma linha vista em 2+
   telas é uma kill só; duas linhas iguais na mesma tela são duas; a mesma linha
   lida com nomes diferentes em telas diferentes fica com o rótulo da maioria), e
   cada uma no round em que aconteceu.

As notas vão para ``leituras.json.gz`` (``"kills"``), para refazer a conta sem o vídeo.
"""

from __future__ import annotations

import copy
import time
from bisect import bisect_left, bisect_right
from dataclasses import replace, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .banner import LOSS, WIN, channel_min, lost_by_elimination, normalize, reason_side
from .cause import DEF, KILLS, NOTHING_OURS, OBJECTIVE, OUR_DEFUSE, OUR_PLANT, TIME, for_decision, our_objective, wiped_out
from .icones import IconWatcher
from .objective import ObjectiveTracker
from .relogio import ACTION_S, END, PREP_MAX_S, TILE, TOP, ClockWatcher, LAG_MAX_S as CLOCK_LAG_S
from .rounds import ended_rounds

ASSETS = Path(__file__).resolve().parent / "assets"
NAMES_FILE = ASSETS / "killfeed_nomes.npz"

# Nosso time, na ordem da planilha de gabarito.
NAMES = ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason")
FPS = 2.0

# Tela de referência (grade de 5 em 1080p): telas de outro tamanho são
# redimensionadas para essa largura antes de tudo.
REF_W = 626
# Telas menores que isso (grade de 5 em 720p: 417 px) não são lidas: o texto do
# feed fica pequeno e borrado demais (na Lair reduzida para 720p: 41/60 kills
# certos em vez de 60/60). Os kills precisam da live em 1080p.
# Em 1080p, a mesma grade fica menor quando quem grava está com a lista de canais do Discord aberta: telas de
# 504x282, ou de 472x262 com a barra do Windows. Até a 0.17.48 o mínimo era 560, e nesses minutos nada era lido
# (CAG 11/4 Villa rounds 9 e 10, FearX 11/3 Chalet round 4 e Clubhouse round 2: rounds ganhos com 0 kills). Medido
# no vídeo do Lair (LIQUID 11/3, rounds 1 a 5) com as telas reduzidas para esses dois tamanhos dentro de uma foto
# desse Discord: 25/25 kills, 25/25 mortes e 5/5 primeiros duelos nos dois, como na grade normal.
MIN_TILE_W = 450
SAME_SIZE = 8                 # até essa diferença de largura, a tela é lida como está
# Live de uma tela só (a tela de um jogador em 1080p, sem a grade): o feed sai 3x maior que
# numa tela da grade, e os moldes dos nomes são do tamanho da grade. Reduzida para esse
# tamanho, a leitura errava tudo (M80 10/12: nenhum kill nos 18 rounds com gabarito). Até ela
# ter leitura própria, os kills não são lidos nela, e cada linha vai recortada em resolução
# cheia para o kills_linhas.npz (``line_crops``), para montar essa leitura sem o vídeo.
FULL_SCREEN_W = 0.9           # tela com essa fração da largura do quadro: tela cheia
FULL_SCREEN_SHARE = 0.5       # tela cheia em pelo menos isso dos quadros lidos: live de uma tela só
NATIVE_MAX_F = 0.6            # tela reduzida a menos que isso: a linha também é recortada em resolução cheia
CROP_PAD = 3                  # px (na escala da grade) a mais em volta da linha recortada
# Largura do recorte (na escala da grade, a partir da borda direita do feed): mais que a da leitura,
# para pegar os ícones de operador das duas pontas da linha (quem matou à esquerda, quem morreu à
# direita) mesmo com dois nomes compridos.
CROP_LEFT, CROP_RIGHT = 260, 20
CROP_OBS = (1, 3)             # observações da linha recortadas em resolução cheia (a 1ª ainda pode estar entrando)
# Na tela cheia (live de uma tela só), mais três recortes, tirados mais tarde (2,5 s, 3,5 s e 4,5 s
# depois de a linha nascer; ela fica uns 5 s no feed): no fim do round o jogador abre o TAB, e o
# painel dele cobre o nick de quem matou por 1 a 3 s, justamente nos dois primeiros recortes da
# linha do último kill (CAG 12/4 Villa round 12: "Atom.100T -> REC.SCARZ" nasce junto com o banner,
# fica atrás do painel de 0,5 s a 3 s depois e só aparece inteira de novo aos 3,5 s). Cada um só é
# lido se os anteriores não deram kill nem morte (``feedocr.read``). O número é em qual vez que a
# linha foi vista (0 = a 1ª): os tardios passam das KEEP_OBS observações guardadas.
CROP_OBS_LATE = (5, 7, 9)
# (0.17.48) Uma linha fica ~5 s no feed (11 vezes vista). O rastreio emenda a kill seguinte quando ela entra no lugar da
# que acabou de sair com um desenho parecido (o mesmo matador e a mesma arma, ou nomes do mesmo tamanho), e a linha dura
# 7 a 11 s: a 2ª kill não conta (WC 5/22 Clubhouse round 7: a 5ª kill, a 4ª do Spiritz, em 3 telas). De quem é a 2ª só o
# desenho dela diz (CAG 11/4 Villa round 2: a do Atom emendou na do Kason em 4 telas), e os recortes eram só do começo:
# mais dois, da segunda metade, vão para o kills_linhas.npz ("emendas"). Na tela única o OCR os lê (0.17.49,
# ``feedocr.split_joined``); na grade nenhuma decisão usa ainda.
CROP_OBS_AGAIN = (13, 15)
# Barra de cima (ícones dos operadores dos dois times, quem já morreu, o placar): o dono da tela é
# o ícone mais à direita do time dele. Vai junto com cada linha (na última observação de CROP_OBS,
# com a morte já marcada nela), em cores e na metade da resolução (fração da tela: x0, x1, y0, y1),
# com folga: na tela cheia do M80 10/12 ela vai de uns 24% a 74% da largura e desce até uns 13% da
# altura na preparação (no round, fica mais alta).
BAR = (0.22, 0.78, 0.0, 0.16)
# Cor da linha (ideia do analista, 18/12): o texto dos nicks é branco, e cada nome tem atrás uma
# caixinha na cor do time; numa tela, o nosso time todo tem uma cor e o adversário outra (as cores
# mudam de partida para partida e de tela para tela: no SSG 8/30, numa tela o adversário é vermelho
# e o nosso azul, noutra amarelo e roxo). O recorte em cinza (o menor dos 3 canais) perde essa cor:
# cada recorte vai também em cores, com COLOR_SCALE do tamanho (a caixinha é larga: com 1/4, a cor
# de cada nome ainda aparece, e o arquivo cresce ~27%; com 1/2, quase dobrava), para o
# kills_linhas.npz ("cores", a partir da 0.17.30), para montar a regra das cores sem o vídeo. Nada
# da leitura usa a cor ainda. Os quadros guardados até a régua da tela sair levam a região do feed
# já reduzida, em JPEG com qualidade COLOR_JPEG e sem reduzir a cor (4:4:4).
COLOR_SCALE = 0.25
COLOR_JPEG = 95
# Jogador do nosso time quase sem kill nem morte lida num mapa: nas lives conferidas, o menor é 8
# kills+mortes num mapa (no gabarito de kills, 7). Quase nada = o nick dele no feed não bate com o
# molde, que tem a tag (em maio: Hotancold.M80 e Kason.SSG, e os moldes são do .100T): a janela
# avisa (``silent_players``). As linhas do feed da grade vão sempre recortadas para o
# kills_linhas.npz (desde a 0.17.18), para aprender o nick novo ou a live borrada sem o vídeo.
SILENT_MIN_ROUNDS = 8         # rounds com os kills lidos no mapa
SILENT_MAX = 2                # kills + mortes lidas até isso: quase nada
ASPECT, ASPECT_TOL = 16 / 9, 0.04   # tela da grade: 16:9 (caixa mais baixa = perdeu um pedaço)
# A grade pode mudar de lugar no meio da live. No SSG 6/16 parte 1, depois do round 1, as telas
# subiram 24 px. No M80 6/15, a primeira posição durou pouco. Com o recorte preso na primeira caixa,
# o feed sai do lugar calibrado e quase nada é lido (SSG: 97% dos nomes lidos no round 1, 1-6%
# depois; M80: 3 das 5 telas sem nenhuma linha e as outras com o molde de outro jogador).
# Mudou de lugar = a caixa 16:9 da mesma tela com as quatro bordas andando juntas (até MOVE_SKEW px
# de diferença entre elas) por MOVE_MIN px ou mais, em MOVE_FRAMES quadros seguidos. A variação da
# detecção é outra coisa: a caixa cresce ou encolhe por um lado (até 14 px nos trechos de junho) e
# volta, e aí o recorte continua o mesmo.
MOVE_MIN, MOVE_SKEW, MOVE_FRAMES = 6, 3, 3
# Antes de o feed ser medido nela (``_TileFeed.calibrate``), a caixa da tela ainda não é régua de
# nada, e a primeira pode ter saído da conta da grade no meio da troca de arranjo: no ZAKKILLA 7/15,
# a grade de 5 telas apareceu aos 29,5 s e as caixas saíram 24 px abaixo do lugar; 5 s depois a
# grade achou as certas, mas 3 das 5 com 4 a 8 px a mais de largura ou altura, e só 2 telas foram
# junto. As outras 3 mediram o feed na caixa errada (1 delas sem nenhuma linha lida na live inteira).
# Então, antes da medida e nos primeiros LOOSE_FRAMES quadros da caixa (contados desde que a tela
# apareceu ou desde a última mudança de lugar; a grade refaz as caixas a cada 10 quadros e uma das
# contas pode sair fora de 16:9), mudou de lugar também a caixa um pouco maior: o lado que andou
# andou inteiro (as duas bordas na mesma direção, cada uma por MOVE_MIN px ou mais, e o tamanho
# mudando no máximo metade disso e no máximo MOVE_SIZE px), o outro lado ficou parado (cada borda
# até MOVE_SKEW px) e a caixa nova não é menor (caixa menor é a tela perdendo uma faixa escura, não
# a primeira caixa errada). Uma vez só por tela: uma caixa oscilando entre dois tamanhos deixaria a
# medida misturada entre duas réguas. Os quadros e as linhas da caixa errada saem da leitura.
MOVE_SIZE, LOOSE_FRAMES = 10, 40
# Tela que pisca (5F 7/7 Bank r3, WC 7/1 Fortress r8, o Hotancold nos dois): a transmissão de uma tela
# do Discord alterna imagem e preto (4 quadros de imagem e 2 pretos, 10 vezes por segundo, na live de
# 60 quadros por segundo). A leitura pega 1 quadro a cada 30, sempre no mesmo ponto do ciclo, e todos
# podem cair no preto: a tela sumia da grade por até 1,5 min seguidos, com as kills, as mortes e o plant
# de quem estava nela. Então, na grade, a tela já vista que está preta no quadro lido (média abaixo de
# BLINK_DARK; a de "carregando" do Discord fica entre 1 e 3) é olhada também no quadro BLINK_S depois
# (outro leitor do vídeo, aberto só enquanto precisa); se ali ela tem imagem (BLINK_LIT ou mais), é lida
# nele. Vale também para a tela que a grade deixou de achar (sem nenhuma outra tela no lugar dela, vista
# até BLINK_LOST_S antes). Preta nos dois quadros em BLINK_MISS quadros seguidos: a tela está preta
# mesmo, e não é olhada de novo por BLINK_REST_S; o descanso dobra a cada vez que isso se repete sem a
# tela ter piscado no meio (até BLINK_REST_MAX_S), porque cada olhada reabre o outro leitor do vídeo, e
# uma tela que fica preta por uma hora custava uma reabertura a cada 30 s. Numa live em que nenhuma tela
# fica preta nada muda.
BLINK_S, BLINK_DARK, BLINK_LIT = 0.04, 10.0, 20.0
BLINK_LOST_S, BLINK_MISS, BLINK_REST_S, BLINK_REST_MAX_S = 600.0, 6, 30.0, 240.0
BLINK_IDLE_S, BLINK_SKIP_S = 5.0, 5.0     # sem uso por isso, o outro leitor fecha; atrás mais que isso, reabre
BLINK_STEP = 8                            # a média da tela é tirada de 1 pixel a cada 8 (nas duas direções)
# A caixa que a grade acha nem sempre anda junto com a imagem da tela (trechos de vídeo de 17/12): no
# SSG 8/30 aos 8291 s a grade desceu 12 px e a caixa nova desceu 14 em cima e 12 embaixo (2 px a menos
# de altura, cortada em cima): com o recorte na caixa nova, o feed ficava 2 px fora da régua medida e
# poucos nomes eram lidos; no SR 8/31, perto dos 250 s, a imagem de todas as telas desceu 12 px e a
# caixa de uma delas só foi atrás aos 670 s (as outras ficaram 2 a 3 px fora). Então a
# tela com o feed já medido guarda uma âncora: a barra de cima do HUD (ANCHOR_BOX, fração da tela) no
# quadro em que o feed foi medido (a régua bate com a imagem nesse quadro; sem a barra ali, a tela fica
# sem âncora, como antes: uma linha seguida depois não prova que a régua ainda bate, porque o recorte
# 12 px fora acha a linha de cima no lugar da de baixo). Quando a caixa muda de lugar, e a cada
# ANCHOR_EVERY quadros lidos, a âncora é procurada no quadro (até ANCHOR_R px em volta do lugar dela);
# achada com nota ANCHOR_MIN ou mais e
# folga ANCHOR_GAP para o melhor lugar a 4 px ou mais dali, o recorte vai para onde a imagem está (com
# o tamanho da caixa da âncora), se ficou a ANCHOR_SHIFT px ou mais do recorte. A caixa que a imagem
# desmentiu não move o recorte de novo. Sem a âncora achada (entre os rounds, tela preta, outra imagem),
# vale a caixa, como antes; depois de uma mudança de lugar, a âncora é procurada em todo quadro (até
# ANCHOR_TRIES quadros) até ser achada. Achada no mesmo lugar do recorte com nota ANCHOR_RENEW ou mais,
# a âncora é renovada (o HUD muda um pouco com o placar e o lado); ela nunca é trocada sem essa
# confirmação (tirada de novo com o recorte fora do lugar, guardaria o erro). Só na grade: a tela cheia
# e a tela marcada à mão não mudam de lugar.
ANCHOR_BOX = (0.22, 0.78, 0.01, 0.13)
ANCHOR_R, ANCHOR_MIN, ANCHOR_GAP, ANCHOR_SHIFT, ANCHOR_RENEW = 40, 0.40, 0.10, 2, 0.60
ANCHOR_EVERY, ANCHOR_TRIES, ANCHOR_STD = 20, 120, 10.0
# A barra de cima do HUD não é igual em todas as fases do round (DZ Acad 6/11, tela 19, leituras de
# 17/12): a âncora tirada numa fase achava a barra da outra 6 px acima, o recorte ia para lá (a caixa
# ficou no lugar certo a live inteira) e a âncora era renovada no lugar errado. O recorte foi e voltou 30
# vezes, e nos trechos errados quase nenhum nome do feed era lido (Labs r7: o OPK do Spiritz virou OPD do
# Atom). Então a mudança que a âncora pede só vale com o próprio feed: as linhas dele ficam nas linhas da
# régua (``geo``: a de baixo e o passo), e as linhas achadas no quadro (``lines``, com a borda direita a
# FEED_X px da régua) são medidas no recorte atual e no que a âncora pede. Perde o recorte com uma linha
# abaixo da linha de baixo da régua (mais de meio passo + 1 px: o feed cresce de baixo para cima, nada
# fica abaixo dela) e, sem isso, o com as linhas mais longe das linhas da régua (média, de 0 a meio passo);
# o novo só ganha com FEED_MARGIN px de vantagem. Linha só num dos dois recortes: vale se ali ela está a
# FEED_OK px ou menos e nada abaixo. Sem linha do feed no quadro, a mudança espera (``pending``) e é
# conferida em todo quadro até aparecer uma (a âncora é procurada de novo a cada ANCHOR_EVERY quadros).
FEED_X, FEED_OK, FEED_MARGIN = 2, 1.5, 0.5
# Régua emprestada (SR 8/31 Bank r4, 771 s): na troca de grade (``layout.QUICK_*``) as telas novas são de
# outro tamanho (3 telas grandes, 836 px) e ficam só uns segundos: o feed delas nunca juntava linhas para
# ser medido, e a morte do GMZ, vista nas 3, não era lida. A tela nova ainda sem régua procura em todo
# quadro (até BORROW_TRIES) a âncora de cada tela já medida de outro tamanho, com a tela nova reduzida ou
# ampliada à escala dela: é a mesma transmissão (o HUD de cada jogador fica num lugar e numa escala), e
# onde a âncora cai diz onde a régua daquela tela fica na nova. Vale a de nota BORROW_MIN ou mais, com folga
# ANCHOR_GAP para o melhor lugar a 4 px ou mais dali e BORROW_GAP para as outras telas que dão outra régua
# (mais de BORROW_PX px de diferença), a mesma em BORROW_FRAMES quadros seguidos: a tela nova fica com essa
# régua e o perfil daquela tela, e os quadros guardados até ali são lidos com ela. Telas do mesmo tamanho
# (a mesma grade) se medem como sempre.
BORROW_MIN, BORROW_GAP, BORROW_PX, BORROW_FRAMES, BORROW_TRIES = 0.60, 0.15, 2, 2, 240
# (0.17.60) A tela do modo foco do Discord (``layout.FOCUS_W``, 1420 a 1466 px) fica a 0,43 da tela da grade de 626 px: com 0,5
# ela nunca tinha régua (Tryout 5/5: 309 quadros de ação sem leitura).
BORROW_SCALE = (0.4, 2.0)
# A régua emprestada tem de cair onde a conta da caixa diz (a linha de baixo da tela de origem, com o topo que falta numa ou
# noutra caixa), a até BORROW_OFF px na escala de leitura: a barra de cima é transparente e muda com a cena, e a âncora
# achada noutro lugar dava uma régua 9 px acima (M80 8/27, tela de 834 px: 3 linhas em 392 quadros). Recusada, a tela
# ainda pode herdar a régua no fim (``regua``). A âncora certa também erra uns 3 px (SSG 8/30, tela de 836 px), e com eles os
# nomes ainda são lidos: contra a conta inteira, com o topo que falta nas duas caixas, vale até BORROW_FULL.
BORROW_OFF, BORROW_FULL = 2.0, 4.0
# As linhas achadas nas telas que ficaram sem régua (hora, altura e borda direita, só as que acabam na direita da tela) são a
# prova da régua herdada (``regua.choose``), e vão para o leituras.json.gz ("linhas_sem_regua"): sem elas, o que passou numa
# tela dessas não deixava rastro nenhum, e a escolha não tinha como ser refeita sem o vídeo. No máximo LOOSE_KEEP por tela.
# Aqui vale também a linha sem a arma larga que a medida pede (``lines``): na SR 8/31 Bank round 4, "Spoit.SR [pistola]
# GMZ.100T" passou 5 s em 3 telas sem nenhuma linha achada. Para dizer qual das réguas já medidas é a da tela, LOOSE_LETTERS
# letras em LOOSE_W px (na escala de leitura) bastam: nas telas medidas de 3 vídeos de treino, 1720 de 1994 delas caem na
# régua da própria tela (com a arma, 1186 de 1346).
LOOSE_KEEP = 3000
LOOSE_W, LOOSE_LETTERS = 80, 6

# Região onde o kill feed pode estar (fração da tela: x0, x1, y0, y1).
ROI = (0.45, 0.99, 0.14, 0.40)

# Linha do feed: 13 linhas de pixels, de xr-200 a xr+4 (xr = borda direita do texto).
ROW_H, ROW_LEFT, ROW_RIGHT = 13, 200, 4
VICTIM_X = 116                # a vítima é procurada da coluna 116 em diante (encostada no ícone)
KILLER_X = 165                # quem matou, até a coluna 165

# Rastreio (top-hat do texto): energia mínima da linha e semelhança para ser a mesma linha.
TOPHAT_K = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
ENERGY = 60
SAME_LINE = 0.6
MAX_GAP_S = 1.0               # a linha sumiu por mais que isso: acabou
# Uma linha nasce embaixo (fileira 0), ou na 1 quando duas entram no mesmo meio segundo. Na fileira 2 ela só nasce com o
# feed vazio até ali (0.17.49): as duas de baixo nasceram a até BURST_S e nenhuma outra linha nasceu na tela na última
# vida (BURST_EMPTY_S): são três linhas entrando juntas, e a de cima, a mais velha, nasce com a mais velha das duas. Sem
# isso ela nunca era seguida (JJ 12/11 Labs round 3: "Hotancold.100T ATKRival.5F", "Kason.100T Spiff.EVX" e "JJBlaztful.5F
# Hotancold.100T" em meio segundo: em 4 das 5 telas a 1ª, o 1º duelo do round, não tinha linha). Com outra linha viva há
# pouco, a da fileira 2 pode ser ela achada de novo. O fundo da tela e as grades do placar também enchem as três fileiras de
# uma vez (no Kafe do LIQUID 11/3, 10 em 12 rounds, 9 delas vistas menos de 3 s): a linha nascida ali só conta vista
# BURST_MIN_OBS vezes (a do feed fica ~11).
# (0.17.58) Mesmo assim o JJ 12/11 Labs round 3 seguia sem a linha em 4 das 5 telas, por dois motivos (vistos nos quadros
# guardados). A linha entra deslizando da direita: no 1º quadro ela está 20 a 30 px fora do lugar, vira uma trilha à parte, de um
# quadro só, e essa trilha contava como outra linha do feed (em 380 linhas de verdade do LIQUID 11/3 Kafe, 258 têm uma trilha solta
# dessas na tela nos 6 s de antes). Agora só conta a trilha que vira linha. E, com o fundo mexendo atrás do texto, a semelhança da
# linha de cima caía abaixo de SAME_LINE e ela era largada antes de BURST_MIN_OBS: agora ela segue também pelo lugar. O feed anda
# em bloco (a linha nova empurra todas): se as outras linhas da tela foram seguidas e subiram todas o mesmo tanto, ela subiu esse
# tanto também, e com PILE_SIM de semelhança é ela. No mesmo vídeo, das trilhas largadas com o texto no lugar esperado: com 0,30 ou
# mais, 30 com o mesmo nome antes e depois e nenhuma com outro; abaixo disso, 4 e 2.
BURST_S = 1.0
BURST_EMPTY_S = 6.0
BURST_MIN_OBS = 6
PILE_SIM = 0.30
KEEP_OBS = 6                  # observações guardadas por linha (a regra usa as 6 primeiras)
MIN_OBS = 2                   # linha vista uma vez só não conta

# Calibração da geometria: linhas encostadas na borda direita necessárias e o
# máximo de quadros guardados enquanto isso (cada um ~30 KB por tela).
CAL_LINES = 150
CAL_MIN_LINES = 30
CAL_MAX_FRAMES = 1200
MEASURE_CAP = 12              # quadros que uma linha do feed fica no mesmo lugar (6 s)
# (0.17.58) Os jogadores podem voltar em outra ordem depois que a grade some (``donocard.segments``), e cada um tem o feed num
# lugar e numa escala: a régua medida no começo da live é a do jogador, não a do lugar na grade. Na Packer 12/17, entre o 2º e
# o 3º mapa três telas trocaram de jogador, e o Lair inteiro foi lido com a régua errada nelas (4 a 11 px fora): a mesma linha
# cortada em duas fileiras (uma kill a mais) ou sem nome (uma kill a menos). A tela que volta mede a régua de novo à parte
# (``_Recheck``): a cada CAL_MIN_LINES linhas ela compara com a que tem, e a mesma (a até SWAP_X px na borda e SWAP_Y na linha
# de baixo, ou com a maior parte das linhas nela) fica como está, sem mudar nada; a outra, com SWAP_LEAD vezes mais linhas nela,
# confirmada com CAL_LINES e igual à de outra tela da live (os jogadores trocam de lugar entre si), faz da tela uma tela nova,
# desde a volta. Nas caixas-pretas de 4 lives de treino, 56 medidas (tela x mapa inteiro) sem troca: até 2 px na borda e 1 na
# linha de baixo; as 3 telas trocadas: 14 px e 4 px ou mais. No vídeo inteiro, o mesmo jogador mediu 5 px de diferença na borda.
SWAP_X, SWAP_Y, SWAP_LEAD = 6, 2.0, 2
STILL_GAP = 2                 # quadros em que o texto parado (``_Recheck._moving``) pode falhar
FIT_FRAMES = 300              # quadros (no máximo) usados para escolher o perfil da tela
FIT_MIN_ROWS = 20             # com menos linhas que isso, vale o perfil mais perto
# A posição do feed vem da escala do HUD: borda medida a até isso do perfil mais perto =
# a escala (passo entre linhas) é a dele, e a nota dos nomes só escolhe entre os perfis
# dessa escala. Mais longe que isso (tela ampliada, HUD diferente), vale a nota sozinha.
FIT_SCALE_MAX = 20.0

# Regra de decisão. No app (Liquid 11/3 Lair e DZ 12/10 Kafe): Lair 60/60 kills e 60/60
# mortes, Kafe 57/60 e 59/60. Quem matou: 0,60 (no protótipo, com quadros em JPEG, era 0,62;
# nos quadros do vídeo as notas saem um pouco mais baixas).
RULE_HOW_Q = 0.75             # nota da linha = quantil 75% das observações
VICTIM_MIN = 0.75
# Vítima com nota um pouco abaixo disso também conta, com folga para o 2º nome, mas nunca
# numa tela só (uma tela sozinha precisa de SINGLE_VICTIM): nas lives de junho, o nome de
# quem morreu sai com 0,70-0,75 em várias telas (C9 29/06 Chalet round 5, a morte do GMZ).
# Com 0,70 e 0,03: Liquid 03/11 e DZ 10/12 iguais; com 0,68 ou sem a folga, a Liquid erra mortes.
VICTIM_WEAK, VICTIM_WEAK_MARGIN = 0.70, 0.03
KILLER_MIN, KILLER_MARGIN = 0.60, 0.03
# linhas do mesmo rótulo a menos disso: o mesmo acontecimento (a mesma linha nasce em telas
# diferentes com até 0,5 s de diferença em 609 de 618 casos, quase todo o resto até 1,5 s)
GROUP_GAP_S = 1.5
SINGLE_VICTIM = (0.80, 0.15)  # uma tela só basta se a leitura for nítida (nota, folga)
SINGLE_KILLER = (0.75, 0.15)
# Round perdido com o time eliminado (o motivo no banner ou a mira na linha do tempo do placar): os 5
# morreram, então a morte de um dos nossos lida numa tela só, abaixo de SINGLE_VICTIM, não precisa
# dizer SE ele morreu, só QUANDO. Ela vale (``FeedEvent.wiped_only``) para quem o feed não deu outra
# morte no round, com WIPED_VICTIM (nota, folga): a nota de SINGLE_VICTIM e a folga do consenso fraco
# (VICTIM_WEAK_MARGIN). SR 8/31 Bank round 4: o GMZ morreu com a grade mudando para 3 telas grandes,
# e a linha só foi lida numa delas (a tela do Atom, com a régua emprestada), com 0,844 e folga 0,089
# (o Atom em 2º); o primeiro duelo saía "Hotancold OPD", a morte seguinte, e era "Gomez OPD".
# Nos 21 lotes conferidos: 4 primeiros duelos de errado para certo (esse, SSG 8/30 Chalet r11,
# SSG 6/16 pt 2 Bank r2, WC 6/14 Labs r11) e nenhum de certo para errado; com folga 0,08 o SSG 8/30
# Chalet r11 (0,802 e 0,030) ficava errado. Uma tela só com nota 0,84 (sem o time eliminado) tirava só
# 2 erros, e 0,80 mudava 82 rounds.
WIPED_VICTIM = (SINGLE_VICTIM[0], VICTIM_WEAK_MARGIN)
# Consenso entre telas: a mesma linha do feed (nascendo junto em várias telas) com o mesmo nome
# do nosso time na frente, como vítima ou como quem matou, em CONSENSUS_TILES telas ou mais
# vale, mesmo com a nota de cada tela abaixo do mínimo (``_by_consensus``). Nas lives de junho
# (telas de 624 px), o texto do feed bate pouco com os moldes, e muita linha de verdade sai com
# 0,60 a 0,75 em todas as telas. Numa linha sem ninguém do time, o nome na frente muda de uma
# tela para outra. M80 6/15 Consulate round 12: a morte do Spiritz (o primeiro duelo) saía
# com 0,77, 0,69 e 0,64 em 3 telas, e só a de 0,77 passava, sozinha. Refazendo a conta em 17 lives
# de junho com gabarito do primeiro duelo: 441 de 528 certos, contra 421 (21 a mais, 1 a menos).
CONSENSUS_TILES = 3
CONSENSUS_VICTIM, CONSENSUS_KILLER = 0.60, 0.58
# A mesma nota como vítima e como quem matou (até essa diferença) é a mesma janela da linha:
# as duas buscas dividem as colunas VICTIM_X-KILLER_X, onde fica quem matou (a vítima fica
# encostada na borda direita). Em 2 observações ou mais da linha, essa leitura não vale como
# vítima (``_scores``).
SAME_WINDOW = 0.0015
# Duas linhas que entram juntas na mesma tela (``_order_only``): a mais velha (em cima), lida
# numa tela só com nota abaixo de SINGLE_*, só serve para ordenar o primeiro duelo, se nasceu a
# menos de ORDER_ONLY_GAP_S de uma linha aceita, com pelo menos ORDER_ONLY_MIN.
ORDER_ONLY_MIN = 0.68
ORDER_ONLY_GAP_S = 0.5
# Fogo amigo nosso na grade (``_teamkills``): a linha com um nome nosso como vítima e outro como quem
# matou só é firme com os dois nomes com isso ou mais em 2 telas ou mais (ou nítidos numa tela só).
# Abaixo disso, quem matou é o nick do adversário parecido com o molde: nas lives de treino em
# grade, 773 das 891 linhas assim têm quem matou abaixo de 0,75, e nenhuma linha do feed tem os dois
# nomes com 0,75 ou mais em 2 telas, nem nítidos numa tela só.
TEAMKILL_MIN = 0.75
# 'YOU': o dono da tela aparece com o próprio nome em menos que isso nela...
YOU_MAX_SELF = 5
# ... e nas outras telas o nome dele aparece pelo menos isso (mediana).
YOU_MIN_OTHERS = 10
FULL_MIN = 0.80               # nome achado com essa nota: conta para o 'YOU'

# Janela de cada round: do fim do round anterior até logo depois do banner dele.
END_PAD_S = 1.0
# Na live de uma tela só não há atraso entre telas, e a linha do último kill do round nasce junto
# com o banner ou logo depois dele (o banner aparece antes de a linha entrar no feed): a janela vai
# até isso depois do banner (DZ 7/12 Bank round 3: três linhas nascem 1,0 s depois do banner).
END_PAD_SINGLE_S = 4.0
# ... e a passada do feed lê isso a mais no fim de cada trecho (depois do último round do mapa):
# o que falta da janela e mais 2 s para os recortes da linha (``CROP_OBS``).
SINGLE_TAIL_S = END_PAD_SINGLE_S - END_PAD_S + 2.0
ROUND1_MAX_S = 420.0          # o round 1 começa no máximo isso antes do banner dele
# Depois do fim do round anterior (banner, fim do mapa anterior ou de um round descartado):
# escolha de operador e preparação, sem kills. Nas lives de junho, o 1º duelo de verdade mais
# cedo veio 84 s depois do banner (1% antes de 92 s), e as linhas falsas até 70 s depois.
QUIET_S = 75.0
QUIET_INTRO_S = 30.0          # depois da tela de abertura do round (a ação começa uns 65 s depois dela)
ACTION_AFTER_S = 60.0         # (a ação, a contar da tela de abertura: ``_mark_unseen``)
INTRO_PAD_S = 5.0             # a tela de abertura do round vem antes da escolha de operador
START = "início"
# Live de uma tela só: round perdido em que a última morte nossa no feed nasce junto com o banner
# (no máximo isso antes dele) foi o time eliminado: os 5 morreram, mesmo os que o feed não deu
# (``_eliminated_at_banner``). Nas 3 lives de dezembro com gabarito dos kills (DZ 10/12, JJ 11/12 e
# M80 10/12), os 24 rounds perdidos assim tinham os 5 mortos; em 3 deles (M80 10/12 Fortress rounds
# 1 e 3, Villa round 5) faltava uma morte no feed. Perdido sem ser eliminado (acabou o tempo), a
# última morte veio 2 s antes do banner (Liquid 03/11 Lair round 3) ou bem antes.
LAST_DEATH_S = 1.0
# (0.17.49) Grade: o round que acaba a menos disto do banner do round anterior não acabou pelo tempo. Entre os dois
# passam a escolha de operador, a preparação (45 s) e os 3 minutos do relógio: nas lives de treino, os 47 rounds perdidos
# com a ampulheta no placar vieram 257 s ou mais depois do banner anterior (dos 34 ganhos, um só aos 240 s). Sem plant
# visto, sobra a eliminação: a mira no placar em 458 de 459 rounds de treino acabados antes disso (``_wiped_at_banner``).
EARLY_END_S = 235.0
# A linha de uma morte ainda na tela "renasce" uma fileira abaixo quando entra uma linha nova (o
# rastreador perde a velha): a mesma morte de novo, 2 a 4 s depois. Em 7 rounds das lives de
# dezembro ela renasceu junto com o banner (DZ 10/12 Border round 6: o Hotancold, 4 s depois).
# Para ``_eliminated_at_banner`` ela não é a última morte: só a morte de um jogador sem outra
# morte nos ``REBORN_S`` antes.
REBORN_S = 7.0
# Grade: a última kill ou morte do round nasceu antes do banner, mas uma tela só a achou de novo 3 a 3,5 s
# depois dele, já subida uma fileira (as telas têm atrasos diferentes, e a janela do round fecha END_PAD_S
# depois do banner). O evento aceito fora de qualquer janela que nasce até LATE_S depois do banner, com todas
# as linhas nascidas acima da fileira de baixo do feed (``FeedEvent.old_lines``: a linha velha achada de novo,
# não uma linha nova), conta no round que acabou, se ele não tem o mesmo rótulo nos REBORN_S antes
# (``_late_events``). A mesma folga da janela da tela única (END_PAD_SINGLE_S). C9 12/6 Clubhouse round 8:
# a kill do GMZ, achada nas telas 1 e 4 3,5 s depois do banner, ficava fora do round (a tela única a conta).
LATE_S = END_PAD_SINGLE_S
# Linha renascida na grade: a linha empurrada para cima por uma linha nova (ou que falha um quadro)
# às vezes não é reconhecida pelo rastreio (SAME_LINE) e "nasce" de novo na mesma tela, uma fileira
# acima ou na mesma, logo depois da última vez que a anterior foi vista: a mesma kill contada duas
# vezes (SSG 5/21 Labs round 8: uma kill do GMZ renasceu em 2 telas e contava duas vezes; JJ 12/11
# Labs round 1: a do Kason renasceu 2 s depois e virava outro evento). Na mesma tela, a cópia nasce
# até REBORN_TRACK_S depois da última vez que a anterior (já contada, com o mesmo rótulo, até
# REBORN_WINDOW_S antes) foi vista, sem as duas vivas ao mesmo tempo. Numa tela que não tinha a
# anterior (viu a linha atrasada), a cópia some junto (até REBORN_END_S) com uma anterior, e a linha
# que a tela mostrava ali logo antes (sem rótulo ou com o mesmo), se houver, junto com ela não passa
# da vida de uma linha (o que passa dela e mesmo assim é cópia: ``_same_end``, SSG 6/16 parte 1 Fortress
# round 9). Duas kills de verdade do mesmo jogador ficam vivas juntas na tela
# que mostra as duas: na grade, duas kills juntas (o 2º maior número de linhas por tela) precisam de
# uma tela com as duas linhas vivas ao mesmo tempo (ELI 5/28 Consulate round 4: o GMZ matou 2 em 2 s,
# e só uma tela mostrou as duas juntas; na outra, a 1ª linha sumiu quando a 2ª nasceu). A cópia não
# conta, menos no round ganho em que a conta só fecha com ela (``_reborn_needed``), e só depois de todas as regras que
# acham uma linha de verdade (``_count_copies``), a não ser que outra tela mostre as duas (``_beside``).
REBORN_TRACK_S = 1.0
REBORN_WINDOW_S = 6.0
REBORN_END_S = 1.0
# ... e a cópia com a anterior não passam juntas da vida de uma linha no feed (~11 quadros, 5,5 s): a
# linha que viveu a vida inteira sumiu sozinha, e a do mesmo rótulo que nasce logo depois é outra kill
# (JJ 12/11 Border round 12: o Spiritz matou de novo 5,5 s depois da kill anterior)
REBORN_LIFE = 13
# Telas com atraso (grade): cada tela é a transmissão de um jogador, e umas chegam 2 a 4 s depois das outras.
# A mesma linha do feed nasce então em dois grupos de telas, mais longe que GROUP_GAP_S, e virava duas kills
# (SSG 6/16 pt 2: as telas 10 e 13 atrasam ~2,5 s; Lair round 5, "Kason.100T -> Dream.SSG" às 7541 nas telas
# 11 e 12 e às 7543,5 nas 10 e 13, e "Spiritz.100T -> Aiden.SSG" às 7560 e 7562,5; Bank round 11, o Hotancold
# às 2316,5 e 2319; DZ ACAD 6/11 Bank round 10, "Kason.100T -> Kingkonk.DZ" às 5825,5 nas telas 17 e 19 e às
# 5829 nas 16 e 20). A kill com o mesmo rótulo de uma contada até LAG_MAX_S antes, sem tela em comum com ela, é a
# mesma linha vista atrasada (``FeedEvent.reborn``: volta a contar só no round que precisa dela) se as telas da
# contada olhavam o feed e estavam caladas na hora dela: nenhuma linha nova (fileira de baixo) sem rótulo ou com o
# mesmo rótulo a até GROUP_GAP_S, e as telas dela não tinham linha com o mesmo rótulo desde pouco antes da contada
# (``_lagged``). Uma 2ª kill de verdade do mesmo jogador entra no feed de todas as telas, e as que já mostravam a
# 1ª têm as duas linhas.
LAG_MAX_S = 4.0
# As telas com a morte que tiram do 1º duelo a mesma morte vista antes por uma tela adiantada (``RoundKills._before_ahead``)
AHEAD_TILES = 3
# O relâmpago (``FeedEvent.short``) que nasce no mesmo quadro em tantas telas ou mais, nítido em pelo menos uma delas
# (``FeedEvent.clear``), pode ser o primeiro duelo (``_flash``). A linha do feed entra em todas as telas ao mesmo tempo; a
# leitura de 1 s de uma coisa que não é linha, não. Nas 126 lives de treino (23/12): dos 97 relâmpagos com nome nosso na
# escolha de operador e na preparação, quando ninguém morre, nenhum se repete em outra tela e nenhum é nítido; os 3 antes
# da 1ª linha de um round, os três falsos, tinham 1, 1 e 2 telas. Dos 57 em 3 telas ou mais, 34 têm uma tela nítida e 13
# têm gabarito, com o nome certo nos 13; mas 55 são a linha cortada pelo banner e 2 são a cópia de uma linha empurrada por
# outra. Nenhum é a 1ª linha do round: o primeiro duelo não muda em nenhum, e o caso da regra não tem exemplo no treino (a
# ideia veio do DZ 12/7 Chalet round 1, da prova cega, apontado pelo analista).
# A nítida é pela mensagem do jogo, que também está em todas as telas: "Kason.100T has found the bombs" saiu como kill em
# 3 (5F 6/3 Border, 4403,0 s; no 5F 7/7 Kafe, 4119,0 s, sem recorte, tudo indica o mesmo). Nenhuma das 6 leituras é nítida.
SHORT_TILES = 3
# Kill lida numa tela só, sem nota nítida (SINGLE_KILLER), que outra tela de outro perfil de moldes
# (``tile_profiles``: os moldes de um perfil erram igual em todas as telas dele) também mostra na mesma
# linha física do feed: vale pela linha física (``_line_support``). Os nicks normais .100T (JJ 12/11,
# FearX 12/15) quase nunca passam de KILLER_MIN em duas telas; a outra tela tem o nome na frente,
# com nota baixa. Limiares das lives de treino da grade de 5 telas (124 lives), com as aceitações
# certas e erradas conferidas pelo gabarito e pelos recortes do feed:
LINE_GAP_S = 0.6              # a mesma linha física: nascida na mesma posição, a até isto
LINE_KILLER = (0.50, 0.0001)  # a tela que apoia: ``who`` na frente como quem matou (nota, folga > 0), palavra inteira
LINE_LEAD = 0.45              # nota para um nome contar como "na frente" numa tela (o líder da linha)
# A linha lida: folga do nome sobre o 2º (as erradas tinham .032 a .042; as certas, .048 para cima)
LINE_OWN_MARGIN = 0.045
# A linha lida: quem matou acima da melhor nota de vítima de um nick nosso (a morte nossa lida como
# kill: "Dream.SSG -> Kason.100T" saía Atom .684 como quem matou e Atom .662 como vítima)
LINE_ROLE_GAP = 0.03
# Tela que lê bem as kills do nome (fração das kills aceitas dele que ela mostra e leu, com pelo
# menos tantas linhas) e ficou calada na linha: a linha não é kill dele (mensagem do jogo, banner,
# adversário matando adversário). Tela que mostra a linha sem ter lido o nome tantas vezes: na dúvida,
# não vale. Nas aceitações que mudaram o primeiro duelo para errado, a menor fração era .675; nas
# certas, no máximo .462. A tela que só viu a linha num relâmpago (MIN_OBS quadros), com a linha lida
# vista bem mais, não conta: não teve tempo de ler (JJ 12/11 Labs round 2, a kill do Atom).
LINE_RECALL = (0.60, 5)
# ... menos a tela que tem o nome na frente como quem matou na linha (só abaixo do limiar, com a folga de
# um rótulo, KILLER_MARGIN): ela não ficou calada (DZ 12/14 Chalet round 2: a 2ª kill do GMZ, lida numa
# tela só; nas duas telas que leem bem as kills do GMZ ele estava na frente com 0,567 e 0,469). Só quando
# o nome está na frente em pelo menos tantas telas das que viram a linha: numa tela só, era a interface
# ("Empty slot", Shopify 6/4 Bank round 4) ou "X has found the bombs" (Packer 6/5 Border round 1).
LINE_SPOKE = 2
# Segunda leitura (``feedalt``): o rótulo só dela, sem ser leitura segura, perde para tantas telas com outro rótulo na
# mesma linha física (``_alt_outvoted``)
ALT_OUTVOTED = 2
# ÚLTIMA-F (grade): a última kill do round ganho por eliminação nasce junto com o banner (nos rounds com as 5
# kills lidas, 95% a ±0,5 s dele), mas o nome de quem matou costuma dar nota baixa e quase igual nos 5 moldes,
# e o rótulo não sai. No round que ainda precisa dela (``_needs_last_kill``: ganho por eliminação, menos de
# ROUND_KILLS kills e nenhuma kill contada de ULTIMA_BEFORE_S antes do banner até ULTIMA_AFTER_S depois), a
# linha física do feed nascida a até ULTIMA_LINE_S do banner na fileira de baixo (as linhas das telas na mesma
# posição, nascidas a até ULTIMA_GAP_S da 1ª), em ULTIMA_TILES telas ou mais, vista ULTIMA_SEEN quadros, sem
# linha de evento contado e sem mensagem do jogo, é votada com o fundo de cada tela (``_banner_candidates``):
# em cada tela que a viu ULTIMA_SEEN quadros, a nota de cada nome como quem matou menos a mediana da nota do
# mesmo nome nas linhas daquela tela na live (cada perfil de moldes tem um nome que "acende" em qualquer
# linha); a soma nas telas, com as notas de 3 casas da leitura gravada (a análise e a refação dão o mesmo), e a
# folga arredondada em 6 casas. O 1º vale se passa o 2º por ULTIMA_MARGIN ou mais e é o maior em ULTIMA_LEAD_TILES
# telas; não vale se ele morreu antes da linha (ULTIMA_DEAD_S), se tem kill (evento, contado ou não) a até
# ULTIMA_OWN_KILL_S dela (a mesma linha vista atrasada noutra tela: SSG 6/16 pt 2 Bank r3, a tela 12 atrasa
# ~2,5 s), nem se a maioria das telas lê nome nosso como vítima nela (ULTIMA_VICTIM, palavra inteira); no
# máximo ROUND_KILLS menos a soma. A kill conta, mas não é o primeiro duelo (``FeedEvent.last``).
# Medido no rastro das 61 lives de treino do censo da última kill (19/12, código 0.17.33): 127 rounds no portão,
# 37 disparos; 4 células de Kills de errada para certa e nenhuma de certa para errada; 23 de 23 certos nos
# recortes (SR 12/16 Border r9: "Atom.100T", a tela 6 dava GMZ 0,742 > Atom 0,687). Os erros do voto ficam em
# folga <= 0,125 (o cartão MVP do SR 8/31 Fortress r1 lido como linha: 0,067; Shopify 6/4 Bank r6, Spiritz lido
# Hotancold: 0,125); com folga 0,05, 58 disparos e 5 errados; o voto simples (nome na frente em 2 telas, sem o
# fundo) acertava 16 de 24. O TAIL (18/12, tirado) decidia por uma tela só e aceitava linha de 2 quadros.
ULTIMA_BEFORE_S, ULTIMA_AFTER_S = 2.0, 1.5
ULTIMA_LINE_S = 1.0
ULTIMA_GAP_S = 1.0
ULTIMA_TILES = 3
ULTIMA_SEEN = 6
ULTIMA_MARGIN = 0.15
ULTIMA_LEAD_TILES = 2
ULTIMA_DEAD_S = 1.0
ULTIMA_OWN_KILL_S = 3.0
ULTIMA_VICTIM = (VICTIM_WEAK, VICTIM_WEAK_MARGIN)
# R4 (grade): no round que ainda precisa da última kill, a kill aceita pelas regras de sempre que nasce depois da
# janela (END_PAD_S) e até LATE_NEW_S depois do banner, com linha nova na fileira de baixo (o LATE só pega a
# linha velha achada de novo, ``FeedEvent.old_lines``), conta no round como a do LATE (``FeedEvent.late``: fora
# do primeiro duelo), se ele não tem o mesmo rótulo nos REBORN_S antes e quem matou não morreu antes dela. No
# censo, 7 kills assim nascidas 1 a 4,5 s depois do banner, 6 delas a última que faltava (Tryout 5/5 Labs r7 o
# Atom, SSG 6/16 pt 2 Bank r10 e Border r1 o Spiritz, conferidas nos recortes).
LATE_NEW_S = 4.5
# (0.17.48) E, em qualquer round (também no perdido), a kill com linha nova em EDGE_TILES telas ou mais a até EDGE_S do
# banner: ela entrou no feed junto com o banner, que uma tela mostrou antes das outras (LIQUID 11/3 Lair round 1: a kill
# do Kason nasce em 4 telas 1,0 s depois do banner, um quadro fora da janela do round; conferida pelo analista no vídeo).
EDGE_S = 1.5
EDGE_TILES = 3
# (0.17.49) Na grade, a passada do feed também lê isso a mais no fim de cada trecho (o último round do mapa): até LATE_NEW_S
# depois do banner, como nos outros rounds (que caem no meio do trecho), e mais 2 s para os recortes da linha. Antes a
# leitura acabava END_PAD_S depois do banner, e a linha que nasce meio segundo depois dele era vista num quadro só e
# jogada fora: nas 50 lives de treino, 2,5 linhas por round nascem ali nos outros rounds e nenhuma no último do mapa
# (LIQUID 11/3 Villa round 12: a 3ª kill do GMZ, com o banner, ficava de fora).
GRID_TAIL_S = LATE_NEW_S - END_PAD_S + 2.0
# O aviso do round ganho por eliminação com 4 kills que ficou com 4 (``round_doubts``): "provável X às m:ss" quando a
# linha do banner tem candidata (``_banner_candidates``) que passa nas guardas com folga desta para cima, abaixo
# da ULTIMA_MARGIN (senão já valia). No censo (19/12), com folga > 0,10 na linha do banner o nome bateu em todas as
# conferidas; fora do banner, ou nos rounds com 3 kills ou menos, o voto frouxo erra mais e o aviso fica sem nome.
ULTIMA_HINT_MARGIN = 0.10


# ---------------------------------------------------------------- moldes

@dataclass
class Profile:
    """HUD de um jogador: onde fica o feed na tela, passo entre linhas e os moldes dos nomes."""
    xr: int
    yb: float
    pitch: float
    names: dict[str, np.ndarray]
    you: np.ndarray

    def distance(self, xr: float, yb: float) -> float:
        return float(np.hypot(xr - self.xr, 3.0 * (yb - self.yb)))


_PROFILES: list[Profile] | None = None


def profiles() -> list[Profile]:
    global _PROFILES
    if _PROFILES is None:
        data = np.load(NAMES_FILE, allow_pickle=False)
        geo = data["geo"]
        you11 = data["you"].astype(np.float32)
        out = []
        for k, (xr, yb, pitch) in enumerate(geo):
            s = float(pitch) / 11.0
            you = you11 if abs(s - 1) <= 0.02 else cv2.resize(you11, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
            out.append(Profile(int(xr), float(yb), float(pitch),
                               {w: data[f"p{k}_{w}"].astype(np.float32) for w in NAMES}, you))
        _PROFILES = out
    return _PROFILES


def nearest_profile(xr: float, yb: float) -> int:
    return int(np.argmin([p.distance(xr, yb) for p in profiles()]))


def same_scale(xr: float, yb: float) -> list[int]:
    """Perfis com a escala do HUD (o passo entre as linhas) do perfil mais perto da
    borda medida; todos se a borda está longe de todos (``FIT_SCALE_MAX``)."""
    ps = profiles()
    near = ps[nearest_profile(xr, yb)]
    if near.distance(xr, yb) > FIT_SCALE_MAX:
        return list(range(len(ps)))
    return [k for k, p in enumerate(ps) if abs(p.pitch - near.pitch) < 0.05]


def pick_profile(xr: float, yb: float, fit: list[float]) -> int:
    """O perfil de melhor nota (``fit``, um por perfil) entre os da escala da posição."""
    return max(same_scale(xr, yb), key=lambda k: fit[k])


# ---------------------------------------------------------------- imagem

def roi_gray(tile: np.ndarray) -> tuple[np.ndarray, int, int, float] | None:
    """Região do feed, em cinza (o menor dos 3 canais: branco fica claro, cor
    saturada não), na escala da tela de referência. Devolve (imagem, x0, y0,
    escala): x0/y0 = canto da região em coordenadas da tela de referência."""
    got = _roi(tile)
    return None if got is None else got[:4]


def bar_crop(tile: np.ndarray) -> np.ndarray:
    """A barra de cima da tela (``BAR``), em cores, na metade da resolução."""
    h, w = tile.shape[:2]
    bar = tile[int(BAR[2] * h):int(BAR[3] * h), int(BAR[0] * w):int(BAR[1] * w)]
    return cv2.resize(bar, (max(1, bar.shape[1] // 2), max(1, bar.shape[0] // 2)), interpolation=cv2.INTER_AREA)


def roi_color(tile: np.ndarray) -> np.ndarray | None:
    """A região do feed (``ROI``) em cores e em resolução cheia, sem cópia; None na imagem sem cor."""
    if tile.ndim != 3 or tile.shape[2] != 3:
        return None
    h, w = tile.shape[:2]
    return tile[int(ROI[2] * h):int(ROI[3] * h), int(ROI[0] * w):int(ROI[1] * w)]


def color_shape(shape: tuple) -> tuple[int, int]:
    """Altura e largura do recorte em cores (``COLOR_SCALE``) de um recorte em cinza desse tamanho."""
    return max(1, int(round(shape[0] * COLOR_SCALE))), max(1, int(round(shape[1] * COLOR_SCALE)))


def _pack_color(color: np.ndarray | None, fc: float | None, f: float) -> tuple:
    """A região em cores de um quadro guardado até a régua sair: já reduzida para a escala do recorte
    em cores (o recorte em cinza sai com o fator ``f``), em JPEG; com o fator dela (a escala da grade
    dividida por ele dá a escala dela)."""
    if color is None or fc is None:
        return None, None
    k = fc * COLOR_SCALE / f
    size = (max(1, int(round(color.shape[1] * k))), max(1, int(round(color.shape[0] * k))))
    small = cv2.resize(color, size, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, COLOR_JPEG,
                                           cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
    return (buf if ok else None), f / COLOR_SCALE


def _roi(tile: np.ndarray) -> tuple[np.ndarray, int, int, float, np.ndarray] | None:
    """``roi_gray`` e a mesma região em resolução cheia (antes de reduzir)."""
    h, w = tile.shape[:2]
    if w < MIN_TILE_W:
        return None
    x0, x1 = int(ROI[0] * w), int(ROI[1] * w)
    y0, y1 = int(ROI[2] * h), int(ROI[3] * h)
    full = channel_min(tile[y0:y1, x0:x1])
    if abs(w - REF_W) <= SAME_SIZE:
        return full, x0, y0, 1.0, full
    f = REF_W / w
    size = (max(1, int(round(full.shape[1] * f))), max(1, int(round(full.shape[0] * f))))
    gray = cv2.resize(full, size, interpolation=cv2.INTER_CUBIC if f > 1 else cv2.INTER_AREA)
    return gray, int(round(x0 * f)), int(round(y0 * f)), f, full


def lines(roi: np.ndarray, scale: float, x0: int, y0: int) -> list[tuple[int, int, int]]:
    """Linhas de texto com cara de linha do kill feed (nome, arma, nome):
    (y do centro, x esquerdo, x direito), em coordenadas da tela."""
    return [r[:3] for r in _text_rows(roi, scale, x0, y0) if r[3]]


def _text_rows(roi: np.ndarray, scale: float, x0: int, y0: int) -> list[tuple[int, int, int, bool]]:
    """Os textos em linha da região, com LOOSE_LETTERS letras e LOOSE_W de largura: (y do centro, x esquerdo, x direito, tem a
    arma e a largura de uma linha do kill feed?)."""
    s = scale
    k = max(3, int(round(5 * s))) | 1
    th = cv2.morphologyEx(roi, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    mask = ((th > 45) & (roi > 120)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    comps = [(st[i, 0], st[i, 1], st[i, 2], st[i, 3]) for i in range(1, n)
             if 2 * s <= st[i, 3] <= 10 * s and st[i, 2] <= 45 * s and st[i, 4] >= 2]
    comps.sort(key=lambda c: c[0])
    groups: list[dict] = []
    for c in comps:
        cy = c[1] + c[3] / 2
        best = None
        for g in groups:
            if abs(g["cy"] - cy) <= 2.5 * s and c[0] - g["x1"] <= 9 * s:
                best = g
                break
        if best is None:
            groups.append({"cy": cy, "x0": c[0], "x1": c[0] + c[2], "comps": [c]})
        else:
            best["comps"].append(c)
            best["x1"] = max(best["x1"], c[0] + c[2])
            best["cy"] = float(np.mean([q[1] + q[3] / 2 for q in best["comps"]]))
    out = []
    for g in groups:
        wide = [c for c in g["comps"] if c[2] >= 13 * s and c[3] <= 8 * s]      # a arma
        if g["x1"] - g["x0"] >= LOOSE_W * s and len(g["comps"]) >= LOOSE_LETTERS:
            out.append((int(y0 + g["cy"]), x0 + g["x0"], x0 + g["x1"], bool(wide) and bool(g["x1"] - g["x0"] >= 90 * s)))
    return out


def measure(found: list[tuple[int, int, int]], width: int) -> tuple[int, float] | None:
    """(xr, yb): borda direita do texto do feed e centro da linha de baixo."""
    if not found:
        return None
    # a mesma linha parada no mesmo lugar (live congelada) conta no máximo o que
    # uma linha de verdade dura na tela: senão ela ganha da borda do feed
    seen: dict[tuple[int, int], int] = {}
    for cy, _, x1 in found:
        if x1 >= 0.8 * width:
            seen[(int(cy), int(x1))] = seen.get((int(cy), int(x1)), 0) + 1
    if not seen:
        return None
    by_x: dict[int, int] = {}
    for (_, x1), n in seen.items():
        by_x[x1] = by_x.get(x1, 0) + min(MEASURE_CAP, n)
    # borda direita: a coluna com mais linhas terminando nela ou do lado (o texto varia 1 px)
    x_right = max(by_x, key=lambda x: (sum(by_x.get(x + d, 0) for d in (-1, 0, 1)), by_x[x]))
    raw: dict[int, int] = {}
    capped: dict[int, int] = {}
    for (cy, x1), n in seen.items():
        if abs(x1 - x_right) <= 2:
            raw[cy] = raw.get(cy, 0) + n
            capped[cy] = capped.get(cy, 0) + min(MEASURE_CAP, n)
    # linhas do feed: alturas a até 2 px uma da outra são a mesma linha (o centro varia 1 px);
    # a de baixo é a mais baixa com bastante leitura; dentro dela, o pixel mais baixo com
    # pelo menos 30% das leituras do mais lido (a regra com que os perfis foram medidos)
    rows: list[list[int]] = []
    for cy in sorted(raw):
        if rows and cy - rows[-1][-1] <= 2:
            rows[-1].append(cy)
        else:
            rows.append([cy])
    weight = [sum(capped[cy] for cy in row) for row in rows]
    row = rows[max(i for i, w in enumerate(weight) if w >= 0.3 * max(weight))]
    top = max(raw[cy] for cy in row)
    y_bottom = float(max(cy for cy in row if raw[cy] >= 0.3 * top))
    return int(round(x_right - 2)), y_bottom + 0.75


def whiteness(r: np.ndarray) -> np.ndarray:
    return r[3:10].max(axis=0)


def threshold(prof: np.ndarray) -> float:
    m = np.median(prof)
    return float(np.clip(m + 0.4 * (np.percentile(prof, 97) - m), 120, 175))


def gap_after(prof: np.ndarray, x: int, thr: float, need: int = 4, look: int = 4) -> bool:
    """Há ``need`` colunas escuras seguidas começando até ``look`` px depois de x?"""
    for s0 in range(x, min(len(prof), x + look + 1)):
        if s0 + need <= len(prof) and (prof[s0:s0 + need] < thr).all():
            return True
    return False


def gap_before(prof: np.ndarray, x: int, thr: float, need: int = 4, look: int = 4) -> bool:
    for e0 in range(x, max(0, x - look) - 1, -1):
        if e0 - need >= 0 and (prof[e0 - need:e0] < thr).all():
            return True
    return False


def _best(img: np.ndarray, tpl: np.ndarray) -> tuple[float, int]:
    if img.shape[0] < tpl.shape[0] or img.shape[1] < tpl.shape[1]:
        return 0.0, 0
    m = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
    _, v, _, loc = cv2.minMaxLoc(m)
    return float(v), int(loc[0])


def obs_scores(r: np.ndarray, prof_: Profile) -> tuple[list[tuple], tuple]:
    """Notas de uma observação da linha: para cada nome do time (na ordem de
    NAMES) (vítima, palavra começa ali, quem matou, palavra termina ali), e as
    do 'YOU' (vítima como última palavra, quem matou como palavra inteira)."""
    prof = whiteness(r)
    thr = threshold(prof)
    victim, killer = r[:, VICTIM_X:], r[:, :KILLER_X]
    out = []
    for w in NAMES:
        tpl = prof_.names[w]
        v, xv = _best(victim, tpl)
        k, xk = _best(killer, tpl)
        out.append((v, gap_before(prof, VICTIM_X + xv + 3, thr), k, gap_after(prof, xk + tpl.shape[1] - 3, thr)))
    you = prof_.you
    tw = you.shape[1]
    v, xv = _best(victim, you)
    k, xk = _best(killer, you)
    xv += VICTIM_X
    victim_end = ROW_LEFT + ROW_RIGHT - 20 * prof_.pitch / 11.0
    vword = gap_before(prof, xv + 3, thr) and gap_after(prof, xv + tw - 3, thr) and xv + tw - 3 >= victim_end
    kword = gap_before(prof, xk + 3, thr) and gap_after(prof, xk + tw - 3, thr)
    return out, (v, vword, k, kword)


# ---------------------------------------------------------------- leitura

@dataclass
class Obs:
    t: float
    pos: int                    # 0 = linha de baixo do feed
    names: list[tuple]          # por nome de NAMES: (vítima, ok, quem matou, ok)
    you: tuple                  # (vítima, palavra, quem matou, palavra)


@dataclass
class Line:
    """Uma linha do kill feed vista numa tela, do nascimento até sumir."""
    tile: int
    birth: float
    seen: int                   # em quantos quadros
    obs: list[Obs]
    # recortes da linha em resolução cheia (CROP_OBS), só nas telas reduzidas a menos de NATIVE_MAX_F
    crops: list[np.ndarray] = field(default_factory=list, repr=False, compare=False)
    bar: np.ndarray | None = field(default=None, repr=False, compare=False)    # barra de cima (BAR)
    # live de uma tela só: morte lida sem ninguém antes do nick (``feedocr.FeedText.bare``)
    bare: bool = field(default=False, repr=False, compare=False)
    # live de uma tela só: o texto lido da linha (``feedocr.FeedText``), para o nome do adversário (``oponente``)
    reads: tuple = field(default=(), repr=False, compare=False)
    # de cada recorte: (em qual vez que a linha foi vista, 0 = a 1ª; a hora; a posição). Os
    # tardios (CROP_OBS_LATE) passam das KEEP_OBS observações guardadas: a hora só está aqui
    crop_at: list[tuple[int, float, int]] = field(default_factory=list, repr=False, compare=False)
    # os recortes da segunda metade da linha que durou mais que uma vida (CROP_OBS_AGAIN): (vez, hora, posição, recorte)
    again: list[tuple[int, float, int, np.ndarray]] = field(default_factory=list, repr=False, compare=False)
    # cada recorte também em cores (``COLOR_SCALE`` do tamanho), na ordem de ``crops``; None sem cor
    colors: list = field(default_factory=list, repr=False, compare=False)
    # a segunda leitura dos nomes (``feedalt``): as observações recortadas relidas com os moldes
    # inteiros na escala da live, só nas telas em que eles leem bem mais que os do perfil
    alt: list[Obs] | None = field(default=None, repr=False, compare=False)
    # a regra das cores (``feedcor``) tirou o rótulo da linha (o nome lido era o nick do adversário): no empate do
    # consenso das telas, o voto fraco dela sai da conta (``_by_consensus``)
    color_off: bool = field(default=False, repr=False, compare=False)
    # o lado da linha pela cor das caixinhas (``feedcor``, "lados"): a projeção de (caixinha de quem matou - caixinha
    # da vítima) na direção do nosso time na tela. Perto de +1: kill nossa; de -1: morte nossa; de 0: os dois nomes
    # do mesmo time (o adversário matando o adversário). None sem a cor
    side: float | None = field(default=None, repr=False, compare=False)
    # o mesmo lado, só dos recortes com as duas caixinhas em nomes separados (``feedcor``, "lados_separados"): a
    # vítima de nome curto deixa o molde da vítima casar em cima do nome de quem matou, e o lado sai 0 sem a linha
    # ser do mesmo time (Tryout 5/7 Fortress round 1, "Spiritz.100T -> PD.5F"). None sem recorte assim
    side_apart: float | None = field(default=None, repr=False, compare=False)
    # a tela da linha herdou a régua no fim da passada (``KillFeedSearch._inherit``): a tela do mesmo jogador que deu a
    # régua (-1: a régua é a de dois jogadores, e não se sabe qual). None nas telas que se mediram (``you_owners``)
    lent: int | None = field(default=None, repr=False, compare=False)
    # (0.17.58) a tela da linha é a que mediu a régua de novo (``_Recheck``): (a tela que ela era, desde quando). None nas outras
    swap: tuple[int, float] | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        def flat(o: Obs) -> list:
            vals = [round(float(o.t), 2), o.pos]
            for v, vok, k, kok in o.names:
                vals += [round(float(v), 3), int(vok), round(float(k), 3), int(kok)]
            v, vw, k, kw = o.you
            return vals + [round(float(v), 3), int(vw), round(float(k), 3), int(kw)]

        return {"tela": self.tile, "t": round(float(self.birth), 2), "n": self.seen, "obs": [flat(o) for o in self.obs]}

    @classmethod
    def from_dict(cls, d: dict) -> "Line":
        obs = []
        for vals in d["obs"]:
            names = [(vals[2 + 4 * i], bool(vals[3 + 4 * i]), vals[4 + 4 * i], bool(vals[5 + 4 * i]))
                     for i in range(len(NAMES))]
            y = vals[2 + 4 * len(NAMES):]
            obs.append(Obs(vals[0], vals[1], names, (y[0], bool(y[1]), y[2], bool(y[3]))))
        return cls(d["tela"], d["t"], d["n"], obs)


class _TileFeed:
    """Uma posição de tela na grade: calibra a geometria do feed e rastreia as linhas."""

    def __init__(self, index: int, rect: tuple[int, int, int, int], out: list[Line]):
        self.index, self.rect, self.out = index, rect, out
        self.first = rect               # a primeira caixa (a identidade da tela nas leituras)
        self.buffer: list = []          # (t, roi, x0, y0, nativo) até a geometria sair; None = fim de trecho
        self.found: list[tuple[int, int, int]] = []
        self.width = REF_W
        self.right_lines = 0
        self.geo: tuple[int, float, float] | None = None
        self.geo_rect: tuple | None = None      # a caixa em que a régua foi medida (``regua``) ...
        self.geo_times: list[float] = []        # ... e as horas das linhas que a mediram
        self.profile: int | None = None
        self.prof: Profile | None = None
        self.fit: list[float] | None = None     # nota de cada perfil na escolha
        self.top = 0
        self.active: list[dict] = []
        self.births: list[dict] = []        # as trilhas que nasceram na última vida (``_burst``)
        self.frames = 0
        # (caixa nova, quadros seguidos nela, vale a regra solta?)
        self.moving: tuple[tuple, int, bool] | None = None
        self.moves: list[list] = []                      # [t, x, y, w, h] de cada mudança de lugar
        self.seen = 0                   # quadros em que a caixa da tela foi achada (``follow``)
        self.since = 0                  # ``seen`` na última mudança de lugar (0: desde que apareceu)
        self.loose_moved = False        # já mudou de lugar pela regra solta (``LOOSE_FRAMES``)
        # tela que pisca (``BLINK_*``): quando foi lida pela última vez, quantos quadros seguidos
        # ficou preta também no quadro de depois, e até quando não é olhada de novo
        self.last_t: float | None = None
        self.dark_miss = 0
        self.dark_rest = float("-inf")
        self.dark_rests = 0             # descansos seguidos sem piscar no meio (o próximo é 2x maior)
        # âncora da imagem (``ANCHOR_*``): a barra de cima do HUD e o recorte em que ela foi tirada
        self.anchor: np.ndarray | None = None
        self.anchor_rect: tuple | None = None
        self.box: tuple | None = rect   # a última caixa achada pela grade (``follow``)
        self.ignore: tuple | None = None    # a caixa que a imagem desmentiu
        self.check = 0                  # procuras que ainda faltam depois de uma mudança de lugar
        self.since_check = 0            # quadros lidos desde a última procura
        self.aligned: list[list] = []   # [t, x, y, w, h] de cada vez que a imagem moveu o recorte
        self.pending: tuple | None = None   # o recorte que a âncora pediu, esperando o feed (``FEED_*``)
        self.refused: list[list] = []   # [t, x, y, w, h] de cada pedido da âncora que o feed desmentiu
        # régua emprestada (``BORROW_*``): procuras feitas, a última achada e de onde ela veio
        self.borrow_tries = 0
        self.borrow_last: tuple | None = None
        self.borrowed: list | None = None
        self.inherited: list | None = None      # régua herdada no fim da passada (``KillFeedSearch._inherit``)
        self.read_spans: list[tuple[float, float]] = []     # ... os trechos da live em que ela vale (só eles são lidos) ...
        self.repeats: list[list] = []           # ... e as linhas dela que saíram ([hora, quadros], ``regua.repeated``)
        self.loose_lines: list[list] = []       # [t, y, x] das linhas achadas enquanto não havia régua (``LOOSE_*``)
        # a tela que voltou (``_Recheck``): o trecho em que ela é lida [começo, último quadro], a medida de novo em andamento,
        # a tela que tomou o lugar desta (a régua era de outro jogador) e, na nova, [a tela que ela era, desde quando]
        self.span: list[float] | None = None
        self.again: _Recheck | None = None
        self.gone = False
        self.swap: list | None = None

    def follow(self, rect, t: float = 0.0) -> None:
        """A caixa achada para esta tela neste quadro: se a tela mudou de lugar (``MOVE_*``),
        o recorte passa para a caixa nova. O feed calibrado continua valendo: ele é medido
        dentro da tela, e quem mudou de lugar foi a tela inteira. Antes da medida, logo depois
        de a tela aparecer ou mudar de lugar, vale também a caixa um pouco maior (``LOOSE_FRAMES``),
        decidido no quadro em que a caixa nova aparece. Com a âncora da imagem (``ANCHOR_*``), a
        mudança é conferida nela (``align``), e a caixa que ela desmentiu não move mais o recorte."""
        rect = tuple(int(v) for v in rect)
        self.box = rect
        self.seen += 1
        if self.ignore is not None and _same_box(self.ignore, rect):
            self.moving = None
            return
        same = self.moving is not None and _same_box(self.moving[0], rect)
        loose = self.prof is None and (self.moving[2] if same else
                                       not self.loose_moved and self.seen - self.since <= LOOSE_FRAMES)
        if _shift(self.rect, rect, loose=loose) is None:
            self.moving = None
            return
        if same:
            self.moving = (self.moving[0], self.moving[1] + 1, self.moving[2])
        else:
            self.moving = (rect, 1, loose)
        if self.moving[1] >= MOVE_FRAMES:
            if _shift(self.rect, self.moving[0]) is None:
                # só a regra solta aceitou: a caixa de antes estava errada, e os quadros e as
                # linhas recortados nela (em outra régua) não entram na medida nem na leitura
                self.found, self.right_lines, self.buffer, self.loose_lines = [], 0, [], []
                self.loose_moved = True
            self.rect = self.moving[0]
            self.since = self.seen
            self.moves.append([round(float(t), 2), *self.rect])
            self.moving = None
            self.ignore = None
            if self.anchor is not None:
                self.check = ANCHOR_TRIES

    def align(self, frame: np.ndarray, t: float) -> None:
        """Procura a âncora (``ANCHOR_*``) no quadro e põe o recorte onde a imagem está, se o feed
        confirma (``FEED_*``). Com um pedido esperando o feed, entre as procuras só o feed é olhado."""
        if self.pending is not None and not self.check and self.since_check < ANCHOR_EVERY:
            self._settle(frame, t, self.pending)
            return
        self.since_check = 0
        got = _find_anchor(frame, self.anchor, self.anchor_rect, self.rect)
        if got is None:
            self.check = max(0, self.check - 1)
            return
        dx, dy, sharp = got
        self.check = 0
        ax, ay, aw, ah = self.anchor_rect
        target = (ax + dx, ay + dy, aw, ah)
        H, W = frame.shape[:2]
        if target[0] < 0 or target[1] < 0 or target[0] + aw > W or target[1] + ah > H:
            return
        if max(abs(a - b) for a, b in zip(target, self.rect)) >= ANCHOR_SHIFT:
            self.pending = target
            self._settle(frame, t, target)
            return
        self.pending = None
        if target == self.rect and sharp:
            crop = _anchor_crop(frame, self.rect)
            if crop is not None:
                self.anchor, self.anchor_rect = crop, self.rect

    def _settle(self, frame: np.ndarray, t: float, target) -> None:
        """O pedido da âncora (recorte ``target``) decidido pelo feed neste quadro (``FEED_*``); sem
        linha do feed, continua esperando."""
        say = self._feed_says(frame, target)
        if say is None:
            return
        self.pending = None
        if not say:
            if not self.refused or self.refused[-1][1:] != list(target):
                self.refused.append([round(float(t), 2), *target])
            return
        self.rect = target
        self.moving = None
        self.aligned.append([round(float(t), 2), *target])
        if self.box is not None and not _same_box(self.box, target):
            self.ignore = self.box

    def _feed_fit(self, frame: np.ndarray, rect) -> tuple[bool, float] | None:
        """As linhas do feed no quadro com o recorte ``rect``, contra a régua: (alguma abaixo da linha de
        baixo?, distância média até a linha da régua mais perto); None sem linha (``FEED_*``)."""
        x, y, w, h = (int(v) for v in rect)
        H, W = frame.shape[:2]
        if self.geo is None or x < 0 or y < 0 or x + w > W or y + h > H:
            return None
        got = _roi(frame[y:y + h, x:x + w])
        if got is None:
            return None
        roi, x0, y0 = got[0], got[1], got[2]
        xr, yb, p = self.geo
        # o centro da linha de baixo fica entre yb - 1,75 e yb - 0,75 (``measure``)
        gaps = [cy - (yb - 1.25) for cy, _, x1 in lines(roi, 1.0, x0, y0) if abs(x1 - (xr + 2)) <= FEED_X]
        if not gaps:
            return None
        off = float(np.mean([abs((g + p / 2) % p - p / 2) for g in gaps]))
        return max(gaps) > p / 2 + 1, off

    def _feed_says(self, frame: np.ndarray, target) -> bool | None:
        """O feed confirma o recorte ``target`` (True), o atual (False) ou não diz (None)."""
        now, new = self._feed_fit(frame, self.rect), self._feed_fit(frame, target)
        if now is None or new is None:
            one = new if now is None else now
            if one is None or one[0] or one[1] > FEED_OK:
                return None
            return now is None
        if now[0] != new[0]:
            return now[0]
        return new[1] + FEED_MARGIN < now[1]

    # -- calibração
    def frame(self, t: float, roi: np.ndarray, x0: int, y0: int, width: int,
              native: tuple | None = None) -> None:
        """``native`` = (região do feed em resolução cheia, fator de redução, barra de cima ou
        None[, a região em cores, o fator dela]) para recortar as linhas."""
        self.frames += 1
        if self.prof is not None:
            self._track(t, roi, x0, y0, native)
            return
        self.width = width
        if native is not None:
            # guardado comprimido: são até CAL_MAX_FRAMES quadros da tela cheia (na grade, o
            # recorte sai da própria região lida, que já está guardada: None)
            full, f, bar = native[:3]
            native = (None if full is roi else cv2.imencode(".png", full)[1], f,
                      None if bar is None else cv2.imencode(".png", bar)[1],
                      *_pack_color(*(native[3:5] if len(native) >= 5 else (None, None)), f))
        self.buffer.append((t, roi, x0, y0, native))
        rows = _text_rows(roi, 1.0, x0, y0)             # (uma conta só para as duas listas: ``lines`` e ``LOOSE_*``)
        found = self._moving([r[:3] for r in rows if r[3]])
        self.found += found
        self.right_lines += sum(x1 >= 0.8 * width for _, _, x1 in found)
        if len(self.loose_lines) < LOOSE_KEEP:
            self.loose_lines += [[round(float(t), 2), int(cy), int(x1)] for cy, _, x1, _ in rows if x1 >= 0.8 * width]
        if self.right_lines >= CAL_LINES:
            self.calibrate()
        elif len(self.buffer) > CAL_MAX_FRAMES:
            # buffer cheio: calibra com o que já tem (sem perder os quadros guardados);
            # só descarta os mais antigos se quase não houve feed neles
            if not (self.right_lines >= CAL_MIN_LINES and self.calibrate()):
                self.buffer = self.buffer[-CAL_MAX_FRAMES:]

    def _moving(self, found: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
        """As linhas de texto ``found`` de um quadro que contam para a medida da régua: aqui, todas."""
        return found

    def end_segment(self) -> None:
        if self.prof is None:
            if self.buffer and self.buffer[-1] is not None:
                self.buffer.append(None)
        else:
            self._flush()

    def calibrate(self, final: bool = False) -> bool:
        if self.prof is not None:
            return True
        if final and self.right_lines < CAL_MIN_LINES:
            return False
        geo = measure(self.found, self.width)
        if geo is None:
            return False
        xr, yb = geo
        self.start(xr, yb, self._fit_profile(xr, yb))
        return True

    def start(self, xr: int, yb: float, profile: int) -> None:
        """A régua (borda direita ``xr``, linha de baixo ``yb``) e o perfil do feed desta tela: daqui em
        diante as linhas são seguidas, também nos quadros guardados até aqui."""
        self.profile = profile
        self.prof = profiles()[self.profile]
        self.geo = (xr, yb, self.prof.pitch)
        self.geo_rect = self.rect
        self.geo_times = [ln[0] for ln in self.loose_lines]
        self.top = int(round(yb - 3 * self.prof.pitch - 7))
        buffered, self.buffer, self.found, self.loose_lines = self.buffer, [], [], []
        for item in buffered:
            if item is None:
                self._flush()
                continue
            t, roi, x0, y0, native = item
            if native is not None:
                full, f, bar, color, fc = native
                native = (roi if full is None else cv2.imdecode(full, cv2.IMREAD_GRAYSCALE), f,
                          None if bar is None else cv2.imdecode(bar, cv2.IMREAD_COLOR),
                          None if color is None else cv2.imdecode(color, cv2.IMREAD_COLOR), fc)
            self._track(t, roi, x0, y0, native)

    def _fit_profile(self, xr: int, yb: float) -> int:
        """O perfil cujos moldes dos nomes melhor batem com as linhas de baixo já vistas
        nesta tela. Vários jogadores têm o feed quase no mesmo lugar e a borda medida varia
        2-3 px (depende do ícone no fim da linha): escolher só pela posição é sorte.

        A nota só escolhe entre os perfis da escala da posição (``same_scale``): nas lives
        de junho com o texto do feed menos nítido (notas 0,72-0,78 em vez de 0,85-0,96),
        a nota sozinha escolhia em 3 das 5 telas um perfil de outra escala (passo entre as
        linhas e tamanho dos nomes errados), e os nomes saíam trocados (muito "GMZ")."""
        frames = [b for b in self.buffer if b is not None]
        rows = []
        for t, roi, x0, y0, _ in frames[::max(1, len(frames) // FIT_FRAMES)]:
            a, c = int(round(yb - 6)) - y0, xr - ROW_LEFT - x0
            if a < 0 or c < 0 or a + ROW_H > roi.shape[0] or c + ROW_LEFT + ROW_RIGHT > roi.shape[1]:
                continue
            r = roi[a:a + ROW_H, c:c + ROW_LEFT + ROW_RIGHT].astype(np.float32)
            if ((r - cv2.morphologyEx(r, cv2.MORPH_OPEN, TOPHAT_K))[2:11] > 40).sum() >= ENERGY:
                rows.append(r)
        if len(rows) < FIT_MIN_ROWS:
            self.fit = None
            return nearest_profile(xr, yb)
        self.fit = []
        for p in profiles():
            best = sorted((max(max(_best(r[:, VICTIM_X:], tpl)[0], _best(r[:, :KILLER_X], tpl)[0])
                               for tpl in p.names.values()) for r in rows), reverse=True)
            self.fit.append(round(float(np.mean(best[:max(1, len(best) // 4)])), 3))
        return pick_profile(xr, yb, self.fit)

    # -- rastreio
    def _region(self, roi: np.ndarray, x0: int, y0: int) -> np.ndarray | None:
        xr, yb, _ = self.geo
        a, b = self.top - y0, int(yb) + 8 - y0
        c, d = xr - ROW_LEFT - x0, xr + ROW_RIGHT - x0
        if a < 0 or c < 0 or b > roi.shape[0] or d > roi.shape[1]:
            return None
        return roi[a:b, c:d].astype(np.float32)

    def _row(self, reg: np.ndarray, j: int) -> np.ndarray:
        xr, yb, p = self.geo
        a = int(round(yb - j * p - 6)) - self.top
        return reg[a:a + ROW_H]

    def _band(self, tophat: np.ndarray, j: int, half: int = 0) -> np.ndarray:
        xr, yb, p = self.geo
        c = int(round(yb - j * p)) - self.top
        return tophat[max(0, c - 4 - half):min(tophat.shape[0], c + 5 + half)]

    @staticmethod
    def _sim(core: np.ndarray, big: np.ndarray) -> float:
        if core.std() < 1 or big.std() < 1 or big.shape[0] < core.shape[0]:
            return 0.0
        return float(cv2.matchTemplate(big, core, cv2.TM_CCOEFF_NORMED).max())

    def _crop(self, native: tuple, j: int, x0: int, y0: int) -> np.ndarray:
        """A linha ``j`` em resolução cheia, de CROP_LEFT antes da borda direita do feed até
        CROP_RIGHT depois, com CROP_PAD em volta (sempre do mesmo tamanho na mesma tela: fora
        do quadro fica preto)."""
        full, f = native[0], native[1]
        xr, yb, p = self.geo
        ry, rx = int(round(yb - j * p - 6)) - y0 - CROP_PAD, xr - CROP_LEFT - x0 - CROP_PAD
        h = int(round((ROW_H + 2 * CROP_PAD) / f))
        w = int(round((CROP_LEFT + CROP_RIGHT + 2 * CROP_PAD) / f))
        a, c = int(round(ry / f)), int(round(rx / f))
        out = np.zeros((h, w), np.uint8)
        a0, c0 = max(0, a), max(0, c)
        a1, c1 = min(full.shape[0], a + h), min(full.shape[1], c + w)
        if a1 > a0 and c1 > c0:
            out[a0 - a:a1 - a, c0 - c:c1 - c] = full[a0:a1, c0:c1]
        return out

    def _crop_color(self, native: tuple, j: int, x0: int, y0: int, shape: tuple) -> np.ndarray | None:
        """O mesmo recorte de ``_crop`` (que saiu do tamanho ``shape``), da região em cores, com
        ``color_shape(shape)``; None sem a região em cores."""
        if len(native) < 5 or native[3] is None:
            return None
        src, fc = native[3], native[4]
        xr, yb, p = self.geo
        ry, rx = int(round(yb - j * p - 6)) - y0 - CROP_PAD, xr - CROP_LEFT - x0 - CROP_PAD
        h = max(1, int(round((ROW_H + 2 * CROP_PAD) / fc)))
        w = max(1, int(round((CROP_LEFT + CROP_RIGHT + 2 * CROP_PAD) / fc)))
        a, c = int(round(ry / fc)), int(round(rx / fc))
        out = np.zeros((h, w, 3), np.uint8)
        a0, c0 = max(0, a), max(0, c)
        a1, c1 = min(src.shape[0], a + h), min(src.shape[1], c + w)
        if a1 > a0 and c1 > c0:
            out[a0 - a:a1 - a, c0 - c:c1 - c] = src[a0:a1, c0:c1]
        want = color_shape(shape)
        if out.shape[:2] != want:
            out = cv2.resize(out, (want[1], want[0]), interpolation=cv2.INTER_AREA)
        return out

    def _track(self, t: float, roi: np.ndarray, x0: int, y0: int, native: tuple | None = None) -> None:
        reg = self._region(roi, x0, y0)
        if reg is None:
            return
        tophat = reg - cv2.morphologyEx(reg, cv2.MORPH_OPEN, TOPHAT_K)
        rows = []
        for j in range(4):
            r = self._row(reg, j)
            core = self._band(tophat, j)
            if r.shape[0] == ROW_H and core.shape[0] == 9 and (core > 40).sum() >= ENERGY:
                rows.append((j, r, core, self._band(tophat, j, 2)))
        pairs = []
        for a, (j, r, core, big) in enumerate(rows):
            for i, e in enumerate(self.active):
                if e["pos"] > j:
                    continue
                v = max(self._sim(core, e["big"]), self._sim(e["core"], big))
                if v >= SAME_LINE:
                    pairs.append((v, a, i))
        pairs.sort(reverse=True)
        used_r, used_e = set(), set()
        climbed: dict[float, set[int]] = {}     # quadro de antes -> quanto subiu quem foi seguido dele até este (PILE_SIM)

        def follow(a: int, i: int) -> None:
            """A linha da fileira ``rows[a]`` é a trilha ``self.active[i]``."""
            used_r.add(a)
            used_e.add(i)
            j, r, core, big = rows[a]
            e = self.active[i]
            climbed.setdefault(e["last"], set()).add(j - e["pos"])
            e.update(core=core, big=big, pos=j, last=t)
            n = e["seen"]                # a linha já foi vista n vezes: esta é a de índice n
            e["seen"] += 1
            # (os recortes tardios só na tela cheia: na grade o recorte é a própria tela reduzida)
            if native is not None and (n in CROP_OBS or (n in CROP_OBS_LATE and native[1] < NATIVE_MAX_F)):
                crop = self._crop(native, j, x0, y0)
                e["crops"].append(crop)
                e["colors"].append(self._crop_color(native, j, x0, y0, crop.shape))
                e["at"].append((n, t, j))
                if n == CROP_OBS[-1] and native[2] is not None:
                    e["bar"] = native[2]
            if native is not None and n in CROP_OBS_AGAIN:
                e.setdefault("again", []).append((n, t, j, self._crop(native, j, x0, y0)))
            if len(e["obs"]) < KEEP_OBS:
                e["obs"].append((t, j, r.copy()))

        for v, a, i in pairs:
            if a not in used_r and i not in used_e:
                follow(a, i)
        for i, e in enumerate(self.active):
            up = climbed.get(e["last"], ())
            if e.get("burst") and i not in used_e and len(up) == 1 and t - e["birth"] <= FEED_LIFE_S:
                for a, (j, r, core, big) in enumerate(rows):
                    if j == e["pos"] + min(up) and a not in used_r and max(
                            self._sim(core, e["big"]), self._sim(e["core"], big)) >= PILE_SIM:
                        follow(a, i)
                        break
        for a, (j, r, core, big) in enumerate(rows):
            if a not in used_r and j <= 1:
                self.active.append({"birth": t, "pos": j, "core": core, "big": big, "last": t, "seen": 1,
                                    "obs": [(t, j, r.copy())], "crops": [], "at": [], "colors": []})
                self.births.append(self.active[-1])
        self.births = [e for e in self.births if t - e["birth"] <= BURST_EMPTY_S]
        for a, (j, r, core, big) in enumerate(rows):
            if a not in used_r and j == 2 and (birth := self._burst(t)) is not None:
                self.active.append({"birth": birth, "burst": True, "pos": j, "core": core, "big": big, "last": t, "seen": 1,
                                    "obs": [(t, j, r.copy())], "crops": [], "at": [], "colors": []})
                self.births.append(self.active[-1])
        keep = []
        for e in self.active:
            if t - e["last"] <= MAX_GAP_S:
                keep.append(e)
            else:
                self._done(e)
        self.active = keep

    def _burst(self, t: float) -> float | None:
        """A hora em que nasceram as três linhas que entraram juntas no feed vazio (a da mais velha das duas de baixo), com
        uma linha na fileira 2 que ninguém segue; None se não é isso (BURST_S). A trilha que não vira linha (``_done``) não é
        outra linha do feed (0.17.58)."""
        low = [e for e in self.active if e["last"] == t and e["pos"] < 2]
        if {e["pos"] for e in low} != {0, 1} or any(t - e["birth"] > BURST_S for e in low):
            return None
        if any(self._is_line(e) and all(e is not x for x in low) for e in self.births):
            return None
        return min(e["birth"] for e in low)

    def _flush(self) -> None:
        for e in self.active:
            self._done(e)
        self.active = []

    @staticmethod
    def _is_line(e: dict) -> bool:
        """A trilha foi vista vezes bastantes para ser uma linha do feed (MIN_OBS; a do estouro, BURST_MIN_OBS)."""
        return e["seen"] >= (BURST_MIN_OBS if e.get("burst") else MIN_OBS)

    def _done(self, e: dict) -> None:
        if not self._is_line(e):
            return
        obs = []
        for t, j, r in e["obs"]:
            names, you = obs_scores(r, self.prof)
            obs.append(Obs(t, j, names, you))
        self.out.append(Line(self.index, e["birth"], e["seen"], obs, e["crops"], e.get("bar"), crop_at=e["at"],
                             colors=e["colors"], again=e.get("again", [])))

    def info(self) -> dict:
        x, y, w, h = self.first
        out = {"tela": self.index, "retangulo": [int(x), int(y), int(w), int(h)],
               "geometria": None if self.geo is None else [self.geo[0], round(self.geo[1], 2), self.geo[2]],
               "perfil": self.profile, "ajuste": self.fit, "quadros": self.frames}
        if self.moves:
            out["mudou_de_lugar"] = self.moves
        if self.aligned:
            out["pela_imagem"] = self.aligned
        if self.refused:
            out["ancora_recusada"] = self.refused
        if self.borrowed is not None:
            out["regua_de"] = self.borrowed
        if self.swap is not None:
            out["regua_de_novo"] = self.swap
        if self.inherited is not None:
            out["regua_herdada"] = self.inherited
            out["regua_trechos"] = [[round(float(a), 2), round(float(b), 2)] for a, b in self.read_spans]
            if self.repeats:
                out["linhas_repetidas"] = self.repeats
        return out


class _Recheck(_TileFeed):
    """(0.17.58) A tela ``feed``, já medida, que voltou na hora ``back``: mede a régua de novo com os quadros desde a volta,
    sem mexer na leitura dela. ``same`` quando a régua é a mesma: nada muda. Com CAL_LINES linhas (ou CAL_MIN_LINES, se o trecho
    acabou) de outra régua, ela fica pronta (``prof``), com as linhas desde a volta (``out``) lidas nela. ``before``: a volta
    anterior, que acabou com poucas linhas para dizer (a tela que some e volta entre dois rounds)."""

    def __init__(self, feed: _TileFeed, back: float, before: _Recheck | None = None):
        super().__init__(-1, feed.rect, [])
        self.old, self.back, self.before, self.asked = feed.geo, back, before, 0
        self.same = self.other = False
        self.still: list[list] = []         # as linhas de texto de agora: [onde, quantos quadros, há quantos não é vista, as contadas]

    def _moving(self, found: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
        """Só as linhas que podem ser do feed: a parada no mesmo lugar por mais de MEASURE_CAP quadros é texto do menu, do lobby ou da
        live congelada, e sai também dos quadros de antes. A tela volta entre dois mapas com o jogador no menu, e em 40 s o texto
        dele já dava CAL_LINES linhas de uma régua que não existe (visto no vídeo do Liquid 11/3, no começo do Kafe)."""
        out, now = [], []
        for row in found:
            was = next((e for e in self.still if all(abs(a - b) <= 1 for a, b in zip(e[0], row))), None)
            if was is not None:
                self.still.remove(was)
            n, counted = (was[1] + 1, was[3]) if was is not None else (1, [])
            if n <= MEASURE_CAP:
                out.append(row)
                counted.append(row)
            for r in counted if n > MEASURE_CAP else ():
                self.found.remove(r)
                self.right_lines -= r[2] >= 0.8 * self.width
            now.append([row, n, 0, counted if n <= MEASURE_CAP else []])
        self.still = now + [[row, n, lost + 1, counted] for row, n, lost, counted in self.still if lost < STILL_GAP]
        return out

    def fits(self, geo) -> int:
        """Quantas das linhas achadas caem na régua ``geo``: a borda na dela, ou antes do ícone de operador (``regua.LINE_ICON``),
        que nem sempre é achado, e a altura numa das 4 fileiras."""
        from .regua import LINE_ICON

        xr, yb, p = geo
        # (o centro da linha de baixo fica entre yb - 1,75 e yb - 0,75: ``measure``)
        gaps = [yb - 1.25 - cy for cy, _, x1 in self.found if x1 >= 0.8 * self.width
                and min(abs(x1 - 2 - xr), abs(x1 - 2 - xr + LINE_ICON * p)) <= SWAP_X]
        return sum(-p / 2 <= g < 3.5 * p and abs((g + p / 2) % p - p / 2) <= FEED_OK for g in gaps)

    def compare(self) -> None:
        """A régua medida agora é a que a tela tem (``same``)? Também se a maior parte das linhas cai nela: com poucas linhas a
        medida sai até 13 px para dentro, na borda de antes do ícone de operador (Packer 5/24: 555 em vez de 568, com 30 linhas). É
        outra (``other``) com pelo menos o dobro das linhas na nova. Sem saber com CAL_LINES, fica a que ela tem."""
        self.asked, geo = self.right_lines, measure(self.found, self.width)
        now = self.fits(self.old)
        self.same = (geo is None or 2 * now > self.right_lines
                     or (abs(geo[0] - self.old[0]) <= SWAP_X and abs(geo[1] - self.old[1]) <= SWAP_Y))
        self.other = not self.same and max(self.fits((*geo, q.pitch)) for q in profiles()) >= SWAP_LEAD * max(now, 1)
        self.same = self.same or (not self.other and self.right_lines >= CAL_LINES)

    def calibrate(self, final: bool = False) -> bool:
        if self.prof is None and self.right_lines >= CAL_MIN_LINES:
            self.compare()
        return self.other and super().calibrate(final)

    def earlier(self) -> list[_Recheck]:
        """As voltas anteriores (``before``) que esta régua lê melhor que a de antes, já lidas nela: a troca foi antes delas."""
        out, b = [], self.before
        while b is not None:
            if b.right_lines:
                if b.fits(self.geo) <= b.fits(b.old):
                    break
                b.start(self.geo[0], self.geo[1], self.profile)
                b._flush()
                out.append(b)
            b = b.before
        return out


def _edges(old, new) -> tuple[int, int, int, int]:
    """Quanto cada borda andou de ``old`` para ``new``: esquerda, direita, cima, baixo."""
    x, y, w, h = old
    X, Y, W, H = new
    return X - x, X + W - x - w, Y - y, Y + H - y - h


def _shift(old, new, loose: bool = False) -> tuple[int, int] | None:
    """(dx, dy) se a caixa ``new`` é a ``old`` inteira em outro lugar: 16:9, as quatro bordas
    andando juntas (até MOVE_SKEW px de diferença) e por pelo menos MOVE_MIN px; None se não.
    ``loose`` (a tela ainda sem o feed medido, ``LOOSE_FRAMES``): também a caixa um pouco maior."""
    _, _, W, H = new
    if H <= 0 or abs(W / H - ASPECT) > ASPECT_TOL * ASPECT:
        return None
    dl, dr, dt, db = _edges(old, new)
    if abs(dl - dr) <= MOVE_SKEW and abs(dt - db) <= MOVE_SKEW:
        return (dl, dt) if max(abs(dl), abs(dt)) >= MOVE_MIN else None
    if not loose or W < old[2] - MOVE_SKEW or H < old[3] - MOVE_SKEW:
        return None
    moved = False
    for a, b in ((dl, dr), (dt, db)):
        if abs(a + b) / 2 < MOVE_MIN:
            # esse lado não andou: cada borda fica no lugar
            if max(abs(a), abs(b)) > MOVE_SKEW:
                return None
            continue
        # esse lado andou: as duas bordas, na mesma direção, e o tamanho mudando no máximo metade
        # do que elas andaram (uma borda só andando é a caixa crescendo ou encolhendo)
        near = min(abs(a), abs(b))
        if a * b <= 0 or near < MOVE_MIN or abs(a - b) > min(MOVE_SIZE, near / 2):
            return None
        moved = True
    return (dl, dt) if moved else None


# Letras grandes que a live escreve por cima da grade (o nome de cada jogador) penduradas na borda
# de uma tela deixam a caixa achada mais alta (ou mais larga) que 16:9, e a tela nunca era lida:
# na grade de 4 telas do 5F 6/3, M80 6/21 e CAG 6/28, o "SPT" embaixo da tela de baixo à direita
# (caixa 836x496, a tela é 836x468); no 5F 10/28 mapa 3, as duas telas de baixo. Fileira ou
# coluna da borda com menos de OVERLAY_DIM clara (acima de OVERLAY_DARK) é letra, não tela.
OVERLAY_DIM = 0.5
OVERLAY_DARK = 28                 # o preto do fundo da grade (``layout.DARK``)


def _trim_overlay(rect, frame) -> tuple[int, int, int, int] | None:
    """A caixa fora de 16:9 sem as fileiras e colunas das bordas que são quase só fundo preto
    (as letras da live), se o que sobra é 16:9; None se não (nem o quadro)."""
    if frame is None:
        return None
    x, y, w, h = (max(0, int(v)) for v in rect)
    tile = frame[y:y + h, x:x + w]
    if tile.size == 0:
        return None
    gray = cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY) if tile.ndim == 3 else tile
    bright = gray > OVERLAY_DARK
    rows, cols = bright.mean(axis=1), bright.mean(axis=0)
    top, bot, left, right = 0, len(rows), 0, len(cols)
    while top < bot and rows[top] < OVERLAY_DIM:
        top += 1
    while bot > top and rows[bot - 1] < OVERLAY_DIM:
        bot -= 1
    while left < right and cols[left] < OVERLAY_DIM:
        left += 1
    while right > left and cols[right - 1] < OVERLAY_DIM:
        right -= 1
    W, H = right - left, bot - top
    if H <= 0 or (W, H) == (tile.shape[1], tile.shape[0]) or abs(W / H - ASPECT) > ASPECT_TOL * ASPECT:
        return None
    return x + left, y + top, W, H


def _same_box(a, b) -> bool:
    return max(abs(d) for d in _edges(a, b)) <= MOVE_SKEW


def _anchor_spot(rect) -> tuple[int, int, int, int]:
    """A barra de cima do HUD (``ANCHOR_BOX``) na tela ``rect``: (x0, y0, x1, y1) no quadro."""
    x, y, w, h = (int(v) for v in rect)
    return (x + int(ANCHOR_BOX[0] * w), y + int(ANCHOR_BOX[2] * h),
            x + int(ANCHOR_BOX[1] * w), y + int(ANCHOR_BOX[3] * h))


def _gray_part(frame: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> tuple[np.ndarray | None, int, int]:
    """O pedaço do quadro (cortado na borda dele), em cinza, e o canto em que ele começa."""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0:
        return None, x0, y0
    part = frame[y0:y1, x0:x1]
    if part.ndim == 3:
        part = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY)
    return part.astype(np.float32), x0, y0


def _anchor_crop(frame: np.ndarray, rect) -> np.ndarray | None:
    """A âncora da tela ``rect`` neste quadro (``ANCHOR_*``); None se ela sai do quadro ou é lisa
    demais (tela preta)."""
    x0, y0, x1, y1 = _anchor_spot(rect)
    crop, _, _ = _gray_part(frame, x0, y0, x1, y1)
    if crop is None or crop.shape != (y1 - y0, x1 - x0) or crop.std() < ANCHOR_STD:
        return None
    return crop


def _find_anchor(frame: np.ndarray, anchor: np.ndarray, arect, rect) -> tuple[int, int, bool] | None:
    """Quanto a imagem andou desde o recorte da âncora ``arect`` (dx, dy) e se a nota passa de
    ANCHOR_RENEW, procurando até ANCHOR_R px em volta do lugar dela no recorte ``rect``; None se não
    achada com nota e folga (``ANCHOR_*``)."""
    x0, y0, x1, y1 = _anchor_spot(arect)
    px, py = int(rect[0]) - int(arect[0]), int(rect[1]) - int(arect[1])
    win, wx, wy = _gray_part(frame, x0 + px - ANCHOR_R, y0 + py - ANCHOR_R, x1 + px + ANCHOR_R, y1 + py + ANCHOR_R)
    if win is None or win.shape[0] < anchor.shape[0] or win.shape[1] < anchor.shape[1]:
        return None
    res = np.nan_to_num(cv2.matchTemplate(win, anchor, cv2.TM_CCOEFF_NORMED), nan=-1.0)
    _, best, _, (lx, ly) = cv2.minMaxLoc(res)
    if best < ANCHOR_MIN:
        return None
    res[max(0, ly - 3):ly + 4, max(0, lx - 3):lx + 4] = -1.0
    if best - float(res.max()) < ANCHOR_GAP:
        return None
    return wx + lx - x0, wy + ly - y0, best >= ANCHOR_RENEW


def _find_scaled(frame: np.ndarray, anchor: np.ndarray, arect, rect) -> tuple[float, int, int] | None:
    """A âncora tirada na tela ``arect`` procurada na tela ``rect`` (de outro tamanho), com ela
    reduzida ou ampliada à escala de ``arect``: (nota, dx, dy) do lugar da âncora (em px da escala de
    ``arect``), com folga ANCHOR_GAP para o melhor lugar a 4 px ou mais dali; None se não."""
    _, _, aw, ah = (int(v) for v in arect)
    nx, ny, nw, nh = (int(v) for v in rect)
    s = aw / nw
    ax0, ay0, _, _ = _anchor_spot((0, 0, aw, ah))
    th, tw = anchor.shape
    rows = int(np.ceil((ay0 + th + ANCHOR_R) / s)) + 1
    part, _, _ = _gray_part(frame, nx, ny, nx + nw, ny + min(nh, rows))
    if part is None:
        return None
    big = cv2.resize(part, (max(1, int(round(part.shape[1] * s))), max(1, int(round(part.shape[0] * s)))),
                     interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    wx, wy = max(0, ax0 - ANCHOR_R), max(0, ay0 - ANCHOR_R)
    win = big[wy:ay0 + th + ANCHOR_R, wx:ax0 + tw + ANCHOR_R]
    if win.shape[0] < th or win.shape[1] < tw:
        return None
    res = np.nan_to_num(cv2.matchTemplate(win, anchor, cv2.TM_CCOEFF_NORMED), nan=-1.0)
    _, best, _, (lx, ly) = cv2.minMaxLoc(res)
    res[max(0, ly - 3):ly + 4, max(0, lx - 3):lx + 4] = -1.0
    if best - float(res.max()) < ANCHOR_GAP:
        return None
    return float(best), wx + lx - ax0, wy + ly - ay0


def _borrow_fits(yb: float, new: float, old_rect, rect) -> bool:
    """A linha de baixo ``new``, que a âncora deu para a tela ``rect``, está onde a conta da caixa diz (``BORROW_OFF``): na
    escala de leitura ela só sai do lugar (``yb``, na tela ``old_rect``) pelo topo que falta em cada caixa."""
    lost, gone = (max(0.0, w / ASPECT - h) * REF_W / w for _, _, w, h in (old_rect, rect))
    return yb - gone - BORROW_OFF <= new <= yb + lost + BORROW_OFF or abs(new - (yb + lost - gone)) <= BORROW_FULL


def _iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    return inter / float(aw * ah + bw * bh - inter or 1)


def _shade(frame: np.ndarray, rect) -> float:
    """Média (0-255) da tela ``rect`` no quadro, de 1 pixel a cada ``BLINK_STEP``."""
    x, y, w, h = (int(v) for v in rect)
    part = frame[max(0, y):y + h:BLINK_STEP, max(0, x):x + w:BLINK_STEP]
    return float(part.mean()) if part.size else 0.0


def _cover(a, b) -> float:
    """Fração de ``a`` coberta por ``b``."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    return ix * iy / float(aw * ah or 1)


class _Blink:
    """O quadro BLINK_S depois de cada quadro lido de um trecho (tela que pisca, ``BLINK_*``), por um
    segundo leitor do vídeo aberto na primeira vez que precisa e fechado quando fica sem uso."""

    def __init__(self, path, max_height: int, end: float):
        self.path, self.max_height, self.end = path, max_height, end
        self.frames = None              # o gerador do segundo leitor
        self.cur: tuple[float, np.ndarray] | None = None
        self.used = float("-inf")       # o último quadro (do trecho) em que foi pedido
        self.opened = 0

    def at(self, t: float) -> np.ndarray | None:
        """O quadro de ``t`` + BLINK_S (None se o vídeo acabou)."""
        from .video import iter_frames

        want = t + BLINK_S
        self.used = t
        if self.cur is not None and abs(self.cur[0] - want) < 1e-3:
            return self.cur[1]
        if self.frames is None or self.cur is None or self.cur[0] > want or want - self.cur[0] > BLINK_SKIP_S:
            self.close()
            self.frames = iter_frames(self.path, FPS, start=want, end=self.end + BLINK_S,
                                      max_height=self.max_height)
            self.opened += 1
        for tt, frame in self.frames:
            self.cur = (tt, frame)
            if tt >= want - 1e-3:
                return frame if abs(tt - want) < 1e-3 else None
        self.close()
        return None

    def idle(self, t: float) -> None:
        if self.frames is not None and t - self.used > BLINK_IDLE_S:
            self.close()

    def close(self) -> None:
        if self.frames is not None:
            self.frames.close()
        self.frames, self.cur = None, None


class KillFeedSearch:
    """Lê o kill feed dentro dos mapas, a 2 quadros por segundo."""

    def __init__(self, path, *, max_height: int, make_tracker, log=print, on_progress=None,
                 tail_s: float = 0.0, tail_end: float | None = None, tab=None, tab_tail_s: float = 0.0,
                 replay=None, cards=None, grid_replay=None, bombs=None, picks=None, grid_tail_s: float = 0.0,
                 box=None, grid_tab=None):
        self.path, self.max_height = path, max_height
        self.make_tracker = make_tracker
        self.log, self.on_progress = log, on_progress
        # cada trecho continua por ``tail_s`` depois do fim numa live de uma tela só, e por ``grid_tail_s`` na grade
        # (``_frames``)
        self.tail_s, self.grid_tail_s, self.tail_end = tail_s, grid_tail_s, tail_end
        # quem olha o TAB em cada quadro de tela cheia (``tabkd.TabWatcher``; None = ninguém), e por
        # quanto tempo depois do fim de cada trecho só ele olha (``_tab_frames``)
        self.tab, self.tab_tail_s = tab, tab_tail_s
        # quem olha o replay do fim de cada round nos mesmos quadros (``replaycard.ReplayWatcher``;
        # None = ninguém): o nome de quem desativou
        self.replay = replay
        # o mesmo nas telas da grade (``replaycard.GridReplayWatcher``; None = ninguém), só depois do
        # banner dos rounds candidatos; o do último round de cada trecho sai dos quadros a mais de
        # ``_replay_tail``, que só ele olha
        self.grid_replay = grid_replay
        # quem lê o nick do card da direita na escolha de operador de cada tela da grade
        # (``donocard.CardWatcher``; None = ninguém), e os quadros em que cada tela foi lida
        # (``donocard.Presence``): o dono de cada tela, verificado em cada trecho da grade
        self.cards = cards
        # quem lê a bomb do round em todas as telas, a cheia também (``bombsite.BombWatcher``; None = ninguém)
        self.bombs = bombs
        # ... e os personagens do nosso time: na defesa, nos quadros em que ela mostra a faixa da bomb; no ataque, na barra
        # de cima com a fase de ação já começada
        # (``personagens.PickWatcher``; None = ninguém)
        self.picks = picks
        # quem grava os momentos que importam (``caixapreta.Recorder``; None = ninguém): só olha, nada daqui usa o que
        # ele grava
        self.box = box
        # quem guarda o TAB aberto numa tela da grade (``tabgrade.GridTabWatcher``; None = ninguém), para o nick do
        # adversário: também só olha
        self.grid_tab = grid_tab
        self.presence = None
        if cards is not None:
            from .donocard import Presence

            self.presence = Presence()
        self.feeds: list[_TileFeed] = []
        self.lines: list[Line] = []
        # tela que pisca (``BLINK_*``): quadros de cada tela lidos no quadro de depois, e quantas vezes
        # o segundo leitor do vídeo foi aberto
        self.blinks: dict[int, int] = {}
        self.blink_opened = 0
        self._blink: _Blink | None = None
        self.seconds = 0.0
        self.video_s = 0.0
        self.frame_w = 0
        self.fixed = False              # a tela marcada à mão (não muda de lugar: sem âncora)
        self.quick_grids: list[float] = []  # quando a grade nova foi vista num quadro só (``layout.QUICK_*``)
        self.false_full = 0             # "telas cheias" falsas trocadas pela grade do quadro (``layout.GRID_*``)
        self.inherit_s = 0.0            # tempo da régua herdada (``_inherit``)
        self.objective = ObjectiveTracker()
        # os 10 ícones da barra de cima de cada tela (``icones``, gravados a partir da 0.17.39; ``_icon_rules``)
        self.icons = IconWatcher()
        # o relógio do round em cada tela (``relogio``, gravado a partir da 0.17.53)
        self.clock = ClockWatcher()

    def _feed(self, rect, t: float = 0.0, frame=None) -> _TileFeed | None:
        """A tela (posição na grade) dessa caixa. A caixa achada no quadro varia uns
        pixels (e às vezes perde o topo escuro); o recorte é sempre o da primeira caixa
        16:9 da tela, senão a linha do feed muda de lugar dentro do recorte. Só quando a
        tela inteira muda de lugar (``_TileFeed.follow``) o recorte vai junto. Caixa fora
        de 16:9 com letras da live na borda: vale a tela sem as letras (``_trim_overlay``,
        no quadro ``frame``); a caixa que já era 16:9 não muda."""
        best = max((f for f in self.feeds if not f.gone), key=lambda f: _iou(f.rect, rect), default=None)
        if best is not None and _iou(best.rect, rect) >= 0.8 and self._reopened(best, t):
            best.gone, best = True, None
        if best is not None and _iou(best.rect, rect) >= 0.8:
            best.follow(rect, t)
            return best
        x, y, w, h = rect
        if h <= 0 or abs(w / h - ASPECT) > ASPECT_TOL * ASPECT:
            rect = _trim_overlay(rect, frame)
            if rect is None:
                return None
            best = max((f for f in self.feeds if not f.gone), key=lambda f: _iou(f.rect, rect), default=None)
            if best is not None and _iou(best.rect, rect) >= 0.8:
                if not self._reopened(best, t):
                    return best
                best.gone = True
        feed = _TileFeed(len(self.feeds), rect, self.lines)
        self.feeds.append(feed)
        return feed

    def _frames(self, segments: list[tuple[float, float]], n: int):
        """Os quadros do trecho ``n`` e mais os segundos seguintes, ``tail_s`` numa live de uma tela só (pelo
        que já foi lido) e ``grid_tail_s`` na grade: a linha do último kill do round nasce junto com o banner ou
        logo depois (``END_PAD_SINGLE_S``, ``LATE_NEW_S``), e no fim do trecho (o último round do mapa) esse pedaço
        ficava sem ler. O rastreio CONTINUA nesses quadros, com as linhas que já estavam na tela:
        ler o pedaço numa passada à parte fazia cada uma delas "nascer" de novo, com a hora do
        nascimento errada e o risco de a mesma kill contar duas vezes."""
        from .video import iter_frames

        lo, hi = segments[n]
        last = None
        for t, frame in iter_frames(self.path, FPS, start=lo, end=hi, max_height=self.max_height):
            last = t
            yield t, frame
        tail = self.tail_s if single_screen([f.info() for f in self.feeds], self.frame_w) else self.grid_tail_s
        if tail <= 0:
            return
        stop = hi + tail
        if self.tail_end is not None:
            stop = min(stop, self.tail_end)
        if n + 1 < len(segments):
            stop = min(stop, segments[n + 1][0])
        if stop <= hi:
            return
        for t, frame in iter_frames(self.path, FPS, start=hi, end=stop, max_height=self.max_height):
            if last is None or t > last + 1e-3:        # (o quadro do fim do trecho não entra duas vezes)
                yield t, frame

    def _full_screen(self) -> _TileFeed | None:
        """A tela cheia (da largura do quadro) com mais quadros lidos; None se não há."""
        full = [f for f in self.feeds if self.frame_w and f.rect[2] >= FULL_SCREEN_W * self.frame_w]
        return max(full, key=lambda f: f.frames, default=None)

    def _tab_frames(self, segments: list[tuple[float, float]], n: int, last: float | None):
        """Live de uma tela só com alguém olhando o TAB (``tab``) ou o replay (``replay``): os
        quadros dos ``tab_tail_s`` segundos depois do último quadro lido do trecho ``n``
        (``last``), só para eles. O TAB e o replay do último round do mapa vêm depois do banner,
        quando o trecho já acabou; esses quadros não vão para o kill feed (as linhas dele depois do
        fim do round não contam)."""
        from .video import iter_frames

        if (self.tab is None and self.replay is None) or self.tab_tail_s <= 0 or last is None:
            return
        if not single_screen([f.info() for f in self.feeds], self.frame_w):
            return
        stop = segments[n][1] + self.tab_tail_s
        if self.tail_end is not None:
            stop = min(stop, self.tail_end)
        if n + 1 < len(segments):
            stop = min(stop, segments[n + 1][0])
        if stop <= last:
            return
        for t, frame in iter_frames(self.path, FPS, start=last, end=stop, max_height=self.max_height):
            if t > last + 1e-3:
                yield t, frame

    def _replay_tail(self, segments: list[tuple[float, float]], n: int, last: float | None):
        """Live em grade com alguém olhando o replay (``grid_replay``): os quadros depois do último
        quadro lido do trecho ``n`` (``last``) até o fim da janela do replay do banner candidato que
        passa do fim do trecho (o último round do trecho: a janela dele acaba ``END_PAD_S`` depois do
        banner; nos outros rounds o replay cai no trecho, que junta as janelas vizinhas). Sem esse
        candidato, nenhum quadro a mais (a live sem candidato fica com a velocidade de antes). Esses
        quadros não vão para o kill feed nem para mais ninguém."""
        from .video import iter_frames

        watcher = self.grid_replay
        if watcher is None or last is None or not watcher.candidates:
            return
        if single_screen([f.info() for f in self.feeds], self.frame_w):
            return
        stop = watcher.tail_until(segments[n][1])
        if stop is None:
            return
        if self.tail_end is not None:
            stop = min(stop, self.tail_end)
        if n + 1 < len(segments):
            stop = min(stop, segments[n + 1][0])
        if stop <= last:
            return
        for t, frame in iter_frames(self.path, FPS, start=last, end=stop, max_height=self.max_height):
            if t > last + 1e-3:
                yield t, frame

    def _full(self, rect) -> bool:
        """Caixa da largura do quadro (tela cheia)."""
        return bool(self.frame_w) and rect[2] >= FULL_SCREEN_W * self.frame_w

    def _in_focus(self, feed: _TileFeed) -> bool:
        """A tela em foco no Discord (``layout.FOCUS_W``) de uma live em grade: maior que as da grade e menor que o quadro."""
        return (not self.fixed and not self._full(feed.rect) and REF_W / feed.rect[2] < NATIVE_MAX_F
                and any(REF_W / f.rect[2] >= NATIVE_MAX_F for f in self.feeds))

    def _reopened(self, feed: _TileFeed, t: float) -> bool:
        """(0.17.60) A tela em foco que abriu de novo depois de a grade voltar: na mesma caixa, o jogador pode ser outro, e a régua
        é do jogador. Vira outra tela, que se mede ou herda a régua (``_inherit``) pelo que passa nela."""
        return (feed.last_t is not None and self._in_focus(feed)
                and any(f.last_t is not None and feed.last_t < f.last_t < t and REF_W / f.rect[2] >= NATIVE_MAX_F for f in self.feeds))

    def _read_tile(self, feed: _TileFeed, t: float, frame: np.ndarray) -> None:
        """Lê a tela ``feed`` no quadro: objetivo, card do dono e as linhas do kill feed. Na grade,
        com o feed medido, o recorte antes vai para onde a imagem está (``ANCHOR_*``)."""
        anchored = feed.prof is not None and not self.fixed and not self._full(feed.rect)
        if anchored and feed.anchor is not None:
            feed.since_check += 1
            if feed.check or feed.pending is not None or feed.since_check >= ANCHOR_EVERY:
                feed.align(frame, t)
        x, y, w, h = feed.rect
        tile = frame[y:y + h, x:x + w]
        self.objective.tile(feed.index, t, tile)
        bar = self.icons.look(t, tile, feed.index)
        if bar is not None and self.picks is not None:
            self.picks.action.look(t, *bar, feed.index)
        if bar is not None:
            self.clock.look(t, tile, bar[1], feed.index)
        if self.cards is not None:
            self.cards.look(t, tile, feed.index, self.frame_w)
        if self.grid_replay is not None and not self._full(feed.rect):
            self.grid_replay.look(t, tile, feed.index)
        if self.bombs is not None:
            choosing = self.bombs.look(t, tile, feed.index)
            if self.picks is not None:
                (self.picks.look if choosing else self.picks.nicks)(t, tile, feed.index)
        got = _roi(tile)
        if got is None:
            return
        roi, x0, y0, f, full = got
        # recorte de cada linha: em resolução cheia na tela cheia (com a barra de cima); na grade,
        # da própria região lida (do mesmo tamanho em toda tela); e em cores, da região em resolução
        # cheia (``COLOR_SCALE``)
        color = roi_color(tile)
        # (0.17.60) na tela em foco também: o recorte dela do tamanho dos outros é o que a rede lê
        native = (full, f, bar_crop(tile), color, f) if f < NATIVE_MAX_F and not self._in_focus(feed) else (roi, 1.0, None, color, f)
        measured = feed.prof is not None
        if measured and not self.fixed and feed.inherited is None and not self._full(feed.rect):
            self._recheck(feed, t, roi, x0, y0, int(round(w * f)), native)
            if feed.gone:                           # (a tela nova já leu este quadro)
                return
        feed.frame(t, roi, x0, y0, int(round(w * f)), native)
        # uma linha nova no feed (vista pela segunda vez): o relógio desta tela é lido já
        if bar is not None and any(e["seen"] == 2 and e["last"] == t for e in feed.active):
            self.clock.look(t, tile, bar[1], feed.index, now=True)
        if feed.prof is None and not self.fixed and not self._full(feed.rect):
            self._borrow(feed, t, frame)
        # a âncora: só no quadro em que o feed foi medido (a régua saiu dos quadros até este)
        if (not measured and feed.prof is not None and not self.fixed and not self._full(feed.rect)):
            crop = _anchor_crop(frame, feed.rect)
            if crop is not None:
                feed.anchor, feed.anchor_rect, feed.since_check = crop, feed.rect, 0

    def _recheck(self, feed: _TileFeed, t: float, roi: np.ndarray, x0: int, y0: int, width: int, native: tuple) -> None:
        """(0.17.58) A tela medida que voltou depois de sumir por mais de ``donocard.SEGMENT_GAP_S``, ou de qualquer sumiço em
        que a grade foi rearrumada (``donocard._rearranged``): o jogador pode ser outro. Mede a régua de novo à parte
        (``_Recheck``), até saber se é a mesma. A que já trocou segue medida sempre: quem voltou assistindo ao jogo de outro põe o
        dele na tela sem ela sumir."""
        from .donocard import FRAME_GAP_S, SEGMENT_GAP_S, _rearranged

        span, new = feed.span, feed.again
        if span is None:
            feed.span = [t, t]
        elif t - span[1] > SEGMENT_GAP_S or (t - span[1] > FRAME_GAP_S and self.presence is not None and _rearranged(
                self.presence.to_list(), span[0], span[1], t)):
            self._settle_swap(feed)                 # (o trecho de antes acabou: decide com o que ele tem)
            if feed.gone:
                return
            feed.span, new = [t, t], _Recheck(feed, t, feed.again)
        else:
            span[1] = t
        if new is None:
            return
        if new.rect != feed.rect:                   # (o recorte andou: as linhas de antes estão noutro lugar dele)
            new = _Recheck(feed, t, new)
        feed.again = new
        new.frame(t, roi, x0, y0, width, native)
        if new.prof is None and new.right_lines >= new.asked + CAL_MIN_LINES:
            new.compare()
        if new.same:
            feed.again = _Recheck(feed, t) if feed.swap is not None else None
        elif new.prof is not None:
            if not self._swap(feed):
                feed.again = _Recheck(feed, t)
        else:
            # (no máximo CAL_MAX_FRAMES quadros guardados, os das voltas anteriores saem primeiro)
            kept = len(new.buffer)
            while new.before is not None and kept + len(new.before.buffer) <= CAL_MAX_FRAMES:
                new = new.before
                kept += len(new.buffer)
            new.before = None

    def _settle_swap(self, feed: _TileFeed) -> None:
        """O trecho da medida de novo acabou: vale com CAL_MIN_LINES linhas, como a medida do fim da passada."""
        if feed.again is not None and feed.again.calibrate(final=True):
            self._swap(feed)
        elif feed.again is not None and feed.again.same:
            feed.again = None

    def _swap(self, feed: _TileFeed) -> bool:
        """A régua de ``feed`` era de outro jogador desde a volta: a tela medida de novo (``feed.again``) entra no lugar dela, com
        um número novo, e as linhas dela desde a volta saem (são as mesmas, na régua errada). Os jogadores trocam de lugar entre
        si: a régua nova tem de ser a de outra tela já medida na live, senão nada muda (False)."""
        new, feed.again = feed.again, None
        if not any(f is not feed and f.prof is not None and abs(f.rect[2] - feed.rect[2]) <= SAME_SIZE
                   and abs(f.geo[0] - new.geo[0]) <= SWAP_X and abs(f.geo[1] - new.geo[1]) <= SWAP_Y for f in self.feeds):
            return False
        early = new.earlier()
        since = min(b.back for b in (new, *early))
        new.before, new.index, new.first, new.span = None, len(self.feeds), feed.rect, feed.span
        new.swap = [feed.index, round(float(since), 2)]
        new.box, new.ignore, new.last_t = feed.box, feed.ignore, feed.last_t
        new.anchor, new.anchor_rect = feed.anchor, feed.anchor_rect
        feed.gone, feed.active = True, [e for e in feed.active if e["birth"] < since]
        self.lines[:] = [ln for ln in self.lines if ln.tile != feed.index or ln.birth < since]
        for ln in (read := [ln for b in (*early, new) for ln in b.out]):
            ln.tile = new.index
        self.lines += read
        new.out = self.lines
        new.again = _Recheck(new, new.last_t)
        self.feeds.append(new)
        return True

    def _borrow(self, feed: _TileFeed, t: float, frame: np.ndarray) -> None:
        """Tela sem régua: a régua de uma tela já medida de outro tamanho com a mesma transmissão,
        pela âncora dela (``BORROW_*``)."""
        if feed.borrow_tries >= BORROW_TRIES:
            return
        w = feed.rect[2]
        cands = [c for c in self.feeds if c is not feed and not c.gone and c.prof is not None and c.anchor is not None
                 and not self._full(c.rect) and abs(c.anchor_rect[2] - w) > SAME_SIZE
                 and BORROW_SCALE[0] <= c.anchor_rect[2] / w <= BORROW_SCALE[1]]
        if not cands:
            return
        feed.borrow_tries += 1
        got = []
        for c in cands:
            m = _find_scaled(frame, c.anchor, c.anchor_rect, feed.rect)
            if m is None:
                continue
            v, dx, dy = m
            f = REF_W / c.anchor_rect[2]
            xr, yb, _ = c.geo
            if not _borrow_fits(yb, yb + dy * f, c.anchor_rect, feed.rect):
                continue
            got.append((v, c, int(round(xr + dx * f)), yb + dy * f))
        got.sort(key=lambda g: -g[0])
        ok = bool(got) and got[0][0] >= BORROW_MIN
        if ok:
            v, c, xr, yb = got[0]
            for v2, c2, xr2, yb2 in got[1:]:
                if v2 >= v - BORROW_GAP and (abs(xr2 - xr) > BORROW_PX or abs(yb2 - yb) > BORROW_PX
                                            or c2.prof.pitch != c.prof.pitch):
                    ok = False
        if not ok:
            feed.borrow_last = None
            return
        last = feed.borrow_last
        same = (last is not None and last[0] == c.profile and abs(last[1] - xr) <= 1 and abs(last[2] - yb) <= 1)
        n = last[3] + 1 if same else 1
        feed.borrow_last = (c.profile, xr, yb, n)
        if n >= BORROW_FRAMES:
            feed.borrowed = [round(float(t), 2), c.index, xr, round(float(yb), 2), round(v, 2)]
            feed.fit = None
            feed.start(xr, yb, c.profile)
            feed.geo_times = [float(t)]

    def _inherit(self) -> None:
        """No fim da passada, com as réguas todas medidas: a tela da grade que ficou sem régua (a grade de outro tamanho que
        durou pouco) herda a do mesmo jogador, medida noutra tela, se há prova de quem ele é (``regua``); e os quadros dela
        guardados são lidos, só nos trechos em que a prova vale: nos outros a mesma posição da grade pode ser de outro. A tela
        que se mediu sozinha fica com a régua dela, e a sem prova, sem régua."""
        if self.fixed or self.presence is None:
            return
        if not any(f.prof is None and any(b is not None for b in f.buffer) and not self._full(f.rect) for f in self.feeds):
            return
        from . import regua

        t0 = time.time()
        reads: dict[int, list] = {}
        for r in getattr(self.cards, "reads", None) or []:
            if r[2] and len(r) > 6 and r[6]:            # (só o nick lido pela regra estrita)
                reads.setdefault(int(r[1]), []).append((float(r[0]), r[2]))
        tiles = [regua.Tile(f.index, tuple(f.geo_rect or f.rect), f.geo, f.profile, [(y, 0, x, t) for t, y, x in f.loose_lines],
                            reads.get(f.index, []), when=f.geo_times)
                 for f in self.feeds if not self._full(f.rect)]
        for index, r in regua.choose(tiles, self.presence.to_list()).items():
            feed = self.feeds[index]
            kept: list = []
            for b in feed.buffer:
                if b is None or not regua.within(b[0], r.spans):
                    b = None                        # (o trecho pulado fecha as linhas, como o fim de um trecho lido)
                if b is not None or (kept and kept[-1] is not None):
                    kept.append(b)
            first = kept[0] if kept else None
            # (a linha de cima tem de caber na região lida: na caixa 30 px fora do lugar ela não cabe)
            if first is None or r.yb - 3 * profiles()[r.profile].pitch - 7 < first[3]:
                continue
            # (o último: 1 com prova de que a tela é desse jogador, e não só de que a régua é a dele)
            feed.inherited = [r.source, r.xr, round(float(r.yb), 2), r.why, r.hits, r.seen, 1 if r.owner else max(2, len(r.profiles))]
            # (o começo que já saiu da memória, CAL_MAX_FRAMES, não é lido: sem isto ele contava como lido no "?" e no aviso)
            feed.read_spans = [(max(a, first[0]), b) for a, b in r.spans if b >= first[0]]
            # (as linhas dos trechos que não são lidos continuam indo para as leituras)
            loose = [ln for ln in feed.loose_lines if not regua.within(ln[0], feed.read_spans)]
            feed.buffer = kept
            profile = feed._fit_profile(r.xr, r.yb)
            if len(r.profiles) < 2 or profile not in r.profiles:
                feed.fit, profile = None, r.profile
            feed.start(r.xr, r.yb, profile)
            feed.loose_lines = loose
        self.inherit_s = time.time() - t0

    def _drop_repeated(self) -> None:
        """Tira das telas de régua herdada as linhas que estavam no ar na troca de grade (``regua.repeated``)."""
        lent = {f.index: f.read_spans for f in self.feeds if f.inherited is not None}
        if not lent:
            return
        from . import regua

        shown = [regua.Shown(ln.tile, ln.birth, _last_seen(ln), ln.obs[0].pos if ln.obs else 0) for ln in self.lines]
        out = regua.repeated(shown, _read_presence(self.presence.to_list(), lent), set(lent))
        for k in sorted(out):
            ln = self.lines[k]
            self.feeds[ln.tile].repeats.append([round(float(ln.birth), 2), int(ln.seen)])
        # (no lugar: as telas guardam esta mesma lista)
        self.lines[:] = [ln for k, ln in enumerate(self.lines) if k not in out]

    def _single(self) -> bool:
        """Live de uma tela só, pelo que já foi lido (``single_screen``, sem montar o resumo das telas)."""
        total = sum(f.frames for f in self.feeds)
        return total > 0 and sum(f.frames for f in self.feeds if self._full(f.rect)) >= FULL_SCREEN_SHARE * total

    def _relook(self, feed: _TileFeed, t: float, blink: _Blink) -> np.ndarray | None:
        """Tela que pisca (``BLINK_*``), preta no quadro lido: o quadro de BLINK_S depois, se ali ela
        tem imagem; senão None (preta nos dois, ou em descanso depois de BLINK_MISS quadros assim)."""
        if t < feed.dark_rest:
            return None
        alt = blink.at(t)
        if alt is not None and _shade(alt, feed.rect) >= BLINK_LIT:
            feed.dark_miss = feed.dark_rests = 0
            self.blinks[feed.index] = self.blinks.get(feed.index, 0) + 1
            return alt
        feed.dark_miss += 1
        if feed.dark_miss >= BLINK_MISS:
            rest = min(BLINK_REST_S * 2 ** feed.dark_rests, BLINK_REST_MAX_S)
            feed.dark_miss, feed.dark_rest, feed.dark_rests = 0, t + rest, feed.dark_rests + 1
        return None

    def _lost(self, t: float, tiles, seen: list[int]) -> list[_TileFeed]:
        """As telas da grade que a grade deixou de achar neste quadro (tela que pisca, ``BLINK_*``):
        vistas até BLINK_LOST_S antes, sem nenhuma tela do quadro no lugar delas; de duas no mesmo
        lugar, a vista por último."""
        found = [tile.rect for tile in tiles]
        lost = [f for f in self.feeds
                if f.index not in seen and not f.gone and f.last_t is not None and t - f.last_t <= BLINK_LOST_S
                and not self._full(f.rect) and not any(_cover(f.rect, r) > 0.05 for r in found)]
        lost.sort(key=lambda f: -f.last_t)
        out: list[_TileFeed] = []
        for f in lost:
            if not any(_cover(f.rect, g.rect) > 0.05 for g in out):
                out.append(f)
        return out

    def _look_tab(self, feed: _TileFeed, t: float, frame: np.ndarray) -> None:
        """O quadro da tela cheia vai para o TAB e para o replay, só na live de uma tela só (pelo
        que já foi lido): na grade, a tela maximizada de passagem não é olhada."""
        if self.tab is None and self.replay is None:
            return
        if not self.frame_w or feed.rect[2] < FULL_SCREEN_W * self.frame_w:
            return
        if not single_screen([f.info() for f in self.feeds], self.frame_w):
            return
        x, y, w, h = feed.rect
        tile = frame[y:y + h, x:x + w]
        if self.tab is not None:
            self.tab.look(t, tile, feed.index)
        if self.replay is not None:
            self.replay.look(t, tile, feed.index)

    def _look_grid_tab(self, feed: _TileFeed, t: float, frame: np.ndarray) -> None:
        """A tela da grade vai para quem guarda o TAB (``grid_tab``), que nunca levanta."""
        if self.grid_tab is not None:
            x, y, w, h = feed.rect
            self.grid_tab.look(t, frame[y:y + h, x:x + w], feed.index)

    def run(self, segments: list[tuple[float, float]]) -> list[Line]:
        t0 = time.time()
        total = sum(hi - lo for lo, hi in segments) or 1.0
        done = 0.0
        try:
            for n, (lo, hi) in enumerate(segments):
                tracker, last, seen = None, None, []
                blink = self._blink = _Blink(self.path, self.max_height, hi)
                for t, frame in self._frames(segments, n):
                    last = t
                    if tracker is None:
                        tracker = self.make_tracker(frame)
                        self.frame_w = frame.shape[1]
                        self.fixed = bool(getattr(tracker, "fixed", None))
                        if not self.fixed and hasattr(tracker, "quick"):
                            tracker.quick = True
                    quick = getattr(tracker, "quick_changes", 0)
                    seen, shown = [], []            # (``shown``: o que a caixa-preta grava deste quadro)
                    tracker.single, false_full = self._single(), getattr(tracker, "false_full", 0)
                    tiles = tracker.update(frame)
                    if getattr(tracker, "quick_changes", 0) != quick:
                        self.quick_grids.append(round(float(t), 2))
                    self.false_full += getattr(tracker, "false_full", 0) - false_full
                    # na grade (2 telas ou mais, nenhuma da largura do quadro), a tela que pisca
                    grid = len(tiles) >= 2 and all(not self._full(tile.rect) for tile in tiles)
                    for tile in tiles:
                        feed = self._feed(tile.rect, t, frame)
                        if feed is None:
                            shown.append((-1 - len(shown), tile.rect, frame))
                            continue
                        seen.append(feed.index)
                        self._look_tab(feed, t, frame)
                        src = frame
                        if grid and not self._full(feed.rect):
                            if _shade(frame, feed.rect) < BLINK_DARK:
                                alt = self._relook(feed, t, blink)
                                if alt is not None:
                                    src = alt
                            else:
                                feed.dark_miss = 0
                        feed.last_t = t
                        self._read_tile(feed, t, src)
                        if grid:
                            self._look_grid_tab(feed, t, src)
                        shown.append((feed.index, feed.rect, src))
                    if grid:
                        for feed in self._lost(t, tiles, seen):
                            if _shade(frame, feed.rect) >= BLINK_DARK:
                                continue
                            alt = self._relook(feed, t, blink)
                            if alt is not None:
                                feed.last_t = t
                                seen.append(feed.index)
                                self._read_tile(feed, t, alt)
                                self._look_grid_tab(feed, t, alt)
                                shown.append((feed.index, feed.rect, alt))
                    if self.box is not None:
                        self.box.look(t, frame, shown, [self.feeds[i] for i in seen], self.icons.rows)
                    blink.idle(t)
                    self.objective.end_frame(t)
                    if self.grid_replay is not None:
                        self.grid_replay.end_frame()
                    if self.presence is not None:
                        self.presence.frame(t, seen)
                    if self.on_progress is not None:
                        self.on_progress(min(100.0, 100 * (done + min(t, hi) - lo) / total), "kills")
                self.blink_opened += blink.opened
                blink.close()
                full = self._full_screen()
                if full is not None:
                    try:
                        for t, frame in self._tab_frames(segments, n, last):
                            self._look_tab(full, t, frame)
                    except Exception as exc:      # noqa: BLE001 (TAB e replay são só conferência: o kill feed segue)
                        for watcher in (self.tab, self.replay):
                            if watcher is not None:
                                watcher.errors += 1
                                watcher.error = f"{type(exc).__name__}: {exc}"
                if self.grid_replay is not None:
                    # o replay do último round do trecho, nas telas da grade do último quadro lido (a
                    # caixa de agora de cada uma) que o watcher olha (``eligible``); com menos de
                    # GRID_FRAME_TILES delas a marca nunca vale num quadro: nenhum quadro a mais
                    from .replaycard import GRID_FRAME_TILES

                    rects = [(f.index, f.rect) for f in self.feeds if f.index in seen and not self._full(f.rect)
                             and self.grid_replay.eligible(f.rect[2], f.rect[3])]
                    try:
                        for t, frame in self._replay_tail(segments, n, last) if len(rects) >= GRID_FRAME_TILES else ():
                            for index, (x, y, w, h) in rects:
                                self.grid_replay.look(t, frame[y:y + h, x:x + w], index)
                            self.grid_replay.end_frame()
                            self.grid_replay.tail_s += 1 / FPS
                    except Exception as exc:      # noqa: BLE001 (o replay é só o nome do objetivo: o kill feed segue)
                        self.grid_replay.errors += 1
                        self.grid_replay.error = f"{type(exc).__name__}: {exc}"
                for feed in self.feeds:
                    feed.end_segment()
                self.objective.end_segment()
                done += hi - lo
            for feed in list(self.feeds):
                if not feed.gone:
                    self._settle_swap(feed)
                feed.calibrate(final=True)
            self._inherit()
            for feed in self.feeds:
                feed.end_segment()
        finally:
            if self._blink is not None:
                self._blink.close()
            self.seconds += time.time() - t0
            self.video_s += done
        self.lines.sort(key=lambda ln: (ln.birth, ln.tile))
        self._drop_repeated()
        return self.lines


# ---------------------------------------------------------------- decisão

def _quantile(vals: list[float]) -> float:
    return float(np.quantile(np.array(vals, dtype=np.float64), RULE_HOW_Q))


def you_owners(lines_: list[Line]) -> dict[int, str]:
    """Tela -> jogador que aparece como 'YOU' nela: o nome que quase não aparece
    nessa tela, mas aparece bastante nas outras (por eliminação). A tela que herdou a régua (``Line.lent``) não entra
    na conta, porque tem poucas linhas e os nomes que faltam nela não dizem nada: no TL 11/3 as telas de uma grade de
    16 s tiravam o dono da tela do Kason, e as kills dele sumiam da live toda. O dono dela é o da tela que deu a régua.
    (0.17.58) A que mediu a régua de novo (``Line.swap``) e a que ela era são o mesmo lugar da grade, com um jogador em cada
    trecho: cada uma só é comparada com o que as outras mostram no trecho dela (``_swap_counts``), com mais prova."""
    count: dict[int, dict[str, int]] = {}
    lent: dict[int, int] = {}
    swap: dict[int, tuple[int, float]] = {}
    full: list[tuple[int, float, list[str]]] = []       # (tela, hora, os nomes inteiros) de cada linha, se alguma tela trocou
    for ln in lines_:
        if ln.lent is not None:
            lent[ln.tile] = ln.lent
            continue
        if ln.swap is not None:
            swap[ln.tile] = ln.swap
        c = count.setdefault(ln.tile, dict.fromkeys(NAMES, 0))
        got = []
        for i, w in enumerate(NAMES):
            if any((o.names[i][0] >= FULL_MIN and o.names[i][1]) or (o.names[i][2] >= FULL_MIN and o.names[i][3])
                   for o in ln.obs[:3]):
                c[w] += 1
                got.append(w)
        full.append((ln.tile, ln.birth, got))
    owners = {}
    for tile, c in count.items():
        others = _swap_counts(tile, full, swap) if swap else [cc for t2, cc in count.items() if t2 != tile]
        if not others:
            continue
        if swap:
            # (menos linhas em cada trecho, e a tela que lê mal um nome só passaria por dona dele: a tela tem que ler bem os
            # outros quatro, e o dela nenhuma vez, como nas 11 telas do Hotancold das lives de treino)
            missing = [w for w in NAMES if c[w] == 0 and np.median([cc[w] for cc in others]) >= YOU_MAX_SELF
                       and all(c[x] >= YOU_MAX_SELF for x in NAMES if x != w)]
        else:
            missing = [w for w in NAMES if c[w] < YOU_MAX_SELF and np.median([cc[w] for cc in others]) >= YOU_MIN_OTHERS]
        if len(missing) == 1:
            owners[tile] = missing[0]
    taken = {}
    for tile, w in owners.items():
        taken.setdefault(w, []).append(tile)
    # (o mesmo dono em duas telas é dúvida; em trechos separados, não: ele trocou de lugar)
    out = {tile: w for tile, w in owners.items()
           if all(t == tile or not _same_stretch(tile, t, swap) for t in taken[w])}
    out.update({tile: out[source] for tile, source in lent.items() if source in out})
    return out


def _stretch(tile: int, swap: dict[int, tuple[int, float]]) -> tuple[float, float]:
    """De quando a quando a tela foi lida, com as trocas de jogador (``swap``: tela -> (a que ela era, desde quando))."""
    return (swap[tile][1] if tile in swap else float("-inf"),
            min((since for old, since in swap.values() if old == tile), default=float("inf")))


def _same_stretch(a: int, b: int, swap: dict[int, tuple[int, float]]) -> bool:
    (x0, x1), (y0, y1) = _stretch(a, swap), _stretch(b, swap)
    return x0 < y1 and y0 < x1


def _swap_counts(tile: int, full: list[tuple[int, float, list[str]]], swap: dict[int, tuple[int, float]]) -> list[dict[str, int]]:
    """Quantas linhas com cada nome inteiro cada outro lugar da grade mostra no trecho em que ``tile`` foi lida: a tela nova e a
    que ela era (``swap``: tela -> (a que ela era, desde quando)) são um lugar só."""
    def place(t: int) -> int:
        while t in swap:
            t = swap[t][0]
        return t

    lo, hi = _stretch(tile, swap)
    out: dict[int, dict[str, int]] = {}
    for t, birth, names in full:
        if place(t) != place(tile):
            c = out.setdefault(place(t), dict.fromkeys(NAMES, 0))
            if lo <= birth < hi:
                for w in names:
                    c[w] += 1
    return list(out.values())


def _scores(ln: Line, you: str | None) -> list[list[tuple]]:
    out = []
    for o in ln.obs[:KEEP_OBS]:
        names = [list(x) for x in o.names]
        if you is not None:
            i = NAMES.index(you)
            v, vw, k, kw = o.you
            if vw and v > names[i][0]:
                names[i][0], names[i][1] = v, True
            if kw and k > names[i][2]:
                names[i][2], names[i][3] = k, True
        out.append(names)
    for i in range(len(NAMES)):
        # a mesma janela lida como vítima e como quem matou (SAME_WINDOW) em 2 observações ou mais
        # da linha: é quem matou. Nas lives de junho, a kill virava morte (ARIAL 6/15 Lair round 2:
        # "Gomez OPD" no lugar de "Atom OPK"; 9 primeiros duelos a mais certos, nenhum a menos).
        # Numa observação só não vale: no SSG 6/16 parte 1 Consulate round 5, um empate num quadro
        # apagava a morte do Spiritz
        tied = [o[i] for o in out if o[i][0] > 0.30 and abs(o[i][0] - o[i][2]) <= SAME_WINDOW]
        if len(tied) >= 2:
            for x in tied:
                x[0], x[1] = 0.0, False
    return out


def _line_scores(ln: Line, you: str | None) -> tuple[list[float], list[float], list[float], list[float]]:
    """Por nome de NAMES: nota como vítima, fração de palavra inteira, nota como quem matou, idem."""
    obs = _scores(ln, you)
    # um np.quantile/np.mean por coluna (nome x campo) de uma vez: as mesmas contas, elemento a
    # elemento, que uma chamada por nome
    a = np.array([[[x[0], x[2]] for x in o] for o in obs], dtype=np.float64)       # (obs, nome, 2)
    q = np.quantile(a, RULE_HOW_Q, axis=0)
    w = np.array([[[x[1], x[3]] for x in o] for o in obs], dtype=np.float64).mean(axis=0)
    return ([float(x) for x in q[:, 0]], [float(x) for x in w[:, 0]],
            [float(x) for x in q[:, 1]], [float(x) for x in w[:, 1]])


def _tile_scores(ln: Line, you: str | None) -> tuple[list[float], list[float], list[float], list[float]]:
    """As notas da linha (``_line_scores``) na leitura que a tela usa: a segunda leitura (``Line.alt``, sem o 'YOU',
    ``_alt_view``) nas telas que a ganharam (``feedalt``), a de sempre nas outras. Para a linha física
    (``_line_support``): na tela da segunda leitura, as notas de sempre são as que leem mal (JJ 12/11 Labs round 2:
    na tela 5 a kill do Atom de 3659 é Atom 0,59 x 0,48 na segunda e GMZ 0,65 na de sempre, e a tela, que agora lê
    bem as kills do Atom, vetava a kill dele pela linha física)."""
    return _line_scores(_alt_view(ln), None) if ln.alt else _line_scores(ln, you)


def label(ln: Line, you: str | None = None) -> tuple[str | None, str | None, tuple, tuple]:
    """(vítima, quem matou, (nota, folga) da vítima, (nota, folga) de quem matou); None = nenhum do time.

    Com a segunda leitura (``Line.alt``, ``feedalt``), as duas viram um rótulo só: a segunda é lida sem o
    'YOU' do dono da tela (``_alt_view``) e só vale com ``feedalt.ALT_MARGIN`` de folga; a que não diz nada
    não conta; as duas juntas valem quando não se contradizem; e, se se contradizem (nomes diferentes no
    mesmo papel, ou juntas fariam um TK que nenhuma das duas leu), vale a leitura inteira que passa mais da
    nota exigida para o papel (VICTIM_MIN para a vítima, KILLER_MIN para quem matou; empate: a segunda).
    O rótulo só da segunda que não é leitura segura ainda pode perder para as outras telas (``_alt_outvoted``,
    em ``events``)."""
    base = _label_one(ln, you)
    if getattr(ln, "net_p", None) is not None and getattr(ln, "alt_net", False):
        # a rede com certeza de que o papel é do adversário ("outro" com NET_LINE_SURE) veta o nome
        # nosso que a leitura de sempre deu nele (SSG 5/21 Labs round 8, tela 6, 1806,5: "... -> Hotancold.M80" lida
        # pelos moldes como kill do GMZ; a rede: quem matou "outro" 0,78)
        from .feedalt import NET_LINE_SURE

        bv, bk, bvq, bkq = base
        p = ln.net_p
        if bk is not None and 1 - sum(p[:len(NAMES)]) >= NET_LINE_SURE:
            bk = None
        # (só quem matou: a vítima nossa a rede lê mal no fogo amigo, SSG 5/20 Fortress round 9, "Atom.100T ->
        # Hotancold.M80" com a vítima "outro" 0,77; vetá-la fazia do fogo amigo uma kill do Atom)
        base = (bv, bk, bvq, bkq)
    if not ln.alt:
        return base
    from .feedalt import ALT_MARGIN

    av, ak, avq, akq = _label_one(_alt_view(ln), None)
    # a folga é a diferença de duas médias de notas de 3 casas: arredondada, 0,05 em decimal vale 0,05 (no ponto
    # flutuante, 0,80 - 0,75 passava e 0,83 - 0,78 = 0,04999999999999993 não)
    if av is not None and round(avq[1], 6) < ALT_MARGIN:
        av = None
    if ak is not None and round(akq[1], 6) < ALT_MARGIN:
        ak = None
    bv, bk, bvq, bkq = base
    if av is None and ak is None:
        return base
    if bv is None and bk is None:
        return av, ak, avq, akq
    clash = (bv is not None and av is not None and bv != av) or (bk is not None and ak is not None and bk != ak)
    v = bv if bv is not None else av
    k = bk if bk is not None else ak
    new_pair = (v is not None and k is not None and not (bv is not None and bk is not None)
                and not (av is not None and ak is not None))
    if clash or new_pair:
        def above(pairs):
            return max(q[0] - (VICTIM_MIN if role == "v" else KILLER_MIN) for role, x, q in pairs if x is not None)

        if above((("v", av, avq), ("k", ak, akq))) >= above((("v", bv, bvq), ("k", bk, bkq))):
            return av, ak, avq, akq
        return base
    return v, k, (bvq if bv is not None else avq), (bkq if bk is not None else akq)


def _key_of(victim: str | None, killer: str | None) -> tuple[str, str] | None:
    """O rótulo da linha (como em ``events``): morte nossa se a vítima é nossa, senão kill de quem matou."""
    return ("morte", victim) if victim is not None else ("kill", killer) if killer is not None else None


def _alt_outvoted(lines_: list[Line], labs: dict[int, tuple], owners: dict[int, str], keep: set[int] = frozenset()) -> None:
    """O rótulo que só a segunda leitura deu (``Line.alt``: a leitura de sempre, ``_label_one``, dá outro ou nenhum),
    sem ser uma leitura segura (``feedalt.SURE_*``: nota e folga com que ela escolhe a escala), perde para o das
    outras telas na mesma linha física do feed (nascidas na mesma posição a até LINE_GAP_S, a mais perto em cada
    tela): se outro rótulo está em ``ALT_OUTVOTED`` telas ou mais e em mais telas que o dela, a linha fica com a
    leitura de sempre (e o consenso, ``_by_consensus``, decide se ela não diz nada). SSG 5/26 Kafe round 10: a
    segunda leitura da tela 6 lia "Gilty.SSG -> Atom.100T" como kill do GMZ, 0,69 com 0,05 de folga, contra a
    morte do Atom nas telas 7 e 9, e o primeiro duelo virava "Gomez OPK". A leitura segura fica: no Tryout 5/5,
    a tela 2 lê "Kason.SSG" morto com 0,86 e 0,17 de folga, e as telas de sempre leem "Atom" morto (0,71 e 0,79),
    o mesmo erro nas duas. Muda ``labs`` (linha -> ``label``) no lugar; as linhas de ``keep`` (``_contested``)
    ficam como estão."""
    from .feedalt import SURE_KILLER, SURE_MARGIN, SURE_VICTIM

    idx = sorted(labs, key=lambda n: lines_[n].birth)
    births = [lines_[n].birth for n in idx]
    keys = {n: _key_of(*labs[n][:2]) for n in idx}
    for n in idx:
        ln = lines_[n]
        if not ln.alt or not ln.obs or n in keep or keys[n] is None:
            continue
        q = labs[n][2] if keys[n][0] == "morte" else labs[n][3]
        if q[0] >= (SURE_VICTIM if keys[n][0] == "morte" else SURE_KILLER) and round(q[1], 6) >= SURE_MARGIN:
            continue
        base = _label_one(ln, owners.get(ln.tile))
        if keys[n] == _key_of(*base[:2]):
            continue
        near: dict[int, tuple[float, tuple | None]] = {}
        for m in idx[bisect_left(births, ln.birth - LINE_GAP_S):bisect_right(births, ln.birth + LINE_GAP_S)]:
            o = lines_[m]
            if o.tile == ln.tile or not o.obs or o.obs[0].pos != ln.obs[0].pos:
                continue
            d = abs(o.birth - ln.birth)
            if o.tile not in near or d < near[o.tile][0]:
                near[o.tile] = (d, keys[m])
        votes: dict[tuple, int] = {}
        for _, k in near.values():
            if k is not None:
                votes[k] = votes.get(k, 0) + 1
        if any(k != keys[n] and c >= ALT_OUTVOTED and c > votes.get(keys[n], 0) for k, c in votes.items()):
            labs[n] = base


NET_CONFIRM = 0.40   # (0.17.46) a nota média da rede que confirma, em outra tela, o nome que ela leu com certeza


def _net_alone(lines_: list[Line], labs: dict[int, tuple], owners: dict[int, str], keep: set[int] = frozenset()) -> None:
    """O rótulo que só a leitura da rede deu (0.17.46: ``Line.alt`` de tela com a rede, ``feedalt``; a leitura de
    sempre, ``_label_one``, dá outro ou nenhum) só vale se outra tela, a até LINE_GAP_S, dá o mesmo rótulo (a fileira
    pode ser outra: SSG 5/21 Kafe round 3, a kill do Hotancold de 8080 está na fileira 1 da tela 7 e na 0 da tela 9),
    ou a rede, na linha da outra tela, dá o mesmo nome na frente no mesmo papel com NET_CONFIRM: a rede lê nome nosso
    até em recorte de cenário que o detector de linhas pegou (SSG 5/21 Kafe round 6, tela 9: "Hotancold" 0,93 numa
    fileira sem texto). Senão a linha fica com a leitura de sempre. Também ficam com ela:

    - a linha velha da mesma tela achada de novo (``_refound``), que também não confirma nenhuma outra;
    - a linha vista só MIN_OBS vezes (um relâmpago: a linha entrando ou saindo);
    - a linha velha achada de novo em várias telas (todas nascidas acima da fileira de baixo, com o mesmo rótulo nos
      REBORN_WINDOW_S antes);
    - a linha que mais telas olhando o feed não viram nascer (``_silent``).

    A linha que a outra tela lê de sempre com o mesmo rótulo não confirma se a rede, lendo a tela dela, não dá o nome
    (NET_CONFIRM). Muda ``labs`` no lugar; as linhas de ``keep`` ficam como estão."""
    idx = sorted(labs, key=lambda n: lines_[n].birth)
    births = [lines_[n].birth for n in idx]
    keys = {n: _key_of(*labs[n][:2]) for n in idx}
    first = dict(keys)
    refound: dict[int, bool] = {}

    def is_refound(n: int) -> bool:
        if n not in refound:
            ln = lines_[n]
            refound[n] = first[n] is not None and _refound(ln, [
                lines_[m] for m in idx[bisect_left(births, ln.birth - REBORN_WINDOW_S):bisect_left(births, ln.birth)]
                if first[m] == first[n]])
        return refound[n]

    # antes de tudo, a linha velha da mesma tela achada de novo (``_refound``) fica com a leitura de sempre, e não
    # confirma nenhuma outra
    for n in idx:
        ln = lines_[n]
        if not getattr(ln, "alt_net", False) or not ln.obs or n in keep or first[n] is None:
            continue
        base = _label_one(ln, owners.get(ln.tile))
        if first[n] == _key_of(*base[:2]):
            continue
        if is_refound(n):
            labs[n] = base
            keys[n] = _key_of(*base[:2])
    for n in idx:
        ln = lines_[n]
        if not getattr(ln, "alt_net", False) or not ln.obs or n in keep or keys[n] is None:
            continue
        base = _label_one(ln, owners.get(ln.tile))
        if keys[n] == _key_of(*base[:2]):
            continue
        if ln.seen <= MIN_OBS:
            # a linha de um relâmpago (vista só MIN_OBS vezes) fica com a leitura de sempre: é a linha
            # entrando ou saindo, deslocada (vs JJ 12/11 Border round 5, 1021,0, telas 5 e 6: a kill do Hotancold de
            # 1022,0 entrando, lida pela rede como a morte dele)
            labs[n] = base
            continue
        near = [m for m in idx[bisect_left(births, ln.birth - LINE_GAP_S):bisect_right(births, ln.birth + LINE_GAP_S)]
                if lines_[m].tile != ln.tile and lines_[m].obs]
        # (nem a linha de outra tela que é a velha achada de novo, lida igual pelos moldes: WC 5/22 Fortress round 6,
        # tela 2, 8522,5, a kill do Spiritz de 8520,0 achada de novo na fileira 1)
        same = [lines_[m] for m in near if keys[m] == keys[n] and not is_refound(m)]
        # nem a linha que a rede, lendo a tela dela, não dá ao mesmo nome no mesmo papel (NET_CONFIRM):
        # a leitura de sempre dela pode estar errada (5F 6/3 Border round 7, 4701,0: "Kason" dos moldes numa tela
        # que a rede lê "outro", confirmando a rede em 0,71 noutra tela, numa hora sem nenhuma linha legível)
        w = NAMES.index(keys[n][1]); off = 0 if keys[n][0] == "kill" else len(NAMES)
        same = [o for o in same if getattr(o, "net_p", None) is None or o.net_p[off + w] >= NET_CONFIRM]
        # ou a rede, na linha da outra tela, com o mesmo nome na frente no mesmo papel, mesmo sem a certeza de
        # falar sozinha (NET_CONFIRM; FaZe 5/3 Bank round 11: "Kason.SSG -> ..." lida Kason 0,77 na tela 2 e
        # 0,42 a 0,50 nas telas 0, 1 e 3)
        for m in near:
            p = getattr(lines_[m], "net_p", None)
            # (a linha que a outra tela lê como o outro tipo, morte nossa contra kill nossa, não confirma: SSG 5/20
            # Fortress round 9, "Atom.100T -> Hotancold.M80" é fogo amigo, lido como a morte do Hotancold na tela 6)
            if (p is not None and lines_[m] not in same and (keys[m] is None or keys[m][0] == keys[n][0])
                    and not is_refound(m)):
                q = p[off:off + len(NAMES)]
                if q[w] >= NET_CONFIRM and q[w] == max(q):
                    same.append(lines_[m])
        # (0.17.48) a linha que já nasce acima da fileira de baixo foi achada depois de entrar, e não na mesma hora em
        # todas as telas: a de outra tela, também nascida em cima, com o mesmo rótulo, a até GROUP_GAP_S e viva junto
        # com ela, é a mesma linha (Tryout 5/5 Labs round 2: a kill do Kason logo antes da morte dele, achada na tela 2
        # em 11449,5 e na 5 em 11450,5; Shopify 6/4 Border round 1: a do GMZ, 628,0, 629,0 e 630,0)
        if not same and ln.obs[0].pos >= 1:
            for m in idx[bisect_left(births, ln.birth - GROUP_GAP_S):bisect_right(births, ln.birth + GROUP_GAP_S)]:
                o = lines_[m]
                if (o.tile != ln.tile and o.obs and o.obs[0].pos >= 1 and keys[m] == keys[n] and o.seen > MIN_OBS
                        and not is_refound(m) and max(o.birth, ln.birth) < min(_last_seen(o), _last_seen(ln))
                        and (getattr(o, "net_p", None) is None or o.net_p[off + w] >= NET_CONFIRM)):
                    same.append(o)
        # (0.17.63) e a linha nascida na fileira de baixo é a que as outras telas só acharam depois, já subida: a de outra
        # tela, com o mesmo rótulo, nasce em cima a até GROUP_GAP_S, na mesma fileira em que esta está naquele quadro (SSG
        # 10/7 Kafe round 5: "[um deles] -> Atom.100T" entra na tela 1 em 8663,5, e as telas 0, 3 e 4 só a acham em 8664,5, na
        # fileira 1, onde ela também está na tela 1). Sem isso as duas pontas se anulavam: a primeira sem quem a confirme, e
        # as outras como a velha achada de novo, que é ela. Não vale se outra tela viu a mesma linha nascer na fileira de
        # baixo mais tarde: a hora é a dela, e o começo desta é o da linha que entrou antes (5F 9/13 Kafe round 5: a tela 5
        # dá a kill do GMZ em 7240,5, no lugar da morte do Spiritz, e as outras em 7241,5)
        if not same and ln.obs[0].pos == 0 and not any(
                lines_[m].tile != ln.tile and lines_[m].obs and lines_[m].obs[0].pos == 0 and keys[m] == keys[n]
                for m in idx[bisect_right(births, ln.birth + LINE_GAP_S):bisect_right(births, _last_seen(ln))]):
            rows = {round(x.t, 2): x.pos for x in ln.obs}
            for m in idx[bisect_right(births, ln.birth + LINE_GAP_S):bisect_right(births, ln.birth + GROUP_GAP_S)]:
                o = lines_[m]
                if (o.tile != ln.tile and o.obs and o.obs[0].pos >= 1 and keys[m] == keys[n] and o.seen > MIN_OBS
                        and rows.get(round(o.birth, 2)) == o.obs[0].pos and not is_refound(m)
                        and (getattr(o, "net_p", None) is None or o.net_p[off + w] >= NET_CONFIRM)):
                    same.append(o)
        # e, com todas nascidas acima da fileira de baixo, sem o mesmo rótulo nos REBORN_WINDOW_S antes: é a linha velha
        # achada de novo (SSG 5/21 Labs round 9: "GMZ.100T -> ..." de 1989,5 achada de novo 4 s depois nas telas 5 e 8,
        # fileira 1, virava outra kill; a kill do Atom de 7616 no Kafe round 1 nasce na fileira 1 das telas 6 e 7)
        # (não é a velha se a tela de uma delas já tinha mostrado a velha por uma vida inteira: ``_another``)
        olds = [lines_[m] for m in idx[bisect_left(births, ln.birth - REBORN_WINDOW_S):bisect_left(births, ln.birth)]
                if keys[m] == keys[n] and lines_[m].birth < ln.birth - LINE_GAP_S]
        old = (bool(olds) and all(o.obs[0].pos >= 1 for o in same + [ln])
               and not any(_another(o, m) for o in same + [ln] for m in olds))
        if not same or old or _silent(lines_, idx, births, ln):
            labs[n] = base


# (0.17.48) ``_net_other``: a folga dos moldes abaixo da qual o nome é duvidoso; a rede (``Line.net_all``) com outro
# nome nosso na frente (OTHER_NET), confirmada pela linha nítida de outra tela (OTHER_SHARP) ou com certeza sozinha
OTHER_MARGIN = 0.15
OTHER_NET = 0.60
OTHER_SHARP = 0.80
# o mesmo nome no papel contrário (quem matou lido como vítima, e ao contrário): a rede com OTHER_ROLE nele e em "outro"
# no papel lido
OTHER_ROLE = 0.50
# A mesma linha (mesma fileira, na mesma hora) lida nítida com outro nome ou papel em OTHER_TILES telas ou mais, e em
# nenhuma com o dela: a tela que discorda sem certeza (a rede com menos de OTHER_UNSURE no nome dela e OTHER_HINT ou mais
# no das outras) fica com o das outras.
OTHER_TILES = 2
OTHER_UNSURE = 0.50
OTHER_HINT = 0.15
# A linha com dois nomes nossos nos moldes, "Spiritz -> Atom", em que a rede tem certeza de quem matou e de que a vítima é
# de fora: o nick curto deles parece um nosso ("GMZ.100T -> gmz"), e a linha, tomada por fogo amigo nosso, não contava. No
# censo das lives de treino (22/12) eram 106 linhas assim, e as outras telas mostravam a kill em todas. A folga da vítima
# nos moldes é de até 0,09 nelas; o fogo amigo de verdade que a rede não vê (a vítima com a tag do outro time) tem mais.
TWO_MARGIN = 0.10


def _net_other(lines_: list[Line], labs: dict[int, tuple], keep: set[int] = frozenset()) -> None:
    """A linha com um nome nosso lido com folga menor que OTHER_MARGIN, em que a rede lê outro nome nosso no mesmo papel
    (OTHER_NET ou mais), fica com o nome da rede quando a linha de outra tela, a até LINE_GAP_S, tem esse nome com os
    dois de acordo (a rede com OTHER_SHARP), ou quando a rede tem OTHER_SHARP nela mesma; e nenhuma outra tela tem o
    nome de antes assim. Uma morte lida com dois nomes matava dois dos nossos (Tryout 5/5 Labs round 7: a do Kason,
    "Atom" 0,73 com folga 0,14 na tela 1, e a kill do Atom que fechou o round, 1 minuto depois, não contava).

    No censo das lives de treino (22/12), com as linhas nítidas das outras telas como prova, a rede tinha razão em 122
    linhas assim e os moldes em 6.

    O papel trocado também: a linha lida como a morte de um dos nossos em que a rede o lê matando, com a vítima do
    adversário (ou ao contrário), vira o que a rede lê quando outra tela tem a linha nítida assim e nenhuma tem do
    outro jeito (Packer 6/1 Labs round 10: "Hotancold.100T -> Beeno", o nome deles curto, contava como a morte do
    Hotancold em 2 telas; 13 linhas assim no treino, a rede certa em todas).

    E a linha que 2 telas ou mais leem nítida com outro nome ou papel, na mesma fileira, fica com o delas (OTHER_TILES;
    cerca de 340 no treino), a não ser que a tela dela mostre junto outra linha com o rótulo das outras: são duas kills
    seguidas. ELI 5/28 Consulate round 5: a última kill do Atom, "Atom.100T -> tucanq", era lida na tela 7
    como a morte dele, que não existiu, e o round ganho por desativação saía com 6 kills.

    A linha com dois nomes nossos em que a rede vê a kill de um deles num adversário (TWO_MARGIN) é essa kill quando outra
    tela a lê assim, nítida, ou quando os dois nomes são o mesmo (Shopify 6/4 Fortress round 11, SSG 6/16 pt 2 Bank round
    10: as kills do GMZ que faltavam). E a linha empurrada para a fileira de cima em que a rede não vê o nome (OTHER_HINT)
    e outra tela lê outro com certeza fica sem rótulo (5F 6/3 Bank round 1: a kill do Atom, lida "Spiritz" na tela 1
    depois de subir, dava 6 kills). Muda ``labs`` no lugar; as linhas de ``keep`` ficam como estão."""
    idx = sorted(labs, key=lambda n: lines_[n].birth)
    births = [lines_[n].birth for n in idx]
    keys = {n: _key_of(*labs[n][:2]) for n in idx}

    def net(n: int, kind: str) -> tuple | None:
        p = getattr(lines_[n], "net_all", None)
        if p is None:
            return None
        return tuple(p[:len(NAMES)] if kind == "kill" else p[len(NAMES):2 * len(NAMES)])

    def paired(n: int, key: tuple) -> bool:
        """A tela da linha mostra, ao mesmo tempo que ela, outra linha com o rótulo ``key``: são duas linhas do feed."""
        ln = lines_[n]
        at = {o.t for o in ln.obs}
        return any(m != n and lines_[m].tile == ln.tile and keys[m] == key and any(o.t in at for o in lines_[m].obs)
                   for m in idx[bisect_left(births, ln.birth - GROUP_GAP_S):bisect_right(births, ln.birth + GROUP_GAP_S)])

    out: dict[int, tuple] = {}
    for n in idx:
        victim, killer, vq, kq = labs[n]
        if n in keep or keys[n] is None:
            continue
        kind, who = keys[n]
        p = net(n, kind)
        if p is None:
            continue
        ln = lines_[n]
        if victim is not None and killer is not None:
            by, hit = net(n, "kill"), net(n, "morte")
            if (by[NAMES.index(killer)] < OTHER_SHARP or 1 - sum(hit) < OTHER_SHARP
                    or not (killer == victim or vq[1] < TWO_MARGIN and any(
                        lines_[m].tile != ln.tile and keys[m] == ("kill", killer)
                        and net(m, "kill") is not None and net(m, "kill")[NAMES.index(killer)] >= OTHER_SHARP
                        for m in idx[bisect_left(births, ln.birth - LINE_GAP_S):bisect_right(births, ln.birth + LINE_GAP_S)]))):
                continue
            out[n] = (None, killer, (0.0, 0.0), kq)
            continue
        sharp: dict[tuple, set[int]] = {}
        row: dict[tuple, set[int]] = {}
        pairs: dict[tuple, list[int]] = {}
        for m in idx[bisect_left(births, ln.birth - LINE_GAP_S):bisect_right(births, ln.birth + LINE_GAP_S)]:
            o = lines_[m]
            if o.tile != ln.tile and keys[m] is not None:
                q = net(m, keys[m][0])
                if q is not None and q[NAMES.index(keys[m][1])] >= OTHER_SHARP:
                    sharp.setdefault(keys[m], set()).add(o.tile)
                    if ln.obs and o.obs and o.obs[0].pos == ln.obs[0].pos:
                        row.setdefault(keys[m], set()).add(o.tile)
                        pairs.setdefault(keys[m], []).append(m)
        if p[NAMES.index(who)] < OTHER_UNSURE and len(row) == 1 and keys[n] not in sharp:
            (k2, w2), tiles = next(iter(row.items()))
            if (len(tiles) >= OTHER_TILES and net(n, k2)[NAMES.index(w2)] >= OTHER_HINT
                    and not (paired(n, (k2, w2)) and not any(paired(m, (k2, w2)) for m in pairs[(k2, w2)]))):
                q = vq if kind == "morte" else kq
                out[n] = (w2, None, q, (0.0, 0.0)) if k2 == "morte" else (None, w2, (0.0, 0.0), q)
                continue
        if (p[NAMES.index(who)] < OTHER_HINT and len(row) == 1 and ln.obs and ln.obs[0].pos >= 1 and keys[n] not in row
                and (vq if kind == "morte" else kq)[1] < OTHER_MARGIN and not paired(n, next(iter(row)))):
            # (a linha empurrada, na fileira de cima, em que a rede não vê o nome e outra tela lê outro com certeza na
            # mesma fileira: fica sem rótulo, e o consenso decide)
            out[n] = (None, None, vq, kq)
            continue
        new = NAMES[max(range(len(NAMES)), key=lambda i: p[i])]
        top = max(p)
        role = "kill" if kind == "morte" else "morte"
        turn = net(n, role)[NAMES.index(who)] >= OTHER_ROLE and 1 - sum(p) >= OTHER_ROLE
        if not turn and ((vq if kind == "morte" else kq)[1] >= OTHER_MARGIN or new == who or top < OTHER_NET):
            continue
        if turn:
            if (role, who) in sharp and (kind, who) not in sharp:
                out[n] = (who, None, kq, (0.0, 0.0)) if role == "morte" else (None, who, (0.0, 0.0), vq)
            continue
        if (kind, who) in sharp or not ((kind, new) in sharp or top >= OTHER_SHARP):
            continue
        # (a nota e a folga continuam as dos moldes, duvidosas: a linha soma com as das outras telas, mas não vale
        # sozinha; FaZe 5/3 Labs round 4: a kill do GMZ de 7057,5 achada de novo 3 s depois na fileira 1 da tela 1
        # virava outra kill)
        out[n] = (new, None, vq, kq) if kind == "morte" else (None, new, vq, kq)
    labs.update(out)


def _silent(lines_: list[Line], idx: list[int], births: list[float], ln: Line) -> bool:
    """Mais telas que olhavam o feed na hora (uma linha delas vista desde antes até depois) sem
    nenhuma linha nova perto (LINE_GAP_S) do que telas com linha nova: a linha não é nova, é a velha que algumas telas
    perderam e acharam de novo (vs DZ 12/10 Border round 5, 1319,0: as telas 3 e 7 acham de novo a kill do Hotancold de
    1317,0 e as telas 4, 5 e 6 seguem com ela na fileira de baixo, sem linha nova)."""
    lo, hi = ln.birth - LINE_GAP_S, ln.birth + LINE_GAP_S
    fresh = {lines_[m].tile for m in idx[bisect_left(births, lo):bisect_right(births, hi)]} | {ln.tile}
    watch = {lines_[m].tile for m in idx[bisect_left(births, ln.birth - REBORN_WINDOW_S * 5):bisect_left(births, lo)]
             if _last_seen(lines_[m]) >= hi}
    return len(watch - fresh) > len(fresh)


def _refound(ln: Line, before: list[Line]) -> bool:
    """A linha é outra, da mesma tela, com o mesmo rótulo e nascida antes (``before``), que o rastreio
    perdeu e achou de novo: ou ela nasce num quadro que a velha, ainda vista antes e depois, não tem (as duas se
    alternam: vs C9 12/6 Clubhouse round 6, tela 4, 1302,5), ou ela nasce acima da fileira de baixo, no quadro seguinte
    ao último da velha, que acabou ali, numa fileira igual ou acima da última da velha (vs CAG 12/4 Clubhouse round 8,
    tela 7, 8239,0). Duas linhas de verdade com o mesmo nome (duas kills) aparecem juntas no feed."""
    if not ln.obs:
        return False
    t0, p0 = ln.obs[0].t, ln.obs[0].pos
    for m in before:
        if m.tile != ln.tile or not m.obs or m is ln:
            continue
        ts = [o.t for o in m.obs]
        if ts[0] < t0 < ts[-1] and all(abs(t - t0) > 0.01 for t in ts):
            return True
        if m.seen == len(m.obs) and 0 < t0 - ts[-1] <= 1 / FPS + 0.01 and p0 >= 1 and not _another(ln, m):
            return True
    return False


ANOTHER_LIFE = 10       # quadros de uma linha que viveu inteira (11, 5,5 s; 10 com o quadro da entrada perdido)


def _another(ln: Line, m: Line) -> bool:
    """``ln``, nascida depois de ``m`` na mesma tela, é outra linha do feed: as duas viveram inteiras, uma depois da outra
    (ANOTHER_LIFE quadros cada uma, nenhuma emendada). SSG 6/16 pt 2 Bank round 7: "SpiriTz.100T -> Gilty.SSG" viveu a
    vida inteira e "SpiriTz.100T -> Reid.SSG" entrou no quadro em que ela sumiu, já subida pela morte dele, logo em
    seguida. A soma das duas não basta: a velha empurrada no fim da vida (SCARZ 5/27 Lair round 12, 10 e 4 quadros) e a
    da tela que trava (DZ Acad 6/11 Bank round 10, tela 16, 8 e 9) são a mesma kill."""
    return (m.tile == ln.tile and m.birth < ln.birth and ln.birth >= _last_seen(m) - LINE_GAP_S
            and all(ANOTHER_LIFE <= o.seen <= REBORN_LIFE for o in (m, ln)))


def _alt_view(ln: Line) -> Line:
    """A linha com as observações da segunda leitura (``Line.alt``) no lugar das de sempre. A segunda leitura
    é lida sem o 'YOU' do dono da tela (``label``, ``_line_support``): o molde 'YOU' na escala da live casa com
    qualquer nick curto (0,60 a 0,63 como quem matou, DZ 12/10 tela 3, Kafe round 12 e Fortress round 12, contra
    0,36 do nome); o 'YOU' do dono continua lido pela leitura de sempre."""
    return replace(ln, obs=ln.alt, alt=None)


def _label_one(ln: Line, you: str | None = None) -> tuple[str | None, str | None, tuple, tuple]:
    """``label`` de uma leitura só (as observações de ``ln.obs``)."""
    v, vok, k, kok = _line_scores(ln, you)
    vb, kb = int(np.argmax(v)), int(np.argmax(k))
    vs, ks = sorted(v, reverse=True), sorted(k, reverse=True)
    sure = v[vb] >= VICTIM_MIN or (v[vb] >= VICTIM_WEAK and vs[0] - vs[1] >= VICTIM_WEAK_MARGIN)
    victim = NAMES[vb] if sure and vok[vb] >= 0.5 else None
    killer = NAMES[kb] if ks[0] >= KILLER_MIN and ks[0] - ks[1] >= KILLER_MARGIN and kok[kb] >= 0.5 else None
    return victim, killer, (vs[0], vs[0] - vs[1]), (ks[0], ks[0] - ks[1])


@dataclass
class FeedEvent:
    t: float
    kind: str        # "kill" (nosso jogador matou) ou "morte"
    who: str
    count: int       # kills juntas (2 linhas iguais na mesma tela = 2 kills)
    tiles: int
    # tela -> (nascimento, -posição) da 1ª linha dela: a ordem entre duas linhas quase juntas
    order: dict[int, tuple[float, int]] = field(default_factory=dict, compare=False)
    # só para ordenar o primeiro duelo (``_order_only``): não conta como kill nem como morte
    order_only: bool = field(default=False, compare=False)
    # live de uma tela só: morte lida sem o nick de quem matou (``feedocr.FeedText.bare``)
    bare: bool = field(default=False, compare=False)
    # grade: todas as linhas do evento vistas só MIN_OBS vezes (um relâmpago de 1 s na tela; a
    # linha de verdade fica uns 5 s): não vira o primeiro duelo, a não ser em várias telas (``_flash``)
    short: bool = field(default=False, compare=False)
    # alguma tela leu a linha tão nítida que ela já valeria sozinha (SINGLE_VICTIM, SINGLE_KILLER)
    clear: bool = field(default=False, compare=False)
    # morte lida numa tela só abaixo de SINGLE_VICTIM (com WIPED_VICTIM): só vale no round com o
    # time eliminado, para quem o feed não deu outra morte nele (``decide``)
    wiped_only: bool = field(default=False, compare=False)
    # grade: todas as linhas do evento nasceram acima da fileira de baixo do feed (a linha velha achada de
    # novo, não uma linha nova): só um evento assim conta no round que acabou logo antes (``_late_events``)
    old_lines: bool = field(default=False, compare=False)
    # grade: o evento achado de novo depois do banner que conta no round que acabou (``_late_events``):
    # a hora dele é a de quando a tela o achou de novo, não a de quando a linha nasceu, então ele conta
    # como kill ou morte, mas não entra no primeiro duelo (``RoundKills.first_event``)
    late: bool = field(default=False, compare=False)
    # grade: o evento inteiro é a mesma kill de uma linha já contada, renascida no feed (``_continues``), e
    # ``copies``: as kills a mais que as telas deram para ele sem nenhuma tela com as linhas vivas juntas
    # (``_together``, fora de ``count``). Só contam no round ganho em que a conta precisa delas
    # (``_reborn_needed``)
    reborn: bool = field(default=False, compare=False)
    copies: int = field(default=0, compare=False)
    # grade: kills que só a ordem das linhas provou, sem nenhuma tela com todas vivas juntas (``_chain``)
    piled: bool = field(default=False, compare=False)
    # grade: kill lida numa tela só que valeu pela mesma linha física em outra tela
    # (``_line_support``): não vale para quem já morreu no round nem quando passaria das 5 kills
    # do time no round (``decide``), e não é o primeiro duelo (``RoundKills.first_event``)
    by_line: bool = field(default=False, compare=False)
    # grade: a última kill do round ganho por eliminação dada pelo voto com fundo na linha do banner
    # (``_last_kills``, ÚLTIMA-F): conta como kill, mas não entra no primeiro duelo (``RoundKills.first_event``)
    last: bool = field(default=False, compare=False)
    # grade: kill lida numa tela só, abaixo de SINGLE_KILLER e sem a linha física (``_line_support``): só conta no
    # round ganho por eliminação que ainda tem menos de ROUND_KILLS kills (``_fill_kills``, CONTA-F), e aí vira
    # ``filled``: conta como kill, mas não entra no primeiro duelo (``RoundKills.first_event``). ``score``/``margin``:
    # a nota de quem matou na melhor linha dela e a folga sobre o 2º nome
    needed_only: bool = field(default=False, compare=False)
    filled: bool = field(default=False, compare=False)
    # grade: a kill lida na segunda metade de uma linha longa (``_joined_kills``): as linhas longas que a deram. Conta como
    # kill (``filled``), mas a hora é estimada: não entra no primeiro duelo, nem pelos ícones
    spliced: tuple = field(default=(), compare=False)
    score: float = field(default=0.0, compare=False)
    margin: float = field(default=0.0, compare=False)
    # as linhas do feed do evento (as do grupo que o deu, em todas as telas): a ÚLTIMA-F não olha a linha
    # física que tem linha de evento contado (``_banner_candidates``)
    lines: tuple = field(default=(), compare=False, repr=False)
    # grade: o fim da linha da kill, nas telas que a perderam e acharam de novo (``_rest_of``): só para a hora dela e o nome do
    # adversário
    ends: tuple = field(default=(), compare=False, repr=False)
    # a morte que só a leitura com os nicks aprendidos deu (``_add_extra``)
    extra: bool = field(default=False, compare=False)
    # grade: a kill ou a morte que só uma tela leu, com os moldes e a rede de acordo (``_net_solo``)
    solo: bool = field(default=False, compare=False)
    # grade: a kill que uma tela só leu, com a fileira dela vaga nas outras (``_hole``)
    vacant: bool = field(default=False, compare=False)
    # o lado da linha física do evento pela cor (``_event_side``), na kill da CONTA-F e na morte extra: elas só são o
    # primeiro duelo com a cor confirmando (``RoundKills.first_event``)
    side: float | None = field(default=None, compare=False)


def _flash(e: FeedEvent) -> bool:
    """``e`` é um relâmpago (``FeedEvent.short``) que pode ser leitura falsa: visto só 1 s, em menos de ``SHORT_TILES``
    telas ao mesmo tempo ou sem nenhuma nítida. Não abre o round que tem outro evento (``RoundKills.first_event``)."""
    births = [t for t, _ in e.order.values()]
    return e.short and not (e.clear and any(births.count(t) >= SHORT_TILES for t in births))


def _came_first(a: FeedEvent, b: FeedEvent) -> bool | None:
    """``a`` veio antes de ``b``, pelas telas que mostram as duas? (None: nenhuma tela decide.)
    Na mesma tela, a linha que nasceu antes (ou, no mesmo quadro, a de cima) é a mais velha (``_tile_order``)."""
    common = a.order.keys() & b.order.keys()
    votes = [_tile_order(a, b, t) for t in common]
    wa, wb = votes.count(1), votes.count(-1)
    return None if wa == wb else wa > wb


def _oldest(evs: list[FeedEvent]) -> FeedEvent:
    """O primeiro de ``evs`` (já na ordem da hora); entre os que nascem quase juntos (``GROUP_GAP_S``), a ordem nas
    telas que mostram os dois (``_came_first``)."""
    near = [e for e in evs if e.t - evs[0].t <= GROUP_GAP_S]
    return next((a for i, a in enumerate(near)
                 if all(_came_first(a, b) is not False if j > i else _came_first(a, b) is True
                        for j, b in enumerate(near) if j != i)), evs[0])


def _tile_order(a: FeedEvent, b: FeedEvent, tile: int) -> int:
    """Na ``tile``, 1 se a linha de ``a`` é mais velha que a de ``b``, -1 se é mais nova, 0 se não dá para saber.

    (0.17.48) Com as duas no mesmo quadro, a de cima é a mais velha, mesmo que o programa só a tenha achado depois: a
    linha nova entra sempre embaixo. No Tryout 5/6 G2 Bank round 6, a morte do Kason, na 2ª fileira, só é achada na
    tela 8 meio segundo depois da kill do GMZ, que está embaixo dela. Sem quadro em comum, vale a que nasceu antes. Do
    evento com mais de uma linha na tela (duas kills do mesmo jogador), só a mais velha conta: matou, um companheiro
    morreu, matou de novo, e a kill é a primeira."""
    above = 0
    x, y = (min((ln for ln in e.lines if ln.tile == tile and ln.obs), default=None,
                key=lambda ln: (ln.birth, -ln.obs[0].pos)) for e in (a, b))
    if x is not None and y is not None and x is not y:
        rows = {o.t: o.pos for o in x.obs}
        above = sum((rows[o.t] > o.pos) - (rows[o.t] < o.pos) for o in y.obs if o.t in rows)
    if above:
        return 1 if above > 0 else -1
    return (a.order[tile] < b.order[tile]) - (b.order[tile] < a.order[tile])


def _one_label_per_line(labeled: list[tuple]) -> list[tuple]:
    """A mesma linha do feed lida com nomes diferentes em telas diferentes vira um rótulo só.

    As linhas que nascem juntas (a menos de ``GROUP_GAP_S`` uma da outra) sem nenhuma tela
    com duas delas são uma linha só do feed (o feed é o mesmo em todas as telas): vale o
    rótulo lido em mais telas (empate: a soma das folgas), e as outras leituras não contam.
    Com duas linhas na mesma tela (duas kills juntas), cada leitura continua valendo.
    No C9 29/06 Bank round 2, a kill do Hotancold era lida "GMZ" em 2 telas e
    "Hotancold" em 3: viravam duas kills, e o primeiro duelo saía do GMZ."""
    out = list(labeled)
    for c in _born_together(labeled):
        tiles = [labeled[i][0].tile for i in c]
        if len(set(tiles)) < len(tiles):
            continue
        votes: dict[tuple[str, str], tuple[int, float]] = {}
        for i in c:
            _, key, q = labeled[i]
            if key is not None:
                n, m = votes.get(key, (0, 0.0))
                votes[key] = (n + 1, m + q[1])
        if len(votes) < 2:
            continue
        win = max(votes, key=lambda k: votes[k])
        for i in c:
            ln, key, _ = labeled[i]
            if key is not None and key != win:
                out[i] = (ln, None, None)
    return out


def _born_together(labeled: list[tuple]) -> list[list[int]]:
    """Índices das linhas agrupados pelo nascimento: cada uma a menos de ``GROUP_GAP_S`` da anterior."""
    order = sorted(range(len(labeled)), key=lambda i: labeled[i][0].birth)
    clusters: list[list[int]] = []
    for i in order:
        if clusters and labeled[i][0].birth - labeled[clusters[-1][-1]][0].birth <= GROUP_GAP_S:
            clusters[-1].append(i)
        else:
            clusters.append([i])
    return clusters


def _weak_labels(ln: Line, you: str | None) -> list[tuple[tuple[str, str], tuple[float, float]]]:
    """Rótulos possíveis de uma linha sem rótulo, para o consenso: o nome na frente como vítima
    (nota >= CONSENSUS_VICTIM) e o nome na frente como quem matou (>= CONSENSUS_KILLER), cada um
    só se estiver sozinho na frente e for palavra inteira na maioria das observações."""
    v, vok, k, kok = _line_scores(ln, you)
    out = []
    for kind, scores, ok, low in (("morte", v, vok, CONSENSUS_VICTIM), ("kill", k, kok, CONSENSUS_KILLER)):
        best = int(np.argmax(scores))
        top = sorted(scores, reverse=True)
        if top[0] >= low and top[0] > top[1] and ok[best] >= 0.5:
            out.append(((kind, NAMES[best]), (top[0], top[0] - top[1])))
    return out


def _teamkills(labeled: list[tuple], pairs: dict[int, tuple[str, str, tuple, tuple]],
               owners: dict[int, str]) -> tuple[list[tuple], set[tuple[int, tuple[str, str]]]]:
    """Fogo amigo nosso (um dos nossos matando outro dos nossos) nunca é kill: é a morte da vítima.

    ``pairs``: as linhas (índice em ``labeled``) lidas numa tela com um nome nosso como vítima e
    outro nome nosso como quem matou, os dois passando em ``label`` (a linha já é a morte da
    vítima): (vítima, quem matou, (nota, folga) de cada um). Nas outras telas, a mesma linha do
    feed (nascida junto, ``_born_together``) pode sair como kill de quem matou, com a vítima abaixo
    do mínimo, e a maioria entre as telas (``_one_label_per_line``), ou duas linhas juntas numa
    tela, davam a kill a quem matou. Quando a linha nosso→nosso é firme (os dois nomes com
    TEAMKILL_MIN ou mais em 2 telas ou mais, ou nítidos numa tela só: SINGLE_VICTIM e
    SINGLE_KILLER), a kill de quem matou nas outras telas vira a morte da vítima:

      - sem nenhuma tela com duas linhas no grupo (é uma linha só do feed, como em
        ``_one_label_per_line``), todas;
      - com duas linhas numa tela (outra linha do feed junto), só a que ainda mostra a vítima na
        frente como vítima (a nota fraca do consenso, ``_weak_labels``): é a mesma linha
        "K [arma] V". Na tela que já mostra a linha nosso→nosso, a kill de quem matou é outra linha.

    Do mesmo jeito, nas linhas sem rótulo a nota fraca de kill de quem matou não entra no consenso
    (``_by_consensus``).

    Numa linha que é a morte de um dos nossos, o nome de outro dos nossos como quem matou com 0,60
    a 0,75 é quase sempre o nick do adversário parecido com o molde (TEAMKILL_MIN): nas lives de
    treino em grade, nenhuma linha firme, e a regra não muda nada nelas.

    Devolve os rótulos e as notas fracas (índice, rótulo) que o consenso não usa."""
    out = list(labeled)
    skip: set[tuple[int, tuple[str, str]]] = set()
    for c in _born_together(labeled):
        seen = {(labeled[i][0].tile, pairs[i][:2]) for i in c if i in pairs}
        strong: dict[tuple[str, str], set[int]] = {}
        sharp = set()
        for i in c:
            if i not in pairs:
                continue
            victim, killer, vq, kq = pairs[i]
            if vq[0] >= TEAMKILL_MIN and kq[0] >= TEAMKILL_MIN:
                strong.setdefault((victim, killer), set()).add(labeled[i][0].tile)
            if vq[0] >= SINGLE_VICTIM[0] and vq[1] >= SINGLE_VICTIM[1] and kq[0] >= SINGLE_KILLER[0] and kq[1] >= SINGLE_KILLER[1]:
                sharp.add((victim, killer))
        firm = sorted({p for p, tiles in strong.items() if len(tiles) >= 2} | sharp)
        if not firm:
            continue
        tiles = [labeled[i][0].tile for i in c]
        one_line = len(set(tiles)) == len(tiles)
        for i in c:
            ln, key, _ = labeled[i]
            if i in pairs or (key is not None and key[0] != "kill"):
                continue
            weak = dict(_weak_labels(ln, owners.get(ln.tile)))
            for victim, killer in firm:
                if (ln.tile, (victim, killer)) in seen or not (one_line or ("morte", victim) in weak):
                    continue
                if key == ("kill", killer):
                    q = weak.get(("morte", victim))
                    if q is None:
                        v = _line_scores(ln, owners.get(ln.tile))[0]
                        w = NAMES.index(victim)
                        q = (v[w], v[w] - max(x for j, x in enumerate(v) if j != w))
                    out[i] = (ln, ("morte", victim), q)
                    break
                if key is None and ("kill", killer) in weak:
                    skip.add((i, ("kill", killer)))
    return out, skip


CONSENSUS_NET_VICTIM = 0.40   # a rede lendo vítima nossa com isto (e acima do nome) barra o voto fraco de kill
CONSENSUS_NET_OTHER, CONSENSUS_NET_GAP = 0.60, 0.40   # (F4) a rede dando outro nosso como quem matou


def _net_says_death(ln: Line, key: tuple[str, str]) -> bool:
    """O voto fraco de kill (``_weak_labels``) numa linha que a rede lê como morte nossa: a vítima nossa na frente com
    CONSENSUS_NET_VICTIM ou mais, acima da nota da rede para quem teria matado. FaZe 5/3 Labs round 12: a linha da
    morte do Kason, empurrada para a fileira 1 em 8986,0, lida "Spiritz matou" pelos moldes em 3 telas (0,58 a 0,66,
    folga de 0,01 a 0,06) e "Kason morreu" pela rede nas 5 (0,43 a 0,72): virava kill do Spiritz."""
    p = getattr(ln, "net_p", None)
    if p is None or key[0] != "kill":
        return False
    n = len(NAMES)
    w = NAMES.index(key[1])
    v = max(p[n:2 * n])
    if v >= CONSENSUS_NET_VICTIM and v > p[w]:
        return True
    # (F4) ou a rede dá outro nosso como quem matou, com CONSENSUS_NET_OTHER e CONSENSUS_NET_GAP sobre o nome dos
    # moldes: FaZe 5/3 Chalet round 11, a kill do Kason de 5509 ("Kason.SSG", rede 0,69 e 0,70) lida "Spiritz" pelos
    # moldes com 0,66 e 0,70 e folga de 0,05 nas telas 1 e 4, e o Spiritz ganhava uma kill
    j = max(range(n), key=lambda i: p[i])
    return j != w and p[j] >= CONSENSUS_NET_OTHER and p[j] - p[w] >= CONSENSUS_NET_GAP


def _net_death(lines_: list[Line], labs: dict[int, tuple], keep: set[int] = frozenset()) -> None:
    """A kill lida pelos moldes sem ser nítida (abaixo de SINGLE_KILLER), numa linha que a rede lê como morte nossa
    (``_net_says_death``), fica sem rótulo: é a linha da morte, quase sempre empurrada para outra fileira, com o nome
    de quem matou mal recortado. FaZe 5/3 Labs round 6: a morte do GMZ de 7611,5, subida para a fileira 1 quando
    entrou a kill do Spiritz de 7613,0, lida "Spiritz matou" com 0,64 e 0,04 de folga nas telas 1 e 4 (a rede: "GMZ
    morreu" com 0,90), virava a 2ª kill do Spiritz. Muda ``labs`` no lugar; as linhas de ``keep`` ficam."""
    for n, lab in labs.items():
        victim, killer, vq, kq = lab
        if n in keep or victim is not None or killer is None:
            continue
        if kq[0] >= SINGLE_KILLER[0] and kq[1] >= SINGLE_KILLER[1]:
            continue
        if _net_says_death(lines_[n], ("kill", killer)):
            labs[n] = (None, None, vq, kq)


def _net_names(ln: Line, who: str) -> bool:
    """(G1) A rede, na linha, dá ``who`` como quem matou, na frente, com ``feedalt.NET_LINE_SURE``: com a nota dos moldes
    de SINGLE_KILLER (sem a folga), a kill lida numa tela só vale (``events``). A linha da kill de verdade às vezes só
    é lida numa tela, e as outras telas dão a linha vizinha (de outro jogador) com o mesmo nome: quando a rede tira o
    nome errado da vizinha (``_net_says_death``), a kill não pode cair junto."""
    from .feedalt import NET_LINE_SURE

    p = getattr(ln, "net_p", None)
    if p is None:
        return False
    w = NAMES.index(who)
    k = p[:len(NAMES)]
    return k[w] >= NET_LINE_SURE and k[w] == max(k)


def _by_consensus(labeled: list[tuple], owners: dict[int, str],
                  skip: set[tuple[int, tuple[str, str]]] = frozenset()) -> list[tuple]:
    """Linhas sem rótulo que nasceram junto: o rótulo que aparece em ``CONSENSUS_TILES`` telas ou
    mais (contando as linhas já rotuladas e as notas fracas das outras, ``_weak_labels``, menos as
    de ``skip``: a kill de quem fez fogo amigo, ``_teamkills``), sem empate com outro, vale para
    as linhas sem rótulo que o mostram.

    No empate, os votos fracos das linhas que a regra das cores deixou sem rótulo (``Line.color_off``) saem da conta:
    com o rótulo, elas votavam nele, e o voto novo delas não desfaz o consenso de antes (SSG 6/16 parte 2 Bank r9: a
    linha da morte do GMZ, lida "Kason matou", passava a votar "GMZ morreu" e empatava com a morte do Hotancold, o 1º
    duelo). Sem a regra das cores, nenhuma linha é ``color_off`` e nada muda."""
    out = list(labeled)

    def tally(c: list[int], off: bool) -> list:
        support: dict[tuple[str, str], dict[int, tuple[int, tuple]]] = {}
        for i in c:
            ln, key, q = labeled[i]
            if key is not None:
                support.setdefault(key, {})[ln.tile] = (i, q)
                continue
            if off and ln.color_off:
                continue
            for weak, wq in _weak_labels(ln, owners.get(ln.tile)):
                if (i, weak) not in skip and not _net_says_death(ln, weak):
                    support.setdefault(weak, {}).setdefault(ln.tile, (i, wq))
        return sorted(support.items(), key=lambda kv: len(kv[1]), reverse=True)

    def tied(ranked: list) -> bool:
        return len(ranked) > 1 and len(ranked[1][1]) == len(ranked[0][1])

    for c in _born_together(labeled):
        ranked = tally(c, False)
        if ranked and tied(ranked) and any(labeled[i][0].color_off for i in c):
            ranked = tally(c, True)
        if not ranked or len(ranked[0][1]) < CONSENSUS_TILES or tied(ranked):
            continue
        key, tiles = ranked[0]
        for i, q in tiles.values():
            if out[i][1] is None:
                out[i] = (out[i][0], key, q)
    return out


def _contested(lines_: list[Line], calibrated: list[Line], owners: dict[int, str]) -> dict[int, tuple]:
    """Rótulos com a nota calibrada (``calibrate_names``), só nas linhas do feed em que as telas discordam:
    linhas nascidas juntas, uma por tela, lidas com nomes diferentes (vítima ou quem matou)."""
    idx = [i for i, ln in enumerate(lines_) if ln.seen >= MIN_OBS]
    lab = {i: label(lines_[i], owners.get(lines_[i].tile)) for i in idx}
    stub = [(lines_[i], None, None) for i in idx]
    out = {}
    for c in _born_together(stub):
        rows = [idx[j] for j in c]
        if len({lines_[i].tile for i in rows}) < len(rows):
            continue
        vs = {lab[i][0] for i in rows if lab[i][0] is not None}
        ks = {lab[i][1] for i in rows if lab[i][1] is not None}
        if len(vs) >= 2 or len(ks) >= 2:
            for i in rows:
                # a nota calibrada troca ou acrescenta um nome, nunca apaga uma leitura que havia
                # (no Outlast 6/4 Consulate round 8, o GMZ subindo na tela 8 tirava a folga do
                # Spiritz, e a kill dele, o primeiro duelo, sumia)
                cv, ck, cvq, ckq = label(calibrated[i], owners.get(lines_[i].tile))
                ov, ok_, ovq, okq = lab[i]
                nv = cv is not None and cv != ov
                nk = ck is not None and ck != ok_
                # e não inventa TK: só põe um nome numa ponta vazia se a outra ponta não for nossa
                # (no SSG 6/16 parte 2 Border round 1, o Kason subindo na tela 2 virava vítima
                # da kill do Atom, e a kill dele sumia)
                if nv and ov is None and (ck if nk else ok_) is not None:
                    nv = False
                if nk and ok_ is None and (cv if nv else ov) is not None:
                    nk = False
                if nv or nk:
                    out[i] = (cv if nv else ov, ck if nk else ok_, cvq if nv else ovq, ckq if nk else okq)
    return out


def tile_profiles(telas: list[dict] | None) -> dict[int, int]:
    """Tela -> perfil de moldes dela (``"telas"`` das leituras do kill feed; telas sem perfil ficam de fora)."""
    return {int(t["tela"]): int(t["perfil"]) for t in telas or () if t.get("perfil") is not None}


def _near_lines(final: list[tuple], ln: Line, births: list[float], order: list[int]) -> list[int]:
    """Índices em ``final`` das linhas das outras telas nascidas na posição de ``ln`` a até LINE_GAP_S
    dela (a mesma linha física do feed, vista em outra tela)."""
    import bisect
    a = bisect.bisect_left(births, ln.birth - LINE_GAP_S)
    b = bisect.bisect_right(births, ln.birth + LINE_GAP_S)
    pos = ln.obs[0].pos
    return [j for j in order[a:b] if final[j][0].tile != ln.tile and final[j][0].obs
            and final[j][0].obs[0].pos == pos]


def _tile_recall(final: list[tuple], kills: list[tuple[Line, str]], births: list[float],
                 order: list[int]) -> dict[tuple[int, str], tuple[float, int]]:
    """(tela, nome) -> (fração, linhas): das kills do nome aceitas (``events``) que a tela
    mostra, quantas ela mesma leu (a linha dela entrou na kill). Os moldes de um perfil leem bem uns
    nomes e mal outros (o "tz.100T" do perfil 0 é quase só a tag): a tela que lê quase todas as kills
    do nome e ficou calada numa linha é sinal de que a linha não é kill dele (``_line_support``)."""
    ok = {id(ln): who for ln, who in kills}
    read: dict[tuple[int, str], int] = {}
    missed: dict[tuple[int, str], int] = {}
    for j in order:
        ln = final[j][0]
        if not ln.obs:
            continue
        if id(ln) in ok:
            key = (ln.tile, ok[id(ln)])
            read[key] = read.get(key, 0) + 1
            continue
        for who in {ok[id(final[k][0])] for k in _near_lines(final, ln, births, order) if id(final[k][0]) in ok}:
            key = (ln.tile, who)
            missed[key] = missed.get(key, 0) + 1
    return {k: (read.get(k, 0) / (read.get(k, 0) + missed.get(k, 0)), read.get(k, 0) + missed.get(k, 0))
            for k in set(read) | set(missed)}


def _line_support(final: list[tuple], idx: list[int], who: str, owners: dict[int, str],
                  profiles: dict[int, int] | None, births: list[float], order: list[int],
                  cache: dict[int, tuple], recall: dict[tuple[int, str], tuple[float, int]],
                  messages: list[tuple[float, int]] = ()) -> tuple[int, dict[int, tuple[float, int]]]:
    """A kill de ``who`` lida só nas linhas ``idx`` de ``final`` (uma tela), sem nota nítida, vale se
    outra tela, de outro perfil de moldes, mostra a mesma linha física do feed com ``who`` na frente
    como quem matou (``LINE_*``). Devolve quantas kills (as linhas com apoio) e, das telas que apoiam,
    tela -> (nascimento, -posição) da linha.

    A mesma linha física: em cada outra tela, as linhas nascidas na mesma posição a até LINE_GAP_S;
    a que apoia é a mais perto no tempo, sem empate, e que também tem a linha lida como a mais perto
    dela (duas linhas que entram com 0,5 s de diferença não se misturam). Não vale:

    - a linha lida nascida acima da linha de baixo do feed (a cópia que renasce uma fileira acima
      quando entra outra linha);
    - a linha lida com folga pequena (LINE_OWN_MARGIN), ou em que um nick nosso sai quase tão bem
      como vítima quanto ``who`` como quem matou (LINE_ROLE_GAP: é morte nossa);
    - a linha lida nascida junto com uma mensagem do jogo achada em outra tela, na mesma posição
      (``messages``: o molde da mensagem não a pegou nesta tela);
    - a linha que uma tela que lê bem as kills de ``who`` (``recall``, ``_tile_recall``) mostra sem
      ler, ou que uma tela sem leituras bastantes de ``who`` mostra (LINE_RECALL; a tela que só a
      viu num relâmpago, com a linha lida vista mais que isso, não conta);
    - a linha em que outro nome fica na frente em tantas telas quanto ``who`` (LINE_LEAD: a nota
      mínima para contar), ou que alguma tela leu como morte nossa."""
    import bisect

    def scores(j: int) -> tuple:
        if j not in cache:
            ln = final[j][0]
            v, vok, k, kok = _tile_scores(ln, owners.get(ln.tile))
            kb = int(np.argmax(k))
            top = sorted(k, reverse=True)
            cache[j] = (NAMES[kb], top[0], top[0] - top[1], kok[kb], v, k)
        return cache[j]

    def prof(tile: int):
        return ("perfil", profiles[tile]) if profiles and tile in profiles else ("tela", tile)

    w = NAMES.index(who)
    own = {final[i][0].tile for i in idx}
    own_prof = {prof(t) for t in own}
    msg_births = [t for t, _ in messages]
    per: dict[int, int] = {}
    out: dict[int, tuple[float, int]] = {}
    for i in idx:
        ln = final[i][0]
        if not ln.obs or ln.obs[0].pos != 0:
            continue
        if final[i][2] is not None and final[i][2][1] < LINE_OWN_MARGIN:
            continue
        sc_own = scores(i)
        if max(sc_own[4]) + LINE_ROLE_GAP > sc_own[5][w]:
            continue
        a = bisect.bisect_left(msg_births, ln.birth - LINE_GAP_S)
        b = bisect.bisect_right(msg_births, ln.birth + LINE_GAP_S)
        if any(messages[k][1] == 0 for k in range(a, b)):
            continue
        near = [j for j in _near_lines(final, ln, births, order) if final[j][0].tile not in own]
        tiles: dict[int, list[int]] = {}
        for j in near:
            tiles.setdefault(final[j][0].tile, []).append(j)

        def _leads(tile: int, margin: float) -> bool:
            # na linha da tela mais perto de ``ln``, sem rótulo, ``who`` na frente como quem matou (LINE_LEAD)
            j = min(tiles[tile], key=lambda j: abs(final[j][0].birth - ln.birth))
            name, sc, mg, _, _, _ = scores(j)
            return final[j][1] is None and name == who and mg >= margin and sc >= LINE_LEAD
        # as telas que viram a linha: menos as de um relâmpago, se a linha lida não foi um
        seen_by = []
        for tile, js in tiles.items():
            d0 = min(abs(final[j][0].birth - ln.birth) for j in js)
            if ln.seen <= MIN_OBS or any(final[j][0].seen > MIN_OBS for j in js
                                         if abs(final[j][0].birth - ln.birth) == d0):
                seen_by.append(tile)
        # (a tela que lê bem as kills de ``who`` e o tem na frente na linha não ficou calada, se o nome está
        # na frente em LINE_SPOKE telas das que viram a linha; a tela sem leituras bastantes de ``who``
        # continua vetando: na dúvida, não vale)
        spoke = sum(_leads(t, LINE_KILLER[1]) for t in seen_by) >= LINE_SPOKE
        if any(r[1] < LINE_RECALL[1] or (r[0] >= LINE_RECALL[0] and not (spoke and _leads(t, KILLER_MARGIN)))
               for t, r in ((t, recall.get((t, who), (0.0, 0))) for t in seen_by)):
            continue
        lead: dict[str, int] = {who: len(own)}
        sup: dict[int, tuple[float, int]] = {}
        dead = False
        for tile, js in tiles.items():
            names: set[str] = set()
            for j in js:
                key = final[j][1]
                if key is not None:
                    dead = dead or key[0] == "morte"
                    names.add(key[1])
                    continue
                name, sc, mg, ok, _, _ = scores(j)
                if ok >= 0.5 and mg > 0 and sc >= LINE_LEAD:
                    names.add(name)
            for name in names:
                lead[name] = lead.get(name, 0) + 1
            j = min(js, key=lambda j: abs(final[j][0].birth - ln.birth))
            m = final[j][0]
            d = abs(m.birth - ln.birth)
            if (sum(abs(final[k][0].birth - ln.birth) == d for k in js) > 1
                    or any(final[k][0] is not ln and final[k][0].tile == ln.tile
                           and abs(final[k][0].birth - m.birth) <= d
                           for k in _near_lines(final, m, births, order))):
                continue
            if final[j][1] is None and prof(tile) not in own_prof:
                name, sc, mg, ok, _, _ = scores(j)
                if name == who and ok >= 0.5 and sc >= LINE_KILLER[0] and mg >= LINE_KILLER[1]:
                    sup[tile] = (m.birth, -m.obs[0].pos)
        if dead or not sup or any(n >= lead[who] for x, n in lead.items() if x != who):
            continue
        per[ln.tile] = per.get(ln.tile, 0) + 1
        for tile, key in sup.items():
            out[tile] = min(out.get(tile, key), key)
    return (max(per.values()) if per else 0), out


def events(lines_: list[Line], owners: dict[int, str] | None = None,
           calibrated: list[Line] | None = None, grid: bool = False, wiped: bool = False,
           profiles: dict[int, int] | None = None, messages: list[Line] | None = None) -> list[FeedEvent]:
    """Os acontecimentos do feed (kills e mortes do nosso time) nas linhas; com ``wiped``, também
    as mortes lidas numa tela só que só valem no round com o time eliminado (``WIPED_VICTIM``,
    ``FeedEvent.wiped_only``, usadas por ``decide``). Na grade, com ``profiles`` (tela -> perfil de
    moldes, ``tile_profiles``), a kill lida numa tela só pode valer pela mesma linha física nas telas
    de outro perfil (``_line_support``); ``messages``: as linhas que eram mensagem do jogo (fora de
    ``lines_``)."""
    owners = you_owners(lines_) if owners is None else owners
    redo = _contested(lines_, calibrated, owners) if calibrated is not None else {}
    labs = {n: redo[n] if n in redo else label(ln, owners.get(ln.tile))
            for n, ln in enumerate(lines_) if ln.seen >= MIN_OBS}
    _alt_outvoted(lines_, labs, owners, set(redo))
    _net_alone(lines_, labs, owners, set(redo))
    _net_other(lines_, labs, set(redo))
    _net_death(lines_, labs, set(redo))
    # a linha com o rótulo que só a rede deu (``decide``: a kill dela não conta de quem já morreu)
    for n, lab in labs.items():
        ln = lines_[n]
        ln.net_only = bool(getattr(ln, "alt_net", False) and n not in redo and _key_of(*lab[:2]) is not None
                           and _key_of(*lab[:2]) != _key_of(*_label_one(ln, owners.get(ln.tile))[:2]))
    labeled = []
    pairs: dict[int, tuple[str, str, tuple, tuple]] = {}      # linha nosso->nosso (``_teamkills``)
    for n, (victim, killer, vq, kq) in labs.items():
        ln = lines_[n]
        if victim is not None:
            if killer is not None and killer != victim:
                pairs[len(labeled)] = (victim, killer, vq, kq)
            labeled.append((ln, ("morte", victim), vq))
        elif killer is not None:
            labeled.append((ln, ("kill", killer), kq))
        else:
            labeled.append((ln, None, None))
    labeled, skip = _teamkills(labeled, pairs, owners)
    final = _by_consensus(_one_label_per_line(labeled), owners, skip)
    by: dict[tuple[str, str], list] = {}
    keyof: dict[int, tuple[str, str] | None] = {}           # o rótulo final de cada linha (``_continues``)
    for ln, key, q in final:
        keyof[id(ln)] = key
        if key is not None:
            by.setdefault(key, []).append((ln, q))
    out = []
    accepted: list[Line] = []
    pending: list[tuple[str, str, list]] = []
    by_tile: dict[int, list[Line]] | None = None     # todas as linhas de cada tela (``_continues``)
    alone: list[tuple[int, str, list]] = []     # kill lida numa tela só: ``_line_support``
    kill_lines: list[tuple[Line, str]] = []     # as linhas das kills aceitas, com o nome (``_tile_recall``)
    done: dict[str, list[list[Line]]] = {}      # as linhas de cada kill aceita, por nome (``_lagged``)
    ends: dict[int, tuple] = {}                 # a 1ª linha da kill aceita (``id``) -> as do fim dela (``FeedEvent.ends``)
    stacked: dict[str, list[tuple]] = {}        # as linhas e a conta de cada pilha aceita (``FeedEvent.piled``), por nome (``_in_pile``)
    # (R2) as linhas por nascimento, para ``_silent`` na kill de uma tela só com a rede (G1)
    sidx = sorted(labs, key=lambda n: lines_[n].birth)
    sbirths = [lines_[n].birth for n in sidx]
    known = _net_knows(lines_) if grid else set()       # os nomes em que o silêncio da rede vale (``_net_silent``)
    for (kind, who), items in by.items():
        items.sort(key=lambda x: x[0].birth)
        groups: list[list] = []
        for x in items:
            if groups and x[0].birth - groups[-1][-1][0].birth <= GROUP_GAP_S:
                groups[-1].append(x)
            else:
                groups.append([x])
        sharp = SINGLE_VICTIM if kind == "morte" else SINGLE_KILLER
        counted: list[Line] = []        # linhas já contadas com este rótulo (``_continues``)
        if grid and kind == "kill" and by_tile is None:
            by_tile = {}
            for ln in lines_:
                by_tile.setdefault(ln.tile, []).append(ln)
        for g in groups:
            if who in known and _net_silent([ln for ln, _ in g], owners):
                # a mensagem do jogo sai já aqui: contada, ela faria da kill de verdade que o mesmo jogador faz logo
                # depois uma cópia dela (REBORN_*, ``_lagged``), e as duas sumiam
                continue
            reborn, late = False, None
            if grid and kind == "kill":
                near = [m for m in counted if g[0][0].birth - m.birth <= REBORN_WINDOW_S]
                miss = _missed([ln for ln, _ in g], near, by_tile, keyof)
                cont = [bool(near) and (m or _continues(ln, near, [o for o in by_tile[ln.tile]
                                                                   if keyof.get(id(o)) in (None, (kind, who))]))
                        for (ln, _), m in zip(g, miss)]
                reborn = bool(near) and all(cont)
                # a linha velha achada de novo (nascida acima da fileira de baixo) que continua uma linha já
                # contada não conta no grupo de uma kill nova: não é outra linha dela na tela (Packer 5/24 Bank
                # round 6: a kill de 1441,5 do Atom renascia subida junto com a de 1444 e a tela dava 2 linhas).
                # A cópia continua sendo linha de kill aceita do nome (``_tile_recall``, ``_order_only``): tirá-la
                # de lá baixava o acerto da tela e derrubava outra kill (DZ 7/7 Consulate round 5). Se sem as
                # cópias a kill nova ficaria numa tela só, o grupo inteiro vale como cópia (``FeedEvent.reborn``),
                # que volta a contar no round ganho em que a conta precisa dela (``_reborn_needed``; DZ 6/8 Labs
                # round 1, WC 6/14 Consulate round 7: ganhos por eliminação, a kill nova caía e faltava uma). Menos
                # quando a linha que sobra é nítida (SINGLE_KILLER): numa tela só ela já contava sozinha, e como cópia
                # a kill nova e verdadeira sumia no round perdido ou ganho por objetivo
                # A achada de novo na fileira de baixo também é cópia quando some junto com a velha (``_found_again``), e a que a
                # tela mostrou tarde (``_missed``)
                copy = [c and bool(ln.obs) and (m or ln.obs[0].pos >= 1 or _found_again(ln, counted))
                        for (ln, _), c, m in zip(g, cont, miss)]
                rest = [x for x, c in zip(g, copy) if not c]
                if not reborn and any(copy) and (len({ln.tile for ln, _ in rest}) >= 2
                                                 or len({ln.tile for ln, _ in g}) < 2
                                                 or any(sc >= sharp[0] and m >= sharp[1] for _, (sc, m) in rest)):
                    dup = [ln for (ln, _), c in zip(g, copy) if c]
                    counted += dup
                    accepted += dup
                    kill_lines += [(ln, who) for ln in dup]
                    g = rest
                elif not reborn and any(copy):
                    reborn = True
                if not reborn and g and (_lagged(g, done.get(who, ()), by_tile, keyof, (kind, who))
                                         or _held(g, done.get(who, ()), by_tile, keyof)
                                         or _regridded(g, done.get(who, ()), by_tile)
                                         or _same_end(g, done.get(who, ()), by_tile, keyof, (kind, who))):
                    reborn = True
                if not reborn and g:
                    rest = tuple(ln for ln, _ in g)
                    whole = next((h for h in done.get(who, ()) if _rest_of(rest, h, by_tile)), None)
                    if whole is not None:
                        reborn = True
                        ends[id(whole[0])] = rest
                if not reborn and g:
                    late = _late_name(g, done.get(who, ()), by_tile, keyof, (kind, who))
                    reborn = late == 0
                if not reborn and g:
                    reborn = any(_in_pile([ln for ln, _ in g], h, m) for h, m in stacked.get(who, ()))
            tiles: dict[int, list[Line]] = {}
            for ln, _ in g:
                tiles.setdefault(ln.tile, []).append(ln)
            per = {tile: (_tile_lines(v, who) if grid and kind == "kill" else len(v))
                   for tile, v in tiles.items()}
            # (R1, grade) a kill numa tela só com todas as linhas nascidas acima da fileira de baixo não é linha nova:
            # é a velha achada de novo (outra tela, outra hora) ou um recorte fora do feed (a escolha de operador entre
            # os rounds: Tryout 5/5 Fortress round 11, 6222,0, e Chalet round 9, 8814,5, retratos lidos "Hotancold"
            # pela rede). Fica só para completar a conta do round (CONTA-F, ``needed_only``)
            turned = grid and kind == "kill" and len(per) < 2 and _death_seen(g, by.get(("morte", who), ()))
            if (grid and kind == "kill" and len(per) < 2 and not reborn
                    and (turned or all(ln.obs and ln.obs[0].pos >= 1
                                       and not _entered_with(ln, by_tile.get(ln.tile, ())) for ln, _ in g))):
                if not turned:              # (a morte lida ao contrário também não ordena o 1º duelo)
                    pending.append((kind, who, g))
                ln0, q0 = max(g, key=lambda x: x[1][0])
                out.append(FeedEvent(g[0][0].birth, "kill", who, 1, 1,
                                     {ln0.tile: (ln0.birth, -ln0.obs[0].pos)},
                                     short=all(ln.seen <= MIN_OBS for ln, _ in g), needed_only=True,
                                     score=float(q0[0]), margin=float(q0[1]), lines=tuple(ln for ln, _ in g)))
                continue
            if (len(per) < 2 and not any(sc >= sharp[0] and m >= sharp[1] for _, (sc, m) in g)
                    and not (kind == "kill" and any(sc >= sharp[0] and _net_names(ln, who)
                                                    and not (grid and _silent(lines_, sidx, sbirths, ln))
                                                    for ln, (sc, _m) in g))):
                if kind == "kill" and grid and not reborn:
                    # (a cópia renascida de uma kill já contada não vale pela linha física)
                    alone.append((len(pending), who, g))
                pending.append((kind, who, g))
                if wiped and kind == "morte" and any(sc >= WIPED_VICTIM[0] and m >= WIPED_VICTIM[1]
                                                     for _, (sc, m) in g):
                    ln0 = g[0][0]
                    out.append(FeedEvent(ln0.birth, kind, who, 1, 1,
                                         {ln0.tile: (ln0.birth, -ln0.obs[0].pos) if ln0.obs else (ln0.birth, 0)},
                                         bare=all(ln.bare for ln, _ in g),
                                         short=grid and all(ln.seen <= MIN_OBS for ln, _ in g), wiped_only=True,
                                         lines=tuple(ln for ln, _ in g)))
                continue
            cnt = sorted(per.values(), reverse=True)
            n = cnt[1] if len(cnt) >= 2 else cnt[0]
            copies, piled = 0, False
            # as telas que seguem a linha da kill de antes dizem que a nova é uma só (``_shown_once``): a 2ª linha das
            # outras telas é a velha
            once = grid and kind == "kill" and _shown_once(g, who, done.get(who, ()), counted, by_tile, keyof)
            if grid and kind == "kill" and n > 1:
                # duas kills juntas: alguma tela mostra as duas linhas vivas ao mesmo tempo (REBORN_*), ou 2 telas mostram a pilha
                # inteira, uma em cima da outra, mesmo sem a 1ª e a última no mesmo quadro (``_chain``)
                both = max(_together(v) for v in tiles.values())
                piles = [_chain(v) - _behind(v, done.get(who, ())) for v in tiles.values()]
                shown = max(both, *sorted(piles)[-2:-1], 1)
                copies = n - (1 if once else min(n, shown))
                n -= copies
                piled = n > both
            if grid and kind == "kill" and n == 1 and not reborn and not once and _double(g, who, by_tile, keyof):
                # o mesmo jogador matou duas vezes em seguida (as duas linhas no mesmo grupo): 2 telas mostram as
                # duas linhas vivas juntas (``_double``)
                n = 2
            if late and n > late:
                # uma das linhas do grupo é a de uma kill já contada, nascida com um aviso (``_late_name``)
                copies += n - late
                n = late
            order: dict[int, tuple[float, int]] = {}
            for ln, _ in g:
                key = (ln.birth, -ln.obs[0].pos) if ln.obs else (ln.birth, 0)
                order[ln.tile] = min(order.get(ln.tile, key), key)
            out.append(FeedEvent(g[0][0].birth, kind, who, n, len(per), order,
                                 bare=kind == "morte" and all(ln.bare for ln, _ in g),
                                 short=grid and all(ln.seen <= MIN_OBS for ln, _ in g),
                                 clear=any(sc >= sharp[0] and m >= sharp[1] for _, (sc, m) in g),
                                 reborn=reborn, copies=copies, piled=piled,
                                 old_lines=grid and all(ln.obs and ln.obs[0].pos >= 1 for ln, _ in g),
                                 lines=tuple(ln for ln, _ in g)))
            accepted += [ln for ln, _ in g]
            counted += [ln for ln, _ in g]
            if kind == "kill":
                kill_lines += [(ln, who) for ln, _ in g]
                if grid:
                    done.setdefault(who, []).append([ln for ln, _ in g])
                if piled:
                    stacked.setdefault(who, []).append(([ln for ln, _ in g], n))
    if alone:
        where = {id(x[0]): j for j, x in enumerate(final)}
        line_order = sorted(range(len(final)), key=lambda j: final[j][0].birth)
        births = [final[j][0].birth for j in line_order]
        recall = _tile_recall(final, kill_lines, births, line_order)
        said = sorted((m.birth, m.obs[0].pos) for m in messages or () if m.obs)
        cache: dict[int, tuple] = {}
        taken: set[int] = set()
        for k, who, g in alone:
            n, sup = _line_support(final, [where[id(ln)] for ln, _ in g], who, owners, profiles,
                                   births, line_order, cache, recall, said)
            if not n:
                n, sup = _net_backed(g, who, lines_, by_tile, keyof)
            if not n:
                continue
            order = dict(sup)
            for ln, _ in g:
                key = (ln.birth, -ln.obs[0].pos) if ln.obs else (ln.birth, 0)
                order[ln.tile] = min(order.get(ln.tile, key), key)
            out.append(FeedEvent(g[0][0].birth, "kill", who, n, len(order), order,
                                 short=all(ln.seen <= MIN_OBS for ln, _ in g), by_line=True,
                                 lines=tuple(ln for ln, _ in g)))
            accepted += [ln for ln, _ in g]
            taken.add(k)
        if taken:
            pending = [x for k, x in enumerate(pending) if k not in taken]
        # as que nem a linha física salvou ficam para a conta do round (CONTA-F, ``_fill_kills`` em ``decide``)
        for k, who, g in alone:
            if k in taken:
                continue
            ln0, q0 = max(g, key=lambda x: x[1][0])
            out.append(FeedEvent(g[0][0].birth, "kill", who, 1, 1,
                                 {ln0.tile: (ln0.birth, -ln0.obs[0].pos) if ln0.obs else (ln0.birth, 0)},
                                 short=all(ln.seen <= MIN_OBS for ln, _ in g), needed_only=True,
                                 score=float(q0[0]), margin=float(q0[1]), lines=tuple(ln for ln, _ in g)))
    out += _order_only(pending, accepted)
    if grid:
        # (e a linha calada que ficou sozinha do grupo dela: a que só ordena, a que sobrou das cópias)
        out = [e for e in out if e.who not in known or not _net_silent(e.lines, owners)]
        against = _against(out, lines_)
        out = [e for e in out if id(e) not in against]
        wrong = _misnamed(out, lines_, known)
        out = [e for e in out if id(e) not in wrong]
        if ends:
            for e in out:
                if e.kind == "kill" and not e.reborn and e.lines:
                    e.ends = ends.get(id(e.lines[0]), ())
    return sorted(out, key=lambda e: (e.t, e.kind, e.who))


# (0.17.53) A linha sem nome nosso para a rede (``_net_silent``): todas as notas dela abaixo disto. No treino as mensagens
# lidas como kill ou morte dão até 0,07, e a kill de verdade mais fraca, 0,23
NET_SILENT = 0.10
# o nome que a rede lê nesta live (``_net_knows``): com esta nota, neste número de linhas ou mais, cada uma com outra tela
NET_KNOWN = 0.70
NET_KNOWN_LINES = 3


def _net_knows(lines_: list[Line]) -> set[str]:
    """Os nossos que a rede lê na live, matando ou morrendo. O silêncio dela (``_net_silent``) só prova que a linha não é
    de alguém se ela conhece o nick dele: num nick novo ela não vê nome nosso em linha nenhuma, e sem isto todas as kills
    e mortes que a leitura com os nicks aprendidos acha dele sairiam. A linha só conta com outra tela lendo o mesmo nome no
    mesmo momento: o nome nosso que uma tela só lê, sem outra nem perto, aparece até 7 vezes por live, e pode ser engano.
    Nas lives de treino ela lê cada um dos 5 em 93 linhas assim ou mais."""
    reads: dict[str, list[Line]] = {}
    for ln in lines_:
        p = getattr(ln, "net_all", None)
        if p is not None and max(p) >= NET_KNOWN:
            reads.setdefault(NAMES[p.index(max(p)) % len(NAMES)], []).append(ln)
    return {who for who, lns in reads.items()
            if sum(any(o.tile != ln.tile and abs(o.birth - ln.birth) <= GROUP_GAP_S for o in lns)
                   for ln in lns) >= NET_KNOWN_LINES}


def _two_ours(ln: Line, owners: dict[int, str] | None = None) -> bool:
    """Os moldes leem dois dos nossos na linha, um como quem matou e outro como vítima (TEAMKILL_MIN nos dois), na leitura
    de sempre ou nela com a segunda."""
    you = (owners or {}).get(ln.tile)
    return any(None not in (victim, killer) and victim != killer and min(vq[0], kq[0]) >= TEAMKILL_MIN
               for victim, killer, vq, kq in (_label_one(ln, you), label(ln, you)))


def _net_silent(lines, owners: dict[int, str] | None = None) -> bool:
    """A rede leu todas as linhas do evento (``Line.net_all``) e não vê nome nosso em nenhuma, nem como quem matou nem
    como vítima: é uma mensagem do jogo que os moldes leram como nick, e não é kill nem morte nossa.

    O ``feedmsg`` aprende o desenho das mensagens de cada tela com as repetições dela. A tela que dura um round só (a
    grade muda de arrumação e volta) não tem repetições que cheguem, e a frase passava. No 5F 7/7 Bank round 1, "Friendly
    Fire turned off until Action Phase" em 4 telas assim virou "kill do Kason": deu o OPK a ele, o round foi a 6 kills e a
    trava das 5 (``cap_kills``, que guarda a do primeiro duelo) tirou a do Hotancold, que era de verdade.

    Nas 65 lives de treino com a rede (23/12, 2195 rounds) mudam 4 rounds, e nos 4 a linha era mensagem (vista nos
    recortes): esse, "GMZ.100T has found the bombs" (SSG 6/16 pt 2 Lair round 12, uma kill a mais do GMZ),
    "SpiriTz.100T has left the game" (C9 6/29 Lair round 12, uma kill a mais do Spiritz) e "Savage.SECRET has left the
    game" (M80 5/26 Border round 4, o Kason morto sem ter morrido). Tem que ser em TODAS as telas: uma tela sozinha às
    vezes fica muda numa linha de verdade (2 de 47 mil linhas, com outras 4 telas vendo o nome).

    Só vale para o nome que a rede lê na live (``_net_knows``).

    A linha com dois nomes nossos nos moldes (``_two_ours``) nunca é mensagem, que só tem um: é o nosso fogo amigo. A
    vítima com a nossa tag confunde a rede: as 3 linhas de verdade com menos nota do treino são um fogo amigo nosso (0,28)
    e duas kills do Hotancold no "Panbazou.100T", que jogava pela C9 com a nossa tag (0,23 e 0,25)."""
    nets = [getattr(ln, "net_all", None) for ln in lines or ()]
    return (bool(nets) and all(p is not None and max(p) < NET_SILENT for p in nets)
            and not any(_two_ours(ln, owners) for ln in lines))


# (0.17.48) A kill lida ao contrário (``_against``): uma tela borrada lê "X matou" na linha em que X morreu, ou o inverso
AGAINST_SHARP = 0.80          # a tela que a rede lê com certeza
AGAINST_TILES = 2             # telas nítidas com o papel contrário
AGAINST_HINT = 0.30           # e sem nem sombra do papel do evento
AGAINST_LIFE_S = 5.5          # a linha do papel contrário ainda está no feed (uma vida)
AGAINST_FUSED_S = 60.0        # a tela com uma linha emendada nascida até isso antes, viva na hora, não prova nada


def _against(evs: list[FeedEvent], lines_: list[Line]) -> set[int]:
    """Os eventos (``id``) que são outra linha do mesmo jogador lida com o papel trocado: nenhuma tela dele tem a rede
    certa (``Line.net_all``, AGAINST_SHARP), e AGAINST_TILES ou mais outras telas mostram com certeza, viva na hora, a
    linha dele no papel contrário (contada em outro evento) e nenhuma linha dele no papel deste. O feed é o mesmo para
    todos: a kill de verdade apareceria também nelas. A tela com uma linha emendada (vista mais que uma vida, REBORN_LIFE)
    do mesmo jogador no papel contrário não prova nada: a segunda metade dela pode ser a linha do evento. A emendada de
    outro nome não atrapalha (Consulate round 6 de L8YYPY3J4Iw).

    Nas lives de treino (22/12), vistos um a um nos recortes, os que saem eram falsos: M80 5/26 Fortress round 1 e
    Packer 6/5 Border round 4 (a morte do GMZ contada também como kill dele), Consulate round 6 e Kafe round 2 de
    L8YYPY3J4Iw (a kill do Atom e a do Spiritz contadas também como morte). Ficam os de verdade: com uma tela nítida no
    evento (matou e morreu em seguida) e o Tryout 5/5 Border round 1, em que o GMZ matou e o Spiritz o matou 5 s depois
    (as duas telas contra tinham a linha emendada)."""
    seen = sorted((ln for ln in lines_ if getattr(ln, "net_all", None) is not None and ln.seen >= MIN_OBS and ln.obs),
                  key=lambda ln: ln.birth)
    births = [ln.birth for ln in seen]
    size = len(NAMES)
    out: set[int] = set()
    for e in evs:
        if e.who not in NAMES or not e.lines or any(getattr(ln, "net_all", None) is None for ln in e.lines):
            continue
        i = NAMES.index(e.who)
        mine, other = (i, i + size) if e.kind == "kill" else (i + size, i)
        if max(ln.net_all[mine] for ln in e.lines) >= AGAINST_SHARP:
            continue
        tiles = {ln.tile for ln in e.lines}
        t = min(ln.birth for ln in e.lines)
        if e.kind == "morte" and (any(ln.net_all[j] >= AGAINST_HINT for ln in e.lines for j in range(size) if j != i)
                                  or sum(_label_one(ln)[1] not in (None, e.who) for ln in e.lines) >= AGAINST_TILES):
            continue                    # a rede (ou os moldes) vê outro dos nossos matando: é fogo amigo, a morte vale
        around = seen[bisect_left(births, t - AGAINST_LIFE_S):bisect_right(births, t + GROUP_GAP_S)]
        fused = {ln.tile for ln in seen[bisect_left(births, t - AGAINST_FUSED_S):bisect_right(births, t + LINE_GAP_S)]
                 if ln.seen > REBORN_LIFE and _last_seen(ln) >= t - LINE_GAP_S and ln.net_all[other] >= OTHER_ROLE}
        shows = {ln.tile for ln in around if abs(ln.birth - t) <= GROUP_GAP_S and ln.net_all[mine] >= AGAINST_HINT}
        against = {ln.tile for ln in around if ln.tile not in tiles | shows | fused and ln.birth <= t + LINE_GAP_S
                   and _last_seen(ln) >= t - LINE_GAP_S and ln.net_all[other] >= AGAINST_SHARP}
        if len(against) < AGAINST_TILES:
            continue
        if any(o.kind != e.kind and o.who == e.who and not (o.wiped_only or o.needed_only or o.order_only)
               and any(ln.tile in against for ln in o.lines) and t - AGAINST_LIFE_S <= o.t <= t + LINE_GAP_S
               for o in evs if o is not e):
            out.add(id(e))
    return out


MISNAMED_TILES = 2            # telas em que a rede dá o outro nome na mesma linha, uma delas com certeza (``_misnamed``)


def _same_place(a: Line, b: Line) -> bool:
    """As linhas de duas telas são a mesma do feed: na mesma fileira em 2 quadros ou mais e na maioria dos que as duas têm."""
    rows = {round(o.t * FPS): o.pos for o in a.obs}
    same = [rows[round(o.t * FPS)] == o.pos for o in b.obs if round(o.t * FPS) in rows]
    return sum(same) >= 2 and 2 * sum(same) > len(same)


def _misnamed(evs: list[FeedEvent], lines_: list[Line], known: set[str]) -> set[int]:
    """(0.17.63) As kills (``id``) em que os moldes leram o nome errado, por pouco, e a rede não vê o nome em nenhuma das linhas
    (``Line.net_all`` abaixo de NET_CONFIRM em todas): são a linha de outro evento. Cada uma delas, na mesma fileira e nos
    mesmos quadros (``_same_place``), tem outro nome em MISNAMED_TILES telas ou mais, o mesmo em todas e com certeza numa delas
    (AGAINST_SHARP), e uma dessas linhas já conta nele. Só vale para o nome que a rede lê na live (``known``).

    CAG 10/12 Clubhouse round 8: uma kill do Atom lida "GMZ" em duas telas, a do próprio Atom ("YOU", 0,63 contra 0,55) e
    outra com a linha apagando (0,67 contra 0,61); a rede dá 0,12 e 0,19 ao GMZ, e 0,96 ao Atom em duas das outras. M80 9/6 Kafe
    round 12: a do Kason lida "Spiritz" em duas (0,09 e 0,15), com ele já morto. A kill certa que a rede vê menos, nas
    lives de treino da medição, tem 0,59 numa das linhas (5.752 kills)."""
    size = len(NAMES)
    seen = sorted((ln for ln in lines_ if getattr(ln, "net_all", None) is not None and ln.seen >= MIN_OBS and ln.obs),
                  key=lambda ln: ln.birth)
    births = [ln.birth for ln in seen]
    counted: dict[tuple[str, str], set[int]] = {}
    for e in evs:
        if not (e.order_only or e.wiped_only or e.needed_only or e.reborn):
            counted.setdefault((e.kind, e.who), set()).update(id(ln) for ln in e.lines)
    out: set[int] = set()
    for e in evs:
        if e.kind != "kill" or e.who not in known or not e.lines:
            continue
        i = NAMES.index(e.who)
        if any(getattr(ln, "net_all", None) is None or ln.net_all[i] >= NET_CONFIRM for ln in e.lines):
            continue

        def other(ln: Line) -> bool:
            told: dict[int, list[Line]] = {}
            for o in seen[bisect_left(births, ln.birth - FEED_LIFE_S):bisect_right(births, _last_seen(ln))]:
                p = o.net_all[:2 * size]
                j = max(range(2 * size), key=lambda k: p[k])
                if o.tile != ln.tile and p[j] >= NET_CONFIRM and p[i] < NET_CONFIRM and _same_place(ln, o):
                    told.setdefault(j, []).append(o)
            if len(told) != 1:
                return False
            j, lns = next(iter(told.items()))
            mine = counted.get(("kill" if j < size else "morte", NAMES[j % size]), ())
            return (len({o.tile for o in lns}) >= MISNAMED_TILES and max(o.net_all[j] for o in lns) >= AGAINST_SHARP
                    and any(id(o) in mine for o in lns))

        if all(other(ln) for ln in e.lines):
            out.add(id(e))
    return out


def _net_backed(g: list, who: str, lines_: list[Line], by_tile: dict[int, list[Line]],
                keyof: dict) -> tuple[int, dict[int, tuple[float, int]]]:
    """A kill de ``who`` lida pelos moldes numa tela só (``g``) vale pela rede: a tela dela a lê com certeza (OTHER_SHARP,
    com a vítima de fora), na própria linha ou na continuação dela na mesma tela (a linha nova de baixo empurra a velha,
    o rastreio a perde e a acha de novo, a até PUSHED_S, numa fileira acima), outra tela dá o mesmo nome na frente na
    mesma linha física (NET_CONFIRM) e nenhuma dá outro nome nosso. Devolve o mesmo que ``_line_support``.

    Outlast 6/4 Kafe round 4: "Atom.100T -> ..." de 987,5, empurrada em 988,5 pela morte do Spiritz: na tela 6, 4 quadros
    (rede 0,68) e mais 6 na fileira de cima (0,94); na tela 8, 0,65. O round ganho ficava com 4 kills."""
    w, size = NAMES.index(who), len(NAMES)

    def net(ln: Line) -> tuple | None:
        return getattr(ln, "net_all", None)

    def kills(ln: Line, least: float) -> bool:
        p = net(ln)
        return p is not None and p[w] >= least and p[w] == max(p[:size]) and 1 - sum(p[size:2 * size]) >= OTHER_SHARP

    for ln, _ in g:
        if not ln.obs or ln.obs[0].pos != 0:
            continue
        end = _last_seen(ln)
        mine = [ln] + [o for o in by_tile.get(ln.tile, ()) if o is not ln and o.obs and o.obs[0].pos >= 1
                       and abs(o.birth - end) <= PUSHED_S and ln.seen + o.seen <= REBORN_LIFE
                       and keyof.get(id(o)) in (None, ("kill", who))]
        if not any(kills(o, OTHER_SHARP) for o in mine):
            continue
        near = [o for o in lines_ if o.tile != ln.tile and o.obs and o.obs[0].pos == 0
                and abs(o.birth - ln.birth) <= LINE_GAP_S and o.seen >= MIN_OBS]
        if any(keyof.get(id(o)) not in (None, ("kill", who)) or net(o) is not None and any(
                x >= NET_CONFIRM for j, x in enumerate(net(o)[:2 * size]) if j != w) for o in near):
            continue
        sup = {o.tile: (o.birth, 0) for o in near if kills(o, NET_CONFIRM)}
        if sup:
            return 1, sup
    return 0, {}


def _is_copy(fe: FeedEvent, evs: list[FeedEvent]) -> bool:
    """Há outra kill do mesmo jogador até REBORN_S antes desta (pode ser a mesma linha, achada de novo)."""
    return any(o is not fe and o.kind == "kill" and o.who == fe.who and 0 <= fe.t - o.t <= REBORN_S for o in evs)


def _found_above(fe: FeedEvent, evs: list[FeedEvent]) -> bool:
    """A kill cujas linhas já aparecem acima da fileira de baixo (a linha nova sempre entra embaixo), até uma vida
    depois de outra kill do mesmo jogador: é a linha velha achada de novo (JJ 12/9 tela única, Bank round 12: a do
    Spiritz de 6331,5 vista outra vez em 6335,0, na 3ª fileira, por 1 s)."""
    return (bool(fe.lines) and all(ln.obs and ln.obs[0].pos > 0 for ln in fe.lines)
            and any(o is not fe and o.kind == "kill" and o.who == fe.who and 0 < fe.t - o.t <= AGAINST_LIFE_S
                    for o in evs))


def _last_seen(ln: Line) -> float:
    """A última vez que a linha foi vista (por baixo: as observações guardadas e, depois delas, um quadro a
    cada 1/FPS)."""
    if not ln.obs:
        return ln.birth + (ln.seen - 1) / FPS
    return ln.obs[-1].t + max(0, ln.seen - len(ln.obs)) / FPS


def _tile_lines(v: list[Line], who: str) -> int:
    """(R6) Quantas linhas da kill de ``who`` a tela mostra: a trilha vista mais que a vida de uma linha (REBORN_LIFE),
    que a rede lê mal para o nome (abaixo de ``feedalt.NET_LINE_SURE``), seguiu a fileira de baixo com outras linhas
    passando por ela e não conta como outra linha quando a tela tem outra linha do grupo."""
    if len(v) < 2:
        return len(v)
    from .feedalt import NET_LINE_SURE
    w = NAMES.index(who)
    keep = [ln for ln in v if not (ln.seen > REBORN_LIFE and getattr(ln, "net_p", None) is not None
                                   and ln.net_p[w] < NET_LINE_SURE)]
    return max(1, len(keep))


def _entered_with(ln: Line, tile_lines) -> bool:
    """(R1) A linha nascida acima da fileira de baixo entrou junto (DOUBLE_GAP_S) com uma linha nova embaixo, na mesma
    tela, e não é a continuação de uma linha mais velha da tela que some nesse instante (PUSHED_S, a empurrada):
    duas linhas que entram no mesmo quadro (duas kills juntas; FaZe 5/3 Labs round 9, o Kason e o Atom em 8338,0)."""
    if not ln.obs:
        return False
    pos = ln.obs[0].pos
    if not any(o is not ln and o.obs and o.obs[0].pos < pos and abs(o.birth - ln.birth) <= DOUBLE_GAP_S
               for o in tile_lines):
        return False
    return not any(o is not ln and o.birth < ln.birth - LINE_GAP_S and abs(_last_seen(o) - ln.birth) <= PUSHED_S
                   for o in tile_lines)


def _death_seen(g: list, deaths) -> bool:
    """(R1) A kill numa tela só de quem tem a morte lida em 2 telas ou mais a até LINE_GAP_S dela: é a linha da morte
    dele lida ao contrário na tela (JJ 12/9 Villa round 9: "Raid -> Spiritz.100T" lido "Spiritz matou" na tela 0,
    com a morte do Spiritz nas telas 1, 3 e 4). A tela que mostra as duas linhas leu a kill e a morte: ele matou e
    morreu em seguida (CAG 11/4 Bank round 11, a do Hotancold na tela 7)."""
    lo = min(ln.birth for ln, _ in g) - LINE_GAP_S
    hi = max(ln.birth for ln, _ in g) + LINE_GAP_S
    mine = {ln.tile for ln, _ in g}
    near = {ln.tile for ln, _ in deaths if lo <= ln.birth <= hi}
    return not near & mine and len(near) >= 2


def _lagged(g: list, done, by_tile: dict[int, list[Line]], keyof: dict, key: tuple[str, str]) -> bool:
    """O grupo ``g`` (linhas, nota) é a linha de uma kill já aceita (``done``: as linhas de cada uma) vista atrasada
    noutras telas (LAG_MAX_S)? Sem tela em comum, as telas da aceita, olhando o feed, sem linha nova sem rótulo ou
    com o mesmo rótulo a até GROUP_GAP_S do grupo, e as do grupo sem linha com o mesmo rótulo desde pouco antes da
    aceita."""
    lines_g = [ln for ln, _ in g]
    tiles_g = {ln.tile for ln in lines_g}
    b_g = min(ln.birth for ln in lines_g)

    w = NAMES.index(key[1]); off = 0 if key[0] == "kill" else len(NAMES)

    def other(o: Line) -> bool:
        # (R3) a linha nova sem rótulo que é outra coisa: a rede não a lê como o mesmo rótulo (NET_CONFIRM) e lê
        # outro nome nosso noutro papel ou lugar com NET_CONFIRM, ou a mesma linha física (outra tela, mesma
        # fileira, a até LINE_GAP_S) tem outro rótulo (SSG 5/21 Kafe round 5: a morte do Atom de 8595,0, sem
        # rótulo na tela 6, travava a kill dele de 8592,0 vista 3 s depois nas telas 9 e 5, atrasadas)
        p = getattr(o, "net_p", None)
        if p is not None and p[off + w] < NET_CONFIRM and max(x for j, x in enumerate(p) if j != off + w) >= NET_CONFIRM:
            return True
        pos = o.obs[0].pos
        return any(m.tile != o.tile and m.obs and m.obs[0].pos == pos and abs(m.birth - o.birth) <= LINE_GAP_S
                   and keyof.get(id(m)) not in (None, key)
                   for lst in by_tile.values() for m in lst)

    def quiet(tiles: set[int], t: float, own: list[Line]) -> bool:
        mine = {id(m) for m in own}
        return not any(id(o) not in mine and o.obs and o.obs[0].pos == 0 and abs(o.birth - t) <= GROUP_GAP_S
                       and id(o) in keyof and keyof[id(o)] in (None, key)
                       and not (keyof[id(o)] is None and other(o))
                       for tile in tiles for o in by_tile.get(tile, ()))
    for h in done:
        tiles_h = {ln.tile for ln in h}
        b_h = min(ln.birth for ln in h)
        # (primeiro o que não olha as linhas das telas: quase toda kill aceita está longe do grupo)
        if not 0 < b_g - b_h <= LAG_MAX_S or tiles_g & tiles_h:
            continue
        # (as telas da aceita olhavam o feed: uma linha delas vista desde antes até depois do grupo)
        watching = any(o.birth < b_g - LINE_GAP_S and _last_seen(o) >= b_g + LINE_GAP_S
                       for tile in tiles_h for o in by_tile.get(tile, ()))
        # (R3) ou com a linha empurrada: a linha da tela some e, no mesmo instante (PUSHED_S), nasce acima da fileira de
        # baixo a continuação dela, vista até depois do grupo
        watching = watching or any(
            o.birth < b_g - LINE_GAP_S and b_g - LINE_GAP_S - PUSHED_S <= _last_seen(o) and any(
                c.obs and c.obs[0].pos >= 1 and abs(c.birth - _last_seen(o)) <= PUSHED_S
                and _last_seen(c) >= b_g + LINE_GAP_S for c in by_tile.get(tile, ()))
            for tile in tiles_h for o in by_tile.get(tile, ()))
        # (e as telas do grupo não tinham antes dele uma linha com o mesmo rótulo: aí elas já mostravam a 1ª kill, e o
        # grupo pode ser a 2ª. A linha sem rótulo de antes não trava: no Tryout 5/5 Lair round 9 era a morte do
        # Hotancold, atrasada nas telas 1 e 3 como a kill do Atom)
        before = any(b_h - LAG_MAX_S <= o.birth < b_g - LINE_GAP_S and keyof.get(id(o)) == key
                     for tile in tiles_g for o in by_tile.get(tile, ()))
        if watching and not before and quiet(tiles_h, b_g, h):
            return True
    return False


def _one_life(ln: Line, w: int) -> bool:
    """A linha da kill de ``w`` (posição em NAMES) não passa da vida de uma linha (REBORN_LIFE), contada desde que o nome aparece
    nela (``_name_shown``)? A que passa é uma emendada: o rastreio seguiu com ela na linha nova que entrou no lugar."""
    return ln.seen - (_name_shown(ln, w) - ln.birth) * FPS <= REBORN_LIFE


def _two_shown(g: list, h: list[Line], w: int) -> bool:
    """Alguma tela mostra vivas ao mesmo tempo uma linha da kill aceita ``h`` (do jogador ``w``) e uma do grupo ``g`` (linhas,
    nota)? Então são duas linhas do feed. A linha aceita emendada (``_one_life``) não prova nada."""
    return any(m.tile == ln.tile and m.birth <= ln.birth <= _last_seen(m) and _one_life(m, w) for ln, _ in g for m in h)


def _nothing_new(tiles: set[int], g: list, h: list[Line], by_tile: dict[int, list[Line]], keyof: dict,
                 key: tuple[str, str]) -> bool:
    """Nas telas ``tiles`` da kill aceita ``h`` não entrou linha nova (fileira de baixo) que possa ser a do grupo ``g``, com o
    mesmo rótulo ou sem rótulo, a até GROUP_GAP_S dele? Uma 2ª kill entra no feed de todos."""
    own = {id(m) for m in h} | {id(ln) for ln, _ in g}
    t = min(ln.birth for ln, _ in g)
    return not any(id(o) not in own and o.obs and o.obs[0].pos == 0 and abs(o.birth - t) <= GROUP_GAP_S
                   and id(o) in keyof and keyof[id(o)] in (None, key) for tile in tiles for o in by_tile.get(tile, ()))


SAME_END_SEEN = 4       # a linha achada de novo vista menos vezes que isso não prova nada (o fim da leitura corta todas juntas)


def _same_end(g: list, done, by_tile: dict[int, list[Line]], keyof: dict, key: tuple[str, str]) -> bool:
    """O grupo ``g`` (linhas, nota) é a linha de uma kill já aceita do mesmo jogador (``done``), achada de novo tarde? O feed
    segura cada linha por 5 s: a de uma 2ª kill acaba mais tarde que a da 1ª, tanto quanto nasceu depois. As linhas do grupo
    não viveram uma vida (WHOLE_S) e todas somem junto (PUSHED_S) com uma linha inteira da kill aceita, de uma tela que não
    está no grupo e em que nada de novo entrou (``_nothing_new``); e nenhuma tela mostra as duas (``_two_shown``).

    A linha entra no lugar de outra coisa, e o rastreio da tela segue com uma linha só (emendada, sem nome): o que a tela
    mostrava ali passa da vida de uma linha com a achada de novo, e ``_continues`` dizia que era outra kill. SCARZ 5/27
    Clubhouse round 6: "GMZ.100T -> Nina666.SCARZ" de 1433,0 entra na tela 6 na faixa da morte do Spiritz; a morte do GMZ
    a empurra em 1436,0, as telas 4 e 6 a acham de novo na fileira de cima, e ela some em 1438,0 com a das telas 2 e 3.
    Tryout 5/5 Lair round 9: "GMZ.100T -> Yuzus.Falcon" de 16921,0 é seguida nas telas 1, 3 e 5 desde "DROPPED DEFUSER
    FOUND" (16919,5), as telas 1 e 3 a acham de novo em 16924,5, e ela some em 16926,5 com a das telas 0 e 2. SSG 6/16 pt 1
    Fortress round 9: a do Spiritz de 5716,0 entra nas telas 4 e 5 na faixa de um aviso de 5714,0, some em 5718,0, volta em
    5718,5 e acaba em 5721,0 com a das telas 2 e 3."""
    lines_g = [ln for ln, _ in g]
    tiles_g = {ln.tile for ln in lines_g}
    b_g = min(ln.birth for ln in lines_g)
    w = NAMES.index(key[1])
    if any(ln.seen < SAME_END_SEEN or _last_seen(ln) - ln.birth >= WHOLE_S for ln in lines_g):
        return False
    for h in done:
        if not 0 < b_g - min(m.birth for m in h) <= FEED_LIFE_S or _two_shown(g, h, w):
            continue
        whole = [m for m in h if m.tile not in tiles_g and m.seen <= REBORN_LIFE and _last_seen(m) - m.birth >= WHOLE_S
                 and _nothing_new({m.tile}, g, h, by_tile, keyof, key)]
        if whole and all(any(abs(_last_seen(ln) - _last_seen(m)) <= PUSHED_S for m in whole) for ln in lines_g):
            return True
    return False


MISSED_TILES = 2        # telas que mostram a linha que faltava na outra, inteira e na hora certa (``_missed``)


def _missed(g: list[Line], near: list[Line], by_tile: dict[int, list[Line]], keyof: dict) -> list[bool]:
    """(0.17.63) Quais das linhas ``g``, nascidas juntas, são a de uma kill já contada do mesmo jogador (``near``: as linhas contadas dele
    de há pouco) que a tela delas mostrou tarde? A imagem de uma tela da grade para por uns segundos e volta: a linha que entrou nesse
    meio tempo só nasce na volta. A tela que não tinha linha nenhuma dele já é conferida (``_continues``); a que tinha a da 1ª kill,
    e perdeu a entrada da 2ª, parecia mostrar uma 3ª. São três provas:

    - MISSED_TILES outras telas ou mais mostram mais linhas dele do que a da linha até ali, a última delas inteira (WHOLE_S), e nada de
      novo aparece nelas a até GROUP_GAP_S da linha, em fileira nenhuma e com nome nenhum: uma 3ª kill entraria no feed de todos. A
      trilha que passa da 2ª para a 3ª deixa a 2ª em cima, quase sempre sem nome;
    - a tela da linha não mostra, entre a última dele e essa, outra sem nome que ainda está nela: seria a 2ª, e essa, a 3ª (``keyof``: o
      rótulo de cada linha);
    - uma das linhas de ``g``, pelo menos, não vive os 5 s dela: some com a 2ª das outras telas (REBORN_END_S, que cabe o atraso entre
      elas; SAME_END_SEEN, como em ``_same_end``). As outras podem durar mais: a tela que parou uma vez para de novo.

    SSG 6/16 pt 1 Fortress round 12: duas kills do Kason, em 6445,0 e 6446,0, nas telas 4, 5 e 7; as telas 3 e 6 pararam em 6447,0 só
    com a primeira (as notas dos quadros seguidos são iguais), e a segunda nasceu nelas em 6450,0 e 6449,5: ele ficava com 4 kills em
    vez de 3."""
    his, known = {}, {_line_key(m) for m in near}
    for m in near:
        his.setdefault(m.tile, []).append(m)
    late, ends = [], False
    for ln in g:
        shown = end = 0
        mine = his.get(ln.tile, [])
        unread = [o for o in by_tile.get(ln.tile, ()) if mine and max(m.birth for m in mine) < o.birth < ln.birth <= _last_seen(o)
                  and keyof.get(id(o)) is None and _line_key(o) not in known]
        for tile, seen in his.items() if mine and ln.obs and not unread else ():
            last = max(seen, key=lambda m: m.birth)
            if (len(seen) > len(mine) and last.birth < ln.birth - LINE_GAP_S and last.seen <= REBORN_LIFE
                    and WHOLE_S <= _last_seen(last) - last.birth and ln.birth <= _last_seen(last)
                    and not any(abs(o.birth - ln.birth) <= GROUP_GAP_S and _line_key(o) not in known for o in by_tile.get(tile, ()))):
                shown += 1
                end += abs(_last_seen(ln) - _last_seen(last)) <= REBORN_END_S
        late.append(shown >= MISSED_TILES)
        ends = ends or end >= MISSED_TILES and ln.seen >= SAME_END_SEEN and _last_seen(ln) - ln.birth < WHOLE_S
    return late if ends else [False] * len(g)


def _entered(lns: list[Line], t: float) -> bool:
    """Entrou uma linha nova no feed desta tela (``lns``, as trilhas dela) em ``t``? A nova nasce na fileira de baixo; se o rastreio
    segue a nova como se fosse a de antes, é a de antes que aparece uma fileira acima (nasce ali, ou a trilha dela sobe)."""
    return any(abs(o.birth - t) <= 1 / FPS for o in lns) or _pushes(lns, t)


def _pushes(lns: list[Line], t: float) -> bool:
    """Alguma linha desta tela subiu uma fileira em ``t``, empurrada por uma nova? (a trilha dela sobe, ou outra nasce acima)"""
    return any(o.obs and (o.obs[0].pos >= 1 and abs(o.birth - t) <= PUSHED_S
                          or any(b.pos > a.pos and abs(b.t - t) <= PUSHED_S for a, b in zip(o.obs, o.obs[1:]))) for o in lns)


def _rest_of(rest: list[Line], head: list[Line], by_tile: dict[int, list[Line]]) -> bool:
    """(0.17.60) As linhas ``rest`` são só o fim das linhas de uma kill (``head``) do mesmo jogador, que o rastreio perdeu e achou de
    novo na fileira de baixo? ``by_tile``: todas as trilhas de cada tela.

    O aviso grande do jogo ("YOUR TEAM DROPPED THE DEFUSER") passa por cima da metade esquerda do feed. A linha que está ali muda de
    desenho quando ele some, e a trilha dela se parte em duas. Enquanto ele tapa o nome, quase nenhuma tela o lê, e as regras que
    querem o nome em cada tela (``_continues``, ``_held``, ``_same_end``) não ligam as duas metades. A prova daqui não olha nome
    nenhum, só a física do feed. Em cada tela do ``rest``:

    - o feed segura cada linha por 5 s (FEED_LIFE_S): ele some quando a linha que entrou com a kill tinha que sumir. Em metade das
      telas ou mais, a própria tela mostra uma linha entrando naquela hora (``_entered``);
    - a trilha que ela seguia na fileira de baixo já estava lá e acaba logo antes de ele nascer (REBORN_TRACK_S);
    - nada sobe quando ele nasce (``_pushes``) nem aparece ao lado da linha da kill: uma kill nova empurraria a velha para cima, e
      ficaria os 5 s dela.

    As duas metades podem estar em leituras diferentes (a de sempre e a com os nicks aprendidos): por isso vale também em
    ``_add_extra`` e em ``_fill_kills``. Tryout 5/5 Chalet round 12, "Atom.100T -> DOKIsan.G2": entra em 9635,5, o aviso some em
    9639,5 e ela em 9640,5; uma leitura só contava o começo, a outra só o fim, e o Atom ficava com 2 kills. Labs round 10, "Kason ->
    Solotov.Falcon", o mesmo: de 13454,5 a 13459,5, achada de novo em 13458,5."""
    if not rest or not head or any(not ln.obs or ln.obs[0].pos != 0 or _last_seen(ln) - ln.birth >= WHOLE_S for ln in rest):
        return False
    # a linha da kill que já subiu uma fileira tem outra embaixo dela, e linha nenhuma desce: o fim visto na fileira de baixo é da outra
    # (duas kills do mesmo jogador a até 2 s uma da outra, a 2ª com o nome tampado pelo aviso)
    if any(o.pos >= 1 for m in head for o in m.obs):
        return False
    first, proved = min(m.birth for m in head), 0
    for ln in rest:
        into = _last_seen(ln) - FEED_LIFE_S              # quando a linha que some agora entrou
        if not (first < ln.birth and -LINE_GAP_S <= into - first <= GROUP_GAP_S):
            return False
        if any(m.tile == ln.tile and m.seen <= REBORN_LIFE and m.birth <= ln.birth <= _last_seen(m) for m in head):
            return False
        lns = [o for o in by_tile.get(ln.tile, ()) if _line_key(o) != _line_key(ln)]
        if _pushes(lns, ln.birth) or not any(
                o.obs and o.obs[-1].pos == 0 and o.birth <= into + 1 / FPS and 0 < ln.birth - _last_seen(o) <= REBORN_TRACK_S
                for o in lns):
            return False
        came = _entered(lns, into)
        # a tela que viu a linha da kill entrar bem antes disso, sem nada entrando ali, mostra outra kill: o feed cortado (o placar,
        # a grade trocando) some junto em todas as telas, com qualquer atraso entre elas
        own = [m.birth for m in head if m.tile == ln.tile]
        if own and not came and min(abs(into - b) for b in own) > LINE_GAP_S:
            return False
        proved += came
    return 2 * proved >= len(rest)


LATE_NAME_S = 1.0       # o nome que só aparece tanto tempo depois de a linha nascer: ela nasceu com outra coisa no lugar
LATE_NAME = 0.50        # a nota do nome para ele estar à vista num quadro (nos moldes ou na segunda leitura) ...
LATE_NAME_JUMP = 0.20   # ... e o tanto que ela sobe dos quadros de antes


def _name_shown(ln: Line, w: int) -> float:
    """A hora em que o nome ``w`` (posição em NAMES) aparece como quem matou na linha ``ln``: o nascimento dela, ou o primeiro
    quadro com ele, quando antes só havia outra coisa ali (LATE_NAME_S). O nome que já está na 1ª leitura vale desde o
    nascimento, também na linha do estouro (BURST_S), que nasce até 1 s antes de ser lida."""
    reads: dict[float, float] = {}
    for o in [*ln.obs, *(ln.alt or ())]:
        reads[o.t] = max(reads.get(o.t, 0.0), float(o.names[w][2]))
    times = sorted(reads)
    at = next((t for t in times if reads[t] >= LATE_NAME), None)
    before = [reads[t] for t in times if at is not None and t < at]
    if not before or at - ln.birth < LATE_NAME_S or reads[at] - max(before) < LATE_NAME_JUMP:
        return ln.birth
    return at


def _late_name(g: list, done, by_tile: dict[int, list[Line]], keyof: dict, key: tuple[str, str]) -> int | None:
    """O grupo ``g`` (linhas, nota) tem a linha de uma kill já aceita do mesmo jogador (``done``) que nasceu antes da hora?
    Devolve quantas kills o grupo tem sem ela (0: é só ela), ou None se não tem. O aviso do jogo na altura da fileira de baixo
    do feed vira uma linha, e a kill que entra logo depois no lugar dele é seguida como a mesma: ela fica com o nascimento do
    aviso, longe (GROUP_GAP_S) das telas em que a linha nasceu certa. Em todas as telas da aceita, o nome só aparece
    (``_name_shown``) a até GROUP_GAP_S do grupo, ou depois dele: as duas nascem juntas; e não entra outra linha nova nelas
    (``_nothing_new``).

    OL 9/1 Border round 4: "PLANTED THE DEFUSER" em 4257,0 nas 5 telas; "GMZ.100T -> Trevmak" entra em 4258,5 na faixa
    dele nas telas 3, 4 e 5 (a kill de "4257,0") e nasce sozinha em 4259,0 nas telas 2 e 4: o GMZ ficava com 3 kills em vez
    de 2.

    A tela que mostra duas linhas vivas ao mesmo tempo, da aceita e do grupo juntos, tem outra kill além dela, por mais
    comprida que seja a da aceita (a do aviso já nasce com quadros a mais, e o rastreio segue com ela pela 2ª kill). Aí o
    grupo só perde a linha da aceita se uma tela que não a tinha a mostra nascendo com o nome (LINE_GAP_S), e as outras
    contam. 5F 6/3 Lair round 6: "PLANTED THE DEFUSER" em 1322,5, "GMZ.100T -> FG.5F" em 1324,5 e "GMZ.100T -> Fenz.5F" em
    1325,5; nas telas 0 e 4 a 1ª é seguida desde o aviso, por 17 quadros."""
    w = NAMES.index(key[1])
    b_g = min(ln.birth for ln, _ in g)
    for h in done:
        if not 0 < b_g - min(m.birth for m in h) <= LAG_MAX_S:
            continue
        named, tiles_h = min(_name_shown(m, w) for m in h), {m.tile for m in h}
        if named < b_g - GROUP_GAP_S or not _nothing_new(tiles_h, g, h, by_tile, keyof, key):
            continue
        tiles: dict[int, list[Line]] = {}
        for ln in [*h, *(ln for ln, _ in g)]:
            tiles.setdefault(ln.tile, []).append(ln)
        shown = max(_together(v) for v in tiles.values())
        if shown < 2:
            if all(_one_life(m, w) for m in h):         # (na emendada pode ter entrado a 2ª kill)
                return 0
        elif any(ln.tile not in tiles_h and abs(ln.birth - named) <= LINE_GAP_S for ln, _ in g):
            return shown - 1
    return None


REGRID_S = 10.0         # a grade de antes e a de depois da troca: as telas com linha a até isto da kill


def _regridded(g: list, done, by_tile: dict[int, list[Line]]) -> bool:
    """O grupo ``g`` (linhas, nota) é a linha de uma kill já aceita do mesmo jogador (``done``) que estava no feed quando a
    grade trocou de tamanho (a lista de canais do Discord aberta ou fechada no meio do round): as telas da grade nova são
    outras e a linha nasce de novo nelas. A grade trocou se nenhuma tela com linha de REGRID_S antes da kill aceita até o
    fim dela tem linha do nascimento do grupo até REGRID_S depois. E as duas juntas não passam da vida de uma linha
    (REBORN_LIFE): a de uma 2ª kill duraria os 5 s dela depois da troca.

    Desde que a grade pequena é lida (MIN_TILE_W, 0.17.49): antes só a normal contava a kill."""
    lines_g = [ln for ln, _ in g]
    b_g = min(ln.birth for ln in lines_g)
    end_g = max(_last_seen(ln) for ln in lines_g)

    def seen(lo: float, hi: float) -> set[int]:
        return {tile for tile, lns in by_tile.items() if any(o.birth <= hi and _last_seen(o) >= lo for o in lns)}
    for h in done:
        b_h, end_h = min(ln.birth for ln in h), max(_last_seen(ln) for ln in h)
        if (b_h < b_g <= b_h + REBORN_WINDOW_S and end_h < b_g and end_g - b_h <= REBORN_LIFE / FPS
                and not seen(b_h - REGRID_S, end_h) & seen(b_g, b_g + REGRID_S)):
            return True
    return False


HELD_TILES = 2          # telas que seguiram a linha da kill aceita sem quebra por cima do nascimento da "nova"
HELD_LATE_S = 1.5       # com uma tela só que a seguiu, o grupo nasce pelo menos isto depois da kill aceita
HELD_LIFE = 16          # quadros da linha seguida: mais que isso é uma emendada (duas linhas tomadas como uma)


def _held(g: list, done, by_tile: dict[int, list[Line]], keyof: dict | None = None) -> bool:
    """O grupo ``g`` (linhas, nota) é a linha de uma kill já aceita do mesmo jogador (``done``), que as telas dele perderam
    e acharam de novo na fileira de baixo? HELD_TILES outras telas ou mais seguiram a linha aceita sem quebra, na fileira
    de baixo, desde antes até depois do nascimento do grupo, e nenhuma linha nova entrou nelas: a kill nova apareceria no
    feed de todos e empurraria a velha para cima. As telas do grupo também mostravam a linha aceita, já sumida. Uma tela
    só que a seguiu basta quando todas as do grupo somem junto com ela (PUSHED_S), HELD_LATE_S ou mais depois de o grupo
    nascer mais tarde: a linha de uma 2ª kill duraria esse tanto a mais. E a tela do grupo que mostra a linha da aceita
    empurrada para cima no nascimento dele (``keyof``: o mesmo rótulo, a até PUSHED_S) mostra as duas ao mesmo tempo: são
    duas kills, e as telas que "seguiram" a 1ª a emendaram na 2ª.

    ELI 5/28 Consulate round 5: "Atom.100T -> tucanq" de 4472,0, atrás do aviso "DROPPED DEFUSER FOUND", quebrada em
    4474,5 nas telas 4, 5 e 8 e seguida inteira pela tela 7, todas até 4479,0: o Atom ficava com 2 kills e o round com
    6."""
    lines_g = [ln for ln, _ in g]
    tiles_g = {ln.tile for ln in lines_g}
    b_g = min(ln.birth for ln in lines_g)
    if any(ln.obs and ln.obs[0].pos != 0 for ln in lines_g):
        return False
    if keyof and any(o.obs and o.obs[0].pos >= 1 and abs(o.birth - ln.birth) <= PUSHED_S
                     and keyof.get(id(o)) is not None and keyof.get(id(o)) == keyof.get(id(ln))
                     for ln in lines_g for o in by_tile.get(ln.tile, ())):
        return False
    for h in done:
        b_h = min(ln.birth for ln in h)
        if not 0 < b_g - b_h <= LAG_MAX_S:
            continue
        if any(not any(o.tile == t and _last_seen(o) <= ln.birth + PUSHED_S for o in h)
               for t, ln in ((ln.tile, ln) for ln in lines_g)):
            continue
        held, together = 0, False
        for tile, lns in by_tile.items():
            if tile in tiles_g:
                continue
            whole = [o for o in lns if o.obs and abs(o.birth - b_h) <= GROUP_GAP_S and _last_seen(o) >= b_g + LINE_GAP_S
                     and o.seen <= HELD_LIFE and all(x.pos == 0 for x in o.obs)]
            if whole and not any(o not in whole and o.obs and abs(o.birth - b_g) <= GROUP_GAP_S and o.birth > b_h + GROUP_GAP_S
                                 for o in lns):
                held += 1
                together = together or any(all(abs(_last_seen(o) - _last_seen(ln)) <= PUSHED_S for ln in lines_g)
                                           for o in whole)
        if held >= HELD_TILES or (together and b_g - b_h >= HELD_LATE_S):
            return True
    return False


# Duas kills seguidas do mesmo jogador (``_double``): as duas linhas nascem a menos de GROUP_GAP_S e caem no mesmo
# grupo; o rastreio de várias telas toma a 2ª pela 1ª ("GMZ.100T [arma] ..." nas duas), e o grupo dava 1 kill (a 2ª
# maior contagem por tela). WC 5/22 Labs round 11: "GMZ -> kanzen" e, 1,5 s depois, "GMZ -> Bad04", as duas na
# tela 4 e na tela 3 (a 1ª subida, renascida na fileira 1); SSG 5/21 Kafe round 4: o Atom, telas 6 e 7.
DOUBLE_NET = 0.40       # a rede (média da linha) dá o nome como quem matou (NET_CONFIRM) e nenhum nosso como vítima
DOUBLE_GAP_S = 0.5      # as duas linhas da tela nascem pelo menos isso separadas


def _double(g, who: str, by_tile: dict[int, list[Line]] | None, keyof: dict) -> bool:
    """O grupo de kill de ``who`` é de duas kills: pelo menos 2 telas mostram, no tempo do grupo, duas linhas
    diferentes vivas juntas (a 2ª nasce DOUBLE_GAP_S depois da 1ª, com a 1ª ainda viva), cada uma do grupo ou sem
    rótulo com a rede dando ``who`` como quem matou (DOUBLE_NET) e nenhum nome nosso como vítima; e nenhuma linha
    de outro rótulo (outra kill ou morte nossa) nasce nesse tempo em nenhuma tela: a linha velha subida e
    renascida (REBORN_*) com outra linha embaixo seria lida como duas."""
    if not by_tile:
        return False
    key = ("kill", who)
    w = NAMES.index(who)
    t_lo = min(ln.birth for ln, _ in g) - LINE_GAP_S
    t_hi = max(ln.birth for ln, _ in g) + LINE_GAP_S
    in_g = {id(ln) for ln, _ in g}

    def ok(o: Line) -> bool:
        if id(o) in in_g:
            return True
        if id(o) not in keyof or keyof[id(o)] not in (None, key):
            return False
        p = getattr(o, "net_p", None)
        return p is not None and p[w] >= DOUBLE_NET and max(p[5:]) < DOUBLE_NET

    earlier = [o for lns in by_tile.values() for o in lns if o.birth < t_lo and keyof.get(id(o)) == key]
    shows = 0
    for lns in by_tile.values():
        if any(t_lo <= o.birth <= t_hi and keyof.get(id(o)) not in (None, key) for o in lns if id(o) in keyof):
            return False
        c = [o for o in lns if t_lo <= o.birth <= t_hi and ok(o) and not _pushed(o, lns, t_lo)
             and not _found_again(o, earlier)]
        # (a linha que pisca atrás de um aviso do jogo, achada de novo nos quadros em que o rastreio a perdeu, é a mesma:
        # Tryout 5/5 Border round 9, a kill do Kason atrás do "DROPPED THE DEFUSER" nas telas 1 e 3)
        c = [o for o in c if not _refound(o, c)]
        if any(b.birth - a.birth >= DOUBLE_GAP_S and b.birth <= _last_seen(a) and not _swapped(a, b) for a in c for b in c):
            shows += 1
    return shows >= 2


def _pushed(o: Line, lns: list[Line], t_lo: float) -> bool:
    """A linha ``o`` nasce acima da fileira de baixo (posição >= 1) no instante em que some uma linha da mesma tela
    nascida antes do grupo: é a linha velha subida pela nova (o rastreio pôs a nova na faixa da velha e abriu outra
    para a velha). FaZe 5/3 Labs round 10: a kill do Kason de 8585,5, subida em 8588,5, contava como a 2ª kill da
    linha nova de 8589,0 (``_double``)."""
    if not o.obs or o.obs[0].pos < 1:
        return False
    return any(p is not o and p.birth < t_lo and abs(_last_seen(p) - o.birth) <= PUSHED_S for p in lns)


def _found_again(o: Line, earlier: list[Line]) -> bool:
    """A linha ``o`` some no mesmo instante que uma linha inteira do mesmo jogador, nascida antes noutra tela: é a linha
    velha que esta tela perdeu e achou de novo. SECRET 5/28 Border round 9: a kill do Atom de 4686,5 some em 4691,5
    nas telas 3 e 4; as linhas de 4689,0 das telas 1 e 2 somem junto, e contavam como outra kill ao lado da de 4689,5."""
    return any(_last_seen(p) - p.birth >= WHOLE_S and _last_seen(o) - o.birth < WHOLE_S
               and abs(_last_seen(p) - _last_seen(o)) <= PUSHED_S for p in earlier)


PUSHED_S = 0.5          # a linha subida nasce a até isto do último quadro da velha (``_pushed``)
WHOLE_S = 4.0           # a linha vista por pelo menos isto viveu inteira (o feed segura cada uma por 5 s)
FEED_LIFE_S = 5.0       # a vida de uma linha no feed (11 quadros)
ONCE_TILES = 2          # telas que seguiram a linha da kill de antes e mostram uma linha nova só (``_shown_once``)


def _shown_once(g, who: str, done, counted: list[Line], by_tile: dict[int, list[Line]], keyof: dict) -> bool:
    """As linhas do grupo de kill ``g`` (linhas, nota) de ``who``, que nasce com a linha de outra kill dele ainda no feed
    (``done``: as linhas de cada kill aceita dele; ``counted``: essas e as cópias delas), são de uma kill só? A kill nova
    empurra a velha para cima; a tela que perde a velha nessa hora a acha de novo em cima da nova, e mostra duas linhas do
    grupo: a kill velha contava outra vez.

    Quem diz são as telas que seguiram a velha sem quebra por cima do nascimento da nova: nelas não há resto. ONCE_TILES ou
    mais delas mostram uma linha nova só, na fileira de baixo, até o fim do grupo, e nenhuma mostra duas. A trilha que passa
    da vida de uma linha (FEED_LIFE_S) é uma emendada (duas linhas tomadas como uma) e não prova nada, nem a tela com uma
    linha nova de outro nome nessa hora. A linha velha que uma dessas telas perdeu mais tarde e achou de novo (``_continues``)
    não é nova.

    DZ Acad 6/11 Labs round 3: "Hotancold -> Kiru4KT" (7487,5) e "Hotancold -> Koshi" (7490,5); as telas 16 e 19 mostram a do
    Kiru4KT apagando em cima da outra, e as telas 18 e 20, que a seguiram até 7492, só uma linha nova: 3 kills em vez de 2.
    WC 6/14 Kafe round 5: as do GMZ, 1258,0 e 1260,0, igual."""
    key = ("kill", who)
    lo, hi = min(ln.birth for ln, _ in g), max(ln.birth for ln, _ in g)
    old = [m for h in done for m in h if m.birth < lo <= _last_seen(m)]
    if not old:
        return False
    seen = {id(m) for m in counted}
    once = 0
    for tile in {m.tile for m in old}:
        mine = [m for m in old if m.tile == tile]
        lns = [o for o in by_tile[tile] if id(o) in keyof and id(o) not in seen]
        his = [o for o in lns if keyof[id(o)] in (None, key)]
        new = [o for o in lns if lo - LINE_GAP_S <= o.birth <= hi + LINE_GAP_S
               and not (o.obs and o.obs[0].pos >= 1 and _continues(o, mine, his))]
        if not new or not any(min(o.birth for o in new) < _last_seen(m) for m in mine):
            continue
        if sum(keyof[id(o)] in (None, key) for o in new) >= 2:
            return False
        o = new[0]
        if (len(new) == 1 and keyof[id(o)] == key and o.obs and o.obs[0].pos == 0 and _last_seen(o) >= hi
                and all(_last_seen(m) - m.birth <= FEED_LIFE_S + 1 / FPS for m in (o, *mine))):
            once += 1
    return once >= ONCE_TILES


def _frames(ln: Line) -> list[float]:
    """As horas em que a linha foi vista: as observações guardadas e, depois delas, um quadro a cada 1/FPS (como em
    ``_last_seen``)."""
    if not ln.obs:
        return [ln.birth + i / FPS for i in range(ln.seen)]
    return [o.t for o in ln.obs] + [ln.obs[-1].t + i / FPS for i in range(1, ln.seen - len(ln.obs) + 1)]


SWAP_NET = 0.80          # a rede tem certeza de quem matou no recorte de antes de o rastreio passar para outra (``_swapped``)


def _swapped(m: Line, ln: Line) -> bool:
    """(0.17.63) ``ln`` é a linha que a trilha ``m`` (da mesma tela, nascida antes) seguia até outra entrar embaixo e a empurrar?
    A linha nova entra embaixo e a velha só sobe: quando ``ln`` nasce acima da ``m``, que não subiu, o rastreio seguiu a linha
    nova e achou a velha de novo em cima. Se a nova não é do mesmo jogador, as duas trilhas são uma kill só: a rede dá o nome
    dele com SWAP_NET no recorte da ``m`` de antes de ``ln`` nascer e, no último de depois, menos de NET_CONFIRM a ele e
    NET_KNOWN ou mais a outro dos nossos, matando, ou a qualquer um deles morrendo. Só a nota baixa não basta: o recorte
    borrado também a tem, e a linha pode ser a 2ª kill dele, que empurrou a 1ª. Sem os dois recortes não dá para saber.

    SSG 9/20 Fortress round 8: a kill do Kason entra em 1811,0 e, 1 s depois, a morte dele; na tela 4 a trilha da kill passou
    para a morte, a kill voltou na fileira 1, e o Kason ficava com 3 kills em vez de 2. TL 11/1 Kafe round 10: a do Atom e, em
    seguida, a do Kason, na tela 9; o round ia a 6 kills e saía com "?"."""
    if m is ln or not getattr(m, "alt_net", False) or not m.obs or not ln.obs or not m.birth < ln.birth <= _last_seen(m):
        return False
    rows = [o.pos for o in m.obs if o.t <= ln.birth + 0.01]
    if not rows or ln.obs[0].pos <= rows[-1]:
        return False
    before, after = ([o.names for o in m.alt or () if (o.t < ln.birth - 0.01) is early] for early in (True, False))
    if not before or not after:
        return False
    w = max(range(len(NAMES)), key=lambda i: before[-1][i][2])
    other = max(max(victim, 0.0 if i == w else killer) for i, (victim, _, killer, _) in enumerate(after[-1]))
    return before[-1][w][2] >= SWAP_NET and after[-1][w][2] < NET_CONFIRM and other >= NET_KNOWN


def _side_by_side(m: Line, ln: Line) -> bool:
    """(0.17.57) As duas trilhas da mesma tela, a 2ª nascida antes de a 1ª acabar, são duas linhas do feed? São, se algum
    quadro mostra as duas, ou se juntas passam da vida de uma linha (REBORN_LIFE). Senão a 2ª é a 1ª nos quadros em que o
    rastreio a perdeu: vs DZ 6/11 Border round 11, tela 19, "GMZ.100T -> Shuttle.DZ" seguida de 2621,0 a 2626,0 com dois
    quadros faltando, e outra trilha justo nesses dois quadros. A kill contava duas vezes. Nem a 1ª que passou a seguir a
    linha que entrou embaixo, com a 2ª no lugar dela (``_swapped``)."""
    if _swapped(m, ln):
        return False
    if m is ln or m.seen + ln.seen > REBORN_LIFE:
        return True
    ts = _frames(m)
    return any(abs(t - x) < 0.5 / FPS for t in _frames(ln) for x in ts)


def _together(lines_: list[Line]) -> int:
    """O máximo de linhas (de uma tela) vivas ao mesmo tempo."""
    return max(sum(m.birth <= ln.birth <= _last_seen(m) and _side_by_side(m, ln) for m in lines_) for ln in lines_)


def _over(up: Line, low: Line) -> int:
    """Os quadros em que a tela mostra a linha ``up`` em cima da ``low`` (0 se algum mostra o contrário, ou as duas na mesma
    fileira). Depois das observações guardadas (KEEP_OBS), a fileira da ``up`` é a última guardada ou mais acima: a linha só sobe no
    feed. Isso vale até o fim da vida de uma linha (REBORN_LIFE): a trilha mais comprida é de duas linhas emendadas."""
    if up.tile != low.tile or not up.obs or not low.obs:
        return 0
    rows, last, end = {o.t: o.pos for o in up.obs}, up.obs[-1], _last_seen(up) + 0.5 / FPS
    n = 0
    for o in low.obs:
        if o.t in rows:
            if rows[o.t] <= o.pos:
                return 0
            n += 1
        elif last.t < o.t <= end and last.pos > o.pos and up.seen <= REBORN_LIFE:
            n += 1
    return n


def _chain(lines_: list[Line]) -> int:
    """(0.17.63) Quantas linhas diferentes do feed há entre as ``lines_`` (de uma tela), pela ordem delas: a que nasceu antes em cima
    da que nasceu depois (``_over``, STACK_FRAMES), uma atrás da outra, mesmo que a 1ª já tenha saído quando a última entra. O
    rastreio só segue as 4 fileiras de baixo, e com outra linha no meio (a morte de um companheiro) nunca há 4 kills vivas
    ao mesmo tempo (``_together``). A linha velha achada de novo não aumenta a conta: ela nasce depois e fica em cima. A de fogo
    amigo, colada na nossa e lida como dela, também não (``_one_color``).

    C9 9/23 Lair round 2: três kills do Hotancold, a morte do Kason e a 4ª kill do Hotancold em 4 s: 3 kills em vez de 4."""
    lns = sorted((ln for ln in lines_ if ln.obs and not _one_color(ln)), key=lambda ln: (ln.birth, -ln.obs[0].pos))
    best: list[int] = []
    for i, low in enumerate(lns):
        best.append(1 + max((best[j] for j in range(i) if _over(lns[j], low) >= STACK_FRAMES), default=0))
    return max(best, default=0)


def _one_color(ln: Line) -> bool:
    """Os dois nomes da linha têm a mesma cor (SAME_TEAM_CUT), e a rede, se a leu, não dá um dos nossos só como quem matou
    (NET_CONFIRM; a cor de uma tela sozinha também erra)?"""
    p, n = getattr(ln, "net_all", None), len(NAMES)
    return (ln.side_apart is not None and abs(ln.side_apart) < SAME_TEAM_CUT
            and (p is None or max(p[:n]) < NET_CONFIRM or max(p[n:2 * n]) >= NET_CONFIRM))


def _behind(lines_: list[Line], done) -> int:
    """Quantas das kills já contadas do mesmo jogador (``done``) a tela das ``lines_`` pode ter mostrado só agora: ela não tem linha
    nenhuma delas, e a 1ª das ``lines_`` nasce até LAG_MAX_S depois. A linha da kill de antes, na tela atrasada, não é outra da pilha
    (``_chain``)."""
    first = min(lines_, key=lambda ln: ln.birth)
    return sum(all(m.tile != first.tile for m in h) and 0 <= first.birth - min(m.birth for m in h) <= LAG_MAX_S for h in done)


def _in_pile(lines_: list[Line], pile: list[Line], n: int) -> bool:
    """A kill das ``lines_`` é uma da pilha de ``n`` kills do mesmo jogador (``pile``, ``FeedEvent.piled``): a última, que as telas
    atrasadas mostram até LAG_MAX_S depois? Nenhuma dessas telas mostra, com ela, mais linhas do que as ``n`` já contadas."""
    births = [ln.birth for ln in pile]
    if not lines_ or not min(births) <= min(ln.birth for ln in lines_) <= max(births) + LAG_MAX_S:
        return False
    return all(any(m.tile == tile for m in pile) and _chain([m for m in (*pile, *lines_) if m.tile == tile]) <= n
               for tile in {ln.tile for ln in lines_})


def _continues(ln: Line, before: list[Line], tile_lines: list[Line]) -> bool:
    """``ln`` é a mesma linha do feed de uma das linhas ``before`` (com o mesmo rótulo, já contadas), renascida
    (``REBORN_TRACK_S``) ou vista atrasada numa tela que não a tinha (``REBORN_END_S``)? ``tile_lines``: as
    linhas da tela de ``ln`` sem rótulo ou com o mesmo rótulo dela."""
    same = [m for m in before if m.tile == ln.tile]
    if not same:
        # a linha que a tela mostrava na mesma fileira até logo antes (sem rótulo, ou com o dela sem contar):
        # se, junto com ``ln``, passa da vida de uma linha, ``ln`` é outra linha do feed
        if ln.obs and any(o is not ln and o.obs and o.birth < ln.birth
                          and 0 <= ln.birth - _last_seen(o) <= REBORN_TRACK_S and o.obs[-1].pos <= ln.obs[0].pos
                          and o.seen + ln.seen > REBORN_LIFE for o in tile_lines):
            return False
        return any(abs(_last_seen(ln) - _last_seen(m)) <= REBORN_END_S and ln.seen < m.seen <= REBORN_LIFE
                   for m in before)
    alive = {id(m) for m in same if _last_seen(m) >= ln.birth}
    if alive:
        # vivas juntas na tela: outra linha do feed. Menos a linha velha achada de novo (nascida acima da
        # fileira de baixo: linha nova sempre entra embaixo) com uma das contadas já sumida: ela continua a
        # que sumiu (CAG 12/4 Villa round 8: a 2ª kill da dupla do Kason, empurrada para cima pela morte dele,
        # renascia com a 1ª ainda viva e virava uma 3ª kill)
        if not (ln.obs and ln.obs[0].pos >= 1) or len(alive) == len(same):
            return False
        same = [m for m in same if id(m) not in alive]
    # sumidas juntas: a mais nova (a de baixo, a que a linha nova empurra para cima) é a que continua
    # (Packer 5/24 Bank round 6: as duas kills do Atom somem no mesmo quadro e a cópia é da 2ª)
    m = max(same, key=lambda m: (_last_seen(m), m.birth))
    if ln.birth - _last_seen(m) > REBORN_TRACK_S or m.seen + ln.seen > REBORN_LIFE:
        return False
    # a linha só sobe no feed: a cópia nasce na fileira onde a anterior foi vista por último ou acima
    return not (ln.obs and m.obs) or ln.obs[0].pos >= m.obs[-1].pos


def _order_only(pending: list[tuple[str, str, list]], accepted: list[Line]) -> list[FeedEvent]:
    """Duas linhas que entram juntas na mesma tela (uma kill dupla, uma troca): a mais velha (em
    cima) às vezes só é lida nessa tela, com nota abaixo de SINGLE_*. Ela vale para ordenar o
    primeiro duelo (``order_only``), sem contar como kill nem como morte, se nasceu a menos de
    ``ORDER_ONLY_GAP_S`` de uma linha aceita da mesma tela, acima dela, com nota de pelo menos
    ``ORDER_ONLY_MIN``. M80 6/15 Fortress round 5: a morte do Kason (0,74 numa tela) entrou junto
    com a do Spiritz, que estava embaixo; o primeiro duelo saía "Spiritz OPD" no lugar de "Kason
    OPD". Nas lives de junho, 10 primeiros duelos a mais certos, nenhum a menos."""
    out = []
    for kind, who, g in pending:
        for ln, q in g:
            if not ln.obs or q[0] < ORDER_ONLY_MIN:
                continue
            if any(m.tile == ln.tile and m is not ln and m.obs and abs(m.birth - ln.birth) <= ORDER_ONLY_GAP_S
                   and m.obs[0].pos < ln.obs[0].pos for m in accepted):
                out.append(FeedEvent(ln.birth, kind, who, 1, 1, {ln.tile: (ln.birth, -ln.obs[0].pos)},
                                     order_only=True, lines=(ln,)))
                break
    return out


# Nome do jogador na coluna "Nome" do primeiro duelo (a planilha do analista usa "Gomez", não "GMZ").
OPENING_NAMES = {"GMZ": "Gomez"}
OPK, OPD = "OPK", "OPD"


@dataclass
class RoundKills:
    """Kills e mortes do nosso time num round (pelo kill feed)."""
    kills: dict[str, int] = field(default_factory=dict)
    died: set[str] = field(default_factory=set)
    events: list[FeedEvent] = field(default_factory=list)
    # plant ou desativação nossa no round (objective.decide): (jogador, "plant"/"defuse"), com o
    # jogador None quando não deu para saber quem; () nenhum; None = não lido (leitura antiga)
    objective: tuple | None = None
    # de onde veio o nome de quem desativou, ou por que ficou "?" (``replaycard.apply``, na live de
    # uma tela só com o replay lido, e ``replaycard.apply_grid``, na grade); de onde veio o nome do
    # Objetivo com o dono da tela verificado (``objective._checked``); "" sem nada a dizer
    objective_note: str = ""
    # round perdido com "YOUR TEAM HAS BEEN ELIMINATED" no banner: as mortes que só o banner deu
    # (o feed não mostrou), já em ``died``
    wiped: list[str] = field(default_factory=list)
    # de onde vieram as mortes de ``wiped``: "banner" (o motivo lido nele ou, na live de uma tela
    # só, a última morte junto com ele), "ícone do placar" (a mira na linha do tempo) ou, desde a 0.17.63, "plant deles"
    # (``_wiped_after_plant``)
    wiped_by: str = "banner"
    # linhas que só ordenam o primeiro duelo (``_order_only``), fora de ``events``; a que vira o
    # primeiro duelo conta em ``kills`` ou ``died`` (``decide``)
    order_only: list[FeedEvent] = field(default_factory=list)
    # o que o TAB (o placar aberto pelo jogador, live de uma tela só) diz do round, quando há o
    # retrato do fim dele e o do round anterior (``tabkd.apply``): {"kills": {jogador: n}, "died":
    # [jogadores], "mortes_deles": n (as dos 5 adversários no round), "t": hora do retrato,
    # "motivo": por que não consertou}; None sem TAB
    tab: dict | None = None
    # round em que a conta do feed não fechava e o TAB consertou: os kills como o feed leu
    # (``kills`` passa a ser o do TAB)
    feed_kills: dict | None = None
    # as mortes que só o TAB deu, já em ``died`` (só no 1º round do mapa: ``tabkd.apply``)
    tab_died: list[str] = field(default_factory=list)
    # o primeiro duelo aconteceu antes do começo do vídeo, e o TAB prova que faltam kills no feed (``tabkd.apply``)
    # (e, na grade, o começo da ação que ficou sem leitura: ``mark_unread``)
    start_cut: bool = False
    # o começo do round não está no vídeo (``_start_missing``): kills e primeiro duelo só do que
    # aparece nele
    start_missing: bool = False
    # live de uma tela só: a 1ª linha do feed no round foi fogo amigo deles (um adversário matando
    # outro, ``feedocr.their_teamkills``), antes da 1ª linha com um dos nossos: a hora dela. O
    # primeiro duelo continua o da 1ª linha com um dos nossos (``their_teamkill_notes``); None se não
    their_teamkill: float | None = None
    # grade: o round ganho por eliminação ficou com 4 kills e a linha do banner tem candidata a última kill abaixo da
    # folga da ÚLTIMA-F (``_last_hint``): (jogador, hora), para o aviso de ``round_doubts``; None se não
    last_hint: tuple | None = None
    # grade, leituras da 0.17.39 em diante (os 10 ícones da barra, ``icones``): o primeiro duelo pelos ícones,
    # quando a 1ª morte do round (nossa ou deles) veio antes da 1ª linha do feed (``_icon_rules``): (jogador, OPK/OPD);
    # None = o do feed
    icon_opening: tuple | None = None
    # o primeiro duelo dado pelo analista para esta live (``video.OPENING_FIXES``): (Nome, OPK/OPD); vale mais que todos
    fixed_opening: tuple | None = None
    # grade: as mortes nossas que só os ícones deram (o ícone do dono apagou ou a tela perdeu a barra): (jogador, hora)
    icon_deaths: list = field(default_factory=list)
    # grade: todas as mortes nossas com o nome pelos ícones (as que o feed também deu, ou não): (jogador, hora). Dão os
    # rótulos dos nicks aprendidos (``feedalt.labels_of``)
    icon_seen: list = field(default_factory=list)
    # grade: a morte de cada um dos nossos nos ícones (também a que o feed deu), só a que é dele mesmo (``_whose_deaths``):
    # jogador -> {tela: a hora em que o ícone apagou nela} (``momentos``)
    icon_times: dict = field(default_factory=dict)
    # grade: de quem é cada tela, e as mortes nossas nos ícones [(hora, {tela: lugar que apagou}, os nomes das mortes do feed perto
    # dela)]: é o que diz de quem é cada ícone da barra (``personagens.by_owner``); None sem os ícones
    bar: tuple | None = None
    # grade: no plant nosso que ficou sem nome, em cada tela, o lugar do ícone com o quadradinho que some nele e quem já tinha morrido
    # (``objective.badge_slots``): o nome sai do personagem desse ícone (``personagens.by_owner``); None nos outros
    badges: tuple | None = None
    # as kills lidas a mais que as 5 possíveis no round, que saíram no fim (``cap_kills``): (jogador, hora ou None)
    over: list = field(default_factory=list)
    # as kills são as do round refeito no jogo recriado (``_from_redone``): a hora do banner dele; None = do próprio round
    redone: float | None = None
    # ... e o contrário: o placar prova que o round foi jogado de novo (``RoundEvent.replayed``), mas o feed do refeito não
    # foi lido, e as kills são as da tentativa abandonada: a hora do banner do refeito (``abandoned_notes``)
    abandoned: float | None = None

    # grade: as mortes deles sem kill nossa que o feed mostra (``close_counts``): [(hora, "morte" ou "saiu")], a linha de
    # fogo amigo ou suicídio deles (``feeddeles``) e o adversário que saiu do jogo (``feedalt.who_left``)
    theirs: list = field(default_factory=list)
    # ... e as que a decisão viu numa linha lida como kill nossa (``_foe_died``): a hora de cada uma, que entra em ``theirs``
    foes: list = field(default_factory=list)
    # grade: os trechos do round em que nenhuma tela medida mostrava o feed (``close_counts``): [(início, fim)]; no round de
    # kills "?" (``not_read``), menos o que uma tela de régua herdada leu
    unread: list = field(default_factory=list)
    # nada nosso lido no round, e não porque ele acabou sem duelo (``_not_read``): as kills não são 0, são "?"
    not_read: bool = False
    # o fim do round não foi visto (``_hidden_banners``): nem o banner nem a abertura do seguinte apareceram, ou nenhuma tela
    # do jogo aparecia entre a última linha lida e ela
    end_unseen: bool = False
    # o round seguinte a ele, com uma parte da ação sem tela lida: pode faltar kill, e o primeiro duelo pode ser outro
    part_unseen: bool = False
    # o que o aviso diz deles: menos o que uma tela de régua herdada leu, e à parte (``_elsewhere``) o trecho em que a live
    # mostrava outra coisa, sem feed para ler
    unseen: list = field(default_factory=list)
    elsewhere: list = field(default_factory=list)
    # o que o relógio do round marcava em cada kill, em cada morte e no plant (``momentos.decide``, a última conta da
    # análise); None = não procurado. Quem mostra é ``momentos.round_fields``: um campo por kill e por morte, sempre
    moments: list | None = None
    # o 1º duelo e as kills que a releitura consertou (``releitura.correct``): o duelo certo, e o que mudou em cada caso
    reread_opening: tuple | None = None
    reread_fixes: list = field(default_factory=list)
    # as linhas do feed do round relidas uma a uma (``releitura.fill``), para a conferência comparar; None = não relido
    reread: list | None = None
    # ... e por que não foi, na live em que devia ("" na de uma tela só e na leitura de antes da 0.17.63)
    reread_why: str = ""

    def kills_of(self, who: str) -> int:
        return self.kills.get(who, 0)

    @property
    def opening(self) -> tuple[str, str] | None:
        """O primeiro duelo do round: (jogador, "OPK") se a 1ª linha do feed foi uma kill
        nossa, (jogador, "OPD") se foi a morte de um dos nossos; None sem nenhuma linha.
        O jogador sai como na coluna "Nome" da planilha (``OPENING_NAMES``).

        Duas linhas que nascem quase juntas (a menos de ``GROUP_GAP_S``): vale a ordem nas
        telas que mostram as duas (``_came_first``). No C9 29/06 Chalet round 9, a morte do
        Kason e a do Spiritz nasciam no mesmo segundo em telas diferentes; nas telas com as
        duas, a do Spiritz estava em cima (a mais velha), como no gabarito.
        As linhas de ``order_only`` também entram nessa ordem.

        Na grade com os 10 ícones da barra lidos (``icon_opening``), a 1ª morte vista pelos ícones vale quando veio
        antes da 1ª linha do feed (``_icon_rules``)."""
        if self.fixed_opening is not None:
            return self.fixed_opening
        if self.reread_opening is not None:
            return self.reread_opening
        if self.icon_opening is not None:
            return self.icon_opening
        if self.start_cut:
            return None
        first = self.first_event()
        if first is None:
            return None
        return OPENING_NAMES.get(first.who, first.who), (OPK if first.kind == "kill" else OPD)

    def first_event(self) -> FeedEvent | None:
        """A linha do feed que dá o primeiro duelo (``opening``). Um relâmpago (``FeedEvent.short``:
        na grade, as linhas do evento vistas só 1 s) não é o primeiro duelo se o round tem outro
        evento: no WC 7/1 Bank round 11, uma "kill do Spiritz" lida 1 s em 2 telas, 40 s antes da
        kill do Hotancold (lida em 5 telas), dava "Spiritz OPK". Ela continua contando como kill.
        O que nasce no mesmo quadro em ``SHORT_TILES`` telas ou mais, nítido em uma delas, entra (``_flash``).
        A kill que só valeu pela linha física (``FeedEvent.by_line``: lida numa tela só, com a mesma
        linha na outra tela) entra (desde a 0.17.44).

        O evento achado de novo depois do banner (``FeedEvent.late``) não entra: o primeiro duelo é o
        mesmo de quando ele ficava fora do round. Nem a última kill dada pelo voto com fundo na linha do
        banner (``FeedEvent.last``, ÚLTIMA-F). A kill da conta do round (``FeedEvent.filled``, CONTA-F) e a morte que
        só a leitura com os nicks aprendidos deu (``FeedEvent.extra``) entram quando a cor das caixinhas da linha
        física confirma o lado (``_opens``): muitas vezes elas são a 1ª linha do round com o nick mal lido nas outras
        telas (Kason.SSG, Hotancold.M80, o Kason.100T borrado de junho). Se uma delas mais cedo ficou de fora (a cor
        não confirmou), o primeiro duelo fica o de antes: a linha mais cedo pode ser a 1ª de verdade.

        A morte que uma tela adiantada mostra antes das outras dá lugar à linha que as outras têm em cima dela
        (``_before_ahead``, 0.17.49)."""
        evs = sorted((e for e in self.events + self.order_only if self._opens(e)), key=lambda e: (e.t, e.kind, e.who))
        if evs and _by_color(evs[0]) and any(_by_color(e) and not self._opens(e) and e.t < evs[0].t
                                              for e in self.events):
            evs = [e for e in evs if not _by_color(e)]
        if not evs:
            return None
        if any(not _flash(e) for e in evs):
            evs = [e for e in evs if not _flash(e)]
        first = _oldest(evs)
        before = self._before_ahead(first, evs)
        return _oldest(before) if before else first

    def _opens(self, e: FeedEvent) -> bool:
        """``e`` pode ser o primeiro duelo (``first_event``)? A kill da CONTA-F só com a linha física na cor de kill
        nossa (``FeedEvent.side`` de ``SIDE_CUT`` para cima: no SSG 6/16 pt 2 Border round 11, a linha
        "Raid.SSG -> Dream.SSG", com as duas caixinhas da mesma cor, lida "GMZ" numa tela, ficava antes da kill do
        Hotancold); a morte extra só na cor de morte nossa e sem ícone de outro nosso apagando de
        ``EXTRA_ICON_BEFORE_S`` antes até ``EXTRA_ICON_AFTER_S`` depois dela (``icon_seen``: no SSG 5/4 Bank round 6,
        da prova cega, o ícone dava o Kason morrendo 1 s antes da "morte do Hotancold" lida pelos nicks aprendidos)."""
        if e.last:
            return False
        if e.late:
            return (e.extra and e.side is not None and e.side <= -SIDE_CUT
                    and not any(w != e.who and e.t - EXTRA_ICON_BEFORE_S <= t <= e.t + EXTRA_ICON_AFTER_S
                                for w, t in self.icon_seen))
        return not e.filled or (e.side is not None and e.side >= SIDE_CUT)

    def _before_ahead(self, e: FeedEvent, evs: list[FeedEvent]) -> list[FeedEvent]:
        """Os eventos de ``evs`` que vieram antes da morte ``e``, vista antes por uma tela adiantada; vazio se ela não é
        isso. Umas telas da grade chegam segundos antes das outras, e a hora delas não se compara com a das linhas das
        outras. Ninguém morre duas vezes no round: se ``AHEAD_TILES`` telas ou mais mostram a mesma morte até
        ``LAG_MAX_S`` depois, a ordem sai delas, e o que está em cima da morte nelas veio antes. (Só o que a tela
        adiantada não mostra: a kill da troca, meio segundo depois da morte, está embaixo da morte nas duas.) No WC 6/14
        Consulate round 12, a tela 6 mostra a morte do Hotancold às 6274, e as telas 4 e 3 às 6276,5, embaixo da do
        Kason, que é a 1ª do round."""
        if e.kind != "morte" or e.tiles != 1 or e.order_only:
            return []
        same = [o for o in self.events if o.kind == "morte" and o.who == e.who and o.tiles >= AHEAD_TILES
                and 0 < o.t - e.t <= LAG_MAX_S]
        return [x for x in evs if x is not e and not x.order.keys() & e.order.keys()
                and any(x is not o and _came_first(x, o) for o in same)]

    def text(self) -> str:
        parts = []
        for w in NAMES:
            parts.append(f"{w} {'?' if self.not_read else self.kills_of(w)}{' X' if w in self.died else ''}")
        opening = self.opening
        text = ", ".join(parts) + (f"; primeiro duelo: {' '.join(opening)}" if opening else "")
        if self.objective:
            who, kind = self.objective
            text += f"; { {'plant': 'plantou', '': 'plantou ou desativou'}.get(kind, 'desativou')}: {who or '? (não deu para saber quem)'}"
            if self.objective_note:
                text += f" ({self.objective_note})"
        if self.wiped:
            text += f"; mortes só pelo {self.wiped_by} (time eliminado): {', '.join(self.wiped)}"
        by_icons = self.icon_opening is not None and self.fixed_opening is None and self.reread_opening is None
        if self.icon_deaths or by_icons:
            bits = (["mortes de " + ", ".join(w for w, _t in self.icon_deaths)] if self.icon_deaths else []) + (
                ["o primeiro duelo"] if by_icons else [])
            text += f"; pelos ícones da barra de cima: {' e '.join(bits)}"
        if self.feed_kills is not None:
            from .tabkd import fix_text

            text += f"; pelo TAB: {fix_text(self)}"
        if self.start_missing:
            text += f"; {START_MISSING}"
        return text


# Adversários por round: a soma das kills do nosso time num round não passa disso.
ROUND_KILLS = 5
OVER_TILES = 2   # (R5, CONTA-6) as kills que podem sair do round com mais de 5 kills: lidas em até tantas telas


def unkilled_deaths(ev, tab: dict | None = None) -> int:
    """Quantos adversários o vídeo mostra mortos no round sem eliminação nossa (fogo amigo deles,
    queda, o próprio explosivo): pelo TAB do round (``RoundKills.tab``, ou ``tab``, o que
    ``tabkd.round_deltas`` acha), as mortes deles menos as nossas eliminações, quando as mortes
    deles dão os 5 (o round acabou com eles todos mortos). 0 sem o TAB, ou com menos de 5 mortes
    deles nele. Na grade, as que o próprio feed mostra (``RoundKills.theirs``).

    A sigla do time no nick NÃO entra aqui (na janela de transferências o jogador só muda a sigla
    quando é anunciado: em maio, "Kason.SSG" e "hotancold.M80" jogavam pelo nosso time). Na grade
    não há TAB lido (os dígitos têm ~3 px), e as mortes deles na barra de cima não são gravadas."""
    if tab is None:
        rk = getattr(ev, "kills", None)
        if getattr(rk, "theirs", None):
            return len(rk.theirs)
        tab = getattr(rk, "tab", None)
    if not tab or tab.get("mortes_deles") != ROUND_KILLS:
        return 0
    return max(0, ROUND_KILLS - sum(tab.get("kills", {}).values()))


def _by_elimination(ev, early: bool = True) -> bool | None:
    """O round acabou pela eliminação de um dos times (o motivo lido no banner do lado do
    resultado, ou a mira no placar sem outro motivo lido no banner), como ``round_doubts`` decide.
    (0.17.49) Sem o ícone, também o round acabado antes de o tempo poder acabar, sem plant (``RoundEvent.early_end``), a não
    ser com ``early`` False: o adversário também pode ter saído do jogo (5F 5/25 Fortress round 7)."""
    from .objective import banner_objective

    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    reason = getattr(ev, "reason_text", "") or ""
    by_reason = reason_side(reason)
    if by_reason is not None:
        return by_reason == result
    if result == LOSS and _team_eliminated(ev, reason):
        return True                      # (0.17.63) o motivo borrado que dá as 5 mortes em ``decide`` também conta aqui
    other = banner_objective(ev) is not None or "FAIL" in normalize(reason)
    cause = for_decision(ev)[0]
    return not other and (cause == KILLS or early and cause is None and getattr(ev, "early_end", False))


def round_notes(ev, total: int | None = None) -> list[str]:
    """Os avisos do round que não são conta errada (vão para a coluna "Conferir kills" e para o
    resultado.txt): ``unkilled_notes``, ``their_teamkill_notes``, ``redone_notes`` e ``abandoned_notes``."""
    return unkilled_notes(ev, total) + their_teamkill_notes(ev) + redone_notes(ev) + abandoned_notes(ev)


def redone_notes(ev) -> list[str]:
    """O aviso do round com as kills do round refeito no jogo recriado (``RoundKills.redone``). [] no resto."""
    t = getattr(getattr(ev, "kills", None), "redone", None)
    if t is None:
        return []
    from .video import format_time

    return [f"kills do round refeito no remake (acabou em {format_time(t)}): o que foi abandonado não conta"]


def abandoned_notes(ev) -> list[str]:
    """O aviso do round jogado de novo no jogo recriado sem o feed do refeito lido (``RoundKills.abandoned``): o link é o do
    refeito, e as kills ainda são as da tentativa abandonada. [] no resto."""
    rk = getattr(ev, "kills", None)
    if getattr(rk, "abandoned", None) is None or rk.not_read:
        return []
    from .video import format_time

    return [f"kills não lidas: o round foi jogado de novo no remake (acabou em {format_time(rk.abandoned)}), mas o "
            "feed dele não foi lido (estas são as da tentativa abandonada)"]


def their_teamkill_notes(ev) -> list[str]:
    """O aviso do round cuja 1ª linha do feed foi fogo amigo deles (``RoundKills.their_teamkill``).
    Pela regra do analista o TK como 1ª linha "fica meio em aberto" (normalmente ele põe o OPK do
    próximo dos nossos que matou): o primeiro duelo continua o da 1ª linha com um dos nossos, e o
    aviso diz onde olhar. [] no resto."""
    rk = getattr(ev, "kills", None)
    t = getattr(rk, "their_teamkill", None)
    if t is None:
        return []
    from .video import format_time

    if any(kind == "morte" for _, kind in rk.theirs):
        return [f"a 1ª linha do feed do round é a morte de um adversário sem kill nossa em {format_time(t)} (fogo amigo ou "
                "suicídio deles): o primeiro duelo é a 1ª linha com um dos nossos; conferir"]
    return [f"a 1ª linha do feed do round é fogo amigo deles (um adversário matou outro em {format_time(t)}): "
            "o primeiro duelo é a 1ª linha com um dos nossos; conferir"]


def unkilled_notes(ev, total: int | None = None) -> list[str]:
    """O aviso do round ganho por eliminação com menos de 5 kills em que a conta fecha com as
    mortes deles sem kill nossa (``unkilled_deaths``): o aviso vira "fogo amigo, suicídio ou kill
    não lida?" no lugar do "falta" (o TAB pode ter lido 1 a menos). Não muda nenhum número, nem
    deixa o TAB consertar (``tabkd._fix`` faz a conta sem essas mortes). [] no resto."""
    rk = getattr(ev, "kills", None)
    if rk is None:
        return []
    if total is None:
        total = sum(rk.kills.values())
    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    unkilled = unkilled_deaths(ev)
    if not (result == WIN and total < ROUND_KILLS and unkilled and total + unkilled == ROUND_KILLS
            and _by_elimination(ev)):
        return []
    if rk.theirs:
        return [f"round ganho por eliminação com {total} kill{'s' if total != 1 else ''}: {_theirs_text(rk)}"]
    return [f"round ganho por eliminação com {total} kill{'s' if total != 1 else ''}: o TAB mostra "
            f"{unkilled} morte{'s' if unkilled != 1 else ''} deles sem kill nossa (fogo amigo, suicídio ou kill não lida?)"]


def _theirs_text(rk: RoundKills) -> str:
    """As mortes deles sem kill nossa que o feed mostra (``RoundKills.theirs``), com a hora."""
    from .video import format_time

    return ", ".join(f"um adversário saiu do jogo em {format_time(t)}" if kind == "saiu" else
                     f"o feed mostra um adversário morto sem kill nossa em {format_time(t)} (fogo amigo ou suicídio deles)"
                     for t, kind in rk.theirs)


UNREAD_KILLS = "kills não lidas"      # o começo do aviso do round com ``RoundKills.not_read`` (o botão da oficial procura)


def round_doubts(ev, total: int | None = None, unkilled: int | None = None) -> list[str]:
    """Os "desconfiômetros" do round: contas que não fecham entre os kills lidos (``ev.kills``)
    e o jeito que o round acabou, para o analista conferir. [] se fecham, ou sem kills lidos.

      - mais de 5 kills do time no round: impossível, são 5 adversários (CAG 12/4 Villa round 1:
        a mesma linha lida duas vezes dava 6);
      - round ganho por eliminação ("ENEMIES ELIMINATED" no banner, ou a mira na linha do tempo
        do placar) com menos de 5 kills: falta kill. Não é impossível (o adversário pode morrer
        sem kill nossa: fogo amigo deles, queda, o próprio explosivo), mas é raro: nas 10 lives
        de dezembro, nenhum dos 202 rounds com os kills certos caía aqui, e 14 dos 26 errados
        sim. Quando o vídeo mostra as mortes deles sem kill nossa (``unkilled_deaths``: o TAB do
        round com os 5 adversários mortos e menos de 5 eliminações nossas) e elas completam os
        5, a conta fecha: não é "falta", é o aviso de ``round_notes``. Com 4 kills e a linha do banner
        com candidata a última kill abaixo da folga da ÚLTIMA-F (``RoundKills.last_hint``, na grade), o
        aviso diz quem é a provável e quando ("provável X às m:ss");
      - round perdido por eliminação com 5 kills nossas: sobrou kill.

    Vale a causa firme do placar (``cause.for_decision``) e o resultado que o vídeo mostrou (no
    round de resultado fixado pelo analista, ``fixed_from``). Como em ``decide``, o motivo lido
    no banner do próprio round vale mais que o ícone: com outro motivo lido (do objetivo, ou
    "FAILED TO ..."), a mira não conta. As mortes não entram: no round perdido por eliminação,
    ``decide`` já completa as 5 (``RoundKills.wiped``).

    ``total``: a soma de kills a conferir no lugar da lida (a do TAB, ``tabkd``). ``unkilled``:
    as mortes deles sem kill nossa no lugar das do TAB do round (``unkilled_deaths``)."""
    blind = _blind_doubt(ev) if total is None else None
    if blind:
        return [blind]
    rk = getattr(ev, "kills", None)
    if rk is None:
        return []
    if rk.not_read and total is None:           # (com ``total``, a conta é a do TAB)
        from .video import format_time

        why = ([", que ficou sem leitura de " + ", ".join(f"{format_time(a)} a {format_time(b)}" for a, b in rk.unread)]
               if rk.unread else []) + [", e o começo do round não está no vídeo"] * rk.start_missing
        return [f"{UNREAD_KILLS}: nenhuma linha nossa no feed do round" + "".join(why)]
    if total is None:
        total = sum(rk.kills.values())
    if unkilled is None:
        unkilled = unkilled_deaths(ev)
    out = []
    if total > ROUND_KILLS:
        out.append(f"{total} kills do time no round (o máximo é {ROUND_KILLS})")
    elif rk.over:
        out.append(_over_text(rk))
    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    eliminated = _by_elimination(ev)
    if eliminated and result == WIN and total < ROUND_KILLS:
        # as mortes deles sem kill nossa que o vídeo mostra (fogo amigo, suicídio) só entram na
        # conta se não passam dos 5
        unkilled = unkilled if total + unkilled <= ROUND_KILLS else 0
        missing = ROUND_KILLS - total - unkilled
        if missing > 0:
            seen = (f"; {_theirs_text(rk)}" if unkilled and rk.theirs else
                    f"; o TAB mostra {unkilled} morte{'s' if unkilled != 1 else ''} deles sem kill nossa"
                    if unkilled else "")
            if rk.unseen:
                from .video import format_time

                for text, spans in (("a live mostrava outra coisa", rk.elsewhere),
                                    ("o feed ficou sem leitura", [x for x in rk.unseen if x not in rk.elsewhere])):
                    if spans:
                        seen += f"; {text} de " + ", ".join(f"{format_time(a)} a {format_time(b)}" for a, b in spans)
            if missing == 1:
                seen += _spliced_text(rk)
            out.append(f"round ganho por eliminação com {total} kill{'s' if total != 1 else ''} "
                       f"(falta{'m' if missing != 1 else ''} {missing}{seen}{_hint_text(rk, total, missing)})")
    if eliminated and result == LOSS and total >= ROUND_KILLS:
        out.append(f"round perdido por eliminação com {total} kills do time")
    return out


SPLICED_TILES = 2


def _spliced_text(rk: RoundKills) -> str:
    """As linhas nossas que ficaram na tela o tempo de duas (mais que REBORN_LIFE, em SPLICED_TILES telas ou mais): a kill que
    falta pode ter entrado por baixo dela, tomada pela mesma linha. De quem é a 2ª só a imagem diz: em 30 de 45 linhas
    assim do treino a kill seguinte era de outro jogador (SR 8/31 Fortress round 1: era do mesmo Atom)."""
    from .video import format_time

    counted = {_line_key(ln) for e in rk.events for ln in e.spliced}     # (a 2ª kill delas já conta: ``_joined_kills``)
    long = [e for e in rk.events if e.count == 1 and not e.filled and not any(_line_key(ln) in counted for ln in e.lines)
            and len({ln.tile for ln in e.lines if ln.seen > REBORN_LIFE}) >= SPLICED_TILES]
    return "".join(f"; a linha da {e.kind} de {e.who} em {format_time(e.t)} ficou na tela o tempo de duas: "
                   "a que falta pode estar nela" for e in long)


def _hint_text(rk: RoundKills, total: int, missing: int) -> str:
    """O "provável X às m:ss" do aviso de falta de kill (``RoundKills.last_hint``): só com a soma lida de 4 kills e
    1 faltando; "" no resto."""
    hint = rk.last_hint
    if hint is None or missing != 1 or total != ROUND_KILLS - 1 or total != sum(rk.kills.values()):
        return ""
    from .video import format_time

    return f"; provável {hint[0]} às {format_time(hint[1])}"


def round_windows(maps) -> list[tuple[object, float, float]]:
    """(round, início, fim) de cada round com o banner achado: do fim do round
    anterior (ou da tela de abertura dele) até logo depois do banner. Round sem
    banner, ou depois de um sem banner e sem tela de abertura, fica de fora."""
    return [(ev, lo, hi) for ev, lo, hi, _ in _windows(maps)]


def _windows(maps) -> list[tuple[object, float, float, float]]:
    """``round_windows`` e, para cada janela, os segundos sem kills no começo dela: ``QUIET_S``
    se ela começa num fim de verdade (o banner do round anterior, o fim do mapa anterior ou de um
    round descartado), ``QUIET_INTRO_S`` se começa na tela de abertura, e 0 se começa só
    ``ROUND1_MAX_S`` antes do banner (o começo do round não é conhecido).

    O round comprido também tem os segundos sem kills: até a 0.17.52 a janela que começava no banner do round anterior,
    com esse banner a mais de ``ROUND1_MAX_S``, ficava com 0. SSG 8/17 Lair round 7 (471 s): a linha da 2ª kill do Atom,
    a do fim do round 6 (já contada lá), nascia na tela 8 no 1º instante da janela e contava de novo no round 7, também
    como o primeiro duelo."""
    out = []
    prev_map_end: float | None = None
    for match in maps:
        discarded = [ev.t_end for ev in ended_rounds(match)]
        # fim do round anterior: START = nenhum round jogado ainda no vídeo, None = sem banner
        last: float | str | None = START
        for ev in match.rounds:
            if ev.placeholder:
                # round antes do começo da gravação: o seguinte é o primeiro do vídeo
                last = START if (ev.before_recording and last == START) else None
                continue
            intro = match.intro_times.get(ev.round_no) if ev.round_no is not None else None
            if intro is not None and intro >= ev.t_start:
                intro = None
            if last == START:
                lo, quiet = ev.t_start - ROUND1_MAX_S, 0.0
                if prev_map_end is not None and prev_map_end > lo:
                    lo, quiet = prev_map_end, QUIET_S
                if intro is not None and intro - INTRO_PAD_S > lo:
                    lo, quiet = intro - INTRO_PAD_S, QUIET_INTRO_S
            elif last is None:
                if intro is None:           # não dá para separar este round do anterior
                    last = ev.t_end
                    continue
                lo, quiet = intro - INTRO_PAD_S, QUIET_INTRO_S
            else:
                lo, quiet = last, QUIET_S
                # pausa entre os rounds: a tela de abertura deste vem bem depois do banner do anterior (WC 5/22
                # Clubhouse r3: banner do r2 em 540, abertura do r3 em 1167; a linha de 641,0, no meio da pausa, virava
                # o 1º duelo). A janela começa na abertura quando ela dá o começo mais tarde.
                if intro is not None and intro - INTRO_PAD_S + QUIET_INTRO_S > last + QUIET_S:
                    lo, quiet = intro - INTRO_PAD_S, QUIET_INTRO_S
            # round descartado (remake, replay...) no meio: este começa depois dele
            gone = [t for t in discarded if lo < t < ev.t_start]
            if gone:
                lo, quiet = max(gone), QUIET_S
            hi = ev.t_start + END_PAD_S
            out.append((ev, max(0.0, lo), hi, quiet))
            last = max(ev.t_end, hi)
        ends = [max(ev.t_end, ev.t_start + END_PAD_S) for ev in match.rounds if not ev.placeholder]
        if ends:
            prev_map_end = max(ends)
    return out


ACTION_TILES = 2         # telas com o relógio da ação de acordo (``_action_start``)


def _action_start(clock: list | None, lo: float, banner: float) -> float:
    """(0.17.63) A hora do vídeo em que a ação do round pode ter começado, pelo relógio das telas (``relogio``: os trechos com
    mais de um minuto, a única fase que começa em 3:00), entre o começo da janela do round (``lo``) e o banner; ``lo`` sem
    esse relógio. Antes disso ninguém mata nem morre: a linha é do treino entre dois mapas ou do replay de um round velho.

    Só vale com ACTION_TILES telas de acordo (CLOCK_LAG_S, o maior atraso entre duas): a tela que mostra o replay de um round
    mostra também o relógio dele. Com a ação começada duas vezes, vale a primeira; e sai a folga do atraso (CLOCK_LAG_S).

    CAG 10/4 Villa round 1: o Kason joga no treino 5 minutos antes do round, numa tela, e isso lhe dava o OPK e 2
    kills que não existiram. WC 9/14 Border round 7: uma kill do Spiritz de um round velho, na tela que revia o vídeo 2
    minutos antes da ação. Em 65 lives (2.068 rounds, 14.379 kills e mortes contadas) só essas 3 linhas vêm antes; as outras,
    4,8 s depois do começo da ação ou mais."""
    begins = [(span[END] - ACTION_S, span[TILE]) for span in clock or () if span[TOP] > PREP_MAX_S]
    begins = sorted(x for x in begins if lo <= x[0] < banner)
    for t, _ in begins:
        if len({tile for at, tile in begins if t <= at <= t + CLOCK_LAG_S}) >= ACTION_TILES:
            return max(lo, t - CLOCK_LAG_S)
    return lo


# (0.17.48) o round sem banner lido no meio do mapa, entre dois com banner: a passada do feed também lê esse trecho
# (até HOLE_MAX_S de vídeo) e a decisão acha onde ele acaba pela maior pausa entre as nossas kills e mortes
# (HOLE_GAP_S ou mais: entre a última de um round e a primeira do seguinte passaram pelo menos 86 s nas lives de
# treino; HOLE_FIRST_S: a primeira de um round vem no máximo isso antes do banner dele)
HOLE_MAX_S = 900.0
HOLE_GAP_S = 80.0
HOLE_FIRST_S = 240.0
HOLE_OPEN_S = 10.0       # da tela do banner à de abertura do round seguinte passam pelo menos 10 s (1% dos rounds; mediana 12)


def _holes(maps) -> list[tuple[object, object, float, float]]:
    """Os rounds sem banner lido entre dois rounds com banner: (o round, o seguinte, começo e fim do trecho dos dois).
    Dois rounds sem banner seguidos não dão para separar. O round 1 de um mapa que começou no vídeo também entra (_first_hole).

    Com um round descartado no meio (a tentativa abandonada antes de o jogo ser recriado, ``rounds.drop_abandoned_ends``),
    o trecho começa na tela de abertura do round jogado de novo, lida depois dele; sem ela, não há como separar os dois.
    (A ação começa uns 65 s depois da abertura e ``QUIET_S`` depois do banner: o começo é o que dá os ``QUIET_INTRO_S``.)

    O round de antes refeito no jogo recriado (``RoundEvent.redone``) também fica no meio, e é o fim dele que vale: o trecho
    começa no banner do refeito. DZ ACAD 7/13 Chalet round 10: o 9 acabou aos 1727 s e, refeito, aos 2324 s; o 10 veio logo
    depois, sem banner nem abertura lidos, e a passada do feed pulava o round inteiro."""
    out = []
    prev_end: float | None = None            # o último banner do mapa anterior
    for match in maps:
        played = {}                          # o round refeito -> o fim do último refeito dele
        for ev in getattr(match, "discarded", []):
            if not ev.placeholder and ev.redone is not None:
                played[ev.redone] = max(played.get(ev.redone, 0.0), ev.t_end, ev.t_start + END_PAD_S)
        gone = [ev.t_end for ev in ended_rounds(match)]
        out += _first_hole(match, prev_end, gone)
        prev_end = max((e.t_end for e in match.rounds if not e.placeholder), default=prev_end)
        for before, ev, after in zip(match.rounds, match.rounds[1:], match.rounds[2:]):
            if not ev.placeholder or ev.before_recording or before.placeholder or after.placeholder:
                continue
            lo, hi = max(before.t_end, before.t_start + END_PAD_S), after.t_start + END_PAD_S
            if lo < played.get(before.round_no, 0.0) < hi:
                lo = played[before.round_no]
            left = max((t for t in gone if lo < t < hi), default=None)
            opening = match.intro_times.get(ev.round_no) if left is not None and ev.round_no is not None else None
            if opening is not None and left < opening < hi:
                lo, left = max(left, opening - INTRO_PAD_S - QUIET_S + QUIET_INTRO_S), None
            if 0 < hi - lo <= HOLE_MAX_S and left is None:
                out.append((ev, after, lo, hi))
    return out


def _first_hole(match, prev_end: float | None, gone: list[float]) -> list[tuple[object, object, float, float]]:
    """O round 1 sem banner lido de um mapa que começou no vídeo, com o do round 2 lido: o trecho dos dois, do último lobby (ou
    do fim do mapa anterior) ao banner do 2, no máximo HOLE_MAX_S. Com um round descartado no meio não há como separar, e sem o
    lobby nem o mapa de antes a gravação pode ter começado no meio do round 1: faltaria kill nele, e o primeiro duelo seria outro.

    Weibo 10/31 Border: quem gravava estava com o navegador na frente no fim do round 1. Sem o banner dele, a passada do feed
    pulava os rounds 1 e 2 inteiros, com as cinco telas à vista."""
    if len(match.rounds) < 2:
        return []
    ev, after = match.rounds[:2]
    if not ev.placeholder or ev.before_recording or after.placeholder:
        return []
    hi = after.t_start + END_PAD_S
    began = [t for t in (getattr(match, "lobbies", None) or []) if t < after.t_start]
    if prev_end is not None:
        began.append(prev_end + END_PAD_S)
    if not began:
        return []
    lo = max(max(began), hi - HOLE_MAX_S, 0.0)
    if hi - lo < 2 * QUIET_S or any(lo < t < hi for t in gone):
        return []
    return [(ev, after, lo, hi)]


def _redone_rounds(maps) -> list[tuple[int, int, int]]:
    """O último round de antes do remake e o que o refez no jogo recriado, com o mesmo resultado
    (``rounds.RoundEvent.redone``): (mapa, lugar do round em ``rounds``, lugar do refeito em ``discarded``)."""
    out = []
    for n, match in enumerate(maps):
        for k, again in enumerate(getattr(match, "discarded", [])):
            i = next((i for i, ev in enumerate(match.rounds) if ev.round_no == again.redone), None)
            if again.redone is None or i is None:
                continue
            ev = match.rounds[i]
            if not ev.placeholder and not again.placeholder and ev.result == again.result and ev.t_end < again.t_start:
                out.append((n, i, k))
    return out


def redone_intro(match, old, new) -> float | None:
    """A tela de abertura do round refeito (``new``): a última lida entre o fim do original (``old``) e o banner do
    refeito. None se não foi lida (a do round 1 não tem placar)."""
    return max((o.t for o in getattr(match, "scores", []) if o.kind == "intro" and old.t_end < o.t < new.t_start),
               default=None)


def redone_start(match, old, new) -> float:
    """Onde o round refeito começa: na tela de abertura dele, e sempre depois do original e do que foi jogado no meio
    (Tryout 5/07 Fortress round 8: o primeiro jogo recriado foi abandonado no round 2, e o que vale é o do segundo)."""
    intro = redone_intro(match, old, new)
    return max([old.t_end, new.t_start - ROUND1_MAX_S] + ([intro - INTRO_PAD_S] if intro is not None else [])
               + [ev.t_end for ev in ended_rounds(match) if ev.t_end < new.t_start])


def reading_windows(maps) -> list[tuple[object, float, float]]:
    """Os trechos que a passada do feed lê: as janelas dos rounds, os trechos de ``_holes`` e os rounds refeitos no
    remake (``_redone_rounds``)."""
    again = [(maps[n].discarded[k], maps[n].rounds[i]) for n, i, k in _redone_rounds(maps)]
    return (round_windows(maps) + [(after, max(0.0, lo), hi) for _, after, lo, hi in _holes(maps)]
            + [(new, max(old.t_end, new.t_start - ROUND1_MAX_S), new.t_start + END_PAD_S) for new, old in again])


def _mixed(evs: list[FeedEvent]) -> int:
    """Quantas vezes ``evs`` não cabem num round só: a 2ª morte do mesmo jogador, a kill de quem já morreu, as kills
    além de ROUND_KILLS."""
    n, dead = 0, {}
    evs = [e for e in evs if not _marker(e, evs)]
    for e in evs:
        if e.kind == "morte":
            n += e.who in dead
            dead.setdefault(e.who, e.t)
        elif e.who in dead and e.t > dead[e.who] + GROUP_GAP_S:
            n += 1
    return n + max(0, sum(e.count for e in evs if e.kind == "kill") - ROUND_KILLS)


def _unseen_doubt(rk: RoundKills) -> str:
    seen = ", ".join(f"{w} {rk.kills_of(w)}" for w in NAMES if rk.kills_of(w))
    why = ("o fim deste round não apareceu no vídeo (sem o banner dele), e pode faltar ou sobrar kill" if rk.end_unseen else
           "o fim do round 1 não apareceu no vídeo, e pode faltar também uma parte da ação deste")
    return (f"{UNREAD_KILLS}: {why}"
            + (f"; as que apareceram: {seen}" if seen else ""))


def _hidden_banners(maps, evs: list[FeedEvent], presence: list | None = None,
                    tiles: set[int] = frozenset()) -> list[tuple[object, float, bool]]:
    """Os rounds de ``_holes`` com o fim achado no feed: (round, hora da última kill ou morte nossa dele, o fim não foi visto).

    O corte é a pausa que melhor separa os dois rounds (``_mixed`` de cada lado; no empate, a maior), e só vale se
    separar faz a conta fechar melhor que um round só: se um dos dois não tem kill nem morte nossa, o programa não
    inventa um corte. Medido escondendo o banner em 1.467 pares de rounds das lives de treino (22/12): 1.449 cortes
    certos, 2 errados, 16 sem corte, nenhum corte onde só um dos rounds tem kill ou morte.

    Com a tela de abertura do round seguinte lida (``intro_times``, 991 de 1.071 pares), o corte é ela: o que vem até
    HOLE_OPEN_S antes dela (onde ficava o banner) é do round sem banner. Os 4 cortes errados de um censo sem isso eram
    todos dentro do round seguinte, que a abertura já separava; com isso, nenhum em 1.260. A leitura de antes da 0.17.48
    não tem o trecho de antes da abertura (``round_windows`` começa INTRO_PAD_S antes dela): aí o round sem banner
    continua não lido.

    No round 1 (``_first_hole``), o que tapou o banner costuma tapar também a última kill (o navegador na frente das telas:
    ``presence`` sem nenhuma das ``tiles``), e sem a abertura do 2 as linhas do replay do fim e da volta das telas entram na
    conta. Escondendo o banner em lives de verdade, a separação dos dois rounds era a certa, mas a conta do 1 saía errada nesses
    casos. O 2 é lido, e as kills do 1 são "?" (``RoundKills.end_unseen``). Na tela única não há ``presence``: também "?"."""
    out = []
    first = {id(match.rounds[0]) for match in maps if match.rounds}
    opening = {id(ev): match.intro_times.get(ev.round_no) for match in maps for ev in match.rounds
               if ev.round_no is not None}
    for ev, after, lo, hi in _holes(maps):
        inside = sorted((e for e in evs if lo + QUIET_S <= e.t < hi and not e.order_only and not e.wiped_only
                         and not e.reborn), key=lambda e: e.t)
        intro = opening.get(id(after))
        if intro is not None and lo < intro < after.t_start:
            own = [e for e in inside if e.t <= intro - HOLE_OPEN_S]
            if own and own[0].t < intro - INTRO_PAD_S:
                unseen = not presence or not tiles or bool(_unread(presence, tiles, own[-1].t, intro))
                out.append((ev, own[-1].t, id(ev) in first and unseen))
            continue
        cuts = []
        for i in range(1, len(inside)):
            gap = inside[i].t - inside[i - 1].t
            if gap >= HOLE_GAP_S and after.t_start - inside[i].t <= HOLE_FIRST_S:
                cuts.append((_mixed(inside[:i]) + _mixed(inside[i:]), -gap, inside[i - 1].t))
        if cuts and min(cuts)[0] < _mixed(inside):
            out.append((ev, min(cuts)[2], id(ev) in first))
    return out


START_MISSING = "o começo do round não está no vídeo (a gravação começou no meio dele): kills e primeiro duelo só do que aparece"


def _start_missing(maps) -> set[int]:
    """Os rounds (``id``) cujo começo não está no vídeo: o primeiro round gravado de um mapa que
    já tinha rounds antes da gravação (NOT IN THE VOD), sem a tela de abertura dele e sem um
    placar com os rounds de antes lido antes do banner. CAG 12/4, 2º vídeo: a gravação começa no
    meio do round 5 do Kafe, e o feed mostrou só as 2 últimas kills (o gabarito tem 5). No SSG
    6/3 Chalet a gravação também começa no round 7, mas o placar 3-3 aparece 2 s depois do começo
    do vídeo: o round inteiro está nele."""
    out = set()
    for match in maps:
        for i, ev in enumerate(match.rounds):
            if ev.placeholder:
                continue
            if i and match.rounds[i - 1].before_recording:
                intro = match.intro_times.get(ev.round_no) if ev.round_no is not None else None
                seen = (intro is not None and intro < ev.t_start) or any(
                    o.t < ev.t_start and o.us + o.them == i for o in getattr(match, "scores", []))
                if not seen:
                    out.add(id(ev))
            break
    return out


def segments(windows: list[tuple[object, float, float]], join_s: float = 30.0) -> list[tuple[float, float]]:
    """Trechos de vídeo a decodificar: as janelas dos rounds, juntando as vizinhas."""
    spans = sorted((lo, hi) for _, lo, hi in windows)
    out: list[list[float]] = []
    for lo, hi in spans:
        if out and lo - out[-1][1] <= join_s:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return [(lo, hi) for lo, hi in out]


def _order_key(fe: FeedEvent) -> tuple[float, int]:
    """(nascimento, -posição) da linha mais velha do evento nas telas (a de cima, no mesmo quadro)."""
    return min(fe.order.values()) if fe.order else (fe.t, 0)


def _rounded_key(key: tuple[float, int]) -> tuple[float, int]:
    """``_order_key`` com a hora em 2 casas (como ela é gravada no ``leituras.json.gz``)."""
    return round(key[0], 2), key[1]


def _marker(fe: FeedEvent, round_events: list[FeedEvent]) -> bool:
    """Live de uma tela só: a "morte" sem o nick de quem matou (``FeedEvent.bare``) de um jogador
    que, mais de ``REBORN_S`` depois no mesmo round, mata alguém ou morre numa linha com o nick de
    quem matou: ninguém morre duas vezes, e a primeira era o marcador do jogador no mapa ou o
    cartão do jogador assistido, não uma linha do feed. (A morte sem quem matou que fica é a do
    jogador que morreu sozinho.)

    A qualquer distância, quando o jogador ainda mata e depois disso morre numa linha com o nick de quem matou: a
    "morte" era a linha da kill dele entrando no feed (ela desliza da direita, e no recorte só cabia o nick de quem
    matou). Packer 6/5 Lair round 5: "GMZ matou Beeno" lida só "GMZ" em 1340,0, a morte dele de verdade em 1343,5, e
    o primeiro duelo dava o OPD do GMZ no lugar do OPK. Essa morte é uma linha nova, nascida na fileira de baixo: a
    que nasce mais em cima é a mesma linha achada de novo, empurrada pela kill dele na troca (os dois morrem juntos)."""
    if not fe.bare:
        return False
    mine = [o for o in round_events if o.who == fe.who]
    real = max((o.t for o in mine if o.kind == "morte" and not o.bare and any(p == 0 for _, p in o.order.values())),
               default=None)
    return (any(o.t - fe.t > REBORN_S and (o.kind == "kill" or not o.bare) for o in mine)
            or real is not None and any(o.kind == "kill" and fe.t <= o.t < real for o in mine))


def _eliminated_at_banner(rk: RoundKills, t_banner: float, reason: str) -> bool:
    """Round perdido numa live de uma tela só: a última morte nossa no feed nasceu no banner
    (até ``LAST_DEATH_S`` antes), então foi o time eliminado. Não vale com outro motivo lido no
    banner ("FAILED TO DISARM A BOMB": acabou o tempo; "YOUR TEAM HAS BEEN ELIMINATED" já conta
    em ``decide``)."""
    text = normalize(reason)
    if len(text) >= 8 and "ELIM" not in text:
        return False
    deaths: list[float] = []
    seen: dict[str, float] = {}
    for fe in sorted(rk.events, key=lambda e: e.t):
        if fe.kind == "kill":
            continue
        if fe.who in seen and fe.t - seen[fe.who] <= REBORN_S:
            continue                    # a mesma linha renascida (REBORN_S)
        seen[fe.who] = fe.t
        deaths.append(fe.t)
    return bool(deaths) and max(deaths) >= t_banner - LAST_DEATH_S


# Calibração de cada nome em cada tela, aprendida na própria live (grade): o mesmo nick pode ficar
# mais apagado numa tela que noutra (tela pequena, borrada, outra escala), e aí o molde dele pontua
# pouco mesmo quando é ele, e perde para um nome parecido (Outlast 6/4: o Kason lido "Atom" nas
# telas borradas). Por tela, a média das NAMECAL_TOP melhores notas de cada nome (as linhas em que é
# ele de verdade) é comparada com a mediana dos 5: o nome que fica NAMECAL_DEAD ou mais abaixo dela
# sobe a diferença, até NAMECAL_MAX (nunca desce). O nome do dono da tela ('YOU', ``you_owners``) não
# é mexido nela. Só vale para a grade, e só nas linhas em que as telas discordam (``_contested``):
# onde elas concordam, nada muda.
NAMECAL_TOP = 10
NAMECAL_MAX = 0.10
NAMECAL_MIN_LINES = 60
NAMECAL_DEAD = 0.05


def calibrate_names(lines_: list[Line]) -> list[Line]:
    owners = you_owners(lines_)
    by: dict[int, list] = {}
    for ln in lines_:
        if ln.seen >= MIN_OBS and ln.obs:
            v, _, k, _ = _line_scores(ln, owners.get(ln.tile))
            by.setdefault(ln.tile, []).append(np.maximum(v, k))
    shift: dict[int, np.ndarray] = {}
    for tile, xs in by.items():
        if len(xs) < NAMECAL_MIN_LINES:
            continue
        a = np.array(xs, dtype=np.float64)                          # (linhas, nome): a melhor das duas
        top = np.sort(a, axis=0)[-NAMECAL_TOP:].mean(axis=0)              # (nome,)
        s = np.median(top) - top
        s = np.where(s >= NAMECAL_DEAD, np.minimum(s, NAMECAL_MAX), 0.0)
        if tile in owners:
            s[NAMES.index(owners[tile])] = 0.0
        # o mesmo ajuste como vítima e como quem matou: a diferença entre as duas notas do nome não
        # muda, e a janela lida dos dois jeitos (SAME_WINDOW, ``_scores``) continua sendo quem matou
        shift[tile] = np.vstack([s, s])
    if not shift:
        return lines_
    out = []
    for ln in lines_:
        s = shift.get(ln.tile)
        if s is None:
            out.append(ln)
            continue
        obs = [Obs(o.t, o.pos, [(v + s[0][i], vw, k + s[1][i], kw) for i, (v, vw, k, kw) in enumerate(o.names)], o.you)
               for o in ln.obs]
        out.append(replace(ln, obs=obs))
    return out


def _reborn_needed(ev, rk: RoundKills, extra: int) -> bool:
    """As ``extra`` kills renascidas (``FeedEvent.reborn``, ``copies``) do round voltam a contar? No round ganho com
    menos de ``ROUND_KILLS`` kills sem elas e no máximo ``ROUND_KILLS`` com elas, que acabou por eliminação
    (``_by_elimination``) ou sem nada que diga como acabou (sem motivo lido no banner nem ícone no placar): ali
    a conta pode precisar delas, e a cópia pode estar no lugar de uma linha que o feed não deu (SSG 6/16 parte 2
    Bank round 4: a kill do Spiritz que renasceu numa tela estava no lugar de outra do Spiritz, que só se viu na
    fileira de cima). No resto, a cópia não conta."""
    from .objective import banner_objective

    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    total = sum(rk.kills.values())
    if not (result == WIN and total < ROUND_KILLS and total + extra <= ROUND_KILLS):
        return False
    if _by_elimination(ev):
        return True
    reason = getattr(ev, "reason_text", "") or ""
    return (reason_side(reason) is None and banner_objective(ev) is None and "FAIL" not in normalize(reason)
            and for_decision(ev)[0] is None)


def _extra(reborn: list[FeedEvent]) -> int:
    """Quantas kills a mais as cópias dão: o evento inteiro (``FeedEvent.reborn``) ou só as ``copies`` dele."""
    return sum(fe.count if fe.reborn else fe.copies for fe in reborn)


def _beside(fe: FeedEvent, feed: list[Line], owners: dict[int, str]) -> bool:
    """(0.17.57) A cópia ``fe`` é uma linha de verdade? É, se noutra tela nasce com ela, na fileira de baixo, uma linha com o
    mesmo jogador na frente como quem matou, ao lado de outra dele ainda viva: são duas kills, mesmo sem nota para o nome.
    vs SSG 6/3 Labs round 7: "Kason.100T" matou às 7107,0 e às 7109,0, e duas telas mostram as duas linhas; só uma tinha a nota
    da 2ª, que passava pela 1ª atrasada (``_lagged``). Nas 13 repetidas vistas nos recortes, nenhuma tela mostra as duas.
    As telas da própria cópia não provam nada: vs WC 7/29 Lair round 8, a do Kason
    (10143,0) lida "GMZ" em três delas."""
    who = NAMES.index(fe.who)
    tiles, born = {ln.tile for ln in fe.lines}, min((ln.birth for ln in fe.lines), default=fe.t)

    def his(ln: Line) -> bool:
        victim, _, killer, _ = _tile_scores(ln, owners.get(ln.tile))
        return killer[who] >= LINE_LEAD and killer[who] >= max(killer) and killer[who] > max(victim)
    for ln in feed:
        if (ln.tile in tiles or not ln.obs or ln.obs[0].pos != 0 or ln.seen < FILL_SEEN or abs(ln.birth - born) > LINE_GAP_S
                or not his(ln)):
            continue
        if any(o.tile == ln.tile and o.obs and 0 < ln.birth - o.birth <= REBORN_WINDOW_S and _last_seen(o) >= ln.birth
               and _side_by_side(o, ln) and his(o) for o in feed):
            return True
    return False


def _not_ended(reborn: list[FeedEvent], rk: RoundKills) -> list[FeedEvent]:
    """As cópias que não são o fim já provado (``ends``) de uma linha contada do round. Pela chave da linha: a leitura rotulada faz
    outros objetos."""
    ended = {_line_key(ln) for e in rk.events for ln in e.ends}
    return [fe for fe in reborn if not any(_line_key(ln) in ended for ln in fe.lines)]


def _count_copies(ev, rk: RoundKills, reborn: list[FeedEvent], before: list[FeedEvent]) -> bool:
    """(0.17.57) As cópias (``reborn``) voltam a contar no round que só fecha com elas (``_reborn_needed``), como o último
    recurso: depois de todas as regras que acham uma linha de verdade. Postas antes, elas fechavam as 5 e ninguém procurava a
    kill que faltava: vs DZ 6/11 Labs round 7, "GMZ.100T -> Shuttle.DZ" contava em 8498,5 e em 8501,0, e
    "Hotancold.100T -> Solo.DZ" (8501,0, nas 5 telas) ficava de fora.

    ``before``: os eventos do round antes dessas regras. A kill do mesmo jogador que uma delas pôs a até REBORN_S da cópia é a
    linha da cópia: as duas não contam juntas."""
    known = {id(ln) for e in before for ln in e.lines}
    new = [e for e in rk.events if e.kind == "kill" and not any(id(ln) in known for ln in e.lines)
           and not any(e is x for x in before)]
    back: list[tuple[FeedEvent, FeedEvent | None]] = []      # (a cópia, o evento que já conta, se ela é só as ``copies`` dele)
    for fe in reborn:
        if any(e.who == fe.who and abs(e.t - fe.t) <= REBORN_S for e in new):
            continue
        lines = {id(ln) for ln in fe.lines}
        now = None if fe.reborn else next((e for e in rk.events if e.kind == "kill" and (
            e is fe or any(id(ln) in lines for ln in e.lines))), None)
        if fe.reborn or now is not None:
            back.append((fe, now))
    if not back or not _reborn_needed(ev, rk, _extra([fe for fe, _ in back])):
        return False
    for fe, now in back:
        if now is None:
            rk.events.append(replace(fe, reborn=False, copies=0))
            rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
        else:
            # (o evento já contava, sem as cópias)
            rk.events[next(i for i, e in enumerate(rk.events) if e is now)] = replace(now, count=now.count + fe.copies,
                                                                                     copies=0)
            rk.kills[now.who] = rk.kills.get(now.who, 0) + fe.copies
    return True


def _late_events(evs: list[FeedEvent], windows: list[tuple]) -> dict[int, list[FeedEvent]]:
    """Grade: round (``id``) -> os eventos achados de novo logo depois do banner dele (``LATE_S``): fora de
    todas as janelas (``_windows``), nascidos do fim da janela até LATE_S depois do banner, com todas as
    linhas nascidas acima da fileira de baixo (``FeedEvent.old_lines``). Quem decide se contam é ``decide``."""
    late = [fe for fe in evs if fe.old_lines and not fe.order_only and not fe.wiped_only and not fe.reborn]
    if not late:
        return {}
    inside = {id(fe) for ev, lo, hi, quiet in windows for fe in late if lo + quiet <= fe.t < hi}
    out: dict[int, list[FeedEvent]] = {}
    for fe in late:
        if id(fe) in inside:
            continue
        for ev, _, hi, _ in windows:
            if hi <= fe.t <= ev.t_start + LATE_S:
                out.setdefault(id(ev), []).append(fe)
                break
    return out


def _fresh_late_events(evs: list[FeedEvent], windows: list[tuple]) -> dict[int, list[FeedEvent]]:
    """Grade (R4): round (``id``) -> as kills aceitas nascidas depois da janela dele e até LATE_NEW_S depois do banner,
    fora de todas as janelas, com linha nova na fileira de baixo (não ``FeedEvent.old_lines``; essas são do
    ``_late_events``). Só contam no round que ainda precisa da última kill (``_fresh_kills``)."""
    fresh = [fe for fe in evs if fe.kind == "kill" and not fe.old_lines and not fe.order_only
             and not fe.wiped_only and not fe.reborn]
    if not fresh:
        return {}
    inside = {id(fe) for ev, lo, hi, quiet in windows for fe in fresh if lo + quiet <= fe.t < hi}
    out: dict[int, list[FeedEvent]] = {}
    for fe in fresh:
        if id(fe) in inside:
            continue
        for ev, _, hi, _ in windows:
            if hi <= fe.t <= ev.t_start + LATE_NEW_S:
                out.setdefault(id(ev), []).append(fe)
                break
    return out


BACK_GAP_S = 1.0       # nenhuma tela lida por isto antes de as telas voltarem
BACK_TILES = 3         # telas que voltam com a mesma linha no ar


def _back_events(evs: list[FeedEvent], windows: list[tuple], presence: list | None, tiles: set[int]
                 ) -> dict[int, list[FeedEvent]]:
    """(0.17.60) Grade: round (``id``) -> as kills e mortes dele que entraram no feed com nenhuma tela lida (a live em tela cheia,
    a grade trocando) e já estavam lá quando as telas voltaram, depois da janela do round. A linha "nasce" na volta, mas a
    hora dela é a do sumiço menos uma vida (FEED_LIFE_S), dentro do tempo sem tela: é essa que diz de que round ela é. Vale com
    BACK_TILES telas voltando com ela no 1º quadro e vendo a linha sumir sozinha (a tela seguiu na grade).

    Tryout 5/5 Labs round 1: o streamer abre a tela do GMZ de 11327 a 11334; "Yuzus.Falcon -> GMZ.100T" entra 1 s antes
    do banner (11330), e as 5 telas voltam em 11334,5 com ela, que some 1 s depois.

    A hora estimada só escolhe o round: o replay do fim do round mostra a linha de novo segundos depois, e o relógio dela sai "?"
    (``old_lines``, ``momentos._hits``)."""
    spans = _tile_spans([r for r in presence or () if int(r[0]) in tiles])
    every = [x for v in spans.values() for x in v]
    inside = [(lo + quiet, hi) for _, lo, hi, quiet in windows]
    out: dict[int, list[FeedEvent]] = {}
    for fe in evs:
        if fe.order_only or fe.wiped_only or fe.reborn or not fe.lines or any(a <= fe.t < b for a, b in inside):
            continue
        back = min(ln.birth for ln in fe.lines)
        came = {ln.tile: ln for ln in fe.lines for a, b in spans.get(ln.tile, ())
                if abs(a - ln.birth) < 0.01 and _last_seen(ln) < b - 0.01}
        before = [b for a, b in every if a < back - 0.01]
        if len(came) < max(BACK_TILES, len({ln.tile for ln in fe.lines})) or not before or max(before) > back - BACK_GAP_S + 0.01:
            continue
        ends = sorted(_last_seen(ln) for ln in came.values())
        t = min(back, max(max(before), ends[len(ends) // 2] - FEED_LIFE_S))
        for ev, lo, hi, quiet in windows:
            if lo + quiet <= t <= ev.t_start + EDGE_S:
                out.setdefault(id(ev), []).append(replace(fe, t=t, late=True, old_lines=True))
                break
    return out


def _add_back(ev, rk: RoundKills, back: list[FeedEvent], friendly: list[FeedEvent] | tuple = ()) -> bool:
    """Põe no round as kills e mortes de ``_back_events``: a kill de quem está vivo, sem outra dele nos REBORN_S antes da volta
    (a mesma linha, lida antes de a tela sumir) nem passar de ROUND_KILLS; a morte de quem ainda não morreu no round, não
    mata depois dela e não é o 5º num round ganho. O replay do fim do round mostra de novo o fim dele, com as linhas que
    ainda estavam no ar (FEED_LIFE_S, com folga): a do jogador que já fez uma kill ali, a última do round ou com uma morte
    logo depois, pode ser só isso, e não conta aqui."""
    put = False
    won = (getattr(ev, "fixed_from", None) or getattr(ev, "result", None)) == WIN
    for fe in sorted(back, key=lambda e: e.t):
        seen = min(ln.birth for ln in fe.lines)
        his = [e for e in (*rk.events, *friendly) if e.kind == fe.kind and e.who == fe.who and -REBORN_S <= e.t - seen <= REBORN_S]
        if his:
            # (outra regra já a contou, com a linha que veio com as telas: a hora dela também é velha)
            back_lines = {_line_key(ln) for ln in fe.lines}
            for i, e in enumerate(rk.events):
                if e in his and seen - 0.01 <= e.t > fe.t + BACK_GAP_S and e.lines and {_line_key(ln) for ln in e.lines} <= back_lines:
                    rk.events[i], put = replace(e, t=fe.t, late=True, old_lines=True), True
            continue
        if fe.kind == "kill":
            last = max(rk.events, key=lambda e: e.t, default=None)
            if (sum(rk.kills.values()) + fe.count > ROUND_KILLS or not _alive_at(rk, fe.who, fe.t)
                    or any(e.kind == "kill" and e.who == fe.who and (last is None or e.t >= last.t - FEED_LIFE_S - 1.5)
                           for e in (*rk.events, *friendly))):
                continue
            rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
        else:
            if (fe.who in rk.died or won and len(rk.died) >= len(NAMES) - 1
                    or any(e.kind == "kill" and e.who == fe.who and e.t > fe.t + ULTIMA_DEAD_S for e in rk.events)):
                continue
            rk.died.add(fe.who)
        rk.events.append(fe)
        put = True
    return put


def _needs_last_kill(ev, rk: RoundKills) -> bool:
    """O round ainda precisa da última kill (ÚLTIMA-F e R4)? Ganho por eliminação (``_by_elimination``), com menos de
    ``ROUND_KILLS`` kills e nenhuma kill contada de ULTIMA_BEFORE_S antes do banner até ULTIMA_AFTER_S depois dele
    (a última kill nasce com o banner: com ela lida, a que falta é de antes), nem kill do LATE (a linha velha
    achada de novo depois do banner: pode ser a mesma kill da linha do banner, vista atrasada numa tela)."""
    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    if result != WIN or sum(rk.kills.values()) >= ROUND_KILLS or not _by_elimination(ev):
        return False
    tb = ev.t_start
    return not any(e.kind == "kill" and (e.late or tb - ULTIMA_BEFORE_S <= e.t <= tb + ULTIMA_AFTER_S)
                   for e in rk.events)


# ÚLTIMA-C (``_short_last``): a última kill do round que o feed mostra só ~1 s, em 1 a 3 telas (no fim do mapa o vídeo
# corta para o placar logo depois do banner). A tela vota no nome que os moldes (a leitura de ``label``) e a rede
# (``Line.net_all``, em todas as telas) leem os dois como quem matou
SHORT_BEFORE_S, SHORT_AFTER_S = 1.0, 0.5    # a linha nasce com o banner
SHORT_NET = 0.80        # a rede: quem matou
SHORT_NET_OTHER = 0.70  # a rede: a vítima é do adversário ("outro")
SHORT_ALONE = (0.90, 0.50, 0.90)   # numa tela só: nota e folga dos moldes, e a rede
SHORT_CLOSE_S = 0.5     # as linhas da mesma kill nas telas


def _short_votes(rk: RoundKills, tb: float, banner: "_BannerLines") -> list[dict]:
    """As kills curtas do banner: {"t", "who", "lines"} por nome, das linhas novas da fileira de baixo nascidas de
    SHORT_BEFORE_S antes a SHORT_AFTER_S depois do banner, fora dos eventos do round, em que os moldes e a rede leem o
    mesmo nome nosso como quem matou e ninguém nosso como vítima."""
    counted = {id(ln) for fe in rk.events for ln in fe.lines}
    out: list[dict] = []
    for ln in banner.lines[bisect_left(banner.births, tb - SHORT_BEFORE_S):bisect_right(banner.births, tb + SHORT_AFTER_S)]:
        p = getattr(ln, "net_all", None)
        if p is None or id(ln) in counted or not ln.obs or ln.obs[0].pos != 0 or banner.message_near(ln.birth):
            continue
        v, k, _, kq = label(ln, banner.owners.get(ln.tile))
        n = len(NAMES)
        if k is None or v is not None or p[NAMES.index(k)] < SHORT_NET or 1 - sum(p[n:2 * n]) < SHORT_NET_OTHER:
            continue
        # a kill dele de até LAG_MAX_S antes, vista atrasada nesta tela: só é outra se a tela mostra as duas ao mesmo
        # tempo (JJ 12/9 Bank round 10: as do Kason de 5806,0 e 5809,0 na tela 0)
        last = [e for e in rk.events if e.kind == "kill" and e.who == k and 0 <= ln.birth - e.t <= LAG_MAX_S]
        if last and not any(m.tile == ln.tile and _last_seen(m) >= ln.birth for e in last for m in e.lines):
            continue
        mine = next((c for c in out if c["who"] == k and abs(c["t"] - ln.birth) <= SHORT_CLOSE_S
                     and ln.tile not in {m.tile for m in c["lines"]}), None)
        if mine is None:
            mine = {"t": ln.birth, "who": k, "lines": [], "alone": False}
            out.append(mine)
        mine["lines"].append(ln)
        mine["alone"] |= (kq[0] >= SHORT_ALONE[0] and kq[1] >= SHORT_ALONE[1]
                          and p[NAMES.index(k)] >= SHORT_ALONE[2])
    return out


def _short_last(ev, rk: RoundKills, banner: "_BannerLines") -> int:
    """ÚLTIMA-C: o round ganho com menos de ``ROUND_KILLS`` kills, sem kill no banner, ganha a kill curta lida em 2 telas
    ou mais, ou numa só com leitura nítida (SHORT_ALONE). No round que acabou por eliminação (``_by_elimination``)
    entram as que couberem nas 5; no que nada diz como acabou (o último round do mapa não tem placar depois dele,
    sem motivo lido no banner), só se elas fecham as 5 (a última kill junto com o banner é a eliminação). Nunca é o
    primeiro duelo (``FeedEvent.last``). Quantas entraram.

    Censo de 22/12 (lives de treino): 14 rounds, 13 deles o último do mapa, com 3 ou 4 kills lidas; nos 3 com gabarito
    de kills (JJ 12/9 Bank r10 e Clubhouse r12), o nome é o que falta."""
    from .objective import banner_objective

    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    total = sum(rk.kills.values())
    if result != WIN or not 0 < total < ROUND_KILLS:
        return 0
    tb = ev.t_start
    if any(e.kind == "kill" and (e.late or tb - ULTIMA_BEFORE_S <= e.t <= tb + ULTIMA_AFTER_S) for e in rk.events):
        return 0
    over = _by_elimination(ev)
    if not over:
        reason = getattr(ev, "reason_text", "") or ""
        if (reason_side(reason) is not None or banner_objective(ev) is not None or "FAIL" in normalize(reason)
                or for_decision(ev)[0] is not None):
            return 0
    good = [c for c in _short_votes(rk, tb, banner)
            if (len(c["lines"]) >= 2 or c["alone"]) and _alive_at(rk, c["who"], c["t"])
            and not banner.teamkill(c, rk.events)]
    if not good or total + len(good) > ROUND_KILLS or (not over and total + len(good) != ROUND_KILLS):
        return 0
    for c in good:
        order = {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in c["lines"]}
        rk.events.append(FeedEvent(c["t"], "kill", c["who"], 1, len(order), order, last=True, lines=tuple(c["lines"])))
        rk.kills[c["who"]] = rk.kills.get(c["who"], 0) + 1
    return len(good)


SHORT_DEATH_TILES = 2   # a morte curta do banner: telas em que a rede a lê (SHORT_NET, com quem matou de fora)


def _short_deaths(rk: RoundKills, tb: float, banner: "_BannerLines") -> int:
    """A morte que o feed mostra só ~1 s, junto com o banner: no fim do mapa o vídeo corta para o placar, e a linha vista
    até MIN_OBS vezes fica com a leitura dos moldes (``_net_alone``: o relâmpago, que pode ser a linha entrando
    deslocada). Vale quando a rede lê a mesma morte em SHORT_DEATH_TILES telas ou mais (SHORT_NET, e quem matou não é
    nosso), nas linhas nascidas de SHORT_BEFORE_S antes a SHORT_AFTER_S depois do banner, e nenhuma linha dessa hora o
    mostra matando: é a kill dele entrando, lida no papel trocado (vs JJ 12/11 Border round 5; CAG 11/4 Villa round 1, numa
    tela). Nunca é o primeiro duelo (``FeedEvent.last``). Quantas entraram.

    C9 6/29 Lair round 12: "Monk.c9 -> Hotancold.100T", nítida, 2 quadros em 2 telas; o Hotancold ficava vivo.
    Nas 68 lives em grade do treino entra só mais uma, a do Spiritz no fim do M80 5/26 Fortress round 12, que o banner (time
    eliminado) confirma. As outras 2 mortes assim, de uma tela só, são a kill dele no papel trocado."""
    n = len(NAMES)
    counted = {id(ln) for fe in rk.events for ln in fe.lines}
    near = banner.lines[bisect_left(banner.births, tb - SHORT_BEFORE_S - GROUP_GAP_S):
                        bisect_right(banner.births, tb + SHORT_AFTER_S + GROUP_GAP_S)]
    added = 0
    for i, who in enumerate(NAMES):
        if who in rk.died:
            continue
        mine = [ln for ln in near if ln.seen <= MIN_OBS and ln.obs and id(ln) not in counted
                and tb - SHORT_BEFORE_S <= ln.birth <= tb + SHORT_AFTER_S and (p := getattr(ln, "net_all", None)) is not None
                and p[n + i] >= SHORT_NET and 1 - sum(p[:n]) >= SHORT_NET_OTHER]
        mine = [ln for ln in mine if ln.birth - mine[0].birth <= SHORT_CLOSE_S]
        if (len({ln.tile for ln in mine}) < SHORT_DEATH_TILES
                or any((getattr(ln, "net_all", None) or (0.0,) * n)[i] >= NET_CONFIRM for ln in near)
                or any(e.kind == "kill" and e.who == who and abs(e.t - mine[0].birth) <= GROUP_GAP_S for e in rk.events)):
            continue
        order = {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in mine}
        rk.events.append(FeedEvent(mine[0].birth, "morte", who, 1, len(order), order, short=True, last=True,
                                   lines=tuple(mine)))
        rk.died.add(who)
        added += 1
    return added


# CONTA-F (``_fill_kills``): a kill lida numa tela só que completa a conta do round ganho por eliminação
FILL_SEEN = 9           # a linha vista pelo menos isso (a linha de verdade fica ~5 s; o relâmpago, 1-2 s)
FILL_MARGIN = 0.05      # folga do nome de quem matou sobre o 2º nome, na tela que leu
FILL_NEAR = 2           # outras telas com uma linha nascida junto (a até LINE_GAP_S): a linha física existe


def _doubtful(fe: FeedEvent, feed: list[Line], owners: dict[int, str]) -> bool:
    """(0.17.57) O nome da kill lida numa tela só é fraco para entrar no lugar de uma cópia? É, sem a nota e a folga da troca
    de nome (RENAME_MIN, RENAME_MARGIN), ou com outro dos nossos na frente como quem matou (LINE_LEAD) em mais telas da mesma
    linha física (a mesma fileira, nascida a até LINE_GAP_S, vista FILL_SEEN vezes) do que ele."""
    if fe.score < RENAME_MIN or round(fe.margin, 6) < RENAME_MARGIN:
        return True
    mine = max(fe.lines, key=lambda m: m.seen)
    ahead: dict[str, set[int]] = {fe.who: {mine.tile}}
    for m in feed:
        if (m.tile == mine.tile or not m.obs or not mine.obs or m.obs[0].pos != mine.obs[0].pos or m.seen < FILL_SEEN
                or abs(m.birth - mine.birth) > LINE_GAP_S):
            continue
        k = _tile_scores(m, owners.get(m.tile))[2]
        if max(k) >= LINE_LEAD:
            ahead.setdefault(NAMES[int(np.argmax(k))], set()).add(m.tile)
    return any(len(v) > len(ahead[fe.who]) for v in ahead.values())


def _fill_kills(ev, rk: RoundKills, need: list[FeedEvent], feed: list[Line], opener: FeedEvent | None = None,
                apart: tuple[list[float], list[Line]] | None = None, owners: dict[int, str] | None = None,
                waiting: int = 0, by_tile: dict[int, list[Line]] | None = None) -> int:
    """CONTA-F: no round ganho por eliminação (``_by_elimination``) que, depois da ÚLTIMA-F, ainda tem menos de
    ``ROUND_KILLS`` kills, os 5 adversários morreram e falta kill nossa: as kills lidas numa tela só (``need``,
    ``FeedEvent.needed_only``: abaixo de SINGLE_KILLER e sem o apoio da linha física) completam a conta, das de nota
    maior para a menor, sem passar de ROUND_KILLS. Só vale a linha vista FILL_SEEN vezes, com FILL_MARGIN de folga
    sobre o 2º nome e nascida junto com linhas de FILL_NEAR outras telas (a linha física existe nelas, mesmo sem
    nome lido); quem matou não tem morte contada antes dela, nem kill contada nos REBORN_S antes dela (a cópia
    renascida) ou achada de novo depois do banner (``FeedEvent.late``) nos REBORN_S depois dela (a mesma kill, uma
    fileira acima: SSG 6/16 pt 2 Bank round 3, GMZ 2 kills confirmadas pelo analista; uma kill comum do mesmo
    jogador logo depois não trava: LIQUID 11/3 Villa round 1 e SSG 5/21 Border round 7, duas kills em 5 s); e
    nenhum evento contado tem a mesma linha física noutra tela sem linha nesta (a tela leu outro nome nela).

    A linha com as duas caixinhas da mesma cor (``apart``, o ``_apart_index`` do feed; SAME_TEAM_CUT, a mesma trava das
    kills comuns) não completa: é o adversário matando o adversário (SSG 6/16 pt 2 Border round 11: "Raid.SSG ->
    Dream.SSG", lado -0,05 a 0,12 em 4 telas, contava como a 5ª kill, do GMZ; nas kills completadas certas da mesma
    live o lado fica de 0,75 a 1,13).

    ``waiting``: quantas cópias esperam a conta fechar (``_reborn_needed``). A linha com o nome em dúvida (``_doubtful``,
    com o dono de cada tela em ``owners``) não tira o lugar delas. vs DZ 6/11 Border round 8: "Kason.100T -> Kiru4KT.DZ"
    (1984,5), lida "Spiritz" (0,68, folga 0,07) numa tela, com o Kason na frente em três. As 7 de treino que entram no lugar
    de uma cópia têm de 0,72 a 0,81, e de 0,08 a 0,14 de folga.

    Nem a linha de que uma kill contada é o fim (``_rest_of``, com as trilhas de cada tela em ``by_tile``): é a mesma.

    No round que só se sabe que acabou cedo (``RoundEvent.early_end``), não: os adversários que faltam podem ter saído do jogo
    vivos, e a linha fraca viraria uma kill que não existiu.

    Nas lives conferidas (10 lotes, 20/12): kills completadas certas FaZe 5/3, SSG 5/21, Tryout 5/5 (Kason.SSG,
    Hotancold.M80: o nick com outra tag mal lido nas outras telas), JJ 12/11, Liquid 11/3, WC 5/22; sem as travas, a
    leitura de uma tela dava o nome errado em 11 de 35 (relâmpago de 1-2 s, linha sem outra tela, folga de 0,03:
    FaZe 5/3 Labs round 3, a linha de 6746,5 lida "Spiritz" numa tela e "GMZ" em três)."""
    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    if result != WIN or not _by_elimination(ev, early=False):
        return 0
    added = 0
    for fe in sorted(need, key=lambda e: -e.score):
        if sum(rk.kills.values()) >= ROUND_KILLS:
            break
        # a linha que só ordenava e virou o primeiro duelo (``opener``) já conta: é a mesma, lida de novo
        if opener is not None and opener.kind == "kill" and opener.who == fe.who and abs(fe.t - opener.t) <= REBORN_S:
            continue
        if any(e.kind == "kill" and e.who == fe.who and (0 <= fe.t - e.t <= REBORN_S
                                                         or (e.late or e.solo) and 0 <= e.t - fe.t <= REBORN_S
                                                         or by_tile and _rest_of(e.lines, fe.lines, by_tile))
               for e in rk.events):
            continue
        if not _alive_at(rk, fe.who, fe.t):
            continue
        ln = max(fe.lines, key=lambda m: m.seen)
        if ln.seen < FILL_SEEN or round(fe.margin, 6) < FILL_MARGIN:
            continue
        near = {m.tile for m in feed if m.tile != ln.tile and m.seen >= MIN_OBS and abs(m.birth - ln.birth) <= LINE_GAP_S}
        if len(near) < FILL_NEAR:
            continue
        if any(any(m.tile != ln.tile and abs(m.birth - ln.birth) <= LINE_GAP_S for m in e.lines)
               and not any(m.tile == ln.tile and abs(m.birth - ln.birth) <= LINE_GAP_S for m in e.lines)
               for e in rk.events):
            continue
        if any(x is ln for e in rk.events for x in e.lines):
            continue
        if apart is not None and _same_team(fe, apart):
            continue
        if waiting and sum(rk.kills.values()) + waiting >= ROUND_KILLS and _doubtful(fe, feed, owners or {}):
            continue
        rk.events.append(replace(fe, needed_only=False, filled=True))
        rk.kills[fe.who] = rk.kills.get(fe.who, 0) + 1
        added += 1
    return added


def scratch_maps(maps) -> list:
    """Cópia dos mapas para um ``decide`` de rascunho (as passadas da leitura com os nicks aprendidos): mapas e rounds
    novos, que ganham o próprio ``kills``; o resto (leituras, miniaturas, fotos dos bans) é o mesmo objeto, que o
    ``decide`` não muda."""
    out = []
    for m in maps:
        c = copy.copy(m)
        c.rounds = [copy.copy(ev) for ev in m.rounds]
        c.discarded = [copy.copy(ev) for ev in getattr(m, "discarded", [])]
        out.append(c)
    return out


# a kill da leitura com os nicks aprendidos sem nenhuma kill nossa a até EXTRA_GAP_S (a mesma linha lida com outro nome)
EXTRA_GAP_S = 1.5


def _add_extra(rk: RoundKills, extra: list[FeedEvent], index: dict | None = None,
               opener: FeedEvent | None = None, by_tile: dict[int, list[Line]] | None = None) -> bool:
    """Põe no round o que só a leitura com os nicks aprendidos achou (``feedalt.extra_events``), sem tirar nem trocar
    nada do que já está nele:

    - a kill sem nenhuma kill nossa contada a até ``EXTRA_GAP_S`` (senão é a mesma linha, lida com outro nome), com
      quem matou vivo antes dela (``_alive_at``) e sem passar das ``ROUND_KILLS`` do round. Ela pode ser o primeiro
      duelo. A lida numa tela só não conta se a rede, na mesma linha, não dá o nome como quem matou (``Line.net_all``,
      NET_CONFIRM): nas lives de treino (22/12), das 13 kills de uma tela só dessa leitura, as 11 que a rede confirma
      (0,65 a 0,98) são de verdade, e as 2 que ela não vê (0,01 e 0,02) são a kill de outro nosso com o começo do nome
      tampado: "GMZ" na linha do Hotancold (ELI 5/28 Border round 12) e na do Kason (SCARZ 5/27 Labs round 6);
      (0.17.60) A linha que o rastreio partiu em duas (``_rest_of``, com as trilhas de cada tela em ``by_tile``) é uma kill só:
      o fim dela, com o começo já contado, não entra; o começo dela entra no lugar do fim;
      (0.17.63) nem a linha de uma kill já contada que uma tela parada mostrou tarde (``_missed``), nem a de uma pilha (``_in_pile``), nem a
      que já é uma das contadas juntas (``_one_of``);
    - a morte de quem ainda não morreu no round e não tem kill contada depois dela (``FeedEvent.late`` e ``extra``).
      A vítima com o nick aprendido troca às vezes um dos nossos por outro: ela só é o primeiro duelo com a cor
      confirmando morte nossa e sem ícone de outro nosso apagando perto (``RoundKills._opens``).
      (0.17.63) Na linha com a cor de kill nossa (``_kill_colored``) ninguém nosso morreu: o nick é do adversário.

    Medido em 20/12 (espelho do dia), contra a 0.17.42: icones_parte_1 treino Kills +11, Died +3, 1º duelo +1, prova
    cega Kills +20, Died +5, 1º duelo +3; os 10 conjuntos de antes, treino Kills +10, Died +15, 1º duelo +2, prova
    cega Kills +21, Died +12, 1º duelo +3; nenhuma célula de certa para errada. Com a leitura dos nicks aprendidos no
    lugar da de sempre (ela decidindo tudo) eram 8 células piores na prova cega: o Atom.100T lido como Spiritz ou
    Kason, com a mesma tag dos outros. Devolve se pôs algum."""
    put = False
    for fe in extra:
        if fe.kind == "kill" and index is not None:
            # (F5) as mesmas linhas na leitura de sempre (``index``: (tela, nascimento) -> linha), com a rede: se ela lê
            # morte nossa ou outro nosso matando em todas que leu, a kill não entra (Tryout 5/5 Consulate round 5: a
            # morte do Hotancold de 1590,5, lida "Atom matou" com 0,61 e 0,73 de nota e 0,05 e 0,06 de folga pelos
            # nicks aprendidos nas telas 1 e 3, e "Hotancold morreu" pela rede com 0,66 e 0,93, dava uma kill ao Atom)
            mains = [index.get((x.tile, round(x.birth, 2))) for x in fe.lines]
            mains = [m for m in mains if m is not None and getattr(m, "net_p", None) is not None]
            if mains and all(_net_says_death(m, ("kill", fe.who)) for m in mains):
                continue
            if _net_lacks(fe, index):
                continue
        if fe.kind == "kill":
            near = [e for e in rk.events if e.kind == "kill" and abs(e.t - fe.t) <= EXTRA_GAP_S]
            if (near and all(e.who == fe.who and e.count == fe.count and e.lines
                                              and all(getattr(x, "net_only", False) for x in e.lines) for e in near)
                    and sum(rk.kills.values()) - sum(e.count for e in near) + fe.count <= ROUND_KILLS
                    and _alive_at(rk, fe.who, fe.t)):
                # a kill de perto é a mesma, do mesmo jogador, e só a rede a leu: a da leitura com os
                # nicks aprendidos fica no lugar dela, como sem a rede (SSG 5/4 Bank round 7: a kill do Kason de 8256
                # lida pela rede numa tela só, conta do round, tirava a dos nicks aprendidos em 2 telas)
                for e in near:
                    rk.events.remove(e)
                    rk.kills[e.who] -= e.count
                near = []
            if near and not _two_kills(fe, near, extra):
                continue
            shown = [m for e in rk.events if by_tile and e.kind == "kill" and e.who == fe.who for m in e.lines
                     if 0 <= fe.t - m.birth <= REBORN_WINDOW_S]
            if shown and all(_missed(list(fe.lines), shown, by_tile, {})):      # (sem rótulo nenhum: qualquer linha da tela conta)
                continue
            his = [e for e in rk.events if by_tile and e.kind == "kill" and e.who == fe.who and e.count == fe.count == 1]
            same = [e for e in rk.events if e.kind == "kill" and e.who == fe.who and e.lines]
            if any(e.piled and _in_pile(list(fe.lines), list(e.lines), e.count) for e in same):
                continue
            if any(_one_of(fe, e) for e in same):
                continue
            whole = next((e for e in his if _rest_of(fe.lines, e.lines, by_tile)), None)
            if whole is not None:
                rk.events = [replace(e, ends=(*e.ends, *fe.lines)) if e is whole else e for e in rk.events]
                continue
            ends = {_line_key(x) for x in fe.ends}
            rest = next((e for e in his if _rest_of(e.lines, fe.lines, by_tile) or ends & {_line_key(x) for x in e.lines}), None)
            if sum(rk.kills.values()) + (fe.count if rest is None else 0) > ROUND_KILLS or not _alive_at(rk, fe.who, fe.t):
                continue
            if rest is not None:
                rk.events = [e for e in rk.events if e is not rest]
                rk.kills[fe.who] -= rest.count
                fe = replace(fe, ends=(*fe.ends, *rest.lines))
            rk.events.append(fe)
            rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
        else:
            if fe.who in rk.died or any(e.kind == "kill" and e.who == fe.who and e.t > fe.t + ULTIMA_DEAD_S
                                        for e in rk.events):
                continue
            if index is not None and (_net_denies(fe, index)
                                      or _kill_colored([index[_line_key(x)] for x in fe.lines if _line_key(x) in index])):
                continue
            if _own_kill(fe, rk, opener) or _his_death(fe, rk):
                continue
            rk.events.append(replace(fe, late=True, extra=True))
            rk.died.add(fe.who)
        put = True
    return put


def _one_of(fe: FeedEvent, e: FeedEvent) -> bool:
    """A kill ``fe`` é uma das contadas em ``e``, do mesmo jogador: metade ou mais das linhas dela são linhas de ``e``, que junta duas
    ou mais kills (ou uma, se ``fe`` é de uma tela só), e nenhuma tela de ``fe`` mostra em ``e`` mais linhas do que as contadas?"""
    keys = {_line_key(x) for x in fe.lines}
    return (bool(keys) and (e.count > 1 or fe.tiles < 2) and 2 * len(keys & {_line_key(x) for x in e.lines}) >= len(keys)
            and all(sum(m.tile == tile for m in e.lines) <= e.count for tile in {x.tile for x in fe.lines}))


def _own_extra(extra: list[FeedEvent], rk: RoundKills, apart: tuple[list[float], list[Line]],
               index: dict, copies: list[FeedEvent] | tuple = ()) -> tuple[list[FeedEvent], list[FeedEvent]]:
    """(0.17.63) (o que da leitura com os nicks aprendidos pode entrar no round, as kills dela que não são nossas). A kill fica
    sem as linhas que já são morte nossa (``_own_rows``); as que sobram têm de passar pela cor (``_same_team``, com o
    ``apart`` do feed) e, se perdeu linhas e ficou numa tela só, pela rede (``_net_lacks``). A que está na linha de uma kill nossa
    já contada não é recusada: é essa kill, com o nome certo ou não, e quem decide é ``_add_extra``. A que perdeu linhas e tem
    metade ou mais das que sobram nas de uma kill contada é ela, e não entra: no SR 7/14 Kafe round 12 refeito sem a rede e sem
    a cor, a do Spiritz de 2934,0, que as duas leituras juntavam com a linha da morte do Atom de 2932,0, contava duas vezes. Também nas
    das ``copies``: as que a leitura de sempre já deu como a mesma kill numa tela atrasada. Menos se uma tela mostra mais linhas da
    kill do que as contadas: a cópia pode ser a que ficou de fora."""
    good, bad = [], []
    counted = [e for e in rk.events if e.kind == "kill" and e.lines]
    short = [e for e in counted if any(sum(m.tile == x.tile for m in e.lines) > e.count for x in e.lines)]
    known = [*counted, *(c for c in copies if c.kind == "kill" and c.lines
                         and not any(e.who == c.who and 0 <= c.t - e.t <= LAG_MAX_S for e in short))]
    for fe in extra:
        own = _own_rows(fe, rk) if fe.kind == "kill" and fe.lines else fe
        if own is None:
            continue
        # (sem as linhas da morte a hora dela muda, e _add_extra, que só olha a hora, contaria outra vez a mesma kill)
        if own is not fe and 2 * sum(any(_on_row(ln, e) for e in known) for ln in own.lines) >= len(own.lines):
            continue
        if own.kind == "kill" and own.lines and not any(_on_row(ln, e) for ln in own.lines for e in counted) and (
                _same_team(own, apart) or own is not fe and _net_lacks(own, index)):
            bad.append(own)
        else:
            good.append(own)
    return good, bad


def _net_lacks(fe: FeedEvent, index: dict) -> bool:
    """A kill lida numa tela só não tem a rede com ela: nas mesmas linhas da leitura de sempre (``index``: (tela, nascimento)
    -> linha), a rede não dá o nome como quem matou (NET_CONFIRM). Sem a rede nelas, não se sabe: False."""
    # (a kill que o rastreio partiu em duas, ``_rest_of``: as telas e a rede do fim dela também provam)
    both = (*fe.lines, *fe.ends)
    if fe.tiles >= 2 or len({x.tile for x in both}) >= 2:
        return False
    nets = [m.net_all for m in (index.get((x.tile, round(x.birth, 2))) for x in both)
            if m is not None and getattr(m, "net_all", None) is not None]
    return bool(nets) and max(p[NAMES.index(fe.who)] for p in nets) < NET_CONFIRM


def _own_kill(fe: FeedEvent, rk: RoundKills, opener: FeedEvent | None = None) -> bool:
    """(0.17.53) A morte da leitura com os nicks aprendidos está nas mesmas linhas da tela (metade ou mais das dela) de
    uma kill já contada do mesmo jogador (ou de ``opener``, a linha fraca que virou o primeiro duelo): é a linha da kill,
    "Hotancold.100T -> Vulspur", lida ao contrário. Packer 1/6 Labs rounds 3 e 10 (conferidos nos recortes): o Hotancold
    ganhava uma morte na hora da própria kill.

    A mesma linha é a mesma tela, o mesmo nascimento e a mesma fileira: na troca de tiros, a kill e a morte dele entram às
    vezes no mesmo quadro, uma em cima da outra (em 40 de 512 trocas do treino, em metade das telas ou mais)."""
    mine = {_line_key(x) for x in fe.lines or ()}
    kills = [e for e in (*rk.events, *((opener,) if opener is not None else ())) if e.kind == "kill" and e.who == fe.who]
    return bool(mine) and any(2 * len(mine & {_line_key(x) for x in e.lines or ()}) >= len(mine) for e in kills)


def _his_death(fe: FeedEvent, rk: RoundKills) -> bool:
    """(0.17.65) Todas as linhas da morte ``fe`` da leitura com os nicks aprendidos já são as da morte contada de outro dos nossos, que
    mais telas ainda dão? A linha tem um morto só: é a morte dele, com o nome trocado em algumas telas. "[um deles] -> Kason" em 4 telas,
    com o nick aprendido lendo "Atom" em 2 delas, matava os dois."""
    mine = {_line_key(x) for x in fe.lines or ()}
    return bool(mine) and any(e.kind == "morte" and e.who != fe.who and e.tiles > fe.tiles
                              and mine <= {_line_key(x) for x in e.lines or ()} for e in rk.events)


def _line_key(ln: Line) -> tuple:
    """A mesma linha da tela em duas leituras (a de sempre e a com os nicks aprendidos são objetos diferentes)."""
    return ln.tile, round(ln.birth, 2), ln.obs[0].pos if ln.obs else None


def _net_denies(fe: FeedEvent, index: dict) -> bool:
    """A morte da leitura com os nicks aprendidos em que a rede, nas mesmas linhas (``index``: (tela, nascimento) -> linha
    da leitura de sempre, e ``_line_key`` -> linha), lê outra coisa em todas que leu e não dá a morte dele em nenhuma (OTHER_HINT):

    - o próprio jogador matando, com a vítima de fora (OTHER_SHARP nos dois em metade das telas ou mais, OTHER_NET nas
      outras). ELI 5/28 Consulate round 5: "Atom.100T -> tucanq", o nick deles parecido com o "Atom" aprendido, lida como
      a morte dele em 2 telas;
    - outro dos nossos morrendo (NET_CONFIRM em todas, ou o mesmo em todas com NET_CONFIRM numa). Weibo 5/6 Chalet round 1:
      a morte do Hotancold, com a linha do fogo amigo deles entrando por baixo, lida como a do Kason em 2 telas.

    (0.17.63) Com duas linhas nascidas no mesmo quadro na mesma tela, a mesma é a da mesma fileira: a rede dava "-> Kason" com 0,90
    e 0,88, e era olhada a mensagem "SpiriTz.100T has found the bombs", nascida em cima dela; a morte do Kason virava também a do
    Atom (M80 9/6 Kafe round 10). Só a morte: nas kills, a linha exata deixava entrar a mesma kill achada de novo mais tarde, no
    lugar da que mais telas viram nascer (FaZe 5/3 Labs round 3)."""
    i, size = NAMES.index(fe.who), len(NAMES)
    nets = [m.net_all for m in (index.get(_line_key(x), index.get((x.tile, round(x.birth, 2)))) for x in fe.lines)
            if m is not None and getattr(m, "net_all", None) is not None]
    if not nets or any(p[size + i] >= OTHER_HINT for p in nets):
        return False
    dead = [max((x, j) for j, x in enumerate(p[size:2 * size])) for p in nets]
    if len({j for _, j in dead}) == 1 and max(dead)[0] >= NET_CONFIRM and min(dead)[0] >= OTHER_HINT:
        return True
    kills = [min(p[i], 1 - sum(p[size:2 * size])) for p in nets if max(p[size:2 * size]) < NET_CONFIRM]
    return not kills or (min(kills) >= OTHER_NET and 2 * sum(x >= OTHER_SHARP for x in kills) >= len(kills))


def _two_kills(fe: FeedEvent, near: list[FeedEvent], extra: list[FeedEvent] = ()) -> bool:
    """A kill da leitura rotulada perto de outra kill nossa é outra kill: numa tela, a linha dela e
    outra linha do evento perto nascem em horas diferentes e ficam na tela juntas (2 linhas físicas), e nas linhas
    dela o nome novo tem RENAME_MIN e RENAME_MARGIN sobre o do evento perto."""
    if len(near) != 1:
        return False
    e = near[0]
    if e.who == fe.who or e.late or e.last or e.filled:
        return False
    mine = {(x.tile, round(x.birth, 2)) for x in fe.lines}
    two = False
    for a in fe.lines:
        for b in e.lines:
            if b.tile != a.tile or (b.tile, round(b.birth, 2)) in mine or abs(b.birth - a.birth) < 0.25:
                continue
            if abs(b.birth - a.birth) > EXTRA_GAP_S:
                continue
            lo, hi = (a, b) if a.birth < b.birth else (b, a)
            if hi.birth <= _last_seen(lo) + 0.25:
                two = True
    if not two:
        return False
    new, old = _role_score(fe.lines, fe.who, "kill"), _role_score(fe.lines, e.who, "kill")
    return new >= RENAME_MIN and new - old >= RENAME_MARGIN


# o lado pela cor (``feedcor``, ``Line.side``) que confirma a kill da CONTA-F (de +SIDE_CUT para cima) e a morte extra
# (de -SIDE_CUT para baixo) como primeiro duelo (``RoundKills._opens``)
SIDE_CUT = 0.5
EXTRA_ICON_BEFORE_S = 3.0   # a morte extra não é o 1º duelo com ícone de outro nosso apagando de tanto antes dela
EXTRA_ICON_AFTER_S = 0.5    # até tanto depois


def _by_color(e: FeedEvent) -> bool:
    """A kill da CONTA-F ou a morte extra: só é o primeiro duelo com a cor confirmando (``RoundKills._opens``)."""
    return (e.filled and not e.spliced) or (e.late and e.extra)


def _side_index(feed: list[Line]) -> tuple[list[float], list[Line]]:
    """As linhas com o lado pela cor (``Line.side``) vistas ``MIN_OBS`` vezes ou mais, por nascimento."""
    by = sorted((m.birth, i) for i, m in enumerate(feed) if m.side is not None and m.seen >= MIN_OBS)
    return [b for b, _ in by], [feed[i] for _, i in by]


def _event_side(fe: FeedEvent, index: tuple[list[float], list[Line]]) -> float | None:
    """A mediana, entre as telas, do lado (``Line.side``) da linha física do evento: em cada tela, a linha nascida na
    mesma posição mais perto (a até LINE_GAP_S) de uma linha do evento. None sem cor em nenhuma tela.

    Medido nas lives conferidas (20/12): nas kills da CONTA-F certas como 1º duelo, perto de +1 em quase todas as
    telas; na linha do adversário matando o adversário (SSG 6/16 pt 2 Border round 11), perto de 0 nas 4 telas com a
    cor; nas mortes extras certas, perto de -1."""
    import bisect

    births, cand = index
    vals: dict[int, tuple[float, float]] = {}
    for ln in fe.lines:
        pos = ln.obs[0].pos if ln.obs else None
        a = bisect.bisect_left(births, ln.birth - LINE_GAP_S)
        b = bisect.bisect_right(births, ln.birth + LINE_GAP_S)
        for m in cand[a:b]:
            if (m.obs[0].pos if m.obs else None) != pos:
                continue
            d = abs(m.birth - ln.birth)
            if m.tile not in vals or d < vals[m.tile][0]:
                vals[m.tile] = (d, m.side)
    return float(np.median([x for _, x in vals.values()])) if vals else None


SAME_TEAM_CUT = 0.25     # |lado| abaixo disto: os dois nomes da mesma cor (TK lido: -0,07 a 0,09)
SAME_TEAM_TILES = 2     # telas com a cor que dizem que a linha da kill é do mesmo time (``_event_sides``)
SAME_TEAM_MANY = 3      # ... e com isto, uma tela só pode dizer outra coisa, se a rede confirma (``_all_but_one``)


def _apart_index(feed: list[Line]) -> tuple[list[float], list[Line]]:
    """Como ``_side_index``, com o lado das caixinhas separadas (``Line.side_apart``)."""
    by = sorted((m.birth, i) for i, m in enumerate(feed) if m.side_apart is not None and m.seen >= MIN_OBS)
    return [b for b, _ in by], [feed[i] for _, i in by]


SAME_LINE_S = 0.25      # a mesma linha física em outra tela: nascida a até isto (``_event_sides``)


def _event_sides(fe: FeedEvent, index: tuple[list[float], list[Line]]) -> list[float]:
    """O lado das caixinhas separadas (``Line.side_apart``) da linha física do evento, um por tela: nas telas do
    evento, o das linhas dele (a mediana; a tela fica de fora se nenhuma linha dela tem o lado); nas outras, o da
    linha na mesma fileira nascida a até SAME_LINE_S de uma linha do evento. Não a linha vizinha: a morte nossa 0,5 s
    depois (-1) puxava a mediana para 0 (SSG 6/16 pt 2 Border round 8, a kill do Hotancold em 4810,5)."""
    import bisect

    births, cand = index
    # só uma linha física do evento: o grupo junta linhas de até GROUP_GAP_S, e a de 1,5 s depois pode ser outra (a
    # morte nossa ou a kill de outro jogador logo depois). Vale a hora com mais linhas do evento (até SAME_LINE_S
    # depois dela), a mais cedo no empate: no CAG 11/4 Villa round 12, a kill do Spiritz em 5801,5 nas 5 telas tinha
    # na tela 6 a morte do Hotancold de 5800,0 lida "Spiritz", e o lado dessa morte derrubava a kill
    first = min(sorted({ln.birth for ln in fe.lines}),
                key=lambda b: (-sum(1 for ln in fe.lines if b <= ln.birth <= b + SAME_LINE_S), b))
    lines = [ln for ln in fe.lines if first <= ln.birth <= first + SAME_LINE_S]
    own: dict[int, list[float]] = {}
    for ln in lines:
        own.setdefault(ln.tile, [])
        if ln.side_apart is not None and ln.seen >= MIN_OBS:
            own[ln.tile].append(ln.side_apart)
    vals = {t: float(np.median(v)) for t, v in own.items() if v}
    near: dict[int, tuple[float, float]] = {}
    for ln in lines:
        pos = ln.obs[0].pos if ln.obs else None
        a = bisect.bisect_left(births, ln.birth - SAME_LINE_S)
        b = bisect.bisect_right(births, ln.birth + SAME_LINE_S)
        for m in cand[a:b]:
            if m.tile in own or (m.obs[0].pos if m.obs else None) != pos:
                continue
            d = abs(m.birth - ln.birth)
            if m.tile not in near or d < near[m.tile][0]:
                near[m.tile] = (d, m.side_apart)
    vals.update({t: x for t, (_, x) in near.items()})
    return list(vals.values())


def _same_team(fe: FeedEvent, index: tuple[list[float], list[Line]]) -> bool:
    """As duas caixinhas da linha do evento têm a mesma cor (lado perto de 0, SAME_TEAM_CUT) em SAME_TEAM_TILES telas ou
    mais, e em todas as que têm a cor? É fogo amigo nosso ou o adversário matando o adversário."""
    sd = _event_sides(fe, index)
    return len(sd) >= SAME_TEAM_TILES and max(abs(x) for x in sd) < SAME_TEAM_CUT


def _all_but_one(fe: FeedEvent, index: tuple[list[float], list[Line]]) -> bool:
    """(0.17.63) SAME_TEAM_MANY telas ou mais da linha do evento têm as duas caixinhas da mesma cor (SAME_TEAM_CUT), e uma só diz
    outra coisa? O molde de um nome que não é nosso cai às vezes no cenário, e a cor dessa tela é a do fundo. SSG 10/7 Villa
    round 4, um deles matando outro deles em 4600,5: -0,06, 0, 0,05 e -0,02 em quatro telas e -0,45 na quinta, com o fundo laranja;
    SSG 9/30 Fortress round 1, idem em 3718,0: -0,02, -0,04 e -0,15 em três e 1,24 na tela em que o molde
    caiu no cenário; as duas contavam como kill do Kason. Sozinha ela não tira a kill: a cor de três telas também erra, e a rede
    tem de dizer que a linha é a da morte de um deles (``_foe_died``; nas kills certas das lives de treino, medidas em 29/12,
    0,8% das telas dão a mesma cor, no máximo 2 de 4 na mesma linha, e nas duas assim a rede dá o nome com 0,93 e 0,97; nas três
    linhas deles, com 0,46 a 0,63). O evento de duas linhas juntas do mesmo nome (``FeedEvent.count``) fica: a cor é a de uma delas, e
    a outra pode ser uma kill dele."""
    if fe.count != 1:
        return False
    sd = _event_sides(fe, index)
    same = sum(abs(x) < SAME_TEAM_CUT for x in sd)
    return same >= SAME_TEAM_MANY and len(sd) - same == 1


# (0.17.57) O fogo amigo que a rede vê e os moldes não (``_net_teamkill``), na linha física da kill em TK_TILES telas ou mais
TK_TILES = 3
TK_SURE = 0.80          # a tela que lê quem matou com isto e a vítima de fora com TK_OUT: é kill, e nada tira
TK_OUT = 0.90
TK_VICTIM = 0.45        # o nosso: a média das telas para outro dos nossos como vítima, com
TK_HALF = 0.50          # ... isto em 2 telas ou mais
TK_CLEAR = 0.70         # ... e isto numa delas
TK_BOTH = 1.05          # ... e uma tela da kill com quem matou e a vítima somando isto: a mesma linha tem os dois nomes
TK_RIVAL = 0.50         # o deles: a média do 2º nome dos nossos é pelo menos esta parte da média do que ganhou a kill
TK_TRACE = 0.10         # ... e pelo menos isto: a linha em que a rede não vê nada é mensagem (``_net_silent``)
TK_NEAR = 20            # ... e as telas leem bem nessa hora (``_reads_well``): das linhas mais perto em que a rede vê um nosso
TK_SEES = 0.30          # matando (isto ou mais),
TK_CLEAN = 0.75         # esta parte é lida com TK_SURE


def _net_index(feed: list[Line]) -> tuple[list[float], list[Line]]:
    """As linhas do feed que a rede leu (``Line.net_all``), por nascimento, para o ``_net_teamkill``."""
    seen = sorted((ln for ln in feed if getattr(ln, "net_all", None) is not None and ln.obs and ln.seen >= MIN_OBS),
                  key=lambda ln: (ln.birth, ln.tile))
    return [ln.birth for ln in seen], seen


def _reads_well(t: float, tiles, skip: set[int], seen: list[Line]) -> bool:
    """A rede lê bem os nomes nas telas ``tiles`` perto de ``t``? Com a imagem borrada, a nota de um nome nosso também se divide
    entre dois dos nossos, e isso não diz que o nick é de outro. Medido em 24/12 nas lives de treino: a parte das TK_NEAR
    linhas mais perto lida com certeza tem mediana de 0,85 a 0,95 em cada live. Com o recorte borrado de propósito
    (sigma 1,8 em 19 px de altura) ela cai para 0,2, e a regra tirava 7 kills de verdade de 236 em 2 lives. Com menos de
    metade das linhas não dá para saber."""
    size = len(NAMES)
    near = sorted((abs(ln.birth - t), top) for ln in seen if ln.tile in tiles and id(ln) not in skip
                  and (top := max(ln.net_all[:size])) >= TK_SEES)[:TK_NEAR]
    return 2 * len(near) >= TK_NEAR and sum(top >= TK_SURE for _, top in near) >= TK_CLEAN * len(near)


def _net_teamkill(fe: FeedEvent, inside: list[FeedEvent], index: tuple[list[float], list[Line]],
                  apart: tuple[list[float], list[Line]]) -> tuple[str | None, list[Line]] | None:
    """A kill ``fe`` é fogo amigo pela rede das telas que mostram a linha física dela (a mesma hora e as mesmas fileiras,
    ``_same_row``)? Devolve (a vítima nossa, as linhas que a leem), (None, []) se é o adversário matando o adversário, ou
    None se é kill. É para a linha em que a cor não decide (``_same_team``: não gravada nas leituras de antes da 0.17.30, ou a
    linha empurrada logo para a 2ª fileira). Só olha a linha com TK_TILES telas ou mais, sem nenhuma que leia a kill com
    certeza (TK_SURE e TK_OUT) nem que mostre as duas caixinhas de cores diferentes (SAME_TEAM_CUT):

    - fogo amigo nosso: as telas dão outro dos nossos como vítima (TK_VICTIM, TK_HALF e TK_CLEAR), e ele não morre em outra
      linha do round nem mata depois desta. Uma tela que deu a kill tem que ler os dois nomes na mesma linha (TK_BOTH: cada
      nota é a média dos quadros, e na linha da kill emendada com a da morte as duas somam até 1). Shopify 6/4 Fortress round
      10: "Kason.100T -> Hotancold.100T" em 6060,5, empurrada meio segundo depois pela morte do Kason. A rede via o Hotancold
      morrendo em 3 das 4 telas (0,56, 0,58 e 0,77), mas o rótulo da vítima não passava nas telas 1 e 2, e virava kill do
      Kason;
    - o deles: nenhuma tela lê um nosso como quem matou com TK_HALF, e a nota se divide entre dois dos nossos (TK_RIVAL e
      TK_TRACE), com as telas lendo bem as outras linhas (``_reads_well``): o nick não é de nenhum dos dois. SSG 8/30 Villa round 11: "Dream.SSG -> Gity.SSG" em 3366,0, lida "Kason"
      pelos moldes em 2 telas (0,61 e 0,71), com a rede dando de 0,20 a 0,29 para o Kason, até 0,34 para o Hotancold e até
      0,47 para o Atom.

    Nas 6799 kills de 69 lives de treino com a rede (24/12) só essas 2 saem, e nos recortes as duas são fogo amigo. Das kills
    de verdade sem nenhuma tela certa, a rede só chega perto nas do "Panbazou.100T", que jogava pela C9 com a nossa tag (a
    vítima lida Hotancold, com média de até 0,31; quem matou com o 2º nome em até 0,36 da nota do 1º), e nelas a cor também
    diz que é kill. Na kill trocada com uma morte nossa a média da vítima chega a 0,45, mas há sempre uma tela certa."""
    if fe.count != 1 or not fe.lines:
        return None
    w, size = NAMES.index(fe.who), len(NAMES)
    mine = [ln for ln in fe.lines if getattr(ln, "net_all", None) is not None and ln.obs and ln.seen >= MIN_OBS]

    def sure(ln: Line) -> bool:
        return ln.net_all[w] >= TK_SURE and 1 - sum(ln.net_all[size:2 * size]) >= TK_OUT

    if not mine or any(sure(ln) for ln in mine):
        return None
    if any(ln.tile != mine[0].tile and not _same_row(mine[0], ln) for ln in mine):
        return None         # (o grupo de GROUP_GAP_S pode juntar a linha do fogo amigo e uma kill dele logo depois)
    rows: dict[int, Line] = {}
    for ln in mine:
        if ln.tile not in rows or ln.seen > rows[ln.tile].seen:
            rows[ln.tile] = ln
    births, seen = index
    own = set(rows)
    for m in seen[bisect_left(births, fe.t - LINE_GAP_S):bisect_right(births, max(ln.birth for ln in mine) + LINE_GAP_S)]:
        if m.tile not in own and any(_same_row(rows[t], m) for t in own) and (
                m.tile not in rows or m.seen > rows[m.tile].seen):
            rows[m.tile] = m
    lines_ = list(rows.values())
    if len(lines_) < TK_TILES or any(sure(ln) or ln.seen > REBORN_LIFE for ln in lines_):
        return None
    if any(abs(x) >= SAME_TEAM_CUT for x in _event_sides(fe, apart)):
        return None
    mean = [sum(ln.net_all[i] for ln in lines_) / len(lines_) for i in range(2 * size)]
    v = max((i for i in range(size) if i != w), key=lambda i: mean[size + i])
    hit = [ln for ln in lines_ if ln.net_all[size + v] >= TK_HALF]
    if (mean[size + v] >= TK_VICTIM and len(hit) >= 2 and max(ln.net_all[size + v] for ln in hit) >= TK_CLEAR
            and any(rows[t].net_all[w] + rows[t].net_all[size + v] >= TK_BOTH for t in own)
            and not any(e.who == NAMES[v] and not e.order_only and not e.wiped_only
                        and (e.kind == "kill" and e.t > fe.t + LINE_GAP_S or e.kind == "morte" and not any(
                            ln is x or _same_row(ln, x) for ln in lines_ for x in e.lines)) for e in inside)):
        return NAMES[v], hit
    # (0.17.65) a tela que perdeu a linha da kill e a achou de novo (``_woven``) lê nela a vítima nossa com certeza: a linha é uma só e
    # tem um morto só. Aí nem a nota das outras telas precisa ser alta (TK_CLEAR), nem os dois nomes na tela da kill (TK_BOTH)
    again = [m for m in seen[bisect_left(births, fe.t):bisect_right(births, max(ln.birth for ln in lines_) + REBORN_WINDOW_S)]
             if m.net_all[size + v] >= TK_CLEAR and m.seen >= MIN_OBS and any(_woven(ln, m) for ln in lines_)]
    if (again and mean[size + v] >= TK_VICTIM and len(hit) >= 2
            and not any(e.who == NAMES[v] and not e.order_only and not e.wiped_only
                        and (e.kind == "kill" and e.t > fe.t + LINE_GAP_S or e.kind == "morte" and not all(
                            any(x is m for m in (*lines_, *again)) for x in e.lines)) for e in inside)):
        return NAMES[v], [*hit, *again]
    rival = max(mean[i] for i in range(size) if i != w)
    if (max(max(ln.net_all[:size]) for ln in lines_) < TK_HALF and rival >= max(TK_TRACE, TK_RIVAL * mean[w])
            and _reads_well(fe.t, rows, {id(ln) for ln in lines_}, seen)):
        return None, []
    return None


def _woven(a: Line, b: Line) -> bool:
    """(0.17.65) ``a`` e ``b`` são a mesma linha física de uma tela, com o rastreio pulando de uma para a outra: a ``b``, que nasceu
    depois, está numa fileira em que a ``a`` foi vista antes e depois, sem nenhum quadro com as duas. A linha do feed só sobe: quem está na
    mesma fileira antes e depois estava nela no meio."""
    if a.tile != b.tile or not a.birth < b.birth or {o.t for o in a.obs} & {o.t for o in b.obs}:
        return False
    return any(any(o.t < x.t and o.pos == x.pos for o in a.obs) and any(o.t > x.t and o.pos == x.pos for o in a.obs)
               for x in b.obs)


# a linha da kill tirada é a morte de um deles (``_foe_died``): a média da rede entre as telas num nome nosso, no máximo isto,
# como quem matou e como vítima (as notas de ``feeddeles.OURS``)
FOE_KILLER = 0.50
FOE_VICTIM = 0.35


def _foe_died(fe: FeedEvent, inside: list[FeedEvent], index: tuple[list[float], list[Line]], colored: bool) -> bool:
    """(0.17.63) A linha física da kill ``fe``, que não é nossa, é a de um adversário que morreu? Ela não tem morte nossa
    contada, TK_TILES telas ou mais a mostram e a rede delas (``index``, o ``_net_index`` do feed) não vê um dos nossos como
    vítima (FOE_VICTIM) nem como quem matou (FOE_KILLER). Com a cor dizendo que os dois são do mesmo time (``colored``), quem
    matou só é nosso com a rede certa disso (TK_SURE): o nick deles se parece com um dos nossos, e foi por isso que a kill
    entrou. Sem a cor, uma tela que leia um dos nossos matando com certeza (TK_SURE e TK_OUT) basta para não ser: a kill da
    leitura com os nicks aprendidos às vezes soma pedaços de duas kills nossas, e a média das duas não dá nenhum dos dois nomes.
    Na dúvida, não: a conta do round fica aberta, com o aviso de sempre."""
    births, seen = index
    size = len(NAMES)
    rows: dict[int, Line] = {}
    lo, hi = min(ln.birth for ln in fe.lines), max(ln.birth for ln in fe.lines)
    keys = {_line_key(ln) for ln in fe.lines}
    for m in seen[bisect_left(births, lo - LINE_GAP_S):bisect_right(births, hi + LINE_GAP_S)]:
        if (_line_key(m) in keys or any(_same_row(ln, m) for ln in fe.lines)) and (
                m.tile not in rows or m.seen > rows[m.tile].seen):
            rows[m.tile] = m
    if len(rows) < TK_TILES or any(e.kind == "morte" and _on_row(m, e) for m in rows.values() for e in inside):
        return False
    if not colored and any(max(m.net_all[:size]) >= TK_SURE and 1 - sum(m.net_all[size:]) >= TK_OUT for m in rows.values()):
        return False
    mean = [sum(m.net_all[i] for m in rows.values()) / len(rows) for i in range(2 * size)]
    return max(mean[size:]) < FOE_VICTIM and max(mean[:size]) < (TK_SURE if colored else FOE_KILLER)


def _on_row(ln: Line, e: FeedEvent) -> bool:
    """A linha ``ln`` é uma das do evento ``e``, ou a mesma linha física delas em outra tela (``_same_row``)?"""
    return any(_line_key(ln) == _line_key(x) or _same_row(ln, x) for x in e.lines)


def _kill_colored(lines_) -> bool:
    """A cor das linhas (de um evento) é a de kill nossa, os nossos à esquerda e eles à direita (a mediana de ``Line.side_apart`` de
    SIDE_CUT para cima: numa tela só ela erra até no fogo amigo), e nenhuma tela dá o contrário?"""
    sides = [ln.side_apart for ln in lines_ if ln.side_apart is not None and ln.seen >= MIN_OBS]
    return bool(sides) and float(np.median(sides)) >= SIDE_CUT and min(sides) > -SIDE_CUT


def _own_rows(fe: FeedEvent, rk: RoundKills) -> FeedEvent | None:
    """(0.17.63) A kill da leitura com os nicks aprendidos sem as linhas que já são a morte de um dos nossos no round
    (``_on_row``): a linha do feed tem uma vítima só, e a da nossa morte não prova kill nenhuma. None se não sobra linha.

    SSG 10/7 Villa round 1: a kill do Atom de 3960,5 somava duas telas de "[um deles] -> Atom.100T", a morte dele, e duas de
    um deles matando outro deles, meio segundo depois. SSG 10/7 Kafe round 2: a do GMZ de 8014,0 era uma tela de um deles
    matando outro deles e outra de "[um deles] -> Atom.100T".

    A "morte" com a cor de kill nossa (``_kill_colored``) não prova nada: é a própria kill, com o nick de quem morreu parecido com o
    de um dos nossos, que algumas telas leem como a morte dele. E a linha que já é de uma kill contada não é a da morte, que só entrou
    na mesma hora noutras telas: sem ela, a mesma kill mudava de hora e contava outra vez."""
    deaths = [e for e in rk.events if e.kind == "morte" and e.lines and not _kill_colored(e.lines)]
    ours = {_line_key(x) for e in rk.events if e.kind == "kill" for x in e.lines}
    kept = [ln for ln in fe.lines if _line_key(ln) in ours or not any(_on_row(ln, e) for e in deaths)]
    if len(kept) == len(fe.lines):
        return fe
    if not kept:
        return None
    order: dict[int, tuple[float, int]] = {}
    for ln in kept:
        key = (ln.birth, -ln.obs[0].pos if ln.obs else 0)
        order[ln.tile] = min(order.get(ln.tile, key), key)
    most = max(sum(ln.tile == tile for ln in kept) for tile in order)       # (as kills juntas: o que ainda cabe numa tela)
    return replace(fe, t=min(ln.birth for ln in kept), count=min(fe.count, most), tiles=len(order), order=order,
                   lines=tuple(kept))


def _of_teamkill(fe: FeedEvent, friendly: list[FeedEvent], feed: list[Line]) -> bool:
    """A kill ``fe``, que outra regra poria no round, é a linha de um fogo amigo já visto nele (``friendly``)? É, com qualquer
    nome, se é a mesma linha física, e com o nome de quem atirou até REBORN_S depois: a linha achada de novo. Menos a linha
    nova: a que nasce na fileira de baixo junto com a da mesma fileira de FILL_NEAR outras telas é outra kill dele."""
    keys = {_line_key(ln) for e in friendly for ln in e.lines}
    if any(_line_key(x) in keys or any(_same_row(ln, x) for e in friendly for ln in e.lines) for x in fe.lines):
        return True
    if not any(e.who == fe.who and -LINE_GAP_S <= fe.t - e.t <= REBORN_S for e in friendly):
        return False
    return not any(x.obs and x.obs[0].pos == 0 and FILL_NEAR <= len({
        m.tile for m in feed if m.tile != x.tile and m.seen >= FILL_SEEN and m.obs and m.obs[0].pos == 0
        and abs(m.birth - x.birth) <= LINE_GAP_S}) for x in fe.lines)


# a troca de nome pela leitura com os nicks aprendidos (``_rename``)
RENAME_GAP_S = 1.0      # o evento da leitura rotulada e o de sempre: mesmo tipo, a até isto
RENAME_MIN = 0.70       # nota do nome novo no papel (quem matou na kill, a vítima na morte), nas linhas rotuladas
RENAME_MARGIN = 0.08    # e a folga dele sobre o nome de antes, nas mesmas linhas


def _role_score(lines, who: str, kind: str) -> float:
    """A melhor (entre as linhas) mediana da nota de ``who`` no papel do evento (quem matou na kill, a vítima na morte)
    na leitura das linhas rotuladas (``Line.alt``), com 3 casas."""
    i = NAMES.index(who)
    k = 2 if kind == "kill" else 0
    best = 0.0
    for ln in lines:
        if ln.alt:
            best = max(best, float(np.median([o.names[i][k] for o in ln.alt])))
    return round(best, 3)


def _rename(rk: RoundKills, cands: list) -> bool:
    """Troca o nome do evento que a leitura com os nicks aprendidos (``feedalt.rename_events``: (evento, telas com o
    nick aprendido de quem o evento dá, todos os eventos do round nela)) dá com outro nome na mesma hora (o mesmo tipo,
    a até ``RENAME_GAP_S``, um evento só no round, sem o nome novo já contado ali). Só quando:

    - a leitura rotulada não tem também o nome de antes nessa hora (são 2 eventos, não um nome trocado);
    - em nenhuma tela do evento a linha rotulada é outra linha (nascida noutra hora): podem ser 2 kills juntas (no SSG
      5/4 Fortress round 12, da prova cega, o Spiritz em 6375,0 e o Kason em 6375,5 na mesma tela);
    - a morte tem o nick aprendido em pelo menos uma tela (a kill já vem assim de ``rename_events``);
    - nas linhas rotuladas, o nome novo tem ``RENAME_MIN`` ou mais no papel e ``RENAME_MARGIN`` sobre o de antes;
    - quem matou estava vivo (``_alive_at``), e a vítima nova ainda não morreu no round.

    É o nick com outra tag (maio: Kason.SSG, Hotancold.M80) lido como outro dos nossos pela leitura de sempre. Medido
    nas lives conferidas (20/12): treino Kills +2 nos 10 conjuntos e na icones_parte_1, nenhuma pior. Devolve se trocou
    algum."""
    changed = False
    for fe, nlearn, every in cands:
        same = [e for e in rk.events if e.kind == fe.kind and abs(e.t - fe.t) <= RENAME_GAP_S and not e.late]
        if len(same) != 1 or same[0].who == fe.who:
            continue
        if any(e.kind == fe.kind and e.who == fe.who and abs(e.t - fe.t) <= EXTRA_GAP_S for e in rk.events):
            continue
        e = same[0]
        if fe.kind == "morte" and nlearn < 1:
            continue
        if any(k == e.kind and w == e.who and abs(t - fe.t) <= RENAME_GAP_S for k, w, t in every):
            continue
        mine = {(x.tile, round(x.birth, 2)) for x in e.lines}
        tiles = {x.tile for x in e.lines}
        if any(x.tile in tiles and (x.tile, round(x.birth, 2)) not in mine for x in fe.lines):
            continue
        new, old = _role_score(fe.lines, fe.who, fe.kind), _role_score(fe.lines, e.who, fe.kind)
        if new < RENAME_MIN or new - old < RENAME_MARGIN:
            continue
        if fe.kind == "kill" and not _alive_at(rk, fe.who, e.t):
            continue
        if fe.kind == "morte" and fe.who in rk.died:
            continue
        if e.kind == "kill":
            rk.kills[e.who] = rk.kills.get(e.who, 0) - e.count
            if rk.kills[e.who] <= 0:
                del rk.kills[e.who]
            rk.kills[fe.who] = rk.kills.get(fe.who, 0) + e.count
        else:
            if not any(x is not e and x.kind == "morte" and x.who == e.who for x in rk.events):
                rk.died.discard(e.who)
            rk.died.add(fe.who)
        rk.events[rk.events.index(e)] = replace(e, who=fe.who)
        changed = True
    return changed


def _alive_at(rk: RoundKills, who: str, t: float) -> bool:
    """``who`` não tem morte contada no round antes de ``t`` (com a folga ULTIMA_DEAD_S)."""
    return not any(e.kind == "morte" and e.who == who and e.t < t - ULTIMA_DEAD_S for e in rk.events)


# (0.17.53) A 2ª kill de uma linha que durou mais que uma vida (``CROP_OBS_AGAIN``), lida pela rede na segunda metade
# (``feedalt.joined_reading``). Quem matou com JOIN_SURE numa tela e JOIN_VOTE em JOIN_TILES telas (a segunda metade de
# outra linha longa, ou uma linha solta de outra tela nascida a até JOIN_NEAR_S), sem outra kill contada dele a até
# JOIN_GAP_S (a tela atrasa até LAG_MAX_S, e a hora é estimada). Nas 2 lives de treino com esses recortes (C9 29/5 e
# 5F 2/8, 72 rounds conferidos no olho): das 31 linhas longas com nome nosso, a regra conta 2 kills, as 2 de verdade que
# faltavam (Fortress round 8, a do Atom que entrou no lugar da morte do Kason; Chalet round 5, duas kills seguidas do GMZ
# em 5 telas), e nenhuma falsa.
JOIN_SURE, JOIN_VOTE, JOIN_TILES = 0.70, 0.45, 2
JOIN_OTHER = 0.30             # um nome nosso como vítima na segunda metade com isto ou mais: não é kill nossa
JOIN_NEAR_S, JOIN_GAP_S = 1.0, 4.5
JOIN_LIFE, JOIN_STEP_S = 11, 0.5     # a linha fica 11 quadros no feed, um a cada meio segundo
# A tela que travou mostra a mesma linha nas duas metades. Com a vítima igual a isto ou mais, é a mesma; mas com o fundo
# mexendo 2 de cada 3 linhas ficam abaixo (mediana 0,87 a 0,89, e vítimas diferentes já deram 0,895). Por isso, com o
# mesmo jogador matando nas duas metades, a linha tem de ter durado as duas vidas inteiras
JOIN_SAME = 0.93
JOIN_TWICE = 2 * JOIN_LIFE - 1


def _unteach(lines) -> None:
    """(0.17.65) As linhas do lance que só as regras novas acham não ajudam a descobrir os nicks dos adversários
    (``nomegrade.Event.teaches``): o lance recebe o nome no fim, e os nomes do vídeo são os mesmos de antes."""
    for ln in lines:
        ln.unteaching = True


def _over_death(fe: FeedEvent, rk: RoundKills) -> bool:
    """(0.17.65) TRADE_TILES telas ou mais mostram juntas a linha da kill ``fe`` e a da morte de quem matou, a da kill em cima
    (``_above``)? Então ele matou antes de morrer. As duas entram no mesmo instante, e a hora da morte, a da tela mais adiantada, sai às
    vezes antes da hora da kill. Na 1ª live em que apareceu, "[Kason] -> [um deles]" em cima de "[outro deles] -> [Kason]" em 4 telas, com
    a kill lida só pela rede: ela não contava, e o round ganho por eliminação saía com 4 kills."""
    return any(len({ln.tile for ln in fe.lines for o in e.lines if (_above(ln, o) or 0) > 0}) >= TRADE_TILES
               for e in rk.events if e.kind == "morte" and e.who == fe.who)


def _joined_halves(lines_: list[Line], joined: dict, messages: set[int],
                   presence: list | None = None, dead: bool = False) -> list[tuple]:
    """[(hora em que a 2ª linha nasceu, a linha longa, quem matou, nota)] das segundas metades que a rede lê como kill de
    um dos nossos; com ``dead``, quem morreu, das que ela lê como morte de um dos nossos (0.17.63: ``_joined_deaths``). A hora
    é a do sumiço da linha menos uma vida dela, mais os quadros perdidos no meio. A linha de três vidas fica de fora: o
    recorte é da 2ª, e a hora sairia a da 3ª.

    A morte do mesmo jogador nas duas metades é a mesma linha, parada na tela (ninguém morre duas vezes no round).

    A linha que ainda estava no ar quando a tela dela saiu da grade (``presence``) não mostrou a vida inteira da 2ª: a hora
    sai cedo demais, até 5 s, e a da saída vai junto. Na grade que volta a mesma linha nasce de novo, e longe da hora
    estimada ela contaria outra vez."""
    out, n = [], len(NAMES)
    for i, second, first, same, lost in joined.get("lista", ()):
        if i in messages or not 0 <= i < len(lines_):
            continue
        ln = lines_[i]
        mine, other, before = (second[n:], second[:n], first[n:]) if dead else (second[:n], second[n:], first[:n])
        k = max(range(n), key=lambda j: mine[j])
        if not JOIN_LIFE < ln.seen <= JOIN_LIFE + CROP_OBS_AGAIN[0] or mine[k] < JOIN_VOTE or max(other) >= JOIN_OTHER:
            continue
        if same >= JOIN_SAME or (before[k] >= JOIN_OTHER if dead else before[k] >= JOIN_VOTE and ln.seen < JOIN_TWICE):
            continue
        last = _last_seen(ln)
        gone = [b for tile, _, b in presence or () if int(tile) == ln.tile and last - 0.01 <= b < last + lost + JOIN_STEP_S - 0.01]
        out.append((ln.birth + (ln.seen - JOIN_LIFE) * JOIN_STEP_S + lost, ln, NAMES[k], mine[k], *gone))
    return sorted(out, key=lambda h: h[0])


def _joined_deaths(halves: list[tuple], inside: list[FeedEvent], won: bool, feed: list[Line]) -> list[FeedEvent]:
    """(0.17.63) As mortes nossas que entraram no feed no quadro em que a linha de antes sumia, na mesma fileira: no rastreio as
    duas são uma linha só, com o nome da primeira, e a segunda metade (``_joined_halves``) mostra quem morreu. DZ ACAD 9/8
    Villa round 11: "[um deles] -> Kason.100T" no lugar de "[outro deles] -> GMZ.100T" nas 5 telas (a rede com 0,96 a 0,98), e o Kason
    saía vivo do round.

    Vale com JOIN_SURE numa tela e JOIN_VOTE em JOIN_TILES telas (as linhas longas delas), para quem não tem outra morte lida
    entre os eventos do round (``inside``) nem mata depois dela numa linha que os moldes também leram (a que só a rede leu
    não é dele: ele estava morto), e sem matar o time inteiro num round ganho. Nunca é o primeiro duelo (``FeedEvent.filled``).

    A hora é estimada (``FeedEvent.spliced``), menos com a mesma linha solta noutra tela: nascida na fileira de baixo a até JOIN_GAP_S,
    com o nome dele pela rede em SOLO_NET. Aí a hora é a dela (Tryout 5/5 Fortress round 10: a do GMZ nasce sozinha na tela 3 em
    6134,5, e a metade, cortada pelo fim do round nas outras, daria 6132,5).

    Nas lives de treino (29/12), das 48 mortes assim em 2 telas ou mais, 43 já contavam, 2 são a mesma linha parada, 2 contavam só
    pela conta do round e ganham a hora (M80 12/10 Villa round 5 e M80 10/25 Bank round 10), e uma é a que faltava."""
    out: list[FeedEvent] = []
    real = [e for e in inside if not (e.order_only or e.wiped_only or e.reborn)]
    died = {e.who for e in real if e.kind == "morte"}
    while halves:
        t, _, who = halves[0][:3]
        group = [h for h in halves if h[2] == who and h[0] - t <= JOIN_NEAR_S + JOIN_STEP_S]
        halves = [h for h in halves if not any(h is g for g in group)]
        t = sorted(h[0] for h in group)[len(group) // 2]
        tiles = {h[1].tile for h in group}
        if who in died or len(tiles) < JOIN_TILES or max(h[3] for h in group) < JOIN_SURE:
            continue
        if won and len(died) >= len(NAMES) - 1:
            continue
        if any(e.kind == "kill" and e.who == who and e.t > t + ULTIMA_DEAD_S
               and not (e.lines and all(getattr(x, "net_only", False) for x in e.lines)) for e in real):
            continue
        v = len(NAMES) + NAMES.index(who)
        alone = min((ln for ln in feed if ln.tile not in tiles and ln.obs and ln.obs[0].pos == 0 and ln.seen > MIN_OBS
                     and abs(ln.birth - t) <= JOIN_GAP_S and (getattr(ln, "net_all", None) or (0,) * (v + 1))[v] >= SOLO_NET),
                    key=lambda ln: (ln.birth, ln.tile), default=None)
        if alone is not None:
            out.append(FeedEvent(alone.birth, "morte", who, 1, len(tiles) + 1, {}, filled=True, lines=(alone,)))
        else:
            out.append(FeedEvent(t, "morte", who, 1, len(tiles), {}, filled=True, spliced=tuple(h[1] for h in group)))
        died.add(who)
    return out


def _joined_kills(rk: RoundKills, halves: list[tuple], feed: list[Line], opener: FeedEvent | None = None,
                  friendly: list[FeedEvent] | tuple = ()) -> bool:
    """Conta as kills das segundas metades (``_joined_halves``) do round: ver JOIN_SURE. É a última regra do round: a hora é
    estimada, e só assim as travas veem a mesma kill contada por qualquer outra regra (a linha solta da CONTA-F, a última do
    banner, a cópia que renasceu, a dos nicks aprendidos e ``opener``, a linha fraca que virou o primeiro duelo). Não conta:

    - a linha longa que já é uma kill contada do mesmo jogador e não durou as duas vidas inteiras (JOIN_TWICE): é ela
      mesma, travada na tela, seja qual for a nota da rede na primeira metade;
    - com outra kill dele a até JOIN_GAP_S (na linha cortada pela tela que saiu da grade, de qualquer hora em que a 2ª pode ter
      nascido), achada de novo depois do banner a até REBORN_S (``late``, ``solo``, ``last``) ou tirada como fogo amigo pela
      cor (``friendly``);
    - com a kill de outro dos nossos a até JOIN_NEAR_S sem nenhuma tela em comum: é a mesma linha, lida com outro nome;
    - de quem já morreu, também na linha fraca que abriu o round (``opener``).

    A linha solta que confirma foi vista MIN_OBS vezes, não é de nenhum evento e não tem vítima nossa (JOIN_OTHER).
    Nunca é o primeiro duelo (``FeedEvent.spliced``) e nunca passa das 5 do round."""
    put, n = False, len(NAMES)
    opening = [opener] if opener is not None else []
    used = {_line_key(ln) for e in rk.events for ln in e.lines or ()}
    kills = [e for e in (*rk.events, *opening) if e.kind == "kill"]
    own = {(e.who, _line_key(ln)) for e in kills for ln in e.lines or ()}
    halves = [h for h in halves if h[1].seen >= JOIN_TWICE or (h[2], _line_key(h[1])) not in own]
    loose = [(ln, ln.net_all) for ln in feed if getattr(ln, "net_all", None) is not None and ln.seen >= MIN_OBS
             and _line_key(ln) not in used and max(ln.net_all[n:]) < JOIN_OTHER]
    while halves:
        t, _, who = halves[0][:3]
        group = [h for h in halves if h[2] == who and h[0] - t <= JOIN_NEAR_S + JOIN_STEP_S]
        halves = [h for h in halves if not any(h is g for g in group)]
        t = sorted(h[0] for h in group)[len(group) // 2]
        until = max([t, *(b for h in group for b in h[4:])])      # (a linha cortada: até quando a 2ª pode ter nascido)
        w = NAMES.index(who)
        tiles = {h[1].tile for h in group} | {
            ln.tile for ln, p in loose if abs(ln.birth - t) <= JOIN_NEAR_S and p[w] >= JOIN_VOTE}
        if max(h[3] for h in group) < JOIN_SURE or len(tiles) < JOIN_TILES:
            continue
        if any(t - JOIN_GAP_S <= e.t <= until + JOIN_GAP_S or (e.late or e.solo or e.last) and 0 <= e.t - t <= REBORN_S
               for e in (*kills, *friendly) if e.who == who):
            continue
        if any(e.who != who and t - JOIN_NEAR_S <= e.t <= until + JOIN_NEAR_S and (e.lines or e.spliced)
               and tiles.isdisjoint(ln.tile for ln in e.lines or e.spliced) for e in kills):
            continue
        if sum(rk.kills.values()) >= ROUND_KILLS or not _alive_at(rk, who, t) or any(
                e.kind == "morte" and e.who == who and e.t < t - ULTIMA_DEAD_S for e in opening):
            continue
        new = FeedEvent(t, "kill", who, 1, len(tiles), {}, filled=True, spliced=tuple(h[1] for h in group))
        rk.events.append(new)
        kills.append(new)
        rk.kills[who] = rk.kills.get(who, 0) + 1
        put = True
    return put


def _pushed_halves(lines_: list[Line], joined: dict, messages: set[int]) -> list[tuple]:
    """(0.17.63) [(hora em que a 2ª linha nasceu, a linha longa, quem matou)] das linhas longas que são duas kills seguidas do mesmo
    jogador, com a prova da própria tela: a 2ª entrou na fileira de baixo, o rastreio da 1ª seguiu com ela, e a 1ª foi achada de
    novo em cima (fileira 1 ou mais) na mesma hora, até o fim da vida dela (FEED_LIFE_S). A rede dá o nome dele, com JOIN_SURE, nas
    duas metades, nenhum nosso como vítima (JOIN_OTHER), e o nick do morto muda de uma para a outra (JOIN_SAME). Com isso não
    precisa durar as duas vidas inteiras (JOIN_TWICE): a tela travada mostra a mesma linha, sem nenhuma em cima."""
    out, n = [], len(NAMES)
    for i, second, first, same, lost in joined.get("lista", ()):
        if i in messages or not 0 <= i < len(lines_):
            continue
        ln = lines_[i]
        k = max(range(n), key=lambda j: second[j])
        if (not JOIN_LIFE < ln.seen <= JOIN_LIFE + CROP_OBS_AGAIN[0] or min(first[k], second[k]) < JOIN_SURE
                or max(*first[n:], *second[n:]) >= JOIN_OTHER or same >= JOIN_SAME):
            continue
        t = ln.birth + (ln.seen - JOIN_LIFE) * JOIN_STEP_S + lost
        if any(o.tile == ln.tile and o is not ln and o.obs and o.obs[0].pos >= 1 and abs(o.birth - t) <= LINE_GAP_S
               and _last_seen(o) <= ln.birth + FEED_LIFE_S + JOIN_STEP_S for o in lines_):
            out.append((t, ln, NAMES[k]))
    return sorted(out, key=lambda h: h[0])


def _pushed_kills(rk: RoundKills, halves: list[tuple], opener: FeedEvent | None = None,
                  friendly: list[FeedEvent] | tuple = ()) -> bool:
    """(0.17.63) Conta a 2ª kill das linhas longas com a prova da tela (``_pushed_halves``), em JOIN_TILES telas ou mais: a 1ª é a
    kill contada dessas linhas, e a trava de outra kill dele por perto (JOIN_GAP_S, ``_joined_kills``) não vale contra ela, só
    contra qualquer outra. As demais travas são as de ``_joined_kills``: a kill de outro dos nossos na mesma hora sem tela em
    comum, o fogo amigo, quem já morreu e as 5 do round. A morte de um dos nossos nessa hora, lida só em telas que não têm a
    linha longa, também a derruba: a 2ª linha pode ser ela, o fogo amigo dele com a vítima apagada (JOIN_OTHER). Nunca é o
    primeiro duelo (``FeedEvent.spliced``).

    M80 9/6 Chalet round 6: duas kills do Hotancold, em 4713,0 e em 4717,0, uma trilha só de 19 quadros em 4 telas; Weibo
    Clubhouse round 8: as duas últimas do Hotancold, 9717,0 e 9721,5, nas 5. Nas 35 leituras de treino com a segunda metade há 16
    rounds com essa prova em 2 telas ou mais, e nos 16 o jogador tem as duas kills."""
    put = False
    while halves:
        t, _, who = halves[0]
        group = [h for h in halves if h[2] == who and h[0] - t <= JOIN_NEAR_S]
        halves = [h for h in halves if not any(h is g for g in group)]
        lns = [h[1] for h in group]
        t, tiles, keys = sorted(h[0] for h in group)[len(group) // 2], {ln.tile for ln in lns}, {_line_key(ln) for ln in lns}
        kills = [e for e in (*rk.events, *((opener,) if opener is not None else ())) if e.kind == "kill"]
        deaths = [e for e in (*rk.events, *((opener,) if opener is not None else ())) if e.kind == "morte"]
        lo, hi = min(ln.birth for ln in lns), t + REBORN_S
        his = [e for e in kills if e.who == who and lo - GROUP_GAP_S <= e.t <= hi]
        if len(tiles) < JOIN_TILES or sum(e.count for e in his) != 1 or not any(_line_key(ln) in keys for ln in his[0].lines):
            continue
        if any(e.who == who and lo - JOIN_GAP_S <= e.t <= hi for e in friendly) or any(
                (e.kind == "morte" or e.who != who) and abs(e.t - t) <= JOIN_NEAR_S and (e.lines or e.spliced)
                and tiles.isdisjoint(ln.tile for ln in e.lines or e.spliced) for e in (*kills, *deaths)):
            continue
        if sum(rk.kills.values()) >= ROUND_KILLS or any(e.who == who and e.t < t - ULTIMA_DEAD_S for e in deaths):
            continue
        rk.events.append(FeedEvent(t, "kill", who, 1, len(tiles), {}, filled=True, spliced=tuple(lns)))
        rk.kills[who] = rk.kills.get(who, 0) + 1
        put = True
    return put


def _fresh_kills(rk: RoundKills, fresh: list[FeedEvent]) -> int:
    """R4: põe no round as kills de ``_fresh_late_events`` (como ``FeedEvent.late``), com as guardas do LATE (sem o
    mesmo rótulo nos REBORN_S antes) e quem matou vivo antes dela, sem passar de ``ROUND_KILLS``. Quantas pôs."""
    added = 0
    for fe in sorted(fresh, key=lambda e: e.t):
        if sum(rk.kills.values()) + fe.count > ROUND_KILLS:
            continue
        if any(e.kind == fe.kind and e.who == fe.who and (0 <= fe.t - e.t <= REBORN_S or e.solo and 0 <= e.t - fe.t <= REBORN_S)
               for e in rk.events):
            continue
        if not _alive_at(rk, fe.who, fe.t):
            continue
        rk.events.append(replace(fe, late=True))
        rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
        added += 1
    return added


# (0.17.48) ``_net_solo``: a linha que só uma tela leu vale com a rede (``Line.net_all``) certa do nome no papel dele
# (SOLO_NET) e de que o outro papel é do adversário (SOLO_OTHER), vista de SOLO_SEEN a REBORN_LIFE vezes (nem um
# relâmpago nem uma tela parada)
SOLO_NET = 0.85
SOLO_OTHER = 0.75
SOLO_SEEN = 4
SOLO_WATCH_S = 240.0          # a tela que olha o feed: linhas inteiras (SOLO_WATCH_SEEN vezes) dela a até isso (um round:
#                               antes da 1ª kill dele o feed está vazio)
SOLO_WATCH_SEEN = 9
SOLO_WATCH_LINES = 3
SOLO_NEAR_S = 1.0             # a mesma linha nasce nas outras telas a até isso
SOLO_SILENT = 3               # com tantas telas olhando o feed e nenhuma linha nova em nenhuma: é o cenário


def _unseen(ln: Line, feed: list[Line], spans: dict[int, list[tuple[float, float]]] | None = None) -> bool:
    """A linha que só a tela dela mostra, com SOLO_SILENT ou mais outras telas olhando o feed e sem nenhuma linha nova
    perto em nenhuma delas: a kill aparece no feed de todos, então é o cenário lido como nome (Packer 5/19 Lair round
    2: uma luminária do teto, "GMZ" 0,87 nos moldes e na rede). A tela com uma linha emendada na hora (vista mais que
    uma vida, CROP_OBS_AGAIN) não é muda: a kill pode estar dentro dela (CAG 11/4 Villa round 2).

    (0.17.60) ``spans``: os trechos de cada tela (``_tile_spans``). A que não estava na grade na hora (uma tela em foco enche a
    janela, ``layout.FOCUS_W``) não olhava nada."""
    watch: dict[int, int] = {}
    for m in feed:
        if m.tile == ln.tile:
            continue
        if m.seen >= SOLO_SEEN and abs(m.birth - ln.birth) <= SOLO_NEAR_S:
            return False
        if m.seen >= SOLO_WATCH_SEEN and abs(m.birth - ln.birth) <= SOLO_WATCH_S:
            watch[m.tile] = watch.get(m.tile, 0) + 1
    long_ = {m.tile for m in feed if m.seen > REBORN_LIFE and m.birth < ln.birth <= m.birth + m.seen / FPS}
    long_ |= {t for t in watch if spans and t in spans
              and not any(a <= ln.birth and b >= ln.birth + SOLO_NEAR_S for a, b in spans[t])}
    return sum(n >= SOLO_WATCH_LINES and t not in long_ for t, n in watch.items()) >= SOLO_SILENT


def _friendly(ln: Line, who: str, rk: RoundKills, near: list[Line], owners: dict[int, str]) -> bool:
    """Outra tela lê, na mesma linha, a vítima que esta não leu: um dos nossos que ainda não tinha morrido. É fogo amigo,
    não kill de ``who`` (SSG 5/20 Fortress round 9, "Atom.100T -> Hotancold.M80": a tela 6 lê os dois nomes, a 7 só o
    Atom). A vítima que já morreu no round é a linha de cima lida junto (SECRET 5/28 round 1, tela 14: o Spiritz)."""
    for m in near:
        if not m.obs or m.obs[0].pos != ln.obs[0].pos:
            continue
        victim, killer = label(m, owners.get(m.tile))[:2]
        if killer == who and victim is not None and victim != who and not any(
                e.kind == "morte" and e.who == victim and e.t < ln.birth for e in rk.events):
            return True
    return False


def _older_kill(m: Line, ln: Line, who: str, rk: RoundKills) -> bool:
    """A linha ``m`` ("``who`` matou" em outra tela, na hora em que esta lê a morte dele) é a de uma kill de ``who`` já
    contada até uma vida antes (AGAINST_LIFE_S), ainda no feed: é linha dessa kill, ou a tela dela não mostra outra dessa
    kill viva na hora (as duas juntas seriam outra kill). SSG 5/21 Kafe rounds 1 e 5: "Gilty.SSG -> Atom.100T" e
    "Rival.SSG -> Atom.100T" 1,5 e 3 s depois de "Atom.100T -> Raid.SSG", que as outras telas ainda mostram."""
    return any(e.kind == "kill" and e.who == who and LINE_GAP_S < ln.birth - e.t <= AGAINST_LIFE_S
               and (any(x is m for x in e.lines)
                    or not any(x.tile == m.tile and _last_seen(x) >= m.birth for x in e.lines)) for e in rk.events)


def _first_piece(ln: Line, tile_lines: list[Line]) -> Line:
    """(0.17.49) A linha que o rastreio perdeu e achou de novo no quadro seguinte, na mesma fileira da mesma tela, é uma só:
    ela nasceu quando o primeiro pedaço nasceu. As duas juntas não passam da vida de uma linha (REBORN_LIFE), e nenhuma
    linha nova entrou embaixo nessa hora (ela empurraria a velha para cima, e a de baixo é que estaria na fileira). SSG
    5/21 Kafe round 10, tela 9: "Dream.SSG -> Kason.100T" entra com o banner (9758,0), some atrás do aviso e volta em
    9760,0, quando a rede a lê com 0,90. Devolve o primeiro pedaço, ou a própria ``ln``."""
    if not ln.obs:
        return ln
    for m in tile_lines:
        if (m is not ln and m.obs and m.seen == len(m.obs) and m.birth < ln.birth
                and 0 < ln.birth - _last_seen(m) <= 1 / FPS + 0.01 and m.obs[-1].pos == ln.obs[0].pos
                and m.seen + ln.seen <= REBORN_LIFE
                and not any(o is not ln and o.obs and o.obs[0].pos < ln.obs[0].pos
                            and abs(o.birth - ln.birth) <= DOUBLE_GAP_S for o in tile_lines)):
            return m
    return ln


def _floating(m: Line, ln: Line, feed: list[Line]) -> bool:
    """(0.17.65) A linha ``m`` não é do feed: ela nasce em cima da fileira em que ``ln`` nasceu em outra tela, e a tela dela não mostra
    nenhuma linha nas fileiras de baixo em nenhum quadro seu. A linha nova entra embaixo e empurra as outras: sem nada embaixo, o que o
    detector pegou é o cenário (ou um texto da imagem). Numa tela em que nenhum nome é lido, um pedaço assim, a "morte do Atom" para a
    rede, tirava a última kill do Atom do round."""
    if not m.obs or not ln.obs or m.obs[0].pos <= ln.obs[0].pos:
        return False
    row = {o.t: o.pos for o in m.obs}
    return not any(x is not m and x.tile == m.tile and any(o.t in row and o.pos < row[o.t] for o in x.obs) for x in feed)


def _outlived(ln: Line, e: FeedEvent) -> bool:
    """(0.17.49) A trilha ``ln`` mostra duas linhas do feed, a dela e a da kill ``e`` do mesmo jogador, contada em outras
    telas: ela durou mais que a vida de uma linha (REBORN_LIFE quadros, mesmo tapada em parte deles) e acaba junto
    (PUSHED_S) com uma linha inteira de ``e`` (ANOTHER_LIFE), nascida depois dela na fileira de baixo, onde entra a linha
    nova. SSG 5/21 Kafe round 3: "Kason.100T -> Gity.SSG" e, 2,5 s depois, "Kason.100T -> fhited.SSG"; a tela 7 seguiu
    as duas numa trilha só, de 8100,0 a 8107,0, e a 2ª vai de 8102,5 a 8107,5 na tela 5."""
    end = _last_seen(ln)
    return (end - ln.birth) * FPS >= REBORN_LIFE and any(
        m.tile != ln.tile and m.obs and m.obs[0].pos == 0 and ANOTHER_LIFE <= m.seen <= REBORN_LIFE
        and m.birth - ln.birth > GROUP_GAP_S and abs(_last_seen(m) - end) <= PUSHED_S for m in e.lines)


# (0.17.65) a trilha que passou da linha de uma kill nossa para a da seguinte (``_swapped_halves``): a rede em cada foto, a da linha que
# subiu, e até quando ela sobe
SWAP_NET = 0.90
SWAP_ABOVE = 0.95
SWAP_S = 2.0


def _solo_lines(feed: list[Line], owners: dict[int, str]) -> list[tuple[Line, str, str, Line]]:
    """As linhas da grade que podem valer sozinhas (``_net_solo``): (linha, "kill" ou "morte", nome, o primeiro pedaço dela,
    ``_first_piece``), por nascimento."""
    out = []
    by_tile: dict[int, list[Line]] = {}
    for ln in feed:
        by_tile.setdefault(ln.tile, []).append(ln)
    for ln in feed:
        p = getattr(ln, "net_all", None)
        if p is None or not ln.obs or not SOLO_SEEN <= ln.seen <= REBORN_LIFE:
            continue
        k, v = p[:len(NAMES)], p[len(NAMES):2 * len(NAMES)]
        kind, mine, other = ("kill", k, v) if max(k) >= max(v) else ("morte", v, k)
        at = max(range(len(NAMES)), key=lambda i: mine[i])
        # (o mesmo nome no outro papel é a sombra dele, não outro dos nossos: ninguém mata a si mesmo com duas caixinhas)
        if mine[at] < SOLO_NET or 1 - sum(other) + other[at] < SOLO_OTHER:
            continue
        who = NAMES[at]
        if _key_of(*label(ln, owners.get(ln.tile))[:2]) == (kind, who):
            out.append((ln, kind, who, _first_piece(ln, by_tile[ln.tile])))
    return sorted(out, key=lambda x: (x[0].birth, x[0].tile))


def _swapped_halves(feed: list[Line]) -> list[tuple[Line, str, str, Line]]:
    """(0.17.65) A kill que entrou no lugar de outra com o rastreio parado na fileira: a trilha começa na linha de uma kill nossa ("A
    -> X"), a linha sobe, e a trilha fica embaixo, agora na linha nova ("B -> Y"). A média da rede da trilha se divide entre os dois nomes
    (0,49 e 0,49) e nenhum valia. É assim quando a mesma tela mostra logo em cima, a partir de um quadro, a linha do A que subiu
    (SWAP_ABOVE), e nas fotos da trilha a rede lê o A em todas as de antes desse quadro e o B, outro dos nossos, em todas as de depois
    (SWAP_NET), sem um nosso como vítima. Devolve a segunda metade, no formato de ``_solo_lines``: ela passa pelas regras da linha de
    uma tela só (``_net_solo``)."""
    size, out = len(NAMES), []
    by_tile: dict[int, list[Line]] = {}
    for ln in feed:
        if getattr(ln, "net_all", None) is not None and ln.obs:
            by_tile.setdefault(ln.tile, []).append(ln)
    for ln in feed:
        if not getattr(ln, "alt_net", False) or getattr(ln, "net_all", None) is None or not ln.obs:
            continue
        if max(ln.net_all[:size]) >= SOLO_NET or sum(ln.net_all[:size]) < SOLO_NET:
            continue                                # um nome só na trilha, ou nenhum
        for up in by_tile[ln.tile]:
            a = max(range(size), key=lambda i: up.net_all[i])
            if (up is ln or not 0 < up.birth - ln.birth <= SWAP_S or up.net_all[a] < SWAP_ABOVE or up.obs[0].pos != ln.obs[0].pos + 1
                    or _above(up, ln) != 1):
                continue
            old, new = ([o for o in ln.alt if (o.t < up.birth) is first] for first in (True, False))
            seen = ln.seen - round((up.birth - ln.birth) * FPS)
            if not old or not new or seen < SOLO_SEEN or any(o.names[a][2] < SWAP_NET for o in old):
                continue
            net = [float(np.mean([o.names[i][k] for o in new])) for k in (2, 0) for i in range(size)]
            b = max(range(size), key=lambda i: net[i])
            if b == a or any(o.names[b][2] < SWAP_NET for o in new) or 1 - sum(net[size:]) < SOLO_OTHER:
                continue
            obs = [o for o in ln.obs if o.t >= up.birth]
            if not obs:
                continue
            half = replace(ln, birth=up.birth, seen=seen, obs=obs, alt=new)
            half.net_all, half.alt_net = net, True
            _unteach([half])
            out.append((half, "kill", NAMES[b], half))
            break
    return out


def _net_solo(ev, rk: RoundKills, solo: list[tuple[Line, str, str, Line]], feed: list[Line],
              owners: dict[int, str] | None = None, opener: FeedEvent | None = None,
              friendly: list[FeedEvent] | tuple = (), spans: dict[int, list[tuple[float, float]]] | None = None) -> bool:
    """Põe no round a kill e a morte que só uma tela leu, mas que a rede lê com certeza, de acordo com o rótulo da linha
    (``_solo_lines``; na tela que a rede lê, o rótulo já é o dela: 9 das 17 do censo), quando nada diz o contrário:

    - a kill de quem está vivo (ou com a linha da kill em cima da linha da morte dele, na mesma tela: matou antes de
      morrer), sem outra kill dele a até REBORN_S (a mesma linha achada de novo, a não ser que a trilha mostre as duas,
      ``_outlived``), sem passar de ROUND_KILLS;
    - a morte de quem ainda não morreu no round e não mata depois dela, sem matar o time inteiro num round ganho;
    - nenhuma outra tela lê, a até LINE_GAP_S, o mesmo nome no papel contrário (SSG 5/21 Kafe round 3: a morte do
      Spiritz lida "Spiritz matou" numa tela), a não ser que seja a linha de uma kill dele já contada, ainda no feed
      (``_older_kill``): ele matou e morreu em seguida;
    - nenhum evento contado é a mesma linha física em outra tela e não tem linha nesta (ela leu outro nome nele);
    - outra tela mostra alguma linha nova na hora, ou poucas telas olham o feed (``_unseen``: o cenário lido como nome);
    - a kill não é fogo amigo em outra tela (``_friendly``), nem uma que a cor das caixinhas já tirou do round
      (``friendly``, SAME_TEAM_CUT);
    - não é a linha que só ordenava e virou o primeiro duelo (``opener``): ela já conta.

    A linha que o rastreio perdeu e achou de novo vale pela hora em que nasceu o primeiro pedaço (``_first_piece``).

    Nos recortes das lives de treino (22/12), as 17 linhas assim que não contavam estavam certas, e 5 delas eram a 5ª
    kill de um round ganho com 4 (ELI 5/28 Kafe round 7, SSG 6/16 pt 2 Bank round 7, Shopify 6/4 Bank round 5)."""
    put = False
    owners = owners or {}
    won = (getattr(ev, "fixed_from", None) or getattr(ev, "result", None)) == WIN
    for piece, kind, who, head in solo:
        if kind == "kill" and sum(rk.kills.values()) >= ROUND_KILLS:
            continue
        if kind == "morte" and (who in rk.died or won and len(rk.died) >= len(NAMES) - 1):
            continue
        if any(x is piece or x is head for e in rk.events for x in e.lines):
            continue
        ln = piece if head is piece else replace(piece, birth=head.birth)
        if any(e.kind == kind and e.who == who and abs(e.t - ln.birth) <= REBORN_S
               for e in (*friendly, *((opener,) if opener is not None else ()))):
            continue
        fe = FeedEvent(ln.birth, kind, who, 1, 1, {ln.tile: (ln.birth, -ln.obs[0].pos)}, solo=True,
                       lines=(piece,))
        if kind == "kill":
            if any(e.kind == "kill" and e.who == who and abs(e.t - ln.birth) <= REBORN_S
                   and not (e.t > ln.birth and _outlived(ln, e)) for e in rk.events):
                continue
            if any(e.kind == "morte" and e.who == who and e.t < ln.birth - ULTIMA_DEAD_S
                   and not (ln.tile in e.order and _tile_order(fe, e, ln.tile) == 1) for e in rk.events):
                continue
        elif any(e.kind == "kill" and e.who == who and e.t > ln.birth + ULTIMA_DEAD_S for e in rk.events):
            continue
        near = [m for m in feed if m.tile != ln.tile and abs(m.birth - ln.birth) <= LINE_GAP_S]
        at = NAMES.index(who) + (len(NAMES) if kind == "kill" else 0)
        other = [m for m in near if (getattr(m, "net_all", None) or (0.0,) * (2 * len(NAMES)))[at] >= OTHER_ROLE
                 and not (kind == "morte" and _older_kill(m, ln, who, rk))]
        if any(not _floating(m, ln, feed) for m in other):
            continue
        if any(_same_line(ln, e) for e in rk.events):
            continue
        if _unseen(ln, feed, spans) or kind == "kill" and _friendly(ln, who, rk, near, owners):
            continue
        if other:
            _unteach([piece])
        rk.events.append(fe)
        if kind == "kill":
            rk.kills[who] = rk.kills.get(who, 0) + 1
        else:
            rk.died.add(who)
        put = True
    return put


def _same_line(ln: Line, e: FeedEvent) -> bool:
    """O evento ``e`` é a mesma linha física de ``ln`` lida em outra tela (a mesma hora e a mesma fileira), sem linha na tela
    dela: a tela de ``ln`` leu outro nome nela."""
    return (any(m.tile != ln.tile and m.obs and m.obs[0].pos == ln.obs[0].pos and abs(m.birth - ln.birth) <= LINE_GAP_S
                for m in e.lines)
            and not any(m.tile == ln.tile and abs(m.birth - ln.birth) <= GROUP_GAP_S for m in e.lines))


# (0.17.53) ``_trade_kills``: os dois se mataram. As telas mostram juntas, uma em cima da outra, a linha da kill e a da morte
# de quem matou: TRADE_TILES telas ou mais, a rede com SOLO_NET em quem matou numa delas e OTHER_NET nas outras, e a vítima
# do adversário (SOLO_OTHER)
TRADE_TILES = 2
# (0.17.58) o "YOU" na tela do próprio jogador (``_own_line``): a nota de quem morreu, a de quem matou, a folga dela para
# o melhor nome nosso e o mínimo da rede para o jogador
YOU_DIED = 0.85
YOU_KILLED = 0.40
YOU_AHEAD = 0.10
YOU_TRACE = 0.05


def _above(ln: Line, o: Line) -> int | None:
    """Quantas fileiras acima da linha ``o`` a ``ln`` está, na mesma tela, nos quadros em que as duas aparecem (negativo:
    abaixo). A linha nova entra embaixo e empurra todas, então a distância entre duas linhas é a mesma em todas as telas,
    com atraso ou sem. None se não aparecem juntas ou se a distância muda (o rastreio trocou de linha)."""
    if ln.tile != o.tile:
        return None
    rows = {x.t: x.pos for x in o.obs}
    gaps = {x.pos - rows[x.t] for x in ln.obs if x.t in rows}
    return gaps.pop() if len(gaps) == 1 else None


def _own_line(o: Line, w: int, victim: bool) -> bool:
    """O "YOU" está na linha ``o`` no papel de quem morreu (``victim``) ou de quem matou, e é o jogador ``w`` para a rede
    (``Line.net_all``): a linha é da tela dele mesmo, sem precisar do dono da tela na live toda (``you_owners``), que erra quando
    os jogadores trocam de lugar na grade. A morte é a linha nova, embaixo, e tem de ser nítida (YOU_DIED); a kill já
    apaga, às vezes sobre uma parede clara, e a rede quase não a vê: vale o "YOU" à frente de todo nome nosso (YOU_KILLED,
    YOU_AHEAD), com um resto da rede (YOU_TRACE).

    Nas telas do YOU das lives de treino, a kill dele passa em 80% de 92 linhas e a de outro em 0,3% de 1752."""
    seen, size, k = o.obs[:KEEP_OBS], len(NAMES), 0 if victim else 2
    p = getattr(o, "net_all", None)
    if p is None or not seen or np.mean([x.you[k + 1] for x in seen]) < 0.5:
        return False
    you = float(np.median([x.you[k] for x in seen]))
    if victim:
        return you >= YOU_DIED and p[size + w] >= SOLO_NET
    best = max(float(np.median([x.names[i][2] for x in seen])) for i in range(size))
    return (you >= YOU_KILLED and round(you - best, 6) >= YOU_AHEAD and p[w] >= YOU_TRACE
            and not any(x >= OTHER_NET for i, x in enumerate(p[:2 * size]) if i != w))


def _own_trade(d: FeedEvent, kill: Line, k: int, feed: list[Line]) -> Line | None:
    """A linha da kill ``kill`` (de quem morreu em ``d``, ``k`` fileiras acima da linha da morte) na tela do próprio jogador, que
    escreve "YOU" no lugar do nick dele: a morte dele nítida (``_own_line``) e, à mesma distância acima, a kill. None sem ela."""
    w, near = NAMES.index(d.who), [o.birth for o in d.lines]
    for o in feed:
        if (o.tile == kill.tile or o.seen < SOLO_SEEN or not any(abs(o.birth - t) <= LINE_GAP_S for t in near)
                or not _own_line(o, w, True)):
            continue
        for ln in feed:
            if (ln.tile == o.tile and ln.seen >= SOLO_SEEN and abs(ln.birth - kill.birth) <= LINE_GAP_S and _above(ln, o) == k
                    and _own_line(ln, w, False)):
                return ln
    return None


def _trade_kills(rk: RoundKills, feed: list[Line], start: float, apart: tuple[list[float], list[Line]],
                 owners: dict[int, str] | None = None, opener: FeedEvent | None = None,
                 friendly: list[FeedEvent] | tuple = ()) -> bool:
    """Põe no round a kill de quem morreu na troca de tiros: "A -> B" e, logo embaixo, "B -> A". As duas linhas entram quase
    juntas, a da kill já apaga quando as telas a acham, e o nome dela ficava sem confirmação: a mesma linha nasce em horas e
    fileiras diferentes em cada tela (``_net_alone``) e as outras telas leem, na mesma hora, o mesmo nome morrendo
    (``_net_solo``). Só contava a morte.

    A prova é a tela mostrar as duas linhas ao mesmo tempo, a da kill em cima da linha da morte contada: ele matou antes de
    morrer. TRADE_TILES telas ou mais a mostram assim, à mesma distância da linha da morte (``_above``), com a rede
    (``Line.net_all``) vendo quem matou e uma vítima de fora. Não conta com outra kill dele a até REBORN_S (pode ser a linha
    dela, ainda no feed), com a linha já contada em outro evento (a que está a essa distância da linha da morte em qualquer
    tela, ou ``_same_line`` na tela que não mostra a morte), no fogo amigo (``_friendly``, ``_same_team``) nem passando das 5
    do round.

    (0.17.58) A tela do próprio jogador pode escrever "YOU" no lugar do nick, e a rede não vê o nome dele na linha que já
    apaga: ela é a tela que falta quando a morte dele está nela como "YOU" (``_own_trade``).

    Outlast 6/4 Kafe round 5: a kill do Hotancold em cima da linha da morte dele nas 4 telas; no round perdido só a morte
    contava. Packer 12/17 Lair round 11: "Hotancold -> Packer" só na tela 3 (as outras com a régua fora do lugar ou sem o
    nome) e, na dele, "YOU -> Packer" em cima de "Packer -> YOU"."""
    put, size = False, len(NAMES)
    deaths = [e for e in rk.events if e.kind == "morte" and e.lines]
    for d in deaths:
        w = NAMES.index(d.who)
        if sum(rk.kills.values()) >= ROUND_KILLS or any(
                e.kind == "kill" and e.who == d.who and abs(e.t - d.t) <= REBORN_S
                for e in (*rk.events, *friendly, *((opener,) if opener is not None else ()))):
            continue
        rows: dict[int, dict[int, Line]] = {}           # quantas fileiras acima da linha da morte -> tela -> a linha
        for o in d.lines:
            for ln in feed:
                p = getattr(ln, "net_all", None)
                if (ln.tile != o.tile or p is None or ln.seen < SOLO_SEEN or ln.birth < start
                        or p[w] < OTHER_NET or 1 - sum(p[size:2 * size]) < SOLO_OTHER):
                    continue
                k = _above(ln, o)
                found = rows.setdefault(k, {}) if k is not None and k > 0 else None
                if found is not None and (o.tile not in found or p[w] > found[o.tile].net_all[w]):
                    found[o.tile] = ln
        if not rows:
            continue
        k, found = max(rows.items(), key=lambda x: (len(x[1]), -x[0]))
        if max(ln.net_all[w] for ln in found.values()) < SOLO_NET:
            continue
        if len(found) == TRADE_TILES - 1:
            # (0.17.58) a tela dele mesmo é a que falta: ela escreve "YOU", e não o nick
            own = _own_trade(d, max(found.values(), key=lambda ln: ln.net_all[w]), k, feed)
            if own is not None:
                found[own.tile] = own
        if len(found) < TRADE_TILES:
            continue
        lines_ = sorted(found.values(), key=lambda ln: ln.birth)
        fe = FeedEvent(lines_[0].birth, "kill", d.who, 1, len(lines_),
                       {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in lines_}, solo=True, lines=tuple(lines_))
        if any(_above(m, o) == k for e in rk.events if e is not d for m in e.lines for o in d.lines):
            continue
        if _same_team(fe, apart) or any(_same_line(ln, e) for ln in lines_ for e in rk.events) or any(
                _friendly(ln, d.who, rk, [m for m in feed if m.tile != ln.tile and abs(m.birth - ln.birth) <= LINE_GAP_S],
                          owners or {}) for ln in lines_):
            continue
        rk.events.append(fe)
        rk.kills[d.who] = rk.kills.get(d.who, 0) + 1
        put = True
    return put


# (0.17.53) ``_net_joint``: a rede das telas que mostram a mesma linha do feed, juntas. Na tela pequena (504 px, a lista de
# canais do Discord aberta) nenhuma tela lê o nome com certeza, mas todas dão o mesmo na frente, e os moldes dão o nome errado
# (numa das telas do CAG 11/4 Villa, "Spiritz" 0,66 a 0,69 em quase toda linha). Vale a média geométrica das telas (uma tela que
# não vê o nome derruba a conta): o nome com JOINT_NET, JOINT_OTHER vezes a de "outro" e JOINT_SECOND vezes a do 2º nome, e a
# outra ponta da linha do adversário com JOINT_THEIRS.
# No censo das lives de treino (23/12, 51 lives), só com as 3 telas que pior liam cada linha: 10.687 de 11.196 linhas nossas com
# o nome certo, 1 errada (duas mortes emendadas numa tela) e o resto sem nome; das 5.146 deles, nenhuma virou nossa. Os nicks
# deles parecidos com um nosso ("RXXEXXC.SCARZ" e a linha sem matador lidos "Hotancold" 0,3 a 0,7) têm "outro" de 0,12 para
# cima, e as linhas nossas de verdade ficam abaixo de 0,04.
# (0.17.58) Com mais de JOINT_TILES telas a prova de cada uma se soma: JOINT_NET e JOINT_SECOND valem por JOINT_TILES telas (em 5
# telas, 2,3 vezes o 2º nome na média já são as mesmas 4 vezes de 3 telas), e a nota do nome nunca abaixo de JOINT_LOW. A folga
# para "outro" não soma: a linha sem matador ("[caveira] Beeno.4FUN", Packer 12/17 Border round 8) é lida "Hotancold" de 0,36 a
# 0,59 em 5 telas, com "outro" a 4 vezes. FearX 11/3 Chalet round 5 (grade de 504 px): "Kason.100T -> EunSang.BFX", a 1ª linha
# do round, inteira nas 5 telas, com o Kason a 0,61, 0,15, 0,74, 0,18 e 0,53 (média 0,37, 3,2 vezes o 2º), não contava, e o 1º
# duelo saía 40 s depois. Em 69 leituras de treino (25/12, 16.219 linhas físicas de 3 telas ou mais, com JOINT_LOW em todas), 52
# a mais ganham nome: 50 já eram evento do round por outra regra, a outra é esta, e nenhuma com nome errado (a 52ª são duas
# mortes que entraram juntas, as duas já contadas).
JOINT_TILES = 3
JOINT_NET = 0.45
JOINT_LOW = 0.30
JOINT_OTHER = 10.0
JOINT_SECOND = 4.0
JOINT_THEIRS = 0.80
JOINT_FULL = 2                # telas com a linha inteira (ANOTHER_LIFE quadros): não é a velha achada de novo
# (0.17.58) Na grade de duas telas, as duas bastam, com o nome a JOINT_PAIR ou mais em cada uma. SECRET 5/28 Border round 1: "Spiritz.100T ->
# nos.SECRET" (0,99 e 0,96 na rede; os moldes não a liam em nenhuma das duas) não contava. No mesmo censo, com duas telas de cada
# linha (nas grades maiores também: de duas telas só há esta live): das 10.863 lidas assim, 10.862 já eram evento do round com o
# mesmo nome, e a outra é esta. Na grade maior a linha que só duas telas mostram segue sem contar (``_all_tiles``).
JOINT_PAIR = 0.90
# (0.17.60) Duas telas nítidas dão o nome sozinhas (``_sharp_name``), e a tela que leu mal não o derruba. FaZe 5/3 Chalet round 2,
# grade de 504 px: "Kason.100T -> cyber" com o Kason a 0,88, 0,65 e 0,21, e a 3ª tela com "outro" a 0,10: a média dava 6 vezes o
# "outro", e JOINT_OTHER pede 10. Nas leituras de treino com a rede (25/12, 3.478 linhas do feed assim em JOINT_TILES telas ou
# mais), 3.476 já eram a kill ou a morte daquele nome, em 67 delas sem o nome pela média, e nenhuma era de outro nosso.
JOINT_SHARP = (0.85, 0.60)
JOINT_TRACE = 0.15            # ... mas toda tela vê um traço do nome: a que não vê nada dele deixa a dúvida
JOINT_RIVAL = 0.40


def _same_rows(a: Line, b: Line) -> bool:
    """As linhas de duas telas andam nas mesmas fileiras (na maioria dos quadros em que as duas foram vistas)."""
    rows = {o.t: o.pos for o in a.obs}
    both = [rows[o.t] == o.pos for o in b.obs if o.t in rows]
    return 2 * sum(both) > len(both) if both else a.obs[0].pos == b.obs[0].pos


def _joint_name(lines_: list[Line]) -> tuple[str, str] | None:
    """O rótulo ("kill" ou "morte", nome) que a rede das telas dá junta (JOINT_*); None sem certeza."""
    size = len(NAMES)

    def head(at: int) -> list[float]:
        """A média geométrica de cada nome num papel (quem matou: 0; a vítima: ``size``), e a de "outro" no fim."""
        out = []
        for i in range(size + 1):
            ps = [ln.net_all[at + i] if i < size else 1 - sum(ln.net_all[at:at + size]) for ln in lines_]
            out.append(float(np.exp(np.mean(np.log(np.maximum(ps, 1e-3))))))
        return out

    share = max(1.0, len(lines_) / JOINT_TILES)
    least = max(JOINT_LOW, JOINT_NET ** share)
    each = 0.0 if len(lines_) >= JOINT_TILES else JOINT_PAIR
    hit, by = head(size), head(0)
    for kind, at, mine, other in (("morte", size, hit, by), ("kill", 0, by, hit)):
        w = max(range(size), key=lambda i: mine[i])
        second = max(mine[i] for i in range(size) if i != w)
        if (mine[w] >= least and mine[w] >= JOINT_OTHER * mine[size] and other[size] >= JOINT_THEIRS
                and (mine[w] / second) ** share >= JOINT_SECOND and all(ln.net_all[at + w] >= each for ln in lines_)):
            return kind, NAMES[w]
    return _sharp_name(lines_) if len(lines_) >= JOINT_TILES else None


def _sharp_name(lines_: list[Line]) -> tuple[str, str] | None:
    """(0.17.60) O rótulo que duas telas leem nítido (JOINT_SHARP), as duas com a outra ponta da linha do adversário
    (SOLO_OTHER), quando nenhuma tela põe outro dos nossos em ponta nenhuma (JOINT_RIVAL) e todas veem um traço dele
    (JOINT_TRACE): a tela borrada não desmente as outras. Na média das telas (``_joint_name``) uma só bastava para derrubar o
    nome."""
    size = len(NAMES)
    for kind, at, off in (("kill", 0, size), ("morte", size, 0)):
        for i, who in enumerate(NAMES):
            seen = sorted((ln.net_all[at + i] for ln in lines_ if 1 - sum(ln.net_all[off:off + size]) >= SOLO_OTHER), reverse=True)
            if (len(seen) < 2 or seen[0] < JOINT_SHARP[0] or seen[1] < JOINT_SHARP[1]
                    or min(ln.net_all[at + i] for ln in lines_) < JOINT_TRACE):
                continue
            if not any(ln.net_all[j] >= JOINT_RIVAL for ln in lines_ for j in range(2 * size) if j != at + i):
                return kind, who
    return None


def _tile_spans(presence: list | None) -> dict[int, list[tuple[float, float]]]:
    """Tela -> os trechos em que ela esteve na grade (``presence``), por hora."""
    out: dict[int, list[tuple[float, float]]] = {}
    for tile, a, b in sorted(presence or ()):
        out.setdefault(int(tile), []).append((float(a), float(b)))
    return out


def _cut_short(ln: Line, spans: dict[int, list[tuple[float, float]]]) -> bool:
    """(0.17.60) A linha entrou no feed com a tela dela já na grade e ainda estava lá no último quadro da tela: quem acabou foi a
    tela (a grade trocou), não a linha, e ela não tinha como ser vista a vida inteira."""
    last = _last_seen(ln)
    return any(a + 0.01 < ln.birth <= b + 0.01 and b <= last + JOIN_STEP_S + 0.01 for a, b in spans.get(ln.tile, ()))


def _joint_reads(feed: list[Line], presence: list | None = None) -> list[tuple[str, str, tuple[Line, ...]]]:
    """As linhas do feed nascidas na fileira de baixo em duas telas ou mais, na mesma hora (LINE_GAP_S) e nas mesmas fileiras
    (``_same_rows``), com o rótulo que a rede das telas dá junta (``_joint_name``), por nascimento. Os pares saem só das linhas
    que os grupos de JOINT_TILES telas ou mais deixam: quando as telas mostram a linha uma depois da outra, as duas primeiras
    não tiram uma tela do grupo das outras.

    (0.17.60) A linha que a troca de grade cortou (``_cut_short``) vale como inteira. FaZe 5/3 Chalet round 2: a lista de
    canais fica aberta por 5 s, e "Kason.100T -> cyber" e "soulz1 -> Kason.100T" entram 2 s depois de ela abrir: as 4
    telas pequenas as mostram por 3 s, até a lista fechar, e nenhuma linha chegava a ANOTHER_LIFE quadros."""
    spans = _tile_spans(presence)
    lines_ = sorted((ln for ln in feed if getattr(ln, "net_all", None) is not None and ln.obs and ln.obs[0].pos == 0
                     and SOLO_SEEN <= ln.seen <= REBORN_LIFE), key=lambda ln: (ln.birth, ln.tile))
    births = [ln.birth for ln in lines_]
    used: set[int] = set()
    out = []
    for pairs in (False, True):
        for n, ln in enumerate(lines_):
            if n in used:
                continue
            group = {ln.tile: n}
            for m in range(n + 1, bisect_right(births, ln.birth + LINE_GAP_S)):
                if m not in used and lines_[m].tile not in group and _same_rows(ln, lines_[m]):
                    group[lines_[m].tile] = m
            mine = tuple(lines_[m] for m in group.values())
            if (len(mine) < JOINT_TILES) is not pairs or sum(
                    m.seen >= ANOTHER_LIFE or _cut_short(m, spans) for m in mine) < JOINT_FULL:
                continue
            used.update(group.values())
            key = _joint_name(list(mine))
            if key is not None:
                out.append((*key, mine))
    return sorted(out, key=lambda x: (x[2][0].birth, x[2][0].tile))


def _pushed_reads(feed: list[Line]) -> list[tuple[str, str, tuple[Line, ...]]]:
    """(0.17.60) As linhas empurradas para cima pela linha nova que entrou logo depois delas (até LINE_GAP_S), no formato de
    ``_joint_reads``, por nascimento.

    A linha que o jogo empurra passa para a fileira de cima, apagada: com meio segundo entre as duas, ela fica um quadro, ou
    nenhum, na de baixo. Uma tela a pega embaixo e outra já em cima, os recortes guardados são da linha apagada (os moldes não a
    leem), e ``_joint_reads`` só junta as nascidas na fileira de baixo. É no fim do round que isso mais acontece: a última kill
    trocada com uma morte nossa, ou duas kills seguidas. Quem diz que é a mesma linha em todas as telas é a de baixo, que é nova e
    nítida: a que está logo em cima dela em cada tela, nascida a até LINE_GAP_S dela, e, nas telas em que a de baixo não foi
    seguida, a que anda nas mesmas fileiras que essas (``_same_row``). A prova do nome é a de ``_joint_name``, com JOINT_TILES telas
    (aqui duas não bastam) e JOINT_FULL inteiras; e uma tela tem de ter visto a linha nascer embaixo, onde a linha nova entra: a
    achada em cima em todas pode ser uma velha.

    WC 5/22 Labs round 4: "Kason.100T -> Bae94.WC", 18 s depois do nosso plant, e no quadro seguinte "Bae94.WC -> Hotancold.100T":
    a kill nasceu na fileira de baixo na tela 4 e já na de cima nas telas 2 e 3 (rede 0,79, 0,50 e 0,84 para o Kason; o 2º nome,
    0,20) e não contava. O ícone do round era o do objetivo, e nenhuma regra que completa a conta agia. TL 11/3 Villa round 10:
    "Kason.100T -> Nade.TLAW" e, no quadro seguinte, "SpiriTz.100T -> Jv92.TLAW": 5 telas, uma com a linha por 2 quadros e outra
    lida "GMZ" pelos moldes. Nas 78 leituras de treino com a rede (25/12) há 1.203 linhas assim com nome: 1.201 já eram evento do
    round, com o mesmo nome, e as outras são essas duas."""
    lines_ = sorted((ln for ln in feed if ln.obs), key=lambda ln: (ln.birth, ln.tile))
    by_tile: dict[int, tuple[list[float], list[Line]]] = {}
    for ln in lines_:
        if getattr(ln, "net_all", None) is not None and MIN_OBS <= ln.seen <= REBORN_LIFE:
            births_, mine = by_tile.setdefault(ln.tile, ([], []))
            births_.append(ln.birth)
            mine.append(ln)

    def near(tile: int, lo: float, hi: float) -> list[Line]:
        births_, mine = by_tile.get(tile, ([], []))
        return mine[bisect_left(births_, lo - LINE_GAP_S):bisect_right(births_, hi + LINE_GAP_S)]

    fresh = [ln for ln in lines_ if ln.obs[0].pos == 0 and ln.seen >= SOLO_SEEN]
    births = [ln.birth for ln in fresh]
    used: set[int] = set()
    out = []
    for n, ln in enumerate(fresh):
        if n in used:
            continue
        below = {ln.tile: ln}                   # a linha nova de baixo, em cada tela
        for m in range(n + 1, bisect_right(births, ln.birth + LINE_GAP_S)):
            if m not in used and fresh[m].tile not in below and _same_rows(ln, fresh[m]):
                below[fresh[m].tile] = fresh[m]
                used.add(m)
        up: dict[int, Line] = {}                # a que ela empurrou
        for tile, o in below.items():
            found = [x for x in near(tile, o.birth, o.birth) if x is not o and _above(x, o) == 1]
            if found:
                up[tile] = max(found, key=lambda x: x.seen)
        if not up:
            continue
        lo, hi = min(o.birth for o in below.values()), max(o.birth for o in below.values())
        for tile in by_tile:
            if tile not in up:
                found = [x for x in near(tile, lo, hi) if x is not below.get(tile) and any(_same_row(x, y) for y in up.values())]
                if found:
                    up[tile] = max(found, key=lambda x: x.seen)
        mine = tuple(sorted(up.values(), key=lambda x: (x.birth, x.tile)))
        if (len(mine) < JOINT_TILES or sum(x.seen >= ANOTHER_LIFE for x in mine) < JOINT_FULL
                or all(x.obs[0].pos for x in mine)):
            continue
        key = _joint_name(list(mine))
        if key is not None:
            out.append((*key, mine))
    return out


def _all_tiles(reads: list[tuple[str, str, tuple[Line, ...]]], feed: list[Line], lo: float, hi: float) -> list[tuple]:
    """As linhas de ``reads`` (``_joint_reads``) vistas em JOINT_TILES telas ou, na grade menor que isso, em todas as que têm
    linha no feed no round (de ``lo`` a ``hi``)."""
    if all(len(x[2]) >= JOINT_TILES for x in reads):
        return reads
    grid = len({ln.tile for ln in feed if lo <= ln.birth <= hi})
    return [x for x in reads if len(x[2]) >= min(JOINT_TILES, grid)]


def _net_joint(ev, rk: RoundKills, reads: list[tuple[str, str, tuple[Line, ...]]], feed: list[Line],
               apart: tuple[list[float], list[Line]], owners: dict[int, str] | None = None,
               opener: FeedEvent | None = None, friendly: list[FeedEvent] | tuple = (), pushed: bool = False) -> bool:
    """Põe no round a kill e a morte que nenhuma tela leu sozinha, mas que a rede das telas dá junta (``_joint_reads``), numa
    linha que nenhum evento contado tem (nem com outro nome). As guardas são as de ``_net_solo``: quem matou está vivo (a
    linha da morte dele não entrou antes em nenhuma das telas) e o round não passa de ROUND_KILLS; quem morreu ainda não tinha
    morrido, não mata depois e não é o 5º num round ganho; não é fogo amigo. Outra kill dele a até REBORN_S só vale com uma
    tela mostrando as duas linhas, uma vida inteira depois da outra (``_another``). A kill (ou a morte) contada de outro nosso
    a até LAG_MAX_S, sem nenhuma tela em comum, pode ser esta mesma linha, lida com outro nome na tela que a viu atrasada ou
    já na fileira de cima: na dúvida, a linha não conta de novo. Entra antes da CONTA-F (``_fill_kills``), que completava a
    conta com o nome dos moldes de uma tela só.

    CAG 11/4 Villa (telas de 504 px, só 3 das 5 com a régua). Round 10: "Kason.100T -> DDMan.CAG" (rede 0,60, 0,61 e 0,55
    para o Kason; moldes: Kason numa tela e Spiritz em outra) era completada como a 4ª kill do Spiritz, e a morte do Kason
    logo depois (0,56, 0,77 e 0,74) não contava: o OPK dele saía do Atom. Round 9: a 2ª kill do Kason, 6 s depois da 1ª,
    faltava, porque uma tela dizia "Spiritz" pelos moldes.

    ``pushed`` (0.17.60): ``reads`` são as linhas empurradas (``_pushed_reads``). Elas e a de baixo nascem a até LINE_GAP_S uma da
    outra, e a hora e a fileira do nascimento (``_same_line``) não as separam: a mesma linha é a que anda nas mesmas fileiras
    (``_same_row``)."""
    put = False
    known = (lambda ln, e: any(_same_row(ln, m) for m in e.lines)) if pushed else _same_line
    won = (getattr(ev, "fixed_from", None) or getattr(ev, "result", None)) == WIN
    for kind, who, lines_ in reads:
        t = min(ln.birth for ln in lines_)
        if kind == "kill" and sum(rk.kills.values()) >= ROUND_KILLS:
            continue
        if kind == "morte" and (who in rk.died or won and len(rk.died) >= len(NAMES) - 1):
            continue
        if any(x is ln for e in rk.events for x in e.lines for ln in lines_) or any(
                known(ln, e) for e in rk.events for ln in lines_):
            continue
        aside = (*friendly, *((opener,) if opener is not None else ()))
        if any(e.kind == kind and e.who == who and abs(e.t - t) <= REBORN_S for e in aside):
            continue
        tiles = {ln.tile for ln in lines_}
        if any(e.kind == kind and e.who != who and abs(e.t - t) <= LAG_MAX_S and not any(m.tile in tiles for m in e.lines)
               for e in (*rk.events, *aside)):
            continue                                # nenhuma tela mostra as duas: pode ser a mesma, com outro nome
        fe = FeedEvent(t, kind, who, 1, len(lines_), {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in lines_}, solo=True,
                       lines=lines_)
        if kind == "kill":
            if any(e.kind == "kill" and e.who == who and abs(e.t - t) <= REBORN_S
                   and not any(_another(ln, m) or _another(m, ln) for ln in lines_ for m in e.lines) for e in rk.events):
                continue
            if any(e.kind == "morte" and e.who == who and m.tile == ln.tile and m.birth < ln.birth
                   for e in rk.events for m in e.lines for ln in lines_):
                continue                            # a mesma tela mostra a morte dele antes: quem já morreu não mata
            # (0.17.58: a vítima destas telas é do adversário para a rede delas, JOINT_THEIRS: o nome nosso que os moldes de uma
            # delas põem ali não é fogo amigo; em SECRET 5/28 Border round 1, "nos.SECRET" lido "Atom", 0,78 com 0,02 de folga)
            others = [m for m in feed if all(m is not ln for ln in lines_)]
            if not _alive_at(rk, who, t) or _same_team(fe, apart) or any(
                    _friendly(ln, who, rk, [m for m in others if m.tile != ln.tile and abs(m.birth - ln.birth) <= LINE_GAP_S],
                              owners or {}) for ln in lines_):
                continue
            rk.kills[who] = rk.kills.get(who, 0) + 1
        else:
            if any(e.kind == "kill" and e.who == who and e.t > t + ULTIMA_DEAD_S for e in rk.events):
                continue
            rk.died.add(who)
        rk.events.append(fe)
        put = True
    return put


# (0.17.54) ``_stacked_kills``: duas kills seguidas do mesmo jogador, uma em cima da outra na mesma tela, por STACK_FRAMES
# quadros ou mais
STACK_FRAMES = 2
STACK_HOLES = 2               # (0.17.63) telas com a linha de baixo e a fileira da de cima vaga (``_hole``)
STACK_NET = 0.70              # (0.17.63) a rede, em quem matou, nas duas linhas da pilha das outras telas; numa delas, SOLO_NET
CUT_TILES = 2                 # (0.17.58) telas que mostram sozinha a linha que outra corta em duas fileiras (``_cut_lines``)


def _same_row(a: Line, b: Line, gap: float = LINE_GAP_S) -> bool:
    """``a`` e ``b``, de telas diferentes, são a mesma linha física: nasceram juntas (a até ``gap``) e estão na mesma fileira na
    maioria dos quadros que as duas mostram (na hora em que o feed sobe, uma tela pode estar um quadro na frente)."""
    if a.tile == b.tile or abs(a.birth - b.birth) > gap:
        return False
    rows = {o.t: o.pos for o in a.obs}
    same = [rows[o.t] == o.pos for o in b.obs if o.t in rows]
    return bool(same) and 2 * sum(same) > len(same)


def _stacks(feed: list[Line], start: float, end: float) -> dict[str, list[tuple[Line, Line]]]:
    """Quem matou -> [(linha de cima, linha de baixo)]: as linhas dele que uma tela mostra ao mesmo tempo, em fileiras
    diferentes (``_over``), lidas pela rede com STACK_NET e com a vítima do adversário (SOLO_OTHER). A linha nova entra embaixo e
    a velha só sobe: a de cima nasceu antes ou junto. Com a mais velha embaixo, o rastreio da velha seguiu com a linha nova, e a de
    cima é a própria velha achada de novo (``_leftover``)."""
    size = len(NAMES)
    read: dict[tuple[int, int], list[Line]] = {}
    for ln in feed:
        p = getattr(ln, "net_all", None)
        if p is None or not start <= ln.birth <= end:
            continue
        w = max(range(2 * size), key=lambda i: p[i])
        if w < size and p[w] >= STACK_NET and 1 - sum(p[size:2 * size]) >= SOLO_OTHER:
            read.setdefault((ln.tile, w), []).append(ln)
    out: dict[str, list[tuple[Line, Line]]] = {}
    for (_, w), lns in read.items():
        for up in lns:
            for low in lns:
                if low is not up and up.birth <= low.birth and _over(up, low) >= STACK_FRAMES:
                    out.setdefault(NAMES[w], []).append((up, low))
    return out


def _hole(low: Line, up: int, lns: list[Line]) -> bool:
    """A tela de ``low`` (``lns``: as linhas dela) tem uma linha do feed que o rastreio não seguiu, ``up`` fileiras acima da ``low``?
    O feed não deixa fileira vaga: com uma linha mais velha acima desse lugar e nenhuma nele, em STACK_FRAMES quadros, há uma
    linha ali."""
    n = 0
    for o in low.obs:
        want, older = o.pos + up, False
        for x in lns:
            row = next((y.pos for y in x.obs if y.t == o.t), None)
            if x is low or not x.obs or row is None and not x.obs[-1].t < o.t <= _last_seen(x) + 0.5 / FPS:
                continue
            # (depois das observações guardadas, a linha está na última fileira ou mais acima)
            if row == want or row is None and x.obs[-1].pos <= want:
                break
            older = older or x.birth < low.birth and (x.obs[-1].pos if row is None else row) > want
        else:
            n += older
    return n >= STACK_FRAMES


def _cut_lines(feed: list[Line]) -> set[int]:
    """(0.17.58) Os índices em ``feed`` das trilhas que são a outra metade de uma linha cortada em duas: com a régua da tela fora
    do lugar (medida com outro jogador nela, ou meio passo errada), a mesma linha enche duas fileiras vizinhas e é seguida nas
    duas. As duas nascem a até um quadro e ficam sempre em fileiras vizinhas, com o mesmo dos nossos na frente como quem matou para
    a rede (NET_CONFIRM), e CUT_TILES outras telas ou mais mostram a linha sozinha: nascida na mesma hora (LINE_GAP_S), com o mesmo
    nome na frente, vista SOLO_SEEN vezes ou mais e sem outra linha encostada nela enquanto as duas metades duram. Numa kill dupla
    de verdade, as outras telas mostram a 2ª linha também. A hora em que cada tela perde a linha não conta: a mesma linha some no
    mesmo quadro só em 58% dos pares de telas. Fica a metade em que a rede lê melhor o nome.

    Sai antes de qualquer conta (``_decide``): com duas telas cortando a mesma linha, ``events`` já daria 2 kills.

    Packer 12/17 Lair round 11: os jogadores trocaram de lugar na grade entre dois mapas, e a tela 0 ficou com a régua do
    jogador de antes, 4 px fora; "GMZ -> Kixa" aparecia nas fileiras 0 e 1 dela por 11 quadros, sozinha nas outras 3. Nas outras
    62 leituras de treino com a rede há 514 pares de linhas assim, e num só 2 telas ou mais mostram a linha sozinha: o rastro de 2
    quadros da mesma linha."""
    size = len(NAMES)
    kills: dict[int, dict[int, list[int]]] = {}             # quem matou -> tela -> as linhas dele, por nascimento
    for j in sorted(range(len(feed)), key=lambda j: feed[j].birth):
        p = getattr(feed[j], "net_all", None)
        if p is None or not feed[j].obs:
            continue
        w = max(range(2 * size), key=lambda i: p[i])
        if w < size and p[w] >= NET_CONFIRM:
            kills.setdefault(w, {}).setdefault(feed[j].tile, []).append(j)

    def alone(j: int, start: float, end: float) -> bool:
        m = feed[j]
        return m.seen >= SOLO_SEEN and not any(
            x is not m and x.tile == m.tile and x.birth <= end and _last_seen(x) >= start and _above(x, m) in (1, -1, None)
            for x in feed)

    out: set[int] = set()
    for w, tiles in kills.items():
        for tile, js in tiles.items():
            for n, a in enumerate(js):
                for b in js[n + 1:]:
                    if feed[b].birth - feed[a].birth > LINE_GAP_S:
                        break
                    if a in out or b in out or _above(feed[a], feed[b]) not in (1, -1):
                        continue
                    end = max(_last_seen(feed[a]), _last_seen(feed[b]))
                    shown = sum(any(min(abs(feed[m].birth - feed[x].birth) for x in (a, b)) <= LINE_GAP_S
                                    and alone(m, feed[a].birth, end) for m in ms) for t, ms in tiles.items() if t != tile)
                    if shown >= CUT_TILES:
                        out.add(min(a, b, key=lambda x: (feed[x].net_all[w], feed[x].seen)))
    return out


def _stacked_kills(rk: RoundKills, feed: list[Line], start: float, end: float, apart: tuple[list[float], list[Line]],
                   owners: dict[int, str] | None = None, opener: FeedEvent | None = None,
                   friendly: list[FeedEvent] | tuple = ()) -> bool:
    """Conta a 2ª kill de quem matou dois quase juntos: a tela mostra "A -> X" em cima de "A -> Y" no mesmo quadro
    (``_stacks``), e o round só tem uma kill dele na hora. As duas linhas caem no mesmo grupo (GROUP_GAP_S), e a conta por
    tela só dá 2 se duas telas tiverem o nome nas duas linhas: a de cima já apaga e quase nunca tem. O ``_double`` também não
    vale quando elas nascem no mesmo quadro ou com outra linha nossa no meio.

    A prova é uma destas:

    - outra tela mostra a mesma pilha, com STACK_NET nas duas linhas, a até GROUP_GAP_S;
    - as duas linhas foram vistas SOLO_SEEN vezes ou mais, e cada uma tem o nome dele na frente (NET_CONFIRM) na mesma linha
      física de outra tela (``_same_row``);
    - (0.17.63) STACK_HOLES outras telas ou mais mostram a de baixo com o nome dele e a fileira da de cima vaga (``_hole``): há uma
      linha ali que o rastreio delas não seguiu (ARIAL 7/10 Kafe round 11, duas kills do GMZ no mesmo segundo: a de cima só a
      tela 6 leu). Fica marcada para conferir (``FeedEvent.vacant``).

    A rede pode ler numa linha o nome da linha de baixo, que aparece na borda do recorte (ARIAL 6/15 Lair round 7: "Kason ->
    Godville" lida "Atom" na tela 2, com o Atom logo embaixo; as telas 3, 4 e 7 leem o Kason): outro nosso com OTHER_NET na mesma
    linha física de outra tela, nascida a até GROUP_GAP_S (o rastreio perde a linha e a acha de novo, em horas diferentes em
    cada tela), derruba a prova; na pilha vista em duas telas ou mais, só se duas telas ou mais o leem, contando as que se
    veem de qualquer uma das telas da pilha. Não conta com duas kills dele ou nenhuma a até REBORN_S (a 2ª já está lá, com a
    hora de quando a tela a achou de novo), na linha contada para outro evento, depois da morte dele, no fogo amigo nem
    passando das 5 do round.

    É a última regra a pôr kill no round: as outras (``_last_kills``, ``_add_extra``) olham as kills contadas por perto, e a
    2ª kill dele no meio tirava a de um companheiro. O evento já contado fica só com as linhas da kill dele: com as da 2ª
    junto, a linha de baixo votava na ordem do primeiro duelo (``_came_first``). A pilha vista só num relâmpago
    (``FeedEvent.short``) não dá o primeiro duelo.

    M80 9/6 Bank round 8: duas kills do Hotancold, já empurradas pela morte dele quando as telas acham a 2ª;
    M80 8/27 Bank round 3: "Kason -> Ashn" e, 1 s depois, "Kason -> Gaveni"; Labs round 7: "SpiriTz -> Gaveni", com
    "Kason -> Ashn" e "SpiriTz -> dfuzr" embaixo. SSG 6/16 pt 2 Bank round 12: 3 kills do Atom nos 2 s antes do banner; contava
    1 e passa a contar 2 (a leitura acaba antes de guardar a linha da 3ª)."""
    put, size = False, len(NAMES)
    for who, pairs in _stacks(feed, start, end).items():
        w = NAMES.index(who)

        def others(ln: Line, gap: float = LINE_GAP_S) -> list[Line]:
            return [m for m in feed if getattr(m, "net_all", None) is not None and _same_row(ln, m, gap)]

        def agrees(ln: Line) -> bool:
            return any(m.net_all[w] >= NET_CONFIRM and m.net_all[w] == max(m.net_all[:2 * size]) for m in others(ln))

        def against(lns, least: int = 0) -> int:
            return len({m.tile for ln in lns for m in others(ln, GROUP_GAP_S) if m.seen > least
                        and any(x >= OTHER_NET for i, x in enumerate(m.net_all[:2 * size]) if i != w)})

        def holes(up: Line, low: Line) -> set[int]:
            rows = _above(up, low)
            return {m.tile for m in others(low) if rows and m.net_all[w] >= NET_CONFIRM and m.net_all[w] == max(m.net_all[:2 * size])
                    and _hole(m, rows, [x for x in feed if x.tile == m.tile])}

        for up, low in sorted(pairs, key=lambda p: (p[0].birth, p[1].birth, p[0].tile)):
            if min(up.net_all[w], low.net_all[w]) < SOLO_NET:
                continue
            if sum(rk.kills.values()) >= ROUND_KILLS:
                return put
            near = [e for e in (*rk.events, *((opener,) if opener is not None else ()))
                    if e.kind == "kill" and e.who == who and up.birth - REBORN_S <= e.t <= low.birth + REBORN_S]
            if sum(e.count for e in near) != 1 or any(
                    e.who == who and up.birth - REBORN_S <= e.t <= low.birth + REBORN_S for e in friendly):
                continue
            again = [(a, b) for a, b in pairs if a.tile != up.tile and abs(a.birth - up.birth) <= GROUP_GAP_S
                     and abs(b.birth - low.birth) <= GROUP_GAP_S]
            vacant = not again and len(holes(up, low)) >= STACK_HOLES
            # (a linha de cima e a de baixo, em cada tela; o relâmpago da linha subindo não desmente a fileira vaga)
            contrary = max(against(lns, MIN_OBS if vacant else 0) for lns in zip((up, low), *again))
            if again or vacant:
                if contrary >= 2:
                    continue
            elif min(up.seen, low.seen) < SOLO_SEEN or contrary or not (agrees(up) and agrees(low)):
                continue
            # a que falta: a de cima, se a kill contada é a de baixo, ou a de baixo
            mine = [x for e in near for x in e.lines]
            ln = low if any(x is up or _same_row(up, x) for x in mine) else up
            if not _alive_at(rk, who, ln.birth) or any(
                    any(_same_row(ln, x) for x in e.lines)
                    and not any(x.tile == ln.tile and abs(x.birth - ln.birth) <= GROUP_GAP_S for x in e.lines)
                    for e in rk.events if (e.kind, e.who) != ("kill", who)):
                continue
            same = [ln, *(m for m in others(ln) if m.net_all[w] >= NET_CONFIRM)]
            fe = FeedEvent(ln.birth, "kill", who, 1, len({m.tile for m in same}),
                           {m.tile: (m.birth, -m.obs[0].pos) for m in reversed(same)}, solo=True, lines=tuple(same),
                           short=all(m.seen <= MIN_OBS for m in same), vacant=bool(vacant))
            if _same_team(fe, apart) or any(_friendly(m, who, rk, others(m), owners or {}) for m in (up, low)):
                continue
            for evs in (rk.events, rk.order_only):
                evs[:] = [_without(e, ln) if any(e is x for x in near) else e for e in evs]
            rk.events.append(fe)
            rk.kills[who] = rk.kills.get(who, 0) + 1
            put = True
    return put


def _without(e: FeedEvent, ln: Line) -> FeedEvent:
    """O evento ``e`` sem as linhas que são a mesma linha física de ``ln`` (``_same_row``), que passou a ser outra kill. Se não
    sobra nenhuma, fica como está."""
    rest = [x for x in e.lines if x is not ln and not _same_row(ln, x)]
    if not rest or len(rest) == len(e.lines):
        return e
    order: dict[int, tuple[float, int]] = {}
    for x in rest:
        if x.obs:
            order[x.tile] = min(order.get(x.tile, (x.birth, 0)), (x.birth, -x.obs[0].pos))
    return replace(e, t=min(x.birth for x in rest), tiles=len({x.tile for x in rest}), order=order, lines=tuple(rest))


def _since_banner(maps) -> dict[int, float]:
    """Round (``id``) -> os segundos desde o banner do round anterior, nos rounds seguidos do mesmo mapa com o banner
    dos dois lido."""
    return {id(ev): ev.t_start - before.t_start for match in maps for before, ev in zip(match.rounds, match.rounds[1:])
            if not before.placeholder and not ev.placeholder and before.round_no is not None
            and ev.round_no == before.round_no + 1 and ev.t_start > before.t_start}


def _wiped_at_banner(ev, rk: RoundKills, reason: str, planted: bool) -> bool:
    """(0.17.48) Grade: o round perdido sem nada que diga como acabou (sem motivo lido no banner, sem ícone no placar) e
    sem plant visto, com 4 mortes nossas lidas e a última delas junto com o banner, em 2 telas ou mais: foi o time
    eliminado, e o 5º também morreu (DZ 12/14 Villa round 12, Packer 5/24 Bank round 8, WC 5/22 Fortress round 12, os
    últimos rounds do mapa, sem o placar do round seguinte). Nas lives de treino a última morte de um round perdido por
    eliminação sai a até 1 s do banner em 97% das vezes; nos outros rounds perdidos, só quando a bomba explode ou, no
    FaZe 5/3 Labs round 9, quando o tempo acaba (3 mortes, e o placar mostra a ampulheta).

    (0.17.49) O round que acaba a menos de EARLY_END_S do banner anterior (``early_end``) não acabou pelo tempo: sem plant, só
    a eliminação dá a derrota, e a 4ª morte não precisa ser junto com o banner. SSG 5/21 Border round 12: o Atom morre
    2 s antes do banner, e o Hotancold, o último, com ele, quando a leitura do mapa já tinha acabado."""
    if planted or len(rk.died) != len(NAMES) - 1 or for_decision(ev)[0] is not None:
        return False
    if getattr(ev, "early_end", False):
        text = normalize(reason)
        return len(text) < 8 or "ELIM" in text
    if not _eliminated_at_banner(rk, ev.t_start, reason):
        return False
    return any(e.kind == "morte" and e.tiles >= 2 and e.t >= ev.t_start - LAST_DEATH_S for e in rk.events)


# (0.17.63) Grade: do plant deles à explosão passam 45 s (``PLANT_LEFT_S``), e a defesa só perde por ela ou eliminada. Nas lives de
# treino (29/12), os 9 rounds perdidos na defesa com explosão tiveram o relógio vermelho 45,0 ou 45,5 s antes do banner, como
# os nossos plants que explodiram; os outros 62 com verdade, de 0,5 a 43,5 s antes, e nos 62 morreram os 5
PLANT_EARLY_S = 5.0       # a folga: vale o plant a menos de 40 s do banner, sem nenhum perto dos 45 s ...
PLANT_LATE_S = 15.0       # ... nem até isto antes deles: o banner pode ter sido lido com atraso (no treino, nenhum de 46 a 100 s)
PLANT_WATCH = (3, 4)      # telas lidas logo antes do plant (``objective.LOOK_S``), com tantos quadros: ele não começou antes
WIPED_BY_PLANT = "plant deles"      # ``RoundKills.wiped_by``


def _wiped_after_plant(ev, records: list[dict], cand: list[Line]) -> bool:
    """(0.17.63) Grade: o round perdido na defesa pouco depois do plant deles não acabou com a explosão, que leva 45 s: foi o time
    eliminado, e com 4 mortes nossas lidas o 5º também morreu. O ícone do round no placar é o do objetivo, que não diz se
    o time morreu (``cause.wiped_out``), e o motivo do banner não foi lido (Weibo 31/10 Fortress round 6: o plant 2 s antes do banner,
    e a linha "... -> Kason.100T", miúda, sem nome em nenhuma tela).

    ``records``: os plants da ação do round (``ObjectiveTracker.records``); ``cand``: as linhas dele no feed (``_wiped_lines``). Não
    vale com o plant perto dos 45 s, nem com o que as telas podiam não ter visto começar, nem com o desativador nosso, nem com a
    ampulheta no placar ou um motivo de outro fim ("FAILED TO DISABLE THE DEFUSER"). É a última regra das mortes: a dos ícones, que
    diz a hora, vem antes."""
    from .objective import carried, ours

    rk, reason = ev.kills, getattr(ev, "reason_text", "") or ""
    if (len(rk.died) != len(NAMES) - 1 or getattr(ev, "result", None) != LOSS or for_decision(ev)[1] != DEF
            or "FAIL" in normalize(reason) or _team_loss(ev, reason)[1] is not None):
        return False
    near = [r for r in records if ev.t_start - r["t"] <= PLANT_LEFT_S + PLANT_LATE_S]
    if not near or any(ev.t_start - r["t"] > PLANT_LEFT_S - PLANT_EARLY_S or ours(r) or carried(r) for r in near):
        return False
    tiles, frames = PLANT_WATCH
    first = min(near, key=lambda r: r["t"])
    if sum(sum(q[0] < first["t"] for q in seen["quadros"]) >= frames for seen in first["telas"].values()) < tiles:
        return False
    rk.wiped, rk.wiped_by = [w for w in NAMES if w not in rk.died], WIPED_BY_PLANT
    rk.died.update(NAMES)
    _wiped_lines(rk, cand)
    return True


class _BannerLines:
    """As linhas do feed da grade para a ÚLTIMA-F: as notas de cada linha (``_line_scores``, com o 'YOU' do dono da
    tela) e o fundo de cada tela (a mediana da nota de cada nome como quem matou nas linhas da tela), calculados só
    quando algum round chega ao voto; e as horas das linhas que são mensagem do jogo."""

    def __init__(self, feed: list[Line], owners: dict[int, str], said: list[Line]):
        self.lines = sorted((ln for ln in feed if ln.seen >= MIN_OBS), key=lambda ln: ln.birth)
        self.births = [ln.birth for ln in self.lines]
        self.owners = owners
        self.said = sorted(m.birth for m in said)
        self._scores: dict[int, tuple] = {}
        self._base: dict[int, np.ndarray] = {}
        self._teams: tuple | None = None

    def teamkill(self, c: dict, inside: list[FeedEvent]) -> bool:
        """(0.17.57) A linha física ``c`` é fogo amigo pela cor (``_same_team``) ou pela rede (``_net_teamkill``)?"""
        if self._teams is None:
            self._teams = _net_index(self.lines), _apart_index(self.lines)
        net, apart = self._teams
        fe = FeedEvent(c["t"], "kill", c["who"], 1, len({ln.tile for ln in c["lines"]}), {}, lines=tuple(c["lines"]))
        return _same_team(fe, apart) or _net_teamkill(fe, inside, net, apart) is not None

    def scores(self, ln: Line) -> tuple:
        # as notas com 3 casas, como ficam gravadas na leitura (``Line.to_dict``): a análise e a refação votam
        # com os mesmos números
        if id(ln) not in self._scores:
            self._scores[id(ln)] = _line_scores(Line.from_dict(ln.to_dict()), self.owners.get(ln.tile))
        return self._scores[id(ln)]

    def base(self, tile: int) -> np.ndarray:
        if tile not in self._base:
            k = np.array([self.scores(ln)[2] for ln in self.lines if ln.tile == tile], dtype=np.float64)
            self._base[tile] = np.median(k, axis=0)
        return self._base[tile]

    def message_near(self, t: float) -> bool:
        i = bisect_left(self.said, t - ULTIMA_GAP_S)
        return i < len(self.said) and self.said[i] <= t + ULTIMA_GAP_S

    def physical(self, lo: float, hi: float) -> list[dict]:
        """As linhas físicas das linhas nascidas de ``lo`` a ``hi``: cada linha vai para a linha física (de outra
        tela) nascida na mesma posição a até ULTIMA_GAP_S da 1ª linha dela, a mais perto; senão começa uma."""
        out: list[dict] = []
        for ln in self.lines[bisect_left(self.births, lo):bisect_right(self.births, hi)]:
            pos = ln.obs[0].pos if ln.obs else None
            best = None
            for c in out:
                if c["pos"] == pos and abs(ln.birth - c["t"]) <= ULTIMA_GAP_S and ln.tile not in c["tiles"]:
                    if best is None or abs(ln.birth - c["t"]) < abs(ln.birth - best["t"]):
                        best = c
            if best is None:
                best = {"t": ln.birth, "pos": pos, "tiles": set(), "lines": []}
                out.append(best)
            best["tiles"].add(ln.tile)
            best["lines"].append(ln)
        return out


def _reads_victim(v: list[float], vok: list[float]) -> bool:
    """A tela lê nome nosso como vítima na linha (ULTIMA_VICTIM, palavra inteira em todas as observações)?"""
    i = int(np.argmax(v))
    s = sorted(v, reverse=True)
    return s[0] >= ULTIMA_VICTIM[0] and s[0] - s[1] >= ULTIMA_VICTIM[1] and vok[i] >= 1.0


def _banner_candidates(ev, rk: RoundKills, start: float, banner: _BannerLines, evs: list[FeedEvent]) -> list[dict]:
    """ÚLTIMA-F: as linhas físicas candidatas a última kill do round ``ev`` (ver ULTIMA_*), cada uma com o voto: "t"
    (nascimento), "tiles", "seen", "who" (o 1º da soma com fundo), "margin" (folga sobre o 2º), "leads" (telas com
    ele na frente), "why" (o 1º motivo que a barra, None se vale), "guards" (passa em tudo menos a folga) e
    "lines"."""
    tb = ev.t_start
    counted = {id(ln) for fe in rk.events for ln in fe.lines}
    out = []
    for c in banner.physical(start, tb + ULTIMA_LINE_S + ULTIMA_GAP_S):
        if not (tb - ULTIMA_LINE_S <= c["t"] <= tb + ULTIMA_LINE_S) or c["pos"] != 0:
            continue
        if len(c["tiles"]) < ULTIMA_TILES or max(ln.seen for ln in c["lines"]) < ULTIMA_SEEN:
            continue
        if any(id(ln) in counted for ln in c["lines"]) or banner.message_near(c["t"]):
            continue
        voters = [ln for ln in c["lines"] if ln.seen >= ULTIMA_SEEN]
        lift = np.array([np.array(banner.scores(ln)[2]) - banner.base(ln.tile) for ln in voters])
        total = lift.sum(axis=0)
        order = np.argsort(-total)
        who = NAMES[int(order[0])]
        margin = round(float(total[order[0]] - total[order[1]]), 6)      # sem o resto do ponto flutuante
        leads = int((lift.argmax(axis=1) == order[0]).sum())
        victim = sum(_reads_victim(*banner.scores(ln)[:2]) for ln in voters)
        why = []
        if leads < ULTIMA_LEAD_TILES:
            why.append("telas")
        if victim * 2 > len(voters):
            why.append("morte nossa")
        if not _alive_at(rk, who, c["t"]):
            why.append("já morto")
        if any(e.kind == "kill" and e.who == who and abs(e.t - c["t"]) <= ULTIMA_OWN_KILL_S for e in evs):
            why.append("kill perto")
        if not why and banner.teamkill({**c, "who": who}, [e for e in evs if start <= e.t <= tb + ULTIMA_LINE_S]):
            why.append("fogo amigo")
        out.append({"t": c["t"], "tiles": len(c["tiles"]), "seen": max(ln.seen for ln in c["lines"]), "who": who,
                    "margin": margin, "leads": leads, "guards": not why,
                    "why": "folga" if margin < ULTIMA_MARGIN else (why[0] if why else None), "lines": c["lines"]})
    return out


def _last_kills(ev, rk: RoundKills, start: float, banner: _BannerLines, evs: list[FeedEvent]) -> int:
    """ÚLTIMA-F: põe no round as kills das candidatas que valem (``_banner_candidates``), as de mais telas e mais
    vistas primeiro, no máximo ``ROUND_KILLS`` menos a soma (como ``FeedEvent.last``). Quantas pôs."""
    cands = sorted((c for c in _banner_candidates(ev, rk, start, banner, evs) if c["why"] is None),
                   key=lambda c: (-c["tiles"], -c["seen"]))
    added: list[FeedEvent] = []
    for c in cands:
        if sum(rk.kills.values()) >= ROUND_KILLS:
            break
        if any(e.who == c["who"] and abs(e.t - c["t"]) <= ULTIMA_OWN_KILL_S for e in added):
            continue
        order: dict[int, tuple[float, int]] = {}
        for ln in c["lines"]:
            key = (ln.birth, -ln.obs[0].pos) if ln.obs else (ln.birth, 0)
            order[ln.tile] = min(order.get(ln.tile, key), key)
        fe = FeedEvent(c["t"], "kill", c["who"], 1, c["tiles"], order, last=True, lines=tuple(c["lines"]))
        rk.events.append(fe)
        rk.kills[fe.who] = rk.kills.get(fe.who, 0) + 1
        added.append(fe)
    return len(added)


def _last_hint(ev, rk: RoundKills, start: float, banner: _BannerLines, evs: list[FeedEvent]) -> tuple | None:
    """O aviso (``RoundKills.last_hint``): a candidata do banner (``_banner_candidates``) que passa nas guardas com a
    maior folga, de ULTIMA_HINT_MARGIN para cima: (jogador, hora); None sem ela. Não mexe nos kills."""
    best = max((c for c in _banner_candidates(ev, rk, start, banner, evs)
                if c["guards"] and c["margin"] >= ULTIMA_HINT_MARGIN), key=lambda c: c["margin"], default=None)
    return None if best is None else (best["who"], best["t"])


def _team_eliminated(ev, reason: str) -> bool:
    """O motivo lido no banner do round perdido é "YOUR TEAM HAS BEEN ELIMINATED"? (0.17.63) Mesmo borrado
    (``banner.lost_by_elimination``), em qualquer leitura dele, se nenhuma é um "FAILED TO ...". O último round do mapa não tem
    placar depois dele, e o motivo é a única prova: no WC 6/14 Consulate round 12, "DUHTEAMHASEEELUNIANE" sobre um
    fundo branco, faltava a morte do Atom, nascida com o banner, e nada avisava."""
    if reason_side(reason) == LOSS:
        return True
    texts = [reason, *(getattr(d.reading, "reason_text", "") or "" for d in getattr(ev, "readings", ()))]
    return not any("FAIL" in normalize(t) for t in texts) and any(map(lost_by_elimination, texts))


def _team_loss(ev, reason: str) -> tuple[bool, bool | None, bool]:
    """Round perdido: (o motivo de eliminação lido no banner, a mira do placar, plant nosso que
    eles desativaram). O ícone do round na linha do tempo do placar (``cause.wiped_out``): com a
    mira, os 5 morreram; com a ampulheta, não; sem ele (ou com o losango), None: vale o que já
    valia, menos no plant nosso que eles desativaram (o round acaba na desativação, e uma morte
    junto com o banner não quer dizer time eliminado). Com "FAILED TO PROTECT THE DEFUSER" lido no
    banner, o ícone não é usado.

    (0.17.63) O motivo borrado também vale (``_team_eliminated``)."""
    from .objective import banner_objective

    cause, side = for_decision(ev)
    by_icon = None if banner_objective(ev) else wiped_out(ev.result, cause)
    if by_icon and "FAIL" in normalize(reason):
        # os outros motivos lidos no banner que não são eliminação ("FAILED TO DISARM A
        # BOMB": acabou o tempo; "FAILED TO DISABLE THE DEFUSER": o desativador deles
        # terminou) também valem mais que a mira: alguém estava vivo
        by_icon = None
    return _team_eliminated(ev, reason), by_icon, our_objective(ev.result, cause, side) == OUR_PLANT


def decide(maps, lines_: list[Line], objective: list[dict] | None = None, devices: list | None = None,
           slots: list | None = None, single: bool = False, prompts: list | None = None,
           their_tk: list[tuple[float, int]] | None = None, cards: list | None = None,
           presence: list | None = None, messages: list[int] | None = None,
           profiles: dict[int, int] | None = None, icons: dict | None = None,
           labeled: list[FeedEvent] | None = None, renames: list | None = None, joined: dict | None = None,
           lent: dict[int, list] | None = None, clock: list | None = None) -> None:
    """A decisão das kills, mortes, primeiro duelo e Objetivo de cada round (``_decide``). O round sem banner lido em que
    o feed mostra o fim (``_hidden_banners``) é decidido como se o banner fosse nessa hora, e depois volta a ser o
    round sem banner (o relatório não dá link para uma hora estimada)."""
    def run(maps_) -> None:
        moved: list[tuple] = []
        try:
            _decide(maps_, lines_, objective, devices, slots, single, prompts, their_tk, cards, presence, messages, profiles,
                    icons, labeled, renames, moved, joined, lent, clock)
        finally:
            for ev, t_start, t_end in moved:
                ev.t_start, ev.t_end, ev.placeholder = t_start, t_end, True

    run(maps)
    if not single:
        _from_redone(maps, lines_, run, presence)


# O original só dá lugar ao refeito se o feed dele foi lido na ação inteira: linhas nascidas em REDONE_TILES telas ou
# mais em cada pedaço de REDONE_STEP_S, do banner até o fim da preparação (QUIET_S). Sem isso (tela cheia, telas
# pequenas, trecho sem leitura), "nenhum duelo" pode ser só falta de leitura, e as kills do refeito não são as do round
REDONE_TILES = 2
REDONE_STEP_S = 30.0
REDONE_REST_S = 10.0     # o que sobra no começo da ação, mais curto que isso, entra no pedaço seguinte (``_action_read``)
REDONE_END_S = 12.0      # e, no fim do round, também nestes últimos segundos (as mensagens de quem saiu)


def _action_read(lines_, lo: float | None, t_end: float) -> bool:
    """O feed foi lido na ação inteira do round que vai de ``lo`` (o fim do anterior) ao banner em ``t_end``?

    ``lo`` None: o round acabou a menos de ``QUIET_S`` do banner do anterior (``_since_banner``) e não tem ação para ler. O
    outro time saiu do jogo na escolha de operador ou na preparação, e ninguém matou nem morreu nele. Nas 126 lives de
    treino a 1ª kill ou morte mais cedo veio 79,5 s depois do banner anterior, e o único round que acabou antes de
    ``QUIET_S`` (SSG 17/8 Kafe round 5, 37,5 s) foi abandonado e jogado de novo. Conta o tempo desde o banner do round
    anterior, e não o da janela do round, que também pode começar num round descartado, na tela de abertura ou no começo da
    gravação: aí a ação pode ter existido.

    O que sobra no começo da ação, com menos de ``REDONE_REST_S``, não é um pedaço à parte: nesses poucos segundos o normal é
    ninguém ter linha no feed ainda, e o round abandonado parecia não lido (DZ ACAD 7/13 Chalet round 9: sobravam 4 s)."""
    if lo is None:
        return True
    begin, hi = lo + QUIET_S, t_end
    spans = [(t_end - REDONE_END_S, t_end)]
    while not spans[1:] or hi > begin:
        cut = hi - REDONE_STEP_S if hi - REDONE_STEP_S - begin >= REDONE_REST_S else begin
        spans.append((cut - 5.0, hi))         # (a ação que mal começou: o fim da preparação também)
        hi = cut
    return all(len({ln.tile for ln in lines_ if a <= ln.birth <= b + 1.0}) >= REDONE_TILES for a, b in spans)


def _from_redone(maps, lines_, run, presence: list | None = None) -> None:
    """O round que acabou sem duelo nenhum nosso (nem kill, nem morte, nem Objetivo) e foi refeito no jogo recriado
    (``_redone_rounds``): as kills, as mortes, o primeiro duelo e o Objetivo são os do refeito, decididos (``run``) como
    se o banner dele fosse o do round. O W/L continua o do original (os dois são iguais).

    5F 5/25 Fortress round 7: os 5 adversários saíram do jogo ("X has left the game", de 1580 a 1584 s) e o "WON ROUND 7"
    de 1585 s é o da saída deles. O lobby veio em 1626 s, e o round foi jogado de novo no jogo novo (banner em 1902 s):
    o duelo do round é o de lá. O round que teve kill ou morte nossa foi jogado, e fica como está; o que ficou vazio por
    falta de leitura (``_action_read``) também.

    A não ser que o placar prove que o round foi jogado de novo (``RoundEvent.replayed``, ``rounds._reopened``): aí nada do
    original conta, nem a kill de antes de todos saírem ("se o round foi refeito, nada dele conta", o analista). Sem o feed do
    refeito lido, ficam as do original, com o aviso (``RoundKills.abandoned``).

    A morte (e o duelo) que só os ícones da barra deram, com o feed lido e sem uma linha, não é duelo (``only_left``): o
    ícone de quem sai do jogo também apaga nas outras telas, e a tela dele também perde a barra. No Tryout 5/7 Fortress
    round 8, o Spiritz sai em 1692 s, os outros em 1698 e o banner vem em 1707. Se o refeito não foi lido, elas ficam.

    Só quando a passada do feed leu o trecho do refeito (``presence``): as leituras de antes da 0.17.49 pulavam esse trecho
    e só têm as linhas que ainda estavam na tela depois do banner dele, as últimas do round. No mesmo 5F 5/25, lido na
    0.17.27, elas davam o primeiro duelo ao GMZ (o gabarito diz Atom), e o round ficava sem nada até a 0.17.48. (A leitura de
    antes da 0.17.15 não tem ``presence``: o que o original tem não sai por ela.)"""
    def empty(rk) -> bool:
        return rk is not None and not (rk.kills or rk.died or rk.events or rk.order_only or rk.icon_opening or rk.objective)

    def only_left(rk) -> bool:
        return (rk is not None and rk.died <= {w for w, _t in rk.icon_deaths}
                and not (rk.kills or rk.events or rk.order_only or rk.objective))

    def was_read(match, old, new) -> bool:
        start, end = redone_start(match, old, new) + QUIET_S, new.t_start
        return 2 * sum(b - a for a, b in _unread(presence, {int(t) for t, *_ in presence or ()}, start, end)) <= end - start

    # (o round sem ação para ler só vale com o trecho do refeito lido com certeza: sem ``presence`` não se sabe)
    since = _since_banner(maps) if presence else {}
    begin = {id(ev): None if since.get(id(ev), QUIET_S) < QUIET_S else lo for ev, lo, _ in round_windows(maps)}
    todo = []
    for n, i, k in _redone_rounds(maps):
        ev, again = maps[n].rounds[i], maps[n].discarded[k]
        if again.replayed and ev.kills is not None:
            ev.kills.abandoned = again.t_start              # (sai com as kills dele, se o refeito foi lido)
        left = again.replayed and presence or (only_left(ev.kills) and id(ev) in begin
                                               and _action_read(lines_, begin[id(ev)], ev.t_start))
        if left and was_read(maps[n], ev, again):
            todo.append((n, i, k))
    if not todo:
        return
    other = scratch_maps(maps)
    for n, i, k in todo:
        match = other[n]
        old, new = match.rounds[i], match.discarded[k]
        new.round_no, new.side, new.side_weak = old.round_no, old.side, old.side_weak
        # (o original fica entre os descartados: a janela do refeito começa depois dele, ou na tela de abertura do refeito)
        intro = redone_intro(match, old, new)
        if intro is not None:
            match.intro_times = {**match.intro_times, old.round_no: intro}
        match.rounds[i], match.discarded[k] = new, old
    run(other)
    for n, i, k in todo:
        new = other[n].rounds[i]
        if new.kills is not None and (maps[n].discarded[k].replayed and presence or not empty(new.kills)):
            new.kills.redone = new.t_start
            maps[n].rounds[i].kills = new.kills
            maps[n].rounds[i].early_end = new.early_end     # (o original acabou cedo pela saída deles)


def _decide(maps, lines_: list[Line], objective, devices, slots, single: bool, prompts, their_tk, cards, presence, messages,
            profiles, icons, labeled, renames, moved: list[tuple], joined: dict | None = None,
            lent: dict[int, list] | None = None, clock: list | None = None) -> None:
    """Põe ``ev.kills`` (RoundKills) em cada round com janela conhecida; com o que foi visto na
    barra de cima (``objective``, os plants de ``ObjectiveTracker``), os quadros com o aparelho
    de desativar (``devices``), o brilho do ícone do dono de cada tela (``slots``, que dá de quem
    é cada tela) e os quadros com o aviso "(F) DEFUSE" (``prompts``), também quem plantou ou
    desativou (``RoundKills.objective``). Com o nick do card da escolha de operador de cada tela
    (``cards``, ``donocard.CardWatcher``) e os trechos de cada tela (``presence``), o dono de cada
    tela é verificado em cada trecho da grade (``donocard.segment_owners``); sem eles (as leituras
    de antes da 0.17.15), como sempre.

    Nos primeiros ``QUIET_S`` segundos depois do fim do round anterior ninguém morre
    (escolha de operador e preparação; ``QUIET_INTRO_S`` depois da tela de abertura): uma linha
    que "nasce" ali é a do round anterior voltando à tela (no Liquid 03/11, a morte do GMZ e do
    Hotancold no fim do round 9 reapareceu 3 s depois do banner e virava o primeiro duelo do
    round 10) ou uma leitura falsa (M80 6/15 Consulate round 9: uma "kill do Atom" 45 s depois
    do banner do round 8; o primeiro duelo era a morte do GMZ, 2 minutos depois). Com o relógio do round
    das telas (``clock``, desde a 0.17.53), também não conta nada de antes da ação (``_action_start``).

    Round perdido com o motivo "YOUR TEAM HAS BEEN ELIMINATED" no banner, ou com a mira no ícone
    dele na linha do tempo do placar (``ev.cause``, de ``rounds.apply_causes``): os 5 morreram,
    mesmo os que o feed não mostrou (``RoundKills.wiped``). Numa live de uma tela só (``single``,
    o feed lido pelo OCR), sem o ícone lido, também o round perdido com a última morte nossa no
    banner (``_eliminated_at_banner``). Perdido com a ampulheta (o tempo acabou), ninguém é
    completado.

    Sem a barra de cima (``objective`` None: a live de uma tela só), o Objetivo vem só do placar
    (``_objective_by_icon``): ninguém, ou plant/desativação nossa sem saber de quem ("?").

    Fogo amigo: nosso matando nosso é a morte da vítima e nenhuma kill (``label``, ``_teamkills``,
    ``_net_teamkill``, ``feedocr.parse``), então, como 1ª linha do round, dá o OPD da vítima (a regra do
    analista).
    (0.17.63) Na grade, a linha lida como kill nossa em que a cor ou a rede diz que os dois são adversários é a morte de um deles
    (``RoundKills.foes``, que ``close_counts`` põe em ``theirs``), e a kill não volta por outra regra (``friendly``).
    Adversário matando adversário (``their_tk``: (nascimento, posição) das linhas de
    ``feedocr.their_teamkills``, só na live de uma tela só) não é kill nem morte nossa: o primeiro
    duelo continua a 1ª linha com um dos nossos, e o round em que ela veio antes de todas as nossas
    ganha o aviso (``RoundKills.their_teamkill``).

    As linhas que são mensagem do jogo (``messages``: índices em ``lines_``, de
    ``feedmsg.message_lines``; "X has found the bombs") não viram kill nem morte, mas continuam
    contando para saber o dono de cada tela (``you_owners``) e para calibrar os nomes: o nick
    aparece nelas como numa kill (no Shopify 6/4 Bank round 12, tirá-las daí trocava o dono de uma
    tela e o plant do Hotancold virava do GMZ).

    ``profiles`` (tela -> perfil de moldes, ``tile_profiles`` das "telas" lidas): a kill lida numa tela
    só vale pela mesma linha física nas telas de outro perfil (``events``, ``_line_support``), menos a
    de quem já morreu no round (o nome trocado: no Packer 6/5 Labs round 6, o "Atom.100T" lido como
    GMZ, 20 s depois da morte do GMZ) e as que passariam das 5 kills do time no round (``ROUND_KILLS``:
    a linha renascida de uma kill já contada, Tryout 5/5 Labs round 3).

    Na grade, o round ganho por eliminação que ainda precisa da última kill (``_needs_last_kill``)
    ganha a kill da linha nova nascida logo depois do banner (R4, ``_fresh_kills``) ou, sem ela, a da
    linha do banner pelo voto contra o fundo de cada tela (ÚLTIMA-F, ``_last_kills``); nenhuma das
    duas é o primeiro duelo. Se ainda faltar kill, a conta do round (CONTA-F, ``_fill_kills``) completa com as
    kills lidas numa tela só, que também não são o primeiro duelo. Só se nada disso (nem as regras de baixo) fechou as 5
    a cópia de uma kill já contada volta a contar (``_count_copies``).

    ``labeled`` (grade): os eventos da leitura com os nicks aprendidos (``feedalt.extra_events``). Eles só completam o
    round, depois de tudo o mais (``_add_extra``): nada do que esta leitura decidiu sai. ``renames`` (grade,
    ``feedalt.rename_events``): os eventos dela que trocam o nome de um evento desta (``_rename``). ``lent``
    (``lent_spans``): os trechos lidos em cada tela de régua herdada (``_owners_live``)."""
    owners = you_owners(lines_)
    calibrated = None if single else calibrate_names(lines_)
    feed = lines_
    if messages:
        drop = set(messages)
        keep = [j for j in range(len(lines_)) if j not in drop]
        feed = [lines_[j] for j in keep]
        calibrated = None if calibrated is None else [calibrated[j] for j in keep]
    # (0.17.58) a linha que uma tela fora da régua segue em duas fileiras é uma só, em qualquer conta
    if not single and (cut := _cut_lines(feed)):
        keep = [j for j in range(len(feed)) if j not in cut]
        feed = [feed[j] for j in keep]
        calibrated = None if calibrated is None else [calibrated[j] for j in keep]
    # (um índice de mensagem fora das linhas não vale, como no ``drop`` acima: os casos de
    # tests/objetivo_reais cortam as linhas e guardam as "mensagens" da leitura inteira)
    said = [lines_[j] for j in sorted(set(messages or ())) if 0 <= j < len(lines_)]
    evs = events(feed, owners=owners, calibrated=calibrated, grid=not single, wiped=not single,
                 profiles=None if single else profiles, messages=said)
    by_birth = {(ln.tile, round(ln.birth, 2)): ln for ln in feed}    # (F5) ``_add_extra``
    by_birth |= {_line_key(ln): ln for ln in feed}                   # (e com a fileira: ``_net_denies``)
    by_tile: dict[int, list[Line]] = {}                              # ``_rest_of``
    for ln in feed if not single else ():
        by_tile.setdefault(ln.tile, []).append(ln)
    if labeled:
        # (a leitura com os nicks aprendidos não tem a rede: vale a das mesmas linhas na leitura de sempre)
        same = {_line_key(ln): ln for ln in feed}
        known = _net_knows(feed)
        labeled = [fe for fe in labeled if fe.who not in known
                   or not _net_silent([same.get(_line_key(x)) for x in fe.lines or ()], owners)
                   or any(_two_ours(x, owners) for x in fe.lines)]
    # as kills que só valem para a conta do round (CONTA-F) ficam de fora de tudo o mais, também da ÚLTIMA-F
    needed = [fe for fe in evs if fe.needed_only]
    evs = [fe for fe in evs if not fe.needed_only]
    # (antes dos banners estimados, que não têm hora certa; sem a passada do Objetivo não se sabe se teve plant)
    since = {} if single or objective is None else _since_banner(maps)
    guessed = set()
    for ev, t, unseen in _hidden_banners(maps, evs, _read_presence(presence, lent or {}), set(profiles or ())):
        guessed |= {id(ev)} if unseen else set()
        moved.append((ev, ev.t_start, ev.t_end))
        ev.t_start, ev.t_end, ev.placeholder = t, t, False
    hidden = {id(ev) for ev, _, _ in moved}
    missing = _start_missing(maps)
    windows = _windows(maps)
    late = {} if single else _late_events(evs, windows)
    fresh = {} if single else _fresh_late_events(evs, windows)
    back = {} if single else _back_events(evs, windows, _read_presence(presence, lent or {}), {ln.tile for ln in feed})
    solo = [] if single else sorted(_solo_lines(feed, owners) + _swapped_halves(feed), key=lambda x: (x[0].birth, x[0].tile))
    spans = _tile_spans(presence) if solo else {}
    joint = [] if single else _joint_reads(feed, presence)
    pushed = [] if single else _pushed_reads(feed)
    banner = None if single else _BannerLines(feed, owners, said)
    halves = _joined_halves(lines_, joined, set(messages or ()), presence) if joined and not single else []
    twice = _pushed_halves(lines_, joined, set(messages or ())) if joined and not single else []
    dying = _joined_halves(lines_, joined, set(messages or ()), presence, dead=True) if joined and not single else []
    side_index = None
    apart_index = None
    net_index = None
    for ev, lo, hi, quiet in windows:
        if single:
            hi = max(hi, ev.t_start + END_PAD_SINGLE_S)
        rk = RoundKills(start_missing=id(ev) in missing, end_unseen=id(ev) in guessed)
        start = max(lo + quiet, _action_start(clock, lo, ev.t_start))
        ev.early_end = since.get(id(ev), EARLY_END_S) < EARLY_END_S and not any(
            start <= rec["t"] <= ev.t_start + LAST_DEATH_S for rec in objective or ())
        inside = [fe for fe in evs if start <= fe.t < hi]
        friendly: list[FeedEvent] = []
        foes: list[FeedEvent] = []                  # (0.17.57) o fogo amigo deles que a rede vê (e, 0.17.63, a cor)
        if single:
            inside = [fe for fe in inside if not _marker(fe, inside)]
        if dying:
            won = (getattr(ev, "fixed_from", None) or getattr(ev, "result", None)) == WIN
            inside = sorted(inside + _joined_deaths([h for h in dying if start <= h[0] < hi], inside, won, feed),
                            key=lambda e: (e.t, e.kind, e.who))
        weak: list[FeedEvent] = []
        again: list[FeedEvent] = []                 # (0.17.65) a morte do nosso fogo amigo achada de novo (``_woven``)
        need = [fe for fe in needed if start <= fe.t < hi]
        reborn: list[FeedEvent] = []
        for fe in inside:
            if any(fe is e for e in again):
                continue
            if fe.reborn or fe.copies:
                reborn.append(fe)
                if fe.reborn:
                    continue                # o evento inteiro é cópia
            if fe.order_only:
                rk.order_only.append(fe)
                continue
            if fe.wiped_only:
                weak.append(fe)
                continue
            if fe.by_line and fe.who in rk.died:
                continue
            if (fe.kind == "kill" and fe.who in rk.died and fe.lines
                    and all(getattr(x, "net_only", False) for x in fe.lines) and not _over_death(fe, rk)):
                # a kill que só a rede leu, de quem já morreu no round (vs JJ 12/9 Villa round 6: a
                # linha de 1336,5 lida "Hotancold" 0,71 pela rede, com ele morto desde 1294,5). (0.17.65) Menos a que as telas
                # mostram em cima da linha da morte dele (``_over_death``): ele matou antes de morrer
                continue
            if fe.kind == "kill" and fe.who in rk.died and fe.lines and all(getattr(x, "net_only", False) for x in fe.lines):
                _unteach(fe.lines)
            if fe.kind == "kill" and fe.lines:
                # a linha com as duas caixinhas da mesma cor (o lado pela cor perto de 0, em SAME_TEAM_TILES telas ou
                # mais) não é kill nossa: é fogo amigo nosso ou o adversário matando o adversário (DZ Acad 6/11 Bank
                # round 6: "Atom.100T -> Spiritz.100T", lado -0,02, 0,05 e -0,01, lida como kill do Atom)
                if apart_index is None:
                    apart_index = _apart_index(feed)
                if _same_team(fe, apart_index):
                    friendly.append(fe)
                    if net_index is None:
                        net_index = _net_index(feed)
                    if _foe_died(fe, inside, net_index, True):
                        foes.append(fe)
                    continue
                # (0.17.57) nem a que a rede das telas dela diz que é fogo amigo: a nossa é a morte da vítima
                if not single:
                    if net_index is None:
                        net_index = _net_index(feed)
                    shot = _net_teamkill(fe, inside, net_index, apart_index)
                    if shot is not None:
                        friendly.append(fe)
                        victim, hit = shot
                        if victim is None:
                            foes.append(fe)
                        same = [e for e in inside if e.kind == "morte" and e.who == victim and e.lines
                                and all(any(x is ln for ln in hit) for x in e.lines)]
                        if same:
                            _unteach(hit)
                            again += same
                        if victim is not None and victim not in rk.died and not any(
                                e.kind == "morte" and e.who == victim and not (e.order_only or e.wiped_only)
                                and not any(e is x for x in again) for e in inside):
                            rk.events.append(FeedEvent(min(ln.birth for ln in hit), "morte", victim, 1, len({ln.tile for ln in hit}),
                                                       {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in reversed(hit)},
                                                       lines=tuple(hit)))
                            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
                            rk.died.add(victim)
                        continue
                    # (0.17.63) nem a que quase todas as telas dão com a cor do mesmo time, se a rede também diz que é deles
                    if _all_but_one(fe, apart_index) and _foe_died(fe, inside, net_index, True):
                        friendly.append(fe)
                        foes.append(fe)
                        continue
            rk.events.append(fe)
            if fe.kind == "kill":
                rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
            else:
                rk.died.add(fe.who)
        after = [fe for found in (late, fresh, back) for fe in found.get(id(ev), []) if fe.kind == "kill" and fe.lines]
        if after and not single:
            # (0.17.57) nem a que nasce logo depois do banner: o fogo amigo deles que acaba o round
            if apart_index is None:
                apart_index = _apart_index(feed)
            if net_index is None:
                net_index = _net_index(feed)
            for fe in after:
                same = _same_team(fe, apart_index)
                nearly = not same and _all_but_one(fe, apart_index)
                died = _foe_died(fe, inside + after, net_index, same or nearly)
                if same or nearly and died or _net_teamkill(fe, inside + after, net_index, apart_index) is not None:
                    friendly.append(fe)
                    if died:
                        foes.append(fe)
        if friendly:
            # (0.17.57) a linha do fogo amigo achada de novo numa tela não completa a conta do round ganho (CONTA-F, as cópias)
            need, reborn = ([fe for fe in group if not _of_teamkill(fe, friendly, feed)] for group in (need, reborn))
        if id(ev) in late:
            # a linha achada de novo depois do banner (LATE_S): conta aqui, se não é a mesma de um evento
            # do round (o mesmo rótulo nos REBORN_S antes)
            for fe in late[id(ev)]:
                if any(fe is e for e in friendly):
                    continue
                if any(e.kind == fe.kind and e.who == fe.who and 0 <= fe.t - e.t <= REBORN_S for e in rk.events):
                    continue
                rk.events.append(replace(fe, late=True))
                if fe.kind == "kill":
                    rk.kills[fe.who] = rk.kills.get(fe.who, 0) + fe.count
                else:
                    rk.died.add(fe.who)
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        lined = [fe for fe in rk.events if fe.by_line and fe.kind == "kill"]
        if lined and sum(rk.kills.values()) > ROUND_KILLS:
            # as kills pela linha passariam das 5 do round: na dúvida, não contam (no Tryout 5/5
            # Labs round 3, a linha "Atom.100T -> LifEfac" renascida 2,5 s depois numa tela era a
            # mesma kill já contada)
            for fe in lined:
                rk.events.remove(fe)
                rk.kills[fe.who] -= fe.count
                if not rk.kills[fe.who]:
                    del rk.kills[fe.who]
        if sum(rk.kills.values()) > ROUND_KILLS:
            # (R5, CONTA-6) ainda mais de 5 kills do time (impossível: são 5 adversários): saem as kills mais fracas,
            # das lidas em até OVER_TILES telas (menos telas, menos linhas, a linha vista menos vezes), até voltar a 5.
            # A kill a mais vem da linha velha vista de novo numa tela (WC 5/22 Clubhouse round 11: a 2ª kill do
            # Spiritz de 3407 achada de novo na tela 5 em 3411,0) ou atrasada noutra (Fortress round 9: a do Atom de
            # 9328 nas telas 5 e 2 em 9331)
            # Na live de uma tela só toda kill é lida numa tela, e sairia uma verdadeira antes de o TAB decidir (CAG
            # 12/4 Villa round 1: 6 kills lidas, saía a 1ª, do Kason, e a repetida era a do Spiritz): lá só sai a
            # linha velha achada de novo (``_found_above``)
            # No empate sai a cópia (a kill do mesmo jogador até REBORN_S depois de outra) e, sem cópia, a mais tarde;
            # a 1ª linha do round, lida em 2 telas, não sai: é ela que dá o OPK
            lead = rk.first_event()
            weak_k = sorted((fe for fe in rk.events if fe.kind == "kill" and not fe.order_only and fe.tiles <= OVER_TILES
                             and (fe is not lead or fe.tiles < 2) and (not single or _found_above(fe, rk.events))),
                            key=lambda e: (e.tiles, len(e.lines), max((m.seen for m in e.lines), default=0),
                                           not _is_copy(e, rk.events), -e.t))
            for fe in weak_k:
                if sum(rk.kills.values()) <= ROUND_KILLS:
                    break
                if sum(rk.kills.values()) - fe.count < ROUND_KILLS:
                    continue
                rk.events.remove(fe)
                rk.kills[fe.who] -= fe.count
                if not rk.kills[fe.who]:
                    del rk.kills[fe.who]
        reason = getattr(ev, "reason_text", "") or ""
        loss = _team_loss(ev, reason) if getattr(ev, "result", None) == LOSS else None
        if weak and loss is not None and (loss[0] or loss[1]):
            # time eliminado: a morte fraca numa tela só (WIPED_VICTIM) dá a hora da morte de quem
            # o feed não mostrou morrendo de outro jeito (a 1ª dele no round). (0.17.63) Menos a que as outras telas mostram como a morte
            # de outro dos nossos (``_same_line``): numa tela a trilha passou de uma morte para a outra, e a hora é a da 1ª
            added = False
            dead = [e for e in rk.events if e.kind == "morte"]
            for who in NAMES:
                mine = [fe for fe in weak if fe.who == who and not any(_same_line(ln, e) for ln in fe.lines for e in dead)]
                if mine and who not in rk.died:
                    rk.events.append(min(mine, key=lambda e: e.t))
                    rk.died.add(who)
                    added = True
            if added:
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        first = rk.first_event()
        if first is not None and first.order_only:
            # a linha que só ordenava virou o primeiro duelo: a kill ou a morte dela aconteceu
            # (nas lives de junho, nos 8 rounds em que ela faltava na contagem, esse primeiro duelo
            # é o do gabarito)
            if first.kind == "kill":
                # é a 1ª linha do round: as outras kills dele são linhas depois dela
                rk.kills[first.who] = rk.kills.get(first.who, 0) + 1
            else:
                rk.died.add(first.who)
        # (0.17.57) a cópia que outra tela mostra como linha nova não é cópia: volta antes das regras que procuram a que falta
        real = [fe for fe in reborn if fe.reborn and _beside(fe, feed, owners)]
        if real and _count_copies(ev, rk, real, rk.events):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            reborn = [fe for fe in reborn if not any(fe is x for x in real)]
        # (0.17.60) o fim de uma linha já contada (``_rest_of``) é ela mesma, provado pela hora em que some: não volta nem no round que
        # só fecharia com ela (``_count_copies``). Ali falta outra kill, e o round sai com a conta aberta
        reborn = _not_ended(reborn, rk)
        before = list(rk.events)
        new = [fe for fe in fresh.get(id(ev), []) if not any(fe is e for e in friendly)]
        edge = [fe for fe in new if fe.t <= ev.t_start + EDGE_S and fe.tiles >= EDGE_TILES]
        if edge and _fresh_kills(rk, edge):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        opener = first if first is not None and first.order_only else None
        if solo and _net_solo(ev, rk, [x for x in solo if start <= x[3].birth <= ev.t_start + EDGE_S], feed,
                              owners, opener, friendly, spans):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        # (na live de uma tela só não há TRADE_TILES telas: nem procura)
        if not single and any(e.kind == "morte" for e in rk.events):
            if apart_index is None:
                apart_index = _apart_index(feed)
            if _trade_kills(rk, feed, start, apart_index, owners, opener, friendly):
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        mine = [x for x in joint if start <= min(ln.birth for ln in x[2]) <= ev.t_start + EDGE_S]
        mine = _all_tiles(mine, feed, start, ev.t_start + EDGE_S)
        if mine:
            if apart_index is None:
                apart_index = _apart_index(feed)
            if _net_joint(ev, rk, mine, feed, apart_index, owners, opener, friendly):
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        if banner is not None and _needs_last_kill(ev, rk):
            # a última kill do round ganho por eliminação: a linha nova logo depois do banner (R4, LATE_NEW_S) ou,
            # sem ela, a linha do banner pelo voto com fundo (ÚLTIMA-F); nenhuma das duas é o primeiro duelo
            if _fresh_kills(rk, new) or _last_kills(ev, rk, start, banner, evs):
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            elif sum(rk.kills.values()) == ROUND_KILLS - 1:
                rk.last_hint = _last_hint(ev, rk, start, banner, evs)
        if banner is not None and _short_last(ev, rk, banner):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            if sum(rk.kills.values()) >= ROUND_KILLS:
                rk.last_hint = None
        mine = [x for x in pushed if start <= min(ln.birth for ln in x[2]) <= ev.t_start + EDGE_S]
        if mine:
            if apart_index is None:
                apart_index = _apart_index(feed)
            if _net_joint(ev, rk, mine, feed, apart_index, owners, opener, friendly, pushed=True):
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
                if sum(rk.kills.values()) >= ROUND_KILLS:
                    rk.last_hint = None
        if need and apart_index is None:
            apart_index = _apart_index(feed)
        waiting = _extra(reborn) if reborn and _reborn_needed(ev, rk, _extra(reborn)) else 0
        if need and _fill_kills(ev, rk, need, feed, opener, apart_index, owners, waiting, by_tile):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            if sum(rk.kills.values()) >= ROUND_KILLS:
                rk.last_hint = None
        if renames and _rename(rk, [x for x in renames if start <= x[0].t < hi]):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        extra = [fe for fe in labeled or () if start <= fe.t < hi and not (
            fe.kind == "kill" and friendly and _of_teamkill(fe, friendly, feed))]
        if any(fe.kind == "kill" and fe.lines for fe in extra):
            # (0.17.63) a kill dela também não vale na linha da nossa morte, nem na de dois do mesmo time
            if apart_index is None:
                apart_index = _apart_index(feed)
            if net_index is None:
                net_index = _net_index(feed)
            extra, refused = _own_extra(extra, rk, apart_index, by_birth, reborn)
            friendly += refused
            foes += [fe for fe in refused if _foe_died(fe, inside, net_index, _same_team(fe, apart_index))]
        if extra and _add_extra(rk, extra, by_birth, opener, by_tile):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        if halves and _joined_kills(rk, [h for h in halves if start <= h[0] < hi], feed, opener, friendly):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            if sum(rk.kills.values()) >= ROUND_KILLS:
                rk.last_hint = None
        if twice and _pushed_kills(rk, [h for h in twice if start <= h[0] < hi], opener, friendly):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            if sum(rk.kills.values()) >= ROUND_KILLS:
                rk.last_hint = None
        if not single and 0 < sum(rk.kills.values()) < ROUND_KILLS:
            if apart_index is None:
                apart_index = _apart_index(feed)
            if _stacked_kills(rk, feed, start, ev.t_start + EDGE_S, apart_index, owners, opener, friendly):
                rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
                if sum(rk.kills.values()) >= ROUND_KILLS:
                    rk.last_hint = None
        # (0.17.60) as da volta das telas (a hora delas é estimada) também: antes, a linha de verdade que outra regra acha não entrava
        # mais no lugar da estimada, ou entrava ao lado dela (``_add_extra`` só olha EXTRA_GAP_S em volta)
        if id(ev) in back and _add_back(ev, rk, back[id(ev)], (*friendly, *((opener,) if opener is not None else ()), *(
                fe for fe in inside if not (fe.order_only or fe.wiped_only or fe.needed_only)))):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        # (0.17.57) as cópias, só depois de todas as regras que acham a linha de verdade (e que também provam o fim de outras linhas)
        reborn = _not_ended(reborn, rk)
        if reborn and _count_copies(ev, rk, reborn, before):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            if sum(rk.kills.values()) >= ROUND_KILLS:
                rk.last_hint = None
        # o lado pela cor da kill da CONTA-F e da morte extra (elas só são o 1º duelo com a cor confirmando)
        for i, e in enumerate(rk.events):
            if _by_color(e) and e.side is None:
                if side_index is None:
                    side_index = _side_index(feed)
                rk.events[i] = replace(e, side=_event_side(e, side_index))
        if banner is not None and _short_deaths(rk, ev.t_start, banner):
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        # (a hora com 2 casas, como a refação lê do ``leituras.json.gz``: a análise e a refação
        # comparam igual, também no empate com a 1ª linha nossa)
        # (a linha de uma kill nossa contada não é também a morte de um deles, e a mesma linha lida com dois nomes é uma morte só)
        used = [e for e in rk.events if e.kind == "kill" and e.lines]
        died: list[tuple[float, int]] = []
        for fe in foes:
            if not any(_on_row(ln, e) for ln in fe.lines for e in used):
                used.append(fe)
                died.append(_order_key(fe))
        theirs = sorted([(round(b, 2), -pos, b) for b, pos in their_tk or () if start <= b < hi]
                        + [(round(b, 2), above, b) for b, above in died])
        if theirs and (first is None or theirs[0][:2] < _rounded_key(_order_key(first))):
            rk.their_teamkill = theirs[0][2]
        rk.foes = sorted(round(b, 2) for b, _above in died)
        if loss is not None:
            by_reason, by_icon, defused_by_them = loss
            if by_reason or by_icon or (
                    by_icon is None and single and not defused_by_them and id(ev) not in hidden
                    and _eliminated_at_banner(rk, ev.t_start, reason)) or (
                    by_icon is None and not single and not defused_by_them and id(ev) not in hidden and _wiped_at_banner(
                        ev, rk, reason, any(start <= rec["t"] <= ev.t_start + LAST_DEATH_S for rec in objective or ()))):
                rk.wiped = sorted(set(NAMES) - rk.died, key=NAMES.index)
                if by_icon and not by_reason:
                    rk.wiped_by = "ícone do placar"
                rk.died.update(NAMES)
                if not single and rk.wiped:
                    _wiped_lines(rk, [ln for ln in feed if start <= ln.birth < hi])
        ev.kills = rk
    if objective is not None:
        from .donocard import segments_now
        from .objective import LOOK_S, decide as decide_objective, name_planters

        plants: list = []         # os plants nossos vistos na barra de cima
        icon_order: dict = {}
        whose = _owners_live(owners, presence, lent or {})
        tile_owners = decide_objective(maps, objective, whose, NAMES, devices, slots, prompts,
                                       cards=cards, presence=presence, plants=plants,
                                       geometry=(icons or {}).get("geometria"))
        if icons and icons.get("quadros") and not single:
            # os 10 ícones da barra (0.17.39 em diante): mortes nossas que faltam e o primeiro duelo (depois do
            # Objetivo: ele continua o de antes)
            icon_order = _icon_rules(windows, icons, tile_owners or whose,
                                     maps=[next(i for i, m in enumerate(maps) if ev in m.rounds) for ev, *_ in windows],
                                     feed=feed)
            for ev, *_ in windows:
                ours = icon_order[id(ev)][2] if id(ev) in icon_order else []
                ev.kills.bar = dict(tile_owners or whose), [(d.t, dict(d.slots), sorted(near)) for d, near in ours]
        if not single:
            bars = {id(p.ev): _bar_order(*icon_order[id(p.ev)],
                                         segments_now(presence, p.rec["t"] - LOOK_S, p.rec["t"] + LOOK_S), tile_owners)
                    for p in plants if id(p.ev) in icon_order}
            name_planters(plants, prompts, bars, (icons or {}).get("geometria"), NAMES)
            for ev, lo, hi, quiet in windows:
                if id(ev) not in hidden:
                    _wiped_after_plant(ev, [rec for rec in objective if lo + quiet <= rec["t"] <= ev.t_start + LAST_DEATH_S],
                                       [ln for ln in feed if lo + quiet <= ln.birth < hi])
    else:
        _objective_by_icon(maps, single)
    _mark_unseen(maps, windows, hidden, _read_presence(presence, lent or {}), set(profiles or ()))
    for ev, *_ in windows:
        ev.kills.not_read = _not_read(ev, [], ev.t_start)     # (com os trechos sem leitura, em ``close_counts``)


def _mark_unseen(maps, windows: list[tuple], hidden: set[int], presence: list | None, tiles: set[int]) -> None:
    """O round 1 de banner não visto (``_hidden_banners``) e o seguinte, quando as telas também sumiram antes da primeira linha:
    no 1, que não tem o começo conhecido, a linha já podia estar lá quando elas voltaram, e o primeiro duelo ser outro
    (``start_cut``); no 2, com a ação a partir de ACTION_AFTER_S da abertura, pode faltar kill (``part_unseen``). A tela única não
    grava quando estava à vista: o 2 fica na dúvida, como o 1."""
    spans = {id(ev): (lo, hi, quiet) for ev, lo, hi, quiet in windows}
    for match in maps:
        if len(match.rounds) < 2 or id(match.rounds[0]) not in hidden or any(id(ev) not in spans for ev in match.rounds[:2]):
            continue
        one, two = (ev.kills for ev in match.rounds[:2])
        lo, _, quiet = spans[id(match.rounds[0])]
        first = one.first_event()
        if first is not None and any(a < first.t <= b + AGAINST_LIFE_S for a, b in _unread(presence, tiles, lo + quiet, first.t)):
            one.start_cut, one.icon_opening = True, None
        lo, hi, quiet = spans[id(match.rounds[1])]
        start = max(lo + quiet, match.intro_times.get(match.rounds[1].round_no, 0.0) + ACTION_AFTER_S)
        if not presence or not tiles or any(b - a >= AGAINST_LIFE_S for a, b in _unread(presence, tiles, start, hi - END_PAD_S)):
            two.part_unseen = two.start_cut = True
            two.icon_opening = None


LEFT_S = 180.0            # quem sai do jogo ("X has left the game") até 3 min antes do banner saiu com o round valendo ...
LEFT_END_S = 5.0          # ... e não no fim dele
LEFT_MANY = 2             # mais saídas que isso no round: a partida acabou ou foi recriada
LEFT_ALIVE_S = 2.0        # o ícone que apaga a até isto antes da mensagem da saída apagou com ela (``_left_alive``)


def apply_left(maps, left: list) -> int:
    """Quem saiu do jogo com o round valendo morreu nele (``feedalt.who_left``: [[hora, nome nosso ou None, nota]]): o jogo
    tira o operador dele do round. Não vale para quem aparece no feed depois de sair (voltou, ou era outro), nem quando
    dois nossos ou mais que LEFT_MANY jogadores saem no round. Não é o primeiro duelo. Quantas mortes entraram.

    Regra do analista (22/12): quem sai conta como morto, "EXCETO se for o último round da partida": com ele quase ganho,
    os jogadores já vão embora, e quem estava vivo quando saiu continua vivo. O último é o último da lista, com ou sem
    banner lido: a partida segue depois de um round se há outro depois dele. Saída antes de um round descartado (remake)
    também não conta: o round de agora começou depois dela. No último round, a morte que o feed não mostra, dada só pelo fim
    do round (``RoundKills.wiped``) ou pelos ícones que apagam quando ele sai (LEFT_ALIVE_S), também sai (``_left_alive``).

    Packer 5/24 Bank round 8 (Spiritz) e SSG 5/21 Labs round 3 (Hotancold): o gabarito dá a morte, e o feed não tem a linha
    dela; no Chalet round 8 de wN6CZq-fLIc o time foi eliminado com 4 mortes no feed e o GMZ, que tinha saído."""
    added = 0
    for match in maps:
        # o fim dos outros rounds e dos descartados: a saída antes dele é do outro round, ou da partida recriada
        ends = [ev.t_end for ev in [*match.rounds, *ended_rounds(match)] if not ev.placeholder]
        for ev in match.rounds[:-1]:                     # (o último round da partida: quem sai continua vivo)
            rk = ev.kills
            if rk is None or ev.placeholder or rk.redone is not None:       # (refeito: quem saiu saiu do original)
                continue
            lo = max([ev.t_start - LEFT_S, *(t for t in ends if t < ev.t_start)])
            gone = [(t, who) for t, who, *_ in left or () if lo <= t <= ev.t_start - LEFT_END_S]
            ours = {who: t for t, who in reversed(gone) if who in NAMES}
            if len(ours) != 1 or len(gone) > LEFT_MANY:
                continue
            (who, t), = ours.items()
            # (0.17.63) a morte que só o fim do round dá (``wiped``) é a dele, e a hora é a da saída
            if who in rk.died and who not in rk.wiped or any(e.who == who and e.t > t for e in rk.events):
                continue
            rk.died.add(who)
            rk.wiped = [w for w in rk.wiped if w != who]
            rk.events.append(FeedEvent(t, "morte", who, 1, 1, {}, last=True))
            rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
            added += 1
        if match.rounds:
            _left_alive(match.rounds[-1], left, ends)
    return added


def _left_alive(ev, left: list, ends: list[float]) -> None:
    """O último round da partida: quem saiu do jogo vivo continua vivo (``apply_left``). O feed não mostra a morte dele, e o
    round acabou com a saída, ou sem ele: a morte só pelo fim do round (time eliminado: ``wiped``) ou pelos ícones, na
    hora da saída, não aconteceu. Com os ícones apagando mais de LEFT_ALIVE_S antes da saída, ele morreu e depois saiu."""
    rk = ev.kills
    if rk is None or ev.placeholder or rk.redone is not None:
        return
    lo = max([ev.t_start - LEFT_S, *(t for t in ends if t < ev.t_start)])
    for t, who, *_ in left or ():
        if who not in rk.died or not lo <= t <= ev.t_start + LAST_DEATH_S:
            continue
        if any(e.kind == "morte" and e.who == who for e in rk.events + rk.order_only):
            continue
        icons = [x for w, x in rk.icon_deaths if w == who]
        if (who in rk.wiped or icons) and all(x >= t - LEFT_ALIVE_S for x in icons):
            rk.died.discard(who)
            rk.wiped = [w for w in rk.wiped if w != who]
            rk.icon_deaths = [x for x in rk.icon_deaths if x[0] != who]


UNREAD_S = 3.0            # o feed sem tela lida por tanto tempo no round: uma linha inteira (5,5 s) pode ter passado
PLANT_LEFT_S = 45.0       # do plant à explosão: o que foi plantado antes disso já acabou o round


def lent_spans(telas: list[dict] | None) -> dict[int, list]:
    """Tela de régua herdada (``KillFeedSearch._inherit``) -> os trechos da live que foram lidos nela ("regua_trechos" das
    "telas"). Fora deles ela estava na grade, mas nada foi lido, e não se sabe de quem ela é."""
    return {int(t["tela"]): t.get("regua_trechos") or [] for t in telas or () if t.get("regua_herdada")}


def _read_presence(presence: list | None, lent: dict[int, list]) -> list:
    """Os trechos de cada tela (``presence``), com a de régua herdada só nos que foram lidos nela (``lent``: tela -> trechos)."""
    return [r for r in presence or () if int(r[0]) not in lent] + [[i, a, b] for i, spans in lent.items() for a, b in spans]


def _owners_live(owners: dict[int, str], presence: list | None, lent: dict[int, list]) -> dict[int, str]:
    """O dono de cada tela para o que se vê na barra de cima (o Objetivo e os ícones), que é olhada na live toda, também sem
    régua: a tela de régua herdada só entra se foi lida o tempo todo (``lent``). O dono dela é provado trecho por trecho
    (``regua``), e fora deles a mesma posição da grade pode ser de outro jogador: o plant seria do dono errado."""
    def always(tile: int) -> bool:
        read = [[tile, a, b] for a, b in lent[tile]]
        return bool(read) and not any(_unread(read, {tile}, float(a), float(b)) for t, a, b in presence or () if int(t) == tile)

    return {tile: who for tile, who in owners.items() if tile not in lent or always(tile)}


def _unread(presence: list | None, tiles: set[int], start: float, end: float) -> list[tuple[float, float]]:
    """Os trechos de ``start`` a ``end`` em que nenhuma das telas ``tiles`` (as com o feed medido) foi lida por UNREAD_S
    ou mais (``presence``: [tela, início, fim])."""
    if not presence or not tiles:
        return []                       # (leitura de antes da 0.17.15: não dá para saber)
    out, at = [], start
    for a, b in sorted((float(a), float(b)) for t, a, b in presence if int(t) in tiles):
        if b <= at:
            continue
        if a >= end:
            break
        if a - at >= UNREAD_S:
            out.append((at, a))
        at = max(at, b)
    if end - at >= UNREAD_S:
        out.append((at, end))
    return out


def _nothing_ours(rk: RoundKills) -> bool:
    """Nenhuma kill nem morte nossa lida no round, nem no feed nem nos ícones. (As do time eliminado, que o banner ou o
    placar dão, não foram lidas.)"""
    return not (any(rk.kills.values()) or rk.events or rk.order_only or rk.icon_deaths or rk.icon_seen or rk.icon_opening)


def _not_read(ev, unread: list[tuple[float, float]], end: float) -> bool:
    """As kills do round são "?", e não 0? Nada nosso foi lido nele, e uma parte da ação não foi lida: o começo do round não
    está no vídeo (``RoundKills.start_missing``) ou o feed ficou sem tela lida (``unread``) por uma linha inteira ou mais
    (AGAINST_LIFE_S). SSG 17/8 Kafe round 5: o jogo foi recriado, a leitura de então pulou o round jogado de novo inteiro, e
    ele saía com 0 para todos.

    O tamanho do trecho não importa: o primeiro duelo já é uma kill ou uma morte nossa, e round jogado sem nenhuma não
    existe. Com o feed todo lido, só é 0 mesmo no que acabou sem duelo porque o adversário saiu do jogo (5F 5/25 Fortress
    round 7 e SSG 8/30 Villa round 7), e aí não há bomba nem tempo esgotado: no round que acabou por um deles, as linhas
    passaram sem ser reconhecidas (Tryout 5/7 Kafe round 1: a morte do GMZ e o plant do Spiritz; os outros 545 do treino
    têm alguma linha nossa).

    Só conta o trecho até HOLE_FIRST_S antes do banner (``end``), onde vem a nossa primeira linha: o round 1 não tem o
    começo conhecido, e a janela dele pega também a espera pelos jogadores."""
    if ev.kills.end_unseen or ev.kills.part_unseen:
        return True
    if not _nothing_ours(ev.kills):
        return False
    return (ev.kills.start_missing or for_decision(ev)[0] in (OBJECTIVE, TIME)
            or any(min(b, end) - max(a, end - HOLE_FIRST_S) >= AGAINST_LIFE_S for a, b in unread))


ELSEWHERE_S = 15.0        # quadro inteiro sem a barra de cima do jogo por tanto tempo: a live mostrava outra coisa
ELSEWHERE_SHARE = 0.8     # ... em pelo menos isso do trecho sem leitura
ELSEWHERE_BAR = 0.1       # ... com a barra em menos que isso dos quadros (a de um jogo de verdade é achada em uns 70%)


def _elsewhere(kills: dict, unread: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Os trechos de ``unread`` em que a live mostrava outra coisa, e não o jogo: a grade sumiu, o quadro inteiro virou uma
    tela só por ELSEWHERE_S seguidos ou mais, e a barra de cima do jogo (o placar com os 10 ícones) não apareceu nela
    (``ELSEWHERE_BAR``). A tela de um jogador ampliada mostra a barra, e a "tela cheia" falsa da troca de grade durava 5
    ou 10 s (``layout.GRID_ASPECT``). [] nas leituras sem os ícones (de antes da 0.17.39)."""
    icons, tiles = (kills.get("icones") or {}).get("quadros"), kills.get("telas") or []
    if not unread or not icons:
        return []
    width = max((t["retangulo"][0] + t["retangulo"][2] for t in tiles), default=0)
    whole = {int(t["tela"]) for t in tiles if t["retangulo"][2] >= FULL_SCREEN_W * width}
    shown = [(float(a), float(b)) for t, a, b in kills.get("presenca") or () if int(t) in whole and b - a >= ELSEWHERE_S]
    bars = [float(r[0]) for r in icons if int(r[1]) in whole and int(r[2])]
    out = []
    for a, b in unread:
        spans = [(max(a, lo), min(b, hi)) for lo, hi in shown if min(b, hi) - max(a, lo) > 0]
        long = sum(hi - lo for lo, hi in spans)
        game = sum(lo <= t <= hi for t in bars for lo, hi in spans)
        if (spans and long >= ELSEWHERE_SHARE * (b - a) and max(hi - lo for lo, hi in spans) >= ELSEWHERE_S
                and game < ELSEWHERE_BAR * FPS * long):
            out.append((a, b))
    return out


def close_counts(maps, kills: dict) -> int:
    """Depois da decisão da grade (``decide`` e ``apply_left``), o que mais o feed diz do round ganho por eliminação com
    menos de ROUND_KILLS kills nossas:

    - as mortes deles sem kill nossa (``RoundKills.theirs``): a linha de fogo amigo ou suicídio deles (``feeddeles``,
      "deles") e o adversário que saiu do jogo com o round valendo ("lista", sem nome nosso; pode ter morrido antes, e o
      aviso diz só que ele saiu). A dúvida "falta 1" vira o aviso com a hora (``unkilled_notes``), e a que veio antes da
      1ª linha com um dos nossos ganha o aviso de ``their_teamkill_notes``;
    - a kill da conta do round (``FeedEvent.filled``, CONTA-F) posta nessa mesma linha sai: ela é deles. SSG 6/16 pt 2
      Border round 11: "Raid.SSG -> Dream.SSG" lida numa tela só como kill do GMZ, com as outras quatro sem nome nosso. A
      kill emendada (``FeedEvent.spliced``) também sai, de propósito: a hora dela é estimada, e na dúvida fica o de antes.
      (0.17.63) Com a cor de kill nossa, ela só sai se está na própria linha deles e a rede não dá o nome
      (``_on_their_line``);
    - a kill que falta (uma só), com o feed sem leitura num trecho do round (``_unread``: o vídeo em tela cheia ou outra
      grade) em que só um dos nossos estava vivo: é dele, o único que podia matar. Não é o primeiro duelo
      (``FeedEvent.filled``). O trecho, até o feed voltar, tem de esconder uma linha inteira (AGAINST_LIFE_S). Tryout 5/5
      Labs round 7: o Atom sozinho desde 12638,5, o vídeo em tela cheia de 12664 a 12672 e a morte do LikEfac nesse trecho
      (as dos outros 4 estão no feed; a do Jume, a última, ainda aparece na volta).

    E o round sem nada nosso lido porque a leitura faltou, ganho ou perdido, fica marcado (``_not_read``): kills "?",
    nunca 0.

    Quantas kills entraram."""
    said = kills.get("saiu") or {}
    # (para a kill que falta, a tela de régua herdada não fecha o trecho: ela só estava na grade porque as medidas não
    # estavam, e a kill que falta depois de lê-la é a que ela não leu. Para dizer se o round foi lido, e no aviso, ela conta
    # nos trechos em que foi lida)
    lent = lent_spans(kills.get("telas"))
    tiles = set(tile_profiles(kills.get("telas"))) - set(lent)
    added = 0
    for ev, lo, hi, quiet in _windows(maps):
        rk = ev.kills
        if rk is None:
            continue
        if rk.redone is not None:           # (as kills são as do round refeito: o trecho é o dele, não o do original)
            lo, hi, quiet = max(ev.t_end, rk.redone - ROUND1_MAX_S), rk.redone + END_PAD_S, QUIET_S
        start, end = lo + quiet, ev.t_start if rk.redone is None else rk.redone
        gaps = _unread(kills.get("presenca"), tiles, start, end)
        unseen = _unread(_read_presence(kills.get("presenca"), lent), tiles | set(lent), start, end) if lent else gaps
        rk.not_read = _not_read(ev, unseen, end)
        if rk.not_read:
            rk.unread = unseen
            blind = any(a <= max(start, end - PLANT_LEFT_S) and b >= end for a, b in unseen)
            if blind and rk.objective == () and our_objective(ev.result, *for_decision(ev)) is None:
                rk.objective = None        # (só o ícone do placar diz que ninguém plantou nem desativou)
        if rk.not_read or rk.start_missing:
            continue
        # (quem saiu: um só no round, como em ``apply_left``: mais gente saindo é a partida que acabou ou foi recriada)
        gone = [(t, who) for t, who, *_ in said.get("lista") or () if max(start, end - LEFT_S) <= t <= end - LEFT_END_S]
        # (sem olhar a hora das nossas: a kill e a queda deles podem vir juntas, como no SSG 7/31 Labs round 2, 4067,5 e 4068)
        found = [t for t, *_ in said.get("deles") or () if start <= t < hi]
        # (0.17.63: e a que a decisão viu numa linha lida como kill nossa, ``RoundKills.foes``)
        found += [t for t in rk.foes if not any(abs(t - x) <= LINE_GAP_S for x in found)]
        rk.theirs = sorted([(t, "morte") for t in found] + [(t, "saiu") for t, who in gone if who is None and len(gone) == 1])
        dead = [t for t, kind in rk.theirs if kind == "morte"]
        # (com a cor de kill nossa, SIDE_CUT, é outra linha: a kill e a queda deles entraram juntas; a não ser que a linha da
        # kill seja a própria da morte deles, ``_on_their_line``)
        for e in [e for e in rk.events if e.kind == "kill" and e.filled and any(abs(e.t - t) <= LINE_GAP_S for t in dead)
                  and (e.side is None or e.side < SIDE_CUT or _on_their_line(e, dead))]:
            rk.events.remove(e)
            rk.kills[e.who] -= e.count
        first = rk.first_event()
        if dead and (first is None or dead[0] < first.t - GROUP_GAP_S):
            rk.their_teamkill = dead[0]
        result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
        if result != WIN or not _by_elimination(ev) or sum(rk.kills.values()) + len(rk.theirs) >= ROUND_KILLS:
            continue
        # (o aviso, sem o que a tela herdada leu: ali não há o que procurar no vídeo)
        rk.unread, rk.unseen, rk.elsewhere = gaps, unseen, _elsewhere(kills, unseen)
        if not rk.unread or rk.redone is not None or sum(rk.kills.values()) + len(rk.theirs) != ROUND_KILLS - 1:
            continue                       # (o refeito: como ele acabou não se sabe, só como acabou o original)
        # (a linha vive AGAINST_LIFE_S: num trecho mais curto que isso, até a volta do feed, ela apareceria antes ou depois
        # dele, e a kill que falta está noutro lugar)
        whole = _unread(kills.get("presenca"), tiles, start, end + AGAINST_LIFE_S + UNREAD_S)
        if not any(a < end - UNREAD_S + 0.01 and b - a >= AGAINST_LIFE_S for a, b in whole):
            continue
        alive = [{w for w in NAMES if _alive_at(rk, w, a + ULTIMA_DEAD_S)} for a, _ in rk.unread]
        who = next(iter(alive[0])) if len(alive[0]) == 1 else None
        # (nem de quem os ícones deram morto antes do trecho: a conta das mortes não fecha)
        if who is None or any(x != {who} for x in alive) or any(
                w == who and t < rk.unread[-1][0] for w, t in rk.icon_deaths):
            continue
        rk.events.append(FeedEvent(rk.unread[0][0], "kill", who, 1, 0, {}, filled=True))
        rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
        rk.kills[who] = rk.kills.get(who, 0) + 1
        rk.last_hint = None
        added += 1
    return added


def _on_their_line(e: FeedEvent, dead: list[float]) -> bool:
    """(0.17.63) A kill da conta do round (``FeedEvent.filled``), lida numa tela só, está na própria linha de uma morte deles
    (``dead``, as horas de ``RoundKills.theirs``; ``feeddeles.find`` junta as linhas da fileira de baixo nascidas a até
    LINE_GAP_S) e a rede não dá o nome como quem matou (NET_CONFIRM)? Então a cor dela não prova nada: na queda ou no próprio
    explosivo não há quem matou, e o molde cai no cenário. C9 23/9 Lair round 5: o "[ícone] [um deles]" de 7759,5 lido "GMZ" numa
    tela com 0,67, a rede dando 0,17 a ele e o lado em 1,21; SR 7/14 Kafe round 10, um deles matando outro deles em 2483,5: 0,67, 0,11 e
    0,92."""
    i = NAMES.index(e.who)
    nets = [ln.net_all for ln in e.lines if getattr(ln, "net_all", None) is not None]
    return bool(nets) and max(p[i] for p in nets) < NET_CONFIRM and any(
        all(ln.obs and ln.obs[0].pos == 0 and 0 <= round(ln.birth - t, 2) <= LINE_GAP_S for ln in e.lines) for t in dead)


ICON_MIN_TILES = 3        # morte vista em pelo menos 3 telas
ICON_TIE_S = 1.0          # 1º duelo: a 1ª morte do outro lado a menos de 1 s = empate, fica o do feed
ICON_EARLY_S = 0.5        # ... e ela tem que vir pelo menos meio segundo antes da 1ª linha do feed
ICON_NEAR_S = 3.0         # o nome de quem matou (OPK) ou morreu (OPD, sem o ícone do dono) na linha do feed a até 3 s;
                          # e a folga da kill de depois, que diz que ele não morreu ali (``_alive_after``)
ICON_OWNER_LAG_S = 0.5    # OPD dos dois lados: o ícone do dono vale até meio segundo depois da 1ª linha do feed
ICON_BURST = 3            # 3 ou mais mortes no mesmo meio segundo: a barra mudou (a grade trocou de telas)
ICON_BURST_S = 0.5


def _icon_deaths(icons: dict, owners: dict[int, str], start: float, banner: float, series=None):
    from .icones import END_PAD_S, deaths, tile_series

    series = series if series is not None else tile_series(icons["quadros"])
    found = [d for d in deaths(series, start, banner - END_PAD_S, owners) if len(d.slots) >= ICON_MIN_TILES]
    burst = {i for i, d in enumerate(found)
             if sum(1 for e in found if abs(e.t - d.t) <= ICON_BURST_S) >= ICON_BURST}
    return [d for i, d in enumerate(found) if i not in burst]


def _dies_later(rk: RoundKills, who: str, t: float) -> bool:
    """O feed só mostra a morte de ``who`` mais de ``ICON_NEAR_S`` depois de ``t`` (a hora de uma morte nossa dos ícones):
    ninguém morre duas vezes no round, e a dos ícones não é a dele (é a de outro nosso com o nome trocado, ou ele só foi
    derrubado). Lida numa tela só, a de mais tarde pode ser a de outro com o nome trocado, e não prova (C9 5/29 Consulate
    round 1: o Hotancold morre em 6767,5, em 5 telas, e de novo em 6772,0, numa só, na hora da do Spiritz)."""
    own = [e for e in rk.events if e.kind == "morte" and e.who == who and not e.late]
    return any(e.tiles > 1 for e in own) and min(e.t for e in own) > t + ICON_NEAR_S


def _alive_after(rk: RoundKills, who: str, t: float) -> bool:
    """O feed mostra ``who`` vivo depois de ``t`` (a hora de uma morte nossa dos ícones): uma kill dele mais de
    ``ICON_NEAR_S`` depois. A folga é a mesma entre os ícones e o feed das outras regras daqui, e não a de 1 s entre
    duas linhas do feed: o ícone apaga antes de a linha entrar (nas mortes das 23 lives de treino que os dois viram,
    meio segundo na mediana e 1 s ou mais em 9%), e na troca de kills a dele entra depois de ele morrer (Tryout 5/5
    Lair round 7: o ícone do Hotancold apaga em 16478,5, a morte entra em 16479,0 e a kill dele em 16480,0).

    A morte dele no feed a até ``ICON_NEAR_S`` de ``t`` confirma a dos ícones, e aí a kill de depois é a de quem ele
    tinha derrubado, que só morre mais tarde. Isso só pesa no primeiro duelo: na conta das mortes, quem tem a morte no
    feed já está em ``RoundKills.died``. A kill da LATE e a emendada, de hora incerta, não contam."""
    own = [e for e in rk.events if e.who == who]
    return (any(e.kind == "kill" and not e.late and not e.spliced and e.t > t + ICON_NEAR_S for e in own)
            and not any(e.kind == "morte" and abs(e.t - t) <= ICON_NEAR_S for e in own))


def _told_by_feed(ours: list, evs: list[FeedEvent]) -> dict[int, str]:
    """As mortes nossas dos ícones (``ours``) que o feed já diz de quem são: {``id`` da morte: nome}. Cada morte do feed
    casa com uma só dos ícones, a até ``ICON_NEAR_S``: primeiro a que os ícones também dizem que é dele, depois a mais
    perto na hora. A da LATE, de hora incerta, não casa; nem a de quem a própria tela mostra vivo depois dela, com o ícone
    dele aceso (``icones.IconDeath.lit``): o feed leu o nome errado."""
    alive = [{_FROM_OPENING.get(w, w) for w in d.lit if w} for d in ours]
    pairs = sorted((e.who not in _icon_victims(d), abs(e.t - d.t), i, j) for i, d in enumerate(ours)
                   for j, e in enumerate(evs) if e.kind == "morte" and not e.late and abs(e.t - d.t) <= ICON_NEAR_S
                   and e.who not in alive[i])
    told: dict[int, str] = {}
    used: set[int] = set()
    for _other, _gap, i, j in pairs:
        if id(ours[i]) not in told and j not in used:
            told[id(ours[i])] = evs[j].who
            used.add(j)
    return told


def _death_proof(d, who: str, ours: list, told: dict[int, str]) -> int | None:
    """Quanto se sabe que a morte ``d`` dos ícones, que dá o nome de ``who`` (``_icon_victims``), é a dele:

    - 0: o feed diz o mesmo nome (``told``), ou é só o dele o ícone do dono que apagou nela;
    - 1: o feed não diz de quem ela é, ou diz que é a de outro e sobra outra morte nossa sem nome a até ``ICON_PAIR_S``;
    - 2: o feed diz que é a de outro, mas a tela dele perdeu a barra e volta com o ícone dele apagado (``IconDeath.out``):
      o feed é que leu o nome errado;
    - 3: o feed diz que é a de outro, e só a conta das mortes desmente (``icones.ours_out``);
    - None: não é a dele. A tela perdeu a barra e volta com o ícone dele aceso (``IconDeath.lit``): ele está vivo."""
    by_owner, lit, out = ({_FROM_OPENING.get(w, w) for w in names if w} for names in (d.owners, d.lit, d.out))
    if who not in by_owner and who in lit:
        return None
    if told.get(id(d)) == who or by_owner == {who}:
        return 0
    if id(d) not in told or any(id(x) not in told and abs(x.t - d.t) <= ICON_PAIR_S for x in ours):
        return 1
    return 2 if who in out else 3


def _whose_deaths(rk: RoundKills, ours: list, told: dict, by_order: dict[int, str], banner: float) -> dict[str, int]:
    """Quem dos nossos já se sabe que morreu no round, e qual das mortes dos ícones (``ours``) é a dele: {nome: ``id`` da
    morte, ou 0 se só o feed deu}. Vai do mais certo para o menos (``_death_proof``, com o nome pela ordem dos ícones depois
    dos certos) e olha o round inteiro antes de decidir cada morte: não importa a ordem em que elas vieram. A linha do feed
    que entra com o banner não conta: é de uma morte que a janela dos ícones já não vê."""
    proofs = [(_death_proof(d, who, ours, told), d, who) for d in ours for who in _icon_victims(d)
              if not _alive_after(rk, who, d.t)]
    whose = {who: id(d) for p, d, who in reversed(proofs) if p == 0}
    for e in rk.events:
        if e.kind == "morte" and e.t < banner:
            whose.setdefault(e.who, 0)
    for i, who in by_order.items():
        whose.setdefault(who, i)
    for level in (1, 2):
        for p, d, who in proofs:
            if p == level:
                whose.setdefault(who, id(d))
    return whose


def _fifth_kill(ev, rk: RoundKills) -> float | None:
    """(0.17.65) A hora da kill nossa que matou o último dos 5 adversários, no round ganho em que o feed deu as 5 (sem as de hora
    estimada); None se não deu, ou se um evento de duas kills não diz a hora da 2ª (``_kill_times``). O round acaba nela: a barra some
    de todas as telas de uma vez, e parecia a morte de quem ainda estava vivo (a 5ª kill e a "morte" do próprio jogador que a fez, no
    mesmo instante). A morte de verdade nessa hora é a da troca de tiros, e essa está no feed."""
    result = getattr(ev, "fixed_from", None) or getattr(ev, "result", None)
    kills = [_kill_times(e) for e in rk.events if e.kind == "kill" and not e.spliced]
    if result != WIN or None in kills or sum(map(len, kills)) < ROUND_KILLS:
        return None
    return sorted(t for times in kills for t in times)[ROUND_KILLS - 1]


def _kill_times(e: FeedEvent) -> list[float] | None:
    """A hora de cada kill do evento. As kills juntas (``FeedEvent.count``) têm uma linha cada: a hora da 1ª, da 2ª... é a do meio entre
    as telas que mostram todas elas. None se nenhuma tela mostra: só se sabe a hora da 1ª."""
    if e.count == 1:
        return [e.t]
    births: dict[int, list[float]] = {}
    for ln in e.lines:
        births.setdefault(ln.tile, []).append(ln.birth)
    full = [sorted(some) for some in births.values() if len(some) == e.count]
    return [float(np.median(times)) for times in zip(*full)] if full else None


def _icon_rules(windows, icons: dict, owners: dict[int, str], maps: list[int] | None = None,
                feed: list[Line] | None = None) -> dict:
    """Os 10 ícones da barra de cima (``icones.IconWatcher``, leituras da 0.17.39 em diante; ideia do analista): o
    ícone de quem morre apaga em todas as telas no mesmo meio segundo; o 5º dos nossos é o do dono da tela, e a tela
    de quem morre perde a barra (a câmera da morte).

    - Morte nossa que o feed não deu (nick com outra tag, linha não lida): o dono da tela em que o ícone do dono
      apagou, ou, sem ele, o da única tela que perdeu a barra; vista em pelo menos ``ICON_MIN_TILES`` telas
      (``RoundKills.icon_deaths``). Medido no FaZe 5/3 e no SSG 5/21: +21 células de Died, nenhuma pior.
    - Primeiro duelo: a 1ª morte pelos ícones, quando ela vem pelo menos ``ICON_EARLY_S`` antes da 1ª linha do feed
      e sem morte do outro lado a menos de ``ICON_TIE_S``, e o tipo dela (nossa: OPD; deles: OPK) é outro: OPD de
      quem morreu (como acima, ou a morte do feed a até ``ICON_NEAR_S``), OPK de quem matou (a kill do feed a até
      ``ICON_NEAR_S``). Sem o nome, fica o do feed. Medido nas 4 lives da icones_parte_1 parte 1: 8 rounds, os 8
      certos.
    - Quem ainda mata mais de ``ICON_NEAR_S`` depois dela não morreu nela (``_alive_after``): o ícone do dono e a
      barra perdida não dão a morte nem o primeiro duelo dele, a não ser que a morte dele esteja no feed nessa hora.
      A tela de um vivo também perde a barra por uns segundos quando um companheiro morre (Packer 8/19 Villa round 8:
      o Atom, na morte do Kason, com 3 kills depois), e na barra medida fora do lugar o 5º ícone é o de outro (5F 8/21
      Chalet round 2: o Kason, na morte do Spiritz, e a última kill do round é dele).
      Medido nas 23 lives de treino com os ícones: das 8 mortes só pelos ícones, saem as 5 falsas e ficam as 3 certas;
      nada mais muda. O rótulo do nick (``icon_seen``) fica: sem o do Hotancold no Shopify 6/4 Bank round 12, os nicks
      aprendidos mudam e a morte do Kason no Fortress round 2 vira do Atom, que mata no fim.
    - Cada morte dos ícones é de uma pessoa só (``_whose_deaths``, com a prova de cada nome em ``_death_proof``). A tela que
      perdeu a barra e a mostra de novo com o ícone do dono aceso (``icones.IconDeath.lit``) é de um vivo: não dá o nome.
      A morte que o feed já diz de quem é (``_told_by_feed``) não dá outro nome pela barra perdida nem pelo 2º dono dela, a
      não ser que o feed tenha lido o nome errado: a tela de quem ele diz segue com o ícone dele aceso, sobra outra morte
      sem nome a até ``ICON_PAIR_S``, a tela que perdeu a barra volta com o ícone do dono apagado (``icones.IconDeath.out``),
      ou há mais ícones nossos apagados no fim (``icones.ours_out``) que mortes conhecidas no round inteiro. 5F 8/26 Kafe
      round 12: a tela do GMZ perde a barra na morte do Spiritz, volta com o ícone dele aceso, e as 5 telas acabam o round
      com 2 ícones nossos apagados, os das 2 mortes do feed; no round 9, a do Atom na morte do GMZ. O nome pelo ícone do dono
      sozinho e o da ordem dos ícones valem mesmo assim: aí o feed é que erra o nome (antes dos nicks aprendidos, 3 de 3 no
      Outlast 6/4 e no Shopify 6/4).
      Medido nas 30 lives de treino com os ícones (1.057 rounds): das 5 mortes só pelos ícones, saem as 2 falsas e ficam
      as outras 3 (a do Spiritz no Tryout 5/7 Fortress round 8 é a de quem saiu do jogo, ``_from_redone``, e o gabarito dá o
      OPD a ele); o primeiro duelo não muda. Tirando do feed uma morte por vez (3.456), os ícones dão 2.374 das 2.381 que
      davam sem esta regra, com o mesmo 1 nome errado. Trocando o nome dela pelo de cada um dos vivos (2.734), a morte certa
      sai em 2.193 das 2.235 e o primeiro duelo nos mesmos 2.592.
    - 3 ou mais mortes no mesmo meio segundo (``ICON_BURST``) não valem: é a grade trocando de telas.
    - O OPD dos ícones não é de quem o feed só mostra morrendo mais de ``ICON_NEAR_S`` depois, em 2 telas ou mais
      (``_dies_later``). Medido nas 30 lives de treino com os ícones: das 1.908 mortes com nome que os dois viram, 11 têm
      a linha dele tão depois, e nas 11 é outro nosso que morre na hora do ícone; nas 4 com gabarito em que ela abria o
      round, o primeiro duelo é o do feed (WC 5/22 Nighthaven Labs round 2: o ícone do Atom em 4467,5, a morte dele em
      4522,5, e o duelo é a kill do Kason). Quando o feed também dá uma morte nossa ali, o ícone tem outro nome em 26
      rounds, e em 5 deles o feed só mostra esse nome morrendo mais de ``ICON_NEAR_S`` depois: nos 4 com gabarito, o
      certo é o do feed. Nenhum primeiro duelo do treino muda. A ideia veio do DZ 12/7 Chalet round 1, da prova cega,
      apontado pelo analista; a folga (``ICON_NEAR_S``) e as 2 telas são do treino. Na regra do tipo ela vem antes da
      regra de que cada morte é de uma pessoa só: o OPD também não passa para quem o feed diz que morreu ali (no mesmo
      round do WC 5/22 é o Kason, que mata antes de morrer). Com 2 donos na mesma morte, vale o que não morre mais tarde, se
      ela é a dele.
    - A tela sem dono conhecido, com as outras 4 da janela conhecidas, é do nosso que sobra
      (``_owners_by_elimination``). Medido nas 6 lives de treino da icones_parte_1: Died +6, 1º duelo +1, nenhum pior.
    - Primeiro duelo OPD dos dois lados (feed e ícones) com nomes diferentes: vale o do ícone do dono (um nome só, não
      achado por eliminação, com o ícone do dono apagando numa tela só e a até ``ICON_OWNER_LAG_S`` depois da 1ª
      linha do feed), que também morreu. O feed troca o nome do nick com outra tag (FaZe 5/3 Chalet rounds 9 e 11,
      Nighthaven Labs round 8); o ícone do dono apagando em 2 telas na mesma morte é contradição e não vale (SESH
      6/16 Fortress round 12, da prova cega).
    - A morte nossa sem nome (nem dono, nem tela que perdeu a barra) ganha o nome pela ordem dos ícones no mapa
      (``_icon_order``, ``_order_name``; ``maps``: o mapa de cada janela), se quem morreu não tem kill contada depois
      dela; vale para as mortes e para o OPD da regra do tipo, mas não vira rótulo do nick aprendido (``icon_seen``).
      Medido nas lives da icones_parte_1 e _2 (20/12, contra a 0.17.44): treino Died +7, 1º duelo +2; prova cega
      Died +2, 1º duelo +1; nenhuma célula pior. Como rótulo, as notas do nick aprendido mudavam e a prova cega
      perdia 1 kill e 1 primeiro duelo (SSG 5/4).
    - (0.17.63) O nome pela ordem não confere a tela da própria pessoa nem o feed, e no fim de um round ganho a barra some das telas
      e parece uma morte. Ele não vale quando os dois desmentem: a tela dela (``_own_tile_denies``) e o feed, lido nessa hora e sem
      nenhuma linha que sobre (``_never_written``; ``feed``: as linhas). SSG 9/20 Lair round 2 e 5F 9/13 Kafe round 3 (o Atom) e
      CAG 10/4 Villa round 2 (o Spiritz), as três de 1,5 a 2,5 s antes do banner. Um só não basta: nas lives de maio e junho
      a tela "dela" às vezes é de outro, e a regra da tela sozinha tirava 6 mortes certas, todas com a linha delas no feed.

    Devolve {``id`` do round: (a ordem dos ícones do mapa, as mortes nossas dos ícones do mapa, as do round)}, como em
    ``_icon_order``: daí sai de quem é cada ícone na hora de um plant (``_bar_order``)."""
    from .icones import END_PAD_S as ICON_PAD_S
    from .icones import OWNER_SLOT, ours_out, tile_series

    series = tile_series(icons["quadros"])
    written = sorted(feed or (), key=lambda ln: ln.birth)
    pre: list = []
    for ev, lo, hi, quiet in windows:
        rk = getattr(ev, "kills", None)
        if rk is None or getattr(rk, "start_missing", False):
            pre.append(None)
            continue
        own, guessed = _owners_by_elimination(owners, series, lo + quiet, ev.t_start)
        pre.append((own, guessed, _icon_deaths(icons, own, lo + quiet, ev.t_start, series)))
    # a ordem dos ícones de cada mapa, com as mortes nossas dos ícones e as do feed
    by_map: dict[int, list] = {}
    by_round: dict[int, list] = {}
    for k, (ev, *_rest) in enumerate(windows):
        if pre[k] is None or maps is None:
            continue
        feed_deaths = [e for e in ev.kills.events if e.kind == "morte" and not e.late]
        for d in pre[k][2]:
            if d.side == "nosso":
                near = {e.who for e in feed_deaths if abs(e.t - d.t) <= ICON_ORDER_NEAR_S}
                by_map.setdefault(maps[k], []).append((d, near))
                by_round.setdefault(k, []).append((d, near))
    order = {m: _icon_order(items) for m, items in by_map.items()}
    out = {id(ev): (order.get(maps[k], {}), by_map.get(maps[k], []), by_round.get(k, []))
           for k, (ev, *_rest) in enumerate(windows) if maps is not None}
    for k, (ev, lo, hi, quiet) in enumerate(windows):
        if pre[k] is None:
            continue
        rk = ev.kills
        own, guessed, found = pre[k]
        if not found:
            continue
        by_order: dict[int, str] = {}
        ours = [d for d in found if d.side == "nosso"]
        for d in ours:
            if guessed and len(d.owners) > 1:
                d.owners = [w for w in d.owners if w not in guessed]
            if maps is not None and not _icon_victims(d):
                w = _order_name(d, order.get(maps[k], {}))
                if (w is not None and not any(e.kind == "kill" and e.who == w and e.t > d.t + ULTIMA_DEAD_S
                                              for e in rk.events)
                        and not (_own_tile_denies(d, w, ours, own) and _never_written(d, w, rk.events + rk.order_only, written))):
                    by_order[id(d)] = w
        told = _told_by_feed(ours, rk.events)
        whose = _whose_deaths(rk, ours, told, by_order, ev.t_start)
        at = {id(d): d.times for d in ours}
        rk.icon_times = {who: dict(at[i]) for who, i in whose.items() if i in at}

        over = _fifth_kill(ev, rk)

        def icon_death(who: str, d) -> None:
            """A morte que só os ícones deram."""
            if over is not None and d.t >= over:        # (0.17.65: com os 5 deles mortos, quem some é a barra)
                return
            rk.died.add(who)
            rk.icon_deaths.append((who, d.t))
            rk.icon_times[who] = dict(d.times)

        def not_his(d, who: str) -> bool:
            """A morte ``d`` não é a de ``who``: ele está vivo, a dele é outra, ou esta é a de outro, que o feed já deu."""
            proof = _death_proof(d, who, ours, told)
            if proof is None:
                return True
            if proof == 0 or id(d) not in told:
                return False
            if who in whose:
                return whose[who] != id(d)
            known = {*whose, *(w for w, _t in rk.icon_deaths)} - {who}
            return ours_out(series, lo + quiet, ev.t_start - ICON_PAD_S) <= len(known)

        for d in ours:
            for who in _icon_victims(d):
                rk.icon_seen.append((who, d.t))
                if who not in rk.died and not _alive_after(rk, who, d.t) and not not_his(d, who):
                    icon_death(who, d)
            if id(d) in by_order and by_order[id(d)] not in rk.died:
                icon_death(by_order[id(d)], d)
        first = found[0]
        kind = OPK if first.side == "deles" else OPD
        feed = rk.first_event()
        if feed is not None and (OPK if feed.kind == "kill" else OPD) == kind:
            if kind == OPD:
                named = [w for w in dict.fromkeys(_FROM_OPENING.get(w, w) for w in first.owners if w) if w in NAMES]
                if (len(named) == 1 and named[0] != feed.who and first.t <= feed.t + ICON_OWNER_LAG_S
                        and not _alive_after(rk, named[0], first.t) and not _dies_later(rk, named[0], first.t)
                        and sum(1 for x in first.slots.values() if x == OWNER_SLOT) == 1
                        and not (guessed and named[0] in guessed)
                        and not any(d is not first and d.side == "nosso" and abs(d.t - first.t) <= ICON_TIE_S
                                    for d in found)):
                    rk.icon_opening = (OPENING_NAMES.get(named[0], named[0]), OPD)
                    if named[0] not in rk.died:
                        icon_death(named[0], first)
                else:
                    # a morte dos ícones bem antes (ICON_EARLY_S) da 1ª do feed, com outro nome (o dono
                    # da tela que perdeu a barra, um só): a linha dela não foi lida (SSG 5/4 Bank round 6: o Kason
                    # morre 1 s antes do Hotancold e a linha "... -> Kason.SSG" não é lida em nenhuma tela)
                    vs = _icon_victims(first)
                    # (e sem ela em nenhum evento do feed: com a morte dela lida mais tarde, ou uma kill dela depois, os
                    # ícones é que erram quem morreu; SSG 5/21
                    # Nighthaven round 5, SSG 6/16 Bank round 5, Shopify 6/4 Bank round 12). A kill emendada, de hora
                    # estimada, não entra: ela nunca muda o primeiro duelo
                    if (len(vs) == 1 and vs[0] != feed.who and first.t <= feed.t - ICON_EARLY_S
                            and not (guessed and vs[0] in guessed) and not not_his(first, vs[0])
                            and not any(e.who == vs[0] and not e.spliced for e in rk.events)):
                        rk.icon_opening = (OPENING_NAMES.get(vs[0], vs[0]), OPD)
                        if vs[0] not in rk.died:
                            icon_death(vs[0], first)
            continue
        other = next((d for d in found[1:] if d.side != first.side), None)
        if other is not None and other.t - first.t < ICON_TIE_S:
            continue
        if feed is not None and first.t > feed.t - ICON_EARLY_S:
            continue
        if kind == OPD:
            names = [w for w in _icon_victims(first) if not _alive_after(rk, w, first.t)]
            later = [w for w in names if _dies_later(rk, w, first.t)]
            who = next((w for w in names if w not in later and not not_his(first, w)), None)
            # (quem o feed mostra morrendo só mais tarde: a 1ª morte dos ícones não abre o round, nem com o nome de outro; só
            # com o do outro dono dela, se é a dele: a ordem das telas não importa)
            if who is None and later:
                continue
            if who is None:
                who = by_order.get(id(first))
            if who is None:
                who = next((e.who for e in rk.events if e.kind == "morte" and abs(e.t - first.t) <= ICON_NEAR_S), None)
        else:
            kill = next((e for e in rk.events if e.kind == "kill" and not e.spliced
                         and abs(e.t - first.t) <= ICON_NEAR_S), None)
            who = None if kill is None else kill.who
            # (0.17.48) a kill que daria o nome está no feed, e o feed a mostra depois da 1ª morte nossa: o feed é
            # escrito na ordem em que as coisas acontecem, então a morte deles que os ícones viram antes não é essa
            # (FaZe 5/3 Bank round 9: a morte do GMZ em 2157,0 em 3 telas e a kill do Hotancold em 2158,0, os ícones
            # davam uma morte deles em 2156,5; DZ 12/14 Clubhouse round 8)
            if kill is not None and feed is not None and _came_first(feed, kill):
                continue
        if who is None:
            continue
        if kind == OPD and _dies_later(rk, who, first.t):
            continue
        rk.icon_opening = (OPENING_NAMES.get(who, who), kind)
        if kind == OPD and who not in rk.died:
            icon_death(who, first)
    return out


# Live de uma tela só: a morte de antes da 1ª linha do feed, pelas fotos da barra de cima (``photo_opening``)
PHOTO_FIRST_S = 5.0      # a 1ª foto a até 5 s da 1ª linha (a linha fica uns 5 s no feed: a de antes já saiu dele)
PHOTO_MIN = 2            # fotos lidas no round, todas com a mesma morte a mais
PHOTO_LATE_S = 2.0       # ... e numa delas sem nenhuma linha nossa nos 2 s seguintes (a linha achada atrasada)


def photo_opening(maps, photos: list | None) -> None:
    """Live de uma tela só: o primeiro duelo que o feed não mostrou (``RoundKills.icon_opening``), pelas fotos da barra
    de cima (``icones.read_photos``: uma por linha do feed, com os 10 ícones; quem morreu fica apagado).

    O feed é da tela de um jogador só: quando ele morre (ou está na câmera, no drone), o HUD some por uns segundos e a
    kill dessa hora não é vista. A barra de cima não perde nenhuma: se na foto da 1ª linha do round há um morto a mais
    que as linhas lidas até ali, e em todas as fotos do round continua havendo um a mais, a morte que falta foi antes
    da 1ª linha, e é ela o primeiro duelo. Só quando a conta dá um nome só:

    - morto nosso: o único que morreu só pelo banner ou pelo ícone do placar (``RoundKills.wiped``) -> OPD (M80 10/12
      Fortress round 1: Spiritz em 295,0 é a 1ª linha, com dois nossos já mortos; o outro era o Hotancold);
    - morto deles: o único a quem o TAB deu uma kill a mais que o feed (``RoundKills.feed_kills``) -> OPK (JJ 12/9
      Villa round 1: a 1ª linha é a morte do Spiritz, o dono da tela; 2,5 s depois a barra tem dois deles mortos e o
      feed só tinha mostrado a kill do GMZ; o TAB dá 2 kills ao Kason e o feed, 1). Só com as 5 kills do round contadas:
      com menos, o morto a mais pode ser o fogo amigo deles, quem caiu sozinho ou quem saiu, e a kill do TAB, outra.

    Quem saiu da partida fica apagado o round inteiro, sem ter morrido antes: o morto nosso a mais que já estava lá no fim
    do round anterior, ou continua no começo do seguinte, não vale.

    Depois de ``tabkd.apply``. Medido nas 10 lives de uma tela só de treino: vale nesses 2 rounds e em nenhum outro."""
    from .icones import photo_dead

    read = [(float(t), dead) for t, code in photos or () if (dead := photo_dead(code)) is not None]
    if not read:
        return
    for match in maps:
        shots = [_photo_shots(ev, read) for ev in match.rounds]
        for i, (ev, own) in enumerate(zip(match.rounds, shots)):
            rk = getattr(ev, "kills", None)
            if len(own) < PHOTO_MIN or rk.start_missing or own[0][0] - rk.first_event().t > PHOTO_FIRST_S:
                continue
            extra = [_photo_extra(rk, t, dead) for t, dead in own]
            settled = [_photo_extra(rk, t, dead, PHOTO_LATE_S) for t, dead in own]
            ours, theirs = extra[0]
            if (ours, theirs) == (1, 0) and all(x[0] == 1 for x in extra) and any(x[0] == 1 for x in settled):
                near = [(match.rounds[j].kills, shots[j][k]) for j, k in ((i - 1, -1), (i + 1, 0))
                        if 0 <= j < len(shots) and shots[j]]
                if len(rk.wiped) == 1 and not any(_photo_extra(other, *shot)[0] > 0 for other, shot in near):
                    rk.icon_opening = (OPENING_NAMES.get(rk.wiped[0], rk.wiped[0]), OPD)
            elif (ours, theirs) == (0, 1) and all(x[1] == 1 for x in extra) and any(x[1] == 1 for x in settled):
                if rk.feed_kills is None or sum(rk.kills.values()) != ROUND_KILLS:
                    continue
                named = {w: n for w in NAMES if (n := rk.kills_of(w) - rk.feed_kills.get(w, 0))}
                if list(named.values()) == [1]:
                    (who,) = named
                    rk.icon_opening = (OPENING_NAMES.get(who, who), OPK)


def _photo_shots(ev, read: list[tuple[float, tuple[int, int]]]) -> list[tuple[float, tuple[int, int]]]:
    """As fotos do round, da 1ª linha nossa até o banner; vazio se ele não tem nenhuma linha."""
    rk = getattr(ev, "kills", None)
    first = rk.first_event() if rk is not None and not ev.placeholder else None
    return [] if first is None else [(t, dead) for t, dead in read if first.t <= t < ev.t_start]


def _photo_extra(rk: RoundKills, t: float, dead: tuple[int, int], late: float = 0.0) -> tuple[int, int]:
    """Quantos mortos (nossos, deles) a foto de ``t`` tem a mais que as linhas nascidas até ``t`` + ``late``."""
    lines = [e for e in rk.events if e.t <= t + late]
    return (dead[0] - len({e.who for e in lines if e.kind == "morte"}),
            dead[1] - sum(e.count for e in lines if e.kind == "kill"))


# Round perdido por eliminação com morte nossa só pelo ícone do placar ou pelo banner (``RoundKills.wiped``): a linha
# dessa morte muitas vezes está no feed com o nick mal lido pelos moldes (Kason.SSG de maio; o Kason dos tryouts de
# maio lido "Atom"). (a) A morte do evento com outro nome que a rede (média das telas da linha física) dá à vítima
# ausente vira a dela (Tryout 5/7 Fortress r11, 3249,5: "-> Kason" lida Atom pelos moldes em 2 telas, a rede Kason
# 0,92/0,67/0,59, e o Atom morre de novo em 3352,5). (b) Sem evento, a linha antes do 1º evento que a rede dá à
# vítima ausente em 2+ telas só ordena o 1º duelo (FaZe 5/3 Labs r8, 8008,0: "soulz1.FaZe -> Kason.SSG", rede
# 0,43 e 0,69, meio segundo antes da kill do Spiritz). As mortes do round não mudam (o time todo morreu).
# (c) (0.17.63) Sem evento, a linha de depois do 1º evento que a rede dá à vítima ausente em 3+ telas, com as notas de (a), diz a
# hora da morte e quem matou (Weibo 31/10 Fortress r6, 2061,0: rede 0,54/0,62/0,54/0,53/0,52, o 2º nome no máximo 0,24). Em menos
# telas, só a linha que a rede lê com certeza (SOLO_NET, SOLO_OTHER): a que as regras de sempre recusam pela conta das telas ou
# dos quadros (WC 6/14 Consulate r12, a morte do Atom com 0,98 em 3 quadros da tela 8 e 0,96 em 2 da tela 1, 1,5 s depois). Não vale
# a que é a linha de outro jogador trocada numa tela (``_line_of_another``)
WIPED_NET = 0.50
WIPED_MARGIN = 0.25
WIPED_TILES = 3
WIPED_TOL_S = 0.5
WIPED_SEEN = 3
WIPED_EARLY_NET = 0.40
WIPED_EARLY_TILES = 2
WIPED_EARLY_SEEN = 5
WIPED_KILLER_MAX = 0.30


def _net_cluster(cand: list[Line], b0: float, seen: int) -> dict[int, Line]:
    """Por tela, a linha nascida mais perto de ``b0`` (até WIPED_TOL_S), vista ``seen`` vezes, com a rede."""
    out: dict[int, Line] = {}
    for ln in cand:
        if abs(ln.birth - b0) <= WIPED_TOL_S and ln.seen >= seen and getattr(ln, "net_p", None) is not None:
            o = out.get(ln.tile)
            if o is None or abs(ln.birth - b0) < abs(o.birth - b0):
                out[ln.tile] = ln
    return out


def _wiped_lines(rk: RoundKills, cand: list[Line]) -> None:
    """(a) e (b) do comentário acima; muda ``rk.events``, ``rk.wiped`` e ``rk.order_only``."""
    n = len(NAMES)
    for i, e in enumerate(rk.events):
        if not rk.wiped:
            return
        if e.kind != "morte" or not e.lines:
            continue
        cl = _net_cluster(cand, min(ln.birth for ln in e.lines), WIPED_SEEN)
        if len(cl) < WIPED_TILES:
            continue
        mv = np.mean([ln.net_p[n:2 * n] for ln in cl.values()], axis=0)
        v = int(np.argmax(mv))
        who = NAMES[v]
        if who == e.who or who not in rk.wiped or mv[v] < WIPED_NET or mv[v] - mv[NAMES.index(e.who)] < WIPED_MARGIN:
            continue
        rk.events[i] = replace(e, who=who)
        gone = {w for w in rk.wiped if w != who}
        if not any(o.kind == "morte" and o.who == e.who for o in rk.events):
            gone.add(e.who)
        rk.wiped = sorted(gone, key=NAMES.index)
    if not rk.wiped:
        return
    used = {id(ln) for e in rk.events + rk.order_only for ln in e.lines}
    # (nem a kill emendada, de hora estimada: ela nunca muda o primeiro duelo)
    first = min((e.t for e in rk.events if not e.late and not e.last and not e.spliced), default=None)
    if first is None:
        return
    for ln in sorted(cand, key=lambda x: x.birth):
        if ln.birth >= first - WIPED_TOL_S + 0.01:
            break
        if id(ln) in used or ln.seen < WIPED_EARLY_SEEN or getattr(ln, "net_p", None) is None:
            continue
        cl = {t: o for t, o in _net_cluster(cand, ln.birth, WIPED_EARLY_SEEN).items() if id(o) not in used}
        if len(cl) < WIPED_EARLY_TILES or any(o.birth >= first for o in cl.values()):
            continue
        mv = np.mean([o.net_p[n:2 * n] for o in cl.values()], axis=0)
        mk = np.mean([o.net_p[:n] for o in cl.values()], axis=0)
        v = int(np.argmax(mv))
        if NAMES[v] not in rk.wiped or mv[v] < WIPED_EARLY_NET or mk.max() >= WIPED_KILLER_MAX:
            continue
        b = min(o.birth for o in cl.values())
        rk.order_only.append(FeedEvent(b, "morte", NAMES[v], 1, len(cl), order_only=True, lines=tuple(cl.values())))
        break
    _wiped_when(rk, [ln for ln in cand if id(ln) not in used and ln.birth >= first + WIPED_TOL_S])


def _line_of_another(ln: Line, shown: list) -> bool:
    """A linha ``ln``, que a rede lê como a morte de um dos nossos, é a de outro jogador? ``shown``: as linhas de cada lance de outro.
    É, se outras telas mostram um deles nascer com ela (GROUP_GAP_S, a janela em que as telas são juntadas) e a tela dela não: é a
    mesma linha, com o nome trocado nesta tela. C9 10/6: uma das 5 telas dava ao Hotancold, com 0,85 a 0,97, as mortes do Atom que as
    outras 4 liam."""
    return any(all(o.tile != ln.tile for o in lines) and any(abs(o.birth - ln.birth) <= GROUP_GAP_S for o in lines) for lines in shown)


def _wiped_when(rk: RoundKills, cand: list[Line]) -> None:
    """(c) do comentário acima: a linha de ``cand`` (as que nenhum evento usou) que a rede dá a cada vítima ausente vira a morte
    dela (``FeedEvent.wiped_only``: diz quando, e não se ela morreu)."""
    n = len(NAMES)
    known = {o.who for o in rk.order_only if o.kind == "morte"}
    best: dict[str, tuple[float, dict[int, Line]]] = {}
    for ln in sorted(cand, key=lambda x: x.birth):
        cl = _net_cluster(cand, ln.birth, WIPED_SEEN)
        if len(cl) < WIPED_TILES:
            continue
        mv = np.mean([o.net_p[n:2 * n] for o in cl.values()], axis=0)
        mk = np.mean([o.net_p[:n] for o in cl.values()], axis=0)
        v = int(np.argmax(mv))
        if (NAMES[v] not in rk.wiped or NAMES[v] in known or mv[v] < WIPED_NET or mk.max() >= WIPED_KILLER_MAX
                or mv[v] - max(mv[i] for i in range(n) if i != v) < WIPED_MARGIN):
            continue
        if NAMES[v] not in best or mv[v] > best[NAMES[v]][0]:
            best[NAMES[v]] = (float(mv[v]), cl)
    net = {who: [ln for ln in cand if ln.seen >= MIN_OBS and (p := getattr(ln, "net_p", None)) is not None
                 and p[n + i] >= SOLO_NET and 1 - sum(p[:n]) >= SOLO_OTHER]
           for i, who in enumerate(NAMES) if who in rk.wiped and who not in known}
    for who, mine in net.items():
        if who in best:
            continue
        shown = [e.lines for e in rk.events if e.who != who] + [tuple(cl.values()) for w, (_, cl) in best.items() if w != who]
        sure = [ln for ln in mine if not _line_of_another(ln, shown + [
            [o for o in x if abs(o.birth - ln.birth) <= LAG_MAX_S] for w, x in net.items() if w != who])]
        # (todas da mesma morte, e nenhuma kill dele depois dela)
        if (sure and max(o.birth for o in sure) - min(o.birth for o in sure) <= LAG_MAX_S and not any(
                e.kind == "kill" and e.who == who and e.t > min(o.birth for o in sure) + ULTIMA_DEAD_S for e in rk.events)):
            best[who] = (1.0, {ln.tile: ln for ln in sorted(sure, key=lambda o: -o.birth)})
    for who, (_, cl) in best.items():
        rk.events.append(FeedEvent(min(o.birth for o in cl.values()), "morte", who, 1, len(cl), wiped_only=True,
                                   lines=tuple(cl.values())))
        rk.wiped = [w for w in rk.wiped if w != who]
    if best:
        rk.events.sort(key=lambda e: (e.t, e.kind, e.who))


def _owners_by_elimination(owners: dict[int, str], series: dict, start: float,
                           banner: float) -> tuple[dict[int, str], set[str]]:
    """Os donos das telas na janela, com o que falta por eliminação: com 5 telas com a barra e o dono de 4 delas
    (4 dos nossos, diferentes), a 5ª é do que sobra. Devolve (donos, nomes achados assim). O nome achado assim só vale
    sozinho: na morte em que outro dono também apagou o ícone, ele sai (Tryout 5/5 Consulate r11: o do Hotancold e o da
    5ª tela na mesma morte, e só o Hotancold morreu)."""
    from .icones import MIN_FRAMES

    active = [t for t, (ts, _a, _f) in series.items() if ((ts >= start) & (ts < banner)).sum() >= MIN_FRAMES]
    if len(active) != 5:
        return owners, set()
    known = {t: _FROM_OPENING.get(owners[t], owners[t]) for t in active if owners.get(t)}
    left = [w for w in NAMES if w not in set(known.values())]
    if len(known) != 4 or len(set(known.values())) != 4 or len(left) != 1:
        return owners, set()
    out = dict(owners)
    out[next(t for t in active if t not in known)] = left[0]
    return out, {left[0]}


_FROM_OPENING = {v: k for k, v in OPENING_NAMES.items()}


# a ordem dos ícones dos nossos na barra (``_icon_order``): o dono é sempre o da direita, os outros 4 mudam de tela
# para tela e às vezes de round para round (analista, 20/12); medido, o mesmo jogador fica no mesmo lugar da tela em
# 88-94% das mortes nas lives de novembro e dezembro
ICON_ORDER_NEAR_S = 1.0   # o voto: uma morte só do feed a até 1 s do apagão
ICON_ORDER_LINK = 2       # dois (tela, lugar) são do mesmo jogador se apagaram juntos pelo menos 2 vezes no mapa
ICON_ORDER_MIN = 2        # o nome pela ordem: pelo menos 2 telas com o lugar do mesmo jogador ...
ICON_ORDER_FRAC = 2 / 3   # ... e 2/3 das telas da morte
ICON_ORDER_FIRM = 3       # o lugar que dá nome a quem plantou (``_bar_order``): 3+ mortes do jogador no mapa...
ICON_ORDER_FIRM_X = 2     # ... e pelo menos o dobro das de outro nome
ICON_PAIR_S = 2.0         # duas mortes nossas a até 2 s: o nome do feed pode ser da outra


def _icon_order(items) -> dict:
    """Quem é quem na barra de cima, num mapa: os (tela, lugar do ícone) que apagam juntos nas mortes nossas dos
    ícones (``items``: [(morte, {nomes das mortes do feed a até ``ICON_ORDER_NEAR_S``})]) são do mesmo jogador.
    Grupos por aglomeração dos pares que mais apagam juntos (pelo menos ``ICON_ORDER_LINK`` vezes, no máximo um
    lugar por tela em cada grupo, e com pelo menos metade dos pares entre dois grupos ligados assim); o nome dos 5
    maiores grupos sai dos votos das mortes do feed (a morte com um nome só a até ``ICON_ORDER_NEAR_S``), na
    atribuição de 5 nomes diferentes com mais votos: o grupo de um nick que o feed lê mal (o Kason.SSG de maio, lido
    "Atom") fica com o nome que sobra. {grupo: nome}."""
    import itertools
    from collections import Counter

    pairs: Counter = Counter()
    nodes: set = set()
    votes: dict = {}
    for d, near in items:
        nd = sorted(d.slots.items())
        nodes.update(nd)
        for a, b in itertools.combinations(nd, 2):
            pairs[a, b] += 1
        if len(near) == 1:
            who = next(iter(near))
            for a in nd:
                votes.setdefault(a, Counter())[who] += 1
    group = {x: frozenset([x]) for x in nodes}
    for (a, b), n in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0])):
        if n < ICON_ORDER_LINK:
            break
        ga, gb = group[a], group[b]
        if ga is gb or {t for t, _ in ga} & {t for t, _ in gb}:
            continue
        links = [pairs.get((x, y), 0) + pairs.get((y, x), 0) for x in ga for y in gb]
        if 2 * sum(1 for v in links if v >= ICON_ORDER_LINK) < len(links):
            continue
        g = ga | gb
        for x in g:
            group[x] = g
    comps = sorted({g for g in group.values() if len(g) >= 2}, key=lambda g: (-len(g), sorted(g)))[:5]
    cv = [sum((votes.get(x, Counter()) for x in g), Counter()) for g in comps]
    best: dict = {}
    best_v = -1
    for perm in itertools.permutations(NAMES, len(comps)):
        v = sum(cv[i][perm[i]] for i in range(len(comps)))
        if v > best_v:
            best_v, best = v, {comps[i]: perm[i] for i in range(len(comps))}
    return best


def _bar_order(order: dict, items: list, deaths: list, now: dict[int, tuple[float, float]] | None = None,
               owners: dict[int, str] | None = None):
    """De quem é cada ícone nosso num plant (``objective.BarOrder``), para o quadradinho de quem plantou: os lugares da
    ordem do mapa (``order``, de ``_icon_order(items)``) com o nome firme (``ICON_ORDER_FIRM`` mortes ou mais dele, o
    dobro das de outro), se as mortes do round (``deaths``, parte de ``items``) não desmentem a ordem, e essas mortes.

    A ordem muda no meio do mapa em algumas lives (C9 29/5 Fortress round 12: o Atom estava no 4º lugar da tela do
    GMZ e no round 12 morreu no 2º): basta uma morte sozinha no round (``ICON_PAIR_S``) com metade das telas ou mais no
    lugar de outro jogador e a ordem do mapa não vale nele. Medido em 22/12 nas lives de treino, dando o nome de cada
    morte sozinha pela ordem feita sem ela, com 2 telas ou mais iguais: 865 certos e nenhum errado (sem essa guarda,
    883 e 6).

    ``now``: o trecho de cada tela na hora do plant (``donocard.segments_now``; None: leitura sem os trechos). A grade
    rearrumada pode voltar com os jogadores em outra ordem (M80 6/21), ou igual (uma tela cheia de 5 s no meio do
    mapa, C9 29/5 Chalet). A tela com mortes de outro trecho só dá o nome que o trecho do plant confirma: todos, se o
    dono dela na live (``owners``) morreu nele no ícone do dono (a tela é a mesma), ou o do ícone em que o próprio
    jogador morreu nele. As mortes do round de outro trecho não contam."""
    from .icones import OWNER_SLOT
    from .objective import BarOrder

    def current(tile: int, t: float) -> bool:
        return now is None or (tile in now and now[tile][0] <= t <= now[tile][1])

    names: dict = {}
    for g, who in order.items():
        his = others = 0
        for d, near in items:
            if len(near) == 1 and 2 * sum(1 for x in d.slots.items() if x in g) > len(d.slots):
                his += who in near
                others += who not in near
        if his >= ICON_ORDER_FIRM and his >= ICON_ORDER_FIRM_X * others:
            names.update({x: who for x in g})
    moved = {tile for d, _ in items for tile in d.slots if not current(tile, d.t)}
    seen = {(x, next(iter(near))) for d, near in items if len(near) == 1 for x in d.slots.items() if current(x[0], d.t)}
    same = {tile for tile in moved if ((tile, OWNER_SLOT), (owners or {}).get(tile)) in seen}
    moved -= same
    names = {x: who for x, who in names.items() if x[0] not in moved or (x, who) in seen}
    every = {x: who for g, who in order.items() for x in g}
    mine = [({tile: s for tile, s in d.slots.items() if current(tile, d.t)}, d, near) for d, near in deaths]
    for slots, d, near in mine:
        if len(near) != 1 or any(e is not d and abs(e.t - d.t) <= ICON_PAIR_S for e, _ in deaths):
            continue
        given = [every[x] for x in slots.items() if x[1] != OWNER_SLOT and x in every]
        if given and 2 * sum(1 for w in given if w not in near) >= len(given):
            names = {}
            break
    return BarOrder(names, [(slots, next(iter(near))) for slots, _, near in mine if len(near) == 1], moved)


def _order_name(d, order: dict) -> str | None:
    """Quem morreu (morte nossa dos ícones) pela ordem dos ícones do mapa (``_icon_order``): o nome do grupo de pelo
    menos ``ICON_ORDER_MIN`` telas e ``ICON_ORDER_FRAC`` das telas da morte; None sem ele."""
    from collections import Counter

    got: Counter = Counter()
    for x in d.slots.items():
        for g, w in order.items():
            if x in g:
                got[w] += 1
    if not got:
        return None
    (w, k), = got.most_common(1)
    return w if k >= ICON_ORDER_MIN and k >= ICON_ORDER_FRAC * len(d.slots) else None


# (0.17.63) A morte só dos ícones, com o nome pela ordem deles, que ninguém escreveu (``_never_written``)
ICON_LINE_S = (1.0, 2.5)  # a linha dela no feed nasce de 1 s antes a 2,5 s depois do apagão (nas certas, de 0 a 2 s depois)
ICON_LINE_TILES = 3       # telas em que o feed foi lido nessa hora: uma linha de lá é de um evento do round
ICON_LINE_FREE = 2        # ... e em menos telas que isto sobra uma linha que pode ser a dela
ICON_LINE_NET = 0.50      # a linha a que a rede dá outro rótulo com esta nota não é a dela


def _own_tile_denies(d, who: str, ours: list, own: dict[int, str]) -> bool:
    """(0.17.63) A tela do próprio ``who`` diz que a morte ``d`` dos ícones, que só ganhou nome pela ordem deles, não é a dele: o
    ícone dele continua aceso depois (``icones.IconDeath.lit``), ou na mesma hora (ICON_BURST_S) apagou nela o ícone de outro dos
    nossos e não o dele, que é sempre o 5º (``icones.OWNER_SLOT``). ``ours``: as mortes nossas do round pelos ícones; ``own``: o
    dono de cada tela nele."""
    from .icones import OWNER_SLOT

    if any(_FROM_OPENING.get(w, w) == who for w in d.lit):
        return True
    there = {x.slots[tile] for tile, w in own.items() if _FROM_OPENING.get(w, w) == who
             for x in ours if tile in x.slots and abs(x.t - d.t) <= ICON_BURST_S}
    return bool(there) and OWNER_SLOT not in there


def _never_written(d, who: str, events: list[FeedEvent], feed: list[Line]) -> bool:
    """(0.17.63) O feed foi lido na hora da morte ``d`` dos ícones (ICON_LINE_TILES), e não sobra nele uma linha que possa ser a da
    morte de ``who``: toda morte escreve a sua em todas as telas. ``events``: os do round; ``feed``: as linhas, por nascimento.

    A tela com uma linha emendada (vista mais que uma vida, REBORN_LIFE) cuja 2ª nasceu nessa hora, uma vida antes do sumiço, também
    não prova nada: a dele pode ser essa (``_joined_deaths``). Outlast 6/4 Kafe round 8: a morte do Kason está assim em 3 das 4
    telas. A linha que só passou de uma vida por um quadro ou dois não chega lá (5F 9/13 Kafe round 3)."""
    a, b = (bisect_left(feed, d.t - ICON_LINE_S[0], key=lambda ln: ln.birth),
            bisect_right(feed, d.t + ICON_LINE_S[1], key=lambda ln: ln.birth))
    used = {_line_key(ln) for e in events for ln in e.lines or ()}
    labels = [(kind, name) for kind in ("kill", "morte") for name in NAMES]
    read, free = set(), {ln.tile for ln in feed[:b] if ln.seen > REBORN_LIFE
                         and -ICON_LINE_S[0] <= _last_seen(ln) - (JOIN_LIFE - 1) * JOIN_STEP_S - d.t <= ICON_LINE_S[1]}
    for ln in feed[a:b]:
        if ln.seen < MIN_OBS:
            continue
        if _line_key(ln) in used:
            read.add(ln.tile)
            continue
        net = getattr(ln, "net_all", None)
        top = None if net is None else max(range(len(labels)), key=lambda i: net[i])
        if top is None or net[top] < ICON_LINE_NET or labels[top] == ("morte", who):
            free.add(ln.tile)
    return len(read) >= ICON_LINE_TILES and len(free) < ICON_LINE_FREE


def _icon_victims(d) -> list[str]:
    """Quem morreu numa morte nossa dos ícones: o dono das telas em que o ícone do dono apagou, ou, sem nenhuma, o da
    única tela que perdeu a barra (só os nossos 5, na ordem em que vieram)."""
    def ours(names):
        out = []
        for w in names:
            w = _FROM_OPENING.get(w, w)
            if w in NAMES and w not in out:
                out.append(w)
        return out

    named = ours(w for w in d.owners if w)
    if named:
        return named
    return ours(d.lost) if len(d.lost) == 1 else []


def _objective_by_icon(maps, single: bool = False) -> None:
    """O Objetivo só pelo ícone do round na linha do tempo do placar (``cause.our_objective``),
    para a análise sem a barra de cima (a live de uma tela só): ninguém (mira, ampulheta, ou o
    plant deles), ou o plant ou a desativação nossa sem saber de quem (jogador None: sai "?").
    Na live de uma tela só (``single``) o motivo lido no banner do round ("DEFUSER DISABLED",
    "FAILED TO PROTECT THE DEFUSER", "BOMB DISARMED": ``objective.banner_objective``) também diz,
    e vale mais que o ícone. Round sem o ícone (ou sem o lado) e sem esse motivo fica como estava
    (Objetivo não lido); a leitura em grade de antes da 0.17.0 (sem a barra de cima gravada)
    também fica como estava."""
    from .objective import DEFUSE, PLANT, banner_objective

    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None:
                continue
            ours = (banner_objective(ev) if single else None) or our_objective(ev.result, *for_decision(ev))
            if ours == NOTHING_OURS:
                rk.objective = ()
            elif ours in (OUR_PLANT, OUR_DEFUSE):
                rk.objective = (None, PLANT if ours == OUR_PLANT else DEFUSE)


def silent_players(maps) -> list[tuple[object, list[str]]]:
    """(mapa, jogadores) dos mapas com SILENT_MIN_ROUNDS+ rounds de kills lidos em que algum
    jogador do time teve no máximo SILENT_MAX kills + mortes lidas. Só contam as mortes lidas no
    feed: as completadas pelo time eliminado (``RoundKills.wiped``: o banner, a mira do placar)
    vêm para os 5 em todo round perdido assim, também para quem o feed nunca mostrou."""
    out = []
    for match in maps:
        read = [ev.kills for ev in match.rounds if getattr(ev, "kills", None) is not None]
        if len(read) < SILENT_MIN_ROUNDS:
            continue
        silent = [w for w in NAMES
                  if sum(rk.kills_of(w) + (w in rk.died and w not in rk.wiped) for rk in read) <= SILENT_MAX]
        if silent:
            out.append((match, silent))
    return out


def silent_text(silent: list[tuple[object, list[str]]]) -> str:
    """O aviso da janela para ``silent_players``."""
    def names(ws: list[str]) -> str:
        if len(ws) == len(NAMES):
            return f"os {len(NAMES)}"
        return ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + " e " + ws[-1]

    where = "; ".join(f"mapa {getattr(m, 'number', '?')}"
                      + (f" ({m.name})" if getattr(m, "name", None) else "") + f": {names(ws)}"
                      for m, ws in silent)
    text = (f"jogador quase sem kill nem morte lida ({where}). Nas lives conferidas, cada um tem pelo menos 8 "
            "kills+mortes por mapa, então os kills desse jogador na planilha estão faltando. Ou o nick no kill "
            "feed está diferente do de sempre (outra tag, como em maio: Hotancold.M80 e Kason.SSG em vez de "
            ".100T: confira na escolha de operadores), ou o feed não foi lido direito nesse mapa.")
    if any(len(ws) == len(NAMES) for _, ws in silent):
        text += (" Com os 5 sem nada no mapa, ou o kill feed não foi lido nesse mapa, ou o time todo trocou "
                 "de tag.")
    return text + " As linhas do feed foram recortadas no kills_linhas.npz, para a leitura aprender o nick novo"


def to_readings(search: KillFeedSearch) -> dict:
    # telas pequenas demais (outra grade) não têm quadro lido: não entram
    out = {"telas": [f.info() for f in search.feeds if f.frames],
           "linhas": [ln.to_dict() for ln in search.lines],
           "objetivo": search.objective.records, "desarme": search.objective.devices,
           "dono": search.objective.slots, "plant_aviso": search.objective.prompts}
    # os 10 ícones da barra de cima (``icones``, da 0.17.39), quando algum foi lido
    icons = getattr(search, "icons", None)
    if icons is not None and icons.rows:
        out["icones"] = icons.to_dict()
    # o TAB (``tabkd``), só na live de uma tela só em que ele olhou algum quadro: a live em grade
    # fica como era
    if search.tab is not None and search.tab.frames and single_screen(out["telas"], search.frame_w):
        out["tab"] = search.tab.to_dict()
    # o TAB aberto numa tela da grade (``tabgrade``, a partir da 0.17.56), só na grade e se algum foi achado
    grid_tab = getattr(search, "grid_tab", None)
    if grid_tab is not None and grid_tab.crops and not single_screen(out["telas"], search.frame_w):
        out["tab_grade"] = grid_tab.to_dict()
    # o nick do card da escolha de operador e os trechos de cada tela (``donocard``), só na grade
    cards = getattr(search, "cards", None)
    if cards is not None and not single_screen(out["telas"], search.frame_w):
        out["dono_card"] = cards.reads
        out["presenca"] = search.presence.to_list()
    # tela que pisca (``BLINK_*``): quantos quadros de cada tela foram lidos no quadro de depois (só
    # quando houve algum: a live sem tela piscando fica como era)
    blinks = getattr(search, "blinks", None)
    if blinks:
        out["pisca"] = {"quadros": {str(k): v for k, v in sorted(blinks.items())},
                        "leitor_aberto": search.blink_opened}
    # troca de grade vista num quadro só (``layout.QUICK_*``), só quando houve alguma
    quick = getattr(search, "quick_grids", None)
    if quick:
        out["grade_rapida"] = quick
    # recálculos da grade em que a "tela cheia" era falsa e valeu a grade do quadro (``layout.GRID_ASPECT``)
    if getattr(search, "false_full", 0):
        out["cheia_falsa"] = search.false_full
    # as linhas achadas nas telas da grade que ficaram sem régua, ou nos trechos em que a herdada não vale (``LOOSE_KEEP``):
    # [hora, altura, borda direita]
    if not single_screen(out["telas"], search.frame_w):
        loose = {str(f.index): f.loose_lines for f in search.feeds
                 if getattr(f, "loose_lines", None) and (f.geo is None or f.inherited is not None)}
        if loose:
            out["linhas_sem_regua"] = loose
    # o replay do fim dos rounds (``replaycard``), com o mesmo critério
    replay = getattr(search, "replay", None)
    if replay is not None and replay.frames and single_screen(out["telas"], search.frame_w):
        out["replay"] = replay.to_dict()
    # o replay do fim dos rounds lido na grade (``replaycard.GridReplayWatcher``, a partir da 0.17.33),
    # só na grade, mesmo sem nenhum round candidato (a chave diz que o replay foi procurado)
    grid_replay = getattr(search, "grid_replay", None)
    if grid_replay is not None and not single_screen(out["telas"], search.frame_w):
        out["replay_grade"] = grid_replay.to_dict()
    # a bomb do round lida nas telas (``bombsite``, a partir da 0.17.48), na grade e na tela única, mesmo sem nenhuma
    # leitura (a chave diz que ela foi procurada)
    bombs = getattr(search, "bombs", None)
    if bombs is not None:
        out["bomba"] = bombs.to_dict()
    # os personagens do nosso time na escolha de operador (``personagens``, a partir da 0.17.53)
    picks = getattr(search, "picks", None)
    if picks is not None:
        out["personagens"] = picks.to_dict()
    # o relógio do round em cada tela (``relogio``, a partir da 0.17.53), mesmo sem nenhum trecho (a chave diz que ele foi lido)
    clock = getattr(search, "clock", None)
    if clock is not None:
        out["relogio"] = clock.to_list()
    return out


def single_screen(telas: list[dict], frame_w: int) -> bool:
    """Live de uma tela só: a maior parte dos quadros lidos é de uma tela da largura do
    quadro inteiro (numa grade, a tela cheia só aparece de passagem, quando alguém
    maximiza uma tela por uns segundos)."""
    total = sum(t["quadros"] for t in telas)
    full = sum(t["quadros"] for t in telas if frame_w and t["retangulo"][2] >= FULL_SCREEN_W * frame_w)
    return total > 0 and full >= FULL_SCREEN_SHARE * total


def line_crops(search: KillFeedSearch) -> dict | None:
    """Os recortes em resolução cheia das linhas (``Line.crops``) para o kills_linhas.npz:
    ``recortes`` (n, h, w), e de cada um a ``linha`` (índice em "linhas" do leituras.json.gz),
    ``obs`` (qual observação da linha), ``t``, ``tela`` e ``pos``; mais a barra de cima de cada
    linha (``barras`` (m, h, w, 3), com a ``barra_linha`` e o ``barra_t`` de cada uma); os recortes da segunda metade das
    linhas que duraram mais que uma vida (``emendas``, com ``emenda_linha``, ``emenda_obs`` e ``emenda_t``); e cada recorte
    em cores (``cores`` (n, h', w', 3), ``color_shape``; preto no recorte sem cor; só se algum tem).
    Telas de tamanhos diferentes têm recortes de tamanhos diferentes: vai o tamanho da tela com mais
    recortes. None se não há recorte."""
    items = []
    for i, ln in enumerate(search.lines):
        at = ln.crop_at or [(k, ln.obs[k].t, ln.obs[k].pos) for k in (CROP_OBS + CROP_OBS_LATE)[:len(ln.crops)]]
        colors = list(ln.colors) + [None] * (len(ln.crops) - len(ln.colors))
        for (k, t, pos), crop, color in zip(at, ln.crops, colors):
            items.append((crop, i, k, t, ln.tile, pos, color))
    if not items:
        return None
    shapes: dict[tuple, int] = {}
    for it in items:
        shapes[it[0].shape] = shapes.get(it[0].shape, 0) + 1
    shape = max(shapes, key=shapes.get)
    items = [it for it in items if it[0].shape == shape]
    out = {"recortes": np.stack([it[0] for it in items]).astype(np.uint8),
           "linha": np.array([it[1] for it in items], np.int32),
           "obs": np.array([it[2] for it in items], np.int32),
           "t": np.array([it[3] for it in items], np.float64),
           "tela": np.array([it[4] for it in items], np.int32),
           "pos": np.array([it[5] for it in items], np.int32)}
    cs = color_shape(shape)
    if any(it[6] is not None and it[6].shape == (*cs, 3) for it in items):
        out["cores"] = np.stack([it[6] if it[6] is not None and it[6].shape == (*cs, 3)
                                 else np.zeros((*cs, 3), np.uint8) for it in items]).astype(np.uint8)
    tiles = {int(t) for t in out["tela"]}
    bars = [(i, ln) for i, ln in enumerate(search.lines) if ln.bar is not None and ln.tile in tiles]
    if bars:
        size = max({b.bar.shape for _, b in bars}, key=lambda s_: sum(b.bar.shape == s_ for _, b in bars))
        bars = [(i, ln) for i, ln in bars if ln.bar.shape == size]
        out["barras"] = np.stack([ln.bar for _, ln in bars]).astype(np.uint8)
        out["barra_linha"] = np.array([i for i, _ in bars], np.int32)
        out["barra_t"] = np.array([ln.obs[CROP_OBS[-1]].t for _, ln in bars], np.float64)
    again = [(i, k, t, crop) for i, ln in enumerate(search.lines) for k, t, _, crop in ln.again if crop.shape == shape]
    if again:
        out["emendas"] = np.stack([x[3] for x in again]).astype(np.uint8)
        out["emenda_linha"] = np.array([x[0] for x in again], np.int32)
        out["emenda_obs"] = np.array([x[1] for x in again], np.int32)
        out["emenda_t"] = np.array([x[2] for x in again], np.float64)
    return out


def from_readings(data: dict) -> list[Line]:
    out = [Line.from_dict(d) for d in data.get("linhas", [])]
    lent = {int(t["tela"]): int(h[0]) if h[6:7] == [1] else -1 for t in data.get("telas") or () if (h := t.get("regua_herdada"))}
    swap = {int(t["tela"]): (int(w[0]), float(w[1])) for t in data.get("telas") or () if (w := t.get("regua_de_novo"))}
    for ln in out:
        ln.lent = lent.get(ln.tile)
        ln.swap = swap.get(ln.tile)
    return out


def cap_kills(maps) -> None:
    """Nenhum round sai com mais de ROUND_KILLS (5) kills do time: são 5 adversários (regra do analista, 22/12: "é
    inadmissível um round ter mais de 5 kills por parte do nosso time"). É a última coisa da análise e da refação, depois
    de todas as regras e do TAB, na grade e na tela única: se ainda sobra kill, sai a de prova mais fraca, uma de cada
    vez, e o round ganha o aviso com o nome e a hora dela (``RoundKills.over``, ``round_doubts``).

    Da mais fraca para a mais forte: a que só completava a conta (CONTA-F, ÚLTIMA-F, achada depois do banner, pela linha
    física ou só pelos nicks aprendidos), a vista em menos telas (de duas kills juntas do mesmo jogador, a 2ª só tem as
    telas que mostram as duas linhas: no 5F 6/3 Bank round 1, 2 das 5), a que pode ser a mesma linha achada de novo, a
    linha vista menos vezes e, no empate, a mais tarde. A do primeiro duelo só sai se não há outra."""
    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None:
                continue
            while sum(rk.kills.values()) > ROUND_KILLS:
                lead = rk.first_event()
                evs = [fe for fe in rk.events if fe.kind == "kill" and rk.kills.get(fe.who, 0) > 0]
                if evs:
                    fe = min(evs, key=lambda e: (e is lead and e.count == 1,
                                                 not (e.filled or e.last or e.late or e.by_line or e.extra),
                                                 _last_unit(e)[0], e.count == 1 and not _is_copy(e, evs),
                                                 _last_unit(e)[1], -e.t))
                    i = next(k for k, e in enumerate(rk.events) if e is fe)
                    if fe.count > 1:
                        rk.events[i] = replace(fe, count=fe.count - 1)
                    else:
                        del rk.events[i]
                    who, t = fe.who, fe.t
                else:                            # (a soma não veio de eventos: a do TAB)
                    who, t = max(rk.kills, key=lambda w: (rk.kills[w], -NAMES.index(w))), None
                rk.kills[who] -= 1
                if not rk.kills[who]:
                    del rk.kills[who]
                rk.over.append((who, t))


BLIND_S = 180.0           # a fase de ação dura até 3 min: os últimos segundos do round, em que o feed tem que ser lido ...
BLIND_MIN = 0.9           # ... e a parte deles sem tela lida que faz das kills "?", mesmo com alguma linha nossa vista


def mark_unread(maps, kills: dict) -> int:
    """Depois de tudo, o round em que quase nada foi lido também fica com "?" nas kills (``RoundKills.not_read``). Pedido do
    analista (23/12): "essas coisas incertas ai ele poe "?" que depois eu dou um ctrl f na interrogacao e verifico
    manualmente". O ``_not_read`` cuida do round sem nada nosso; aqui entram os 2 que ele deixa passar:

    - com alguma linha nossa, mas quase toda a ação (os últimos BLIND_S) sem tela lida: a kill vista no fim não diz o que
      houve antes dela, nem quem fez o 1º duelo;
    - sem nenhuma linha do feed, nem as deles, nem mensagem do jogo, onde não se sabe o trecho sem leitura: a live de uma
      tela só e as leituras de antes da ``presenca`` (0.17.15). Todo round jogado tem linhas.

    O round lido em que ninguém nosso matou continua com 0, e o que já tem as 5 kills, ou os números do TAB, não entra.
    Quantos rounds entraram.

    Nos 2.618 rounds do treino, os que mais ficaram sem leitura são DZ ACAD 7/13 Chalet round 1 (0,96 da ação) e 5F 8/17
    Bank round 1 (toda), e os 2 já saem no ``close_counts``; o seguinte tem 0,64 (M80 5/26 Fortress round 1), e as kills
    dele valem."""
    tiles = set() if "ocr" in kills else set(tile_profiles(kills.get("telas")))
    presence = _read_presence(kills.get("presenca"), lent_spans(kills.get("telas")))
    births = sorted(float(ln["t"]) for ln in kills.get("linhas") or ())
    by_lines = "ocr" in kills or not kills.get("presenca")
    found = 0
    for ev, lo, hi, quiet in _windows(maps):
        rk = ev.kills
        if rk is None or rk.not_read or sum(rk.kills.values()) >= ROUND_KILLS:
            continue
        # (o TAB confirma o 0 ou deu as kills; as que ele mostra e o round não ficou com elas não confirmam nada)
        if rk.tab is not None and (rk.feed_kills is not None or not any(rk.tab["kills"].values())):
            continue
        if rk.redone is not None:           # (as kills são as do round refeito, como em ``close_counts``)
            lo, quiet = max(ev.t_end, rk.redone - ROUND1_MAX_S), QUIET_S
        end = ev.t_start if rk.redone is None else rk.redone
        start = max(lo + quiet if lo + quiet < end else lo, end - BLIND_S)
        if end <= start:
            continue
        # (a linha nascida no meio do trecho diz que ele foi lido)
        gaps = [(a, b) for a, b in _unread(presence, tiles, start, end)
                if bisect_right(births, a) >= bisect_left(births, b)]
        if sum(b - a for a, b in gaps) >= BLIND_MIN * (end - start):
            if (any(a <= max(start, end - PLANT_LEFT_S) and b >= end for a, b in gaps) and rk.objective == ()
                    and our_objective(ev.result, *for_decision(ev)) is None):
                rk.objective = None        # (como em ``close_counts``: ninguém viu se houve plant)
        elif by_lines and not rk.events and bisect_left(births, start) == bisect_right(births, end + LATE_S):
            gaps = [(start, end)]
        else:
            continue
        rk.unread, rk.not_read, rk.start_cut = gaps, True, bool(rk.events) or rk.start_cut
        found += 1
    return found


def _blind_doubt(ev) -> str | None:
    """O aviso do round com alguma linha nossa e quase toda a ação sem leitura (``mark_unread``), com as kills que apareceram
    no resto dele (Falcons 11/5 Clubhouse round 8: 4 nos últimos 11 s): na planilha elas são "?", e só aqui dá para vê-las."""
    from .video import format_time

    rk = getattr(ev, "kills", None)
    if rk is None or not rk.not_read:
        return None
    if rk.end_unseen or rk.part_unseen:
        return _unseen_doubt(rk)
    if _nothing_ours(rk):
        return None
    seen = ", ".join(f"{w} {rk.kills_of(w)}" for w in NAMES if rk.kills_of(w))
    return (f"{UNREAD_KILLS}: quase toda a ação do round ficou sem leitura do feed ("
            + ", ".join(f"{format_time(a)} a {format_time(b)}" for a, b in rk.unread) + ")"
            + (f"; as kills que apareceram no resto: {seen}" if seen else ""))


def _last_unit(fe: FeedEvent) -> tuple[int, int]:
    """A prova da kill mais fraca do evento: (telas que a mostram, vezes que a linha dela foi vista). Com 2 kills juntas
    (``count``), a 2ª é a das telas com 2 linhas, e a linha é a menos vista."""
    if fe.count == 1 or not fe.lines:
        return fe.tiles, max((ln.seen for ln in fe.lines), default=0)
    tiles = [ln.tile for ln in fe.lines]
    return sum(tiles.count(t) >= fe.count for t in set(tiles)), min(ln.seen for ln in fe.lines)


def _over_text(rk: RoundKills) -> str:
    from .video import format_time

    gone = ", ".join(who + (f" às {format_time(t)}" if t is not None else "") for who, t in rk.over)
    return (f"o feed deu {sum(rk.kills.values()) + len(rk.over)} kills do time no round e o máximo é {ROUND_KILLS}: "
            f"saiu a mais fraca ({gone})")
