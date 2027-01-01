# R6 Rounds

Programa Windows (Python, Tkinter) que lê lives de R6 e preenche a planilha do time. Responda em **português**.

**Este arquivo basta para a rotina.** O resto fica no repositório privado `luizfernandomodesto/siege-memoria` (add_repo, `access: push`):
- `regras_do_projeto.md`, as regras completas do analista (valem mais que este resumo): abra **só** ao mexer em regras, prova cega,
  planilhas, envio oficial, publicação, formato de listas, bolas laranjas, links ou vídeo, ou na dúvida.
- `aprendizados/`: o arquivo da área, antes de mexer nela. Depois de conserto, medida ou decisão, atualize a memória (na `main`).

**Não deu para anexar?** Avise-o; não ajuste regra, não publique, não diga "salvo". Regras antigas (com as cegas):
`git fetch origin 89b578b569788ca084479900ccb0efee935ef504 && git show FETCH_HEAD:CLAUDE.md`

## Mapa
- `r6rounds/analyze.py`: o fluxo. `banner`, `scoreboard`, `rounds`: W/L e placar. `killfeed`, `feed*`: kills
- `releitura`: relê o feed e corrige kills. `conferencia*`, `veredito`: alertas. `ia_feed`, `ia_google`: Gemini (só alerta); `ajustes`: modelos
- `oficial*`, `homepage`: envio à planilha. `gui*`: janela. `packaging/`: instalador e notas da versão

## Comandos
- Instalar: `python -m pip install -r requirements-dev.txt`. Rodar: `python -m r6rounds <link>` (janela: `python -m r6rounds.gui`)
- Teste da área: `python -m pytest -q tests/test_<area>.py`. Teste de janela: com `xvfb-run -a` na
  frente (sem tela ele é pulado). Suíte completa: GitHub Actions
- Lint: `ruff check --select F,E9 r6rounds tests` (tem que dar zero)
- Live perfeita vira teste: `python tests/add_live.py <zip> <nome_do_caso>`

## Regras que valem sempre
- **Este repositório é público:** nada da planilha, link, id, gid, gabarito, chave ou dado pessoal, nem em teste.
- **Publicar versão só com a palavra dele**, e nunca com live conferida mudando de resultado. Envio que não é só `.md` roda o
  gate rápido; se a versão ainda não saiu, roda também o completo, que na branch padrão publica sozinho se passar; não envie
  com outra rodada na espera. Versão publicada nunca é trocada: mudou o programa, suba a versão em `r6rounds/__init__.py`.
- **Push só depois de teste verde:** só execute `git push` encadeado com `&&` depois que os testes passarem; em até 1 minuto, confirme que
  o GitHub criou uma rodada para aquele commit (push só de `.md` não dispara fluxo). Não apareceu: pare na hora, não fique esperando.
- **Planilha oficial só se edita com autorização**, e só no que ele pediu; a espelho se consulta à vontade. O gabarito nunca
  entra na análise. Lugar na planilha: sempre mapa, data e adversário; bateu em parte, pergunte antes de gravar.
- **Nunca deduza a bomb:** não apareceu, é "?" e pergunta com o link do round no segundo certo.
  O cadeado só decide quando sobra uma bomb só. Palpite nunca é gravado.
- **Versão nova nunca erra o que a antiga acertava** (compare célula por célula). Mudança de velocidade não muda decisão.
- **Prova cega só mede:** nada é ajustado olhando live cega. Lista e sorteio: `regras_do_projeto.md`.
- Máximo de 5 kills nossas por round: `killfeed.cap_kills` é o último passo. Quem sai da partida conta como morto
  (menos no último round e no remake).
- Erro que você achar vira conserto geral ou alerta "conferir" ("só para saber" não conta). A conferência só marca, não muda valor.
- **Salve no repositório privado** a cada etapa e no máximo a cada 15 min (ligue antes o `ferramentas/salvar/auto.sh`), e
  confira que chegou antes de dizer "salvo". Ele só salva clones em `/home/user/trabalho/<versão>/`: trabalhe lá, nunca direto
  em `/home/user/SIEGE` nem em `/dev/shm`. Trabalho longo tem `PROGRESSO.md`.

## Pedidos com formato fixo (veja em `regras_do_projeto.md`)
- Pergunta sobre round: com o link no segundo. Lista para rodar e bolas laranjas: `.xlsx`. Trecho de vídeo: comando `yt-dlp` pro cmd.
- Só na memória, nunca aqui: toda live que ele mandar entra em `links_rounds/` (só grade) e `tk_abertura/`, sem repetir round; toda
  tentativa, em `historico/registro_de_tentativas.md`.

## Velocidade
- Leia só o necessário. Mudança mínima, sem refatorar fora do pedido. Uma versão, um assunto. Validou, pare.
- Prompt, exemplo ou imagem do Gemini só muda depois de erros reais registrados em `gabarito.json`, com medida antes e depois. Teste nunca chama a API real.
