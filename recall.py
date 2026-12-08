"""Retrieval recall check: is a reference declaration among the candidate groups (before judging)?"""
import json, sys, time, verdict
from search import Searcher

if __name__ == "__main__":
    REF = {"P1": "hiltonMilner", "P2": "erdosKoRado_star_unique", "P3": "labeledTrees|natCard_isTree|card_isTree", "P4": "chain_partition", "P5": "chromaticNumber_le_max_cliqueNum_maxDegree|chromaticNumber_eq_maxDegree_add_one_iff",
           "P6": "vinogradov_zero_free", "C1": "colorable_four", "C2": "maynard_infinite_primes_omitting", "C3": "cliqueRamsey_four_five_le", "C4": "tutte_isHamiltonian", "C5": "fox_neuwirth",
           "M1": "sum_four_squares", "M2": "quadratic_reciprocity", "M3": "aeval_self_charpoly", "M4": "wilsons_lemma|prime_iff_fac_equiv_neg_one", "F1": "exists_infinite_primes|infinite_setOf_prime|not_bddAbove_setOf_prime",
           "F2": "not_summable_natCast_inv|not_summable_one_div_natCast|tendsto_sum_range_one_div_nat_succ_atTop", "F3": "fermatLastTheoremFour|not_fermat_42", "F4": "chromaticNumber_top"}
    import re
    T = {t["id"]: t for t in json.load(open("testset.json"))}; S = Searcher()
    for i in (sys.argv[1:] or REF):
        t0 = time.time(); ex = verdict.expand(T[i]["claim"])
        qs = ex["queries"] + [T[i]["claim"]]
        pos = S.search(qs, ex["lean_names"], k=24); neg = S.search(ex["negation_queries"] or [ex["negation"]], k=8)
        names = [g["rep"]["fullname"] for g in pos] + [d["fullname"] for g in pos for d in g["dups"]]
        nn = [g["rep"]["fullname"] for g in neg]
        hit = [n for n in names if re.search(REF[i], n)]; nhit = [n for n in nn if re.search(REF[i], n)]
        rank = next((k for k, g in enumerate(pos) if re.search(REF[i], g["rep"]["fullname"])), None)
        print(f"{i}: pos_hit={bool(hit)} rank={rank} neg_hit={bool(nhit)} {(hit or nhit)[:2]} {time.time()-t0:.0f}s  q={ex['queries'][:1]}", flush=True)
