"""Build the grammar question bank from bank_*.txt into topics.json and questions.json."""
import json, random, re, sys
from pathlib import Path

HERE = Path(__file__).parent
BANDS = {1: "Band 5–6 · Foundation", 2: "Band 6.5–7 · Core", 3: "Band 7.5–8 · Advanced", 4: "Band 8.5–9 · Mastery",
         5: "Intermediate 2 · Units 1–10", 6: "Intermediate 3 · Units 1–5"}
COURSE_BANDS = {5, 6}   # coursebook track; bands 1-4 are the IELTS track
BAND_OVERRIDE = {
    "futperf": 3, "partic": 3, "wish": 3, "causative": 3, "emph": 3, "ellipsis": 3, "parallel": 3, "advpass": 3,
    "inversion": 4, "cleft": 4, "subj": 4, "nominal": 4, "hedge": 4, "quant": 4,
}
NAMES = ["Mai", "Minh", "Linh", "Tom", "Anna", "Kenji", "Lan", "Sofia", "Duc", "Emma"]
ROLE_NAMES = {"s": "subject", "aux": "helper", "v": "verb", "o": "object / word", "x": "time / extra", "c": "connector"}
NONE_MARK = "∅"


def parse_formula(text):
    rows = []
    for row in text.split("||"):
        chips = []
        for chip in row.split("|"):
            chip = chip.strip()
            if not chip:
                continue
            role, _, label = chip.partition(":")
            chips.append({"role": role.strip(), "text": label.strip()})
        if chips:
            rows.append(chips)
    return rows


def parse_timeline(text):
    out = []
    for part in filter(None, (p.strip() for p in text.split(";"))):
        bits = part.split(":")
        if bits[0] == "pt":
            out.append({"kind": "point", "at": float(bits[1]), "label": ":".join(bits[2:])})
        elif bits[0] == "seg":
            out.append({"kind": "span", "from": float(bits[1]), "to": float(bits[2]), "label": ":".join(bits[3:])})
    return out


def marked(s):
    """[[x]] -> {text, parts:[{t, hl}]} for highlighting."""
    parts, pos = [], 0
    for m in re.finditer(r"\[\[(.*?)\]\]", s):
        if m.start() > pos:
            parts.append({"t": s[pos:m.start()], "hl": False})
        parts.append({"t": m.group(1), "hl": True})
        pos = m.end()
    if pos < len(s):
        parts.append({"t": s[pos:], "hl": False})
    return {"text": re.sub(r"\[\[|\]\]", "", s), "parts": parts}


def parse_bank(path):
    topics, cur = [], None
    for ln, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@"):
            f = line[1:].split("|")
            tid, band, title, vi, rule = f[:5]
            bad, good, tip, tl = f[-4:]
            cur = {
                "id": tid, "band": BAND_OVERRIDE.get(tid, int(band)), "title": title, "vi": vi, "rule": rule,
                "formula": parse_formula("|".join(f[5:-4])), "wrong": marked(bad), "right": marked(good),
                "tip": tip, "timeline": parse_timeline(tl), "frames": [], "grammar": "", "say": [], "words": [],
            }
            topics.append(cur)
            continue
        if line.startswith("?"):          # course: the unit's grammar point, in words
            cur["grammar"] = line[1:].strip()
            continue
        if line.startswith("!"):          # course: useful phrases ("label: phrase ;; phrase")
            label, _, rest = line[1:].partition(": ")
            cur["say"].append({"label": label.strip(), "phrases": [x.strip() for x in rest.split(";;") if x.strip()]})
            continue
        if line.startswith("%"):          # course: vocabulary "word | part of speech | Vietnamese"
            w = [p.strip() for p in line[1:].split(" | ")]
            if len(w) != 3:
                sys.exit(f"{path.name}:{ln}: expected 'word | pos | meaning': {line}")
            cur["words"].append({"en": w[0], "pos": w[1], "vi": w[2], "ln": f"{path.name}:{ln}"})
            continue
        parts = [p.strip() for p in line.split(" | ")]
        cue = parts.pop() if len(parts) == 5 else None   # optional inline cue for the typed question
        if len(parts) != 4:
            sys.exit(f"{path.name}:{ln}: expected 4 or 5 fields, got {len(parts)}: {line}")
        sent, ans, dis, expl = parts
        dis = [d.strip() for d in dis.split(";;")]
        soft = {i for i, d in enumerate(dis) if d.startswith("~")}  # wrong only next to the best answer
        dis = [d.lstrip("~") for d in dis]
        if len(dis) != 3:
            sys.exit(f"{path.name}:{ln}: expected 3 distractors: {line}")
        if ans in dis:
            sys.exit(f"{path.name}:{ln}: answer repeated in distractors")
        cur["frames"].append({"s": sent, "a": ans, "d": dis, "soft": soft, "e": expl, "cue": cue, "ln": f"{path.name}:{ln}"})
    return topics


def parse_cues(path):
    """cues.txt: 'frame-id | cue' per line; # starts a comment."""
    cues = {}
    for ln, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fid, sep, cue = (p.strip() for p in line.partition("|"))
        if not sep or not cue:
            sys.exit(f"{path.name}:{ln}: expected 'frame-id | cue': {line}")
        if fid in cues:
            sys.exit(f"{path.name}:{ln}: duplicate cue for {fid}")
        cues[fid] = cue
    return cues


def fill(sentence, x):
    if sentence.strip() == "___":
        return x
    if x.startswith(NONE_MARK):
        if "___ " in sentence:
            out = sentence.replace("___ ", "", 1)
        else:
            out = sentence.replace(" ___", "", 1).replace("___", "", 1)
        return out[:1].upper() + out[1:]
    return sentence.replace("___", x, 1)


def mark_fill(sentence, x):
    """Same as fill but wraps the inserted part in [[ ]] for highlighting."""
    if x.startswith(NONE_MARK):
        return fill(sentence, x)
    return sentence.replace("___", f"[[{x}]]", 1)


def make_items(topic, fi, fr, variant, name, rng):
    items = []
    s = fr["s"].replace("{P}", name) if name else fr["s"]
    whole = s.strip() == "___"
    base = f"{topic['id']}-{fi:02d}" + (f"-{variant}" if name else "")
    right = fill(s, fr["a"])
    wrongs = [fill(s, d) for d in fr["d"]]

    def shuffled(correct, others):
        opts = [correct] + others
        rng.shuffle(opts)
        return opts, opts.index(correct)

    # 1. choose: pick the word/phrase for the gap
    opts, ai = shuffled(fr["a"], list(fr["d"]))
    items.append({"kind": "choose", "prompt": "Choose the correct sentence." if whole else s, "options": opts, "answer": ai})

    if not whole:
        # 2. correct: which full sentence is correct?
        opts, ai = shuffled(right, wrongs)
        items.append({"kind": "correct", "prompt": "Which sentence is correct?", "options": opts, "answer": ai})

    # 3. judge: correct or incorrect? (1 right + 3 wrong)
    items.append({"kind": "judge", "prompt": right, "options": ["Correct", "Incorrect"], "answer": 0, "fixed": right})
    for k, w in enumerate(wrongs):
        if k in fr["soft"]:
            continue
        items.append({"kind": "judge", "prompt": w, "options": ["Correct", "Incorrect"], "answer": 1, "fixed": right, "_k": k})

    if not whole:
        # 4. fix: the highlighted part is wrong, choose the replacement
        for k, d in enumerate(fr["d"]):
            if d.startswith(NONE_MARK) or k in fr["soft"]:
                continue  # nothing to highlight
            others = [x for j, x in enumerate(fr["d"]) if j != k]
            opts, ai = shuffled(fr["a"], others + ["No change needed"])
            items.append({"kind": "fix", "prompt": mark_fill(s, d), "options": opts, "answer": ai, "_k": k})
        # 5. type: type the missing word(s)
        if NONE_MARK not in fr["a"] and len(fr["a"]) <= 26 and topic["id"] != "punct":
            items.append({"kind": "type", "prompt": s, "options": [], "answer": fr["a"]})

    for n, it in enumerate(items):
        k = it.pop("_k", None)
        it["id"] = f"{base}-{it['kind']}" + (f"{k}" if k is not None else "")
        it["topic"] = topic["id"]
        it["frame"] = f"{topic['id']}-{fi:02d}"
        it["explain"] = fr["e"]
        if it["kind"] == "judge":
            it["explain"] = ("Correct. " if it["answer"] == 0 else f"Incorrect. Correct version: {it['fixed']} ") + fr["e"]
    return items


def word_items(topic, wi, w, words, rng):
    """Vocabulary questions for one glossary word: meaning both ways, then typed."""
    fid = f"{topic['id']}-w{wi:02d}"
    pos = f" ({w['pos']})" if w["pos"] else ""
    others = [x for x in words if x is not w]
    items = []

    def pick(key):
        pool = list(dict.fromkeys(x[key] for x in others if x[key] != w[key]))
        same = [x for x in pool if any(o[key] == x and o["pos"] == w["pos"] for o in others)]
        rest = [x for x in pool if x not in same]
        rng.shuffle(same); rng.shuffle(rest)
        return (same + rest)[:3]

    opts = [w["vi"]] + pick("vi")
    rng.shuffle(opts)
    items.append({"kind": "choose", "label": "What does it mean?", "prompt": f"“{w['en']}”{pos} means…",
                  "options": opts, "answer": opts.index(w["vi"]), "id": f"{fid}-meaning"})
    opts = [w["en"]] + pick("en")
    rng.shuffle(opts)
    items.append({"kind": "choose", "label": "Which word is it?", "prompt": f"Which English word or phrase means “{w['vi']}”?",
                  "options": opts, "answer": opts.index(w["en"]), "id": f"{fid}-word"})
    en = w["en"]
    if not re.search(r"[/()]", en) and len(en) <= 26 and w["pos"] != "prefix":
        n = len(en.split())
        cue = f"{en[0]}…, {len(en)} letters" if n == 1 else f"{n} words, starts with {en[0]}…"
        items.append({"kind": "type", "label": "Write the English", "prompt": f"“{w['vi']}”{pos} = ___",
                      "options": [], "answer": en, "cue": cue, "id": f"{fid}-type"})
    for it in items:
        it["topic"] = topic["id"]
        it["frame"] = fid
        it["explain"] = f"{w['en']}{pos} = {w['vi']}"
    return items


def main():
    rng = random.Random(2026)
    cues = parse_cues(HERE / "cues.txt")
    topics = []
    for name in ("bank_a.txt", "bank_b.txt", "bank_c.txt", "course_i2.txt", "course_i3.txt"):
        topics += parse_bank(HERE / name)
    topics.sort(key=lambda t: t["band"])  # stable: keeps file order within a band

    questions, seen = [], set()
    for t in topics:
        for fi, fr in enumerate(t["frames"], 1):
            if "{P}" in fr["s"]:
                names = rng.sample(NAMES, 2)
                variants = [(1, names[0]), (2, names[1])]
            else:
                variants = [(1, None)]
            for v, nm in variants:
                for it in make_items(t, fi, fr, v, nm, rng):
                    assert it["id"] not in seen, it["id"]
                    seen.add(it["id"])
                    assert "___" not in json.dumps(it["options"]), it
                    assert "{P}" not in it["prompt"], it
                    if it["options"]:
                        assert len(set(it["options"])) == len(it["options"]), (fr["ln"], it)
                    if it["kind"] == "type":
                        cue = fr["cue"] or cues.get(it["frame"])
                        if not cue:
                            sys.exit(f"no cue for typed frame {it['frame']} ({fr['ln']}): add one in cues.txt or as a 5th field")
                        if fr["cue"] and it["frame"] in cues:
                            sys.exit(f"{fr['ln']}: cue given both inline and in cues.txt")
                        it["cue"] = cue
                    questions.append(it)
        for wi, w in enumerate(t["words"], 1):
            for it in word_items(t, wi, w, t["words"], rng):
                assert it["id"] not in seen, it["id"]
                seen.add(it["id"])
                if it["options"]:
                    assert len(set(it["options"])) == len(it["options"]) == 4, (w["ln"], it)
                questions.append(it)

    typed = {q["frame"] for q in questions if q["kind"] == "type"}
    unused = sorted(set(cues) - typed)
    if unused:
        sys.exit(f"cues.txt: cues for frames without a typed question: {', '.join(unused)}")

    out_topics = []
    for t in topics:
        q = [x for x in questions if x["topic"] == t["id"]]
        out_topics.append({
            "id": t["id"], "band": t["band"], "bandLabel": BANDS[t["band"]], "title": t["title"], "vi": t["vi"],
            "rule": t["rule"], "formula": t["formula"], "wrong": t["wrong"], "right": t["right"], "tip": t["tip"],
            "timeline": t["timeline"], "frameCount": len(t["frames"]) + len(t["words"]), "questionCount": len(q),
            "track": "course" if t["band"] in COURSE_BANDS else "ielts",
        })
        if t["grammar"] or t["say"] or t["words"]:
            out_topics[-1].update({"grammar": t["grammar"], "say": t["say"],
                                   "words": [{k: w[k] for k in ("en", "pos", "vi")} for w in t["words"]]})

    (HERE.parent / "data").mkdir(exist_ok=True)
    with open(HERE.parent / "data" / "questions.json", "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(q, ensure_ascii=False) for q in questions) + "\n]\n")
    with open(HERE.parent / "data" / "topics.json", "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(t, ensure_ascii=False) for t in out_topics) + "\n]\n")
    tracks = {}
    for t in out_topics:
        tracks[t["track"]] = tracks.get(t["track"], 0) + 1
    meta = {"roles": ROLE_NAMES, "bands": BANDS, "tracks": tracks, "topicCount": len(out_topics), "frameCount": sum(t["frameCount"] for t in out_topics), "questionCount": len(questions)}
    (HERE.parent / "data" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    from collections import Counter
    print(json.dumps(meta, ensure_ascii=False))
    print(Counter(q["kind"] for q in questions))
    print(Counter(t["band"] for t in out_topics))
    for t in out_topics:
        print(f"{t['band']} {t['id']:<10} frames={t['frameCount']:>2} q={t['questionCount']}")


if __name__ == "__main__":
    main()
