"""Kill lida numa tela só que vale pela mesma linha física do feed em outra tela (``_line_support``).

As notas são as das lives de treino: o JJ 12/11 Border round 4 (a kill do Atom lida com 0,752 e
folga 0,072 numa tela, e com 0,563 e folga 0,048 na outra, de outro perfil de moldes)."""

from __future__ import annotations

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

LOW = (0.30, False, 0.35, False)


def _obs(t, pos=0, kill=None, victim=None):
    """``kill``/``victim``: nome -> nota como quem matou / como vítima (palavra inteira)."""
    names = []
    for w in KF.NAMES:
        a = list(LOW)
        if victim and w in victim:
            a[0], a[1] = victim[w], True
        if kill and w in kill:
            a[2], a[3] = kill[w], True
        names.append(tuple(a))
    return KF.Obs(t, pos, names, (0.2, False, 0.2, False))


def _line(tile, t, n=6, pos=0, **kw):
    return KF.Line(tile, t, n, [_obs(t + 0.5 * i, pos, **kw) for i in range(min(n, KF.KEEP_OBS))])


# o JJ 12/11 Border round 4: a tela que leu (Atom na frente, o 2º nome 0,072 abaixo) e a que apoia
OWN = {"Atom": 0.752, "GMZ": 0.680}
SUPPORT = {"Atom": 0.563, "GMZ": 0.515}
PROFILES = {1: 0, 2: 1, 3: 2, 4: 3}


def _history(read_by_3: bool = False) -> list:
    """5 kills do Atom lidas nítidas nas telas 1 e 2; as telas 3 e 4 mostram a mesma linha sem ler
    (ou, com ``read_by_3``, a tela 3 lê todas): de quanto a tela 3 lê as kills do Atom (``_tile_recall``)."""
    out = []
    for i in range(5):
        t = 100.0 + 10 * i
        out += [_line(1, t, kill={"Atom": 0.9}), _line(2, t, kill={"Atom": 0.9}), _line(4, t)]
        out.append(_line(3, t, kill={"Atom": 0.9}) if read_by_3 else _line(3, t))
    return out


def _by_line(evs):
    return [(e.t, e.who, e.count) for e in evs if e.by_line]


def test_a_kill_read_on_one_tile_counts_with_the_same_line_on_a_tile_of_another_profile():
    lines = _history() + [_line(4, 200.0, kill=OWN, victim={"Atom": 0.58}), _line(3, 200.0, kill=SUPPORT)]
    evs = KF.events(lines, owners={}, grid=True, profiles=PROFILES)
    assert _by_line(evs) == [(200.0, "Atom", 1)]
    # sem os perfis da leitura (testes antigos, live de uma tela só), nada muda
    assert _by_line(KF.events(lines, owners={}, grid=True)) == [(200.0, "Atom", 1)]
    assert _by_line(KF.events(lines, owners={}, grid=False, profiles=PROFILES)) == []


def test_the_same_profile_on_both_tiles_is_one_vote():
    lines = _history() + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT)]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles={**PROFILES, 3: 3})) == []


def test_a_tile_that_reads_the_name_well_and_stays_silent_vetoes():
    lines = _history(read_by_3=True) + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT)]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_tiles_that_read_the_name_well_and_have_it_in_front_do_not_veto():
    """DZ 12/14 Chalet round 2 (grade): a 2ª kill do GMZ, lida só numa tela; nas duas telas que leem bem as
    kills do GMZ, ele estava na frente como quem matou, só abaixo do limiar (0,567 com folga 0,059; 0,469
    com folga 0,045). Elas viram o nome: não ficaram caladas."""
    lines = _history(read_by_3=True) + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT),
                                        _line(1, 200.0, kill={"Atom": 0.469, "GMZ": 0.424})]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == [(200.0, "Atom", 1)]


def test_a_tile_with_the_name_barely_in_front_still_vetoes():
    """JJ 12/9 Villa round 12: "Kason.100T -> Raid" renascida, lida Spiritz 0,697 com folga 0,011 sobre o
    Hotancold na tela que lê bem o Spiritz: sem a folga de um rótulo (KILLER_MARGIN), ela continua calada."""
    lines = _history(read_by_3=True) + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill={"Atom": 0.697, "GMZ": 0.686}),
                                        _line(1, 200.0, kill={"Atom": 0.469, "GMZ": 0.424})]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_a_tile_without_enough_readings_of_the_name_vetoes():
    lines = _history()[:12] + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT)]     # 3 kills
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_a_small_margin_or_a_name_of_ours_as_victim_does_not_count():
    for own in ({"Atom": 0.752, "GMZ": 0.715},                       # folga 0,037 (< LINE_OWN_MARGIN)
                ):
        lines = _history() + [_line(4, 200.0, kill=own), _line(3, 200.0, kill=SUPPORT)]
        assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []
    # "Dream.SSG -> Kason.100T" (SSG 6/16 pt 2 Lair round 10): Atom 0,684 como quem matou e um nick
    # nosso 0,662 como vítima: é a morte de um dos nossos
    lines = _history() + [_line(4, 200.0, kill={"Atom": 0.684, "GMZ": 0.61}, victim={"Kason": 0.662}),
                          _line(3, 200.0, kill=SUPPORT)]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_another_name_in_front_on_more_tiles_does_not_count():
    lines = _history() + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT),
                          _line(1, 200.0, kill={"Kason": 0.56, "GMZ": 0.50}),
                          _line(2, 200.0, kill={"Kason": 0.55, "GMZ": 0.50})]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_a_line_above_the_bottom_of_the_feed_does_not_count():
    lines = _history() + [_line(4, 200.0, pos=1, kill=OWN), _line(3, 200.0, pos=1, kill=SUPPORT)]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_a_game_message_found_on_another_tile_is_not_a_kill():
    """SSG 7/31 Labs round 11: "Atom.100T has found the bombs" achada como mensagem nas telas 7 a 10,
    e não na tela 6, onde saiu kill do Atom."""
    lines = _history() + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT)]
    message = _line(1, 200.0, kill={"Atom": 0.8})
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES, messages=[message])) == []
    later = _line(1, 203.0, kill={"Atom": 0.8})
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES, messages=[later])) == [(200.0, "Atom", 1)]


def _two_rounds() -> MatchMap:
    """Round 1 com as 5 kills de ``_history`` (banner em 145 s) e round 2 (banner em 400 s; as kills
    dele vêm depois dos ``QUIET_S`` do banner anterior)."""
    return MatchMap(1, [RoundEvent(t_start=145.0, t_end=148.0, round_no=1, result="W", how="", confidence=1.0),
                        RoundEvent(t_start=400.0, t_end=403.0, round_no=2, result="W", how="", confidence=1.0)],
                    name="Lair")


def test_the_kill_of_a_player_already_dead_in_the_round_does_not_count():
    """Packer 6/5 Labs round 6: "Atom.100T" lido GMZ numa tela, 20 s depois da morte do GMZ."""
    def run(dead: str | None):
        match = _two_rounds()
        lines = _history()
        if dead:
            lines += [_line(tile, 230.0, victim={dead: 0.92}) for tile in (1, 2, 3)]
        lines += [_line(4, 250.0, kill=OWN), _line(3, 250.0, kill=SUPPORT)]
        KF.decide([match], lines, profiles=PROFILES)
        assert match.rounds[0].kills.kills == {"Atom": 5}
        return match.rounds[1].kills

    rk = run(None)
    assert rk.kills == {"Atom": 1}
    rk = run("Atom")
    assert rk.kills == {} and "Atom" in rk.died
    rk = run("GMZ")
    assert rk.kills == {"Atom": 1}


def test_a_tile_that_only_flashed_the_line_does_not_veto():
    """JJ 12/11 Labs round 2: a tela 4, que lê todas as kills do Atom, mostrou a linha só em 2
    quadros (um relâmpago) e não leu; a linha lida foi vista 11 vezes. Sem tempo de ler, ela não veta.
    Com a linha lida também num relâmpago, ela veta."""
    flash = _line(2, 200.0, n=2)
    lines = _history() + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT), flash]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == [(200.0, "Atom", 1)]
    lines = _history() + [_line(4, 200.0, n=2, kill=OWN), _line(3, 200.0, kill=SUPPORT), flash]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []
    lines = _history() + [_line(4, 200.0, kill=OWN), _line(3, 200.0, kill=SUPPORT), _line(2, 200.0)]
    assert _by_line(KF.events(lines, owners={}, grid=True, profiles=PROFILES)) == []


def test_a_kill_counted_by_the_line_can_be_the_opening():
    """A kill que só valeu pela linha (lida numa tela só, com a mesma linha física noutra tela) é o primeiro duelo
    quando vem antes (desde a 0.17.44; até a 0.17.43 o primeiro duelo ficava o das outras linhas, como o relâmpago:
    nas lives conferidas, deixá-la entrar deu 2 rounds de treino certos a mais e nenhum pior)."""
    line_kill = KF.FeedEvent(200.0, "kill", "Atom", 1, 1, {4: (200.0, 0)}, by_line=True)
    death = KF.FeedEvent(210.0, "morte", "Kason", 1, 3, {1: (210.0, 0), 2: (210.0, 0), 3: (210.0, 0)})
    rk = KF.RoundKills(kills={"Atom": 1}, died={"Kason"}, events=[line_kill, death])
    assert rk.opening == ("Atom", "OPK")
    rk = KF.RoundKills(kills={"Atom": 1}, events=[line_kill])
    assert rk.opening == ("Atom", "OPK")
    plain = KF.FeedEvent(200.0, "kill", "Atom", 1, 2, {4: (200.0, 0), 3: (200.0, 0)})
    rk = KF.RoundKills(kills={"Atom": 1}, died={"Kason"}, events=[plain, death])
    assert rk.opening == ("Atom", "OPK")


def test_kills_by_the_line_that_would_pass_five_in_the_round_do_not_count():
    """Tryout 5/5 Labs round 3: a linha "Atom.100T -> LifEfac" renasceu 2,5 s depois numa tela e
    valeu pela linha, dando 6 kills do time no round; na dúvida, a kill pela linha não conta."""
    def run(others: int):
        match = _two_rounds()
        lines = _history()
        for i in range(others):
            lines += [_line(tile, 230.0 + 10 * i, kill={"Kason": 0.9}) for tile in (1, 2, 3)]
        lines += [_line(4, 225.0, kill=OWN), _line(3, 225.0, kill=SUPPORT)]
        KF.decide([match], lines, profiles=PROFILES)
        return match.rounds[1].kills

    rk = run(4)
    assert rk.kills == {"Kason": 4, "Atom": 1} and any(fe.by_line for fe in rk.events)
    rk = run(5)
    assert rk.kills == {"Kason": 5} and not any(fe.by_line for fe in rk.events)


def test_a_reborn_copy_of_a_counted_kill_does_not_count_by_the_line():
    """Junção da linha renascida (``_continues``) com a kill pela linha física: a kill do Atom em 200 s
    contada nas telas 4 e 1; a linha dela renasce na tela 4 meio segundo depois da última vez que foi
    vista (mesma fileira, as duas nunca vivas juntas, juntas na vida de uma linha), lida sem nota
    nítida, e a tela 3 (outro perfil) mostra a mesma linha física com o Atom na frente. A cópia não
    vale pela linha; a mesma linha numa tela que não tinha a kill anterior vale."""
    counted = [_line(4, 200.0, kill={"Atom": 0.9}), _line(1, 200.0, kill={"Atom": 0.9}), _line(3, 200.0)]
    copy = [_line(4, 203.0, kill=OWN), _line(3, 203.0, kill=SUPPORT)]
    evs = KF.events(_history() + counted + copy, owners={}, grid=True, profiles=PROFILES)
    assert _by_line(evs) == []
    assert [(e.t, e.who, e.count) for e in evs if e.kind == "kill" and e.t >= 200] == [(200.0, "Atom", 1)]
    # a kill anterior só na tela 1 (a tela 4 não tinha a linha): não é cópia, vale pela linha
    evs = KF.events(_history() + counted[1:] + copy, owners={}, grid=True, profiles=PROFILES)
    assert _by_line(evs) == [(203.0, "Atom", 1)]
    # (0.17.60) com ela lá, sem nome, e sumindo 5 s depois de entrar, é a mesma linha: o nome estava tampado (``_rest_of``)
    blank = [_line(4, 200.0)] + counted[1:]
    evs = KF.events(_history() + blank + copy, owners={}, grid=True, profiles=PROFILES)
    assert _by_line(evs) == []
