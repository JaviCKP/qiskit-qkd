# Adaptive EVE with tabular Q-learning

`qiskit_qkd.adaptive` adds an explainable controller around the existing BB84
runner. It does not alter the quantum circuits, channel, detector,
post-processing, or built-in EVE attacks.

## Protocol timing

One reinforcement-learning step is one complete BB84 block:

1. EVE chooses one bounded attack strategy.
2. Alice and Bob finish transmission, measurement, sifting, and public QBER
   sampling for that block.
3. The simulator builds the public observation and the training reward.
4. Only the next complete block may use a different strategy.

Blocks are independent simulations. Detector state, channel state, and
unfinished keys do not carry between them. The controller models adaptation
between completed BB84 sessions; it never observes the current block's QBER
while that block is in flight.

## Public observation and privileged training reward

The policy state contains only evidence available after public processing:

- QBER from a `revealed_sample` and its threshold decision;
- coarse QBER-risk and gain-trend bands;
- the source family and whether it supports PNS.

When QBER is only the simulator's full-sifted-key diagnostic, the observation
sets QBER and the threshold decision to `None`. Adaptive execution also
requires a positive public sample fraction and a configured abort threshold.

The reward has a different trust boundary. It combines the simulator-only
`eve_information_estimate` with penalties for public QBER risk, public aborts,
and unexpected gain loss. Consequently, Q-learning is **privileged offline
training inside the simulator**. It is not a model of an attacker receiving
that reward from a real link.

Evaluation removes that privilege from decision-making: the saved policy is
greedy and frozen (`epsilon=0`), receives only the public observation, and is
never updated. Reward and EVE information are computed afterwards solely as
analysis diagnostics.

## Learning and episodes

The learner uses seeded epsilon-greedy tabular Q-learning:

```text
Q(s, a) <- Q(s, a) + alpha *
            (reward + gamma * max_a' Q(s', a') - Q(s, a))
```

`AdaptiveEveTrainer` keeps one Q-table across multiple independent episodes.
Each episode resets the public observation, but not the table or the global
exploration step. The final block is terminal, so value is not propagated
between independent episodes.

The default action catalog contains no attack and 5%, 15%, and 35%
intercept-resend. Weak-coherent sources additionally enable three PNS
variants. An unseen evaluation state deterministically falls back to
`no_attack`.

## Frozen evaluation and baselines

`AdaptiveEveEvaluator` compares the loaded policy with transparent baselines:

- `fixed:<action>` always chooses one compatible catalog action;
- `random_uniform` samples uniformly from compatible actions with its own
  seeded RNG;
- `public_heuristic` uses only the public observation: it stays quiet for
  unknown or risky feedback and falling gain, uses the least aggressive attack
  in the watch band, and the strongest compatible attack in a safe band.

Every agent receives the same ordered block-seed tuple within an evaluation
episode. This pairs results by environment seed without leaking another
agent's result or action. Training and evaluation use separate labelled seed
namespaces; using distinct phase seeds makes the experimental split explicit.

## Experimental unit

The independent unit is one `(agent, evaluation episode)` row under one seed.
Blocks within that episode are repeated observations because later actions
depend on earlier public feedback. They must not be counted as independent
samples.

The small executable example uses only a few episodes so it finishes quickly.
A thesis run should predeclare a larger held-out evaluation seed set and keep
it unchanged after training.

## Episode metrics

Each episode records explicit denominators:

```text
mean_reward_per_block = sum(block rewards) / block_count

eve_information_fraction =
    sum(eve_information_estimate * sifted_bits) / sum(sifted_bits)

public_abort_fraction =
    public abort decisions that are true / defined public abort decisions
```

EVE information is weighted by sifted bits rather than averaging block
fractions. It is `None` when the episode has no sifted bits. Abort feedback is
`None` when no block has a defined public threshold decision; an unavailable
decision is not treated as a successful undetected attack.

`undecidable_block_count`, `block_count`, and `sifted_total` make those cases
auditable. Every policy receives the same tuple of block seeds in an episode.
For each metric, comparison means use only the intersection of episodes where
that metric is defined for every policy; this preserves pairing instead of
silently comparing different surviving samples. Each retained episode has
equal weight, and the raw rows remain available so plots can show variability
and missing evidence.

## Saving and loading a policy

`AdaptiveEvePolicyArtifact` is a strict, versioned JSON artifact. It contains
the state encoder, semantic environment signature, exact action catalog,
Q-table, learner configuration, policy seed, completed steps and episodes,
library version, lineage digest, and its own SHA-256 digest.

`write_policy_artifact()` writes it atomically. `load_policy_artifact()` bounds
the input size, validates every field and digest, and rejects non-finite
Q-values or an incompatible schema. Evaluation also rejects a scenario or
action catalog incompatible with the saved artifact.

```python
from qiskit_qkd.adaptive import load_policy_artifact, write_policy_artifact

write_policy_artifact("policy.json", training.policy)
policy = load_policy_artifact("policy.json")
```

Run the complete train-save-load-evaluate example from the repository root:

```powershell
python examples/bb84_adaptive_eve_study.py
```

`AdaptiveEveStudyRunner` offers the same train-then-evaluate orchestration in a
single call. Use `AdaptiveEveTrainer` and `AdaptiveEveEvaluator` separately
when an explicit persisted-policy boundary is required.

## Panel and diagnostics

The panel exposes the single-run adaptive trace and the scientific study as
explicit diagnostic workflows. Strategies, reward, EVE information, and the
Q-table are simulator-side evidence; they do not belong to the default
Alice/Bob result projection.

## Interpretation limits

The study may report that, in this Monte Carlo simulator and under the
predeclared scenario, reward, action catalog, and seeds, a frozen policy
obtained different episode metrics from the baselines.

It does **not** establish that EVE is undetectable, weakens a real system,
recovers a production key, or is optimal. The simulator's EVE information and
key-rate values are pedagogical diagnostics, not finite-key or composable
security results. Conclusions do not automatically generalize to other
scenarios, rewards, action catalogs, seeds, protocols, or implementations.
Only BB84 is supported; E91 has no executable EVE model here.
