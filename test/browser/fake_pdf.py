"""The fake browser's print: a PDF written from what the fake page's print book holds.

Reader: whoever changes the PDF path (src/obs_html/pdf.py) or a test of it on the fake browser
(test/browser/browser-door.md, The fake browser: printing).

The fake has no layout engine, so its print is the print book's structure, not its painting: one
PDF page per paper sheet (``.print-book .paper-sheet``, the body where there is none) at the size the
stylesheets' ``@page`` rule declares (Chromium's default, Letter, where none does), each page holding
its sheet's text and one link annotation per shown link: a link to a place in the page jumps to the
named destination of the sheet that holds it, any other names its address resolved against the
page's, as Chromium's print does (the CLI's ``portable`` then names the companion HTML). The browser door's
contract test (test/test_pdf.py) holds these against what Chromium prints for the fixture.
"""
from __future__ import annotations

import re
from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                           NullObject, NumberObject, TextStringObject)

POINTS = {"in": 72.0, "mm": 72 / 25.4, "cm": 72 / 2.54, "pt": 1.0, "px": 0.75}
NAMED = {"letter": (612.0, 792.0), "legal": (612.0, 1008.0), "a4": (595.28, 841.89), "a5": (419.53, 595.28),
         "a3": (841.89, 1190.55)}
# Chromium's paper where the page declares none.
DEFAULT = NAMED["letter"]
# Characters per text line, so the content stream holds lines a reader extracts with their words whole.
LINE = 90


def page_size(declared: str | None) -> tuple[float, float]:
    """The page's width and height in points from an ``@page`` size: a name, with an orientation,
    or two lengths; Letter where nothing or nothing readable is declared."""
    if not declared:
        return DEFAULT
    words = declared.lower().split()
    landscape = "landscape" in words
    words = [word for word in words if word not in ("portrait", "landscape")]
    size = None
    if words and words[0] in NAMED:
        size = NAMED[words[0]]
    else:
        lengths = [re.fullmatch(r"([\d.]+)(in|mm|cm|pt|px)", word) for word in words]
        if lengths and all(lengths):
            values = [float(found[1]) * POINTS[found[2]] for found in lengths]
            size = (values[0], values[-1])
    width, height = size or DEFAULT
    return (max(width, height), min(width, height)) if landscape else (width, height)


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _lines(text: str) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > LINE:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    return [*lines, current] if current else lines


def write(layout: dict) -> bytes:
    """The PDF of ``layout``, the fake page's print_layout answer: its ``size`` and its ``sheets``,
    each with its ``text``, its ``links`` (``place`` or ``uri``) and the ``ids`` it holds."""
    width, height = page_size(layout.get("size"))
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    sheets = layout["sheets"]
    pages = []
    for sheet in sheets:
        page = writer.add_blank_page(width, height)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        body = "".join(f"({_escaped(line.encode('cp1252', 'replace').decode('cp1252'))}) Tj T* "
                       for line in _lines(sheet["text"]))
        stream.set_data(f"BT /F1 10 Tf 12 TL 36 {height - 48:.2f} Td {body}ET".encode("cp1252", "replace"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        pages.append(page)
    holder = {identifier: index for index, sheet in enumerate(sheets) for identifier in sheet["ids"]}
    dests: dict[str, int] = {}
    for index, sheet in enumerate(sheets):
        annotations = ArrayObject()
        for number, printed in enumerate(sheet["links"]):
            top = height - 48 - 12 * number
            link = DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"),
                NameObject("/Rect"): ArrayObject([FloatObject(36), FloatObject(top - 10), FloatObject(width - 36),
                                                  FloatObject(top)]),
                NameObject("/Border"): ArrayObject([NumberObject(0)] * 3)})
            if "place" in printed:
                target = printed["place"]
                if target not in holder:
                    continue  # Chromium links no place the page does not hold.
                dests[target] = holder[target]
                link[NameObject("/Dest")] = NameObject("/" + target)
            else:
                link[NameObject("/A")] = DictionaryObject({NameObject("/S"): NameObject("/URI"),
                                                         NameObject("/URI"): TextStringObject(printed["uri"])})
            annotations.append(writer._add_object(link))
        if annotations:
            pages[index][NameObject("/Annots")] = annotations
    named = DictionaryObject()
    for target, index in sorted(dests.items()):
        named[NameObject("/" + target)] = ArrayObject([pages[index].indirect_reference, NameObject("/XYZ"),
                                                      NullObject(), NullObject(), NullObject()])
    writer._root_object[NameObject("/Dests")] = writer._add_object(named)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
