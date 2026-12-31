#!/usr/bin/env python3
"""
Run the five configurations of the paper (M0-M4) with YOUR project code and write
results.json, which build_paper.py turns into the final paper.

Put this file in the same folder as retrieval.py, llm.py, config.py, quality.py,
embeddings.py and faiss_store.py, then run, for example:

    python run_experiments.py --test data/test.csv --src-lang English --tgt-lang Hindi
    python run_experiments.py --test data/test.csv --src-lang English --tgt-lang Hindi --limit 20   # quick check

test.csv needs the columns:  source, reference   (optional: domain)

IMPORTANT (no leakage):
  * The TM database and the vector index must be built from the TRAINING part of your
    corpus only. The test sentences must not be in them.
  * Any TM entry whose normalized source equals the test sentence is also excluded here,
    so exact duplicates cannot inflate the scores.

Systems (all use the same LLM, prompt template and decoding settings):
  M0  standalone LLM
  M1  best fuzzy TM match returned directly (no LLM, no threshold)
  M2  LLM + examples ranked by fuzzy score only
  M3  LLM + examples ranked by semantic (cosine) score only
  M4  LLM + examples ranked with the weights in config.py (hybrid)
"""
import argparse
import csv
import hashlib
import json
import os
import sqlite3
import statistics
import sys
import time
from datetime import date

import sacrebleu
from rapidfuzz import fuzz, process

from config import SETTINGS
from retrieval import HybridRetriever
from llm import OllamaLLM
from faiss_store import TMVectorStore

K_VALUES = [1, 3, 5, 7, 10]
RANGES = [("90–99%", 0.90, 1.01), ("80–89%", 0.80, 0.90), ("70–79%", 0.70, 0.80),
          ("50–69%", 0.50, 0.70), ("<50%", 0.0, 0.50)]
COMET_MODEL = "Unbabel/wmt22-comet-da"


# --------------------------------------------------------------------------- loading
def load_tm_records(db_path, table=None, src_lang=None, tgt_lang=None):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    if table is None:
        for t in tables:
            cols = {r[1] for r in con.execute(f'pragma table_info("{t}")')}
            if {"id", "source_text", "target_text"} <= cols:
                table = t
                break
    if table is None:
        sys.exit(f"No table with id/source_text/target_text found in {db_path}. Use --table.")
    rows = [dict(r) for r in con.execute(f'select * from "{table}"')]
    for key_s, key_t, want_s, want_t in (("source_lang", "target_lang", src_lang, tgt_lang),
                                         ("src_lang", "tgt_lang", src_lang, tgt_lang)):
        if rows and key_s in rows[0] and key_t in rows[0] and want_s and want_t:
            rows = [r for r in rows
                    if str(r[key_s]).casefold() in (want_s.casefold(), want_s[:2].casefold())
                    and str(r[key_t]).casefold() in (want_t.casefold(), want_t[:2].casefold())]
    return rows


def load_vector_store(path):
    """Open the saved TM vector index. Fills constructor/load arguments from their names
    (anything with 'dim' gets EMBED_DIM, anything with 'path'/'file' gets the index path)."""
    import inspect
    from embeddings import EMBED_DIM

    def kwargs_for(fn):
        kw = {}
        for name, prm in inspect.signature(fn).parameters.items():
            if name in ("self", "cls") or prm.kind in (prm.VAR_POSITIONAL, prm.VAR_KEYWORD):
                continue
            low = name.lower()
            if "dim" in low:
                kw[name] = EMBED_DIM
            elif "path" in low or "file" in low:
                kw[name] = path
            elif prm.default is prm.empty:
                raise TypeError(f"do not know how to fill argument '{name}'")
        return kw

    errors = []
    if hasattr(TMVectorStore, "load"):
        try:
            store = TMVectorStore.load(**kwargs_for(TMVectorStore.load))
            if store is not None and len(store) > 0:
                return store
        except Exception as exc:  # noqa: BLE001
            errors.append(f"TMVectorStore.load: {exc}")
    try:
        store = TMVectorStore(**kwargs_for(TMVectorStore.__init__))
        if len(store) == 0 and hasattr(store, "load"):
            res = store.load(**kwargs_for(store.load))
            store = res if res is not None and hasattr(res, "search") else store
        if len(store) > 0:
            return store
        errors.append("the store opened but is empty (the index file may not have been read)")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"TMVectorStore(...): {exc}")
    methods = [m for m in dir(TMVectorStore) if not m.startswith("_")]
    sys.exit("Could not open the vector store at " + path + "\n  " + "\n  ".join(errors) +
             f"\nTMVectorStore signature: {inspect.signature(TMVectorStore.__init__)}"
             f"\nTMVectorStore methods: {methods}\n"
             "Paste this message (or faiss_store.py) and I will adapt the loader.")


def load_test(path, limit=None):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows = [r for r in rows if (r.get("source") or "").strip() and (r.get("reference") or "").strip()]
    return rows[:limit] if limit else rows


# --------------------------------------------------------------------------- prompts / LLM
def build_prompts(src_lang, tgt_lang, source, examples):
    system = (f"You are a professional translator. Translate from {src_lang} into {tgt_lang}. "
              "Preserve the complete meaning, do not add or omit information, "
              "and return only the translated text.")
    if not examples:
        user = (f"Translate the following sentence from {src_lang} into {tgt_lang}. "
                f"Preserve the complete meaning and do not add or omit information.\n\n"
                f"Source:\n{source}")
        return system, user
    parts = [f"The source sentence should be translated from {src_lang} into {tgt_lang}.",
             "Use the earlier translations as a guide.", ""]
    for i, m in enumerate(examples, 1):
        parts += [f"Example {i}:", f"Source: {m.source_text}", f"Target: {m.target_text}", ""]
    parts += ["Source:", source]
    return system, "\n".join(parts)


class CachedLLM:
    def __init__(self, llm, path):
        self.llm, self.path, self.cache = llm, path, {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    rec = json.loads(line)
                    self.cache[rec["k"]] = rec["v"]
        self.fh = open(path, "a", encoding="utf-8")

    def generate(self, system, user):
        key = hashlib.sha256((self.llm.model_name + "\x00" + system + "\x00" + user).encode()).hexdigest()
        if key not in self.cache:
            out = self.llm.generate(system, user, max_new_tokens=SETTINGS.max_new_tokens,
                                    temperature=SETTINGS.temperature)
            self.cache[key] = out
            self.fh.write(json.dumps({"k": key, "v": out}, ensure_ascii=False) + "\n")
            self.fh.flush()
        return self.cache[key]


# --------------------------------------------------------------------------- metrics
def comet_score(comet, srcs, hyps, refs):
    data = [{"src": s, "mt": h, "ref": r} for s, h, r in zip(srcs, hyps, refs)]
    try:
        import torch
        gpus = 1 if torch.cuda.is_available() else 0
    except Exception:  # noqa: BLE001
        gpus = 0
    out = comet.predict(data, batch_size=16, gpus=gpus, progress_bar=False)
    scores = list(out.scores) if hasattr(out, "scores") else list(out[0])
    return float(statistics.mean(scores))


def corpus_metrics(srcs, hyps, refs, comet, tokenize):
    return {
        "bleu": sacrebleu.corpus_bleu(hyps, [refs], tokenize=tokenize).score,
        "chrf": sacrebleu.corpus_chrf(hyps, [refs]).score,
        "chrfpp": sacrebleu.corpus_chrf(hyps, [refs], word_order=2).score,
        "comet": comet_score(comet, srcs, hyps, refs),
    }


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", required=True)
    ap.add_argument("--src-lang", required=True, help='e.g. "English"')
    ap.add_argument("--tgt-lang", required=True, help='e.g. "Hindi"')
    ap.add_argument("--db", default=SETTINGS.db_path)
    ap.add_argument("--index", default=SETTINGS.faiss_index_path)
    ap.add_argument("--table", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--domain", default="general")
    ap.add_argument("--bleu-tokenize", default="13a")
    ap.add_argument("--rel-chrf", type=float, default=50.0,
                    help="an example counts as relevant if sentence chrF++(example target, reference) >= this")
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--cache", default="llm_cache.jsonl")
    args = ap.parse_args()

    tm = load_tm_records(args.db, args.table, args.src_lang, args.tgt_lang)
    store = load_vector_store(args.index)
    test = load_test(args.test, args.limit)
    print(f"TM units: {len(tm)} | test sentences: {len(test)}")

    norm = HybridRetriever.normalize
    tm_norm = [norm(r.get("source_text")) for r in tm]
    w_f = {"exact": 0.0, "fuzzy": 1.0, "semantic": 0.0, "domain": 0.0, "quality": 0.0}
    w_s = {"exact": 0.0, "fuzzy": 0.0, "semantic": 1.0, "domain": 0.0, "quality": 0.0}
    w_h = {"exact": SETTINGS.exact_weight, "fuzzy": SETTINGS.fuzzy_weight,
           "semantic": SETTINGS.semantic_weight, "domain": SETTINGS.domain_weight,
           "quality": SETTINGS.quality_weight}
    retr = {name: HybridRetriever(SETTINGS.embedding_model, w, store)
            for name, w in (("M2", w_f), ("M3", w_s), ("M4", w_h))}
    llm = CachedLLM(OllamaLLM(SETTINGS.llm_model), args.cache)
    min_score = SETTINGS.min_relevance_score
    kmax = max(K_VALUES)

    systems = ["M0", "M1", "M2", "M3", "M4"]
    hyp = {s: [] for s in systems}
    hyp_k = {k: [] for k in K_VALUES}
    srcs, refs, best_fuzzy = [], [], []
    rel_stats = {s: {"p5": [], "rr": [], "cov": []} for s in ("M2", "M3", "M4")}
    log = open("outputs.jsonl", "w", encoding="utf-8")
    t0 = time.time()

    for n, row in enumerate(test, 1):
        src, ref = row["source"].strip(), row["reference"].strip()
        domain = (row.get("domain") or args.domain).strip() or args.domain
        qn = norm(src)
        keep = [i for i, s in enumerate(tm_norm) if s != qn]  # exclude exact duplicates
        records = [tm[i] for i in keep]

        # M1: best fuzzy match, no threshold, returned directly
        choices = [tm_norm[i] for i in keep]
        top = process.extractOne(qn, choices, scorer=fuzz.ratio)
        m1_idx = top[2]
        hyp["M1"].append(records[m1_idx].get("target_text", ""))
        best_fuzzy.append(top[1] / 100.0)

        # M0
        s_sys, s_user = build_prompts(args.src_lang, args.tgt_lang, src, [])
        hyp["M0"].append(llm.generate(s_sys, s_user))

        retrieved = {}
        for name in ("M2", "M3"):
            ms = retr[name].retrieve(src, records, domain, top_k=5, min_score=min_score)
            retrieved[name] = [m for m in ms if m.trust != "untrusted"]
        ms = retr["M4"].retrieve(src, records, domain, top_k=kmax, min_score=min_score)
        ms = [m for m in ms if m.trust != "untrusted"]
        retrieved["M4"] = ms[:5]

        for name in ("M2", "M3", "M4"):
            exs = retrieved[name]
            sy, us = build_prompts(args.src_lang, args.tgt_lang, src, exs)  # empty -> M0 prompt
            hyp[name].append(llm.generate(sy, us))
            rel = [sacrebleu.sentence_chrf(m.target_text, [ref], word_order=2).score >= args.rel_chrf
                   for m in exs]
            rel_stats[name]["cov"].append(1.0 if exs else 0.0)
            rel_stats[name]["p5"].append(sum(rel[:5]) / 5.0)
            first = next((i + 1 for i, r in enumerate(rel) if r), None)
            rel_stats[name]["rr"].append(1.0 / first if first else 0.0)

        for k in K_VALUES:
            exs = ms[:k]
            if k == 5:
                hyp_k[k].append(hyp["M4"][-1])
                continue
            sy, us = build_prompts(args.src_lang, args.tgt_lang, src, exs)
            hyp_k[k].append(llm.generate(sy, us))

        srcs.append(src)
        refs.append(ref)
        log.write(json.dumps({"source": src, "reference": ref, "best_fuzzy": best_fuzzy[-1],
                              **{s: hyp[s][-1] for s in systems}}, ensure_ascii=False) + "\n")
        log.flush()
        if n % 10 == 0 or n == len(test):
            print(f"{n}/{len(test)}  ({time.time() - t0:.0f}s)")

    print("Scoring (COMET model loads here)...")
    from quality import _load_comet_model
    comet = _load_comet_model(COMET_MODEL)

    res = {"meta": {
        "date": str(date.today()), "src_lang": args.src_lang, "tgt_lang": args.tgt_lang,
        "n_test": len(test), "tm_size": len(tm), "sacrebleu_version": sacrebleu.__version__,
        "bleu_tokenize": args.bleu_tokenize, "comet_model": COMET_MODEL,
        "rel_chrf_threshold": args.rel_chrf, "embedding_model": SETTINGS.embedding_model,
        "llm_model": SETTINGS.llm_model, "top_k": SETTINGS.top_k, "min_score": min_score,
        "weights": w_h, "temperature": SETTINGS.temperature,
        "max_new_tokens": SETTINGS.max_new_tokens, "k_values": K_VALUES},
        "systems": {}, "retrieval": {}, "by_range": {}, "by_k": {}}

    for s in systems:
        res["systems"][s] = corpus_metrics(srcs, hyp[s], refs, comet, args.bleu_tokenize)
    for s, st in rel_stats.items():
        res["retrieval"][s] = {"p5": statistics.mean(st["p5"]), "mrr": statistics.mean(st["rr"]),
                               "coverage": 100.0 * statistics.mean(st["cov"])}
    for label, lo, hi in RANGES:
        idx = [i for i, b in enumerate(best_fuzzy) if lo <= b < hi]
        entry = {"n": len(idx)}
        for s in systems:
            entry[s] = (sacrebleu.corpus_bleu([hyp[s][i] for i in idx], [[refs[i] for i in idx]],
                                              tokenize=args.bleu_tokenize).score if idx else None)
        res["by_range"][label] = entry
    for k in K_VALUES:
        res["by_k"][str(k)] = (res["systems"]["M4"] if k == 5 else
                               corpus_metrics(srcs, hyp_k[k], refs, comet, args.bleu_tokenize))
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2)
    print(f"Wrote {args.out}. Next: python build_paper.py --results {args.out}")


if __name__ == "__main__":
    main()