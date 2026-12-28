# PredictionMarketResolver

A GenLayer Intelligent Contract that resolves yes/no prediction-market questions from a designated public source — a reusable settlement primitive for prediction markets, conditional payouts and event-driven escrow.

**Live frontend:** https://argia04.github.io/genlayer-prediction-market-resolver/

## Why GenLayer

Real-world outcomes are qualitative and source-dependent; a single oracle operator is a centralization and manipulation risk. Here the resolution source and criteria are fixed at market creation, validators fetch that source, an LLM decides yes/no/unresolved strictly from it, and the equivalence principle requires validator agreement on the outcome with confidence within a 30-point band. `unresolved` is a first-class outcome so the contract never has to guess.

## State machine

`open` --resolve--> `resolved` --dispute (once, counter-evidence URL)--> `disputed` --resolve--> `final`

Aggregate stats (created/resolved/yes/no/unresolved) are stored on-chain; a market contract can settle from `get_market(id).outcome`.

## Contract methods (`prediction_market_resolver.py`)

| Method | Type | Description |
|---|---|---|
| `create_market(question, criteria, source_url)` | write | Registers a market with pre-agreed criteria + designated source. |
| `resolve_market(market_id)` | write | Fetches source (`gl.nondet.web.render`), LLM adjudicates, stores outcome/confidence/key fact/reasoning. |
| `dispute_market(market_id, counter_url)` | write | One-time dispute; re-resolution weighs both sources and is final. |
| `get_market(market_id)` | view | Full market record as JSON. |
| `get_stats()` | view | Aggregate counters as JSON. |

## Frontend (`index.html`)

Single-page app using `genlayer-js` that genuinely calls the contract: deploy a fresh instance (fetches the contract source from this repo), create a market, resolve it, dispute, and read market/stats. Network selectable (studionet/testnet). No backend; a session account is generated in-browser.

## Limitations

- The designated source must be a public URL readable as text.
- The LLM sees the first 7,000 characters of the source (4,000 for counter-evidence).
- One dispute per market by design, to bound adjudication cost.
- Leader results are shape-validated by validators (exactly
  outcome/confidence/key_fact/reasoning, correctly typed); extra or missing
  fields are rejected, and only those validated fields are copied into the
  stored record, so a leader cannot overwrite the market's audit trail.
