# macro-research

A small, explicit toolkit for macro research. It is early scaffolding: one thin example runs end to end, and each part is the simplest version that keeps the idea honest.

## What it is for

Taking a macro question from data to a scored forecast without hiding a step:

1. **Sources.** Read data as it was known on a date, not as it was later revised.
2. **Signals.** Say whether something moved, keeping level and change apart.
3. **Lenses.** State competing causal views. Each sets the same drivers and names what would prove it wrong.
4. **Pricing.** Turn drivers into a price with one model that no lens can alter, and read what the market already implies.
5. **Simulation.** Resample what drivers did together in history, then tilt toward each view.
6. **Attribution.** Trace a difference in outcome to the drivers behind it.
7. **Scoring.** Log every forecast before the outcome and grade it.

## Run it

```bash
python3 -m examples.long_yield
```

```bash
python3 -m pytest
```

The example uses a synthetic economy generated in `examples/synthetic_data.py`. Every number it prints is made up. The repository ships no downloaded data.

## Layout

| Path | What it holds |
|---|---|
| `macro/sources.py` | Observations with release dates, and a store that answers "as of" a date |
| `macro/signals.py` | Level and change readings, and a rule for when a change counts as a move |
| `macro/lenses.py` | Lens, Case and Falsifier, with the checks that keep a lens testable |
| `macro/pricing.py` | Drivers to a yield, a bond return, and the forward a curve implies |
| `macro/simulate.py` | Block bootstrap and exponential tilting |
| `macro/attribution.py` | One-at-a-time effects and exact Shapley shares |
| `macro/scoring.py` | An append-only forecast ledger and proper scores |
| `examples/` | The synthetic economy and the end-to-end run |
| `DECISIONS.md` | Every design choice: what was chosen, what was rejected, what would show it is wrong |

## Principles

- **Nothing known later leaks backward.** A test may use only what had been published on its date.
- **Facts, opinions and judgement are labelled.** Data is fact. A lens is an opinion. A case probability is judgement.
- **A view must be able to lose.** A lens without a falsifier is rejected by the code.
- **Sizes come in real units.** "Explains 35% of the spread" ranks a driver. "A quarter point moves the price by two" lets a reader use it.
- **Uncertainty about the method is reported.** Effective sample sizes sit beside the results they qualify.

## Status

Scaffolding. No real data source is wired in yet. `DECISIONS.md` lists what comes next and the open questions.
