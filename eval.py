#!/usr/bin/env python3
"""Tiny hand-made relevance check: (query, substring(s) of an acceptable result name/title). Reports hit@5 / MRR per mode."""
import sys, search
GOLD = [
 ("infinitely many primes", ["exists_infinite_primes"]),
 ("Wilson's theorem factorial modulo prime", ["prime_iff_fac_equiv_neg_one", "wilsons_lemma"]),
 ("Fermat's theorem on sums of two squares for primes", ["Prime.sq_add_sq"]),
 ("characterization of integers that are sums of two squares", ["eq_sq_add_sq_iff"]),
 ("Hall's marriage theorem", ["all_card_le_biUnion_card_iff_exists_injective", "Hall"]),
 ("pigeonhole principle", ["pigeonhole", "exists_lt_card_fiber", "exists_card_fiber_lt"]),
 ("a tree has a unique path between any two vertices", ["existsUnique_path", "path_unique"]),
 ("clique number bounded by chromatic number", ["cliqueNum_le_chromaticNumber", "card_le_chromaticNumber"]),
 ("Vandermonde identity", ["add_choose_eq"]),
 ("Euler totient is multiplicative on coprime numbers", ["totient_mul"]),
 ("Fermat's last theorem n=4", ["fermatLastTheoremFour"]),
 ("Lucas-Lehmer primality test for Mersenne numbers", ["lucas_lehmer_sufficiency", "lucas_lehmer_necessity", "LucasLehmerTest"]),
 ("Stirling's approximation", ["factorial_isEquivalent_stirling", "le_factorial_stirling"]),
 ("zero-sum subsequence of length n among 2n-1 integers", ["erdos_ginzburg_ziv"]),
 ("Cauchy-Davenport inequality for sumsets", ["cauchy_davenport"]),
 ("Bertrand's postulate prime between n and 2n", ["bertrand", "exists_prime_lt_and_le_two_mul"]),
 ("Catalan numbers recursion", ["catalan_succ"]),
 ("number of ways to arrange without fixed points", ["derangement", "card_derangements"]),
 ("Pell equation solutions", ["Pell"]),
 ("Schnirelmann density of a set of naturals", ["schnirelmannDensity"]),
 ("Kleitman theorem on union-closed or intersecting families", ["Kleitman", "kleitman"]),
 ("Ruzsa-Szemeredi triangle removal consequences", ["RuzsaSzemeredi", "Ruzsa", "triangle"]),
 # harder paraphrases that avoid the declaration's own vocabulary
 ("if a map sends a bigger finite set into a smaller one, two elements collide", ["exists_ne_map_eq_of_card_lt", "pigeonhole", "exists_lt_card_fiber", "card_lt"]),
 ("product of the first n-1 integers is congruent to minus one mod n iff n is prime", ["prime_iff_fac_equiv_neg_one"]),
 ("sum of binomial coefficients in a row equals a power of two", ["sum_range_choose"]),
 ("minus one is a square modulo p exactly when p is 1 mod 4", ["neg_one", "sq_add_sq", "exists_sq_eq_neg_one"]),
 ("every natural number is a sum of four squares", ["sum_four_squares", "Lagrange"]),
 ("Fibonacci sequence recurrence and closed form", ["fib"]),
 ("graph that contains no cycle", ["IsAcyclic", "isAcyclic"]),
 ("no integer solutions to x^4 + y^4 = z^2", ["fermatLastTheoremFour", "not_fermat_42", "Fermat42"]),
 ("Nim-like partition shape of a natural number as rows of boxes", ["YoungDiagram"]),
 ("Ramsey-type result: finite sums of an infinite sequence in a colouring", ["Hindman"]),
]
def ok(d, subs):
    s = (d["name"] + " " + d["title"]).lower()
    return any(x.lower() in s for x in subs)
if __name__ == "__main__":
    verbose = "-v" in sys.argv
    for mode in ("keyword", "semantic", "hybrid"):
        h5 = mrr = 0
        for q, subs in GOLD:
            r = search.run(q, mode, 10)
            rank = next((i + 1 for i, d in enumerate(r) if ok(d, subs)), None)
            h5 += bool(rank and rank <= 5); mrr += 1 / rank if rank else 0
            if verbose and mode == "hybrid": print(f"  rank {rank}: {q}")
        print(f"{mode:9} hit@5 {h5}/{len(GOLD)}  MRR {mrr/len(GOLD):.3f}")
