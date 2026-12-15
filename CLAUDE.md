# R6 Rounds: regras do projeto

- O analista escreve em português; responda em português.
- **Live que o analista diz que ficou perfeita vira teste.** Coloque o zip da
  pasta do vídeo em `tests/lives_reais` com:

  ```bash
  python tests/add_live.py <zip> <nome_do_caso>
  ```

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
- Mudança só de velocidade não pode alterar nenhuma decisão: os vídeos
  sintéticos têm o "gabarito congelado" (`tests/golden.py`).
- A planilha de gabaritos nunca entra na análise: só é lida depois, para comparar.
- Antes de enviar ao GitHub, espere a rodada anterior do CI terminar (enviar no
  meio cancela a rodada, e a publicação junto).
