# Interview demo script (about 8 minutes)

Before the interview, run `python -m scripts.bootstrap`, start the API and the frontend, and open the
Dashboard. Keep `docs/screenshots/` ready in case the live demo fails.

## 0. One-sentence pitch (15 s)

"LedgerLens is a fraud-investigation workbench. It combines graph algorithms that I wrote from scratch
with machine-learning risk scores that are evaluated honestly over time and explained feature by feature."

## 1. Dashboard: honesty first (60 s)

* Point to the amber **Synthetic** badge and the disclaimer. "There are two datasets that never mix:
  a synthetic account graph with planted laundering patterns, and the real Elliptic Bitcoin benchmark.
  Only Elliptic numbers would be a benchmark."
* The **risk tape**: one bar per day. Height is volume, colour is the share the model flagged. Click the
  reddest day and it opens Transaction monitoring filtered to that day.
* **Detection by planted pattern**: layering chains are caught well, pass-through mules much less often.
  "That tells me where the features are weak."

## 2. Fraud detection engine: why this model (90 s)

* Three model cards. "Random forest is active because it has the best **validation** PR-AUC. I never use
  the test period to choose anything."
* Mention the class weighting, and that the threshold is the validation max-F1 point rather than 0.5.
* Drag the **threshold** slider: precision and recall trade off, recomputed from stored validation predictions.
* Click **Structured transfer at night**. All three models score it from the accounts' real history
  before that timestamp. "This is the same feature code used in training; a test proves the features are identical."

## 3. Explainable AI (90 s)

* Pick a **Caught** example, then a **Missed** one. Read the summary aloud. "This text is generated only
  from SHAP values. Nothing here is a hand-written rule."
* Walk the waterfall: base value, each contribution, model output. "These are exact SHAP values: the
  contributions add up to the score, and the tests check that for all three models."
* Under **Do the other models agree?**, point out where XGBoost and logistic regression disagree.

## 4. Network explorer (60 s)

* Centre on the top alerted account. Colour shows risk, and a dashed ring marks labelled-illicit involvement.
* Under **Loops**, open a round trip and it is highlighted in cyan. "This is a *temporal* cycle: every
  hop happens after the previous one, so the money really did come back."
* Under **Clusters**, run the components on the flagged subgraph. "On the full graph, Tarjan finds one giant
  SCC, so I restrict the search to alerted transactions to isolate rings."

## 5. Transaction tracing: the key insight (90 s)

* **Follow the money** from an account with 3 hops. Show the two bars: reachable ignoring time vs in time
  order. "Plain BFS says about 1,470 accounts. Respecting time, it's about 760. Half of what BFS
  'finds' is impossible for real money."
* Select a destination and the route is highlighted, with timestamps increasing at every hop.
* Switch to **Route between two**: fewest hops (BFS), earliest arrival, and most suspicious (Dijkstra
  with cost 1 − risk). The BFS route is often flagged **not time-respecting**, with the offending hop in red.

## 6. Account investigation and analytics (60 s)

* Open the account: activity and peak risk over time, counterparties, and a one-hop graph. Add a case
  note and mark it escalated.
* **Model analytics**: PR curves with the prevalence baseline, per-day recall (a single average hides
  drift), confusion matrices in plain words, and SHAP importance next to built-in importance.

## Likely questions

| Question | Answer |
|---|---|
| Why not accuracy? | At 1% prevalence, "never fraud" scores 99%. I report precision, recall, F1, PR-AUC with its baseline. |
| How do you prevent leakage? | Chronological split; point-in-time features where same-timestamp transactions can't see each other; labels, pattern ids and the mule flag are never features; regression tests for label shortcuts (v1 → v2 story in methodology §4). |
| Why write graph algorithms yourself? | To reason about cost and correctness. NetworkX is used only as a test oracle; temporal variants don't exist there. |
| Complexity of tracing? | One sort plus one linear scan: O(E log E). Correctness: edges are processed in time order, so the first arrival is the earliest. |
| What would you do with Elliptic? | It's one command: `bootstrap --elliptic`. I'd expect the documented drop after the dark-market shutdown, which is why per-time-step metrics are shown. |
| Limitations? | Synthetic patterns are stylised. Scores are indicators, not findings. There is no authentication. Structural cycle enumeration is exponential, so it is bounded and budgeted. |
