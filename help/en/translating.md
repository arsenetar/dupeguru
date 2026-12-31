<!--
SPDX-License-Identifier: GPL-3.0-only
SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors
-->

# Translating dupeGuru

The application and the help manual are translated separately. You can work on either one.

## Application strings

Use the [dupeGuru project on Transifex] to translate in your browser. If you prefer to work in a
local checkout, edit the relevant PO files and submit them in a pull request. Mention any overlap
with work on Transifex so reviewers can avoid overwriting another translator's changes.

The repository has one `locale/` tree. Its `columns.pot`, `core.pot`, and `ui.pot` templates
contain the English source strings for results columns, core messages, and the interface,
respectively. The matching translations are in `locale/<lang>/LC_MESSAGES/`, as `columns.po`,
`core.po`, and `ui.po`. The repository's `.tx/config` maps these files to the Transifex resources.

Save PO files as UTF-8. Leave the English `msgid` unchanged and put the translation in `msgstr`.
For example:

```po
msgid "Scan folder: {}"
msgstr "Analyser le dossier : {}"
```

Keep placeholders such as `{}` and `%s` intact and keep them associated with the correct values.
Preserve escape sequences such as `\n` (an intentional line break). Leave `msgstr` empty if you
cannot translate an entry yet. Check that short labels still fit in the interface.

To preview changes, first set up a working source build using the [README]. From the repository
root, with the build environment active, compile the updated catalogs and launch dupeGuru:

```sh
python build.py --loc
python run.py
```

Select the language in Preferences and restart when prompted. Check your changed strings in
context before submitting the translation.

For a new application language, start with the three POT templates and create corresponding PO
catalogs under `locale/<lang>/LC_MESSAGES/`. Register that same language code in
`get_locale_name()` in [dupeguru/hscommon/trans.py] and `get_langnames()` in
[dupeguru/qt/preferences.py], then check that it appears in Preferences and loads after restart.

## Help documentation

The English source is in `help/en/` and is the only manually maintained documentation source.
Translations live in gettext catalogs at `help/locale/<lang>/LC_MESSAGES/dupeguru-help.po`, with
the extracted template at `help/locale/dupeguru-help.pot`. The catalog covers the user manual and
contributor-facing pages; the changelog and generated API reference intentionally remain English.
Edit the PO catalog for your language, or use the hosted translation platform once the maintainers
announce its documentation component.

Translate visible prose and link text, but keep document names, explicit labels, link destinations,
placeholders, and the surrounding inline markup intact. For example, in
`` {doc}`Quick Start <quick_start>` `` translate “Quick Start,” not `quick_start`. Leave an entry
empty if you cannot translate it yet; Sphinx falls back to English for that paragraph.

From the repository root, run `python build.py --doc` to build the English reference in
`build/help/en/`. Run `python build.py --alldoc` to build every language edition and review the
affected HTML in `build/help/<lang>/`. Maintainers refresh the template and merge new source
strings into all PO catalogs with `python build.py --updatedocpot`. For a new manual language,
create `help/locale/<lang>/LC_MESSAGES/dupeguru-help.po` from the template, then coordinate the
language navigation update with the maintainers.

[dupeGuru project on Transifex]: https://explore.transifex.com/voltaicideas/dupeguru-1/
[README]: https://github.com/arsenetar/dupeguru#how-to-build-dupeguru-from-source
[dupeguru/hscommon/trans.py]: https://github.com/arsenetar/dupeguru/blob/master/dupeguru/hscommon/trans.py
[dupeguru/qt/preferences.py]: https://github.com/arsenetar/dupeguru/blob/master/dupeguru/qt/preferences.py
