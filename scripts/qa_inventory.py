"""Freeze exposure groups and an unlabelled local review queue. No provider or database."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "data/evaluation/qa-splits-20261219-v2"
SEED = "20261219"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s，,。！？?!、：:；;“”‘’（）()]+", "", text)


def matching_key(row):
    text = unicodedata.normalize("NFKC", row["question"]).strip()
    if "num" in row:
        prefix = re.escape(str(row["num"])) + r"(?:[.、:)](?!\d)|\s+)"
        text = re.sub("^" + prefix, "", text)
    return normalize(text)


def clusters(rows):
    """Unite duplicates, near neighbours and whole conversations before splitting."""
    parents = list(range(len(rows)))

    def find(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def join(a, b):
        x, y = find(a), find(b)
        parents[max(x, y)] = min(x, y)

    exact, threads, sizes = {}, {}, {}
    postings = defaultdict(list)
    edges = []
    for i, row in enumerate(rows):
        if row.get("thread"):
            join(i, threads.setdefault(row["thread"], i))
        text = matching_key(row)
        if not text:
            raise ValueError("Empty normalized question")
        if text in exact:
            join(i, exact[text])
            continue
        exact[text] = i
        grams = {text[j:j + 3] for j in range(len(text) - 2)}
        sizes[i] = len(grams)
        common = Counter(j for gram in grams for j in postings[gram])
        for j, n in common.items():
            if 200 * n >= 82 * (sizes[i] + sizes[j]):
                edges.append([j, i])
                join(i, j)
        for gram in grams:
            postings[gram].append(i)
    groups = defaultdict(list)
    for i in range(len(rows)):
        groups[find(i)].append(i)
    return list(groups.values()), edges


def order(row):
    return digest(SEED + "|" + row["id"])


def partition(rows, domains, limit=10):
    groups, edges = clusters(rows)
    buckets = defaultdict(list)
    conflicts = []
    duplicates = 0
    split = defaultdict(list)
    for group in groups:
        roles = {rows[i]["role"] for i in group}
        if roles == {"bank"}:
            if len(group) == 1:
                row = rows[group[0]]
                buckets[row["domain"]].append(row)
            else:
                duplicates += len(group)
        elif roles <= {"bank", "excluded"}:
            continue
        else:
            active = roles - {"bank", "excluded"}
            label = next(iter(active)) if len(active) == 1 else "quarantine"
            if label == "quarantine":
                conflicts.append(group)
            split[label].append([i for i in group if rows[i]["role"] in active])
    chosen = [row for domain in sorted(domains) for row in sorted(buckets[domain], key=order)[:limit]]
    chosen.sort(key=order)
    history = [r for r in rows if r["role"] not in {"bank", "excluded"}]
    counts = Counter(row["domain"] for row in chosen)
    stats = dict(historical_records=len(history), historical_unique=len({normalize(r["question"]) for r in history}),
                 input_roles=dict(Counter(r["role"] for r in rows)), near_pairs=len(edges),
                 historical_groups={k: len(v) for k, v in split.items()},
                 quarantined_groups=len(conflicts), bank_duplicate_records=duplicates,
                 eligible={d: len(buckets[d]) for d in sorted(domains)},
                 sampled={d: counts[d] for d in sorted(domains)}, review_candidates=len(chosen),
                 independently_verified=0, independent_test=0)
    return stats, dict(rows=rows, groups=groups, near_pairs=edges, historical=split), chosen


def collect(root):
    sources = {}

    def read(path):
        raw = path.read_bytes()
        sources[path.relative_to(root).as_posix()] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)

    fixtures = root / "tests/fixtures"
    roles = read(fixtures / "retrieval_gold_split.json")
    gold = read(fixtures / "retrieval_gold.json")
    if sorted(roles["train"] + roles["dev"]) != sorted(r["id"] for r in gold):
        raise ValueError("Gold split drift")
    rows = []
    for r in gold + read(fixtures / "retrieval_holdout.json"):
        role = "regression"
        if r in gold:
            role = "train" if r["id"] in roles["train"] else "dev"
        rows.append(dict(role=role, id=r["id"], question=r["question"]))
    for path in sorted((root / "data/evaluation").glob("cisp*/**/cases.json")):
        packet = read(path)
        origin = path.relative_to(root).as_posix()
        for row in packet if isinstance(packet, list) else packet["cases"]:
            thread = row.get("thread_group")
            rows.append(dict(role="exposed", id=row["id"], origin=origin, question=row["question"],
                             thread=(origin, thread) if thread else None))

    excluded = set()
    for path in sorted(fixtures.glob("profile_accuracy*.json")):
        excluded.update(r["question_id"] for r in read(path).get("knowledge_tag_cases", []))
    domains = set()
    bank = read(root / "data/questions.json")
    if len({r["id"] for r in bank}) != len(bank):
        raise ValueError("Duplicate bank ID")
    for item in bank:
        options = item["options"]
        valid = (not item["needs_review"] and item["domain"] and item["id"] not in excluded
                 and set(options) == set("ABCD") and all(isinstance(v, str) and v.strip() for v in options.values()))
        if valid:
            domains.add(item["domain"])
        if normalize(item["stem"]):
            rows.append(dict(role="bank" if valid else "excluded", id=item["id"], question=item["stem"],
                             options=options, domain=item["domain"], num=item["num"]))
    stats, inventory, chosen = partition(rows, domains)
    stats.update(input_sha256=sources, bank_total=len(bank), seed=SEED, profile_ids=len(excluded))
    return stats, inventory, chosen


def review_packet(chosen):
    questions = [dict(id=order(r)[:20], question=r["question"], options=r["options"]) for r in chosen]
    if len({r["id"] for r in questions}) != len(questions):
        raise ValueError("ID collision")
    return questions


def write(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")


if __name__ == "__main__":
    summary, inventory, selected = collect(ROOT)
    packet = review_packet(selected)
    PRIVATE.mkdir(parents=True, exist_ok=False)
    write(PRIVATE / "inventory.json", inventory)
    write(PRIVATE / "selected.json", selected)
    write(PRIVATE / "blind.json", packet)
    summary["queue_sha256"] = hashlib.sha256((PRIVATE / "blind.json").read_bytes()).hexdigest()
    write(PRIVATE / "summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "input_sha256"}, ensure_ascii=False))
