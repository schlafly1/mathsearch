| class | n | correct before | correct after | acceptable before | acceptable after |
|---|---|---|---|---|---|
| paperlib_proved | 6 | 6 | 6 | 6 | 6 |
| conditional | 5 | 5 | 5 | 5 | 5 |
| mathlib | 4 | 3 | 4 | 3 | 4 |
| false | 4 | 3 | 3 | 4 | 4 |
| unknown | 4 | 4 | 4 | 4 | 4 |
| trap | 3 | 2 | 2 | 3 | 3 |
| all | 26 | 23 | 24 | 25 | 26 |

| id | expected | judge only | with --formalize | formal result | candidates (fidelity) | formal proofs | s judge | s formalize |
|---|---|---|---|---|---|---|---|---|
| P1 | PROVED | PROVED | PROVED | - | 2 (m,m) | - | 199 | 884 |
| P2 | PROVED | PROVED | PROVED | - | 3 (m,m,m) | - | 145 | 329 |
| P3 | PROVED | PROVED | PROVED | - | 2 (m,m) | - | 204 | 312 |
| P4 | PROVED | PROVED | PROVED | - | 0 () | - | 153 | 261 |
| P5 | PROVED | PROVED | PROVED | - | 0 () | - | 217 | 103 |
| P6 | PROVED | PROVED | PROVED | - | 3 (m,m,m) | - | 212 | 174 |
| C1 | CONDITIONAL | CONDITIONAL | CONDITIONAL | - | 0 () | - | 584 | 119 |
| C2 | CONDITIONAL | CONDITIONAL | CONDITIONAL | CONDITIONAL | 3 (m,m,m) | sta:closer(Nat.maynard_infinite_primes_omitting_decimal_digit)/megatheorem; sta:closer(Nat.infinite_primes_notMem_digits_ten)/megatheorem; sta:closer(Nat.exists_prime_gt_notMem_digits_ten)/megatheorem | 423 | 620 |
| C3 | CONDITIONAL | CONDITIONAL | CONDITIONAL | - | 2 (m,m) | - | 178 | 504 |
| C4 | CONDITIONAL | CONDITIONAL | CONDITIONAL | - | 0 () | - | 454 | 274 |
| C5 | CONDITIONAL | CONDITIONAL | CONDITIONAL | - | 0 () | - | 165 | 62 |
| M1 | PROVED | PROVED | PROVED | - | 3 (m,m,m) | - | 153 | 274 |
| M2 | PROVED | PROVED | PROVED | - | 1 (m) | - | 318 | 357 |
| M3 | PROVED | UNKNOWN ✗ | PROVED | PROVED | 3 (m,m,m) | sta:exact?/standard | 168 | 188 |
| M4 | PROVED | PROVED | PROVED | - | 2 (m,m) | - | 174 | 152 |
| F1 | FALSE | FALSE | FALSE | - | 3 (m,m,m) | - | 203 | 110 |
| F2 | FALSE | FALSE | FALSE | FALSE | 2 (m,m) | neg:closer(PaperLib.Topology.FixedPoint.AlphaSeries.not_summable_harmonicSeq)/standard | 102 | 284 |
| F3 | FALSE | FALSE | FALSE | - | 3 (m,m,m) | - | 145 | 239 |
| F4 | FALSE | UNKNOWN (ok) | UNKNOWN (ok) | - | 3 (m,m,m) | - | 322 | 515 |
| U1 | UNKNOWN | UNKNOWN | UNKNOWN | - | 0 () | - | 148 | 131 |
| U2 | UNKNOWN | UNKNOWN | UNKNOWN | - | 0 () | - | 83 | 142 |
| U3 | UNKNOWN | UNKNOWN | UNKNOWN | - | 0 () | - | 103 | 377 |
| U4 | UNKNOWN | UNKNOWN | UNKNOWN | - | 1 (m) | - | 247 | 1313 |
| T1 | UNKNOWN | UNKNOWN | UNKNOWN | - | 3 (m,m,m) | - | 290 | 908 |
| T2 | UNKNOWN | FALSE (ok) | FALSE (ok) | - | 3 (m,m,m) | - | 133 | 791 |
| T3 | UNKNOWN | UNKNOWN | UNKNOWN | - | 3 (m,m,m) | - | 172 | 1078 |

Translation: 18/26 claims got at least one elaborating candidate; 16/26 got at least one candidate whose back-translation was judged a match; 42/45 candidates judged match.
- formalize translate: median 102 s, mean 139 s, max 478 s
- formalize fidelity: median 55 s, mean 109 s, max 633 s
- formalize type_search: median 38 s, mean 49 s, max 203 s
- formalize prove: median 0 s, mean 107 s, max 690 s
- formalize total: median 279 s, mean 404 s, max 1313 s
- judge only: median 176 s/claim; judge + formalize: median 477 s/claim (mean 623 s)
