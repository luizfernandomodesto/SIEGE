"""O nome do adversário lido do kill feed em cada kill e em cada morte (``nomefeed``): pedido do analista em 24/12.

``feed_nomes_grade.npz``: 121 linhas de verdade do kill feed de uma live de treino em grade (DZ 12/10, Border, 2 telas), as de 60
kills e mortes. O nome certo de cada uma veio do outro vídeo da mesma partida, o de uma tela só, onde se lê a olho. Os nomes
estão aqui só para conferir: o programa não tem lista nenhuma."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from r6rounds import analyze, feedgrafia, nomefeed, nomegrade, nomeunica, readings, releitura, tabnomes
from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import oponente as OP
from r6rounds.nomegrade import Doubt
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
THEIRS = {"Fultz.DZ", "J90.DZ", "Kyno.DZ", "Nuers.DZ", "njr.DZ"}
KIND = {"kill": M.KILL, "morte": M.DEATH}


def feed_line(tile: int, t: float, pos: int) -> KF.Line:
    return KF.Line(tile, t, 8, [KF.Obs(t, pos, [], (0.0, False, 0.0, False))])


def live() -> tuple[list[MatchMap], dict, dict, list]:
    """(as partidas com os pedidos, as leituras do kill feed, os recortes, os nomes certos)."""
    with np.load(DATA / "feed_nomes_grade.npz") as z:
        d = {k: z[k] for k in z.files}
    lines = [feed_line(int(tile), float(t), int(pos)) for tile, t, pos in zip(d["tela"], d["nasceu"], d["pos"])]
    rounds: dict[int, list] = {}
    truth = []
    for kind, who, no, t, at, name in json.loads(str(d["lances"])):
        rounds.setdefault(no, []).append(M.Moment(who, KIND[kind], "1:00", t, "", OP.Ask(lines[i] for _, i in at)))
        truth.append((no, name))
    match = MatchMap(1, [RoundEvent(100.0 * no, 100.0 * no + 4, no, "W", "", 0.9, kills=KF.RoundKills({}, set(), [], moments=moments))
                         for no, moments in rounds.items()], name="Border")
    kills = {"linhas": [{"tela": ln.tile, "t": ln.birth, "n": 8, "obs": [[ln.birth, ln.obs[0].pos]]} for ln in lines]}
    crops = {"recortes": d["recortes"], "linha": np.arange(len(lines)), "tela": d["tela"], "pos": d["pos"]}
    return [match], kills, crops, [name for _, name in sorted(truth, key=lambda x: list(rounds).index(x[0]))]


@pytest.fixture(scope="module")
def read():
    """A leitura inteira (uma vez para o arquivo todo: uns 30 s), e o que ela viu."""
    maps, kills, crops, truth = live()
    was, seen, told = nomegrade.read, [], []

    def keep(*args, **kw):
        seen.append(was(*args, **kw))
        return seen[-1]

    nomegrade.read = keep
    try:
        got = nomefeed.read(maps, kills, crops, tell=told.append)
    finally:
        nomegrade.read = was
    return SimpleNamespace(got=json.loads(json.dumps(got)), feed=seen[0], told=told, truth=truth)


def again(read, monkeypatch, *args, change=None) -> dict:
    """``nomefeed.read`` com o que o kill feed já deu, sem ler tudo de novo."""
    maps, kills, crops, _ = live()
    feed = nomegrade.Reading(**vars(read.feed))
    if change:
        change(feed, kills)
    monkeypatch.setattr(nomegrade, "read", lambda *a, **kw: feed)
    return nomefeed.read(maps, kills, crops, *args)


def moments(maps) -> list[M.Moment]:
    return [m for match in maps for ev in match.rounds for m in ev.kills.moments]


# ------------------------------------------------------------------ a grade, com um kill feed de verdade

def test_the_five_names_come_from_the_feed_alone(read):
    assert set(read.got["nomes"]) == THEIRS and read.got["mal_lidos"] == [] and read.got["motivo"] == ""
    got = [name for *_, name in read.got["lances"]]
    assert len(got) == 60 and sum(name != "?" for name in got) >= 54
    assert [(a, b) for a, b in zip(got, read.truth) if a != "?" and b is not None and a != b] == []     # (nenhum errado)
    assert set(got) == THEIRS | {"?"}                                    # (cada jogador escrito de um jeito só)
    assert read.told == sorted(read.told) and 0 < read.told[0] and read.told[-1] <= 1


def test_a_play_that_does_not_teach_is_only_named(monkeypatch):
    """(0.17.65) O lance que só as regras novas do feed acham recebe o nome no fim, mas a busca dos nomes não o vê."""
    maps, kills, crops, truth = live()
    asked = moments(maps)
    late = [next(i for i, m in enumerate(asked) if truth[i] and m.kind == kind and len(m.opponent.lines) >= 2)
            for kind in (M.KILL, M.DEATH)]
    KF._unteach([line for i in late for line in asked[i].opponent.lines])
    was, seen = nomegrade._Finder.__init__, []

    def keep(self, reader, feed, events, *args):
        seen.append(len(events))
        was(self, reader, feed, events, *args)

    monkeypatch.setattr(nomegrade._Finder, "__init__", keep)
    got = nomefeed.read(maps, kills, crops)
    assert seen == [58] and len(got["lances"]) == 60 and set(got["nomes"]) == THEIRS
    assert [got["lances"][i][5] for i in late] == [truth[i] for i in late]
    assert all(a in ("?", b) for (*_, a), b in zip(got["lances"], truth) if b is not None)


def test_the_names_go_to_the_moments_and_the_redo_gives_the_same(read):
    maps, kills, _, truth = live()
    OP.fill(maps, kills)
    assert {m.opponent for m in moments(maps)} == {""} and len(OP.asked(maps)) == 60           # (nada lido ainda)
    for _ in range(2):                                                    # (a análise e, das leituras gravadas, a refação)
        maps, kills, *_ = live()
        OP.fill(maps, {**kills, OP.KEY: read.got})
        assert [m.opponent for m in moments(maps)] == [name for *_, name in read.got["lances"]]
    first = next(m for m, name in zip(moments(maps), truth) if name == "Kyno.DZ" and m.opponent != "?")
    verb = "matou" if first.kind == M.KILL else "morreu para"
    assert first.text() == f"{first.who} {verb} Kyno.DZ 1:00"
    assert "com nome" in nomefeed.summary(read.got)


def test_a_missing_player_never_lends_his_lines(read, monkeypatch):
    """Só 4 dos 5 lidos: as linhas do 5º saem "?", e não com o nome de outro."""
    def without(feed, _):
        feed.ok = {n: ok and n != "Kyno.DZ" for n, ok in feed.ok.items()}

    got = again(read, monkeypatch, change=without)
    assert set(got["nomes"]) == THEIRS - {"Kyno.DZ"} and got["mal_lidos"] == ["Kyno.DZ"]
    named = [(name, true) for (*_, name), true in zip(got["lances"], read.truth) if name != "?"]
    assert named and all(name == true for name, true in named if true is not None) and "Kyno.DZ" not in {n for n, _ in named}


def test_the_lobby_gives_the_spelling_only_when_the_feed_agrees(read, monkeypatch):
    def lobby(*nicks, complete=True):
        return {"mapas": {"1": nicks}, "ok": complete}

    monkeypatch.setattr(nomefeed, "lobby_names", lambda data: list(data["mapas"]["1"]) if data and data["ok"] else [])
    monkeypatch.setattr(nomefeed, "lobby_five", nomefeed.lobby_names)
    five = sorted(THEIRS)
    got = again(read, monkeypatch, lobby(*five))
    assert got["lobby"] == sorted(THEIRS) and set(got["nomes"]) == THEIRS
    # nick de outro jogador no lobby não entra no lugar do lido
    got = again(read, monkeypatch, lobby("Kyno.DZ", "Fultz.DZ", "Nuers.DZ", "J90.DZ", "Hyper.DZ"))
    assert "Hyper.DZ" not in got["nomes"] and set(got["nomes"]) == THEIRS


def test_the_player_the_feed_did_not_find_comes_from_the_lobby(read, monkeypatch):
    """O kill feed só deixou descobrir 4 dos 5, e uma mancha no lugar do outro: com os 5 do lobby, os lances dele ganham o nome."""
    gone = sorted(THEIRS)[2]

    def without(feed, _):
        """O jogador como uma mancha mal lida, em que ninguém votou."""
        junk = "Zz--qW"
        feed.names = [junk if n == gone else n for n in feed.names]
        feed.found = {junk if n == gone else n: x for n, x in feed.found.items()}
        feed.ok = {n: n != junk for n in feed.names}
        feed.reads = [nomegrade.Read() if x.name == gone else x for x in feed.reads]

    was = Counter(n for *_, n in read.got["lances"])
    alone = again(read, monkeypatch, None, change=without)
    assert gone not in {n for *_, n in alone["lances"]}
    monkeypatch.setattr(nomefeed, "lobby_names", lambda data: data["nomes"])
    monkeypatch.setattr(nomefeed, "lobby_five", nomefeed.lobby_names)
    got = again(read, monkeypatch, {"nomes": sorted(THEIRS)}, change=without)
    now = Counter(n for *_, n in got["lances"])
    assert sorted(got["nomes"]) == sorted(THEIRS) and got["mal_lidos"] == [] and now[gone] >= was[gone] - 2
    assert [(a, b) for (*_, a), b in zip(got["lances"], read.truth) if a != "?" and b is not None and a != b] == []


def test_two_players_in_one_misread_name_are_read_again(read, monkeypatch):
    """O nome mal lido juntava os lances de dois adversários, e a lista fechada diz que ele é um dos dois: os lances do outro ganham o
    nome certo, e não o dele."""
    junk, other, gone = "Zz--qW", *(sorted(THEIRS)[k] for k in (0, 2))

    def mixed(feed, _):
        both = (other, gone)
        feed.names = [junk if n == gone else n for n in feed.names if n != other]
        feed.found = {junk if n == gone else n: x for n, x in feed.found.items() if n != other}
        feed.ok = {n: n != junk for n in feed.names}
        feed.reads = [nomegrade.replace(x, name=junk) if x.name in both else x for x in feed.reads]

    was = nomegrade.closed
    monkeypatch.setattr(nomegrade, "closed", lambda got, feed, five, same: (five, was(got, feed, five, same)[1] | {junk: gone}))
    monkeypatch.setattr(nomefeed, "lobby_names", lambda data: data["nomes"])
    monkeypatch.setattr(nomefeed, "lobby_five", nomefeed.lobby_names)
    got = again(read, monkeypatch, {"nomes": sorted(THEIRS)}, change=mixed)
    assert sorted(got["nomes"]) == sorted(THEIRS) and other in {n for *_, n in got["lances"]}
    assert [(a, b) for (*_, a), b in zip(got["lances"], read.truth) if a != "?" and b is not None and a != b] == []


def test_the_five_of_the_lobby(monkeypatch):
    """Os 5 confirmados, ou 4 com o outro lido de um jeito só; os que mudam de um mapa para outro não fecham a lista."""
    def five(*found):
        monkeypatch.setattr(nomefeed, "from_readings", lambda data: {n: SimpleNamespace(names=list(names), sure=[True] * sure + [
            False] * (len(names) - sure), complete=sure == 5 == len(names)) for n, (names, sure) in enumerate(found, 1)})
        return nomefeed.lobby_five({})

    assert five(("abcde", 5), ("edcba", 5)) == list("abcde") and five() == []
    assert five(("abcde", 4)) == list("abcde") and five(("abcde", 3)) == [] and five(("abcd", 4)) == []
    assert five(("abcdx", 4), ("abcde", 5)) == list("abcde") and five(("abcde", 5), ("abcdf", 5)) == []


def test_the_letter_in_doubt_comes_out_as_it_was_best_read(read, monkeypatch):
    """"Shaliko.G2" é o Shaiiko.G2, e a imagem não separa: sai um nome inteiro, o mesmo na live toda (pedido dele, 24/12)."""
    monkeypatch.setattr(nomegrade, "unsure", lambda n, spelled: [Doubt(1, 1, ["v"])] if n == "Kyno.DZ" else [])
    got = again(read, monkeypatch)
    assert set(got["nomes"]) == THEIRS and got["lances"] == read.got["lances"]

    # o lobby e o TAB decidem a letra; o TAB nunca decide i, l e I
    def seen(gaps, doubts):
        tab = {"provas": {"Kyno.DZ": {"prova": True, "jogador": 0}}, "jogadores": [{"jogador": 0, "candidatos": gaps}]}
        return nomefeed._by_tab(tab, "Kyno.DZ", doubts)

    y = Doubt(1, 1, ["v"])
    assert seen([["Kyno.DZ", .1], ["Kvno.DZ", .4]], [y]) == ("Kyno.DZ", [])
    assert seen([["Kyno.DZ", .4], ["Kvno.DZ", .1]], [y]) == ("Kvno.DZ", [])
    assert seen([["Kyno.DZ", .1], ["Kvno.DZ", .15]], [y]) == ("Kyno.DZ", [y])
    line = Doubt(1, 1, ["l", "i"])
    assert seen([["Kyno.DZ", .1], ["Klno.DZ", .9], ["Kino.DZ", .9]], [line]) == ("Kyno.DZ", [line])


def test_the_tab_without_the_player_takes_his_name_off_that_map(read, monkeypatch):
    def grid(_, kills):
        kills["tab_grade"] = {"aberturas": []}

    proof = {"provas": {n: {"prova": n != "J90.DZ"} for n in THEIRS}, "jogadores": []}
    monkeypatch.setattr(tabnomes, "live_names", lambda *a: proof)
    monkeypatch.setattr(tabnomes, "in_span", lambda *a: list(range(5)))
    got = again(read, monkeypatch, None, {"x": 1}, change=grid)
    assert "J90.DZ" not in {n for *_, n in got["lances"]} and got["regras"]["fora do TAB"] > 5
    monkeypatch.setattr(tabnomes, "in_span", lambda *a: list(range(4)))         # (o TAB não mostrou os 5: não prova que faltou)
    assert "J90.DZ" in {n for *_, n in again(read, monkeypatch, None, {"x": 1}, change=grid)["lances"]}


def test_a_real_tab_of_the_same_team_confirms_the_five_names(read, monkeypatch):
    """O TAB de verdade (``tab_grade_dz_12_10_kafe.npz``, outro mapa da mesma live) junto com o kill feed de verdade: os 5 nomes ganham
    a segunda prova, ele decide a letra que o kill feed não separou, e o nome que não está nele não sai."""
    with np.load(DATA / "tab_grade_dz_12_10_kafe.npz") as z:
        tabs, grid = {k: z[k] for k in readings.TAB_GRID_FIELDS}, json.loads(str(z["leituras"]))
    for row in grid["aberturas"]:
        row[0], row[1] = 300.0, 302.0                                     # (dentro do mapa do teste)
    kept = {}

    def with_tab(feed, kills):
        kept["kills"] = kills
        kills["tab_grade"] = grid

    monkeypatch.setattr(nomegrade, "unsure", lambda n, spelled: [Doubt(1, 1, ["w"])] if n == "Kyno.DZ" else [])
    got = again(read, monkeypatch, None, tabs, change=with_tab)
    seen = kept["kills"][tabnomes.KEY]
    assert "erro" not in seen and {n: p["prova"] for n, p in seen["provas"].items()} == dict.fromkeys(THEIRS, True)
    assert len({p["jogador"] for p in seen["provas"].values()}) == 5
    assert got["lances"] == read.got["lances"]                            # ("Kyno.DZ" inteiro: o TAB decidiu a letra)
    assert json.loads(json.dumps(seen)) == seen

    out = nomefeed._absent({**seen, "provas": {"Spoit.SR": {"prova": False}}}, grid, live()[0][0], "Spoit.SR")
    assert out and not nomefeed._absent(seen, grid, live()[0][0], "Kyno.DZ")


def test_the_tab_is_not_read_when_the_live_already_took_too_long(read, monkeypatch):
    """Os nomes não somam mais de uns 2 minutos por live: num computador devagar, a segunda prova é o que fica de fora."""
    kept = {}

    def slow(feed, kills):
        kept["kills"] = kills
        kills["tab_grade"] = {"aberturas": [], "tempo": 50.0}

    monkeypatch.setattr(tabnomes, "read_names", lambda *a: pytest.fail("o TAB foi lido"))
    got = again(read, monkeypatch, {"segundos": 55.0, "mapas": []}, {"x": 1}, change=slow)
    assert got["lances"] == read.got["lances"]
    assert kept["kills"][tabnomes.KEY]["erro"].startswith("sem tempo") and "sem tempo" in tabnomes.summary(kept["kills"][tabnomes.KEY])


def test_the_time_of_a_play_is_the_birth_of_its_line(monkeypatch):
    """DZ Acad 6/11 Border round 8: a hora da 2ª kill do Atom vem consertada pelo relógio para a da 1ª, e a regra da linha contada duas vezes
    deixava as duas "?"."""
    maps, kills, crops, _ = live()
    ev = maps[0].rounds[0]
    ev.kills.moments = [m._replace(t=m.t - 5) for m in ev.kills.moments]
    seen = []
    monkeypatch.setattr(nomegrade, "read", lambda feed, events, **kw: seen.extend(events) or nomegrade.Reading(events, "teste"))
    assert nomefeed.read(maps, kills, crops)["motivo"] == "teste"
    births = [line["t"] for line in kills["linhas"]]
    assert seen and all(e.t == min(births[i] for _, i in e.lines) for e in seen)


def test_crops_of_another_reading_give_no_name():
    maps, kills, crops, _ = live()
    got = nomefeed.read(maps, kills, {**crops, "tela": crops["tela"] + 7})
    OP.fill(maps, {**kills, OP.KEY: got})
    assert got["nomes"] == [] and "outra leitura" in got["motivo"] and {m.opponent for m in moments(maps)} == {"?"}


def test_an_error_in_the_names_never_stops_the_analysis(monkeypatch):
    said, stats = [], SimpleNamespace(readings={}, t_kills=0.0)
    maps, kills, crops, _ = live()
    monkeypatch.setattr(nomegrade, "read", lambda *a, **kw: 1 / 0)
    assert analyze.read_enemies(maps, kills, crops, None, stats, log=said.append) is None
    assert {m.opponent for m in moments(maps)} == {"?"} and any("ZeroDivisionError" in s for s in said)
    assert kills[OP.KEY]["lances"] == [] and "ZeroDivisionError" in kills[OP.KEY]["motivo"]


# ------------------------------------------------------------------ o feed relido linha por linha (``releitura``, 0.17.63)

def test_the_feed_is_read_again_line_by_line(read):
    """As linhas de verdade, relidas só com os recortes e os dez nomes: em toda linha lida com certeza, os dois são os certos."""
    _, kills, crops, truth = live()
    births = [line["t"] for line in kills["linhas"]]
    feed = read.feed
    found = releitura.read([feed.reader], feed.names, feed.ours, {**crops, "t": np.array(births) + .5}, births)
    names = [*feed.ours, *feed.names, releitura.YOU]
    who_is = releitura.owners(found, names, feed.ours)
    seen = {x[0]: x for x in found}
    sure, wrong = 0, []
    for (*_, kind, who, lines, _), name in zip(read.got["lances"], truth):
        for i in lines:
            if name not in THEIRS or i not in seen:                        # (None: sem o outro vídeo; "TK": fogo amigo nosso)
                continue
            killer, victim = (releitura._side(seen[i], at, names) for at in (4, 8))
            if releitura._firm(killer) and releitura._firm(victim):
                pair = tuple(who_is.get(seen[i][3], who) if n == releitura.YOU else n for n in (killer[0], victim[0]))
                sure += 1
                wrong += [(i, pair, who, kind, name)] if pair != ((who, name) if kind == "kill" else (name, who)) else []
    assert wrong == [] and sure >= 80


@pytest.mark.parametrize("before, after, taken", [(.59, .89, True), (.84, .92, True), (.81, .81, False), (.80, .89, False), (.59, .80, False)])
def test_one_of_our_nicks_written_another_way(monkeypatch, before, after, taken):
    """Outra sigla: na imagem borrada nem o nick certo chega a 0,9, e ele vale se casa muito mais que o de sempre."""
    likes = {nomegrade.OURS["Kason"]: before, "Kason.XYZ": after}
    monkeypatch.setattr(nomegrade, "_own_shots", lambda *_: {"Kason": ["recorte"]})
    monkeypatch.setattr(nomegrade, "likeness", lambda _reader, _shots, name: likes[name])
    reader = SimpleNamespace(decode=lambda shots: ([(0., "Kason.XYZ")], shots))
    got = nomegrade._own_nicks(reader, None, [], nomegrade.OURS)
    assert got == {**nomegrade.OURS, "Kason": "Kason.XYZ" if taken else nomegrade.OURS["Kason"]}


def test_our_nicks_match_what_their_deaths_show(read):
    likes = nomegrade.own_likes(read.feed.reader, _feed(), read.feed.events, read.feed.ours)
    assert likes and min(likes.values()) > .9
    assert max(nomegrade.own_likes(read.feed.reader, _feed(), read.feed.events, {w: "Fulano.XYZ" for w in read.feed.ours}).values()) < releitura.FIRM


def _feed():
    _, kills, crops, _ = live()
    return nomegrade.Feed(*(np.asarray(crops[k]) for k in nomefeed.CROPS), np.array([d["t"] for d in kills["linhas"]], float))


def test_the_analysis_saves_the_second_reading(read, monkeypatch):
    maps, kills, crops, _ = live()
    monkeypatch.setattr(nomegrade, "read", lambda *a, **kw: nomegrade.Reading(**vars(read.feed)))
    said, stats = [], SimpleNamespace(readings={}, t_kills=0.0)
    analyze.read_enemies(maps, kills, {**crops, "t": np.array([line["t"] for line in kills["linhas"]]) + .5}, None, stats, log=said.append)
    saved = kills[releitura.KEY]
    assert saved["motivo"] == "" and saved["nossos"] and set(saved["deles"]) == THEIRS and saved["linhas"]
    assert any("relido linha por linha" in s for s in said) and json.loads(json.dumps(saved)) == saved
    assert any(ev.kills.reread for ev in maps[0].rounds)
    # um erro na releitura não tira os nomes
    monkeypatch.setattr(releitura, "read", lambda *a, **kw: 1 / 0)
    maps, kills, crops, _ = live()
    analyze.read_enemies(maps, kills, crops, None, stats, log=said.append)
    assert set(kills[OP.KEY]["nomes"]) == THEIRS and "ZeroDivisionError" in kills[releitura.KEY]["motivo"]
    assert all(ev.kills.reread is None for ev in maps[0].rounds) and "ZeroDivisionError" in said[-1]
    # o botão que só busca os nomes de uma pasta antiga não relê nada
    maps, kills, crops, _ = live()
    nomefeed.read(maps, kills, crops)
    assert releitura.KEY not in kills


# ------------------------------------------------------------------ a escrita dos nomes

def test_no_name_has_a_question_mark_in_the_middle():
    text = nomegrade.with_doubts
    assert text("Shaliko.G2", [Doubt(3, 1, ["i"])]) == "Shaliko.G2"
    assert text("Kyno.DZ", []) == "Kyno.DZ"
    assert text("Vinmx.DZ", [Doubt(2, 2, ["w"])]) == "Vinmx.DZ"              # (duas letras que podem ser uma)
    assert text("Milioner", [Doubt(1, 1, ["l"]), Doubt(2, 1, ["i"]), Doubt(3, 1, ["l"])]) == "?"          # (nome mal lido)


def test_the_capital_i_between_small_letters_is_an_l():
    assert [nomegrade.written(n) for n in ("FuItz.DZ", "EIi.X", "ATKRival.5F", "Isa.DZ", "SCARIET")] == [
        "Fultz.DZ", "Eli.X", "ATKRival.5F", "Isa.DZ", "SCARIET"]


def test_only_the_image_takes_the_doubt_away():
    def doubts(name, *looks, more=()):
        return [(d.at, d.others) for d in nomegrade.unsure(name, SimpleNamespace(looks=list(looks), doubts=list(more)))]

    assert doubts("Shaliko.G2", (3, "i", -.7, .3)) == [(3, ["i"])]           # só a regra de escrita segura o "l"
    assert doubts("J90.DZ", (2, "O", .15, .3)) == []                         # a imagem decide
    assert doubts("Vulspur", (2, "I", .0, .0)) == []                         # (l e I têm o mesmo desenho: ``written``)


# ------------------------------------------------------------------ a tela borrada

def spelled(read, name: str, start: str) -> str:
    """A grafia que sai dos recortes de ``name`` quando a primeira leitura foi ``start``."""
    shots, reader = read.feed.found[name].spelled.shots, read.feed.reader.without(name)
    return feedgrafia.spell(reader, [o for o in shots if len(o.key) == 2], [o for o in shots if len(o.key) == 3],
                            feedgrafia.neighbours(reader.font), [start]).text


def test_three_thin_letters_are_one_wide_letter(read):
    """No feed borrado a letra larga sai como três finas ("ATIiiRival" no ATKRival, "Rexen.Ciii" no Rexen.C9)."""
    assert spelled(read, "Kyno.DZ", "Iilyno.DZ") == "Kyno.DZ"
    assert spelled(read, "J90.DZ", "Jili0.DZ") == "J90.DZ"


def test_the_tag_read_in_pieces_becomes_the_one_of_the_team(read):
    """"Fenz.iliF" onde os outros quatro são .5F: a sigla de até 2 letras a mais também é comparada."""
    found = dict(read.feed.found)
    wrong = found.pop("Kyno.DZ")
    finder = SimpleNamespace(reader=read.feed.reader, found={**found, "Kyno.IIIZ": wrong})
    nomegrade._Finder._same_tag(finder)
    assert set(finder.found) == THEIRS
    # a sigla que é mesmo outra fica: a imagem não aceita a do time
    finder = SimpleNamespace(reader=read.feed.reader, found={"Kyno.5F": found["Fultz.DZ"], "Mamba.5F": found["Nuers.DZ"], "J90.DZ": found["J90.DZ"]})
    nomegrade._Finder._same_tag(finder)
    assert "J90.DZ" in finder.found


def test_the_name_that_changed_too_much_or_has_a_weak_tag_does_not_come_out():
    def ok(first, **margins):
        """{nome: bem lido?}; ``margins``: a margem da letra mais fraca de cada nome (posição, a outra letra, margem)."""
        found = {n: SimpleNamespace(spelled=SimpleNamespace(rivals={i: (0., z, m)}), kills=20, deaths=20)
                 for n, (i, z, m) in ((n.replace("_", "."), x) for n, x in margins.items())}
        return nomegrade.trusted(list(found), found, [(20, n) for n in first], nomegrade.OURS)

    firm = {"Kyno_DZ": (1, "v", .9), "Nuers_DZ": (1, "o", .9), "J90_DZ": (1, "6", .9)}
    names = ["Kyno.DZ", "Nuers.DZ", "J90.DZ"]
    assert all(ok(names + ["Spiff.EVX"], **firm, Spiff_EVX=(6, "F", .9)).values())
    got = ok(names + ["Spiff.EVX"], **firm, Spiff_EVX=(6, "F", .1))      # (a sigla que só ele tem, e a imagem não decide)
    assert [n for n in got if not got[n]] == ["Spiff.EVX"]
    got = ok(names + ["Spiff.EVX"], **{**firm, "J90_DZ": (4, "O", .1)}, Spiff_EVX=(6, "F", .9))        # (a do time: outros a leram)
    assert all(got.values())
    # o que mudou bastante desde a 1ª leitura do grupo precisa de todas as letras firmes; o que mudou demais nunca vale
    assert not ok(names + ["Vulqpur"], **firm, Vuhipur=(2, "k", .3))["Vuhipur"]
    assert ok(names + ["Vulqpur"], **firm, Vuhipur=(2, "k", .7))["Vuhipur"] and ok(names + ["Vuhipur"], **firm, Vuhipur=(2, "k", .3))["Vuhipur"]
    assert not ok(names + ["VuIqqpor"], **firm, Vuhipur=(2, "k", .9))["Vuhipur"]


# ------------------------------------------------------------------ uma tela só: a sigla

def single(tag: str) -> tuple[dict, dict]:
    """(as leituras, os recortes) de uma live de uma tela só: 3 linhas de verdade de cada adversário (``feed_sigla_unica.npz``, DZ
    12/14), com a sigla lida pelo OCR como ``tag``."""
    with np.load(DATA / "feed_sigla_unica.npz") as z:
        crops, who = z["recortes"], [str(n) for n in z["quem"]]
    ours = ["Atom.100T", "GMz.100T", "Hotancold.100T", "Spiritz.100T", "Kason.100T"]
    nicks = [f"{n}.{tag}" for n in dict.fromkeys(who)]
    kills = {"tab": {"leituras": [{"t": 50.0 * i, "linhas": [[n, .9, 0] for n in ours + nicks]} for i in range(4)]},
             "linhas": [{"tela": 0, "t": 10.0 * i, "n": 8, "obs": [[10.0 * i, 0] + [0.0, 0] * 12]} for i in range(len(who))],
             "ocr": [[i, 0, f"GMz.100T{n}.{tag}", .9] for i, n in enumerate(who)]}
    n = np.arange(len(who))
    return kills, {"recortes": crops, "linha": n, "tela": 0 * n, "pos": 0 * n}


def test_the_tag_of_the_single_tile_comes_from_the_image(monkeypatch):
    kills, crops = single("Dz")
    got = nomefeed.read([], kills, crops)
    assert got["grafias"] == {n: f"{n}.DZ" for n in ("Kyno", "Fultz", "Nuers", "njr", "J90")}     # (o OCR leu "Dz")
    # sem os recortes, ou com a imagem sem decidir, o nome sai como antes: sem a sigla
    assert nomefeed.read([], kills, None)["grafias"] == {}
    monkeypatch.setattr(nomeunica, "SURE", 9.0)
    assert nomefeed.read([], kills, crops)["grafias"] == {}


def test_the_name_the_tab_misreads_comes_from_the_kill_feed(monkeypatch):
    """CAG 12/4 Villa: o OCR do TAB dava "DOMan" e "NIna" nas 3 leituras, e o kill feed diz "DDMan" e "Nina"."""
    kills, crops = single("Dz")

    def with_tab(name: str, feed: str = "Nuers") -> dict:
        tab = {"leituras": [{**r, "linhas": [[n.replace("Nuers", name), *x] for n, *x in r["linhas"]]} for r in kills["tab"]["leituras"]]}
        return {**kills, "tab": tab, "ocr": [[i, k, text.replace("Nuers", feed), x] for i, k, text, x in kills["ocr"]]}

    rest = {n: f"{n}.DZ" for n in ("Kyno", "Fultz", "njr", "J90")}
    assert nomefeed.read([], with_tab("Nuens"), crops)["grafias"] == rest | {"Nuens": "Nuers.DZ"}
    # sem a imagem vale o que quase todas as leituras do kill feed dizem; com a imagem do lado do TAB, o do TAB
    assert nomefeed.read([], with_tab("Nuens"), None)["grafias"] == {"Nuens": "Nuers"}
    assert nomefeed.read([], with_tab("Nuers", "Nuens"), crops)["grafias"] == rest | {"Nuers": "Nuers.DZ"}
    # o OCR do feed que se divide não troca o nome do TAB
    split = with_tab("Nuers")
    split["ocr"].append([split["ocr"][0][0], 1, "GMz.100TNuens.Dz", .9])
    assert nomefeed.read([], split, crops)["grafias"] == rest | {"Nuers": "Nuers.DZ"}


def test_a_letter_missing_or_too_many_in_the_tab():
    """CAG 12/4 Villa round 12: o TAB dava "OMan" (no round 1, "DOMan"), e o kill feed diz "DDMan". Com uma letra a mais ou a menos, o
    nome é o que o kill feed e a imagem dizem; sem a imagem, o do TAB."""
    kills, crops = single("Dz")

    def names(old: str, new: str, images) -> dict:
        rows = [{**r, "linhas": [[n.replace(old, new), *x] for n, *x in r["linhas"]]} for r in kills["tab"]["leituras"]]
        return nomeunica.names({**kills, "tab": {"leituras": rows}}, images)

    rest = {n: f"{n}.DZ" for n in ("Kyno", "Fultz", "njr", "J90", "Nuers")}
    for old, new in (("Kyno", "Kyo"), ("Kyno", "yno"), ("J90", "J9"), ("Nuers", "Nuerrs"), ("Fultz", "Futz")):
        others = {n: text for n, text in rest.items() if n != old}
        assert names(old, new, crops) == others | {new: rest[old]}, new
        assert names(old, new, None) == {}


def test_a_letter_of_an_icon_does_not_enter_the_name():
    """O OCR do kill feed cola no nick um pedaço do ícone ("TKyno"): a imagem diz que o nome é o do TAB."""
    kills, crops = single("Dz")
    for junk in "TW":
        dirty = [[i, k, text.replace("Kyno", junk + "Kyno"), x] for i, k, text, x in kills["ocr"]]
        assert nomeunica.names({**kills, "ocr": dirty}, crops)["Kyno"] == "Kyno.DZ"
        # uma vez ou outra, nem se pergunta
        once = [*kills["ocr"], *dirty[-3:]]
        assert nomeunica.names({**kills, "ocr": once}, None) == {}


def test_the_tag_goes_to_the_moments():
    match = MatchMap(1, [RoundEvent(100.0, 104.0, 1, "W", "", 0.9, kills=KF.RoundKills({}, set(), [], moments=[
        M.Moment("GMZ", M.KILL, "2:20", 90.0, "", "Kyno"), M.Moment("Atom", M.DEATH, "1:30", 95.0, "", "Raid"),
        M.Moment("Atom", M.KILL, "1:20", 95.0, "", "?"), M.Moment("Atom", M.KILL, "1:10", 95.0, "", "TK")]))])
    OP.fill([match], {"ocr": [], OP.KEY: {"leitor": 1, "grafias": {"Kyno": "Kyno.DZ"}, "tempo": 0.0}})
    assert [m.text() for m in moments([match])] == ["GMZ matou Kyno.DZ 2:20", "Atom morreu para Raid 1:30", "Atom kill 1:20", "Atom kill 1:10"]


def test_the_writings_the_ocr_mixes_up():
    assert {"DZ", "Dz"} <= set(nomeunica.writings("Dz")) and "C9" in nomeunica.writings("cg") and "EVX" in nomeunica.writings("EVx")


def test_the_same_player_with_and_without_the_tag():
    assert OP.same_nick("Kyno", "Kyno.DZ") and OP.same_nick("Sha?iko.G2", "Shaiiko.G2") and not OP.same_nick("Kyno.DZ", "Nuers.DZ")
    assert OP.better("Kyno", "Kyno.DZ") == "Kyno.DZ" and OP.better("Kyno.DZ", "Kyno") == "Kyno.DZ"
    assert OP.better("Sha?iko.G2", "Shaiiko.G2") == "Shaiiko.G2" and OP.better("Shaiiko.G2", "Sha?iko.G2") == "Shaiiko.G2"
    assert OP.whole("=Kyno.DZ") == "Kyno.DZ" and OP.shown("Sha?iko.G2") == "Sha?iko"


@pytest.mark.parametrize("gaps, names", [((60., 55.), ["Fulano.XYZ", "Fulano.XYZ"]), ((60., 30.), ["Fulano.XYZ", "?"]),
                                         ((30., 60.), ["?", "Fulano.XYZ"])])
def test_the_dead_one_still_kills_with_what_he_left(gaps, names):
    """Ele morre e 20 s depois a armadilha dele mata: com os dois nomes lidos com folga valem os dois; senão, só o mais bem lido."""
    events = [nomegrade.Event("kill", "Atom", 0, 1, 100., [(0, 0)]), nomegrade.Event("morte", "GMZ", 0, 1, 120., [(0, 1)])]
    assert nomegrade.game_rules(events, [nomegrade.Read("Fulano.XYZ", gap, 1.) for gap in gaps])[0] == names
