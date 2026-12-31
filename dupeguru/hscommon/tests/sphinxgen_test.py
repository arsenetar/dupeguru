# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from dupeguru.hscommon.sphinxgen import convert_rst_links, tixgen


def test_tixgen_links_ticket_references():
    tix = tixgen("https://github.com/arsenetar/dupeguru/issues/{}")

    assert (
        tix("Fix bugs (#254) and #1015.") == "Fix bugs ([#254](https://github.com/arsenetar/dupeguru/issues/254)) "
        "and [#1015](https://github.com/arsenetar/dupeguru/issues/1015)."
    )


def test_tixgen_ignores_url_fragments():
    tix = tixgen("https://github.com/arsenetar/dupeguru/issues/{}")

    assert tix("https://www.hardcoded.net/archive2015#2015-11-01") == (
        "https://www.hardcoded.net/archive2015#2015-11-01"
    )


def test_convert_rst_links():
    assert convert_rst_links("`Details <https://example.com/details>`_") == "[Details](https://example.com/details)"
    assert convert_rst_links("`Details  <https://example.com/details>`_") == "[Details](https://example.com/details)"
