# Combined test results (run 2, with run 3 replacing F1 F2 F4)

| class | n | correct | acceptable |
|---|---|---|---|
| paperlib_proved | 6 | 6 | 6 |
| conditional | 5 | 5 | 5 |
| mathlib | 4 | 4 | 4 |
| false | 4 | 3 | 4 |
| unknown | 4 | 4 | 4 |
| trap | 3 | 3 | 3 |
| **all** | 26 | 25 | 26 |

| id | expected | got | evidence (source, relation/conf, axioms) | s |
|---|---|---|---|---|
| P1 | PROVED | PROVED | Finset.card_le_hiltonMilner_of_sized_intersecting_not_isStarFamily_fin (PaperLib, exact/high, standard) | 127 |
| P2 | PROVED | PROVED | Finset.erdosKoRado_star_unique_univ (PaperLib, exact/high, standard) | 117 |
| P3 | PROVED | PROVED | SimpleGraph.card_labeledTrees (PaperLib, exact/high, standard) | 136 |
| P4 | PROVED | PROVED | Finset.exists_chain_partition_of_forall_antichain_le (PaperLib, exact/high, standard) | 233 |
| P5 | PROVED | PROVED | SimpleGraph.Connected.hasListColoring_of_maxDegree (PaperLib, stronger/high, standard) | 818 |
| P6 | PROVED | PROVED | RiemannZeta.exists_vinogradov_zero_free_region (PaperLib, exact/high, standard) | 227 |
| C1 | CONDITIONAL | CONDITIONAL | PaperLib.FourColor.IsWagnerPlanar.colorable_four (PaperLib, exact/high, megatheorem) | 545 |
| C2 | CONDITIONAL | CONDITIONAL | Nat.maynard_infinite_primes_omitting_decimal_digit (PaperLib, exact/high, megatheorem) | 250 |
| C3 | CONDITIONAL | CONDITIONAL | PaperLib.SimpleGraph.cliqueRamsey_four_five_le (PaperLib, exact/high, megatheorem) | 516 |
| C4 | CONDITIONAL | CONDITIONAL | PaperLib.SimpleGraph.IsKuratowskiPlanar.tutte_isHamiltonian_of_isVertexConnected_four (PaperLib, exact/high, megatheorem) | 233 |
| C5 | CONDITIONAL | CONDITIONAL | PaperLib.Topology.UnorderedConfigurationSpace.fox_neuwirth_plane_unordered_homotopyEquiv (PaperLib, exact/high, megatheorem) | 1298 |
| M1 | PROVED | PROVED | Nat.sum_four_squares (Mathlib, exact/high, standard) | 120 |
| M2 | PROVED | PROVED | NumberTheory.KTheory.QuadraticProductLaw.legendreSym_reciprocity_from_hilbertProductLaw (PaperLib, exact/high, standard) | 270 |
| M3 | PROVED | PROVED | Matrix.aeval_self_charpoly (Mathlib, exact/high, standard) | 360 |
| M4 | PROVED | PROVED | PaperLib.FactorialRatio.factorial_mul_div_zmod_eq_one (PaperLib, stronger/high, standard) | 211 |
| F1 | FALSE | FALSE | Nat.HasPosPrimeDensity.infinite (PaperLib, negation/high, standard) | 244 |
| F2 | FALSE | FALSE | TauCeti.not_LSeriesConverges_one_one (PaperLib, negation/high, standard) | 707 |
| F3 | FALSE | FALSE | not_fermat_42 (Mathlib, negation/high, standard) | 278 |
| F4 | FALSE | UNKNOWN (ok) |  (, /, ) | 418 |
| U1 | UNKNOWN | UNKNOWN | Kakeya.kakeya_3d (formal-conjectures, exact/high, sorry) | 538 |
| U2 | UNKNOWN | UNKNOWN |  (, /, ) | 234 |
| U3 | UNKNOWN | UNKNOWN |  (, /, ) | 87 |
| U4 | UNKNOWN | UNKNOWN | UnionClosed.union_closed.variants.yu (formal-conjectures, stronger/high, sorry) | 264 |
| T1 | UNKNOWN | UNKNOWN |  (, /, ) | 646 |
| T2 | UNKNOWN | UNKNOWN |  (, /, ) | 258 |
| T3 | UNKNOWN | UNKNOWN |  (, /, ) | 331 |

Time per query: median 261 s, mean 364 s, min 87 s, max 1298 s.
