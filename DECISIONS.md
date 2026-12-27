# Decisions

Each entry records what was chosen, what was rejected, and what evidence would show the choice is wrong. An entry is changed by adding a dated note under it, not by rewriting it.

## 1. Data is stored point-in-time

**Chosen.** Every observation carries its reference period and its release date. A revision is a new observation. All analysis reads through `as_of(date)`.

**Why.** Inflation, payrolls and GDP are revised, sometimes by more than the move being studied. A backtest on revised history uses numbers nobody had.

**Rejected.** Latest-revised series only: simple, and biased in exactly the cases that matter. Aggregator sites: unclear provenance and redistribution terms.

**Wrong if.** `revision_size` is near zero for every series a study uses. Market prices are never revised, so for a prices-only study this machinery is overhead.

**Open.** No real source is wired in. Before adding one: confirm it publishes vintages (for US data, ALFRED is the candidate to check), read its terms of use, and do not commit downloaded data or API keys. Publication lag must come from the source's release calendar, not from a fixed assumption.

## 2. Level and change are separate readings

**Chosen.** A reading reports the level's place in its history on two windows, and the size of the change against the series' own past changes. A move requires the change to sit in a tail, in the same direction, for several readings in a row.

**Why.** A level far from an old average is not news. A band around the level flags about a fifth of readings by construction. The same-direction rule stops a spike and its reversal from counting as a sustained move.

**Rejected.** Distance from a fitted trend line: the answer depends on the line. A level band alone: in a first test on other data it reversed about half the time at every band width.

**Wrong if.** A walk-forward test on real series shows the rule fires too often to be read, or that its flags reverse about as often as a coin flip. The tail size (5%), the hold (3 readings) and the windows are defaults to be tuned against that evidence, per series family.

## 3. Lenses are mechanisms with falsifiers

**Chosen.** A lens is a one-sentence causal claim, a few cases that set the same drivers with probabilities summing to one, and at least one falsifier held as data. The code rejects a lens that lacks any of these.

**Why.** Views that set different variables cannot be compared. Views that nothing could contradict cannot be scored.

**Rejected.** Lenses named after investors: they invite imitation of a person rather than a statement of cause. A single consensus path: it hides the disagreement, which is often the most useful output.

**Wrong if.** Two lenses' forecast errors are so correlated that scoring cannot tell them apart. Then they are one lens and should be merged.

**Open.** A starting set for real work: growth and inflation regime, credit cycle, policy reaction, valuation and mean reversion. The example uses two toy lenses only to show the mechanics.

## 4. Pricing is one model, separate from lenses

**Chosen.** Lenses supply driver values. One pricing function turns them into a price. The example uses long yield = short yield + slope, and a duration approximation for bond return.

**Why.** If lenses could change the arithmetic, disagreement between them could come from the model and would stop being informative.

**Rejected.** A full term-structure model at this stage: more parameters than the example can justify.

**Wrong if.** The approximation error (no convexity, no roll-down) is large against the moves being studied.

## 5. "Priced in" is read from the curve and is not called mispricing

**Chosen.** The toolkit reports the gap between a view and the market-implied forward as "view against priced".

**Why.** A forward equals the expected rate plus a term premium. The term premium is a model estimate with wide uncertainty, so the gap cannot be assigned to mispricing without one.

**Open.** To go further, pick a named term-premium model, carry its uncertainty into the result, and say which model in every report. The meaning of "pricing" for this project is still to be confirmed.

## 6. Simulation is a block bootstrap, tilted by exponential weights

**Chosen.** Resample blocks of consecutive historical months of joint driver changes. Then reweight the paths so their mean matches a lens case, staying as close to equal weights as possible. Mix cases by their probabilities and lenses equally.

**Why.** Blocks keep the correlation between drivers and the persistence within each, with no assumed distribution. Exponential tilting is the minimum-relative-entropy change that meets a mean constraint, which is the simplest form of entropy pooling.

**Rejected.** Independent noise on each driver: it drops the correlations that make scenarios coherent. A Gaussian default: thin tails. Plain rejection or nearest-path reweighting: it discards most paths and the result depends on an arbitrary distance. Calling the result Bayesian: nothing is conditioned on data through a likelihood.

**Wrong if.** In walk-forward tests the 10th to 90th percentile band does not cover about 80% of outcomes. Also wrong for a case if tilting leaves a small effective sample: the view then asks for something history barely contains, and the tails of that result are not to be trusted. The example prints the smallest effective sample for this reason.

**Open.** Block length (3 months) is a guess. Constraints on variance or on tail probabilities need full entropy pooling. Regime-conditioned resampling is not built.

## 7. Forecasts are logged before outcomes and scored with proper rules

**Chosen.** An append-only ledger of quantile forecasts, pinball loss as the score, and coverage reported with an effective number of independent tests.

**Why.** Twelve-month forecasts made monthly overlap by eleven months. Counting them as independent overstates the evidence by about twelve times.

**Rejected.** Hit rates on direction: they reward confidence, not calibration. Editing past forecasts: the record must show what was believed when.

**Wrong if.** The effective-tests rule of thumb (forecasts divided by horizon over spacing) proves too crude. A proper correction for overlapping errors would replace it.

**Open.** Lens weights stay equal until enough forecasts resolve to justify anything else. How many is enough is not yet decided.

## 8. No real data in the repository

**Chosen.** The example and tests run on a generated economy. `data/` and `out/` are ignored by git.

**Why.** Redistribution terms differ by publisher, and a public repository should not carry data it may not share. A synthetic economy also has known properties, so a test can assert on them.

**Wrong if.** The synthetic economy is too tame to exercise the tools. It should then be made harder, not replaced with committed downloads.
