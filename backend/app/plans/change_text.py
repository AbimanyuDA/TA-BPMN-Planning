"""BPMN change summaries in the plan's language, for the plan Markdown only.

The summaries are written in English by app/diff (describe.py and the composite, decision, stack
and note modules), and the planner reads them as they are. A plan in Indonesian shows them in
Indonesian. Every pattern has to match the whole sentence: a summary that no pattern matches is
shown in English as it is, so a reader never gets half a translation.
"""

import re
from collections.abc import Callable

# How describe.py names an activity: a quoted name, or one of its invisible tasks.
_INVISIBLE = {
    "an invisible skip path": "τ skip",
    "an invisible loop back": "τ redo",
    "an invisible stack task": "τ tumpukan",
    "an invisible step between two gateways": "τ penghubung",
    "an invisible step inside a gateway that merges and splits": "τ campuran",
}
_STACK_TASK = r"an invisible (?:XOR-AND|XOR-OR|AND-OR) stack task \((?:split|join) side\)"
_NAME = "(?:" + "|".join([r'"[^"]*"', _STACK_TASK, *map(re.escape, _INVISIBLE)]) + ")"
_LANE = r"(?: \([^()]*\))?"
_NAMES = rf"(?:{_NAME}(?: and {_NAME})*|nothing)"
_ROUTES = {
    "directly": "langsung",
    "through an exclusive choice (XOR)": "lewat pilihan eksklusif (XOR)",
    "through an exclusive merge (XOR)": "lewat penggabungan eksklusif (XOR)",
    "through a parallel split (AND)": "lewat percabangan paralel (AND)",
    "through a synchronisation (AND)": "lewat sinkronisasi (AND)",
    "through an inclusive choice (OR)": "lewat pilihan inklusif (OR)",
    "through an inclusive merge (OR)": "lewat penggabungan inklusif (OR)",
}
_ROUTE = "(?:" + "|".join(map(re.escape, _ROUTES)) + ")"
_BLOCKS = {
    "a parallel block, all of which must finish": "blok paralel, semua cabangnya wajib selesai",
    "a multi-choice block, one or more of which run": (
        "blok pilihan, satu atau lebih cabangnya dijalankan"
    ),
    "a parallel block and a multi-choice block": "blok paralel dan blok pilihan",
}
_BLOCK = "(?:" + "|".join(map(re.escape, _BLOCKS)) + ")"
_KIND = "(?:XOR-AND|XOR-OR|AND-OR)"
_QUOTED_LIST = r'(?:"[^"]*"(?:, "[^"]*")*)'
_ON_BRANCH = (
    r' (?P<dir>on|from) (?:the (?P<label>"[^"]*") branch|a branch)'
    r' of (?P<dn>"[^"]*"|a decision)'
)
# One route of a new decision: 'otherwise "Ya" when x goes to "A"'.
_DECISION_ROUTE = re.compile(
    r'(?P<other>otherwise )?(?P<label>"[^"]*" )?(?:when (?P<cond>.+) )?'
    rf"goes to (?P<to>{_NAME})"
)


def _name(text: str) -> str:
    stack = re.fullmatch(r"an invisible (\S+) stack task \((split|join) side\)", text)
    if stack:
        return f"τ {stack.group(1)} sisi {stack.group(2)}"
    return _INVISIBLE.get(text, text)


def _names(text: str) -> str:
    if text == "nothing":
        return "tidak ada"
    return " dan ".join(_name(n) for n in re.findall(_NAME, text))


def _with_lane(text: str) -> str:
    lane = re.fullmatch(rf"({_NAME})( \([^()]*\))", text)
    return _name(lane.group(1)) + lane.group(2) if lane else _name(text)


def _branch_of(m: re.Match[str]) -> str:
    if not m.group("dir"):
        return ""
    where = f"cabang {m.group('label')}" if m.group("label") else "cabang"
    decision = m.group("dn")
    of = f"dari keputusan {decision}" if decision != "a decision" else "sebuah keputusan"
    word = "pada" if m.group("dir") == "on" else "dari"
    return f" {word} {where} {of}"


def _decision_branches(text: str) -> str | None:
    out = []
    for part in text.split("; "):
        m = _DECISION_ROUTE.fullmatch(part)
        if not m:
            return None
        lead = "selain itu " if m.group("other") else ""
        label = m.group("label") or ""
        cond = f"bila {m.group('cond')} " if m.group("cond") else ""
        out.append(f"{lead}{label}{cond}menuju {_name(m.group('to'))}")
    return "; ".join(out)


def _note_on(text: str) -> str | None:
    decision = re.fullmatch(r'the decision ("[^"]*")', text)
    if decision:
        return f"keputusan {decision.group(1)}"
    return {"a gateway": "sebuah gateway", "the process": "proses"}.get(text)


Rule = tuple[str, Callable[[re.Match[str]], str | None]]

_RULES: tuple[Rule, ...] = (
    (
        rf"Added (?P<a>{_NAME}{_LANE})(?:{_ON_BRANCH})?",
        lambda m: f"Aktivitas baru {_with_lane(m['a'])}{_branch_of(m)}",
    ),
    (
        rf"Removed (?P<a>{_NAME}{_LANE})(?:{_ON_BRANCH})?",
        lambda m: f"Aktivitas {_with_lane(m['a'])} dihapus{_branch_of(m)}",
    ),
    (
        rf"Renamed (?P<a>{_NAME}) to (?P<b>{_NAME})",
        lambda m: f"{_name(m['a'])} diganti nama menjadi {_name(m['b'])}",
    ),
    (r'New lane (?P<a>"[^"]*")', lambda m: f"Lane baru {m['a']}"),
    (r'Lane (?P<a>"[^"]*") was removed', lambda m: f"Lane {m['a']} dihapus"),
    (
        rf"Inserted (?P<a>{_NAME}{_LANE}) between (?P<b>{_NAME}) and (?P<c>{_NAME})",
        lambda m: f"{_with_lane(m['a'])} disisipkan di antara {_name(m['b'])} dan {_name(m['c'])}",
    ),
    (
        rf"Inserted (?P<a>{_NAME}{_LANE}) after (?P<b>{_NAMES}), before (?P<c>{_NAMES})",
        lambda m: (
            f"{_with_lane(m['a'])} disisipkan setelah {_names(m['b'])}, sebelum {_names(m['c'])}"
        ),
    ),
    (
        rf"Moved (?P<a>{_NAME}): it now comes after (?P<b>{_NAMES}) and before (?P<c>{_NAMES})",
        lambda m: (
            f"{_name(m['a'])} dipindah: kini setelah {_names(m['b'])} dan sebelum {_names(m['c'])}"
        ),
    ),
    (
        rf'(?P<a>{_NAME}) (?P<verb>gained|lost) the outcome (?P<label>"[^"]*" )?leading to '
        rf"(?P<b>{_NAME})",
        lambda m: (
            f"{_name(m['a'])} "
            f"{'mendapat cabang baru' if m['verb'] == 'gained' else 'kehilangan cabang'} "
            f"{m['label'] or ''}menuju {_name(m['b'])}"
        ),
    ),
    (
        rf"(?P<a>{_NAME}) now leads to (?P<b>{_NAME}) (?P<r>{_ROUTE})",
        lambda m: f"{_name(m['a'])} kini menuju {_name(m['b'])} {_ROUTES[m['r']]}",
    ),
    (
        rf"(?P<a>{_NAME}) no longer leads to (?P<b>{_NAME})",
        lambda m: f"{_name(m['a'])} tidak lagi menuju {_name(m['b'])}",
    ),
    (
        rf'New decision(?P<t> "[^"]*")? after (?P<a>{_NAME}): (?P<b>.+)',
        lambda m: (
            (b := _decision_branches(m["b"]))
            and f"Keputusan baru{m['t'] or ''} setelah {_name(m['a'])}: {b}"
        ),
    ),
    (
        rf'Removed the decision(?P<t> "[^"]*")? after (?P<a>{_NAME})\. It chose: (?P<b>.+)',
        lambda m: (
            (b := _decision_branches(m["b"]))
            and f"Keputusan{m['t'] or ''} setelah {_name(m['a'])} dihapus. Pilihannya: {b}"
        ),
    ),
    (
        rf"New (?P<k>{_KIND}) stack: a choice now leads straight into (?P<b>{_BLOCK}) "
        rf"\((?P<n>{_QUOTED_LIST})\)",
        lambda m: (
            f"Tumpukan {m['k']} baru: keputusan kini langsung masuk ke {_BLOCKS[m['b']]} ({m['n']})"
        ),
    ),
    (
        rf"The (?P<k>{_KIND}) stack is gone: the choice no longer leads straight into "
        rf"(?P<b>{_BLOCK}) \((?P<n>{_QUOTED_LIST})\)",
        lambda m: (
            f"Tumpukan {m['k']} hilang: keputusan tidak lagi langsung masuk ke "
            f"{_BLOCKS[m['b']]} ({m['n']})"
        ),
    ),
    (
        rf"The (?P<k>{_KIND}) stack became (?P<j>{_KIND}): the choice now leads (?P<only>only )?"
        rf"to (?P<b>{_BLOCK})",
        lambda m: (
            f"Tumpukan {m['k']} menjadi {m['j']}: keputusan kini "
            f"{'hanya ' if m['only'] else ''}menuju {_BLOCKS[m['b']]}"
        ),
    ),
    (
        rf"The (?P<k>{_KIND}) stack became (?P<j>{_KIND}): its block is now (?P<b>{_BLOCK})",
        lambda m: f"Tumpukan {m['k']} menjadi {m['j']}: bloknya kini {_BLOCKS[m['b']]}",
    ),
    (
        rf"The (?P<k>{_KIND}) stack (?P<verb>gained|lost) (?P<n>{_QUOTED_LIST}) (?:in|from) "
        rf"(?P<b>{_BLOCK})",
        lambda m: (
            f"Tumpukan {m['k']} "
            f"{'mendapat cabang' if m['verb'] == 'gained' else 'kehilangan cabang'} {m['n']} "
            f"{'di' if m['verb'] == 'gained' else 'dari'} {_BLOCKS[m['b']]}"
        ),
    ),
    (
        r"(?P<what>New note|Removed the note|Changed the note) on (?P<on>.+?): (?P<rest>.+)",
        lambda m: (
            (on := _note_on(m["on"]))
            and {
                "New note": f"Catatan baru pada {on}: {m['rest']}",
                "Removed the note": f"Catatan pada {on} dihapus: {m['rest']}",
                "Changed the note": f"Catatan pada {on} diubah: "
                + m["rest"].replace(" is now ", " menjadi ", 1),
            }[m["what"]]
        ),
    ),
    (
        rf"(?P<a>{_NAME}) moved from (?P<b>.+?) to (?P<c>.+)",
        lambda m: f"{_name(m['a'])} pindah dari {_lane(m['b'])} ke {_lane(m['c'])}",
    ),
    (
        rf"After (?P<a>{_NAME}), (?P<n>{_NAME}(?:, {_NAME})*) (?P<now>now|no longer) run in "
        r"parallel",
        lambda m: (
            f"Setelah {_name(m['a'])}, "
            + ", ".join(_name(n) for n in re.findall(_NAME, m["n"]))
            + (" kini berjalan paralel" if m["now"] == "now" else " tidak lagi berjalan paralel")
        ),
    ),
    (
        rf"Swapped (?P<a>{_NAME}) and (?P<b>{_NAME})",
        lambda m: f"{_name(m['a'])} dan {_name(m['b'])} bertukar posisi",
    ),
    (
        rf"The condition for going from (?P<a>{_NAME}) to (?P<b>{_NAME}) changed",
        lambda m: f"Kondisi dari {_name(m['a'])} ke {_name(m['b'])} berubah",
    ),
    (
        rf"(?P<a>{_NAME}) can (?P<no>now|no longer) be interrupted by (?P<b>{_NAME})",
        lambda m: (
            f"{_name(m['a'])} "
            f"{'kini bisa' if m['no'] == 'now' else 'tidak lagi bisa'} diinterupsi oleh "
            f"{_name(m['b'])}"
        ),
    ),
    (
        rf"Business contract changed for (?P<a>{_NAME})",
        lambda m: f"Kontrak bisnis {_name(m['a'])} berubah",
    ),
    (
        rf"(?P<a>{_NAME}) now works with different data",
        lambda m: f"{_name(m['a'])} kini memakai data yang berbeda",
    ),
)


def _lane(text: str) -> str:
    return "tanpa lane" if text == "no lane" else f"lane {text}"


def change_text(summary: str, language: str) -> str:
    """The summary as one line in `language`, without its full stop."""
    sentence = " ".join(summary.split()).removesuffix(".")
    if language != "id":
        return sentence
    for pattern, write in _RULES:
        match = re.fullmatch(pattern, sentence)
        if match and (text := write(match)):
            return text
    return sentence
