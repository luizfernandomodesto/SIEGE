# R6 Rounds: regras do projeto

- O analista escreve em português; responda em português.
- **Memória do projeto** (pedido do analista, 17/12): o repositório privado
  `luizfernandomodesto/siege-memoria` guarda os aprendizados, as tentativas que falharam, as
  pendências, os números de cada versão e as ferramentas de conferência. No começo da sessão,
  se ele não estiver na sessão, anexe com add_repo e leia o `README.md` dele; antes de mexer
  numa área, leia o arquivo dela em `aprendizados/`. Depois de cada conserto, bateria
  conferida ou decisão do analista, atualize a memória e envie direto na `main` dela.
  Nada de dados da planilha vem de lá para cá (este repositório é público).
- **Live que o analista diz que ficou perfeita vira teste.** Coloque o zip da
  pasta do vídeo em `tests/lives_reais` com:

  ```bash
  python tests/add_live.py <zip> <nome_do_caso>
  ```

  Zip de uma subpasta do conjunto (`junho_parte_1`, até 4 vídeos, desde a 0.17.16): diga qual
  vídeo com `--video <id do YouTube>`.
  Se ele apontar um mapa errado, grave o certo com `--certo Mapa=WLWL...`: o
  teste fica cobrando o certo até a correção. O que tem que ficar igual entre
  versões é o **resultado** (mapa e W/L de cada round); a forma de detectar
  pode mudar.
- Nenhuma versão é publicada se uma live conferida mudar de resultado
  (`tests/test_lives_reais.py`, mais os casos reais montados à mão em
  `tests/test_rounds.py`).
- **Versão nova nunca erra o que a versão antiga já acertava** (regra do analista, vale
  para tudo: W/L, placar, bans, kills, primeiro duelo e objetivo). Antes de publicar,
  refaça os lotes que ele já rodou (as pastas com `leituras.json.gz`) com o código
  publicado e com o novo e compare round a round, célula por célula, com o gabarito:
  nenhuma célula pode sair de certa para errada. Round que mudou e não tem gabarito é
  olhado um a um (a conta do round tem que fechar) e avisado a ele.
- **Nenhum round tem mais de 5 kills do nosso time** (regra do analista, 22/12: "é inadmissível"): são 5
  adversários. `killfeed.cap_kills` é o último passo da análise e da refação; não tire nem ponha regra
  de kills depois dele. A conferência (`conferencia.py`, aba "Alertas", 0.17.62) vem depois e **só marca**: não
  muda nenhum valor lido. Regra nova nasce "conferir" ou "só para saber"; só passa a gravar "?" depois de medida
  (treino e cega separados) e com a palavra dele, vendo a lista das células certas que ela apagaria.
- **O programa tem que ser igual a mim** (regra do analista, 29/12: "Voce precisa fazer o programa ser igual voce, ou seja, os erros que voce consegue pegar, o programa também tem que pegar e
  fazer certo, ou pelo menos me dar um alerta"): todo erro que a sessão achar conferindo um lote vira conserto pela causa geral ou, no mínimo, um alerta "conferir" na aba "Alertas" ("só para saber"
  não conta, porque vem escondido). Alerta demais também é ruim: meça quantos rounds certos a regra acende, treino e cega separados. Correção feita à mão sem conserto nem alerta fica anotada em
  `pendencias.md` da memória até ter um dos dois.
- **O lugar na planilha é sempre pelo mapa, data e adversário** (regra do analista, 28/12): "Pode ser que as linhas
  livres sejam de outras scrims, cara. Ele tem que verificar sempre o mapa, data e nome do adversário". Nunca use
  uma linha livre pela posição; bateu só em parte, o programa pergunta e não grava nada antes da resposta.
- **Quem sai da partida conta como morto** (regra do analista, 22/12), menos no último round dela e no
  remake: no último round, quem saiu vivo continua vivo.
- **Nunca deduzir a bomb; na dúvida, sempre falar com ele** (regra do analista, 27/12: "pare com isso de tentar
  deduzir. Na dúvida sempre me fale"; e depois: "deduzir relógio eu não ligo, só não deduza bomb"): a bomb que
  não apareceu na live fica "?" e vira pergunta para ele, com o link do round e o que dá para ver. Palpite nunca
  é gravado como resposta, nem avisando depois. O cadeado (regra ensinada por ele) só decide quando sobra uma
  bomb só; sobrando duas ou mais, é "?" e pergunta. Relógio de kill, morte ou plant pode ser aproximado.
- Mudança só de velocidade não pode alterar nenhuma decisão: os vídeos
  sintéticos têm o "gabarito congelado" (`tests/golden.py`).
- A planilha de gabaritos nunca entra na análise: só é lida depois, para comparar.
  Ela é a planilha online que o analista vai atualizando: para conferir, baixe a versão
  do dia pelo link que ele passou no chat e guarde fora do repositório (o link e o id
  dela nunca entram no repositório nem nos testes).
- **Duas planilhas online** (ensinamento do analista, 17/12): a **oficial** (a do time, onde
  ficam as caixinhas de objetivo) só se edita com a autorização dele, e só no que ele pediu;
  a **espelho** (a de gabaritos acima, uma cópia que se atualiza sozinha) se consulta à
  vontade, sem pedir. Antes de lembrar o analista de atualizar algo na planilha, consulte a
  espelho do momento: ele vai atualizando sozinho. Link, id e gid das duas nunca entram no
  repositório (detalhes em `aprendizados/11_planilhas_online.md` da memória).
- **Prova cega** (pedida pelo analista em 16/12): 1 de cada 4 lives com gabarito fica
  separada só para medir. Nenhuma regra, limiar ou molde é ajustado olhando os rounds
  dela; ela entra na nota de cada versão (dada ao analista separada da nota das outras)
  e na conferência "nunca piorar". Se uma live cega piorar, desfaça a causa ou mude a
  regra geral conferida nas outras lives; nunca ajuste para ela.
  Sorteio: dentro de cada mês, as lives na ordem do sha256 do id do vídeo (os 11
  últimos caracteres do nome da pasta), posições 0, 4, 8... Live que chegar depois é
  cega se o sha256 do id, lido como número, deixa resto 0 na divisão por 4.
  Cegas: maio: SSG 5/4, Packer 5/19, SSG 5/20, Wildcard 5/25, Shopify 5/29, Tucano 5/31.
  Junho: SESH 6/16, 5F `x_5f_dbnhdbhcbhb`, CAG 6/14, SR 6/30, M80 6/15,
  SR 6/22, OL 6/23. Julho: DEEN 7/8, WC 7/6, Packer 7/6, 5F 7/15 pt 1 (Bank) e
  pt 3 (Border). Agosto: SSG 8/22, Packer 8/28, 5F 8/20, Packer 8/18. Setembro:
  DZ 9/15, 4FUN 9/8, 5F 9/4 pt 2, M80 9/2, SR 9/3, SSG 9/22 pt 1, CAG 9/1. Outubro:
  DZ Acad 10/14, ALX 10/5, Maxouou 10/26, SSG 10/27. Novembro: LOS 11/1,
  Falcons 11/5, VP 11/2. Dezembro: 5F 3/12, DZ 7/12,
  FearX 12/15 (grade, `obfYM2gONkw`), Cyclops 12/21 (`j8-XfQ26rRI`), e as outras versões dessas partidas: 5F 12/3
  grade (`lJndNRi0Z8k`), DZ 12/7 grade (`EFISYsTt-HM`) e FearX 12/15 tela única
  (`feFV1pjmVdY`). A mesma partida em grade e em tela única conta como uma live só no
  sorteio: se uma das versões é cega, as duas são. (O CAG 4/12, 2º vídeo, "STATS 2",
  foi cega até 16/12 e virou treino por decisão do analista: o conserto do feed que
  acertou o Clubhouse round 5 dele foi feito e conferido em lives de treino.)
- **Pergunta sobre um round específico vai com o link** (pedido do analista): o link do
  vídeo no YouTube no ponto do round, `https://www.youtube.com/watch?v=<id>&t=<segundos>s`.
- **Pedido de trecho de vídeo vai com o comando do cmd para baixar** (pedido do analista):
  um bloco com `cd /d "%LOCALAPPDATA%\Programs\R6 Rounds\_internal\tools"` e, para cada
  trecho, um bloco com `yt-dlp.exe -f "bv*/b" -S "res:1080,fps:30,vcodec:h264"
  --ffmpeg-location . --js-runtimes deno:deno.exe --remux-video mp4 --download-sections
  "*<início>-<fim>" -P "~/Downloads" -o "<nome>.%(ext)s" --cookies-from-browser firefox
  "https://www.youtube.com/watch?v=<id>"`.
- **Lista para rodar é sempre planilha** (pedido do analista, 17/12): um .xlsx por
  conjunto, com o nome do conjunto, no formato das listas anteriores: aba
  "(Scrim) Homepage", sem cabeçalho, uma linha por mapa com A data (mm/dd/yy),
  B adversário, C mapa, G o texto "Link" com o link do vídeo no começo do mapa e
  H "treino" ou "cega". Os vídeos vão na ordem das subpastas de 4. Os links saem da
  coluna VOD LINK da aba "(Scrim) Homepage" da planilha de gabaritos, na versão do dia
  baixada pelo link que ele passa no chat (pedido do analista, 17/12), escritos como
  `https://www.youtube.com/watch?v=<id>&t=<segundos>s`; o link e o id da planilha nunca
  entram na lista nem no repositório.
- **Pedido de bolas laranjas é sempre planilha** (pedido do analista, 17/12): um .xlsx no
  formato do que foi mandado para as 2 partes do resto. Aba "Bola laranja", uma linha por
  round com a bola laranja (Obj "CONFERIR": o programa tem plant/desativação e o gabarito
  não tem ninguém): Conjunto, Live, Data, Adversário, Mapa, Round, Lado, Resultado,
  Programa diz (quem plantou/desativou, ou "sem nome"), Gabarito diz, Ícone do round
  (placar), Motivo lido no banner, Quando (o momento do plant), Link 10 s antes do plant
  (25 s antes do fim, na desativação), Link do fim do round, Prova cega e se a versão
  nova dá o mesmo; borda grossa entre lives, cabeçalho fixo e filtro. Aba "Resumo": por
  live, quantos rounds e em quais mapas, e o total.
- **Planilha dos links dos rounds** (pedido do analista, 20/12, "para nunca ser esquecido"): no
  repositório privado (`links_rounds/` da memória), uma linha por round com Oponente, Data, Mapa,
  Round e o link do YouTube no início do round. Toda live que ele mandar entra nela, na ordem em
  que for processada, sem prioridade e **sem repetição**: o mesmo round (mesmo dia, oponente, mapa
  e número) entra uma vez só; só lives de grade, as de tela única ficam fora (como fazer:
  `links_rounds/README.md` da memória). Nada dela vem para este repositório.
- **Planilha dos rounds com TK deles na abertura** (pedido do analista, 21/12, "deve virar regra"): no
  repositório privado (`tk_abertura/` da memória), como a planilha dos links, uma linha por round em que a
  abertura (o 1º duelo, a 1ª linha do kill feed do round) foi um adversário matando outro adversário. Toda live
  que ele mandar entra nela, sem repetir round (como fazer: `tk_abertura/README.md` da memória). Nada dela vem
  para este repositório.
- **Registro das tentativas** (pedido do analista, 21/12, "para que meu chefe entenda"): toda tentativa, teste e
  mudança (o que se tentou, por quê, os números, o que se decidiu) entra no `historico/registro_de_tentativas.md`
  da memória, escrito para quem não acompanha o dia a dia, junto com o progresso salvo de cada etapa.
- Enviar ao GitHub com uma rodada do CI em andamento não a cancela (desde a 0.17.17): a
  nova espera ela terminar. Mas não envie de novo enquanto uma já espera: das que esperam,
  só a última roda, e a versão do meio fica sem publicação. Versão já publicada nunca é
  trocada: envio que muda o programa sobe a versão (senão não chega ao analista; o CI só
  avisa).
- **Trabalho demorado não pode se perder no limite de uso** (regra do analista, 18/12): o
  limite de uso pode parar a sessão e os agentes no meio, e a retomada não pode recomeçar do
  zero. Por isso:
  - todo agente de trabalho longo mantém um `PROGRESSO.md` na sua pasta de trabalho (a pasta
    de saída do pedido): ao começar, se ele existir, lê e continua de onde parou, sem refazer
    o que já está lá; a cada passo importante (variante medida, conclusão, patch gravado,
    conferência rodada) acrescenta o que fez, os números, os caminhos dos arquivos e o próximo
    passo;
  - contas pesadas (nwcheck, refazer leituras, testes longos) rodam gravando o resultado em
    disco, com cache, nunca só na memória do agente;
  - workflows em etapas curtas, para a retomada aproveitar tudo o que já terminou; o resultado
    de cada etapa também fica gravado em arquivo;
  - **SEMPRE SALVAR FORA DA MÁQUINA** (regra do analista, 18/12 e de novo em 30/12, depois que a máquina foi trocada e o
    código da 0.17.67 se perdeu: "Coloque como regra isso de sempre salvar, eu já te avisei"): a máquina da sessão pode
    sumir a qualquer momento, com tudo o que está nela. "Salvo" quer dizer **enviado ao repositório privado da memória**;
    scratchpad, `/dev/shm`, clone local e commit sem envio não contam. Vale para código ainda não publicado, diffs de cada
    frente, ferramentas, progresso e resultado de medida. Quando: ao fim de cada etapa e, no meio dela, no máximo a cada 15
    minutos, com um salvamento automático ligado ANTES de o trabalho longo começar (`candidatas/README.md` da memória).
    Antes de dizer "está salvo" ou "está pronto", conferir no GitHub que chegou. O que for grande demais para o repositório
    (zips das lives, leituras) é dito ao analista na hora, para ele guardar a cópia dele;
  - o estado da sessão (o que está rodando, run id, script, como retomar) fica num `ESTADO.md`
    no scratchpad, atualizado a cada etapa.
