# Created By: Virgil Dupras
# Created On: 2010-06-23
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2015 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

# Doing i18n with GNU gettext for the core text gets complicated, so what I do is that I make the
# GUI layer responsible for supplying a tr() function.

import locale
import logging
import os
import os.path as op
from typing import Callable, Union

from dupeguru.hscommon.plat import ISLINUX

_trfunc: Union[Callable[..., str], None] = None
_trget: Union[Callable[[str], Callable[[str], str]], None] = None
installed_lang = None
_LANG2LOCALENAME = {
    "ar": "ar_EG",
    "cs": "cs_CZ",
    "de": "de_DE",
    "el": "el_GR",
    "en": "en",
    "es": "es_ES",
    "fr": "fr_FR",
    "ga": "ga_IE",
    "hy": "hy_AM",
    "it": "it_IT",
    "ja": "ja_JP",
    "ko": "ko_KR",
    "ms": "ms_MY",
    "nb": "nb_NO",
    "nl": "nl_NL",
    "pl": "pl_PL",
    "pt_BR": "pt_BR",
    "ru": "ru_RU",
    "tr": "tr_TR",
    "uk": "uk_UA",
    "vi": "vi_VN",
    "zh_CN": "zh_CN",
    "zh_TW": "zh_TW",
}


def tr(s: str, context: Union[str, None] = None) -> str:
    if _trfunc is None:
        return s
    else:
        if context:
            return _trfunc(s, context)
        else:
            return _trfunc(s)


def trget(domain: str) -> Callable[[str], str]:
    # Returns a tr() function for the specified domain.
    if _trget is None:
        return lambda s: tr(s, domain)
    else:
        return _trget(domain)


def set_tr(
    new_tr: Callable[[str, Union[str, None]], str],
    new_trget: Union[Callable[[str], Callable[[str], str]], None] = None,
) -> None:
    global _trfunc, _trget
    _trfunc = new_tr
    if new_trget is not None:
        _trget = new_trget


def normalize_language_code(lang: Union[str, None]) -> Union[str, None]:
    return "pl" if lang == "pl_PL" else lang


def resolve_language(lang: Union[str, None], system_locale: str) -> str:
    if lang:
        selected = normalize_language_code(lang)
        return selected if selected is not None and selected in _LANG2LOCALENAME else "en"
    if system_locale in _LANG2LOCALENAME:
        return system_locale
    base = system_locale.split("_", 1)[0]
    return base if base in _LANG2LOCALENAME else "en"


def get_locale_name(lang: str) -> Union[str, None]:
    result = _LANG2LOCALENAME.get(normalize_language_code(lang) or lang)
    if result is not None and ISLINUX:
        result += ".UTF-8"
    return result


def _resolve_qt_language(lang: Union[str, None]) -> str:
    from PyQt5.QtCore import QLocale

    system_locale = str(QLocale.system().name()) if not lang else ""
    return resolve_language(lang, system_locale)


# --- Qt
def install_qt_trans(lang: Union[str, None] = None) -> None:
    from PyQt5.QtCore import QCoreApplication, QTranslator

    lang = _resolve_qt_language(lang)
    localename = get_locale_name(lang)
    if localename is not None:
        try:
            locale.setlocale(locale.LC_ALL, localename)
        except locale.Error:
            logging.warning("Couldn't set locale %s", localename)
    qtr1 = QTranslator(QCoreApplication.instance())
    qtr1.load(":/qt_%s" % lang)
    QCoreApplication.installTranslator(qtr1)
    qtr2 = QTranslator(QCoreApplication.instance())
    qtr2.load(":/%s" % lang)
    QCoreApplication.installTranslator(qtr2)

    def qt_tr(s: str, context: Union[str, None] = "core") -> str:
        if context is None:
            context = "core"
        return str(QCoreApplication.translate(context, s, None))

    set_tr(qt_tr)


# --- gettext
def install_gettext_trans(base_folder: os.PathLike, lang: str) -> None:
    import gettext

    def gettext_trget(domain: str) -> Callable[[str], str]:
        if not lang:
            return lambda s: s
        try:
            return gettext.translation(domain, localedir=base_folder, languages=[lang]).gettext
        except OSError:
            return lambda s: s

    default_gettext = gettext_trget("core")

    def gettext_tr(s: str, context: Union[str, None] = None) -> str:
        if not context:
            return default_gettext(s)
        else:
            trfunc = gettext_trget(context)
            return trfunc(s)

    set_tr(gettext_tr, gettext_trget)
    global installed_lang
    installed_lang = lang


def install_gettext_trans_under_qt(base_folder: os.PathLike, lang: Union[str, None] = None) -> None:
    # So, we install the gettext locale, great, but we also should try to install qt_*.qm if
    # available so that strings that are inside Qt itself over which I have no control are in the
    # right language.
    from PyQt5.QtCore import QCoreApplication, QLibraryInfo, QTranslator

    lang = _resolve_qt_language(lang)
    localename = get_locale_name(lang)
    if localename is not None:
        try:
            locale.setlocale(locale.LC_ALL, localename)
        except locale.Error:
            logging.warning("Couldn't set locale %s", localename)
    qmname = "qt_%s" % lang
    if ISLINUX:
        # Under linux, a full Qt installation is already available in the system, we didn't bundle
        # up the qm files in our package, so we have to load translations from the system.
        qmpath = op.join(QLibraryInfo.location(QLibraryInfo.TranslationsPath), qmname)
    else:
        qmpath = op.join(base_folder, qmname)
    qtr = QTranslator(QCoreApplication.instance())
    qtr.load(qmpath)
    QCoreApplication.installTranslator(qtr)
    install_gettext_trans(base_folder, lang)
