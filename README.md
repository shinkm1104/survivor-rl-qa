# Survivor RL QA

English · [한국어](README.ko.md) · [Play on Windows](https://github.com/shinkm1104/survivor-rl-qa/releases/latest)

I built a Unity survival game and a Python environment to compare movement policies under the same game rules. The current benchmark covers **tabular Q-learning and four scripted bots**. The longer-term goal is to use agents to catch balance regressions and replay failures.

## Does tracking a second enemy help?

Every 100 ms of game time, Unity sends 30 observation values to Python and receives one of nine movement actions. I tested three ways to compress the observations into a Q-table.

| Movement policy | States | Mean survival | Mean visits per state-action pair |
|---|---:|---:|---:|
| Random | | 52 s | |
| Nearest enemy direction and distance, proximity to walls, health | 648 | 90 s | 3,431 |
| Base + direction to the nearest experience orb | 3,240 | 86 s | 686 |
| Base + direction to the second-nearest enemy | 2,592 | 95 s | 858 |
| Handwritten evade-and-collect bot | | 203 s | |

**Adding the second enemy helped the Rock mage survive 104 seconds instead of 86, but the Bolt mage slipped from 114 to 109.** Quadrupling the state count left each state-action pair with a quarter as many updates on average. Neither extension consistently improved survival across characters.

- **Training.** Four characters × three state representations × three training seeds gave 36 runs with a budget of 20 million steps each.
- **Evaluation.** I capped episodes at 300 seconds, kept 100 validation seeds separate from 100 final evaluation seeds, and randomized upgrade choices with a fixed seed per game. The table averages final results across all four characters.
- **Scope.** The Q-table estimates action values from structured observations. Survival time measures policy performance. A separate [action-conditioned position probe](docs/rl/dynamics.md) explores prediction in a Codex-assisted pilot using structured observations.

[Unity observations](Assets/Scripts/RL/RlServer.cs) · [Python environment](python/survivor_rl/env.py) · [State encoding](python/survivor_rl/tabular.py) · [Experiment notes (KO)](docs/rl/02-q-learning.md) · [Evaluation files](results/step2-q-steps)

## Play the game

Choose a mage and survive for up to 30 minutes. Attacks fire automatically. Enemies drop experience orbs, and each level offers a choice of three upgrade cards. Pick an element at levels 7 and 14 and a scroll every minute until you have two. Waves change every 30 seconds.

Download the [Windows ZIP](https://github.com/shinkm1104/survivor-rl-qa/releases/latest), extract the whole directory and run `SurvivorLab.exe`. Move with WASD or the arrow keys, select a card with 1, 2 or 3 and pause with Space.

<table>
<tr><td><img src="docs/media/attack-wave.png" width="360" alt="Wave mage using a circular attack"><br>Wave · radial attack, extra health</td>
<td><img src="docs/media/attack-bolt.png" width="360" alt="Bolt mage firing at a nearby enemy"><br>Bolt · projectile aimed at the nearest enemy</td></tr>
<tr><td><img src="docs/media/attack-rock.png" width="360" alt="Rock mage leaving damaging stones on the ground"><br>Rock · damaging trail along the movement path</td>
<td><img src="docs/media/attack-clap.png" width="360" alt="Clap mage preparing a frontal strike"><br>Clap · delayed frontal strike, extra dodge chance</td></tr>
</table>

## Run the benchmark

Use Windows, Unity 6000.0.74f1 with Windows Build Support, uv and Python 3.10 or newer. In PowerShell, start at the repository root.

```powershell
.\build.cmd
Set-Location python
uv run python check_env.py
uv run python eval.py --agents still random flee kite --out ../results/local/bots
```

The build produces `Builds/Windows/SurvivorLab.exe`. The environment check inspects observations, rewards and elapsed game time, then compares two runs of the same seeded games. One headless Unity process advances multiple games over a local TCP connection.

Train and evaluate **one** Wave mage policy with the base representation and training seed 0.

```powershell
uv run python train_q.py --class 0 --states base --seed 0 --steps 20000000 --out ../results/local/tables
uv run python eval.py --agents q --classes 0 --q-dir ../results/local/tables --q-tag base_seed0 --out ../results/local/base-0
```

For all 36 runs, vary the class (0 through 3), state encoding (`base`, `orb`, `enemy2`) and training seed (0 through 2). Match the evaluation class and table tag to each run and give each evaluation its own output directory. [Training script](python/train_q.py) · [Evaluation script](python/eval.py) · [Saved aggregate results](results/step2-q-steps/report.json)

## Experiment design

| Component | Setting |
|---|---|
| Observation | Eight nearby enemies with relative positions and speed flags, player coordinates, health, nearest orb offset and elapsed time |
| Action | Stay still or move in one of eight directions for two simulation ticks |
| Reward | +0.01 for each surviving step, −1 on death |
| Episode end | Death ends the episode. At the five-minute limit, the Q update still bootstraps from the next state. |
| Update | Learning rate 0.1, discount 0.99, exploration probability decays from 1.0 to 0.05 over the first 2 million steps |
| Validation | Greedy play every 500,000 steps on seeds 800000–800099 |
| Final evaluation | Last table on seeds 900000–900099, evaluated separately for each training seed |

[Environment design (KO)](docs/rl/01-environment.md) · [Q update](python/survivor_rl/qlearning.py) · [Bot implementations](python/survivor_rl/bots.py)

### Final evaluation by character

Each cell shows mean survival in seconds and the percentage of games that reached five minutes. Each bot played 100 games per character. Each learned policy used the same 100 game seeds for each of three independently trained tables.

| Policy | Wave | Bolt | Rock | Clap |
|---|---:|---:|---:|---:|
| Stand still | 96 / 10% | 63 / 4% | 12 / 0% | 38 / 0% |
| Random | 65 / 2% | 69 / 1% | 52 / 0% | 22 / 0% |
| Flee the nearest enemy | 126 / 14% | 74 / 1% | 112 / 6% | 53 / 0% |
| Evade and collect | 176 / 18% | 226 / 26% | 238 / 22% | 172 / 16% |
| Q-learning, base | 97 / 5% | 114 / 3% | 86 / 4% | 63 / 0% |
| Q-learning, orb | 88 / 5% | 109 / 3% | 89 / 3% | 56 / 0% |
| Q-learning, second enemy | 106 / 7% | 109 / 3% | 104 / 3% | 60 / 0% |

The evade-and-collect bot sums inverse distances to enemies within seven units. At a threat score of 0.6 or higher it steers away from enemies and avoids walls. Otherwise it heads for the nearest orb. The base Q-table drops the orb position and all but the nearest enemy. This gives the two policies different information even though both receive the same observations.

### Did more training help?

These are **validation** means in seconds, averaged over the four most recent checkpoints at each budget. The final evaluation above uses a different seed set.

| State encoding | 5M | 10M | 15M | 20M steps |
|---|---:|---:|---:|---:|
| Base | 86 | 91 | 89 | 93 |
| Orb | 81 | 85 | 88 | 90 |
| Second enemy | 85 | 92 | 96 | 99 |

Doubling training from 10M to 20M steps added between two and seven seconds to the displayed averages. The orb and second-enemy variants still left 19% and 16% of their respective states unvisited. The next experiment is to feed all 30 values into a DQN and test whether learning across similar situations helps.

[Learning curves](docs/img/q-curves.svg) · [State comparison](docs/img/q-states.svg) · [Detailed tables (KO)](docs/rl/results-detail.md)

### Balance checks

A rule for picking upgrade cards made fleeing look unusually effective for the Wave mage. That pattern disappeared with seeded random cards. In a separate 200-game balance check per character, the evade-and-collect bot survived five minutes in 17–20% of games. [Balance notes (KO)](docs/rl/balance.md)

## Roadmap

The game, environment, baseline bots and tabular movement experiments are complete. Planned experiments include DQN for movement, REINFORCE for card selection and PPO for joint decisions. Automated failure detection, replay and regression reporting are longer-term goals.

To regenerate the Korean tables and figures from the saved report, run `uv run python readme_results.py --readme ../README.ko.md` from `python`. Maintain the English summary separately.
