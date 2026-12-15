"""Micro-sim deep RL: one raid mechanic as a fast, fidelity-checked simulator, and the bots' answer optimised in it.

The first arena is Lady Deathwhisper's Death and Decay (`arena`). The bots' present answer is a parameterised rule
(`rules.CurrentRule`), calibrated and checked against his combat log and the stored training-ground pulls
(`fidelity`) before any optimiser is trusted. Three optimisers share one evaluator (`rules.evaluate`): a CMA-ES sweep
over the rule's constants (`sweep`), a PPO policy pulled toward a behaviour-cloned model of his movement
(`ppo`, `style`), and `rules.evaluate(rule)` itself as the hook for a program-search loop.

numpy is the optional `microsim` extra; Torch is needed by `torch_env` and `ppo` only. Data and outputs live outside
the repository (F:/azerothcore/dojo-data/microsim); `data` reads live sources read-only.
"""
