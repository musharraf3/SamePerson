# SamePerson

**A patient matcher makes two different mistakes. Reporting one number hides which one you chose.**

Weekend Builds in Healthcare AI · #9

---

## The two mistakes

Every master patient index decides, thousands of times a day, whether two
records are the same person. It gets this wrong in two directions, and they are
not the same kind of wrong.

**Over-merge.** Two people become one chart. Someone can be handed another
person's allergy list, medication history, or diagnosis. Active harm, and hard
to unpick once downstream systems have copied the merged record.

**Under-merge.** One person stays two charts. Fragmented history, repeated
imaging, an interaction nobody sees because half the record is elsewhere.
Passive harm, far more common, and largely invisible, because nothing on screen
looks wrong.

Accuracy and F1 do not encode the relative clinical consequences of a false
match and a missed match. Accuracy weights each error equally; F1 is not
mathematically equivalent to minimizing equal pair-error cost.

So this repo reports both error counts in record pairs at every threshold,
plus the band proposed for human review. The harm ratio is a stated trade-off
for the benchmark, not a clinical recommendation.

## The data is not mine

Everything below runs on **FEBRL**, the Freely Extensible Biomedical Record
Linkage benchmark — the standard public test set for record linkage. The records
are built from real name, surname and address frequency tables. The duplicates
are corrupted using an error model derived from published studies of real data
entry mistakes. Ground truth is carried in the record id, so every pair is
already adjudicated.

None of that was decided by me, which is the point. You can make your own test
data agree with you.

| dataset | records | people | true pairs |
|---|---:|---:|---:|
| febrl1 | 1,000 | 500 | 500 |
| febrl2 | 5,000 | 4,000 | 1,934 |
| febrl3 | 5,000 | 2,000 | 6,538 |

A generated population also runs, as a **control** rather than as evidence: it
exists so a matcher that failed everything would be visibly different from one
that discriminates.

```bash
python scripts/fetch_data.py     # ~2 MB from PyPI, no account, no DUA
```

## The result I did not expect

Three designs over the same files. Only the design changes.

| arm | design |
|---|---|
| **A** | single blocking key, exact-match comparators |
| **B** | single blocking key, domain comparators |
| **C** | multi-key blocking, domain comparators |

Under-merges at a stated harm ratio of 1 over-merge to 50 under-merges:

| dataset | A | B | C |
|---|---:|---:|---:|
| febrl1 | 173 | 165 | **3** |
| febrl2 | 771 | 705 | **115** |
| febrl3 | 2,753 | 2,537 | **265** |
| control | 232 | 217 | **97** |

I built the comparators first, because that is the interesting part: nicknames,
compound surnames, transposed birth dates, a national identifier weighted
asymmetrically. Then I measured what they were worth.

**A to B is all of that comparator work. On febrl3 it moved under-merges by 7.8%.**

**B to C changed only which pairs are compared at all. It moved them by 89.6%.**

The reason is the ceiling:

| dataset | blocking recall, single key | multi-key | true pairs never scored |
|---|---:|---:|---:|
| febrl1 | 0.670 | 0.998 | 165 (**33.0%**) |
| febrl2 | 0.636 | 0.992 | 704 (**36.4%**) |
| febrl3 | 0.614 | 0.993 | 2,526 (**38.6%**) |

Under a single blocking key — surname prefix plus birth year, the common design
— **a third of genuinely-same-person pairs are never scored at all.** No
threshold recovers them. No comparator improvement touches them. They were
discarded before the matcher ran.

Most published match rates are quoted after candidate generation without saying
so. This repo measures that first, and adds the losses to the under-merge count,
because a pair you never compared is still a pair you got wrong.

## The threshold is a harm allocation

Same matcher, same file, febrl3 arm C. Only the declared trade-off changes.

| harm ratio | threshold | over-merge | under-merge |
|---|---:|---:|---:|
| 1 : 1 *(equal pair-error cost)* | 0.62 | **10** | 143 |
| 1 : 10 | 0.64 | 2 | 221 |
| 1 : 50 | 0.66 | 0 | 265 |
| 1 : 100 | 0.66 | 0 | 265 |

Equal pair-error cost selects 10 wrongly matched record pairs and 143 missed
pairs, compared with zero observed wrong pairs and 265 missed pairs at 1 : 50.
The 122-pair difference is not a count of patients; transitive chart effects
are reported separately below. Neither ratio establishes a clinically safe
threshold.

`--harm-ratio` makes it an argument. Whatever you set it to, it is written down,
versioned, and arguable by someone who does not write code.

## The same file, read as two countries

FEBRL ships a `soc_sec_id` column: a synthetic, social-security-style national
identifier. It is not any country's health identifier, so read it as *a strong
shared identifier is available*, not as a claim about Australia.

US patient matching across organisations usually has no such field, and that is
a decision rather than an accident. HIPAA ordered HHS to adopt a unique health
identifier in 1996. A rider first attached to the FY1999 Labor–HHS
appropriations act — Section 510 — barred any federal funding to do so, and it
has been carried forward in every Labor–HHS bill since. Appropriators dropped it
once, for FY2021, and it was restored. AHIMA, MGMA, HIMSS and the Patient ID Now
coalition were still campaigning for repeal in 2025. I could not verify the
FY2026 text either way, so treat "still in force" as accurate through 2025 and
unconfirmed after.

`load_febrl("febrl3", drop_identifier=True)` blanks the field and changes nothing
else. Arm C, both runs:

| | blocking recall | over-merge at 1:1 | under-merge at 1:50 |
|---|---:|---:|---:|
| with identifier | 0.993 | 10 | 265 |
| **without** | 0.939 | **32** | **824** |

Removing one column triples the under-merges and triples the over-merges.

**This repo takes no position on whether the United States should have a national
patient identifier.** The objections are substantive — a single lifelong
identifier linked to a full medical history is a concentrated breach target and a
durable surveillance key, and opponents from Ron Paul in 1998 to Rand Paul more
recently have made that case in those terms. Cost estimates for building one have
ranged from roughly $1.5bn to $11bn. Those are real arguments and they are not
mine to adjudicate.

What is measurable is the cost of *not* having one, and that number belongs
inside the argument rather than outside it. The table above is one estimate of it
on one benchmark.

## What the threshold does once charts merge

Every error-count table above counts record pairs, which is how matchers are usually scored. A
master patient index does not stop at pairs: if A matches B and B matches C,
all three become one chart, whether or not A and C would ever have matched on
their own. `sameperson/cluster.py` applies the decisions that way (union-find
over every pair at or above the threshold) and counts the errors in the merged
charts. Arm C, the same thresholds as above:

| dataset | harm ratio | threshold | wrong links (pairs) | wrong pairs after closure | missed links (pairs) | split pairs after closure | charts holding 2+ people | distinct people in them |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| febrl2 | 1 : 1 | 0.62 | 28 | **45** | 34 | 13 | 23 | **46** |
| febrl3 | 1 : 1 | 0.62 | 10 | **37** | 143 | 53 | 3 | **7** |
| febrl3 | 1 : 50 | 0.66 | 0 | 0 | 265 | **131** | 0 | 0 |
| febrl3, no identifier | 1 : 1 | 0.64 | 32 | **96** | 613 | 454 | 9 | **19** |

Merging moves both errors, in opposite directions. One wrong link pulls the
other person's whole record set into the chart, so on febrl3 the symmetric
threshold's 10 wrong pairs become 37 wrongly joined record pairs, across 3
charts involving 7 distinct labelled people. This is simulated exposure, not observed harm. And
chains join records of the same person that were never compared, including
pairs blocking discarded, so at 1 : 50 the 265 split pairs are 131 once charts
merge. Where the 1 : 1 pairwise false-positive count is nonzero on these FEBRL
runs, closure amplifies it 1.6 to 3.7 times; for febrl2/febrl3/febrl3_no_id at
1 : 50, missed pair counts run 1.4 to 2 times the split-pair counts after closure.
A person appearing in multiple mixed charts is counted once in the distinct
people column.

Chosen on merged charts instead of pairs, the 1 : 10 operating point on febrl3
moves from 0.64 to 0.66. Both sets of operating points are in
`results/results.json` (`merged_charts_at_operating_points`,
`merged_chart_operating_points`), and the command line prints the merged-chart
counts under the pair counts.

## The guard that stops over-merges, and what it costs

A production master patient index usually adds a guard to plain closure: it will
not join two charts that already disagree on an identifier, and sends the link to
review instead. `guarded_merge` in `sameperson/cluster.py` models that guard
(links applied from the highest score down; equally scored connected components
with conflicting known identifiers are held together for review, not decided
by input order; a blank identifier alone never blocks), and
`python evals/guards.py` runs it against the merged-chart table above:

| dataset | threshold | wrong pairs, plain | wrong pairs, guarded | split pairs, plain | split pairs, guarded | links refused | refused that were one person |
|---|---:|---:|---:|---:|---:|---:|---:|
| febrl2 | 0.62 | 45 | 0 | 13 | 249 | 252 | 224 |
| febrl3 | 0.62 | 37 | 0 | 53 | 966 | 875 | 865 |
| febrl3 | 0.66 | 0 | 0 | 131 | 1,006 | 820 | 820 |
| febrl3_no_id | 0.64 | 96 | 96 | 454 | 454 | 0 | 0 |

On these benchmark runs, the guard removes every over-merge where an identifier is on file. It is not a guarantee: equal or missing identifiers may still link distinct people. On febrl3
it pays for 37 wrongly joined pairs with 913 more split pairs, because FEBRL
corrupts the identifier in many duplicates (894 of them on febrl3, from the table
below), and a typo in one copy looks exactly like two different people. Of the
875 links it refused, 865 were the same person: on this benchmark the guard is
mostly a review queue of correct merges. How well it works depends on how clean
the identifier is, which this benchmark sets heavier than a real MPI would.

With no identifier, the US case, the guard has nothing to compare and changes
nothing: the 96 wrong pairs stay. The protection it gives is another thing a
shared identifier buys.

## Who the failures land on

Miss rate at 0.80, febrl3 arm C, grouped by what actually differs between the
duplicate and its original. These labels are derived by diffing the records, not
declared by me:

| what differs | miss rate | |
|---|---:|---|
| date of birth changed | **0.789** | 445 / 564 |
| postcode changed | 0.271 | 421 / 1,551 |
| given name changed | 0.257 | 664 / 2,588 |
| identifier changed | 0.249 | 223 / 894 |
| surname changed | 0.241 | 671 / 2,784 |
| address changed | 0.154 | 614 / 3,977 |

Matching does not fail at random. It fails on records that changed, and records
change most for people who move, marry, or are registered by someone who spelled
it differently. Under a single blocking key those same surname changes are not
merely hard, they are unreachable.

## The band where it should not decide

Scores between 0.72 and 0.88 hold 1,438 pairs on febrl3.

**All 1,438 are genuinely the same person. None are false pairs.** On this
dataset the band is not capturing ambiguity, it is capturing recall the
threshold would otherwise throw away — so routing it to a human is real work
recovered, but the band is not doing the job I designed it for. That is a
finding against my own design and it stays in.

## Use it on your own data

```bash
pip install "git+https://github.com/musharraf3/SamePerson.git"

sameperson --csv records.csv --harm-ratio 50 --band 0.72 0.88
sameperson --fhir bundle.json --blocking multi
```

SamePerson is not on PyPI yet, so it installs straight from this repository.
It has no runtime dependencies and needs Python 3.10 or newer.

CSV columns are auto-detected, including Synthea's `patients.csv` spellings.

Over- and under-merges require complete person-level adjudication for every
record, not just some known duplicate pairs. If a CSV has such a column, name
it with `--truth COLUMN` (`person_id`, `PERSON_ID` and `truth_id` are found
without it). Blank labels or no truth column suppress error counts and the
operating point; the report shows only proposed link counts and review-band
volume. Fully labelled singleton populations are valid: their blocking recall
is undefined, not zero. The supplied labels are assumed to be adjudicated; the
tool cannot validate them.

The FHIR reader does one thing worth knowing about: `Patient.name` is a list, and
a previous name is often still present with `use="old"`. That is precisely what a
matcher needs when a surname has changed, and precisely what a flattened CSV
export of the same bundle drops. `from_fhir_bundle` emits one record per name
variant under the same person id, so someone who married stays reachable under
both. Relative `Patient/<id>` links to another patient in the same bundle preserve
source-declared positive relationships. Neither a link nor multiple name
variants establishes that unlinked resources represent different people.
For that reason FHIR CLI reports are volume-only; export a separately
adjudicated CSV for error rates.

## Linking two systems, not deduplicating one

Everything above matches one file against itself. Two organisations linking
their records is a different job: each side is already deduplicated, only
cross-file pairs are questions, and a one-to-one rule becomes available (a
record in A links to at most one record in B). FEBRL dataset 4 is that case:
5,000 originals in one file and one corrupted copy of each in the other.

On that file the one-to-one rule looks like it solves the problem. Multi-key
blocking, harm ratio 1 : 50; over/under-merge counts are wrong/missed
record pairs, not distinct people:

| files | links | threshold | over-merge | under-merge |
|---|---|---:|---:|---:|
| every person in both | all links | 0.72 | 0 | 173 |
| every person in both | **one-to-one** | 0.30 | **0** | **11** |
| 50% union overlap | one-to-one | 0.68 | 0 | 45 |
| 20% union overlap | one-to-one | 0.70 | 0 | 27 |

The catch is in the first one-to-one row. On this fully overlapping synthetic
benchmark every record has a true partner and the best threshold is at the
bottom of the tested grid. Greedy one-to-one assignment is not guaranteed to
select that true partner. At 50% union overlap, carrying this 0.30 threshold
makes **138 wrong links**; at 20% union overlap, **324**. With the national identifier
removed the counts are 148 and 335.

So a threshold tuned on a fully overlapping benchmark is not safe to carry over,
and the one-to-one rule's benefit shrinks as overlap falls: at 20% union overlap it
is the same operating point as linking without it. The partial-overlap files are
FEBRL4 with people removed (`partial_overlap` in `sameperson/linkage.py`), not a
second benchmark. Here the 50% and 20% labels denote intersection as a share
of the union (Jaccard overlap): 2,500 shared of 5,000 total with 3,750 records
in each retained file, and 1,000 shared of 5,000 total with 3,000 records in
each retained file. Relative to either retained file the corresponding shares
are 66.7% and 33.3%. These are not half/fifth coverage of each file.
Cross-file candidate scoring permits equal local IDs in different systems,
but each file must have unique nonempty record IDs. Error rates require
complete labels on both sides; no shared true pairs makes blocking recall N/A.

```bash
python evals/linkage.py          # ~3s, writes results/linkage.json
```

## Run the study

```bash
git clone https://github.com/musharraf3/SamePerson && cd SamePerson
pip install -e . pytest          # Python 3.10+, no runtime dependencies
python scripts/fetch_data.py     # once
python evals/run.py              # ~4s
python evals/guards.py           # ~3s, the identifier-guard table
python -m pytest tests/ -q       # 71 tests; 8 need the fetched data
```

`results/results.json` holds every number above.

## Limits

**FEBRL is Australian.** Name and address frequency tables, postcode structure
and the presence of a national identifier all reflect that. The failure *modes*
transfer; the exact rates should not be read as US rates.

**FEBRL corruption is heavier than a real MPI's.** febrl3 gives up to six
duplicates per person with several corrupted fields each. That is a stress test,
not a population estimate.

**Merging is plain transitive closure.** The merged-chart counts above link
everything at or above the threshold, which is the simplest way an MPI applies
decisions and the one where one bad link does the most damage. Production
systems often add guards (no merge when two records in the same chart disagree
on an identifier, review when a chart grows past a size). The identifier guard
is measured in its own section above; the size guard is not modelled, so read
the merged-chart over-merges as the case without it.

**The field weights are mine.** Arrived at by judgement, not trained on labelled
pairs. HL7's Identity Matching IG supplies the field set and the idea of graded
confidence, not these numbers. Blocks larger than 200 records are dropped, and
that cost is counted in the blocking report rather than hidden.

**Four things I got wrong, all in the history.** I built the comparators before
measuring blocking, which is how a 38% loss surprised me at all — the expensive
work was downstream of the cheap one. I first counted blocking losses separately
from under-merges, which flattered every arm. I originally treated a missing
field as disagreement, which penalised exactly the records with the least data. And
I built the whole thing on a population I generated myself before running it on a
benchmark somebody else built; the single-key loss came out at 21% on my data and
33–39% on theirs, which is the difference between a demonstration and a result.

**Tested locally since Dec 22.** GitHub-hosted checks stopped starting on this account on Dec 22, 2026, because of a billing block, so changes merged since then were tested locally, on Python 3.13 only, and not on the 3.10 and 3.12 the workflow lists. On the final tree, all 71 tests
pass with the FEBRL data fetched, and `evals/run.py`, `evals/linkage.py` and
`evals/guards.py` reproduce the committed results (only the recorded runtime differs).

## Data and sources

- **FEBRL** benchmark datasets (Australian National University), redistributed in
  the [`recordlinkage`](https://pypi.org/project/recordlinkage/) package under
  its BSD licence · [Febrl project](https://sourceforge.net/projects/febrl/)
- HL7 **Interoperable Digital Identity and Patient Matching** IG (FAST) v2.0.0 ·
  [build.fhir.org](https://build.fhir.org/ig/HL7/fhir-identity-matching-ig/patient-matching.html)
- FHIR R4 **Patient** resource and the `$match` operation ·
  [hl7.org](https://www.hl7.org/fhir/patient-operation-match.html)
- **Patient Identification SAFER Guide**, updated 2024; Weatherford & Adelman,
  *JAMIA Open*, 6 January 2026 — recommends organisational monitoring of
  identification errors and specifies no thresholds, which is the gap this repo
  points at ·
  [academic.oup.com](https://academic.oup.com/jamiaopen/article/9/1/ooaf160/8415654)
- **Section 510**, Labor–HHS appropriations rider, in force since FY1999 ·
  background from [AHIMA](https://www.ahima.org/advocacy/take-action/take-action-forms/take-action-repeal-section-510-labor-hhs-appropriations-bill-and-support-patient-identification/)
  and [Patient ID Now](https://www.healthcareitnews.com/news/patient-id-now-frustrated-section-510-remaining-labor-hhs-appropriations)

All data is synthetic. No patient information of any kind is in this repository,
and none was used.

## License

MIT. This is a personal project. It is not affiliated with, endorsed by, or
representing any employer.
