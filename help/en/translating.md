<!--
SPDX-License-Identifier: GPL-3.0-only
SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors
-->

# Translating dupeGuru

dupeGuru has two separate kinds of translatable text:

- **Application strings** use GNU gettext catalogs in the `locale/` directory.
- **Help documentation** uses the Sphinx sources in `help/`.

The project's hosted translation workflow is currently moving from Transifex to Weblate. Use the
hosted translation platform announced by the maintainers when it is available. If you are unsure
which platform is active, open a [discussion] before starting a large translation. Direct pull
requests that edit the gettext catalogs are also useful, especially for small corrections.

## Application strings

Application translations live in three gettext domains:

| Domain | Source template | Translation files |
|---|---|---|
| Application UI | `locale/ui.pot` | `locale/<language>/LC_MESSAGES/ui.po` |
| Core strings | `locale/core.pot` | `locale/<language>/LC_MESSAGES/core.po` |
| Result column names | `locale/columns.pot` | `locale/<language>/LC_MESSAGES/columns.po` |

The `.pot` files are generated source templates. Do not edit them by hand unless you are
intentionally changing the source strings, and do not commit compiled `.mo` files.

A PO entry looks like this:

```po
#: ui/results_window.py:42
msgid "Mark All"
msgstr "Tout marquer"
```

When translating:

- Preserve placeholders exactly, including `%s`, `%d`, `%(name)s`, `{}`, and `{name}`. They may be
  reordered when the target language requires it, but their names and types must not change.
- Preserve escape sequences such as `\n` and punctuation that carries meaning in the interface.
- Preserve `&` keyboard accelerators where the source uses them. Do not use the same accelerator
  twice in one menu or dialog.
- Keep translations in `columns.po` short; they appear in narrow result-table headers.
- Translate recurring terms consistently. In particular, **Reference** means the original file in a
  duplicate group, not a bibliographic reference.
- Mark uncertain work as needing review rather than guessing. In a hosted translation platform, use
  its "needs editing" workflow; in a PO file, use the `fuzzy` flag.

Some strings have plural forms. Translate every plural form required by the target language instead
of copying the singular translation into each form.

## Previewing application translations

Build the compiled catalogs from a source checkout before opening a pull request when practical:

```console
$ python build.py --loc
```

Then run the application and choose the language in dupeGuru's preferences:

```console
$ python run.py
```

See the repository README for the complete build prerequisites. Validation catches encoding errors
and malformed placeholders, but a visual check is still important because some translations do not
fit their buttons, menus, or column headers.

## Adding a language

Adding a new application language is more than adding files under `locale/`:

1. Coordinate with the maintainers so the language is created in the hosted translation platform.
2. Add or update the language in `dupeguru/qt/preferences.py:get_langnames()` so users can select it.
3. If necessary, add its system locale mapping in `dupeguru/hscommon/trans.py:get_locale_name()`.
4. Validate the catalogs and run the application as described above.

Regional language and script codes need extra care. For example, `pt_BR`, `zh_CN`, and `zh_TW`
should not be collapsed into mutually incompatible generic translations without a maintainer
decision.

## Help documentation

The English help under `help/en/` is the authoritative documentation source. The older translated
help trees under `help/<language>/` are stale copied sources, and the project is moving documentation
translation toward gettext catalogs as well. For that reason, do not start a new documentation
translation by copying `help/en/`; coordinate with the maintainers first.

Small corrections to existing translated help are still welcome. Preserve Sphinx and MyST syntax
exactly, including headings, links, anchors, directives, roles, and indentation. Text inside
paragraphs can usually be translated, while directive names and machine-readable targets must remain
unchanged.

## Licensing

By contributing translations, you agree that your contributions are distributed under dupeGuru's
GPL-3.0-only license, like the rest of the project.

[discussion]: https://github.com/arsenetar/dupeguru/discussions
