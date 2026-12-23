"""Cautious language tags and source-bound heuristic evidence."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class LanguageClass(StrEnum):
    ENGLISH = "english"
    UNSUPPORTED = "unsupported"


# ISO 639-1 codes paired with well-established ISO 639-2/T equivalents.
_CODE_PAIRS = {
    "aa": "aar",
    "ab": "abk",
    "ae": "ave",
    "af": "afr",
    "ak": "aka",
    "am": "amh",
    "an": "arg",
    "ar": "ara",
    "as": "asm",
    "av": "ava",
    "ay": "aym",
    "az": "aze",
    "ba": "bak",
    "be": "bel",
    "bg": "bul",
    "bh": "bih",
    "bi": "bis",
    "bm": "bam",
    "bn": "ben",
    "bo": "bod",
    "br": "bre",
    "bs": "bos",
    "ca": "cat",
    "ce": "che",
    "ch": "cha",
    "co": "cos",
    "cr": "cre",
    "cs": "ces",
    "cu": "chu",
    "cv": "chv",
    "cy": "cym",
    "da": "dan",
    "de": "deu",
    "dv": "div",
    "dz": "dzo",
    "ee": "ewe",
    "el": "ell",
    "en": "eng",
    "eo": "epo",
    "es": "spa",
    "et": "est",
    "eu": "eus",
    "fa": "fas",
    "ff": "ful",
    "fi": "fin",
    "fj": "fij",
    "fo": "fao",
    "fr": "fra",
    "fy": "fry",
    "ga": "gle",
    "gd": "gla",
    "gl": "glg",
    "gn": "grn",
    "gu": "guj",
    "gv": "glv",
    "ha": "hau",
    "he": "heb",
    "hi": "hin",
    "ho": "hmo",
    "hr": "hrv",
    "ht": "hat",
    "hu": "hun",
    "hy": "hye",
    "hz": "her",
    "ia": "ina",
    "id": "ind",
    "ie": "ile",
    "ig": "ibo",
    "ii": "iii",
    "ik": "ipk",
    "io": "ido",
    "is": "isl",
    "it": "ita",
    "iu": "iku",
    "ja": "jpn",
    "jv": "jav",
    "ka": "kat",
    "kg": "kon",
    "ki": "kik",
    "kj": "kua",
    "kk": "kaz",
    "kl": "kal",
    "km": "khm",
    "kn": "kan",
    "ko": "kor",
    "kr": "kau",
    "ks": "kas",
    "ku": "kur",
    "kv": "kom",
    "kw": "cor",
    "ky": "kir",
    "la": "lat",
    "lb": "ltz",
    "lg": "lug",
    "li": "lim",
    "ln": "lin",
    "lo": "lao",
    "lt": "lit",
    "lu": "lub",
    "lv": "lav",
    "mg": "mlg",
    "mh": "mah",
    "mi": "mri",
    "mk": "mkd",
    "ml": "mal",
    "mn": "mon",
    "mr": "mar",
    "ms": "msa",
    "mt": "mlt",
    "my": "mya",
    "na": "nau",
    "nb": "nob",
    "nd": "nde",
    "ne": "nep",
    "ng": "ndo",
    "nl": "nld",
    "nn": "nno",
    "no": "nor",
    "nr": "nbl",
    "nv": "nav",
    "ny": "nya",
    "oc": "oci",
    "oj": "oji",
    "om": "orm",
    "or": "ori",
    "os": "oss",
    "pa": "pan",
    "pi": "pli",
    "pl": "pol",
    "ps": "pus",
    "pt": "por",
    "qu": "que",
    "rm": "roh",
    "rn": "run",
    "ro": "ron",
    "ru": "rus",
    "rw": "kin",
    "sa": "san",
    "sc": "srd",
    "sd": "snd",
    "se": "sme",
    "sg": "sag",
    "si": "sin",
    "sk": "slk",
    "sl": "slv",
    "sm": "smo",
    "sn": "sna",
    "so": "som",
    "sq": "sqi",
    "sr": "srp",
    "ss": "ssw",
    "st": "sot",
    "su": "sun",
    "sv": "swe",
    "sw": "swa",
    "ta": "tam",
    "te": "tel",
    "tg": "tgk",
    "th": "tha",
    "ti": "tir",
    "tk": "tuk",
    "tl": "tgl",
    "tn": "tsn",
    "to": "ton",
    "tr": "tur",
    "ts": "tso",
    "tt": "tat",
    "tw": "twi",
    "ty": "tah",
    "ug": "uig",
    "uk": "ukr",
    "ur": "urd",
    "uz": "uzb",
    "ve": "ven",
    "vi": "vie",
    "vo": "vol",
    "wa": "wln",
    "wo": "wol",
    "xh": "xho",
    "yi": "yid",
    "yo": "yor",
    "za": "zha",
    "zh": "zho",
    "zu": "zul",
}
_AMBIGUOUS_BARE = frozenset(
    "am an as at be by do he id in is it me my no on or so to us we".split()
)
_BARE_DIRECTORY_LANGUAGES = frozenset(
    "de es fr ja ko pt ru zh pl cs nl sv tr "
    "deu fra jpn kor por rus zho ces nld swe tur".split()
)
# Country-code exceptions are limited to whole directory components.
_COUNTRY_CODE_DIRECTORY_ALIASES = {"jp": "ja"}
_THREE_LETTER_CODES = frozenset(_CODE_PAIRS.values())
THREE_LETTER_CLASSIFICATION_RULE = "three-letter-codes-unsupported"
# ISO 3166-1 alpha-2 country/territory codes used only as locale regions.
_REGION_CODES = frozenset(
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ "
    "CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO "
    "FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE "
    "JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO "
    "MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW "
    "PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM "
    "TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split()
)
_NAMES = {
    "english": "en",
    "japanese": "ja",
    "german": "de",
    "french": "fr",
    "spanish": "es",
    "portuguese": "pt",
    "russian": "ru",
    "korean": "ko",
    "chinese": "zh",
    "mandarin": "zh",
    "cantonese": "zh",
    "italian": "it",
    "dutch": "nl",
    "swedish": "sv",
    "norwegian": "no",
    "danish": "da",
    "finnish": "fi",
    "greek": "el",
    "arabic": "ar",
    "hebrew": "he",
    "hindi": "hi",
    "thai": "th",
    "vietnamese": "vi",
    "turkish": "tr",
    "ukrainian": "uk",
    "czech": "cs",
    "hungarian": "hu",
    "romanian": "ro",
    "indonesian": "id",
    "bulgarian": "bg",
    "croatian": "hr",
    "serbian": "sr",
    "slovak": "sk",
    "slovenian": "sl",
}
TEXT_MIN_LETTERS = 4
TEXT_NON_LATIN_SHARE = 0.8
PATH_RULES_VERSION = "path-language-v2"
RULES_SCHEMA = 1


def classify_tag(tag: object) -> LanguageClass | None:
    if not isinstance(tag, str):
        return None
    normalized = tag.replace("_", "-").lower()
    primary = normalized.split("-", 1)[0]
    if primary in {"", "und", "mul", "zxx", "mis"} or (
        re.fullmatch(r"[a-z]{3}", primary) is not None and "qaa" <= primary <= "qtz"
    ):
        return None
    if primary in {"en", "eng"}:
        return LanguageClass.ENGLISH
    if primary in _CODE_PAIRS or primary in _THREE_LETTER_CODES:
        return LanguageClass.UNSUPPORTED
    if re.fullmatch(r"[a-z]{3}", primary):
        return LanguageClass.UNSUPPORTED
    return None


def _path_signals(asset: object) -> set[LanguageClass]:
    if not isinstance(asset, str):
        return set()
    result: set[LanguageClass] = set()
    components = re.split(r"[/\\]", asset)
    for index, component in enumerate(components):
        if not component:
            continue
        stem = component.rsplit(".", 1)[0] if "." in component else component
        # Locale pairs: uppercase region can occur as a delimited token;
        # lowercase region is accepted only for the entire component/stem.
        for match in re.finditer(
            r"(?<![A-Za-z0-9])([A-Za-z]{2})[_-]([A-Za-z]{2})(?![A-Za-z0-9])", component
        ):
            code, region = match.groups()
            if (
                code.lower() not in _AMBIGUOUS_BARE
                and region.upper() in _REGION_CODES
                and (
                    region.isupper()
                    or component.lower()
                    in {f"{code}_{region}".lower(), f"{code}-{region}".lower()}
                    or stem.lower()
                    in {f"{code}_{region}".lower(), f"{code}-{region}".lower()}
                )
            ):
                cls = classify_tag(code)
                if cls is not None:
                    result.add(cls)
        directory = index < len(components) - 1
        if directory and re.fullmatch(r"[A-Za-z]{2,3}", component):
            code = component.lower()
            code = _COUNTRY_CODE_DIRECTORY_ALIASES.get(code, code)
            if code in _BARE_DIRECTORY_LANGUAGES:
                cls = classify_tag(code)
                if cls is not None:
                    result.add(cls)
        for name, code in _NAMES.items():
            if re.search(
                rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", component, re.I
            ):
                cls = classify_tag(code)
                if cls is not None:
                    result.add(cls)
    return result


def _text_signal(text: object) -> set[LanguageClass]:
    if not isinstance(text, str):
        return set()
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < TEXT_MIN_LETTERS:
        return set()
    non_latin = sum(not unicodedata.name(ch, "").startswith("LATIN ") for ch in letters)
    if non_latin / len(letters) >= TEXT_NON_LATIN_SHARE:
        return {LanguageClass.UNSUPPORTED}
    return set()


def heuristic_signals(assets: object, text: object) -> set[LanguageClass]:
    result = _text_signal(text)
    if isinstance(assets, (set, frozenset, tuple, list)):
        for asset in assets:
            result.update(_path_signals(asset))
    return result


@dataclass(frozen=True, slots=True)
class RulesSignature:
    canonical_json: str
    sha256: str


def language_rules_signature() -> RulesSignature:
    payload: dict[str, Any] = {
        "schema": RULES_SCHEMA,
        "codes": sorted(_CODE_PAIRS.items()),
        "three_letter_classification_rule": THREE_LETTER_CLASSIFICATION_RULE,
        "region_codes": sorted(_REGION_CODES),
        "ambiguous_bare": sorted(_AMBIGUOUS_BARE),
        "bare_directory_languages": sorted(_BARE_DIRECTORY_LANGUAGES),
        "country_code_directory_aliases": sorted(
            _COUNTRY_CODE_DIRECTORY_ALIASES.items()
        ),
        "names": sorted(_NAMES.items()),
        "text_min_letters": TEXT_MIN_LETTERS,
        "text_non_latin_share": TEXT_NON_LATIN_SHARE,
        "path_rules_version": PATH_RULES_VERSION,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return RulesSignature(canonical, hashlib.sha256(canonical.encode()).hexdigest())
