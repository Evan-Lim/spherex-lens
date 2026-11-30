"""Turn a Zooniverse classification export into v19 labels and reliability numbers.
  python analyse_results.py <classifications_export.csv>
Uses key_private.csv (answer key; never uploaded). Outputs:
  results_per_subject.csv : votes per answer, consensus, agreement, stratum, truth
  results_summary.json    : volunteer accuracy on gold strata (the SMART gate: >= 3 votes, agreement >= 80%),
                            and what the unexplained / D4 / review-band detections turned out to be."""
import csv, json, os, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))
ANSWERS = ["moving_or_new", "star_changed", "artefact", "nothing", "cant_tell"]


def answer_of(ann):
    """Map an annotation value (index or label text) to our answer code."""
    v = ann.get("value")
    if isinstance(v, int) and 0 <= v < len(ANSWERS): return ANSWERS[v]
    t = str(v).lower()
    for code, key in (("moving_or_new", "missing in the other"), ("star_changed", "brighter or fainter"), ("artefact", "odd"),
                      ("nothing", "nothing clear"), ("cant_tell", "can't tell")):
        if key in t: return code
    return "cant_tell"


def main(path):
    key = {r["subject_id"]: r for r in csv.DictReader(open(os.path.join(HERE, "key_private.csv")))}
    votes = collections.defaultdict(collections.Counter)
    for r in csv.DictReader(open(path, encoding="utf8")):
        meta = json.loads(r["subject_data"]); sd = next(iter(meta.values()))
        sid = sd.get("#subject_id") or sd.get("subject_id")
        if sid not in key: continue
        for ann in json.loads(r["annotations"]):
            votes[sid][answer_of(ann)] += 1
    out = []; strata = collections.defaultdict(lambda: collections.Counter()); gold = collections.Counter()
    for sid, c in votes.items():
        n = sum(c.values()); top, k = c.most_common(1)[0]; agree = k / n
        k_ = key[sid]; consensus = top if (n >= 3 and agree >= 0.8) else "no_consensus"
        out.append(dict(subject_id=sid, n_votes=n, consensus=consensus, agreement=round(agree, 3), stratum=k_["stratum"],
                        truth=k_["truth"], **{a: c.get(a, 0) for a in ANSWERS}))
        strata[k_["stratum"]][consensus] += 1
        if k_["truth"] != "unknown" and consensus != "no_consensus":
            gold["correct" if consensus == k_["truth"] else "wrong"] += 1
    with open(os.path.join(HERE, "results_per_subject.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    s = {"subjects_with_votes": len(out), "consensus_rate": round(sum(o["consensus"] != "no_consensus" for o in out) / max(1, len(out)), 3),
         "gold_accuracy": round(gold["correct"] / max(1, sum(gold.values())), 3), "gold_n": sum(gold.values()),
         "per_stratum": {k: dict(v) for k, v in strata.items()}}
    json.dump(s, open(os.path.join(HERE, "results_summary.json"), "w"), indent=1)
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
