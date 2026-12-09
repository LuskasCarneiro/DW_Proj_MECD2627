## 5. Querying and Data Analysis

The analysis answers the six business questions of Section 1.2 with the queries in
[`sql/analysis_queries.sql`](../sql/analysis_queries.sql). They can all be run at once with
`.venv/bin/python sql/run_analysis.py`, which writes the results to `results/analysis_results.txt`.
The starter queries of [`sql/sample_olap_queries.sql`](../sql/sample_olap_queries.sql) (row counts,
SCD2 listings, final standings) are kept as validation queries.

Three conventions are used across the queries:

- **Clean lap:** a lap with a valid time (`is_accurate`, so no in/out laps), not deleted by race
  control, not run under Safety Car, VSC or Red Flag, and not lap 1 (standing start).
- **Wet lap:** a lap with rain reported by the weather station, or run on intermediate or wet tyres.
- **Pace index:** the lap time divided by the median clean dry lap of the same session. A value of
  1.000 is the median car of that session and 1.020 is 2% slower. This removes the effect of circuit
  length, so laps from different circuits and seasons can be averaged together.

The queries use the main OLAP operations: `ROLLUP` (Q1a, Q2b, Q5a), `GROUPING SETS` (Q2a, Q3a, Q3b),
window functions such as `RANK`, `ROW_NUMBER`, `LAG`, `FIRST_VALUE` and a running `SUM` (Q1a, Q2b,
Q4, Q5, Q6), pivoting with `FILTER` (Q1b), drill-down (Q1a → Q1b) and drill-across between the two
fact tables through the conformed dimensions (Q3b).

> **Note on goal 5.** The source (Jolpica) reports every retirement simply as `Retired`, without the
> cause, for all three seasons (Q5b). The split between mechanical failures and accidents is
> therefore not available. Goal 5 in Section 1.2 should read: *"Which constructors and seasons have
> the highest retirement (DNF) and classified-finish rates?"*

### 5.1 Pace and regulation evolution (Q1a, Q1b)

**Query.** Q1a computes, for every circuit present in all three seasons, the best lap, the median
clean lap and the median sector times per session type, and expresses each season as a % difference
from 2024 at the same circuit (`FIRST_VALUE` window). The results are rolled up by
`session category → season`. Q1b drills down to the fastest dry qualifying lap per circuit, pivoted
by season.

**Results.**

| Fastest qualifying lap, per circuit (Q1b) | Circuits | Median change | Range |
| :--- | ---: | ---: | ---: |
| 2025 vs 2024 | 19 | −0.39 s (−0.5%) | −3.0 s to +0.7 s |
| 2026 vs 2025 | 17 | +2.10 s (+2.9%) | +0.9 s to +5.3 s |

| Session (Q1a) | Season | Best lap vs 2024 | Median lap vs 2024 | Median speed trap (km/h) |
| :--- | :---: | ---: | ---: | ---: |
| Qualifying | 2024 | – | – | 310.4 |
| Qualifying | 2025 | −0.45% | −1.48% | 312.8 |
| Qualifying | 2026 | +2.71% | +4.62% | 296.4 |
| Race | 2024 | – | – | 303.6 |
| Race | 2025 | −1.04% | −0.79% | 306.6 |
| Race | 2026 | +0.89% | +0.34% | 304.9 |

The Q1b medians leave out four circuits where one of the qualifying sessions was run in wet or
mixed conditions or the circuit changed (Belgium 2024, Las Vegas 2025, São Paulo and Spain 2026),
because a single wet session changes the lap time by 10 to 20 seconds.

**Interpretation.**
- **2025 was the fastest season.** With stable regulations, the cars were faster than in 2024 at
  almost every circuit: the median circuit gained 0.4 s in qualifying, the median race lap was 0.8%
  faster, and the speed trap was 2–3 km/h higher. This is the expected effect of the last year of a
  rule set, when teams keep refining the same concept.
- **2026 reset the pace.** With the new regulations, the fastest qualifying lap was slower at every
  comparable circuit, by 2.1 s (2.9%) at the median circuit. The median qualifying lap was 4.6%
  slower than in 2024 and the qualifying speed trap fell by about 16 km/h (312.8 → 296.4). The loss
  is largest in sector 3 (+5.3% in qualifying).
- **The gap is much smaller in the race.** The 2026 median race lap is only 0.3% slower than in
  2024 and the race speed trap is almost the same (304.9 vs 303.6 km/h). The new cars lose mostly on
  a single qualifying lap at full power and much less at race pace.
- The sprint row of Q1a is based on a single circuit present in all three seasons, so it is not
  conclusive.

### 5.2 Tyre and pit strategy (Q2a, Q2b)

**Query.** Q2a works at stint level (driver + race + stint, at least 5 clean laps). For each stint it
computes the average pace index and the degradation, as the slope of lap time against tyre age
(`REGR_SLOPE`). Stints are then aggregated with `GROUPING SETS` by compound × track temperature band
and compound × weather. Q2b gives the median pit-lane time per constructor and season with a
`ROLLUP` and a `RANK` within each season.

**Results.**

| Compound | Stints | Avg stint (laps) | Pace index | Degradation (s/lap), cool track <25 °C | Degradation (s/lap), hot track ≥45 °C |
| :--- | ---: | ---: | ---: | ---: | ---: |
| SOFT | 626 | 16.7 | 0.9978 | −0.050 | +0.019 |
| MEDIUM | 1279 | 18.8 | 1.0009 | −0.051 | +0.022 |
| HARD | 1195 | 25.6 | 0.9972 | −0.031 | +0.012 |

| Season | Fastest median pit lane | Slowest median pit lane | All teams |
| :---: | :--- | :--- | ---: |
| 2024 | McLaren 22.80 s | Kick Sauber 24.30 s | 23.30 s |
| 2025 | Red Bull Racing 22.76 s | Williams 23.76 s | 23.13 s |
| 2026 | Mercedes 23.34 s | Cadillac 25.89 s | 24.12 s |

**Interpretation.**
- **Track temperature drives degradation.** On a cool track every dry compound gets faster during a
  stint (negative slope), because the fuel burn outweighs the tyre wear. On a hot track (≥45 °C)
  every compound gets slower, by 0.04–0.07 s per lap more than on a cool track. The hard tyre is the
  least sensitive.
- **Stint length follows the expected order:** hard stints are the longest (25.6 laps), then
  medium (18.8) and soft (16.7).
- **Pace by compound is almost the same in race conditions** (less than 0.4% apart), and the hard
  is not slower than the soft. This is a strategy effect: hard tyres are mostly used in the second
  half of the race, with less fuel, and the choice of compound depends on the team. Race data alone
  cannot isolate the pure speed of a compound without a fuel correction.
- **Intermediates** show a strong negative slope (−0.23 s/lap) and most intermediate stints are
  labelled "dry" by the rain sensor. These are drying tracks, where every lap is faster than the
  previous one.
- **Pit stops.** The top three teams of 2024 (McLaren, Mercedes, Red Bull) were within 0.1 s of each
  other. Red Bull was fastest in 2025 and fell to 5th in 2026, when Mercedes was fastest. The gap
  between the fastest and slowest team grew from 1.0 s in 2025 to 2.5 s in 2026, with the new
  Cadillac team the slowest, and the overall median rose by about 1 s. The median is used because
  some recorded times (12–18 s) are too short to be real full pit-lane times, and because
  drive-throughs and repairs would distort an average.

*Limitations:* the degradation slope includes fuel burn, so it is a "net" degradation.
`pit_duration_sec` is the full pit-lane time, so it also depends on the pit-lane length of the
circuits in each season's calendar.

### 5.3 Weather and track neutralisation (Q3a, Q3b, Q3c)

**Query.** Q3a compares every valid race lap with the median clean, green-flag, dry lap of the same
race, broken down by weather, track temperature band and track status (`GROUPING SETS`). Q3b is a
drill-across query: race conditions come from `fact_lap` (share of wet and neutralised laps, red
flags) and race outcomes come from `fact_championship_snapshot` (classified finishers, DNFs). The two
are joined on season and round. Q3c lists the wet and red-flagged races (8 races).

**Results.**

| Lap condition (Q3a) | Share of race laps | Slower than dry green lap |
| :--- | ---: | ---: |
| Safety Car | 0.83% | +44.5% |
| VSC deployed | 0.17% | +30.9% |
| Yellow flag | 2.44% | +33.2% |
| Wet | 2.60% | +3.6% |

| Races (Q3b) | Races | Starters classified | DNFs per race |
| :--- | ---: | ---: | ---: |
| Dry | 65 | 87.1% | 2.65 |
| Wet | 6 | 78.8% | 4.17 |
| With Safety Car / VSC | 46 | 82.8% | 3.57 |
| Without Safety Car / VSC | 25 | 93.4% | 1.32 |
| With red flag | 4 | 80.0% | 4.00 |

**Interpretation.**
- **Neutralisation has by far the biggest effect on lap time:** laps under Safety Car are about 45%
  slower than a normal lap and laps under VSC about 31% slower. Laps under yellow flags are also
  much slower, because they include the laps where an incident happens.
- **Rain costs less than expected (about 3.6%)**, because the comparison is made inside the same
  race. Races that were wet from start to finish have no dry reference and are not included, so
  this value mostly reflects light rain and drying tracks.
- **Track temperature has almost no effect on lap pace inside a race** (0.0–0.2%). It does matter
  for tyre degradation (Section 5.2).
- **Disrupted races finish with fewer cars.** Wet races had 79% of the starters classified against
  87% in dry races, and red-flagged races 80%. Races with a Safety Car or VSC had 3.6 DNFs on
  average, against 1.3 without. The direction of cause is not one-way: retirements and crashes are
  often what brings out the Safety Car. The wet and red-flag samples are small (6 and 4 races).

### 5.4 Championship progression (Q4a, Q4b, Q4c)

**Query.** Q4a ranks the drivers after every round (`ROW_NUMBER` over `cumulative_points`) and
shows the leader, the runner-up, the gap and the lead changes (`LAG`). Because `cumulative_points`
is semi-additive, it is only compared between drivers of the same round and never summed over
rounds. Q4b rebuilds the constructors' championship from the additive `points_scored_in_round`
with a running `SUM` window, grouped by `team_id` so that a rebrand stays one team. Q4c summarises
each season.

**Results.**

| Season | Drivers' champion | Leaders | Lead changes | Leads for good from round | Final margin | Constructors' champion (margin) |
| :---: | :--- | ---: | ---: | ---: | ---: | :--- |
| 2024 | Max Verstappen | 1 | 0 | 1 | 63 | McLaren (14) |
| 2025 | Lando Norris | 2 | 2 | 20 | 2 | McLaren (364) |
| 2026 | Andrea Kimi Antonelli | 2 | 1 | 3 | 101 | Mercedes (191) |

**Interpretation.**
- **2025 was the closest title fight.** Norris led the first 4 rounds, Piastri led from round 5 to
  round 19, and Norris took the lead back in Mexico (round 20) and kept it to the end. The final
  margin was only 2 points, with Verstappen second, and the gap was as small as 1 point after
  round 5. In the constructors' championship McLaren led from round 2 and won by 364 points.
- **2024: one driver, two stories.** Verstappen led the drivers' championship in all 24 rounds.
  In the constructors' championship, however, Red Bull's lead shrank from 71 points (round 12) to 8
  (round 16), McLaren took the lead at round 17 (Azerbaijan) and won by 14 points over Ferrari.
  Red Bull's points depended mostly on one driver, while both McLaren drivers scored.
- **2026: the new regulations favoured Mercedes.** Russell led the first two rounds, Antonelli took
  the lead at round 3 and won by 101 points. Mercedes led the constructors' championship in every
  round and finished 191 points ahead of Ferrari.

### 5.5 Reliability and finish outcomes (Q5a, Q5b)

**Query.** Q5a gives, per constructor and season, the % of race entries that finished on the lead
lap, were lapped, retired (DNF) or were disqualified/did not start, with a `ROLLUP` for season
totals and a `RANK` of the DNF rate. Rows of drivers who did not take part in a round are excluded.
Q5b shows the finish categories per season.

**Results.**

| Season | Lead lap | Lapped | DNF | Highest DNF rate | Lowest DNF rate |
| :---: | ---: | ---: | ---: | :--- | :--- |
| 2024 | 59.9% | 28.8% | 10.2% | Williams 23.4% | McLaren 0.0% |
| 2025 | 68.9% | 18.6% | 10.6% | Williams 16.7% | Red Bull, McLaren 6.3% |
| 2026 | 51.8% | 28.9% | 17.6% | Aston Martin 50.0% | Mercedes, Ferrari, McLaren 8.7% |

**Interpretation.**
- **Reliability got much worse in 2026.** The DNF rate went from about 10% in 2024 and 2025 to
  17.6% in 2026, and the share of cars finishing on the lead lap fell from 68.9% to 51.8%. This is
  consistent with the first year of new cars and power units, and with a bigger performance spread
  between teams.
- **Aston Martin (50% DNF) and the new Cadillac team (37%) were the least reliable in 2026.**
  Mercedes, Ferrari and McLaren stayed under 9%.
- **Williams had the highest DNF rate in both 2024 and 2025.** McLaren did not retire once in 2024.
- **Reliability and competitiveness go together:** the top teams finish 81–98% of their races on the
  lead lap, while the teams at the back are often lapped.
- **Data limitation:** Q5b shows that every retirement is recorded with the same status, so
  mechanical failures and accidents cannot be separated (see the note at the start of Section 5).

### 5.6 Historical attribution with SCD Type 2 (Q6a, Q6b)

**Query.** Q6a selects the drivers whose results are attributed to more than one team and compares
their points per start, average finish and race pace before and after the move (`LAG`). Q6b does
the same for constructors with more than one name in `dim_team` (rebrands), grouping by the
surrogate `team_key`, which is one version of the team. Because the facts keep the surrogate keys
that were valid when they happened, every lap and every result stays attributed to the right team,
and no history is overwritten.

**Results.**

| Driver (Q6a) | Before | After | Points per start | Race pace vs field |
| :--- | :--- | :--- | ---: | ---: |
| Lewis Hamilton | Mercedes (2024) | Ferrari (2025–26) | 9.29 → 9.34 | −0.65% → −0.85% |
| Carlos Sainz | Ferrari (2024) | Williams (2025–26) | 12.61 → 1.63 | −0.89% → +0.46% |
| Isack Hadjar | Racing Bulls (2025) | Red Bull Racing (2026) | 2.13 → 6.50 | +0.30% → −0.76% |
| Sergio Pérez | Red Bull Racing (2024) | Cadillac (2026) | 6.33 → 0.00 | −0.46% → +1.92% |
| Esteban Ocon | Alpine (2024) | Haas (2025–26) | 1.00 → 1.07 | +0.73% → +0.54% |
| Nico Hülkenberg | Haas (2024) | Sauber / Audi (2025–26) | 1.71 → 1.44 | +0.25% → +0.41% |

| Team version (Q6b) | Valid from | Rounds | Points per round | Average finish | Race pace vs field |
| :--- | :--- | ---: | ---: | ---: | ---: |
| RB | 2024-02-29 | 24 | 1.92 | 13.3 | +0.59% |
| Racing Bulls | 2025-03-14 | 47 | 4.43 | 11.7 | +0.26% |
| Kick Sauber | 2024-02-29 | 48 | 1.54 | 14.6 | +0.74% |
| Audi | 2026-03-06 | 23 | 1.26 | 12.9 | +0.35% |

**Interpretation.**
- **The car decides most of the result.** Drivers who moved to a faster car gained (Hadjar tripled
  his points per start at Red Bull) and drivers who moved to a slower car lost (Sainz fell from
  12.6 to 1.6 points per start at Williams, Pérez scored nothing at Cadillac). Their race pace
  relative to the field moved by 1.0–2.4 percentage points in the same direction as the car.
- **Moves between similar cars change little.** Hamilton's points per start and pace were almost the
  same at Mercedes and at Ferrari, and Ocon's were almost the same at Alpine and at Haas.
- **Mid-season swaps are attributed correctly.** Q6a also lists Lawson and Tsunoda, who swapped
  between Red Bull Racing and Racing Bulls during 2025, and reserves such as Bearman (one Ferrari
  start in 2024). Each of their results counts for the team they drove for in that round.
- **Rebrands (Q6b).** After RB became Racing Bulls (2025) the team scored more than twice as many
  points per round (1.92 → 4.43). After Kick Sauber became Audi (2026) the team got closer to the
  field in race pace (+0.74% → +0.35%) and finished higher on average, but scored slightly fewer
  points per round, with 11 teams fighting for the same points. Both rebrands happened at the start
  of a season (Audi's together with the new regulations), so the change cannot be attributed to the
  rebrand alone.
- **SCD2 is what makes this comparison possible.** With an SCD Type 1 dimension the team of a
  driver, or the name of a team, would be overwritten, and all of Hamilton's 2024 results would
  appear under Ferrari. With SCD2 each fact keeps the version that was valid at the time.

### 5.7 Limitations

- **Driver and team matching.** The first version of the ETL created duplicate drivers because the
  two APIs spell some names differently, and false SCD2 versions when a team name was missing.
  This was fixed before the analysis: drivers are now identified by the Jolpica `driverId` and
  teams by a canonical `team_id` (Section 4), so Q6a only shows real team changes.
- **Retirement causes.** Every retirement in the source has the same status (`Retired`), so the
  mechanical vs accident split of goal 5 cannot be computed: those categories are always 0.
- **Unused or partial columns.** `fact_lap.speed_fl` was removed (the source has no finish-line
  speed). `position` is stored but not used in this analysis, and `is_deleted` is a best-effort
  flag read from race control messages, used only to filter laps.
- **Wet sessions.** The rain flag of the weather station misses some wet sessions, which is why the
  "wet lap" definition also uses the tyre compound, and why four circuits were left out of the
  qualifying comparison of Q1b.
- **Event names.** In 2026 two different rounds (7 and 14) are both named "Spanish Grand Prix";
  the queries group by circuit, not by event name, wherever circuits are compared.
