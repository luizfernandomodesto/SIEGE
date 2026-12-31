"""O relógio das kills na planilha oficial: a aba "Kill Timings", uma linha por kill, por morte e por plant.

A planilha destes testes é inventada, e o script do Google é o de mentira de ``test_oficial_envio`` (nos últimos testes, o de
verdade, no node). Os horários vão depois da "Dados das Taticas", que não muda, e nada deles pode atrapalhar o resto."""

from __future__ import annotations

import csv
import copy
import datetime as dt
from dataclasses import replace

import pytest
from test_oficial import WLS, block, link, map_out, reply, translated, who
from test_oficial_envio import FakeScript, half_done, sending, shopify
from test_oficial_rede import Google, needs_node

from r6rounds import oficial_desfazer as U
from r6rounds import oficial_envio as E
from r6rounds import oficial_relogio as C
from r6rounds.momentos import Moment
from r6rounds.oficial import CLOCK_NEVER, CLOCK_NOT_YET, PLAYERS, SIDES, Sheet
from r6rounds.oficial_rede import UPDATE_CLOCK, UPDATE_PICKS, UPDATE_PICKS_AND_CLOCK, UPDATE_TITLES

BOMB = "(Border) Armory"


def moment(name, kind, clock, n, at, video="abcdefghijk"):
    """Um momento do round ``n``, ``at`` segundos depois do começo dele."""
    return Moment(name, kind, clock, 300.0 * n + at + 5, link(n, video, at) if clock != "?" else "")


def timed(n, video="abcdefghijk"):
    """Os momentos do round das kills de ``round_out``: GMZ, Atom, a morte do Kason, o plant (do Atom no ataque, deles na defesa)
    e a 2ª kill do Atom depois."""
    return (moment("GMZ", "kill", "2:20", n, 40, video), moment("Atom", "kill", "2:00", n, 60, video),
            moment("Kason", "morreu", "1:30", n, 90, video),
            moment("Atom" if n <= 6 else "Adversário", "plant", "0:41", n, 139, video),
            moment("Atom", "kill", "plant +0:12", n, 151, video))


def live(name="Border", changes=None, vod="abcdefghijk", **kw):
    """Um mapa com a hora de cada kill. ``changes``: {round: campos do ``RoundOut``}; ``vod``: o vídeo dos links."""
    changes = {n: {"obj": who("Atom" if n <= 6 else ""), **(changes or {}).get(n, {})} for n in range(1, 13)}
    out = map_out(name, changes=changes, **kw)
    return replace(out, rounds=tuple(replace(r, url=r.url and link(r.round, vod), moments=r.moments or timed(r.round, vod))
                                     for r in out.rounds))


def rows_of(script, n, name="Border"):
    """(jogador, evento, relógio, pós-plant) das linhas do round, na ordem da aba."""
    return [(row[7], row[8], row[10], row[11]) for row in script.clock or () if (row[2], row[3]) == (name, n)]


def filled(script, n, **values):
    """Põe valores na linha do round ``n`` do Border (linhas 14 a 25)."""
    for title, value in values.items():
        script.put(13 + n, title.replace("_", " "), value)


ROUND = [("GMZ", "Kill", "2:20", ""), ("Atom", "Kill", "2:00", ""), ("Kason", "Died", "1:30", ""), ("Atom", "Plant", "0:41", ""),
         ("Atom", "Kill", "", "0:12")]
DEFENSE = [("Enemy", *row[1:]) if row[1] == "Plant" else row for row in ROUND]


@pytest.fixture
def sheet():
    return FakeScript(shopify(), half_done())


def sent(script, *maps, **kw):
    """(0.17.62) Os vídeos vão como scrim nova: a "Dados das Taticas" não é o assunto destes testes, e sem a marca o mapa que não
    está na planilha esperaria a resposta dele (e os horários com ele)."""
    s = sending(script, *(maps or (live(),)), **{"new": True, **kw})
    s.send()
    return s


# ------------------------------------------------------------------ as linhas

def test_the_tab_is_made_and_each_kill_has_its_line(sheet, tmp_path):
    s = sent(sheet, folder=tmp_path)
    assert (s.error, s.notices, s.clashes) == ("", [], []) and sheet.log == ["ler", "gravar", "ler_relogio", "gravar_relogio"]
    assert len(sheet.clock) == 60 and [r[3] for r in sheet.clock] == sorted(r[3] for r in sheet.clock)
    assert sheet.clock[0] == ["2027-03-05", "Five Fears", "Border", 1, "Ataque", "W", BOMB, "GMZ", "Kill", "?", "2:20", "", link(1, slip=40)]
    assert sheet.clock[4][7:] == ["Atom", "Kill", "?", "", "0:12", link(1, slip=151)]
    assert all(rows_of(sheet, n) == (ROUND if n <= 6 else DEFENSE) for n in range(1, 13))
    m, = s.maps
    assert (m.clock_new, m.clock_unknown, m.clock_changed, m.clock_waits, m.clock_notes) == (60, 0, 0, {}, [])
    raw = (tmp_path / "live" / E.CLOCK_FILE).read_bytes()
    lines = list(csv.reader(raw.decode("utf-8-sig").splitlines(), delimiter=";"))
    assert raw.startswith(b"\xef\xbb\xbf") and tuple(lines[0]) == E.CLOCK_HEADER and len(lines) == 61
    assert lines[1] == ["2027-03-06 21:30:00", "Five Fears 03/05 Border", "1", "GMZ", "Kill", "?", "2:20", "", link(1, slip=40), "gravado"]


def test_sending_again_changes_nothing(sheet, tmp_path):
    sent(sheet, folder=tmp_path)
    before, tab = [list(r) for r in sheet.rows], [list(r) for r in sheet.clock]
    s = sent(sheet, folder=tmp_path)
    assert sheet.log[4:] == ["ler", "ler_relogio"] and (sheet.rows, sheet.clock) == (before, tab)
    assert (s.maps[0].clock_new, s.clashes, s.notices, s.maps[0].clock_notes) == (0, [], [], [])


def test_the_rest_of_the_sheet_is_never_a_line_different(sheet):
    """A "Dados das Taticas" recebe exatamente o que recebia antes de a aba existir."""
    other = FakeScript(shopify(), half_done())
    sent(other, replace(live(), rounds=tuple(replace(r, moments=()) for r in live().rounds)))
    sent(sheet)
    assert sheet.rows == other.rows and other.clock is None and "ler_relogio" not in other.log


def test_the_kills_are_the_ones_of_the_sheet(sheet):
    """Ele corrigiu kills na planilha: jogador e quantidade são os de lá, e o que o programa não viu sai "?"."""
    filled(sheet, 1, GMZ_Kills=2, Atom_Kills=1, Kason_Died=True, Atom_Objetive=True)
    filled(sheet, 2, Spiritz_Kills=3, Atom_Kills=0, GMZ_Kills=0, Kason_Kills=0, Hotancold_Kills=0, GMZ_Died=True, Atom_Objetive=True)
    s = sent(sheet)
    # (com 2 kills lidas e 1 na planilha, não se sabe qual das duas é: "?")
    assert rows_of(sheet, 1) == [("GMZ", "Kill", "2:20", ""), ("Kason", "Died", "1:30", ""), ("Atom", "Plant", "0:41", ""),
                                 ("Atom", "Kill", "?", ""), ("GMZ", "Kill", "?", "")]
    assert rows_of(sheet, 2) == [("Atom", "Plant", "0:41", ""), ("GMZ", "Died", "?", "")] + [("Spiritz", "Kill", "?", "")] * 3
    assert {r[12] for r in sheet.clock if r[3] == 2 and r[10] == "?"} == {link(2)}       # sem a hora, o começo do round
    note, = s.maps[0].clock_notes
    assert note.startswith("horários das kills: nos rounds 1 e 2 valem as kills e mortes da planilha, que não são as do programa")
    assert "(round 1: Atom 1 (programa: 2), GMZ 2 (programa: 1); round 2: Atom 0 (programa: 2)" in note
    assert note.endswith("GMZ morreu (programa: não), Kason não morreu (programa: morreu))")
    # a pergunta das kills continua lá, e não segura a hora; no envio seguinte, nada muda e o aviso não se repete
    assert [x.round for _, x in s.clashes if x.what == "Kills"] == [1, 2]
    tab = [list(r) for r in sheet.clock]
    s = sent(sheet)
    assert sheet.clock == tab and not s.maps[0].clock_notes and s.maps[0].clock_new == 0


def test_the_planter_is_the_one_of_the_sheet(sheet):
    kills = {"kills": {**dict.fromkeys(PLAYERS, 0), "Atom": 1}, "died": who("GMZ")}
    base = (moment("Atom", "kill", "2:00", 1, 60), moment("GMZ", "morreu", "1:30", 1, 90))
    plants = {1: "?", 2: "Atom", 3: "Enemy", 4: "Atom", 5: "?"}
    changes = {n: {**kills, "moments": (*base, moment(name, "plant", "0:41", n, 139))} for n, name in plants.items()}
    changes[4]["obj"] = changes[5]["obj"] = who("")
    changes[6] = {**kills, "moments": base}                    # (o plant que o programa não viu)
    for n in (1, 2, 3, 6):
        filled(sheet, n, Kason_Objetivo=True)
    s = sent(sheet, live(changes=changes))
    # (no round 4 ninguém está marcado no Objetivo: a aba não pode dar um nome que a planilha não dá)
    assert [next((r[0], r[2]) for r in rows_of(sheet, n) if r[1] == "Plant") for n in changes] == [
        ("Kason", "0:41"), ("Kason", "0:41"), ("Kason", "0:41"), ("?", "0:41"), ("?", "0:41"), ("Kason", "?")]
    assert s.error == ""
    # na defesa, o plant é deles, e o Objetivo é a desativação
    out = live(changes={9: {**kills, "moments": (*base, moment("?", "plant", "0:41", 9, 139))}})
    script = FakeScript(shopify(), half_done())
    filled(script, 9, Kason_Objetivo=True)
    sent(script, out)
    assert ("Enemy", "Plant", "0:41", "") in rows_of(script, 9)


def test_the_planter_in_doubt_gets_the_name_when_he_marks_it(sheet):
    """O programa ficou em dúvida e pôs "?" no Objetivo: o plant sai com "?" no jogador. Marcado por ele, o nome entra."""
    doubt = {2: {"obj": None, "unsure": frozenset({"obj"})}}
    s = sent(sheet, live(changes=doubt))
    assert {Sheet.from_reply(sheet.data).get(15, f"obj:{name}") for name in PLAYERS} == {"?"}
    assert ("?", "Plant", "0:41", "") in rows_of(sheet, 2)
    filled(sheet, 2, Kason_Objetivo=True)
    s = sent(sheet, live(changes=doubt))
    assert ("Kason", "Plant", "0:41", "") in rows_of(sheet, 2) and C.WHAT not in {x.what for _, x in s.clashes}


def test_a_round_without_kills_and_deaths_is_not_one_he_did_not_fill():
    """Tudo em branco espera, e o branco de quem o programa viu matar também; o 0 escrito, não: é um round em que só houve o plant."""
    zero = {f"{name} Kills": 0 for name in PLAYERS}
    rows = block("Five Fears", "2027-03-05", "Border", 1, WLS, {2: zero, 3: {**zero, "Kason Died": True}, 4: {"GMZ Kills": "?"},
                                                                     5: {"Kason Died": True}})
    plan = C.wanted(Sheet.from_reply(reply(rows)), [C.MapIn(0, live(), "Border", 2)])
    assert plan.waits == {0: dict.fromkeys((1, *range(4, 13)), C.ASKED)}
    assert [[(r.who, r.event, r.clock, r.after) for r in w.rows] for w in plan.wants] == [
        [("?", "Plant", "0:41", "")], [("Kason", "Died", "1:30", ""), ("?", "Plant", "0:41", "")]]


def test_what_the_google_would_read_as_a_formula_never_goes():
    assert C._text("  '=SOMA(A1)") == "SOMA(A1)" and C._text("-") == "" and C._text(" ? ") == "?" and len(C._text("x" * 90)) == 60
    assert C._times("plant +0:12") == ("", "0:12") and C._times("2:20") == ("2:20", "") and C._times("02:20") == ("2:20", "")
    assert C._times("?") == C._times("4:10") == C._times("=1") == C._times("plant +") == ("?", "")
    assert C._url("https://youtu.be/abcdefghijk?t=65") == "https://www.youtube.com/watch?v=abcdefghijk&t=65s" and C._url("=1") == ""


# ------------------------------------------------------------------ a aba já criada, com o lugar de cada kill

def reserved(script):
    """A aba feita à mão da "Dados das Taticas": por jogador, as kills e a morte dele, e o plant no fim; sem as horas."""
    sheet, rows = Sheet.from_reply(script.data), []
    for b in sorted((b for b in sheet.blocks if b.date), key=lambda b: (b.date, b.start)):
        for n in range(1, 13):
            at = b.start + n - 1
            events = [(who, "Kill") for who in PLAYERS for _ in range(sheet.get(at, f"kills:{who}") or 0)]
            events += [(who, "Died") for who in PLAYERS if sheet.get(at, f"died:{who}") is True]
            events += [(who, "Plant") for who in PLAYERS if sheet.get(at, f"obj:{who}") is True and n <= 6]
            rows += [[b.date.isoformat(), b.team, b.map, n, sheet.get(at, "side"), sheet.get(at, "result"),
                      sheet.get(at, "bomb"), *event, "", "", "", sheet.get(at, "url")] for event in events]
    script.clock = rows
    return script


@pytest.fixture
def ready():
    """Dois mapas já preenchidos na "Dados das Taticas" e a aba com o lugar deles: o Bank de 01/03 e o Border de 05/03."""
    script = FakeScript(block("Shopify", "2027-03-01", "Bank"), block("Five Fears", "2027-03-05", "Border"))
    nobody = who("")
    sent(script, bank(moments=(), obj=nobody), replace(live(), rounds=map_out().rounds))
    assert script.clock is None and script.get(14, "Atom Kills") == 2
    filled(script, 1, Atom_Objetive=True)
    reserved(script)
    for line in (*range(2, 8), *range(15, 20)):                # (os outros plants, ele marcou depois de fazer a aba)
        script.put(line, "Atom Objetive", True)
    return script


def bank(**kw):
    out = live("Bank", team="SHOPIFY", date="2027-03-01", vod="bankbankban")
    return replace(out, rounds=tuple(replace(r, **kw) for r in out.rounds))


def test_the_reserved_lines_are_filled_without_asking(ready, tmp_path):
    """É a regra dele: o que está em branco e já tem o lugar, o programa preenche sozinho."""
    before, places = [list(r) for r in ready.rows], [r[:4] for r in ready.clock]
    assert rows_of(ready, 1) == [("Atom", "Kill", "", "")] * 2 + [("GMZ", "Kill", "", ""), ("Kason", "Died", "", ""),
                                                                  ("Atom", "Plant", "", "")]
    s = sent(ready, folder=tmp_path)
    assert (s.clashes, s.notices, s.warnings, s.error) == ([], [], [], "") and ready.rows == before
    # na ordem do relógio, com o link do momento; o plant que não tinha lugar entrou
    assert [rows_of(ready, n) for n in (1, 2, 7)] == [ROUND, ROUND, DEFENSE] and ready.clock[48][12] == link(1, slip=40)
    m, = s.maps
    assert (m.clock_new, m.clock_unknown, m.clock_changed) == (60, 0, 0) and len(ready.clock) == len(places) + 11
    # o mapa que não foi neste envio continua em branco, e a ordem da aba é a mesma
    assert {tuple(r[10:12]) for r in ready.clock if r[2] == "Bank"} == {("", "")}
    assert [r[:4] for r in ready.clock] == sorted(r[:4] for r in ready.clock)
    lines = list(csv.reader((tmp_path / "live" / E.CLOCK_FILE).read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    assert len(lines) == 61 and {r[-1] for r in lines[1:]} == {"gravado"}
    tab = [list(r) for r in ready.clock]
    s = sent(ready)
    assert ready.clock == tab and not s.maps[0].clock_new and not s.maps[0].clock_changed and ready.log[-1] == "ler_relogio"


def test_what_the_program_does_not_know_is_a_question_mark_and_he_can_write_over_it(ready):
    unknown = tuple(m._replace(clock="?", link="") if m.who == "Kason" else m for m in timed(1))
    old = live(changes={1: {"moments": unknown}, 2: {"moments": tuple(m._replace(clock="?", link="") for m in timed(2))}})
    s = sent(ready, old)
    assert rows_of(ready, 1) == [("Kason", "Died", "?", "") if r[0] == "Kason" else r for r in ROUND]
    assert {r[2] for r in rows_of(ready, 2)} == {"?"} and {r[12] for r in ready.clock if r[2:4] == ["Border", 2]} == {link(2)}
    assert (s.maps[0].clock_new, s.maps[0].clock_unknown) == (54, 6) and not s.clashes
    death = next(i for i, r in enumerate(ready.clock) if r[2:4] == ["Border", 1] and r[8] == "Died")
    ready.clock[death][10] = "01:31"                            # (do jeito que ele digitar)
    tab = [list(r) for r in ready.clock]
    s = sent(ready, old)
    assert ready.clock == tab and not s.clashes
    s = sent(ready)                                            # a versão nova lê as que faltavam: a dele fica
    assert not s.clashes and rows_of(ready, 2) == ROUND
    assert (ready.clock[death][10], ready.clock[death][12]) == ("1:31", link(1, slip=90))


def test_the_line_with_a_question_mark_opens_the_video_at_the_kill(ready):
    """A hora da kill não ficou legível, mas o ponto do vídeo sim: é ele que serve para conferir, na linha que já existe também."""
    unread = tuple(m._replace(clock="?") if m.who == "Kason" else m for m in timed(1))
    sent(ready, live(changes={1: {"moments": unread}}))
    at = next(i for i, r in enumerate(ready.clock) if r[2:4] == ["Border", 1] and r[8] == "Died")
    assert ready.clock[at][10:] == ["?", "", link(1, slip=90)]
    # sem o ponto do vídeo, o link que está lá fica
    sent(ready, live(changes={1: {"moments": tuple(m._replace(link="") for m in unread)}}))
    assert ready.clock[at][12] == link(1, slip=90)


def test_a_link_that_is_not_a_video_does_not_hold_the_live(ready):
    """Ele pôs o link de um clipe de outro site numa linha: o script só grava links do YouTube, e recusaria o vídeo inteiro."""
    row = next(r for r in ready.clock if r[2:4] == ["Border", 1] and r[8] == "Died")
    row[12] = "https://exemplo.com/clipe"
    unread = tuple(m._replace(clock="?", link="") if m.who == "Kason" else m for m in timed(1))
    s = sent(ready, live(changes={1: {"moments": unread}}))
    assert not s.clashes and ("Kason", "Died", "?", "") in rows_of(ready, 1)
    assert {r[12] for r in ready.clock if r[2:4] == ["Border", 1] and r[8] == "Died"} == {link(1)}


def test_a_round_he_started_to_write(ready):
    """As horas que ele digitou batem (até 1 s): o resto do round entra sozinho. Uma não bate: uma pergunta para o round."""
    def write(n, name, event, value, col=10):
        next(r for r in ready.clock if r[2:4] == ["Border", n] and r[7:9] == [name, event] and not r[10] and not r[11])[col] = value

    write(1, "Atom", "Kill", "2:01")
    write(1, "Atom", "Kill", "0:12", 11)
    write(2, "GMZ", "Kill", "1:55")
    write(3, "Kason", "Died", "1:30")
    write(3, "Atom", "Kill", "1:59")
    write(4, "Atom", "Kill", "2.00")                           # (escrita de outro jeito)
    s = sent(ready)
    assert rows_of(ready, 1) == [r if r[2] != "2:00" else ("Atom", "Kill", "2:01", "") for r in ROUND]
    assert rows_of(ready, 3) == [r if r[2] != "2:00" else ("Atom", "Kill", "1:59", "") for r in ROUND]
    assert next(r[12] for r in ready.clock if r[2:4] == ["Border", 1] and r[10] == "2:01") == link(1, slip=60)
    (_, x), = s.clashes
    assert (x.round, x.sheet, x.program) == (2, "GMZ Kill 1:55", "GMZ Kill 2:20; Atom Plant 0:41")
    assert x.note == "o round passa de 4 para 5 linhas" and [r[2] for r in rows_of(ready, 2)].count("") == 3
    assert "o round 4 tem na aba uma linha escrita de outro jeito" in s.maps[0].clock_notes[0] and ("Atom", "Kill", "2.00", "") in \
        rows_of(ready, 4)
    s.replace(s.clashes)
    assert rows_of(ready, 2) == ROUND and not s.clashes


def test_the_kills_he_corrected_after_the_tab_was_made(ready):
    """A linha reservada da kill que saiu da "Dados das Taticas" sai sozinha, e a que entrou ganha a dela."""
    filled(ready, 1, Atom_Kills=1, Spiritz_Kills=1)
    filled(ready, 2, Side="Defesa", Bomb="(Border) Vent", W_OR_L="L")
    s = sent(ready)
    assert [x.what for _, x in s.clashes if x.what == C.WHAT] == []
    assert rows_of(ready, 1) == [("GMZ", "Kill", "2:20", ""), ("Kason", "Died", "1:30", ""), ("Atom", "Plant", "0:41", ""),
                                 ("Atom", "Kill", "?", ""), ("Spiritz", "Kill", "?", "")]
    assert {tuple(r[4:7]) for r in ready.clock if r[2:4] == ["Border", 2]} == {("Defesa", "L", "(Border) Vent")}
    assert rows_of(ready, 2) == DEFENSE


def test_the_map_he_corrected_after_the_tab_was_made(ready):
    """Outro time na "Dados das Taticas": as linhas reservadas são achadas pelo começo do round, e seguem sem perguntar."""
    for n in range(12):
        ready.put(14 + n, "Team Name", "Outro Time")
    size = len(ready.clock)
    s = sent(ready, live(team="OUTRO TIME"))
    assert not s.clashes and {r[1] for r in ready.clock if r[2] == "Border"} == {"Outro Time"} and len(ready.clock) == size + 11


def test_a_new_round_goes_to_its_place_in_the_tab(ready):
    """A ordem da aba é a da "Dados das Taticas" (o dia, e nele a ordem dos blocos), e não a do envio."""
    whole = [list(r) for r in ready.clock]
    ready.clock = [r for r in whole if (r[2], r[3]) not in (("Border", 1), ("Border", 5), ("Border", 6), ("Bank", 12))]
    kafe = live("Kafe", team="SHOPIFY", date="2027-03-03", video="kafe", vod="kafekafekaf")      # (bloco novo, no fim da planilha)
    s = sent(ready, kafe, live(), replace(bank(), video="bank"))
    assert (s.clashes, s.warnings) == ([], []) and ready.get(26, "Map") == "Kafe"
    order = list(dict.fromkeys((r[2], r[3]) for r in ready.clock))
    assert order == [(name, n) for name in ("Bank", "Kafe", "Border") for n in range(1, 13)] and len(ready.clock) == 180
    assert ready.log.count("gravar_relogio") == 1


def test_with_the_tab_in_another_order_the_new_rounds_go_to_the_end(ready):
    ready.clock = sorted((r for r in ready.clock if (r[2], r[3]) != ("Bank", 4)), key=lambda r: (r[7], r[8], r[0], r[3]))
    s = sent(ready)                                            # (nada de novo: só o que já tem lugar)
    assert not s.warnings and not s.clashes and all(sorted(rows_of(ready, n)) == sorted(ROUND) for n in range(1, 7))
    s = sent(ready, bank())
    assert s.warnings == [E.CLOCK_UNSORTED.format("Dados das Taticas")] and rows_of(ready, 4, "Bank") == ROUND
    assert [r[2:4] for r in ready.clock[-5:]] == [["Bank", 4]] * 5 and not s.clashes


# ------------------------------------------------------------------ o que espera

def test_with_the_names_in_english(ready):
    """A oficial traduzida (Player, Objective, Attack e Defense) e com o nome novo da aba: as mesmas horas, com o Side de lá."""
    for start in (2, 14):
        for n in range(12):
            ready.put(start + n, "Side", list(SIDES)[n > 5])               # (a aba velha)
    english = FakeScript()
    english.data = translated(ready.data, "Round Data")
    assert {r[4] for r in reserved(ready).clock} == set(SIDES) and {r[4] for r in reserved(english).clock} == set(SIDES.values())
    new = live("Lair", team="SHOPIFY", video="c", date="2027-03-03")
    for script in (ready, english):
        s = sent(script, live(), new)
        assert (s.error, s.notices, s.warnings, s.clashes) == ("", [], [], []) and s.tab_name == script.data["aba"]
    assert english.clock == [[*r[:4], SIDES[r[4]], *r[5:]] for r in ready.clock] and rows_of(english, 9) == DEFENSE
    # a linha com o lado na língua antiga acompanha a "Round Data" quando o round é mexido, e a ordem trocada cita o nome dela
    row = next(r for r in english.clock if r[2:4] == ["Border", 1] and r[8] == "Plant")
    row[4], row[10] = "Ataque", "?"
    english.clock.sort(key=lambda r: (r[7], r[8]))
    s = sent(english, live(), live("Villa", team="SHOPIFY", video="d", date="2027-03-02"))
    assert (row in english.clock, {r[4] for r in english.clock}) == (False, set(SIDES.values()))
    assert s.warnings == [E.CLOCK_UNSORTED.format("Round Data")]


def test_rounds_he_did_not_fill_yet_wait(sheet):
    """Kills "?", linha "Not Played" e mapa sem a confirmação: a hora vai no envio de depois de ele resolver."""
    doubt = {"doubt": "round ganho por eliminação com 3 kills (faltam 2)", "unsure": frozenset({"kills"})}
    filled(sheet, 3, W_OR_L="Not Played")
    out, other = live(changes={2: doubt}), live("Kafe", team="TIME NOVO", video="outra")
    s = sent(sheet, out, other)
    assert sheet.get(15, "Atom Kills") == "?" and s.waiting == [1]
    assert s.maps[0].clock_waits == {2: C.ASKED, 3: C.HELD} and s.maps[1].clock_waits == dict.fromkeys(range(1, 13), C.UNSURE_MAP)
    assert {r[3] for r in sheet.clock} == {1, *range(4, 13)} and {r[2] for r in sheet.clock} == {"Border"}
    s.confirm([1])
    assert len([r for r in sheet.clock if r[2] == "Kafe"]) == 60 and not s.maps[1].clock_waits and s.maps[0].clock_new == 50
    # ele conferiu as kills no vídeo e escreveu na planilha
    filled(sheet, 2, Atom_Kills=2, GMZ_Kills=1, Hotancold_Kills=0, Spiritz_Kills=0, Kason_Kills=0, Kason_Died=True)
    s = sent(sheet, out)
    assert rows_of(sheet, 2) == ROUND and s.maps[0].clock_new == 5
    assert [r[3] for r in sheet.clock[:15]] == [1] * 5 + [2] * 5 + [4] * 5       # (no lugar dele, e não no fim)


def test_only_waiting_rounds_do_not_make_an_empty_tab():
    script = FakeScript(shopify())
    s = sent(script, live(team="TIME NOVO"))
    assert s.waiting == [0] and script.clock is None and script.log == ["ler"]


def test_the_times_follow_the_kills_he_replaces(sheet, tmp_path):
    """Ele manda trocar as kills do round na janela: as linhas do programa na aba mudam junto, sem outra pergunta."""
    filled(sheet, 1, Atom_Kills=3, GMZ_Kills=1, Kason_Died=True, Atom_Objetive=True)
    s = sent(sheet, folder=tmp_path)
    assert rows_of(sheet, 1) == [*ROUND, ("Atom", "Kill", "?", "")]
    s.replace([t for t in s.clashes if t[1].what == "Kills"])
    assert sheet.get(14, "Atom Kills") == 2 and rows_of(sheet, 1) == ROUND and s.maps[0].clock_changed == 1
    assert sheet.log[4:] == ["gravar", "ler", "ler_relogio", "gravar_relogio"] and not s.clashes and not s.maps[0].clock_notes
    last = list(csv.reader((tmp_path / "live" / E.CLOCK_FILE).read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))[-10:]
    assert last[-1][3:5] + last[-1][6:8] + last[-1][9:] == ["Atom", "Kill", "?", "", "saiu"] and {r[-1] for r in last[:-1]} == {"gravado"}


def test_what_he_wrote_in_the_tab_does_not_follow(sheet):
    """Trocadas as kills, o round da aba em que ele mexeu continua sendo uma pergunta."""
    filled(sheet, 1, Atom_Kills=3, GMZ_Kills=1, Kason_Died=True, Atom_Objetive=True)
    s = sent(sheet)
    sheet.clock[0][10] = "2:55"
    s.replace([t for t in s.clashes if t[1].what == "Kills"])
    (_, x), = s.clashes
    assert (x.what, x.round) == (C.WHAT, 1) and x.sheet.startswith("GMZ Kill 2:55") and rows_of(sheet, 1)[0][2] == "2:55"


# ------------------------------------------------------------------ o que já está na aba

def test_what_he_wrote_is_a_question_for_each_round(sheet):
    sent(sheet)
    sheet.clock[0][10] = "2:55"                                 # round 1: outra hora
    del sheet.clock[1]                                         # ... e apagou uma kill
    sheet.clock[4][7] = "Hotancold"                            # round 2: a kill do GMZ é de outro
    sheet.clock.insert(9, [*sheet.clock[9][:7], "Spiritz", "Died", "", "1:05", "", ""])      # round 3: uma morte a mais
    s = sent(sheet)
    assert [(x.what, x.round, x.sheet, x.program) for _, x in s.clashes] == [
        (C.WHAT, 1, "GMZ Kill 2:55", "GMZ Kill 2:20; Atom Kill 2:00"), (C.WHAT, 2, "Hotancold Kill 2:20", "GMZ Kill 2:20"),
        (C.WHAT, 3, "Spiritz Morreu 1:05", "não tem")]
    assert [x.note for _, x in s.clashes] == ["o round passa de 4 para 5 linhas", "", "o round passa de 6 para 5 linhas"]
    assert s.clashes[0][1].url == link(1)
    s.replace(s.clashes[:2])
    assert rows_of(sheet, 1) == rows_of(sheet, 2) == ROUND and len(sheet.clock) == 61
    assert [x.round for _, x in s.clashes] == [3] and s.maps[0].clock_changed == 2 and s.replaced == 0
    assert "gravar" not in sheet.log[-5:]                      # a "Dados das Taticas" só foi lida


def test_a_bomb_of_a_send_to_another_sheet_does_not_count_as_the_program_s(sheet, tmp_path):
    """Um teste numa cópia da planilha pôs essa bomb no round: na oficial, quem escreveu foi ele, e a pergunta continua."""
    other = "(Border) Tellers"

    def diary(mark):
        return U.Diary(mark, "live", lambda: dt.datetime(2027, 3, 6, 21, 30))

    sent(copy.deepcopy(sheet), live(changes={1: {"bomb": other}}), folder=tmp_path, diary=diary("copia"))
    sent(sheet, folder=tmp_path, diary=diary("folha"))
    for row in sheet.clock:
        if row[3] == 1:
            row[6] = other
    assert sent(sheet, folder=tmp_path, diary=diary("folha")).clashes
    assert {r[6] for r in sheet.clock if r[3] == 1} == {other}


def test_a_bomb_he_wrote_in_the_tab_is_a_question(sheet, tmp_path):
    """A que não é a da "Dados das Taticas" nem uma que o programa pôs foi ele que escreveu: só muda se ele marcar. A que o
    programa pôs (o diário do envio diz) segue a correção dele na outra aba, sem perguntar."""
    def diary():
        return U.Diary("folha", "live", lambda: dt.datetime(2027, 3, 6, 21, 30))

    sent(sheet, folder=tmp_path, diary=diary())
    sheet.clock[1][6] = "(Border) Tellers"
    before = [list(r) for r in sheet.clock]
    s = sent(sheet, folder=tmp_path, diary=diary())
    [(_, x)] = s.clashes
    assert (x.what, x.round, x.sheet, x.program) == (C.WHAT, 1, "Bomb (Border) Tellers", f"Bomb {BOMB}") and sheet.clock == before
    s.replace(s.clashes)
    assert not s.clashes and {r[6] for r in sheet.clock if r[3] == 1} == {BOMB}
    filled(sheet, 1, Bomb="(Border) Vent")
    s = sent(sheet, live(changes={1: {"bomb": "(Border) Vent"}}), folder=tmp_path, diary=diary())
    assert not s.clashes and {r[6] for r in sheet.clock if r[3] == 1} == {"(Border) Vent"}


def test_what_is_a_copy_of_the_sheet_follows_it(sheet):
    """Side, W/L e o link do momento não são perguntas, e a linha que falta entra sozinha. (A Bomb: ``test_a_bomb_he_wrote...``)"""
    sent(sheet)
    want = [list(r) for r in sheet.clock]
    sheet.clock[0][4:7], sheet.clock[1][12] = ["Defesa", "?", "?"], link(1)
    del sheet.clock[7]
    s = sent(sheet)
    assert (s.clashes, sheet.clock) == ([], want) and (s.maps[0].clock_new, s.maps[0].clock_changed) == (1, 1)
    # o link de outro vídeo da mesma partida serve, e o "?" da planilha não apaga a bomb da aba
    sheet.clock[1][12] = link(1, "lmnopqrstuv", 60)
    filled(sheet, 1, Bomb="?")
    s = sent(sheet, live(changes={1: {"bomb": ""}}))
    assert sheet.clock[1][12] == link(1, "lmnopqrstuv", 60) and sheet.clock[0][6] == BOMB and not s.maps[0].clock_changed


def test_the_kill_he_gave_to_another_player_later_is_explained(sheet):
    """Depois do envio ele corrigiu o autor na "Dados das Taticas": quem pede a troca é a correção dele, e não o programa."""
    sent(sheet)
    filled(sheet, 1, GMZ_Kills=0, Spiritz_Kills=1)
    s = sent(sheet)
    x = next(x for _, x in s.clashes if x.what == C.WHAT)
    assert (x.sheet, x.program) == ("GMZ Kill 2:20", "Spiritz Kill ?")
    assert x.note == 'as kills são as da "Dados das Taticas", que não são as do programa: marcar acerta esta aba com ela'
    filled(sheet, 1, GMZ_Kills=1, Spiritz_Kills=0)                # (voltou atrás: não há o que acertar)
    assert C.WHAT not in {x.what for _, x in sent(sheet).clashes}


def test_a_question_that_changed_comes_back_to_him(sheet):
    sent(sheet)
    sheet.clock[0][10] = "2:55"
    s = sent(sheet)
    sheet.clock[0][10] = "2:50"
    s.replace(s.clashes)
    assert [(x.sheet, x.program) for _, x in s.changed] == [("GMZ Kill 2:50", "GMZ Kill 2:20")] and rows_of(sheet, 1)[0][2] == "2:50"


def test_the_question_mark_is_filled_and_never_erases(sheet):
    """A versão nova sabe a hora que era "?": entra sozinha. A que ele pôs no lugar do "?" fica, também com o "?" de novo."""
    unknown = tuple(m._replace(clock="?", link="") if m.kind in ("morreu", "plant") else m for m in timed(1))
    old = live(changes={1: {"moments": unknown, "bomb": ""}})
    sent(sheet, old)
    assert ("Kason", "Died", "?", "") in rows_of(sheet, 1) and {r[6] for r in sheet.clock[:5]} == {"?"}
    plant = next(r for r in sheet.clock if r[8] == "Plant")
    plant[10] = "0:44"
    s = sent(sheet, old)
    assert not s.clashes and s.maps[0].clock_changed == 0 and plant[10] == "0:44"
    filled(sheet, 1, Bomb=BOMB)
    s = sent(sheet, live(changes={1: {"moments": tuple(m for m in timed(1) if m.kind != "plant")}}))
    assert not s.clashes and s.maps[0].clock_new == 1 and {r[6] for r in sheet.clock[:5]} == {BOMB}
    assert rows_of(sheet, 1) == [("Atom", "Plant", "0:44", "") if r[1] == "Plant" else r for r in ROUND]
    assert next(r[12] for r in sheet.clock[:5] if r[8] == "Died") == link(1, slip=90)


def test_one_second_of_difference_is_the_same_time(sheet):
    sent(sheet)
    near = tuple(m._replace(clock={"2:20": "2:21", "plant +0:12": "plant +0:11"}.get(m.clock, m.clock)) for m in timed(1))
    far = tuple(m._replace(clock="2:22" if m.clock == "2:20" else m.clock) for m in timed(2))
    s = sent(sheet, live(changes={1: {"moments": near}, 2: {"moments": far}}))
    assert [(x.round, x.sheet, x.program) for _, x in s.clashes] == [(2, "GMZ Kill 2:20", "GMZ Kill 2:22")]
    assert rows_of(sheet, 1) == ROUND and not s.maps[0].clock_changed


def test_he_may_sort_the_tab_and_erase_rounds(sheet):
    s = sent(sheet)
    sheet.clock.sort(key=lambda r: (r[7], r[10], -r[3]))
    tab = [list(r) for r in sheet.clock]
    assert sent(sheet).clashes == [] and sheet.clock == tab
    # o round que ele apagou não volta neste envio; num envio novo, volta
    sheet.clock = [r for r in sheet.clock if r[3] != 5]
    s.retry()
    assert len(sheet.clock) == 55 and s.maps[0].clock_new == 60
    assert sent(sheet).maps[0].clock_new == 5 and len(sheet.clock) == 60


def test_a_line_written_in_another_way_is_left_alone(sheet):
    sent(sheet)
    for change in ({8: "TK"}, {10: "uns 2 min"}, {10: "2:20", 11: "0:12"}, {3: "5b"}):
        row = next(r for r in sheet.clock if r[3] == 5)
        was = list(row)
        for col, value in change.items():
            row[col] = value
        s = sent(sheet)
        assert not s.clashes and s.maps[0].clock_new == (3 in change) and len(sheet.clock) == 60 + (3 in change)
        # (com o número do round estragado, não se sabe de que round ela é: a que falta entra)
        assert s.maps[0].clock_notes == ([] if 3 in change else [
            f"horários das kills: o round 5 tem na aba uma linha escrita de outro jeito (a {sheet.clock.index(row) + 2}): não mexi"])
        row[:] = was


def test_the_team_he_corrected_later_is_a_question_and_not_new_lines(sheet):
    sent(sheet)
    for n in range(12):
        sheet.put(14 + n, "Team Name", "Outro Time")
    s = sent(sheet, live(team="OUTRO TIME"))
    assert len(sheet.clock) == 60 and len(s.clashes) == 12 and not s.maps[0].clock_new
    assert (s.clashes[0][1].sheet, s.clashes[0][1].program) == ("Team Five Fears", "Team Outro Time")
    s.replace(s.clashes)
    assert {r[1] for r in sheet.clock} == {"Outro Time"} and len(sheet.clock) == 60 and not s.clashes


# ------------------------------------------------------------------ o mesmo mapa duas vezes, dois vídeos

def twice():
    """O mesmo time e mapa duas vezes no dia, no mesmo vídeo: o 2º jogo começa 4000 s depois."""
    first = live()
    late = tuple(replace(r, result="L" if r.result == "W" else "W", url=link(r.round, slip=4000),
                         moments=tuple(m._replace(link=link(r.round, slip=4000 + i)) for i, m in enumerate(r.moments)))
                 for r in first.rounds)
    return first, replace(first, rounds=late)


def test_the_same_map_twice_in_a_day():
    script = FakeScript(shopify())
    s = sent(script, *(replace(m, opponent="SHOPIFY") for m in twice()))
    s.confirm(s.waiting)                                       # (o 2º pergunta: o vídeo tem mais de um Border)
    assert len(script.clock) == 120 and [r[5] for r in script.clock if r[3] == 1] == ["W"] * 5 + ["L"] * 5
    for _ in range(2):
        s = sent(script, *(replace(m, opponent="SHOPIFY") for m in twice()))
        assert len(script.clock) == 120 and not s.clashes and not s.maps[0].clock_new and not s.maps[1].clock_new
        script.clock.sort(key=lambda r: (r[7], r[3]))
    # sem o link, não dá para saber de qual das duas é a linha
    for row in script.clock:
        row[12] = "" if row[3] == 4 else row[12]
    script.clock = [r for r in script.clock if r[3] != 4 or r[7] != "GMZ"]
    s = sent(script, *(replace(m, opponent="SHOPIFY") for m in twice()))
    assert not s.clashes and all("não sei de qual das duas partidas" in m.clock_notes[0] for m in s.maps)


@pytest.mark.parametrize("where", [0, 1])
def test_a_block_written_twice_does_not_repeat_the_lines(where):
    """(0.17.67) O bloco da partida está duas vezes na "Dados das Taticas": cada envio punha as linhas dela outra vez."""
    blocks = [shopify(), half_done()]
    script = FakeScript(*blocks)
    sent(script)
    assert len(script.clock) == 60
    block = [list(r) for r in script.rows[12:24]]               # (o bloco do Border, linhas 14 a 25)
    for i, row in enumerate(block):
        if where:
            script.rows[24 + i:24 + i] = [row]
        else:
            script.rows[i:i] = [row]
    before = [list(r) for r in script.clock]
    for _ in range(3):
        s = sent(script)
        assert not s.error and [r[:5] + r[7:] for r in script.clock] == [r[:5] + r[7:] for r in before]
    # e o round que falta na aba entra uma vez só
    script.clock = [r for r in script.clock if r[3] != 5]
    for _ in range(2):
        s = sent(script)
        assert len(script.clock) == 60 and len(rows_of(script, 5)) == 5


def test_two_videos_of_the_same_match_are_one_set_of_lines(sheet):
    """A grade e a tela única: uma linha por kill, e a hora que uma não leu vem da outra."""
    unknown = tuple(m._replace(clock="?", link="") if m.who == "Kason" else m for m in timed(1))
    grid = live(changes={1: {"moments": unknown}}, video="grade")
    solo = live(video="tela única", vod="lmnopqrstuv")
    s = sent(sheet, grid, solo)
    assert len(sheet.clock) == 60 and rows_of(sheet, 1) == ROUND and s.error == ""
    assert "lmnopqrstuv" in sheet.clock[2][12] and "abcdefghijk" in sheet.clock[0][12]
    # depois, só o outro vídeo: os links dele não são uma diferença
    s = sent(sheet, solo)
    assert [x for _, x in s.clashes if x.what == C.WHAT] == [] and len(sheet.clock) == 60


# ------------------------------------------------------------------ o que dá errado não atrapalha o resto

def test_the_old_script_only_leaves_the_times_out():
    script = FakeScript(shopify(), half_done(), versao=2)
    s = sent(script)
    assert s.error == "" and s.filled and s.notices == [UPDATE_CLOCK] and script.log == ["ler", "gravar"] and not s.clock_left
    s = sent(script, live(picks={"Atom": "mir"}))              # os personagens também não foram: um aviso só
    assert (s.no_picks, s.no_clock, s.notices) == (UPDATE_PICKS, UPDATE_CLOCK, [UPDATE_PICKS_AND_CLOCK])


@pytest.mark.parametrize("refusal, left", [
    ({"erro": "cabecalho", "mensagem": "a aba tem outros títulos"}, True), ({"erro": "aba", "mensagem": "a aba não é essa"}, True),
    ({"erro": "interno", "mensagem": "este script é de uma versão antiga e não conhece o pedido do programa"}, False)])
def test_a_tab_that_can_not_be_read_only_leaves_the_times_out(sheet, monkeypatch, refusal, left):
    real = sheet._relogio
    monkeypatch.setattr(sheet, "_relogio", lambda ask: {"ok": False, **refusal})
    s = sent(sheet)
    assert (s.error, s.warnings, s.clock_left) == ("", [], left) and s.filled and s.left == 0 and sheet.clock is None
    assert s.notices == [UPDATE_CLOCK if not left else f"os horários das kills não foram: {refusal['mensagem']}"]
    monkeypatch.setattr(sheet, "_relogio", real)
    s.retry()                                                  # o "Tentar de novo" da janela
    assert not s.notices and len(sheet.clock) == 60


def test_a_mistake_of_the_program_only_leaves_the_times_out(sheet, monkeypatch):
    monkeypatch.setattr(C, "plan", lambda *a: 1 / 0)
    s = sent(sheet)
    assert s.error == "" and s.filled and s.notices == ["os horários das kills não foram: erro do programa (ZeroDivisionError)"]
    assert "oficial_envio.py" in s.trace


def test_no_times_when_the_sending_stops(sheet):
    sheet.lost = ["caiu"]
    s = sent(sheet)
    assert s.error and not s.notices and sheet.clock is None


@pytest.mark.parametrize("play", ["gravou", "nada"])
def test_a_lost_reply_never_repeats_lines(sheet, tmp_path, play):
    sheet.clock_plays = [play]
    s = sent(sheet, folder=tmp_path)
    assert len(sheet.clock) == 60 and s.maps[0].clock_new == 60 and not s.notices
    assert sheet.log[2:] == ["ler_relogio", "gravar_relogio", "ler_relogio"] + ["gravar_relogio", "ler_relogio"] * (play == "nada")
    # a internet caiu junto: fica dito, e o envio seguinte confere
    script = FakeScript(shopify(), half_done())
    script.clock_plays = [lambda: setattr(script, "offline", True), ""]
    real = script._relogio

    def cut(ask):
        answer = real(ask)
        if ask["acao"] == "gravar_relogio":
            script.offline = True
            raise TimeoutError("demorou")
        return answer

    script._relogio = cut
    s = sending(script, live(), folder=tmp_path)
    s.send()
    assert s.error == "" and s.clock_left and s.notices[0].startswith("não sei se os horários de 12 round(s) foram gravados")
    script.offline, script._relogio = False, real
    s.retry()
    assert len(script.clock) == 60 and s.maps[0].clock_new == 60 and not s.notices
    last = (tmp_path / "live" / E.CLOCK_FILE).read_text(encoding="utf-8-sig").splitlines()[-120:]
    assert [line.split(";")[-1] for line in last] == [E.NO_REPLY] * 60 + ["gravado"] * 60


def test_the_blank_rows_a_dead_write_left_are_said(sheet):
    """O Google parou no meio de uma gravação, com as linhas já abertas: os horários vão de novo, e ele fica sabendo delas."""
    sent(sheet, live("Kafe", team="SHOPIFY", video="outra"))
    real, blank = sheet._relogio, []

    def reply(ask):
        if ask["acao"] == "ler_relogio" and blank:             # (três linhas em branco depois da 10)
            answer = real(ask)
            moved = [[line[0] + 3 * (line[0] > 10), *line[1:]] for line in answer["linhas"]]
            return dict(answer, linhas=moved, livre=answer["livre"] + 3)
        if ask["acao"] == "gravar_relogio":
            if not blank:
                blank.append(1)
                raise TimeoutError("demorou")
            ask["livre"] -= 3
            for group in ask["novas"]:
                group["depois_de"] -= 3 * (group["depois_de"] > 10)
        return real(ask)

    sheet._relogio = reply
    s = sent(sheet)
    assert s.maps[0].clock_new == 60 and not s.notices
    assert s.warnings == ['o Google parou no meio de uma gravação e deixou 3 linhas em branco na aba "Kill Timings" '
                          "(linhas 11 a 13): pode apagar"]
    assert sent(sheet).warnings == []                          # (as que já estavam lá podem ser dele)


def test_the_tab_that_changes_is_read_again(sheet):
    sent(sheet, live("Kafe", team="SHOPIFY", video="outra"))
    sheet.clock_plays = [lambda: sheet.clock.insert(0, sheet.clock.pop())] + [lambda: sheet.clock.pop(0)]
    s = sent(sheet)
    assert s.notices == [] and rows_of(sheet, 1) == ROUND and s.maps[0].clock_new == 60


def test_a_video_the_tab_refuses_does_not_hold_the_others(sheet, tmp_path):
    no = {"erro": "valor", "mensagem": "a linha do round 3 não serve"}
    sheet.clock_plays = [no, no]
    s = sent(sheet, live(video="a"), live("Kafe", team="SHOPIFY", video="b"), folder=tmp_path)
    assert {r[2] for r in sheet.clock} == {"Kafe"} and s.clock_left and s.error == ""
    assert s.notices == ["1 vídeo ficou sem os horários das kills, porque a planilha não os aceitou: o motivo está embaixo dele"]
    assert [m.clock_problem for m in s.maps] == ["os horários das kills não foram: a linha do round 3 não serve", ""]
    s.retry()
    assert len(sheet.clock) == 120 and not s.clock_left and not s.maps[0].clock_problem and not s.notices


def test_someone_who_moved_the_rows_during_the_write_is_told_at_once(sheet):
    """Outra gravação por cima só atrapalharia: ele tem que voltar a aba para como estava antes."""
    sheet.clock_plays = [{"erro": "mexeram", "mensagem": "alguém ordenou a aba", "desfeito": False}]
    s = sent(sheet)
    assert s.notices == ["os horários das kills não foram: alguém ordenou a aba"] and s.clock_left and s.error == ""
    assert sheet.log.count("gravar_relogio") == 1 and sheet.clock is None


def test_a_tab_that_refuses_everything_is_not_tried_video_by_video():
    """São uns segundos por vídeo: a mesma recusa três vezes seguidas é da aba. "Tentar de novo" começa pelos que não foram
    tentados: um vídeo que ela não aceita não pode segurar os outros."""
    no = {"erro": "valor", "mensagem": "a aba está protegida"}
    names = ("Kafe", "Labs", "Lair", "Villa", "Chalet", "Fortress")
    script = FakeScript(shopify(), spare=80)
    script.clock_plays = [no] * 50
    s = sent(script, *(live(name, team="SHOPIFY", video=name) for name in names))
    assert s.error == "" and s.clock_left and s.notices == ["os horários das kills não foram: a aba está protegida"]
    assert script.log.count("gravar_relogio") == 4 and not any(m.clock_problem for m in s.maps)
    script.log.clear()
    script.clock_plays = [no, "", "", "", no, no, no]           # (os três primeiros é que não servem)
    s.retry()
    assert {r[2] for r in script.clock} == {"Villa", "Chalet", "Fortress"} and script.log.count("gravar_relogio") == 7
    assert s.notices == ["nem todos os horários das kills foram: a aba está protegida"]
    s.retry()
    assert len(script.clock) == 360 and not s.notices


def test_big_folders_go_in_parts(monkeypatch):
    sheet = FakeScript(shopify(), spare=6)
    monkeypatch.setattr(E, "CLOCK_LINES", 130)
    maps = [live(name, team="SHOPIFY", video=name) for name in ("Kafe", "Labs", "Lair", "Villa", "Chalet")]
    s = sent(sheet, *maps)
    assert sheet.log.count("gravar_relogio") == 3 and len(sheet.clock) == 300 and not s.notices
    assert list(dict.fromkeys(r[2] for r in sheet.clock)) == ["Kafe", "Labs", "Lair", "Villa", "Chalet"]


# ------------------------------------------------------------------ as lives sem a hora

def test_a_live_without_the_clock_is_said_and_does_not_fill_the_tab_with_doubts(sheet):
    """Uma pasta com lives de versões diferentes: vai a que tem a hora, e as outras dizem o que fazer."""
    old = [replace(map_out(name, team="SHOPIFY", video=video), no_clock=why) for name, video, why in (
        ("Kafe", "velha", CLOCK_NOT_YET), ("Labs", "velha", CLOCK_NOT_YET), ("Lair", "sem caixa", CLOCK_NEVER))]
    s = sent(sheet, live(), *old)
    assert {r[2] for r in sheet.clock} == {"Border"} and s.notices == []
    assert [len(m.clock_notes) for m in s.maps] == [0, 1, 0, 1]            # (um aviso por vídeo)
    assert '"Relógio das kills"' in s.maps[1].clock_notes[0] and "caixa-preta" in s.maps[3].clock_notes[0]
    script = FakeScript(shopify())
    s = sent(script, *old)
    assert script.log == ["ler", "gravar", "gravar"] and script.clock is None and len(s.maps[0].clock_notes) == 1


def test_the_sheet_is_the_one_of_after_the_sending():
    """As linhas saem da "Dados das Taticas" como ela ficou, também no mapa que acabou de entrar."""
    script = FakeScript(shopify())
    s = sent(script, live("Kafe", team="SHOPIFY", results=WLS[:7]))
    assert s.maps[0].kind == "novo" and {(r[1], r[2], r[4], r[5]) for r in script.clock} == {
        ("Shopify", "Kafe", "Ataque", "W"), ("Shopify", "Kafe", "Ataque", "L"), ("Shopify", "Kafe", "Defesa", "W")}
    assert Sheet.from_reply(reply(block())).filled_rounds == 0


# ------------------------------------------------------------------ com o código do Google de verdade (no node)

def in_google(script, *, clock=True, notes=None):
    """A planilha do ``FakeScript`` na de mentira do ``oficial_falso.js``, com a aba como o Google a guarda."""
    from test_oficial_relogio_script import clock_tab

    data = {"nome": script.data["aba"], "linhas": [list(script.data["cabecalho"]), *(list(r) for r in script.rows)]}
    tabs = clock_tab(script.clock, notes=notes)["abas"][-1:] if clock else []
    return Google({"fuso": "America/Sao_Paulo", "abas": [{"nome": "Outra", "linhas": [["x"]]}, data, *tabs]})


@needs_node
def test_with_the_real_script_the_tab_is_born_once(sheet):
    """A mesma pasta duas vezes: a primeira cria a aba, igual à que o script de mentira faz; a segunda não grava nada."""
    from test_oficial_relogio_script import written

    google = in_google(sheet, clock=False)
    s = sent(google, live(), live("Kafe", team="SHOPIFY", video="b"))
    assert (s.error, s.notices, s.no_clock) == ("", [], "") and [m.clock_new for m in s.maps] == [60, 60]
    sent(sheet, live(), live("Kafe", team="SHOPIFY", video="b"))
    assert written(google) == sheet.clock and len(sheet.clock) == 120
    before = google.sheet
    s = sent(google, live(), live("Kafe", team="SHOPIFY", video="b"))
    assert google.sheet == before and [m.clock_new for m in s.maps] == [0, 0] and not s.clashes


@needs_node
def test_with_the_real_script_and_the_names_in_english(ready):
    """A aba "Round Data", com Player, Objective e Attack: o mapa novo vai inteiro, a correção que ele marca também, e as horas
    ficam com o Side dela. Com o código de antes, que não conhece os títulos, nada é gravado e a janela diz o que fazer."""
    from test_oficial_rede import script_before_the_picks
    from test_oficial_relogio_script import written

    filled(ready, 2, Nome="Kason", Side="Attack")
    names = translated(ready.data)["cabecalho"]
    ready.data = dict(ready.data, cabecalho=names)
    new = live("Lair", team="SHOPIFY", video="c", date="2027-03-03", changes={2: {"obj": who("GMZ")}})
    old = in_google(ready)
    old.code = script_before_the_picks(old.code)
    s = sent(old, live(), new)
    assert s.error == UPDATE_TITLES and not s.filled and s.maps[1].clock_new == 0 and not old.touched
    ready.data["aba"] = "Round Data"
    google = in_google(ready)
    s = sent(google, live(), new)
    assert (s.error, s.notices, s.warnings, s.tab_name) == ("", [], [], "Round Data")
    assert [c.what for _, c in s.clashes] == ["Primeiro duelo"] and [m.clock_new for m in s.maps] == [60, 60]
    s.replace(s.clashes)
    assert not s.clashes and s.replaced == 1 and not s.error
    sent(ready, live(), new)
    lines = written(google)
    assert lines == ready.clock and {r[4] for r in lines} == {"Attack", "Defense"}
    s = sent(google, live(), new)
    assert not s.clashes and not s.filled and [m.clock_new for m in s.maps] == [0, 0]


@needs_node
def test_with_the_real_script_the_reserved_lines_are_filled_in_place(ready):
    """A aba já criada: os horários entram nas linhas de cada round, na ordem do relógio, e o mapa novo entra no lugar da data
    dele. O round em que ele escreveu ao lado de uma kill fica na ordem em que estava, com a anotação na mesma kill, e é dito."""
    from test_oficial_relogio_script import tab, v, written

    before = [list(r) for r in ready.clock]
    at = next(i for i, r in enumerate(before) if r[2] == "Border" and r[7] == "GMZ") + 2
    google = in_google(ready, notes={at: "clutch"})
    new = live("Lair", team="SHOPIFY", video="c", date="2027-03-03")
    s = sent(google, live(), new)
    assert (s.error, s.clashes) == ("", []) and [m.clock_new for m in s.maps] == [60, 60]
    assert not s.notices and len(s.warnings) == 1 and "não ficou na ordem do relógio" in s.warnings[0]
    sent(ready, live(), new)
    lines, same = written(google), ready.clock
    first = [i for i, r in enumerate(same) if (r[2], r[3]) == ("Border", 1)]
    assert sorted(lines[i] for i in first) == sorted(same[i] for i in first) and first == [*range(first[0], first[0] + 5)]
    assert lines[:first[0]] == same[:first[0]] and lines[first[-1] + 1:] == same[first[-1] + 1:]
    assert list(dict.fromkeys(r[2] for r in lines)) == ["Bank", "Lair", "Border"]
    assert [r for r in lines if r[2] == "Bank"] == [r for r in before if r[2] == "Bank"]
    noted = [r for r in tab(google)["linhas"][1:] if v(r[13]) == "clutch"]
    assert [[v(r[3]), *map(v, r[7:9])] for r in noted] == [[1, "GMZ", "Kill"]]
    book = google.sheet
    s = sent(google, live(), new)
    assert google.sheet == book and not s.clashes and [m.clock_new for m in s.maps] == [0, 0]


@needs_node
def test_with_the_real_script_the_questions_and_the_lost_reply(ready):
    """Ele trocou uma kill de jogador e digitou uma hora diferente: uma pergunta para cada round; a que ele marca vai, a que não
    marca fica. E a resposta que se perde no meio não repete nem perde linha."""
    from test_oficial_relogio_script import written

    sent(ready, live())
    row = next(r for r in ready.clock if r[2] == "Border" and r[3] == 2 and r[7:9] == ["GMZ", "Kill"])
    row[10] = "1:58"
    filled(ready, 3, GMZ_Kills=0, Spiritz_Kills=1)
    google = in_google(ready)
    s = sent(google, live())
    mine = {c.round: (m, c) for m, c in s.clashes if c.what == C.WHAT}
    assert sorted(mine) == [2, 3] and s.maps[0].clock_new == 0
    lost = []

    def post(url, body, timeout):
        answer = google(url, body, timeout)
        if b'"gravar_relogio"' in body and not lost:
            lost.append(1)
            raise TimeoutError
        return answer

    s.client._post = post
    s.replace([mine[3]])
    lines = [r for r in written(google) if r[2] == "Border"]
    assert [(r[7], r[8], r[10], r[11]) for r in lines if r[3] == 3] == [("Atom", "Kill", "2:00", ""), ("Kason", "Died", "1:30", ""),
                                                           ("Atom", "Plant", "0:41", ""), ("Atom", "Kill", "", "0:12"),
                                                           ("Spiritz", "Kill", "?", "")]
    assert [r[10] for r in lines if r[3] == 2 and r[7:9] == ["GMZ", "Kill"]] == ["1:58"] and len(lines) == 60
    assert lost and s.error == "" and [c.round for _, c in s.clashes if c.what == C.WHAT] == [2]


# ------------------------------------------------------------------ o nick do adversário

def _kill_row(clock, opponent):
    return C.Row("2027-03-05", "Five Fears", "Border", 1, "Ataque", "W", BOMB, "Kason", "Kill", opponent, clock, "", link(1))


@pytest.mark.parametrize("there, now, expected", [
    # as horas da aba são as do programa: cada nome na sua linha
    (("1:21", "1:20"), (("1:21", "Ashn"), ("1:20", "Kyno")), ["Ashn", "Kyno"]),
    (("1:40", "1:20"), (("1:41", "Ashn"), ("1:20", "Kyno")), ["Ashn", "Kyno"]),
    # duas do mesmo jogador quase na mesma hora, e a aba (de outro vídeo, ou dele) 1 s diferente: não se sabe qual é qual
    (("1:22", "1:21"), (("1:21", "Ashn"), ("1:21", "Kyno")), ["?", "?"]),
    (("1:21", "1:21"), (("1:22", "Ashn"), ("1:21", "Kyno")), ["?", "?"]),
])
def test_two_kills_close_together_never_swap_their_opponents(there, now, expected):
    level, rows, theirs, _ = C.compare([_kill_row(clock, "?") for clock in there], [_kill_row(*x) for x in now])
    assert level != C.ASK and not theirs and [r.opponent for r in rows] == expected


@pytest.mark.parametrize("there, now, stays, writes", [
    ("Kyno", "Kyno.DZ", "Kyno.DZ", True),                # (a 0.17.55 escrevia sem a sigla: é o mesmo jogador, e sai completo)
    ("", "Kyno.DZ", "Kyno.DZ", True),
    ("?", "Shaliko.G2", "Shaliko.G2", True),
    ("Kyno.DZ", "Kyno", "Kyno.DZ", False),
    ("Kyno.DZ", "?", "Kyno.DZ", False),
])
def test_the_same_player_written_in_full_is_no_question(there, now, stays, writes):
    level, rows, theirs, _ = C.compare([_kill_row("1:20", there)], [_kill_row("1:20", now)])
    assert level != C.ASK and not theirs and [r.opponent for r in rows] == [stays] and (level != C.SAME) == writes


def test_another_player_is_always_a_question():
    level, *_ = C.compare([_kill_row("1:20", "Kyno.DZ")], [_kill_row("1:20", "Nuers.DZ")])
    assert level == C.ASK


FIVE = ("Kyno.DZ", "Nuers.DZ", "njr.DZ", "J90.DZ", "?", "Fultz.DZ")


def with_opponents(name, changes=None):
    """Os momentos do ``timed`` com o adversário de cada kill e de cada morte (``name``: o jogador inteiro -> como sai)."""
    def of(n):
        return tuple(m if m.kind == "plant" else m._replace(opponent=(changes or {}).get((n, i), name(FIVE[(n + i) % len(FIVE)])))
                     for i, m in enumerate(timed(n)))
    return live(changes={n: {"moments": of(n)} for n in range(1, 13)})


def test_the_tab_of_the_last_version_gets_the_tag_without_asking(sheet):
    """A aba que a 0.17.55 encheu ("Kyno", sem a sigla): o envio de agora completa todos sem perguntar e não apaga nenhum; o round
    em que ele escreveu outro nome é uma pergunta, e fica como está até ele responder. O envio seguinte não grava nada."""
    def column():
        return [r[9] for r in sheet.clock]

    sent(sheet, with_opponents(lambda n: n.partition(".")[0]))
    old = column()
    assert set(old) == {"Kyno", "Nuers", "njr", "J90", "Fultz", "?", ""}
    mine = next(i for i, x in enumerate(old) if x == "Kyno")
    sheet.clock[mine][9] = "Canadian.SR"
    s = sent(sheet, with_opponents(str))
    full = {n.partition(".")[0]: n for n in FIVE} | {"": ""}
    his = sheet.clock[mine][3]
    assert not s.error and [c.round for _, c in s.clashes] == [his]
    assert [x for r, x in zip(sheet.clock, column()) if r[3] != his] == [full[x] for r, x in zip(sheet.clock, old) if r[3] != his]
    assert column()[mine] == "Canadian.SR" and full["Kyno"] not in [r[9] for r in sheet.clock if r[3] == his]
    s.replace(s.clashes)
    assert column() == [full[x] for x in old] and not s.clashes
    tab, log = [list(r) for r in sheet.clock], len(sheet.log)
    s = sent(sheet, with_opponents(str))
    assert (sheet.clock, s.clashes, sheet.log[log:]) == (tab, [], ["ler", "ler_relogio"])


def respelled(name):
    """O programa de outra versão (ou a grade, no lugar da tela única) lê uma letra trocada em dois dos nomes."""
    return {"Kyno.DZ": "Kymo.DZ", "Fultz.DZ": "Futlz.DZ"}.get(name, name)


def names_in(script, name="Border"):
    return {r[9] for r in script.clock if r[2] == name} - {"", "?"}


def test_one_player_has_one_name_in_the_match(sheet):
    """"Não quero que tenha DOMan e DDMan na mesma partida" (24/12): os rounds que entram depois usam o nome que a aba já tem, e
    nada disso é pergunta."""
    first = with_opponents(str)
    half = replace(first, rounds=tuple(replace(r, moments=()) if r.round > 5 else r for r in first.rounds))
    filled(sheet, 6, Atom_Kills="?")                           # (os rounds de 6 em diante esperam)
    sent(sheet, half)
    before = [list(r) for r in sheet.clock if r[9] not in ("", "?")]
    assert {r[3] for r in before} >= {1, 2, 3, 4, 5}
    s = sent(sheet, with_opponents(respelled))
    assert not s.error and not [x for _, x in s.clashes if x.what == C.WHAT]
    assert names_in(sheet) == set(FIVE) - {"?"} and all(r in sheet.clock for r in before)
    tab = [list(r) for r in sheet.clock]
    assert not [x for _, x in sent(sheet, with_opponents(respelled)).clashes if x.what == C.WHAT] and sheet.clock == tab


def test_the_rounds_out_of_this_send_follow_the_name(sheet):
    """A 0.17.55 encheu os rounds 1 a 6 ("Kyno"); depois vai só a parte 2 da live, com os outros, e outra grafia."""
    def part(name, rounds):
        out = with_opponents(name)
        return replace(out, rounds=tuple(replace(r, moments=r.moments if r.round in rounds else (), in_video=r.round in rounds)
                                         for r in out.rounds))

    sent(sheet, part(lambda n: n.partition(".")[0], range(1, 7)))
    old = [list(r) for r in sheet.clock]
    s = sent(sheet, part(respelled, range(7, 13)))
    assert not s.error and not s.clashes and names_in(sheet) == set(FIVE) - {"?"}
    now = [r for r in sheet.clock if r[3] < 7]
    assert [r[:9] + r[10:] for r in now] == [r[:9] + r[10:] for r in old]              # (neles, só o nome)
    log = len(sheet.log)
    assert not sent(sheet, part(respelled, range(7, 13))).clashes and sheet.log[log:] == ["ler", "ler_relogio"]


def test_his_correction_in_one_line_goes_to_the_whole_match(sheet):
    sent(sheet, with_opponents(respelled))
    lines = [r for r in sheet.clock if r[9] == "Kymo.DZ"]
    lines[2][9] = "Kyno"
    s = sent(sheet, with_opponents(respelled))
    assert not s.error and not s.clashes and {"Kyno.DZ"} == names_in(sheet) & {"Kyno.DZ", "Kymo.DZ", "Kyno"}
    assert s.maps[0].clock_changed == len({r[3] for r in lines}) and not s.maps[0].clock_unknown


def test_a_question_keeps_the_reserved_lines_and_the_clip(sheet):
    """O round com uma pergunta ganha os nomes mesmo com uma linha só reservada, ou com um link que o script não aceita."""
    sent(sheet, with_opponents(lambda n: n.partition(".")[0]))
    rounds = [r[3] for r in sheet.clock if r[9] == "Kyno"]
    first, second = ([r for r in sheet.clock if r[3] == no] for no in (rounds[0], rounds[1]))
    for lines in (first, second):
        next(r for r in lines if r[9] == "Kyno")[10:12] = ["2:59", ""]
    empty = next(r for r in first if r[9] not in ("Kyno", ""))
    empty[9:12] = ["", "", ""]
    second[0][12] = "https://exemplo.com/clipe"
    s = sent(sheet, with_opponents(respelled))
    assert not s.error and not s.maps[0].clock_problem and {x.round for _, x in s.clashes} == set(rounds[:2])
    assert {"Kyno.DZ"} == names_in(sheet) & {"Kyno.DZ", "Kymo.DZ", "Kyno"} and not s.maps[0].clock_unknown
    changed = s.maps[0].clock_changed
    s.replace(s.clashes)
    assert not s.clashes and s.maps[0].clock_changed + s.maps[0].clock_new >= changed and s.maps[0].clock_changed <= 12


def test_a_missing_time_does_not_take_the_one_of_another_opponent(sheet):
    """Ele acertou a hora da kill do njr; a do Fultz, que o programa não sabe, não recebe a hora antiga dela."""
    def unknown(m):
        first = [r for r in m.rounds if r.round == 1][0]
        kills = [x for x in first.moments if (x.who, x.kind) == ("Atom", "kill")]
        gone = tuple(x._replace(clock="?", link="") if x is kills[-1] else x for x in first.moments)
        return replace(m, rounds=tuple(replace(r, moments=gone) if r is first else r for r in m.rounds))

    sent(sheet, unknown(with_opponents(str)))
    lines = [r for r in sheet.clock if r[3] == 1 and r[7:9] == ["Atom", "Kill"]]
    one, other = next(r for r in lines if r[10] != "?"), next(r for r in lines if r[10] == "?")
    was, one[10] = one[10], "1:10"
    s = sent(sheet, unknown(with_opponents(str)))
    now = {r[9]: r[10] for r in sheet.clock if r[3] == 1 and r[7:9] == ["Atom", "Kill"]}
    assert now == {one[9]: "1:10", other[9]: "?"} and [x.round for _, x in s.clashes] == [1] and was in s.clashes[0][1].program


def test_two_names_already_in_the_tab_become_one(sheet):
    sent(sheet, with_opponents(str))
    kyno = [r for r in sheet.clock if r[9] == "Kyno.DZ"]
    for r in kyno[:2]:
        r[9] = "Kymo"
    s = sent(sheet, with_opponents(respelled))
    assert not s.clashes and names_in(sheet) == set(FIVE) - {"?"} and len(kyno) > 4


def test_the_names_do_not_wait_for_another_question(sheet):
    """A hora que ele mudou é uma pergunta; os nomes daquele round entram já, e o que é dele fica como está até ele responder."""
    sent(sheet, with_opponents(lambda n: n.partition(".")[0]))
    row = next(r for r in sheet.clock if r[9] == "Kyno")
    row[10], row[11] = "2:59", ""
    other = next(r for r in sheet.clock if r[3] == row[3] and r[9] not in ("Kyno", "", "?"))
    other[9] = "?"
    s = sent(sheet, with_opponents(respelled))
    assert [(x.what, x.round) for _, x in s.clashes] == [(C.WHAT, row[3])] and "2:59" in s.clashes[0][1].sheet
    assert "2:59" in [r[10] for r in sheet.clock]
    assert all("." in n for n in names_in(sheet)) and len(names_in(sheet)) == 5
    tab = [list(r) for r in sheet.clock]
    # ele troca as kills de outro round, e o que ele escreveu neste não vai atrás; a resposta dele vale na mesma pergunta
    s.replace(s.clashes)
    assert not s.clashes and not s.changed and "2:59" not in [r[10] for r in sheet.clock] and len(sheet.clock) == len(tab)
    assert len(names_in(sheet)) == 5


def test_a_name_that_is_not_like_any_other_is_still_a_question(sheet):
    sent(sheet, with_opponents(str))
    row = next(r for r in sheet.clock if r[9] == "Kyno.DZ")
    row[9] = "Canadian.SR"
    s = sent(sheet, with_opponents(respelled))
    assert [x.round for _, x in s.clashes] == [row[3]] and "Canadian.SR" in names_in(sheet)


def test_two_dead_in_the_same_round_are_two_players(sheet):
    """Ele tem na aba "Edzy" (o "Eddy" com uma letra errada) e "Ewzy"; a leitura nova não sabe quem é o primeiro."""
    def other(first):
        return lambda n: {"Kyno.DZ": first, "Nuers.DZ": "Ewzy.C9"}.get(n, n)

    sent(sheet, with_opponents(other("Edzy.C9")))
    before = [(r[3], r[9]) for r in sheet.clock]
    s = sent(sheet, with_opponents(other("?")))
    assert not s.clashes and [(r[3], r[9]) for r in sheet.clock] == before and {"Edzy.C9", "Ewzy.C9"} <= names_in(sheet)


def test_two_videos_of_the_match_give_one_name(sheet):
    """A grade e a tela única da mesma partida, cada uma com metade dos rounds e a sua grafia."""
    def part(name, rounds, vod):
        out = with_opponents(name)
        return replace(out, video=vod, rounds=tuple(replace(r, moments=r.moments if r.round in rounds else (), in_video=r.round in rounds)
                                                    for r in out.rounds))

    s = sent(sheet, part(str, range(1, 8), "grade"), part(respelled, range(5, 13), "tela única"))
    assert not s.error and names_in(sheet) == set(FIVE) - {"?"} and {r[3] for r in sheet.clock} == set(range(1, 13))


@needs_node
def test_with_the_real_script_one_name_and_the_question_stays(ready):
    from test_oficial_relogio_script import written

    sent(ready, with_opponents(lambda n: n.partition(".")[0]))
    row = next(r for r in ready.clock if r[2] == "Border" and r[9] == "Kyno")
    row[10], row[11] = "2:59", ""
    google = in_google(ready)
    s = sent(google, with_opponents(respelled))
    lines = [r for r in written(google) if r[2] == "Border"]
    assert s.error == "" and [x.round for _, x in s.clashes if x.what == C.WHAT] == [row[3]]
    assert "2:59" in [r[10] for r in lines] and len({r[9] for r in lines} - {"", "?"}) == 5
    book = google.sheet
    s = sent(google, with_opponents(respelled))
    assert google.sheet == book and not s.error


@needs_node
def test_with_the_real_script_the_tag_enters_without_asking(ready):
    from test_oficial_relogio_script import written

    sent(ready, with_opponents(lambda n: n.partition(".")[0]))
    old = [r[9] for r in ready.clock if r[2] == "Border"]
    google = in_google(ready)
    s = sent(google, with_opponents(str))
    full = {n.partition(".")[0]: n for n in FIVE} | {"": ""}
    assert (s.error, s.clashes) == ("", []) and [r[9] for r in written(google) if r[2] == "Border"] == [full[x] for x in old]
    book = google.sheet
    s = sent(google, with_opponents(str))
    assert google.sheet == book and not s.clashes and not s.error
