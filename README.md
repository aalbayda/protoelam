# Proto-Elamite number-system experiment (Half A)

Can a language model, given only scrambled accounting tablets and a Python sandbox, work out what the
number signs are worth? And does it reason from the tablets or recall the literature? The brief is in
`instructions.md`.

## How to run

Needs Python 3.11+, `requests`, `git` and Docker.

```
python3.11 fetch_data.py                        # corpus -> data/raw/ (pinned commit)
python3.11 prepare.py                           # clean, select, rewrite, split, scramble -> data/runs/<seed>/<condition>/
python3.11 score.py                             # baseline rows, results/results.csv, summary table
python3.11 sandbox.py                           # sandbox checks: offline, API key hidden, files persist
python3.11 run.py --mock --seeds 1              # dry run with a scripted model, no API call

export OPENROUTER_API_KEY=...                    # or put it in .env (gitignored)
python3.11 run.py --condition real rewritten    # Level 1: both conditions, seed 1
python3.11 run.py --level 2                     # Level 2: full corpus, real condition, seed 1
```

`run.py` flags: `--model` (default `deepseek/deepseek-v4.1-flash`), `--level`, `--condition`, `--seeds`,
`--max-cost` (20 dollars per run), `--max-tool-calls` (optional, off by default), `--unsafe-local`, `--mock`. It rescores everything
at the end, so `results/results.csv` is always rebuilt from the transcripts plus the baseline.

Each run writes `results/transcripts/<run_id>.jsonl` (header, memory probe, one line per model turn and per
tool result, final line) and a readable `<run_id>.md`. The transcripts of every scored run are committed.

## Checks before a paid run

| Check | Where | Status |
|---|---|---|
| No `<` or `!` left, no sign counted twice | `prepare.py` (asserts on every run) | passes: 5,661 sound-value duplicates removed |
| Every Level 1 tablet balances under its condition's key; rewritten tablets fail the real key where the ratio matters | `prepare.py` | passes |
| Scrambled files (both levels) contain no `M###`, `N##`, `P######`, `MDP`, `@`, `<` or `!` | `prepare.py` | passes |
| Baseline recovers 1/10/60 and 1/8/48 from the visible tablets, as the only solution | `prepare.py`, `score.py` | passes |
| Sandbox offline, key not visible, files persist between calls | `python3.11 sandbox.py` | passes in Docker |
| Mocked dry run through the loop, logs, transcript and scoring | `run.py --mock` | passes in Docker, both conditions and Level 2 |

## What the data looks like

- **Level 1 has 23 tablets, not 21** (kept at 23, agreed with the owner). The two extra ones (P008012, P008160) have a label line with no number on
  the top edge (`@top`) after the reverse. Their reverse still has exactly one line, so they pass every rule as
  written. Counting the top edge as part of the reverse gives 21.
- **Real condition:** 9 tablets are informative. 8 balance only if N14 = 10 x N01, and 1 (P009002) only if
  N34 = 6 x N14. The other 14 balance at any ratio.
- **Rewritten condition:** 13 are informative (all 13 pin N14 = 8 x N01, 6 pin N34 = 6 x N14). Greedy normal
  form creates more carrying, so this condition gives the model more evidence than the real one. Keep that in
  mind when comparing the two.
- **N34 = 60 rests on one tablet in the real condition.** The sign appears on two visible tablets and only
  P009002 constrains it. No held-out tablet uses N34 in the real condition (one does when rewritten).
- **Held-out totals have a high floor.** Of the 7 held-out tablets, 4 (real) or 3 (rewritten) balance under any
  values at all, so even a wrong answer scores 57% or 43%. The exact ratios are the metric to trust.
- 10 more tablets use N45 or N48. None of them balances in the S system (N48 = 600, N45 = 3600), and four
  balance as grain tablets, so Level 1 stays at 23.

## Answer key

The values come from Englund 2004 (Fig. 5.4 and the worked examples on pp. 110-115) and Born et al. 2025
(Figure 1 and its examples). The two figures give the same chains. `answer_key.json` cites the passage behind
each system.

| System | Values in N01 units |
|---|---|
| S | N01 = 1, N14 = 10, N34 = 60, N48 = 600, N45 = 3,600 |
| D | N01 = 1, N14 = 10, N23 = 100, N51 = 1,000, N54 = 10,000 |
| B | N01 = 1, N14 = 10, N34 = 60, N51 = 120, N54 = 1,200 |
| C | N39C = 1/120, N30D = 1/60, N30C = 1/30, N24 = 1/10, N39B = 1/5, N01 = 1, N14 = 6, N45 = 60, N34 = 180, N48 = 1,800 |

`prepare.py` tests every value on the 116 tablets with a checkable total and prints how many confirm it.

- **Confirmed by tablet totals:** N14 = 10, N34 = 60, N23 = 100, and in C: N39B = 1/5, N14 = 6, N45 = 60, N34 = 180.
- **Literature only, no clean tablet to test on:** N48 and N45 in S, N51 and N54, N48 in C, and the four signs
  below N39B.
- **Sign names inferred:** the figures show sign shapes, not names. Englund's text names every sign above except
  the two smallest. N30D and N39C are matched to their shapes and to the order in which the corpus writes them.
- **Left out:** N08 (Englund marks its ratio "2 resp. 10?"), the sign above N48 in C (name not identified), the
  derived systems B#, C# and C", and the area system.

## Level 2

The full corpus as-is: 1,467 tablets, about 261,000 characters, 350 word signs and 48 number signs, real
condition only, written to `data/runs/<seed>/level2/`.

- **Scoring** is against the four systems in `answer_key.json` (S, D, B and C). `ratios_correct` counts how many
  of the key's 16 distinct sign-to-sign relations (for example "one N45 = 10 x N14") appear in some reported
  system. `all_correct` is the brief's two questions: more than one system, and N14 = 6 x N01 in one of them.
  There is no held-out score and no baseline row at Level 2.
- **Invented systems are counted, not scored.** `unsupported_systems` is the number of reported systems in which
  the key can check at least one pair of signs and no pair has the key's ratio. `unchecked_systems` are those
  made only of signs the key says nothing about (for example variant signs). `systems_found` is the total.
- **Number-sign variants** (`N14@b`, `N30C@c`, `N1@b`, a bare `N`) each get their own scrambled ID. They are not
  merged into the base sign, because that would assume they are worth the same. An unidentified sign with a
  variant mark (`n@b`) is written as plain `n`.
- Everything else is kept as the source has it: damage, `n`, lines with two commas, `seal 1:` and
  `fragment 1:` labels.

## Changes to the brief agreed with the owner

- **Prompt:** one sentence was added to the notation paragraph: `"n" means the number of signs couldn't be
  counted, and labels like "top:", "left:" or "column 2:" mark other parts of the tablet.` The two Level 1 runs
  of 12 December were made before this change; each transcript header records the prompt it used.
- **`!` is stripped** from every sign and number during cleaning. It marks an editor's judgement of a scribal
  slip and is not on the clay. This did not change the Level 1 set.
- **Level 1 uses one seed** and 23 tablets.
- **The final answer is the last JSON object in the reply.** Prose before or after it is ignored.
- **The budget is cost only:** 20 dollars per run. The 40-tool-call cap is gone (`--max-tool-calls` can still set
  one). A run that reaches the cap stops with no answer and is reported.

## Choices made

- **Seeds:** Level 1 is a smoke test, so it uses one fixed seed (1). `--seeds` still takes several.
- **Split:** one fixed 70/30 split (16 visible, 7 held out) shared by every seed and both conditions, so
  held-out scores are comparable. Informative and uninformative tablets are split separately, and a split is
  only accepted if the baseline finds exactly one solution on the visible side in both conditions.
- **Scrambling:** word signs become `W###`, number signs two letters, both drawn at random per seed and
  condition. `Qk`, the prompt's example, is never assigned. `@obverse` / `@reverse` become `front:` / `back:`;
  `@column 1` and `@top` become `column 1:` and `top:`. Line numbers are dropped. `X` inside a compound
  (`M327+X`) is written as `x`.
- **Cleaning:** `li<M319<M319~B` becomes `M319`. Variant suffixes `~A`, `@g` and `-B` are dropped from word
  signs. Number signs are left alone, so a variant such as `N14@b` keeps a tablet out of Level 1.
- **Numbers in word position** (`M036+1(N14)`, or a bare `1(N34)` label) are scrambled but not rewritten in
  the rewritten condition, since they are labels and not amounts.
- **Baseline:** tries every order of the number signs and every whole ratio from 2 to 20 between adjacent
  units, so it does not assume which sign is larger. One baseline row per prepared seed and condition.
- **Scoring:** values are compared as exact fractions, so `1`, `"1"`, `1.0` and a uniformly scaled table all
  score the same. If the model reports several systems, the one covering the most key signs is scored. The final answer is the last JSON object in the reply, so prose or a code fence around it is
  tolerated; a reply with no such object is a failure. The memory flag looks at every reported system.
- **Budget:** when the cost cap is reached the run stops with no answer; the model is not warned. The memory
  probe's cost is logged on its own line and is not counted in the run's totals.
- **Retries:** a request is retried twice on 429 and 5xx. Every failed attempt is logged with its full body.
- **Sandbox:** `sandbox.py` is about 55 lines of harness plus a 25-line self-check. `_call.py` is removed after
  each call. Mock and `--unsafe-local` runs are marked `valid = 0` in `results.csv`.

## Assumptions and limitations

- **Recall is only tested by outcome at Level 1.** The rewritten copy makes recalled values wrong, so a run that
  reports 8 and 48 has shown it followed the data. Level 2 has no rewritten copy.
- **At Level 2 the only sign of recall is the reasoning text, and it works in one direction.** A run that names
  Proto-Elamite has recognised the corpus. A run that does not name it may still be using what it knows: a model
  can apply a prior without writing it down, and the reasoning text a provider returns may not be complete.
  Treating "no mention" as "reasoned from scratch" is an assumption, not a finding.
- **Recognition did happen.** Level 2 seed 2 names Proto-Elamite in 53 of 81 turns from turn 2 and lists published
  values from memory, so its score is not evidence of reasoning. Seeds 1 and 3 name it in one and two turns, and
  all three name proto-cuneiform or Uruk systems in 20 or more turns. Neither Level 1 run names Proto-Elamite.
- **The memory probe is not a reliable negative.** It never produced "Proto-Elamite", yet seed 2 recognised the
  corpus two turns into its run.
- **The ceiling is unknown.** Clean tablet totals establish about half of the 16 key relations, so a miss on the
  others may not be the model's failure, and a hit on them may be recall.
- **Small samples.** Level 1 is one run per copy. Level 2 is three runs that scored 6, 10 and 2 of 16.
- **One model.** Every run used `deepseek/deepseek-v4.1-flash`.
- **The answer key is partly unverified.** See "Answer key" above for what rests on the literature alone and
  which two sign names were inferred.
- **The unsupported-system count is lenient.** A system passes if any one pair of its signs has a ratio the key
  knows.

## Open TODOs

- **Answer key, to be checked by the owner:** the values were filled in from the literature by the implementer.
  The items listed under "Literature only", "Sign names inferred" and "Left out" above are the ones to review.
- **Baseline at Level 2:** there is none. The brute-force solver only handles the three Level 1 signs.
- **Git:** every run so far was made before the first commit, so its transcript records `git_commit: not
  committed` (the first paid run says `HEAD`, from a bug fixed since). Later runs record the commit hash.
