"""Clean the corpus, select Level 1, rewrite, split and scramble -> data/runs/<seed>/<condition>/."""
import argparse
import collections
import json
import pathlib
import random
import re
import string

from score import SYSTEMS, balances, run_dir, solve

ROOT = pathlib.Path(__file__).parent
CORPUS = ROOT / "data" / "raw" / "corpus"
KEY = json.loads((ROOT / "answer_key.json").read_text())
CONDITIONS = {name: {sign: v for sign, v in KEY[name].items() if v is not None} for name in ("real", "rewritten")}
NUMBER_TOKEN = re.compile(r"(\d+)\((N\d+[A-Z]?)\)")
SIGN = re.compile(r"M\d+|N[0-9A-Za-z~@]*")  # number-sign variants (N14@b) are signs of their own
SPLIT_SEED = 0  # one split for every run seed, so held-out scores are comparable
EXAMPLE_ID = "Qk"  # the prompt's notation example; never assigned to a real sign
MARKS = {"obverse": "front", "reverse": "back"}


def clean_token(token):
    token = token.rsplit("<", 1)[-1].replace("!", "")  # li<M319<M319~B -> M319~B; "!" is an editor's mark, not on the clay
    return re.sub(r"(M\d+)(?:[~@-][A-Za-z0-9]+)+", r"\1", token)  # M319~B -> M319


def read_tablet(path):
    """A tablet as a list of items: ("mark", name) or ("line", words, number). number is None without a comma."""
    items = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line[0] in "&$" or line == "@tablet":
            continue
        if line[0] == "@":
            items.append(("mark", line[1:]))
            continue
        label, _, body = line.partition(" ")
        assert label.endswith("."), f"{path.name}: unexpected line {line!r}"
        words, comma, number = body.partition(",")
        items.append(("line", [clean_token(t) for t in words.split()],
                      [clean_token(t) for t in number.split()] if comma else None))
    return {"id": path.name[:7], "items": items}


def check_cleaning(tablets):
    """No '<' left, and each sign with an inserted sound value is counted once."""
    raw = "\n".join(p.read_text() for p in sorted(CORPUS.glob("*.atf")))
    raw = "\n".join(line for line in raw.splitlines() if line[:1] not in ("&", "$", "@"))
    doubled = sum(len(re.findall(r"M\d+", m)) for m in re.findall(r"<(\S+)<", raw))
    tokens = [t for tablet in tablets for item in tablet["items"] if item[0] == "line" for t in item[1] + (item[2] or [])]
    assert not any("<" in t or "!" in t for t in tokens), "a '<' or '!' survived cleaning"
    cleaned = sum(len(re.findall(r"M\d+", t)) for t in tokens)
    assert cleaned == len(re.findall(r"M\d+", raw)) - doubled, "a sign was counted twice"
    print(f"cleaning ok: {len(tablets)} tablets, {cleaned} word signs, {doubled} sound-value duplicates removed, no '<' or '!' left")


def parse_number(tokens):
    """{sign: count} for an intact number, None if any token is damaged or unusual."""
    counts = collections.Counter()
    for token in tokens:
        match = NUMBER_TOKEN.fullmatch(token)
        if not match:
            return None
        counts[match[2]] += int(match[1])
    return dict(counts)


def number_lines(tablet):
    """{side: [number tokens of each line]}; a line without a number gives an empty list."""
    sides, side = collections.defaultdict(list), None
    for kind, *rest in tablet["items"]:
        if kind == "mark" and not rest[0].startswith("column"):
            side = rest[0]
        elif kind == "line":
            sides[side].append(rest[1] or [])
    return sides


def arithmetic(tablet):
    """Entries (obverse lines with a number) and total (the reverse line) as {sign: count}."""
    sides = number_lines(tablet)
    return {"id": tablet["id"], "entries": [parse_number(n) for n in sides["obverse"] if n],
            "total": parse_number(sides["reverse"][0])}


def total_problem(tablet):
    """Why the tablet's total can't be checked, or None: intact numbers, one total line, two or more entries."""
    sides = number_lines(tablet)
    numbers = [number for lines in sides.values() for number in lines if number]
    if not numbers:
        return "no numbers"
    if any(parse_number(n) is None for n in numbers):
        return "damaged or unusual number"
    if len(sides["reverse"]) != 1 or not sides["reverse"][0]:
        return "reverse is not one line with a number"
    if sum(bool(n) for n in sides["obverse"]) < 2:
        return "fewer than two entries on the obverse"
    if any(n for name, lines in sides.items() if name not in ("obverse", "reverse") for n in lines):
        return "numbers outside obverse and reverse"


def signs_of(tablet):
    return {sign for number in tablet["entries"] + [tablet["total"]] for sign in number}


def level1_problem(tablet):
    """Why the tablet is not Level 1, or None if it qualifies."""
    if problem := total_problem(tablet):
        return problem
    signs = signs_of(arithmetic(tablet))
    if not signs <= set(KEY["level1_signs"]):
        return "other number signs"
    return None if balances(arithmetic(tablet), SYSTEMS["S"]) else "does not balance"


def verify_key(tablets):
    """Test the literature values on tablet totals: for each sign, count the clean tablets that use only
    that system's signs, balance under its values, and whose total depends on the sign."""
    checkable = [arithmetic(t) for t in tablets if total_problem(t) is None]
    net = lambda tablet, sign: sum(entry.get(sign, 0) for entry in tablet["entries"]) - tablet["total"].get(sign, 0)
    print(f"\nanswer key against {len(checkable)} tablets with a checkable total:")
    for name, values in SYSTEMS.items():
        usable = [t for t in checkable if signs_of(t) <= set(values)]
        fits = [t for t in usable if balances(t, values)]
        counts = [f"{sign} = {values[sign]}: {sum(net(t, sign) != 0 for t in fits)}" for sign in sorted(values, key=values.get)]
        print(f"  {name}: {len(fits)} of {len(usable)} balance. Tablets confirming each value -> " + ", ".join(counts))


def rewrite_number(tokens, old, new):
    """The same amount written greedily in the `new` values, largest sign first."""
    amount = sum(count * old[sign] for sign, count in parse_number(tokens).items())
    out = []
    for sign in sorted(new, key=new.get, reverse=True):
        count, amount = divmod(amount, new[sign])
        if count:
            out.append(f"{count}({sign})")
    return out


def rewrite_tablet(tablet):
    old, new = CONDITIONS["real"], CONDITIONS["rewritten"]
    items = [(kind, *rest) if kind == "mark" or not rest[1] else (kind, rest[0], rewrite_number(rest[1], old, new))
             for kind, *rest in tablet["items"]]
    return {"id": tablet["id"], "items": items}


def pins(tablet, values, sign):
    """True if the total balances only at the key's ratio between `sign` and the unit below it (ratios 2..20 tried)."""
    below = max(v for v in values.values() if v < values[sign])
    scaled = lambda ratio: {s: v if v < values[sign] else v * below * ratio // values[sign] for s, v in values.items()}
    return [ratio for ratio in range(2, 21) if balances(tablet, scaled(ratio))] == [values[sign] // below]


def informative(tablet, values):
    return pins(tablet, values, "N14") or pins(tablet, values, "N34")


def split(selected):
    """Hold out ~30%, informative tablets on both sides, and the visible side must pin every ratio in both conditions."""
    telling = [t["id"] for t in selected if informative(t["real"], CONDITIONS["real"])]
    silent = [t["id"] for t in selected if t["id"] not in telling]
    for attempt in range(1000):
        rng = random.Random(SPLIT_SEED + attempt)
        heldout = set()
        for group in (telling, silent):
            heldout |= set(rng.sample(group, round(0.3 * len(group))))
        visible = [t for t in selected if t["id"] not in heldout]
        if all(solve([t[c] for t in visible]) == [{s: v for s, v in CONDITIONS[c].items() if s in ("N01", "N14", "N34")}]
               for c in CONDITIONS):
            return heldout
    raise SystemExit("no split lets the baseline pin every ratio")


def scramble(tablets, rng):
    """Random IDs for every sign, shuffled tablets, a layout that isn't ATF. Returns (text, key parts)."""
    tablets = rng.sample(tablets, len(tablets))
    signs = sorted({s for t in tablets for item in t["items"] if item[0] == "line"
                    for token in item[1] + (item[2] or []) for s in SIGN.findall(token)})
    words, numbers = [s for s in signs if s[0] == "M"], [s for s in signs if s[0] == "N"]
    two_letters = [a + b for a in string.ascii_uppercase for b in string.ascii_lowercase if a + b != EXAMPLE_ID]
    ids = dict(zip(words, (f"W{n}" for n in rng.sample(range(100, 1000), len(words)))))
    ids.update(zip(numbers, rng.sample(two_letters, len(numbers))))
    unknown = lambda token: re.sub(r"MXXX|X", "x", re.sub(r"n@\w+", "n", token))  # unidentified signs
    rename = lambda tokens: " ".join(SIGN.sub(lambda m: ids[m[0]], unknown(t)) for t in tokens)
    blocks, labels = [], {}
    for index, tablet in enumerate(tablets, 1):
        labels[f"T{index:03d}"] = tablet["id"]
        lines = [f"Tablet T{index:03d}"]
        for kind, *rest in tablet["items"]:
            if kind == "mark":
                lines.append(MARKS.get(rest[0], rest[0]) + ":")
            else:
                lines.append(("  " + rename(rest[0]) + ("" if rest[1] is None else " , " + rename(rest[1]))).rstrip())
        blocks.append("\n".join(lines))
    text = "\n\n".join(blocks) + "\n"
    leak = re.search(r"M\d{3}|N\d{2}|P\d{6}|MDP|[@<!]", text)
    assert not leak, f"scrambled text still contains {leak[0]!r}"
    return text, {"number_ids": {s: ids[s] for s in numbers}, "word_ids": {s: ids[s] for s in words}, "tablet_ids": labels}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1])
    args = parser.parse_args()

    tablets = [read_tablet(p) for p in sorted(CORPUS.glob("*.atf"))]
    check_cleaning(tablets)

    selected, reasons = [], collections.Counter()
    for tablet in tablets:
        problem = level1_problem(tablet)
        reasons[problem or "LEVEL 1"] += 1
        if not problem:
            rewritten = rewrite_tablet(tablet)
            selected.append({"id": tablet["id"], "tablet": {"real": tablet, "rewritten": rewritten},
                             "real": arithmetic(tablet), "rewritten": arithmetic(rewritten)})
    verify_key(tablets)
    assert all(signs_of(t["real"]) <= set(CONDITIONS["real"]) for t in selected), "a Level 1 tablet uses N45 or N48"
    print("\nLevel 1 selection:")
    for reason, count in reasons.most_common():
        print(f"  {count:5d}  {reason}")

    for t in selected:
        real, rewritten = t["real"], t["rewritten"]
        assert balances(real, CONDITIONS["real"]) and balances(rewritten, CONDITIONS["rewritten"]), t["id"]
        if pins(rewritten, CONDITIONS["rewritten"], "N14"):
            assert not balances(rewritten, CONDITIONS["real"]), f"{t['id']} rewritten still balances under the real key"
    print(f"\nLevel 1: {len(selected)} tablets, all balance under their condition's key")
    for condition, values in CONDITIONS.items():
        n14 = sum(pins(t[condition], values, "N14") for t in selected)
        n34 = sum(pins(t[condition], values, "N34") for t in selected)
        silent = sum(not informative(t[condition], values) for t in selected)
        print(f"  {condition:9}: {len(selected) - silent} informative ({n14} balance only if N14 = {values['N14']} x N01, "
              f"{n34} only if N34 = 6 x N14); {silent} balance at any ratio")

    heldout = split(selected)
    visible = [t for t in selected if t["id"] not in heldout]
    print(f"\nsplit (seed {SPLIT_SEED}, same for every run seed): {len(visible)} visible, {len(heldout)} held out")
    for condition, values in CONDITIONS.items():
        count = lambda group: sum(informative(t[condition], values) for t in group)
        print(f"  {condition:9}: informative tablets {count(visible)} visible, {count(selected) - count(visible)} held out")
    print("baseline on visible tablets:", {c: solve([t[c] for t in visible]) for c in CONDITIONS})

    for seed in args.seeds:
        for condition, values in CONDITIONS.items():
            text, key = scramble([t["tablet"][condition] for t in visible], random.Random(f"{seed}/{condition}"))
            present = {sign for t in visible for number in t[condition]["entries"] + [t[condition]["total"]] for sign in number}
            key.update(level=1, condition=condition, seed=seed, values={s: v for s, v in values.items() if s in present},
                       visible=[t[condition] for t in visible], heldout=[t[condition] for t in selected if t["id"] in heldout])
            out = ROOT / "data" / "runs" / str(seed) / condition
            out.mkdir(parents=True, exist_ok=True)
            (out / "tablets.txt").write_text(text)
            (out / "key.json").write_text(json.dumps(key, indent=1))
            if seed == args.seeds[0]:
                print(f"\n--- seed {seed}, {condition}: first tablet of {out / 'tablets.txt'} ---\n{text.split(chr(10) * 2)[0]}")
        text, key = scramble(tablets, random.Random(f"{seed}/level2"))
        key.update(level=2, condition="real", seed=seed, values=KEY["systems"]["C"])
        out = run_dir(2, "real", seed)
        out.mkdir(parents=True, exist_ok=True)
        (out / "tablets.txt").write_text(text)
        (out / "key.json").write_text(json.dumps(key, indent=1))
        if seed == args.seeds[0]:
            print(f"\nLevel 2, seed {seed}: {len(tablets)} tablets, {len(text)} characters, {len(key['word_ids'])} word signs, "
                  f"{len(key['number_ids'])} number signs (variants kept apart) -> {out / 'tablets.txt'}")
    print(f"\nwrote data/runs/<seed>/ for seeds {args.seeds}; scrambled files contain no source markers")


if __name__ == "__main__":
    main()
