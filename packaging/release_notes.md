## Novidades nesta versão

- **Nome de adversário "?" agora vem com mais sugestões na folha final.** Quando o próprio programa releu o nome no kill feed, mas não teve certeza para preencher, a folha mostra "o programa releu: ..." ao lado da imagem. Funciona mesmo sem a IA do Google.
- **Duas kills quase juntas:** a folha mostra os nomes que o programa releu perto dali, para você ver na imagem qual é qual.
- **É só sugestão para você confirmar.** Nenhum nome é preenchido sozinho por causa disso, e nada disso vai para planilha nenhuma.
- **É só isso que muda.** A leitura das lives e o envio para a planilha continuam iguais aos da 0.17.72. Não precisa colar o código no Google de novo por causa desta versão.

### Versão 0.17.72

- **Scrim nova com um clique só.** Se a partida ainda não está na Homepage, o mesmo Gravar grava as três abas: Dados das Taticas, Kill Timings e Homepage. Não precisa mais clicar em Gravar outra vez na janela da Homepage.
- **Ele para e mostra antes quando há o que decidir:** linha já começada na Homepage, dúvida ou valor diferente. Partida que já está completa lá não é gravada de novo.
- **Mais casos de linha começada viram pergunta,** em vez de uma linha repetida: placar sem o mapa, mapa digitado errado ou só parte dos bans.
- **A janela separa o que entrou do que falta.** "Na Homepage (scrim nova)" mostra o que foi gravado, e "Falta gravar na Homepage" mostra o que ainda espera você.
- **Desfazer este envio** tira só o que entrou, tanto com a Homepage gravada junto quanto com ela parada. Ele aparece nas duas janelas.
- **Nada é gravado sem o clique em Gravar,** nem quando o Google está ocupado na hora da prévia.
- **É só isso que muda.** A leitura das lives continua igual à da 0.17.71. Não precisa colar o código no Google de novo por causa desta versão.

### Versão 0.17.71

- **Folha final da rodada (nova).** Uma página só com todas as lives do conjunto: o que bateu, se cada live pode ser enviada e, se não pode, o que travou. Abra no botão "Abrir folha final", embaixo de "Abrir planilha geral". Ela também fica na pasta do conjunto, como `folha_final.html`.
- **Uma lista só de perguntas.** Cada "?" aparece uma vez, com o link no segundo certo, separado em "Só você sabe" e "Olhe a imagem". O que você marcar com "Já vi" na aba Alertas entra quando você abre a folha de novo.
- **Explica o que costuma gerar dúvida,** como pausa longa, round cortado e "só 4 kills nossas".
- **Nome de adversário que a IA do Google leu** aparece na folha como sugestão, para você confirmar. Não vai para planilha nenhuma.
- **Hora das kills: arquivo estragado agora tem aviso.** Se o `relogio.json` da live estiver corrompido ou preso em outro programa, o programa diz isso e o que fazer. Antes a hora das kills ficava de fora sem explicação.
- **Aba Alertas: a live em que a gravação dos alertas falhou** não aparece mais como "rodada antes da 0.17.62". Ela diz que os alertas não foram gravados, e por que isso pode ter acontecido.
- **É só isso que muda.** A leitura das lives e o envio para a planilha continuam iguais aos da 0.17.70. Não precisa colar o código no Google de novo por causa desta versão.

### Versão 0.17.70

- **Desfazer agora tira a linha da Homepage.** As colunas de conta ("our points", "Enemy Points" e "W L T") eram vistas como edição sua, e a linha ficava para trás. Agora, se a conta bate com o placar, a linha sai. Se você escreveu outro valor nela, ela continua protegida.
- **Desfazer espera o Google ocupado.** Se o pedido de antes ainda está rodando no Google, o programa espera uns 6 minutos sozinho e avisa na janela. Antes ele desistia em cerca de 1 minuto.
- **O "Link" novo da Homepage sai azul e sublinhado,** e não mais preto. Os que já estão pretos não mudam.
- **Para o "Link" azul, cole o código no Google de novo.** Abra o ⚙, clique em "Copiar o código", cole por cima do antigo no mesmo projeto, salve, e em Implantar > Gerenciar implantações > lápis escolha "Nova versão". O endereço continua o mesmo.
- **Se não colar,** tudo funciona igual, inclusive os dois consertos do Desfazer: só o "Link" novo continua preto.
- **É só isso que muda.** A leitura das lives continua igual à da 0.17.69.

### Versão 0.17.69

- **Planilha aberta no Excel: o envio por pasta não manda mais a análise antiga.** Antes, se a `planilha.xlsx` da live estivesse aberta quando a análise terminava, ela não era atualizada e ninguém avisava. Agora a nova fica ao lado, como `planilha_nova.xlsx`, e o registro avisa.
- **O que fazer nesse caso:** feche o Excel. No próximo envio da pasta a nova entra no lugar sozinha. Até lá, essa live não é enviada, e a janela diz por quê.
- **Se você salvar a planilha antiga depois da análise,** o programa não escolhe por você: diz quais são as duas e o que fazer.
- **O registro diz o motivo real de cada pedido à IA do Google:** uma linha por pedido, com o modelo, os segundos e o que aconteceu ("respondeu", "sem cota (acabou o dia)", "limite por minuto", "503/ocupado", "demorou"...). Os pedidos continuam os mesmos.
- **Erro que sumia agora aparece no registro,** com o nome da live e o que faltou: hora das kills, nomes dos adversários, personagens já lidos, fotos do kill feed e caixa-preta. Personagem que não deu para ler vai com "?", e não mais em branco.
- **Alertas que não foram gravados:** o registro avisa, e o envio da pasta pergunta antes.
- **É só isso que muda.** A leitura das lives e a gravação na planilha do Google continuam iguais às da 0.17.68. Não precisa colar o código no Google de novo por causa desta versão.

### Versão 0.17.68

- **A IA do Google gasta menos cota quando o Google está ocupado.** O pedido que volta com erro também conta na cota grátis. Agora, quando um modelo cai, o programa tenta só mais um. Se ele também cair, a live para de pedir e fica para depois.
- **Tentar de novo ficou mais espaçado.** Com a fila parada, são até 3 novas tentativas, cerca de 10, 30 e 60 minutos depois da última falha, começando pelos modelos que não caíram. Antes eram 6, a cada 10 minutos. Se um mapa passar, o resto da live segue normal e a espera volta para o começo.
- **Quanto economiza:** numa simulação com o Google fora o dia todo, os pedidos perdidos caem de 28 para 8 por live.
- **Pode demorar um pouco mais.** Com o Google falhando de vez em quando, a resposta da IA pode chegar uns minutos depois. Se ele ficar fora por mais de 1h40, a live fica sem a IA: use "Conferir uma pasta...", na aba Alertas.
- **É só isso que muda.** A leitura das lives, o que a IA recebe e o envio para a planilha continuam iguais aos da 0.17.67. O envio foi testado só numa planilha de mentira: no Google de verdade, comece por uma cópia.
- **Não precisa colar o código no Google de novo** por causa desta versão.

### Versão 0.17.67

- **Enviar para a oficial ficou seguro (pedido seu).** O clique agora só lê a planilha e mostra a prévia do que vai ser preenchido. Só o botão "Gravar" escreve. Fechar a janela na prévia não grava nada.
- **Desfazer um envio.** Botão na janela do envio e na janela principal. A planilha volta ao que era nas três abas. O que você mudou depois do envio fica como está, e a janela diz o que ficou.
- **A ligação com a planilha não se perde mais.** O que você colou fica guardado, mesmo se fechar no meio. Já ligado, o ⚙ não pede nada.
- **Scrim nova entra no lugar certo da Homepage,** pela data. Na dúvida fica no fim, e a janela diz por quê.
- **Aba nova "Regiões e Tiers" (pedido seu).** Cada time com o Tier e a região, cada um com a data em que começou a valer, agrupados por região. Dá para adicionar time novo.
- **O Tier entra sozinho no envio,** e a Region também, se a Homepage tiver a coluna "Region". Vale o do dia do jogo, só em célula vazia. Dá para aproveitar os Tiers que você já escreveu e preencher jogos antigos.
- **Precisa trocar o código no Google uma vez.** Abra o ⚙, clique em "Copiar o código", cole por cima do antigo no mesmo projeto, salve, e em Implantar > Gerenciar implantações > lápis escolha "Nova versão". O endereço continua o mesmo.

- **Perguntas do envio mais claras.** Time novo ou scrim nova: uma pergunta só por live. Com mais de um lugar possível, você marca qual, vendo uma célula sua de cada um. O mesmo mapa duas vezes no dia tem saída própria.
- **Defeitos do envio consertados:** linha repetida na Kill Timings quando enviava de novo, kill que o programa viu virando 0, linha que alguém escrevia durante o envio, filtro que sumia se o Google caísse no meio, e a sua Bomb da Kill Timings trocada sem perguntar.
- **Testado em 284 situações,** numa planilha de mentira: 273 certas. Em 9, alguém digita na planilha no instante exato da gravação, e o que a pessoa digitou pode se perder sem aviso. Em 2, acontece durante a ordenação da Homepage, e a janela avisa. Por isso, não mexa na planilha enquanto a janela estiver gravando.
- **Leitura: menos dúvida.** Nas 8 lives do seu último lote, 6 personagens errados ou com "?" saem certos, uma morte falsa do Kason some, um 1º duelo e kills são acertados e uma bomb que ficava "?" agora é lida. Os alertas "?" caem de 27 para 18.
- **Links:** o link do round abre no começo do round em mais casos.
- **Nada piorou.** Nessas 8 lives e nas 99 lives antigas dos testes, nenhum valor certo ficou errado.
- **Live já rodada:** os acertos da leitura só saem rodando o vídeo de novo.
- **Desfazer só vale** para envios feitos a partir desta versão.

### Versão 0.17.66

- **O programa diz se a live pode ser enviada (pedido seu).** No fim de cada live sai "Conferida: pode enviar para a oficial" ou "Olhe N rounds antes de enviar", com a lista curta: mapa, round, o que olhar e o clique que abre o YouTube no ponto.
- **Onde aparece:** embaixo dos botões do vídeo, na aba Alertas, numa aba "Alertas" nova da planilha do vídeo e no alto do resultado.txt. "Já vi" tira o round da lista.
- **O botão "Enviar para a oficial" usa a mesma conta.** Com round para olhar, ele mostra a lista e pergunta antes. Pasta de versão antiga vai como antes.
- **O que ele não teve como conferir sai escrito,** e aí ele nunca diz que pode enviar: live de uma tela só, round que não está no vídeo, personagens, bombs, bans ou relógio das kills que não foram lidos.
- **Ele conserta sozinho dois erros.** Depois de reler o kill feed, ele põe a kill que tinha faltado e acerta o 1º duelo que estava trocado. Só faz isso com prova forte: a linha lida em mais de uma tela e a conta do round fechando. O que mudou fica em "só para saber", com o link.
- **Nome do adversário que ficava "?":** quando a conta do round fecha e só sobra um nome possível, ele preenche. No último lote, 52 dos 94 "?" de nome saem preenchidos, e os 52 estão certos. Na dúvida continua "?".
- **"Ninguém plantou" errado:** se a lista de lances tem um plant ou um defuse nosso sem o nome de quem fez, o objetivo agora sai "?" com aviso, e não "ninguém".
- **Amaru** é reconhecida em mais rounds.
- **Três avisos novos:** personagem diferente do que estava escrito no cartão da escolha, W ou L que as mortes e o plant não permitem, e plant com hora impossível.
- **A IA grátis do Google confere as kills.** No fim da análise ela lê o kill feed de cada mapa sem saber o que o programa leu. Se ela vir uma kill ou uma morte nossa a mais, o round vira alerta "conferir", com o que cada um leu e o link. Se ela só deixou de ver uma linha, fica em "só para saber". Ela nunca muda valor nenhum.
- **Para ligar:** na aba Alertas, embaixo, cole a sua chave do Google e clique em "Testar chave" (uma vez em cada PC; o botão "Como pegar a chave" ensina). Sem a chave, tudo funciona como antes e nada sai do seu PC.
- **De graça, com um porém.** A cota grátis é por dia: quando acaba, o programa diz quais mapas ficaram sem a IA. Nunca clique em "Set up billing" no Google, nem use a chave de um projeto que já tenha cobrança. Só vão para o Google os recortes do kill feed, com os nicks dos dois times, nunca data, link ou planilha. No plano grátis o Google pode usar o que recebe, e gente de lá pode ver. Se não quiser isso, não ponha a chave.
- **Quanto ela acerta:** com os modelos bons do Google, em lives que ela nunca tinha visto, apontou os rounds errados que havia e não pôs "conferir" em nenhum round certo. Eram só 4 errados, pouco para ter certeza. Quando a cota dos modelos bons acaba, entra um mais fraco, e o que ele acusa fica em "só para saber". Live de uma tela só ainda não entra.
- **Demora:** cerca de 1 a 5 minutos por mapa, depois que a planilha já está gravada. Com o Google lento, a live espera uns 10 minutos, no máximo 17, e segue sem ela.

- **Nada piorou.** Refiz 98 lives antigas e comparei com a planilha: 5 rounds que saíam errados ou com "?" agora saem certos, e nenhum valor certo ficou errado. Em outros 5 rounds, o objetivo que saía "ninguém", errado, agora sai "?". Nas 21 lives da prova cega, que ficam só para medir, foram 2 rounds acertados e nenhum piorou.
- **"Pode enviar" foi testado.** Dessas 98 lives, 10 saíram com "pode enviar", e nenhuma tinha erro. Nas outras, mais da metade tinha no máximo 2 rounds para olhar.
- **O que ainda pede você.** Bomb que não aparece na live continua "?" e vira pergunta: ele nunca chuta. Por isso muita live ainda sai com 1 ou 2 rounds para olhar. E alguns erros podem passar sem aviso, como dois personagens trocados entre si.
- **Live já rodada:** o veredito e os consertos só saem rodando o vídeo de novo.
- **Não precisa colar o código no Google de novo** por causa desta versão.

### Versão 0.17.65

- **Muito menos alerta à toa (pedido seu).** Nas 16 lives do último lote, os alertas à vista caem de 71 para 12. Nenhum tipo de alerta foi desligado: o programa passou a ler melhor.
- **Personagens:** os 20 "?" de personagem desse lote agora saem com o nome certo.
- **Nomes dos adversários:** muito menos "?" na Kill Timings. O nome escrito na sala ajuda a ler o do kill feed.
- **Kills e mortes:** 4 rounds desse lote que saíam errados agora saem certos.
- **Relógio e plant:** a hora de lances e plants que ficava "?" agora é lida em mais rounds, e mais plants saem com o nome de quem plantou.
- **Live de uma tela só:** o lado (ataque ou defesa) também sai da mensagem de quem achou as bombs.

### Versão 0.17.64

- **Menos alerta à toa: remake (com o seu ok).** O round que só acendia porque a partida foi recriada ali passa para "só para saber". Se ele tiver qualquer outra dúvida, ou se o placar não confirmou o W/L, continua em "conferir". Nas 73 lives em que medi, 28 alertas descem, e o W/L estava certo nos 28. O amarelo do relatório e a lista "Conferir manualmente" não mudam.
- **Outlast 7/9 Lair fica com Kaid (decisão sua).** A sala foi recriada com a Mira no lugar dele. Se essa live for rodada de novo, sai Kaid e sem alerta. É uma exceção só desse mapa: nas outras lives, o ban lido de dois jeitos continua em "conferir".
- **Nenhum valor lido muda.** Esta versão só mexe em avisos.
- **Vale para as lives rodadas a partir desta versão.** As pastas prontas mostram os alertas como foram gravados.
- **Não precisa colar o código no Google de novo** por causa desta versão.

### Versão 0.17.63

- **Os 7 rounds em que a kill ou a morte saía errada sem aviso agora saem certos.** São SSG 10/7 Villa round 1 e Kafe round 2, Weibo 31/10 Fortress round 6, CAG 10/12 Clubhouse round 8, C9 9/23 Lair round 2, SSG 9/20 Fortress round 8 e M80 9/6 Bank round 8. Cada um foi acertado pela causa, então vale para qualquer live:
  - **Adversário matando adversário** não vira mais kill nossa quando o nome dele sai borrado.
  - **Três ou quatro kills seguidas:** a que as outras empurravam para cima antes de ser lida agora conta.
  - **A mesma linha do kill feed contada duas vezes**, quando outra entrava embaixo ou quando a tela congelava, conta uma vez só.
  - **Kill de antes do round**, do treino entre dois mapas ou de um replay antigo, não entra mais.
  - **A última morte do round** é lida mesmo em letra miúda, e o "YOUR TEAM HAS BEEN ELIMINATED" borrado agora é entendido: os 5 morreram.
- **O programa relê o kill feed linha por linha, como eu faço (pedido seu).** Terminada a live, ele lê cada linha de novo, "quem matou > quem morreu", sem olhar o que já tinha decidido, e compara. Onde as duas leituras não batem, sai um "conferir" na aba Alertas, com as duas e o segundo do vídeo.
- **Mais coisas que só eu pegava viraram alerta:** kill ou plant sem relógio, relógio que não bate com o vídeo, link que abre no round anterior, 1º duelo com prova fraca, plant ou defuse que não combina com as kills e ban em que a tela de revelação e os ícones discordam.
- **Menos alerta à toa.** A kill ou a morte que o programa só tinha visto numa tela, e que a releitura confirma, passa para "só para saber". E o mesmo erro não acende mais dois alertas.
- **O que ainda erra.** Em 3.107 rounds conferidos à mão, os com kill ou morte errada caíram de 38 para 11. Dos 11, 8 já acendiam alerta sem a releitura; com ela, que só existe em live nova, 10 acendem ou saem certos. Se você achar um erro sem alerta, me mande: ele vira conserto ou alerta novo.
- **Nada piorou.** Nesses rounds, nas 170 leituras antigas e nas 37 lives dos últimos lotes, comparei com a 0.17.62 célula por célula: nenhum valor certo ficou errado.
- **Live já rodada:** kills e mortes só mudam rodando o vídeo de novo, e a releitura também só existe em live nova. Nas pastas em que você já usou o "Relógio das kills", as horas são refeitas sozinhas no próximo envio.
- **Não precisa colar o código no Google de novo** por causa desta versão.

### Versão 0.17.62

- **Aba "Alertas" (pedida por você).** A conferência que eu fazia com o zip agora é do próprio programa. Quando o vídeo termina, ele confere a conta de cada round e mostra na aba o mapa, o round, o que leu, por que desconfiou e a hora. Dois cliques na linha abrem o YouTube naquele ponto. "Já vi" tira o alerta da contagem, e "Abrir uma pasta..." mostra os de um conjunto já rodado.
- **Três níveis.** **"?"** é o que ele não soube, e vai "?" para a planilha, como já ia. **"conferir"** é o que ele leu e achou estranho: o valor vai para a planilha, e o alerta diz qual round olhar. **"só para saber"** vem escondido; marque a caixinha para ver.
- **A bomb nunca é deduzida.** O nome que não é daquele mapa agora vira "?" com alerta, em vez de sumir calado. O cadeado só avisa que duas bombs não combinam; quem decide é você.
- **Caixinha "Scrim nova" na frente de cada link (pedida por você).** Marcada, o **Enviar para a oficial** preenche a "Dados das Taticas" e, em seguida, põe os mapas do vídeo na Homepage, no fim da tabela.
- **O lugar na planilha é sempre pelo mapa, pela data e pelo adversário.** Se os três batem, ele completa só o que está vazio: a scrim nova com as strats já digitadas cai no bloco certo. Se bate só uma parte, ele mostra as linhas e pergunta: é este bloco, ou é scrim nova e usa espaço novo. Nada é gravado antes da sua resposta.
- **Duas coisas que ele fazia sozinho agora viram pergunta:** abrir bloco para um mapa que não está na planilha (com a caixinha desmarcada) e usar o espaço reservado que só tem o time e o dia.
- **Tela baixa com letra grande:** a janela do envio sobe até caber inteira. Antes, a caixinha do mapa em dúvida podia sair cortada embaixo.
- **Live já rodada:** a pasta antiga não tem alertas gravados, e a aba avisa. Para ter, rode o vídeo de novo.
- **O que a conferência pega.** Em 1.121 rounds conferidos à mão, ela pede para olhar 117 ("?" ou "conferir"). Dos 24 com uma kill ou morte lida errada, 17 estão nesses 117; 5 só aparecem marcando "só para saber", e 2 não acendem nada.
- **Nada piorou.** Refiz as 170 leituras antigas e as 37 lives dos dois lotes seguintes e comparei com a 0.17.61, célula por célula (5.425 rounds): nenhum valor lido mudou.
- **Não precisa colar o código no Google de novo** por causa desta versão.

### Versão 0.17.61

- **A própria live aberta no navegador não atrapalha mais.** No TL 1/11 Chalet, quem gravava voltou ao mapa anterior no YouTube, e o "LOST ROUND 12" de lá tomou o lugar do round 12 de verdade, que saiu sem kill nem morte. Agora o programa vê que a contagem pulou do 4 para o 12 e depois seguiu no 5: o que só foi assistido não conta. Vale para qualquer live.
- **Navegador na frente no fim do round 1.** No Weibo 31/10 Border o banner do round 1 ficou escondido, e o programa pulava os rounds 1 e 2 inteiros. Agora o 2 é lido. O 1, que não tem o fim no vídeo, sai com "?" nas kills, e o aviso diz quais apareceram.
- **O que só foi assistido não corta mais o round seguinte.** Um banner de replay ou de live assistida fazia o programa ler só o pedaço do round que vinha depois dele.
- **Live já rodada:** só essas duas precisam rodar de novo (TL 1/11 e Weibo 31/10), para ganhar as kills e os personagens desses rounds. Na leitura antiga, o Chalet round 12 agora sai "?" em vez de 0.
- **Nada piorou.** Refiz as 166 lives antigas que dá para refazer, as 22 mais novas e as 15 do último lote, e comparei com a 0.17.60, célula por célula: só muda o Chalet round 12 da TL. Nas 885 leituras guardadas, ele também é o único round que muda.

### Versão 0.17.60

- **Duas kills quase juntas no fim do round contam as duas.** A segunda linha empurrava a primeira para cima antes de o programa ler o nome. No WC 22/5 Labs round 4 o Kason sai com 2 (saía 1), e no TL 3/11 Villa round 10 sai com 1 (saía 0).
- **Quem cai da partida é reconhecido mesmo com a imagem esticada.** No SSG 21/5 Labs round 3 a mensagem "Hotancold has left the game" passou batida e ele ficou vivo; agora sai morto. No mesmo round, os personagens de Atom, GMZ e Hotancold e quase todos os adversários, que saíam "?", agora saem.
- **O link do round 1 abre no começo da partida** quando há pausa nos bans ou a escolha de operador é de 30 segundos. No WC 22/5, o Fortress abria no meio dos bans. No Tryout 5/5 mudam também os links do Consulate round 7 e do Chalet rounds 4 e 11. Falta um caso: na Villa do TL 3/11 o relógio já aparece parado desde o começo, e o link do round 1 ainda abre uns 2 minutos e meio depois.
- **Trocar a grade do Discord no meio do round perde menos kills.** No FaZe 3/5 Chalet round 2 a do Kason tinha sumido; agora aparece. No Tryout 5/5 Labs round 1 a tela do GMZ ficou em tela cheia no fim do round: a morte dele agora sai, sem a hora. A 3ª kill dele só passou nessa tela, e o programa agora tenta ler a tela cheia, mas confira esse round.
- **Aviso grande do jogo por cima do kill feed não vira mais kill em dobro.** Era o "YOUR TEAM DROPPED THE DEFUSER". No Tryout 5/5, o Atom tinha uma kill a mais no Chalet round 12, e o Kason uma a mais no Labs round 10.
- **Plant que saía sem hora:** o deles no JJ 9/12 Bank round 1 (0:35) e o do Atom no Tryout 5/5 Border round 8 (0:06). No Labs round 7 do Tryout acontece o contrário: a hora de uma kill do Atom (0:05) era do replay e agora sai "?" (a certa é 0:08).
- **Live já rodada:** kills, mortes e links só mudam rodando o vídeo de novo. Já o nome do adversário que saiu "?" é procurado outra vez sozinho no próximo envio da pasta (no FearX 3/11 são 30 nomes a mais). Por isso, o primeiro envio de cada live em grade pode levar 1 a 2 minutos a mais.
- **Não precisa colar o código no Google de novo** por causa desta versão.
- **Nada piorou.** Refiz as 166 lives antigas que dá para refazer e comparei com a 0.17.59, célula por célula: mudou um round só, para melhor (SESH 16/6 Bank round 6, da prova cega: o GMZ, que saía vivo e com 2 kills, agora sai morto e com 1. No kill feed ele morre mesmo, e a kill que sobrou também é falsa: o certo é 0). Nas 22 lives mais novas mudaram só as células destes consertos.

### Versão 0.17.59

- **O cadeado agora vale na defesa também (ensinado por você).** A bomb de um round de defesa que ganhamos fica trancada nos 2 rounds seguintes, na lista dos votos. O FearX 3/11 Club round 11, que saía "?", agora sai CCTV. Só é escrita quando sobra uma única possível; senão, continua "?".
- **O link do round 1 abre no lugar certo quando a partida é refeita.** No C9 2/12, o Labs abria na partida que foi abandonada; agora abre poucos segundos antes do round de verdade. O mesmo na Villa do DZ 14/12, que abria 2 minutos antes.
- **Ícone novo do Doc (dezembro).** O programa conhece os dois, o antigo e o novo. Os bans já saíam certos; nos personagens de cada round, o Doc novo podia sair "?" ou com o nome de outro operador.
- **Mais cuidado com o cadeado no ataque:** ele tem que aparecer em 2 telas ao mesmo tempo, ou na lista de 2 rounds, antes de o programa escrever a bomb.
- **Live já rodada não muda sozinha:** para sair com estes acertos, ela precisa ser rodada de novo.
- **Não precisa colar o código no Google de novo** por causa desta versão.
- **Nada piorou:** refiz 166 leituras de lives antigas e as 14 lives mais novas, e comparei round a round com a 0.17.58. Nenhum resultado, placar, ban, kill, primeiro duelo, objetivo ou personagem mudou. Nas 14 novas mudaram só 4 links de round 1, e os 4 agora abrem mais perto do começo do round.

### Versão 0.17.58

- **Jogador que troca de lugar na grade no meio da live não atrapalha mais as kills.** O programa media a posição do kill feed só no começo. No Packer 17/12, três jogadores trocaram de lugar entre o 2º e o 3º mapa, e o Lair round 11 saiu GMZ 2 e Hotancold 1 (o certo é 1 e 2). Agora a tela que some e volta é medida de novo.
- **Primeira kill do round que se perdia:** três linhas entrando quase juntas no feed (JJ 11/12 Labs round 3, a do Hotancold) e a linha pequena, fraca em cada uma das 5 telas (FearX 3/11 Chalet round 5, a do Kason). As duas agora contam, e o 1º duelo sai certo.
- **Desativação com o nome errado:** no DZ 1/12 Kafe round 1, o ícone do GMZ apagou sem ele ter morrido, e o nome saiu Spiritz. Agora o programa confere em qual tela está o aparelho e usa o nome do replay; se as provas não combinam, sai "?".
- **Menos "?" nos personagens.** O jogo põe um fundo claro no ícone do dono da tela, e a marca amarela do defuser tampa um canto. O Nomad do GMZ (Packer 17/12 Border round 12) e o Capitão do Hotancold (Chalet round 3) agora saem.
- **Sala recriada sem a tela do lobby aparecer:** os rounds da sala nova não somem mais. A Villa do Shopify 18/12 parava no round 7; agora sai com os 12.
- **A bomb que ninguém achou sai do cadeado dos rounds seguintes (ideia sua).** A bomb de um round que perdemos no ataque fica trancada nos 2 rounds seguintes. Só é escrita quando sobra uma única possível; senão, continua "?".
- **O "?" da Bomb na "Kill Timings" acompanha a "Dados das Taticas":** você preenche numa aba e a outra se preenche sozinha. Vale também para o "?" que já está lá, no próximo envio daquela live.
- **Cole o código no Google de novo, uma vez,** para a Bomb acompanhar: no ⚙, Copiar o código; no Apps Script, no projeto do programa (não o do site), apague tudo, cole, salve e faça Implantar > Gerenciar implantações > lápis > Nova versão > Implantar. Sem isso, o envio funciona como antes, e a janela avisa.
- **Live já rodada não muda sozinha:** para sair com estes acertos, ela precisa ser rodada de novo. As que valem a pena vão na lista que te mando: Shopify 18/12, Packer 17/12 e JJ 11/12. Só o "?" da Bomb na "Kill Timings" se resolve num envio, sem rodar.
- **Nada piorou:** refiz 166 leituras de lives antigas e as 14 lives mais novas, e comparei round a round com a 0.17.57. Só muda o que estava errado ou com "?": 10 bombs, 11 personagens, as kills de 2 rounds, 1 desativação e as horas acima. Na prova cega, só 1 bomb, que era "?" e saiu certa.
- **Hora que faltava:** a da última kill, quando o round acaba logo depois dela, e a de um plant (FearX 3/11 Club round 3). Nas lives em que o "Relógio das kills" já passou, ela é refeita sozinha no próximo envio.

### Versão 0.17.57

- **A mesma kill não conta mais duas vezes no round.** A linha do kill feed que sai da tela e volta (ou que uma tela mostra atrasada) podia
  entrar de novo e dar uma kill a mais a um jogador e tirar de outro. Só acontecia nas lives rodadas até a 0.17.45.
- **Fogo amigo nas lives em grade antigas:** o TK que o programa contava como kill nossa deixa de contar (dos nossos e dos deles).
- Nas 166 leituras de lives que refiz, 11 rounds mudam; nas da prova cega, nenhum. Em 8, a imagem do feed confirma a conta nova. Nos outros 3 (Shopify 14/7 Consulate round 5, Five Fears 1/7 Border round 2 e Cloud9 16/6 Bank round 10), a repetida está provada, mas a kill que passa para o Kason é só muito provável: vale abrir. W/L, placar e bans são os mesmos.
- **Não precisa colar o código no Google de novo** nem rodar nada de novo por causa desta versão.

### Versão 0.17.56

- **O nome do adversário em cada kill e em cada morte, com a sigla, agora também na grade:** "Spiritz matou Kyno.DZ 2:20", "Spiritz morreu para Kyno.DZ 1:30". Sai do kill feed do próprio vídeo. Você não aponta nada e não há lista de nomes: quem troca de nick sai com o nick daquele dia.
- **O relógio do round em cada uma:** 99,5% das kills, mortes e plants de 16 lives saem com a hora. 11 horas que saíam erradas nelas foram consertadas.
- **O link direto no duelo:** cada linha do resultado.txt e do relatório abre o vídeo 5 segundos antes de a kill entrar no feed, e o da aba "Relógio das kills" abre com um clique. Conferi 322 no próprio vídeo, e todos abrem no duelo certo.
- **Os personagens do nosso time (Atom OP a Kas OP), agora também nas lives já rodadas** com várias telas, desde a 0.17.49. Conferidos a olho em 28 lives: 4.842 certos, 0 errados, 83 "?". A Kali saía Twitch no ataque: consertado.
- **Nas lives já rodadas, nada é baixado:** clique em "Relógio das kills" na pasta do conjunto e depois em "Enviar uma pasta para a oficial". Aqui levou de 2 a 5 minutos por live, só na primeira vez.
- **Um nome só por adversário em cada partida (pedido seu):** uma letra pode sair errada, mas "DOMan" e "DDMan" nunca ficam juntos na mesma partida. Vale na live nova, nas já rodadas e na "Kill Timings": o programa usa o nome que já está lá.
- **Na dúvida sobre quem foi, "?":** nas lives em grade, 9 de cada 10 linhas saem com o nome. A live borrada sai quase toda com "?" (Shopify 4/6, Outlast 4/6, Packer 5/6).
- **Na "Kill Timings",** o "Kyno" da versão passada vira "Kyno.DZ" sozinho. A hora que já está lá só muda se você marcar, e o nome de outro jogador que você escreveu também. Se você corrigir a letra de um adversário numa linha só, o próximo envio dessa partida põe o seu jeito em todas as linhas dele.
- **Não precisa colar o código no Google de novo,** se você já colou o da 0.17.55.
- W/L, placar, bans, kills, mortes, 1º duelo e objetivo são os mesmos: refiz 166 leituras de lives, e nenhuma mudou.

#### O que foi medido na 0.17.56

- **Nome certo ou errado:** 2.710 linhas conferidas em 31 lives em grade, contra a mesma partida em tela única ou a olho: 2.636 com o nome certo, 74 "?", 0 erradas.
- **Quantas linhas têm nome:** nas 54 lives em grade que tenho aqui, 6.009 de 6.625 kills e 5.708 de 6.346 mortes. Sem as 3 borradas, 95 de cada 100.
- **Prova cega dos nomes** (18 lives em grade, medidas com tudo pronto): 2.138 de 2.403 kills e 1.762 de 1.988 mortes com o nome. Em 2 delas dá para conferir pela tela única: 409 certas, 0 erradas. Uma, borrada (o 5F de junho), sai toda com "?".
- **Letra trocada:** numa live borrada, o nick do jogador certo ainda pode sair com uma letra errada. No Packer 19/5, "syic-" deve ser "sylo-". E no Falcons 5/11 saiu um nick que é só "Falcon", que não tive como conferir. Se achar um errado, me diga o round.
- **Live de uma tela só:** o nome vem do TAB, e o TAB às vezes sai com letra errada (no CAG 4/12, "DOMan" e "NIna"). Agora ele é conferido letra por letra com o kill feed e com a imagem: sai "DDMan.CAG" e "Nina.SCARZ". Se os dois não concordam, fica a melhor leitura, a mesma na partida toda. Se a 0.17.55 já pôs "DOMan" na "Kill Timings", essa partida continua com "DOMan" em todas as linhas (com a sigla), sem perguntar.
- **Relógio:** em 4.022 campos de 16 lives, os "?" caíram de 29 para 21; na prova cega (12 lives, 3.146 campos), de 34 para 17. Das 11 horas consertadas, 5 são do M80 23/6 Border round 1 (o plant de 2:13 saía 0:02); as outras, quase todas, mudam até 2 segundos. No sorteio de 385 vistos a olho, 382 estão certos no meio segundo e 3 têm até 1 segundo e meio de diferença.
- **Hora do vídeo nas lives sem o relógio:** quando uma kill entra logo depois de outra, a linha dela podia ser confundida com a de antes, e o link abria fora do duelo. Em 79 lances de treino assim, que dá para conferir pelas outras telas, 74 ficam no meio segundo certo (eram 22).
- **Personagens:** treino, 2.700 certos e 65 "?" em 16 lives; prova cega, 2.142 certos e 18 "?" em 12 lives. Nenhum errado nas duas.

#### O que ainda sai "?" (ou vazio)

- **Nome:** linha tapada ou borrada, morte que nenhuma tela mostrou no feed, dois nomes parecidos demais, e a live em que ele não separa os 5 jogadores. Live em grade de antes da 0.17.18 não tem as fotos do feed: fica toda com "?". Na live de uma tela só, sem o TAB aberto naquele mapa, muita linha fica com "?".
- **Hora:** a kill que nenhuma tela mostrou entrando (o link dela abre no começo do round), e a live em grade rodada antes da 0.17.49, que não tem a caixa-preta.
- **Personagem:** round em que a grade do Discord mudou de lugar, round sem a fase de ação na caixa-preta e personagem novo, que o programa ainda não conhece. A live de uma tela só que já foi rodada não ganha personagem.

- **Na "Kill Timings":** no round em que o programa tem uma pergunta para você, os nomes que faltavam entram; o resto fica como está até você responder.

O vídeo novo em grade leva uns 2 minutos a mais, no fim da análise (num computador lento, pode passar de 3).

### Versão 0.17.55

- **Coluna nova "Opponent", à direita de "Event", na aba "Kill Timings" e no "Relógio das kills":** quem o nosso jogador matou, ou quem o matou. Sai sem a sigla do time; "?" na dúvida; "TK" entre nossos.
- O nome só sai na live de uma tela só (com o TAB do jogador). Na grade fica "?". As lives de tela única já rodadas ganham o nome sem rodar de novo.
- **Cole o código no Google de novo, uma vez** (⚙, Copiar o código; no Apps Script, apague tudo, cole, salve e faça Implantar > Gerenciar implantações > lápis > Nova versão). Sem isso, os horários das kills não vão.
- No primeiro envio, a aba "Kill Timings" ganha a coluna J vazia e o que estava dali para a direita anda uma coluna. Se algo de fora lê essa aba por letra de coluna, ajuste.

### Versão 0.17.54

- **Bans: quando os ícones mostram os mesmos 2 operadores da tela de revelação em ordem trocada, vale a ordem da revelação.** Acontece quando a sala é refeita sem o lobby aparecer no vídeo (Five Fears 26/8, Kafe, nosso ATK: agora sai GRIM, SNA, ACE). O relatório avisa quando isso acontece.
- Nas lives conferidas, só essas 2 vagas mudam, e passam a bater com a planilha. W/L, placar, kills, 1º duelo, objetivo, bomb e personagens não mudam.
- O código que está no Google é o mesmo da 0.17.53: não precisa colar de novo.

### Versão 0.17.53

- **Relógio das kills:** cada kill nossa e cada morte nossa agora sai com o que o relógio do round marcava ("Spiritz kill 2:20", "Spiritz morreu 1:30"; depois do plant, "plant +0:12"), no resultado.txt, no relatório e numa segunda aba da planilha; a primeira aba não muda.
- **Nas lives já rodadas, o botão novo "Relógio das kills"**, embaixo de "Abrir planilha geral": escolha a pasta do conjunto, e ele faz a `relogio_das_kills.xlsx` sem baixar nada, lendo o relógio na caixa-preta de cada live (as rodadas desde a 0.17.49). As kills são as que já estão na planilha; sem a caixa-preta, a hora sai "?".
- **O "Enviar para a oficial" preenche também a aba "Kill Timings"**, uma linha por kill, morte e plant, na ordem da "Dados das Taticas". Nas lives já rodadas, clique primeiro em "Relógio das kills" para a pasta do conjunto e depois em "Enviar uma pasta para a oficial".
  - Quem matou e quem morreu são os da "Dados das Taticas", com o que você corrigiu lá. O programa só dá a hora, e "?" no que ele não viu. Se as kills de lá não são as que ele leu, a janela diz o round e a diferença.
  - Linha sem a hora é preenchida sozinha. A hora que já está lá só muda se você marcar, numa pergunta só por round.
  - Round com as kills "?" na "Dados das Taticas" espera você resolver: a janela diz quais são.
  - Durante o envio, não ordene a aba nem ponha ou tire linhas dela.
- **Round com as kills "?"** (quase nada do feed foi lido): no relógio, uma linha diz "kills do round: ?", e as que apareceram saem embaixo dela, com a hora. Round jogado de novo no remake: a hora é a do que valeu.
- **O programa agora lê com que personagem cada jogador nosso jogou em cada round, na defesa e no ataque.**
- **Defesa:** sai da escolha de operador, com o nome do personagem e o nick na plaquinha. Vale a última escolha: quem troca no fim sai com o personagem certo.
- **Ataque:** a tela da escolha nunca vale para o personagem, porque na dronagem ainda dá para trocar. O programa espera eles travarem ("operators locked") e lê os 5 ícones do lado do placar já na fase de ação, juntando todas as telas. Da tela da escolha ele só usa a ordem dos jogadores, para saber de quem é cada ícone.
- Fica nas 5 últimas colunas da planilha do vídeo: "Atom Personagem", "GMZ Personagem", "Hotancold Personagem", "Spiritz Personagem" e "Kason Personagem". Sai com a mesma sigla que você usa nos bans ("mir", "aza", "grim"...). O Sens, do ataque, é "sen", e a Sentry, da defesa, é "sent".
- **O "Enviar para a oficial" agora preenche também Atom OP, Gomez OP, Hot OP, Spi OP e Kas OP**, com a sigla.
  - Célula vazia (ou com "?") é preenchida sozinha.
  - Onde você já escreveu outro personagem, nada muda sem você marcar. É uma pergunta só por round, em "Personagens", e ela mostra só os jogadores que mudam. A troca é do round inteiro, porque dois jogadores nunca têm o mesmo personagem.
  - O que ele procurou e não soube vai como "?", nunca em cima do que você escreveu.
  - Com a mesma sigla em dois jogadores do round (uma sua e uma do programa, por exemplo), a janela manda conferir o round no vídeo.
- **A planilha oficial em inglês:** o envio e o gabarito entendem os títulos novos (Player, Objective, Ban 1 100T...) e os antigos, e "Attack" é o mesmo que "Ataque". O programa escreve o Side na língua que a aba já usa. A aba "Dados das Taticas" pode virar "Round Data", mas só depois de colar o código novo no Google.
- **Enviar dois vídeos da mesma partida de uma vez** (a grade e a tela única) podia parar tudo com "a planilha está mudando", quando um vídeo não soube a bomb ou as kills de um round e o outro soube. Agora um espera pelo outro, e vai até o fim.
- **Tropeço do Google no meio do envio:** quando ele falha e desfaz a gravação sem dizer por quê, o programa tenta mais uma vez antes de deixar o "?" ou o vídeo de fora.
- **"Round inteiro" (a linha "Not Played" ou "Not in the VOD"):** a pergunta agora mostra também o que você já tinha escrito na linha e que a troca apaga.
- **Cole o código no Google de novo, uma vez, antes de enviar para a oficial:** no ⚙, Copiar o código e Abrir o Google Apps Script; abra o projeto que você já criou (e não um novo), apague tudo, cole e salve; depois Implantar > Gerenciar implantações > lápis > Nova versão > Implantar. O endereço é o mesmo. Até lá, o "Enviar para a oficial" não grava, porque o código antigo não conhece os títulos em inglês da planilha (a janela avisa). Depois de colar, envie de novo o que já tinha ido: só os personagens e a hora das kills entram.
- **"?" quer dizer que ele viu e ficou em dúvida:** as telas discordam, o nome não deu para ler, dois personagens ficaram parecidos demais, ou o nick não é de nenhum dos 5 (alguém jogando no lugar de um titular). Dá para achar com Ctrl+F. Vazio quer dizer que ele não viu.
- As lives já rodadas não têm os personagens: é preciso rodar o vídeo de novo. Ao enviar uma pasta antiga, essas 5 colunas ficam como estão, sem nem um "?".
- **Link do round:** em pasta de versão antiga, o round que não está no vídeo repetia o link do round seguinte. Agora fica vazio, e no envio para a oficial ele também vai sem link.
- **Duas kills seguidas que viravam uma.** Quando uma linha do kill feed some e outra entra no mesmo lugar no mesmo instante, o programa via uma linha só, comprida. Agora ele lê também a segunda metade dela. No 5F 2/8 Chalet r5 o GMZ passa de 2 para 3 kills, e no C9 29/5 Fortress r8 o Atom passa de 1 para 2: os dois rounds agora fecham a conta certa.
- Esse conserto vale para live rodada na 0.17.48 ou mais nova: as antigas não guardaram essa parte da linha.
- **Morte inventada na linha da própria kill.** No Packer 1/6 Labs r3 e r10, a linha "Hotancold matou" também era lida como "Hotancold morreu". As duas mortes saem.
- **Sala recriada com os bans em outra ordem:** se os operadores são os mesmos, agora vale a ordem da sala inicial, como você decidiu. Com operador diferente, ou se a ordem inicial não aparece no vídeo, vale a da sala nova. O relatório avisa quando isso acontece.
- Nos 10 mapas das lives de treino em que a planilha tinha a ordem da sala nova (o WC 22/5 Clubhouse, que já dava ERROU, era um deles), ela já foi trocada para a inicial em 23/12, como você pediu: o "Gabarito bans" bate. O DZ 7/12 Lair também passa a bater.
- Na ordem dos bans, três blocos ainda dão ERROU: o M80 15/6 Fortress (bans de defesa deles), em que a planilha ainda tem a ordem da sala nova; o Kafe do Five Fears 26/8 (nossos bans de ataque), em que o programa ainda sai SNA, GRIM, ACE e o certo, que você confirmou, é GRIM, SNA, ACE (fica para a próxima versão); e o SSG 4/5 Chalet (nossos bans de defesa), que já dava ERROU e continua.
- **Quem mata dois quase ao mesmo tempo tem as duas kills contadas** (M80 27/8 Bank round 3 e Labs round 7).
- **Mensagem do jogo não vira mais kill nem morte:** "X has left the game", "Friendly Fire turned off until Action Phase" e "X has found the bombs". E a morte que só ficou 1 segundo na tela, no fim do round, agora conta.
- **Round em que o kill feed não foi lido sai com "?" nas kills**, e não com 0.
- **Round jogado de novo no remake da segunda metade:** o placar prova que ele foi refeito, e nada da tentativa abandonada conta (DZ Acad 13/7 Chalet round 9).
- **Quando alguém cai e a grade muda de tamanho por um ou dois minutos,** o programa agora lê o kill feed das telas novas, se uma linha do feed ou o nick do card confirma de quem é a medida (SR 31/8 Bank round 4: aparece o primeiro duelo perdido pelo GMZ). Sem essa confirmação, a tela continua sem leitura. Vale para live rodada de novo.
- **Quem plantou:** no 5F 26/8 Villa round 9 agora sai o Hotancold, e no 5F 20/8 Fortress round 5, o Kason. Antes os dois saíam Atom, por causa do ícone do vizinho.
- **Bomb do ataque pela lista da tela de escolha (LOCATIONS):** o losango laranja é a bomb achada, e o cadeado, uma que não pode ser. Vale para live rodada de novo. A bomb que ele não achou sai "?", e não vazia.
- **Exceções que você deu:** M80 21/6 Kafe round 1 (GMZ 2, Hotancold 1, Kason 2) e CAG 4/11 Bank round 7 (quem desativou foi o Hotancold).
- **Conferência nas 168 lives:** nenhum round que a 0.17.52 acertava ficou errado. A ordem dos bans dos mapas acima mudou por decisão sua, e a planilha já acompanha. W/L e placar não mudam em nenhuma. Na prova cega, 4 células que saíam erradas agora saem certas.

### Versão 0.17.52

- **As kills de um round viraram uma pergunta só no "Enviar para a oficial".** Antes era uma pergunta por jogador, e marcar só uma podia deixar o round com 6. Agora a janela mostra o round dos dois jeitos (na planilha "GMZ 2, Spiritz 1, Kason 2"; no programa "Atom 1, GMZ 2, Spiritz 1, Kason 1") e troca o round inteiro ou não troca nada.
- **O programa nunca grava kills que façam um round passar de 5.** É uma trava na hora de gravar. Se você já tinha digitado mais que isso, ele não aumenta.
- **Quem não matou leva 0**, em vez de ficar vazio. Vale também para o round que você preencheu e deixou alguém em branco.
- **Round sem kill e sem morte é vazio, e o programa preenche.** O Objetivo que você já marcou nele (as bolas laranjas) não sai do lugar: se o programa não achou ninguém, ele nem pergunta. Se viu outro jogador, aparece separado, em "Objetivo já marcado", e o "Marcar todas" não o marca.
- **O que o programa não soube vai como "?"**, para você achar e conferir: as kills do round em que a conta não fecha ou que não foram lidas, o Objetivo sem saber de quem, a Bomb da defesa e o W/L não lidos. As kills e o Objetivo só ganham "?" em round vazio, nunca no que você já preencheu.
- **Para achar os "?":** Ctrl+H (Localizar e substituir), procure `?` e marque "Corresponder todo o conteúdo da célula". Sem isso ele para também nos links do YouTube, que têm "?". Não aperte "Substituir".
- O 1º duelo não lido fica em branco, com aviso: as listas de OPK/OPD e Nome da planilha não aceitam "?".
- Se alguém mexer num round da planilha enquanto o programa grava, ele não grava por cima: lê de novo e pergunta.
- **Dois vídeos da mesma partida (grade e tela única)** nunca marcam dois jogadores no Objetivo do mesmo round.
- O código que está no Google é o mesmo da 0.17.51: não precisa colar de novo.
- W/L, placar, bans, kills, 1º duelo, objetivo e bomb não mudam em nenhuma live.

### Versão 0.17.51

- **Botão "Enviar para a Homepage" em cada mapa.** Vai só aquele mapa. É separado do "Enviar para a oficial" e só mexe na aba "(Scrim) Homepage".
- "Enviar todos para a Homepage" manda todos os mapas do vídeo. "Enviar uma pasta para a Homepage" mostra a lista dos mapas, e só vão os que você marcar.
- Cada mapa entra na primeira linha livre, do jeito que você escreve: data, time, mapa, ATK, DEF, os 12 bans, RESULT e o Link no começo do mapa. Os ícones dos bans aparecem na linha nova.
- Mapa que já está lá só ganha o que estiver vazio. O que tem outra coisa aparece na lista, e só troca o que você marcar.
- Ban que não deu para ler vai como "?", e a janela diz qual. Quem não baniu vai como "-".
- **O Tier não é mais preenchido**, nem na Homepage nem na "Dados das Taticas". As caixinhas (OPK & OPD, Bomb Stats...) também ficam para você: a linha nova entra com elas desmarcadas.
- Placar com round faltando ou sem o lado fica em branco, com aviso: melhor você digitar o certo do que corrigir um errado.
- Time que nunca apareceu na Homepage ou dúvida sobre a linha: a janela pergunta antes de gravar. Vídeo sem data e mapa sem nome não vão, e ela diz o motivo.
- **Se você já ligou o programa à planilha, atualize o código uma vez:** no ⚙, Copiar o código e Abrir o Google Apps Script; abra o projeto que você já criou (e não um novo), apague tudo, cole e salve; depois Implantar > Gerenciar implantações > lápis > Nova versão > Implantar. O endereço é o mesmo. Até lá, o "Enviar para a oficial" continua funcionando.
- **Enviar para a oficial, mesmo mapa duas vezes no vídeo:** quando a janela diz "bloco novo" e você marca "Enviar este mapa", ele vai para esse bloco. Antes podia ir para o bloco do outro mapa igual.
- W/L, placar, bans, kills, 1º duelo, objetivo e bomb não mudam em nenhuma live.

### Versão 0.17.50

- **Bomb em dúvida sai "?".** Na defesa, se só uma tela da grade ainda mostrava a bomb no fim da escolha, o time pode ter trocado depois, e o programa não chuta mais (CAG 11/4 Villa r10). Vale o mesmo quando as telas discordam ou quando fica em "RANDOM" até o fim. O "?" nunca é enviado para a oficial.
- Medido nos 23 rounds de defesa de treino que tenho em vídeo: todos continuam com a bomb, nenhum virou "?".
- **Troca da bomb nos últimos segundos:** vale a que aparece depois, mesmo se mais telas mostraram a antiga.
- **Round refeito no remake:** quando as kills são as do refeito, a bomb também é. E o refeito começa na tela de abertura dele: o que foi jogado num jogo recriado e abandonado no meio não entra (Tryout 5/07 Fortress r8).
- **M80 6/21 Kafe r1:** o 1º duelo não aparece no vídeo e entra como exceção, OPK do Gomez, como você pediu.
- W/L, placar, bans, kills, 1º duelo e objetivo das outras lives não mudam.
- A live analisada na 0.17.48 ou na 0.17.49 continua com a bomb que saiu nela: para valer a regra nova, analise de novo antes de enviar.

### Versão 0.17.49

- **Nenhum round passa de 5 kills nossas.** É uma trava no fim de todos os caminhos: se a leitura der 6, sai a mais fraca e o round ganha um aviso. No envio para a oficial também: pasta antiga com mais de 5 não manda as kills nem as mortes daquele round.
- **Quem sai da partida conta como morto**, menos no último round: ali, quem estava vivo e saiu fica vivo, como você decidiu. O último round do mapa agora é lido até o fim.
- **Grade pequena.** Com a lista de canais do Discord aberta, as telas ficam com uns 500 px, e o kill feed inteiro era pulado (CAG 11/4 Villa r9 e r10, FearX 11/3 Chalet r4). Agora é lido.
- **Mortes deles sem kill nossa.** Fogo amigo, queda ou explosivo do outro time: o programa acha a linha no feed e avisa a hora, em vez de dizer "falta 1 kill". Se foi na abertura, o round vai para a planilha dos TKs deles.
- **Tela única.** Linha emendada com duas kills, o TAB aberto no começo do round e as fotos da barra de cima (os 10 ícones) para o primeiro duelo que veio antes da primeira linha do feed.
- **Bans na sala recriada.** Quando a partida é recriada no meio do mapa, vale a ordem dos bans do jogo novo, como na sua planilha. E os ícones são comparados também com 140 fotos tiradas das próprias lives.
- **Último round que não foi jogado** (o outro time saiu na preparação) não entra no placar: SR 8/31 Fortress volta a 4x7.
- **Round refeito no remake:** se o original acabou sem duelo porque o outro time saiu, as kills são as do refeito.
- **Caixa-preta.** Cada live guarda pedaços pequenos do vídeo dos momentos que importam (uns 20 MB), em `<conjunto>/caixa_preta`, fora das subpastas de 4. Serve para consertar um erro depois sem rodar a live de novo. Não precisa mandar, só se eu pedir.
- **Contra a 0.17.48, 50 lives recentes de treino:** bans 1649 → 1656 de 1668, rounds de kills inteiros 609 → 615 de 625, 1º duelo 1460 → 1463 de 1476, Kills +5 células, Died +4.
- **Prova cega** (13 lives, separada): rounds de kills inteiros 220 → 221 de 239, Kills +1; 1º duelo igual, 372 de 383.
- **Lives antigas (105):** 1º duelo no treino 450 → 451 de 483; cega igual, 262 de 300.
- **Nenhuma célula saiu de certa para errada**, no treino ou na cega. Rounds com mais de 5 kills: 4 → 0, nas 168 lives.
- Isso é com as leituras que já existem. Grade pequena, fotos novas dos bans, fim do último round e linha emendada só aparecem rodando a live de novo.

### Versão 0.17.48

- **Botão "Enviar para a oficial".** Em cada vídeo pronto, e "Enviar uma pasta para a oficial" embaixo da planilha geral. O que está vazio na aba "Dados das Taticas" é preenchido sozinho, na coluna e na linha certas. Mapa que ainda não está lá entra no espaço reservado do dia ou no primeiro bloco livre.
- O que já tem outra coisa aparece numa lista, com o que está na planilha e o que o programa leu, e só troca o que você marcar.
- Na primeira vez são uns 5 minutos para ligar com a planilha (a janela mostra os passos). Ela continua privada: quem escreve é um script do Google na sua conta, que só responde ao seu programa. O teste do final só lê.
- Na dúvida sobre qual é o mapa (outro dia, time que nunca apareceu, W/L que não batem), nada dele é gravado antes de você dizer sim. Fórmulas, bans, Strat, HIGHLIGHT, "OP" e "1vX" nunca são tocados.
- **Coluna Bomb.** Na defesa, lida embaixo da escolha de operador. No ataque, só pelo aviso "BOMBS FOUND"; sem o aviso fica vazia, como você decidiu. Sai na planilha de resultados e vai para a oficial pelo botão. Live já rodada precisa rodar de novo para ganhar a Bomb.
- Bomb contra a sua planilha: treino 282 certas, 3 diferentes e 2 sem leitura; prova cega 78 certas, nenhuma diferente e 1 sem leitura (rounds de defesa). No ataque, 8 de 8 certas nos 12 rounds de 2 vídeos conferidos; os outros 4 não têm o aviso.
- **Coluna "Link do round"**, no fim da planilha de resultados: o vídeo no começo de cada round.
- **Kills: rede nova e regras gerais.** A rede que lê as linhas do kill feed foi treinada de novo, só com lives de treino.
- Regras novas de kills: a linha com pouca certeza fica com o nome que as outras telas leem; quem mata e quem morre trocados são corrigidos; a mesma linha achada de novo não vira outra kill; um round não passa de 5 kills; quem sai do jogo com o round valendo conta como morto; round sem o aviso do resultado é separado do seguinte.
- **Contra a 0.17.47, 50 lives recentes de treino:** rounds de kills inteiros 586 → 609 de 625, 1º duelo 1448 → 1460 de 1476, Kills +20 células, Died +5.
- **Prova cega** (13 lives, separada): rounds de kills inteiros 192 → 220 de 239, 1º duelo 366 → 372 de 383, Kills +26 células, Died +9.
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

### Versões anteriores

As notas das versões até a 0.17.25 estão na página de cada versão (Releases do GitHub).
