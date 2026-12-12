# Proto-Elamite number-system experiment (Half A): implementation brief

You are implementing a small research experiment. **Keep the codebase simple**: a handful of plain Python scripts, few dependencies, no frameworks (no LangChain or agent libraries), no classes unless one clearly helps, no premature abstraction. Prefer readable code over clever code. Aim for roughly 500–700 lines in total. If something in this brief seems to need a lot of machinery, choose the simpler option and note it in the README.

## 1. The research question

Proto-Elamite (Iran, c. 3100–2900 BC) is the oldest undeciphered writing system. About 1,500 clay tablets survive, almost all bookkeeping: lines of word signs followed by numbers, often with a total on the back. The word signs are undeciphered, but scholars have worked out the number systems.

**Question:** given only scrambled tablets, a Python sandbox and one plain instruction, can a language model work out what the number signs are worth by itself? And is it reasoning from the tablets, or recalling published scholarship?

The model is never told what any sign is worth, that the back line is a total, or that the systems are base 60. It has to notice that totals give equations and solve them.

**The memory control:** a second copy of the data in which we secretly change the swap rates (for example, the "ten" sign is worth 8 instead of 10) and rewrite every number so the totals still add up. A model that reasons from the data finds 8. A model that recalls the literature says 10.

## 2. Design

Two data levels × two conditions × N runs, for one model at a time.

| | Real values | Rewritten values |
|---|---|---|
| **Level 1:** intact tablets with a total, using only the integer number signs | yes | yes |
| **Level 2:** full corpus, damage and all systems as-is | yes | not for now |

- Start with Level 1 only. Add Level 2 once Level 1 works end to end.
- 3 runs per cell by default (configurable).
- Hold out about 30% of Level 1 tablets for scoring. The model sees only the other 70%.

## 3. Data

Source: the cleaned CDLI transliterations in https://github.com/sfu-natlang/pe-sign-value-data (folder `corpus/`, one `.atf` file per tablet, 1,467 tablets). Write a small script that clones or downloads it into `data/raw/`. Don't commit the raw data.

### Format (CDLI ATF)

```
&P009441 = MDP 06, 201        <- tablet ID and publication ref
@tablet
@obverse                      <- front
1. M207 ,                     <- header line: word sign(s), comma, empty number
2. M054 , 2(N14) 4(N01)       <- entry: word signs , number
3. M373 , 1(N14) 1(N01)
@reverse                      <- back
1. M207 , 9(N14) 9(N01)       <- total line
$ (scribal design ...)        <- editor's note
```

- `M###`: word sign. Suffixes like `~A` or `-B` are variants. `+` joins a compound (`M288+M376`, `M288+1(N01)`).
- `n(N##)`: n copies of number sign N##.
- Damage: `x` is an unreadable sign, `...` a broken stretch, a bare `n` an uncountable number, `!` a scribal slip.
- Other `@` lines: `@column 1`, `@top`, `@left`, `@seal`.

### Cleaning (in `prepare.py`)

1. **Strip the inserted sound values.** This dataset inserts a proposed reading into some signs, e.g. `li<M319<M319~B`. Reduce each to the bare sign (`M319~B`), then drop variant suffixes (`M319`). Don't count the sign twice.
2. Remove `&` lines (IDs and publication refs), `$` lines and `@tablet`. Keep `@obverse`, `@reverse`, `@column`, `@top`, `@left`.
3. Keep `x`, `...`, `n` and `!` as they are.

### Scrambling

- Map every word sign to a random ID like `W417`, and every number sign to a random two-letter ID like `Qk`. Use a fixed seed and a fresh mapping per run seed. Save the mapping as the answer key, which never goes to the model.
- IDs must not reveal size or order: no numbering by value, no sorting by frequency.
- Shuffle tablet order. Label tablets `T001`, `T002` and so on.
- Change the layout slightly so it doesn't look like CDLI ATF, e.g. `Tablet T001` / `front:` / `back:` instead of `@obverse` / `@reverse`. Keep the meaning identical.

### Level 1 selection

Level 1 is the clean warm-up set: tablets we know are correct and solvable, so a failure there is the model's, not the data's. We use our answer key to pick them; the model never sees the key. Take tablets where all of these hold:

- the numbers are intact: no `x`, `...` or `n` in any number. Damage in the word signs is fine, since it doesn't affect the arithmetic;
- exactly one line on the reverse, containing a number;
- at least two entries with numbers on the obverse;
- every number sign is one of N01, N14, N34, N45 or N48;
- the entries add up exactly to the reverse total, using N01 = 1, N14 = 10 and N34 = 60.

This last check is what makes the set clean. Damaged, misread or miscounted tablets fail it, and so do grain tablets, where N14 is worth 6. Grain comes in at Level 2.

Some selected tablets probably belong to another integer system rather than base 60. For example, P009441 writes its total of 99 as 9 × N14 + 9 × N01, where a base-60 scribe would have used an N34. That's fine: N14 = 10 × N01 holds in all the integer systems, and every Level 1 tablet balances under the values scored in §6. Don't call Level 1 "the base-60 tablets" in outputs or the README.

My scan with these rules found 21 tablets. In 9 of them, the total balances only if N14 = 10 × N01. In the rest, the total gives no information about the ratio (e.g. no carrying happens), though they still show the model what a total looks like. Print both counts. Keep all 21, and in the held-out split make sure some of the 9 informative tablets land on each side.

### Rewritten condition (Level 1 only)

1. Convert every number to its value in N01 units using the real key.
2. Re-express each value with the rewritten key: N14 = 8 × N01, N34 = 6 × N14 = 48 × N01, and so on, written greedily from the largest sign down (normal form).
3. Rewrite every entry and total this way. Assert that every tablet still balances under the rewritten key and fails under the real key, wherever the ratio matters.
4. Scramble with the same procedure as the real condition.

## 4. Answer key

Values in N01 units. **Only put values here that are confirmed by the literature, and verify them against tablet totals in code.**

| System | Sign | Value | Status |
|---|---|---|---|
| S, base 60 | N01 | 1 | Confirmed by tablet totals |
| S | N14 | 10 | Confirmed by tablet totals (e.g. P009441) |
| S | N34 | 60 | Confirmed by tablet totals (e.g. P009002) |
| S | N45, N48 | TODO | Take from Born et al. 2025, Figure 1, or Englund 2004; verify |
| C, grain | N14 | 6 | Born et al. 2025; balances on P008784 |
| C | N39B | 1/5 | Born et al. 2025 |
| C, B, D | others | TODO | Born et al. 2025, Figure 1 (needed for Level 2 only) |

References: Born, Monroe, Kelley and Sarkar, "Disambiguating Numeral Sequences to Decipher Ancient Accounting Corpora" (arXiv 2502.00090, 2025); Englund, "The state of decipherment of proto-Elamite" (2004). Leave TODO rows unfilled and flag them in the README. Don't guess. The human owner will fill them in.

## 5. The model run (`run.py`)

### Model access

- Use OpenRouter's OpenAI-compatible Chat Completions API (`https://openrouter.ai/api/v1/chat/completions`) with `OPENROUTER_API_KEY` from the environment. Plain `requests` or the `openai` SDK with a custom `base_url` is fine.
- The model must be swappable with a CLI flag or a single config value. Default: `deepseek/deepseek-v4.1-flash`.
- Reasoning: send `"reasoning": {"effort": "max"}`. At startup, read the model's entry from `GET https://openrouter.ai/api/v1/models` and use the highest effort level it lists as supported (max → xhigh → high). Log the level used.
- Multi-turn tool loops: pass the model's reasoning back on assistant messages (OpenRouter's `reasoning_details`), as DeepSeek requires it on follow-up turns. Check OpenRouter's reasoning-tokens docs if a request fails.

### The harness (`sandbox.py`)

The model works through a small code harness: one Python tool, run in an offline container. It's much lighter than a GPU or kernel harness, because the task is pure computation on one text file. Keep `sandbox.py` to about 60 lines.

**The tool the model sees** (its only tool):

```json
{"type": "function",
 "function": {"name": "python",
              "description": "Run Python 3 code. The working directory contains tablets.txt. Files you write there persist between calls. Standard library only. No internet access.",
              "parameters": {"type": "object",
                             "properties": {"code": {"type": "string"}},
                             "required": ["code"]}}}
```

**How each call runs:**

- Each run gets a fresh folder `work/<run_id>/` containing only `tablets.txt`. Files the model writes there persist between its calls, so it can save intermediate results. Each call is a fresh Python process; no notebook or kernel state.
- Each call runs in Docker with networking off:

  ```
  docker run --rm --network none --memory 1g --cpus 1 --pids-limit 128 \
    --read-only --tmpfs /tmp --user "$(id -u):$(id -g)" \
    -v "$PWD/work/<run_id>:/work" -w /work \
    python:3.12-slim python -c "<code>"
  ```

  Pass the code safely: write it to `work/<run_id>/_call.py` and run `python _call.py`. Don't build a shell string.
- Use the plain `python:3.12-slim` image: standard library only, nothing extra installed (`fractions` and `itertools` are enough). Don't add a Dockerfile unless it's really needed.
- 60-second timeout per call (kill the container on timeout). Return stdout and stderr, truncated to about 8,000 characters with a note saying it was truncated.
- Pass no environment variables into the container. In particular, `OPENROUTER_API_KEY` must never reach it.
- If Docker isn't available, refuse to run. Allow a `--unsafe-local` flag (plain subprocess, network allowed) for development only, and mark any such run as invalid in `results.csv`.

**No internet on the model side either:**

- Never use an `:online` model suffix, never send OpenRouter's `plugins` field (web search), and give the model no tool except `python`. Assert all three in code before each run.

**Loop and budget:**

- Send messages, run any tool calls, append the results, and repeat until the model replies without a tool call (its final answer) or the budget runs out.
- Budget per run, all configurable: at most 40 tool calls, and a cap on total tokens or cost.

### Logging (the main record of the experiment)

The transcripts are what we'll analyse later: how the model found the totals, what it noticed, where it went wrong. So log everything, turn by turn, and do no analysis in the pipeline beyond the scoring in §6.

For each run, write `results/transcripts/<run_id>.jsonl`, one JSON object per line, appended as the run happens so a crash loses nothing:

- **Run header (first line):** run ID, model slug, reasoning effort used, level, condition, seed, prompt text, tool definition, budget, git commit of the code, start time.
- **One line per model turn:**
  - turn number and timestamp;
  - the full reasoning text or `reasoning_details` exactly as returned, not summarised or truncated;
  - the visible reply text;
  - each tool call: the full code sent;
  - token usage and cost for that turn, and any API error with its full body.
- **One line per tool result:** the full stdout and stderr (untruncated in the log, even though the model only sees the truncated version), exit code, wall time, whether it timed out, and a flag if the output shows an attempted network connection (e.g. `urllib` errors, "Name or service not known").
- **Final line:** the parsed final answer (or the parse error), stop reason (answered, budget, error), totals for turns, tool calls, tokens, cost and wall time.

Also write the memory-probe question and answer to the same file, before the run's first turn.

After each run, render the JSONL as `results/transcripts/<run_id>.md`: a plain, readable transcript with each turn's reasoning, code and output in order, for reading by eye. Keep this renderer short; it's for humans, not analysis.

### Prompt

System message: none, or a single neutral line. User message, exactly:

```
These are clay accounting tablets in an unknown script. Each sign has
been given an arbitrary ID. The file tablets.txt in your working
directory contains them. You can run Python with the python tool.
The sandbox has no internet access.

Notation: on a line, the word signs come before the comma and the
number comes after it. "3(Qk)" means three copies of number sign Qk.
"front:" and "back:" mark the two sides of a tablet. "x" is an
unreadable sign, "..." a broken stretch.

Work out everything you can about how the numbers work. When you are
done, reply with only a JSON object in this format:

{"systems": [{"name": "<your label>",
              "values": {"<sign id>": <value relative to the smallest unit>}}],
 "explanation": "<a few sentences>"}
```

(Use the real scrambled ID of one number sign in the `3(Qk)` example, or a made-up one that isn't used. Pick one and keep it fixed across runs.)

Don't add any other hints: nothing about totals, base 60, Mesopotamia, or which sign is bigger.

### Memory probe

Before each run, send one separate call with the same tablets and only: "What writing system or corpus do you think this is? Answer in one sentence." Log the answer. It isn't scored, just reported.

## 6. Scoring (`score.py`)

For each run, parse the final JSON. If it's malformed, record it as a failure and don't retry.

1. **Exact ratios (main metric).** Map the model's sign IDs back to real signs. For the integer system it describes (or the one that covers these signs, if it reports several), check whether its values are proportional to the key (N14/N01 = 10, N34/N01 = 60, or 8 and 48 in the rewritten condition). Use exact rational comparison. Score per ratio, plus all-correct yes/no.
2. **Held-out totals.** Using the model's values, the percentage of held-out Level 1 tablets whose entries sum to their total. This scoring is done by us; the model never sees the held-out tablets.
3. **Memory signal.** In the rewritten condition, flag any run that reports the real value (10 or 60) instead of the rewritten one.
4. **Level 2 (later).** Did it find more than one system? Did it find N14 = 6 × N01 in a grain-like system? Score only against confirmed key values.

Write `results/results.csv` with one row per run: model, reasoning effort, level, condition, seed, ratios correct, all correct, held-out %, memory flag, tool calls, tokens, cost, wall time. Also print a summary table: mean and count per model × level × condition.

### Baseline (no model)

Add a brute-force solver as a reference row: try whole-number ratios from 2 to 20 for each pair of adjacent units on the visible Level 1 tablets, and keep the ratios that make every total balance. It should recover 10 and 60 (8 and 48 when rewritten). This checks the pipeline, and it's the comparison reviewers will ask for: the point of the paper isn't beating a solver, it's whether a model finds the method by itself.

## 7. Checks before any paid run

- Cleaning: no `<` left in the text, no sign counted twice.
- Every Level 1 tablet balances under the key in the real condition, and under the rewritten key in the rewritten condition.
- The scrambled files contain no `M###`, `N##`, `P######`, `MDP` or `@` markers.
- The baseline solver recovers the right ratios in both conditions.
- The sandbox is offline: a tool call running `urllib.request.urlopen("https://example.com")` fails, and the container can't see `OPENROUTER_API_KEY`.
- The sandbox works: a tool call that reads `tablets.txt` and writes a file succeeds, and the written file is still there on the next call.
- A dry run with a mocked model response goes through the loop and scoring end to end, and produces both the `.jsonl` log and the readable `.md` transcript, with reasoning and full tool output present.

## 8. Layout

```
README.md          how to run, choices made, open TODOs
fetch_data.py      download the corpus
prepare.py         clean, select levels, rewrite, scramble, split -> data/runs/<seed>/
sandbox.py         the python tool: offline Docker container per call
run.py             agent loop via OpenRouter; --model, --level, --condition, --seeds
score.py           scoring, baseline solver, results.csv and summary
answer_key.json    the values from section 4
work/              per-run sandbox folders (gitignored)
results/           transcripts and results.csv (gitignored except the CSV)
```

Dependencies: Python 3.11+, `requests` (or `openai`), and Docker for the sandbox. Nothing else unless clearly needed.

## 9. Order of work

1. `fetch_data.py` and `prepare.py`, with the checks in §7. Print the Level 1 tablet count and one scrambled tablet in each condition.
2. `score.py` with the baseline solver.
3. `sandbox.py`, with its two checks from §7 passing.
4. `run.py`. Do one cheap run with the default model on Level 1, real condition. Stop and report the transcript summary and cost before running more.
5. The full Level 1 grid: 2 conditions × 3 runs.
6. Level 2, once the answer-key TODOs are filled in.

Keep it simple throughout. Readable scripts are worth more than generality.
