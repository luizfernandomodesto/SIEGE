# R6 Rounds: W/L de cada round a partir do VOD

Ferramenta para analistas de Rainbow Six Siege: recebe o link de um VOD no
YouTube (público, não listado ou **privado com a sua conta**) ou um arquivo de
vídeo, encontra o banner de fim de round e devolve uma letra por linha:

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

O resultado já sai separado por mapa, pronto para colar na coluna da planilha.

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

1. Baixa só a trilha de vídeo em 480p (sem áudio): uns 300 a 500 MB para 1h30.
2. Olha 2 quadros por segundo com um filtro rápido que procura essa linha de
   letras brancas grandes. Só esses quadros passam pelo OCR (RapidOCR, roda na
   CPU). O placar que aparece depois do round é ignorado.
3. Lê o número do round e o verbo (WON/LOST). Se o verbo estiver encoberto,
   usa o motivo ("ENEMIES ELIMINATED" = vitória, "YOUR TEAM HAS BEEN
   ELIMINATED" = derrota). Em último caso, usa a **cor do brilho**, comparando
   com os outros rounds do mesmo vídeo (cada jogador pode customizar as cores).
4. Separa os mapas (o round volta para 1) e, se faltar algum round na
   sequência, reanalisa só aquele trecho com mais cuidado. O que mesmo assim não
   for encontrado aparece como `?` e entra na lista de "Conferir manualmente".

**Use o vídeo de UM jogador do nosso time por partida.** No multiview do
YouTube cada uma das 5 telas é uma live separada; qualquer uma delas serve (o
banner aparece até para quem já morreu). As 5 telas não precisam estar
sincronizadas: cada vídeo é lido sozinho e os rounds são identificados pelo
número que aparece no banner, não pelo horário. Se a live de um jogador caiu no
meio, rode a de outro jogador.

## Instalação (Windows)

1. Instale o [Python 3.10 ou mais novo](https://www.python.org/downloads/).
   Na primeira tela do instalador marque **"Add python.exe to PATH"**.
2. Baixe esta pasta (Code → Download ZIP) e extraia.
3. Dê dois cliques em **`instalar.bat`** (só na primeira vez).
4. Se o yt-dlp reclamar de "JavaScript runtime", instale o Deno (o YouTube
   exige isso para baixar vídeos). No PowerShell:
   `winget install --id=DenoLand.Deno`

No Mac/Linux: `python3 -m pip install -r requirements.txt`.

## Uso

### Jeito fácil (Windows)

Dê dois cliques em **`analisar.bat`**, cole o link e responda as perguntas.
Também dá para arrastar um arquivo de vídeo em cima do `analisar.bat`.

### Linha de comando

```bash
python -m r6rounds "https://www.youtube.com/live/-dLtCbLEPeI"
```

Vídeo **privado** (usa o login do YouTube do navegador):

```bash
python -m r6rounds "LINK" --navegador firefox
```

Só um trecho do vídeo (por exemplo, só o segundo mapa):

```bash
python -m r6rounds "LINK" --inicio 53:00 --fim 1:40:00
```

Vários vídeos de uma vez:

```bash
python -m r6rounds "LINK1" "LINK2" "LINK3"
```

Arquivo que já está no computador:

```bash
python -m r6rounds "C:\Videos\scrim.mp4"
```

Todas as opções: `python -m r6rounds --help`.

### Vídeos privados

- **Não listados** não precisam de login: basta o link.
- **Privados** precisam da sua conta. Duas formas:
  - `--navegador firefox`: lê o login do Firefox, que é o que funciona melhor.
    No Windows o Chrome e o Edge criptografam os cookies e o yt-dlp
    frequentemente não consegue lê-los.
  - `--cookies cookies.txt`: com o YouTube aberto e logado, exporte os cookies
    com a extensão "Get cookies.txt LOCALLY" e passe o arquivo.
    **Esse arquivo dá acesso à sua conta: não compartilhe nem envie para o Git.**

## O que sai

Em `resultados/<nome do vídeo>/`:

| Arquivo | Conteúdo |
|---|---|
| `mapa1.txt`, `mapa2.txt`... | Uma letra por linha (`W`, `L` ou `?`), para colar na planilha |
| `resultado.txt` | Todos os mapas, placar e a lista do que conferir |
| `relatorio.html` | Tabela com a imagem de cada banner e um link para aquele momento no vídeo |
| `rounds.csv` | Tudo em planilha (abre direto no Excel): round, momento, link, como foi decidido, texto lido |
| `banners/` | Recorte do banner de cada round |

Os vídeos baixados ficam em `videos/`; numa segunda rodada do mesmo link o
download é reaproveitado. Use `--apagar-video` para não guardar.

## Dicas e limitações

- **Confira o `relatorio.html`.** Cada round tem a imagem do banner, então
  conferir 12 rounds leva segundos. Rounds marcados com `?` ou decididos "pela
  cor do brilho" merecem uma olhada.
- O jogo deve estar em **inglês** (é o que estava no seu exemplo). Também tenta
  reconhecer textos em português e espanhol, mas isso não foi testado.
- Se a leitura falhar muito, tente `--qualidade 720` (download maior, leitura melhor).
- Gravação com o multiview inteiro (5 telas num vídeo só): use `--area` para
  indicar o quadro de um jogador, em frações da tela. Ex.: `--area 0,0.165,0.333,0.33`.
- Tempo: uma partida de 1h30 em 480p leva alguns minutos depois do download.
- Fim de mapa sem banner (por exemplo, se a live acabou antes) não tem como ser
  detectado: confira se a quantidade de rounds bate.

## Desenvolvimento

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

`tests/data/` tem recortes reais dos prints do multiview (5 banners "WON ROUND 1",
3 "LOST ROUND 11" e 2 placares), e `tests/make_synthetic_video.py` gera um VOD
sintético de 2 mapas (vitórias, derrotas, verbo encoberto, motivo neutro e um
banner que só a reanálise encontra) usado no teste de ponta a ponta.
