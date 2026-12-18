# Does the movement input help predict the next observation?

A Codex-assisted pilot on the existing Windows simulator. One decision spans two ticks (0.1 s). This probes two coordinates at a time, with no pixels, audio, learned policy or planning.

**Result.** Aligned input helps predict the player's position. For the relative position of the nearest enemy, the action model has slightly higher error than the model without actions at all three horizons. At one step even holding the observation fixed does better on that target.

## Reproduce

Use a Windows build that supports [RlServer](../../Assets/Scripts/RL/RlServer.cs). Run from `python/` with NumPy installed, using the environment described in the project README. The default executable is `Builds/Windows/SurvivorLab.exe`.

```powershell
uv run python dynamics_probe.py --exe ../Builds/Windows/SurvivorLab.exe --out rerun.json
```

Compare the assembly SHA-256 and NumPy version first, then counts and errors in [the reference run](../../python/dynamics_results.json). Different builds, balance settings and numerical libraries can change the outputs. [Code](../../python/dynamics_probe.py) · [Observation layout](../../python/survivor_rl/features.py).

## Protocol

- Bolt mage, seeded random card choices, 64 game seeds, uniform random movement among 9 actions each step (NumPy seed 1847). Collect at most 600 steps per game. Training seeds 610000–610047, evaluation seeds 610048–610063.
- For each target independently, fit a least-squares predictor of the next 2D displacement from current coordinates and an intercept. Add the two components of the movement vector for the conditioned model. Feed predicted coordinates back into the model with the recorded actions, without correcting from the game. **Lag** uses the same conditioned weights and actions delayed by one decision. **Copy** repeats the starting coordinates.
- Exclude the initial observation to allow for the lag, terminal states and missing nearest-enemy slots (zero vectors, which can also drop exact overlaps). Fit on 21,635 one-step pairs. Evaluate all targets and horizons on the same 6,886 overlapping windows valid through step 10. This selects surviving windows with a visible target. Windows are correlated and longer episodes contribute more.
- Mean Euclidean error in world units, lower is better. The player control was added after inspecting the enemy results on this split. These are exploratory comparisons.

| Target | Steps | Copy | Without action | Aligned | Lag |
|---|---:|---:|---:|---:|---:|
| Player | 1 | 0.459 | 0.460 | 0.015 | 0.616 |
| Player | 5 | 0.967 | 0.967 | 0.032 | 0.621 |
| Player | 10 | 1.370 | 1.371 | 0.045 | 0.623 |
| Nearest enemy, relative | 1 | 1.346 | 1.530 | 1.560 | 1.532 |
| Nearest enemy, relative | 5 | 2.893 | 2.904 | 2.913 | 2.911 |
| Nearest enemy, relative | 10 | 3.640 | 3.072 | 3.080 | 3.078 |

## 해석과 다음 검증

플레이어의 이동을 예측할 때 한 스텝 늦은 입력을 주면 첫 스텝 오차가 0.015에서 0.616으로 커졌다. 입력 시점이 맞는지 확인할 때 플레이어 좌표를 대조군으로 쓸 수 있다. 게임 내부 시뮬레이션의 입력을 인위적으로 늦춘 결과이며 실제 녹화 장치의 지연을 측정한 값은 아니다.

가장 가까운 적은 매번 거리순으로 다시 뽑힌다. 적이 바뀌면 좌표가 갑자기 달라질 수 있지만 현재 관측만으로는 원인을 확정할 수 없다. 다음 실험에서는 평가 로그에 적 ID를 남겨 같은 적이 유지되는 구간과 교체되는 구간을 나누고, 새 시드에서 오차를 비교한다. ID는 예측 입력에서는 제외한다.
