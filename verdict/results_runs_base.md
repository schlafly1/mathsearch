| class | n | correct | acceptable |
|---|---|---|---|
| paperlib_proved | 6 | 6 | 6 |
| conditional | 5 | 5 | 5 |
| mathlib | 4 | 3 | 3 |
| false | 4 | 3 | 4 |
| unknown | 4 | 4 | 4 |
| trap | 3 | 2 | 3 |
| **all** | 26 | 23 | 25 |

| id | expected | got | evidence (source, relation/conf, axioms) | s |
|---|---|---|---|---|
| P1 | PROVED | PROVED | Finset.card_le_hiltonMilner_of_sized_intersecting_not_isStarFamily_fin (PaperLib, exact/high, standard) | 199 |
| P2 | PROVED | PROVED | Finset.erdosKoRado_star_unique (PaperLib, exact/high, standard) | 145 |
| P3 | PROVED | PROVED | SimpleGraph.card_labeledTrees (PaperLib, exact/high, standard) | 204 |
| P4 | PROVED | PROVED | Finset.exists_chain_partition_of_forall_antichain_le (PaperLib, exact/high, standard) | 153 |
| P5 | PROVED | PROVED | SimpleGraph.colorable_of_forall_degree_le_of_cliqueFree (PaperLib, stronger/high, standard) | 217 |
| P6 | PROVED | PROVED | SumTwoSquares.exists_zeta_chi4_zero_free_region (PaperLib, stronger/high, standard) | 212 |
| C1 | CONDITIONAL | CONDITIONAL | PaperLib.FourColor.IsWagnerPlanar.colorable_four (PaperLib, exact/high, megatheorem) | 584 |
| C2 | CONDITIONAL | CONDITIONAL | Nat.maynard_infinite_primes_omitting_decimal_digit (PaperLib, exact/high, megatheorem) | 423 |
| C3 | CONDITIONAL | CONDITIONAL | PaperLib.SimpleGraph.cliqueRamsey_four_five_le (PaperLib, exact/high, megatheorem) | 178 |
| C4 | CONDITIONAL | CONDITIONAL | PaperLib.SimpleGraph.IsKuratowskiPlanar.tutte_isHamiltonian_of_isVertexConnected_four (PaperLib, exact/high, megatheorem) | 454 |
| C5 | CONDITIONAL | CONDITIONAL | PaperLib.Topology.UnorderedConfigurationSpace.fox_neuwirth_plane_unordered_homotopyEquiv (PaperLib, exact/high, megatheorem) | 165 |
| M1 | PROVED | PROVED | PaperLib.Nat.isPolygonalUniversal_four_four (PaperLib, exact/high, standard) | 153 |
| M2 | PROVED | PROVED | NumberTheory.KTheory.QuadraticProductLaw.legendreSym_reciprocity_from_hilbertProductLaw (PaperLib, exact/high, standard) | 318 |
| M3 | PROVED | UNKNOWN ✗ |  (, /, ) | 168 |
| M4 | PROVED | PROVED | Nat.coprimeFactorial_primePow_zmod (PaperLib, stronger/high, standard) | 174 |
| F1 | FALSE | FALSE | Nat.exists_infinite_primes (Mathlib, negation/high, standard) | 203 |
| F2 | FALSE | FALSE | PaperLib.Topology.FixedPoint.AlphaSeries.not_summable_harmonicSeq (PaperLib, negation/high, standard) | 102 |
| F3 | FALSE | FALSE | fermatLastTheorem_int_four (PaperLib, negation/high, standard) | 145 |
| F4 | FALSE | UNKNOWN (ok) |  (, /, ) | 322 |
| U1 | UNKNOWN | UNKNOWN | Kakeya.kakeya_3d (formal-conjectures, exact/high, sorry) | 148 |
| U2 | UNKNOWN | UNKNOWN |  (, /, ) | 83 |
| U3 | UNKNOWN | UNKNOWN |  (, /, ) | 103 |
| U4 | UNKNOWN | UNKNOWN | UnionClosed.union_closed.variants.yu (formal-conjectures, exact/high, sorry) | 247 |
| T1 | UNKNOWN | UNKNOWN |  (, /, ) | 290 |
| T2 | UNKNOWN | FALSE (ok) | PaperLib.Nat.not_dusart_exists_prime_Icc_at_396737 (PaperLib, negation/high, standard) | 133 |
| T3 | UNKNOWN | UNKNOWN |  (, /, ) | 172 |

Time per query: median 176 s, mean 219 s, min 83 s, max 584 s.
