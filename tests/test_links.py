"""Links de vídeo: ler de planilhas e tirar os repetidos."""

import zipfile

import pytest

from r6rounds.links import read_links, remove_duplicates, video_key, youtube_id

ID = "CtfI9QzdeJs"


@pytest.mark.parametrize("link", [
    f"https://www.youtube.com/live/{ID}?si=W57Vss2lLmLeabJL&t=3064",
    f"https://www.youtube.com/live/{ID}?si=-O2qQEQHCJ8Gp2iN&t=6505",
    f"https://www.youtube.com/watch?v={ID}&t=46s",
    f"https://youtu.be/{ID}?t=12",
    f"https://m.youtube.com/watch?app=desktop&v={ID}",
    f"www.youtube.com/live/{ID}",
    f"youtube.com/shorts/{ID}",
    f"https://www.youtube.com/embed/{ID}",
])
def test_same_video_in_any_link_form(link):
    assert youtube_id(link) == ID


def test_duplicates_are_the_same_video_whatever_the_timing():
    links = [f"https://www.youtube.com/live/{ID}?si=W57Vss2lLmLeabJL&t=3064",
             "https://www.youtube.com/live/KB_LJlsK3YU?t=46s",
             f"https://www.youtube.com/live/{ID}?si=-O2qQEQHCJ8Gp2iN&t=6505",
             f"https://youtu.be/{ID}"]
    unique, repeated = remove_duplicates(links)
    assert unique == links[:2] and repeated == links[2:]
    # e contra o que já está na fila
    unique, repeated = remove_duplicates(["https://youtu.be/KB_LJlsK3YU"], existing=links[:1] + links[1:2])
    assert unique == [] and len(repeated) == 1


def test_other_links_and_files_compare_as_text():
    assert video_key("https://www.twitch.tv/videos/123") == video_key("HTTPS://www.twitch.tv/videos/123")
    assert video_key("https://www.twitch.tv/videos/123") != video_key("https://www.twitch.tv/videos/124")
    assert youtube_id("https://www.youtube.com/@canal") is None


def _xlsx(path, sheets):
    """Planilha .xlsx mínima, no formato do Excel. ``sheets`` = [(nome, [(ref, texto, tipo, link)])]."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' \
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    shared = []
    with zipfile.ZipFile(path, "w") as zf:
        wb_sheets, wb_rels = [], []
        for i, (name, cells) in enumerate(sheets, start=1):
            wb_sheets.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            wb_rels.append(f'<Relationship Id="rId{i}" Type="worksheet" Target="worksheets/sheet{i}.xml"/>')
            rows, links, rels = {}, [], []
            for ref, text, kind, link in cells:
                if kind == "s":
                    shared.append(text)
                    xml = f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>'
                elif kind == "f":
                    xml = f'<c r="{ref}" t="str"><f>{text}</f><v>link</v></c>'
                elif kind == "n":
                    xml = f'<c r="{ref}"><v>{text}</v></c>'
                else:
                    xml = f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
                rows.setdefault(int("".join(ch for ch in ref if ch.isdigit())), []).append(xml)
                if link:
                    rid = f"rId{len(rels) + 1}"
                    links.append(f'<hyperlink ref="{ref}" r:id="{rid}"/>')
                    rels.append(f'<Relationship Id="{rid}" Type="hyperlink" Target="{link}" TargetMode="External"/>')
            data = "".join(f'<row r="{r}">{"".join(c)}</row>' for r, c in sorted(rows.items()))
            zf.writestr(f"xl/worksheets/sheet{i}.xml", f'<worksheet {ns}><sheetData>{data}</sheetData>'
                        + (f'<hyperlinks>{"".join(links)}</hyperlinks>' if links else "") + "</worksheet>")
            if rels:
                zf.writestr(f"xl/worksheets/_rels/sheet{i}.xml.rels",
                            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                            + "".join(rels) + "</Relationships>")
        zf.writestr("xl/workbook.xml", f'<workbook {ns}><sheets>{"".join(wb_sheets)}</sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels",
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    + "".join(wb_rels) + "</Relationships>")
        zf.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{t}</t></si>" for t in shared)
                    + "</sst>")


def test_xlsx_one_link_per_row_in_row_order(tmp_path):
    path = tmp_path / "videos.xlsx"
    _xlsx(path, [("Planilha1", [
        ("A1", "Link", "s", None),
        ("A3", "https://www.youtube.com/live/AAAAAAAAAAA?si=x&amp;t=10", "s", None),
        ("B2", "vs WC 7/30", "s", None),
        ("A2", "https://www.youtube.com/live/BBBBBBBBBBB", "i", None),
        ("A4", "M80 (clique aqui)", "s", "https://youtu.be/CCCCCCCCCCC?t=5"),     # link por trás do texto
        ("A5", 'HYPERLINK("https://www.youtube.com/watch?v=DDDDDDDDDDD","SR")', "f", None),
        ("A6", "anotação sem link", "s", None),
    ]), ("Outra", [("A1", "https://youtu.be/EEEEEEEEEEE", "s", None)])])
    assert [youtube_id(x) for x in read_links(path)] == ["BBBBBBBBBBB", "AAAAAAAAAAA", "CCCCCCCCCCC",
                                                         "DDDDDDDDDDD", "EEEEEEEEEEE"]


def test_csv_and_txt(tmp_path):
    csv_file = tmp_path / "videos.csv"
    csv_file.write_text("partida;link\nvs WC;https://www.youtube.com/live/AAAAAAAAAAA?si=1\n"
                        '"M80";"https://youtu.be/BBBBBBBBBBB?t=3"\n', encoding="utf-8-sig")
    assert [youtube_id(x) for x in read_links(csv_file)] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    txt = tmp_path / "videos.txt"
    txt.write_text("https://youtu.be/AAAAAAAAAAA\n\nwww.youtube.com/live/BBBBBBBBBBB?t=4\n", encoding="cp1252")
    assert [youtube_id(x) for x in read_links(txt)] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]


def test_ods(tmp_path):
    path = tmp_path / "videos.ods"
    content = ('<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
               'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
               'xmlns:xlink="http://www.w3.org/1999/xlink"><office:body><office:spreadsheet><table:table>'
               '<table:table-row><table:table-cell><text:p>https://youtu.be/AAAAAAAAAAA</text:p>'
               '</table:table-cell></table:table-row><table:table-row><table:table-cell><text:p>'
               '<text:a xlink:href="https://www.youtube.com/live/BBBBBBBBBBB?t=9">jogo 2</text:a></text:p>'
               '</table:table-cell></table:table-row></table:table></office:spreadsheet></office:body>'
               '</office:document-content>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        zf.writestr("content.xml", content)
    assert [youtube_id(x) for x in read_links(path)] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]


def test_old_xls_text_in_utf16(tmp_path):
    path = tmp_path / "videos.xls"
    path.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 30 + "https://youtu.be/AAAAAAAAAAA".encode("utf-16-le")
                     + b"\x00\x01" + b"https://www.youtube.com/live/BBBBBBBBBBB" + b"\x00" * 8)
    assert [youtube_id(x) for x in read_links(path)] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]


def test_command_line_takes_a_spreadsheet_and_skips_repeated_videos(tmp_path, capsys):
    from r6rounds.cli import expand_inputs

    sheet = tmp_path / "videos.csv"
    sheet.write_text(f"https://www.youtube.com/live/{ID}?t=3064\nhttps://youtu.be/BBBBBBBBBBB\n", encoding="utf-8")
    videos = expand_inputs([str(sheet), f"https://www.youtube.com/live/{ID}?si=abc&t=6505", "partida.mp4"])
    assert videos == [f"https://www.youtube.com/live/{ID}?t=3064", "https://youtu.be/BBBBBBBBBBB", "partida.mp4"]
    assert "1 link(s) repetido(s)" in capsys.readouterr().out
