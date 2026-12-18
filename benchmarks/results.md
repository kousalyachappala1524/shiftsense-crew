| System | Constraint violation rate | Mean recovery latency | Reserve utilization | Escalated |
|---|---:|---:|---:|---:|
| Rule-of-thumb scheduler (no validator) | 65.0% | 1.3 ms | 11.2% | 0 |
| ShiftSense (DGCA guardrail + LangGraph recovery) | 0.0% | 576.0 ms | 8.8% | 0 |

_20 cases, case seed 2026, roster seeds [7, 11, 19, 23], Python 3.13.14, generated 2026-12-01T06:37:44+00:00._

| # | Event | Rules broken by the delay |
|---|---|---|
| 1 | Dense fog at DEL, Wed 16 Dec 19:30-23:59: arrivals into DEL held 120 min (roster seed 7) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 2 | ATC flow control at BOM, Thu 17 Dec 19:00-23:00: departures held 75 min (roster seed 7) | DGCA-NIGHT-LANDINGS |
| 3 | Fog at DEL, Fri 18 Dec 04:00-09:30: departures delayed 240 min (cascading) (roster seed 7) | DGCA-FDP |
| 4 | ATC flow control at DEL, Wed 16 Dec 16:00-22:00: departures held 180 min (roster seed 11) | DGCA-DUTY-PERIOD, DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 5 | Runway closure at BLR, Fri 18 Dec 17:00-22:00: arrivals held 240 min (roster seed 19) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 6 | ATC flow control at HYD, Fri 18 Dec 20:00-22:00: arrivals held 180 min (roster seed 19) | DGCA-NIGHT-LANDINGS |
| 7 | Thunderstorms at BOM, Fri 18 Dec 19:00-00:00: arrivals held 120 min (roster seed 19) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 8 | Runway closure at BLR, Thu 17 Dec 16:00-22:00: departures held 240 min (roster seed 23) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 9 | Fog at DEL, Sat 19 Dec 22:00-03:00: arrivals held 180 min (roster seed 19) | DGCA-DUTY-PERIOD, DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 10 | ATC flow control at HYD, Fri 18 Dec 14:00-20:00: arrivals held 120 min (roster seed 19) | DGCA-NIGHT-LANDINGS |
| 11 | ATC flow control at BOM, Sat 19 Dec 22:00-04:00: arrivals held 90 min (roster seed 11) | DGCA-NIGHT-LANDINGS |
| 12 | Runway closure at DEL, Mon 14 Dec 14:00-20:00: departures held 150 min (roster seed 7) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 13 | Runway closure at HYD, Fri 18 Dec 18:00-23:00: departures held 180 min (roster seed 23) | DGCA-DUTY-PERIOD, DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 14 | Thunderstorms at BOM, Thu 17 Dec 04:00-10:00: departures held 240 min (roster seed 19) | DGCA-FDP |
| 15 | Fog at DEL, Tue 15 Dec 21:00-00:00: arrivals held 120 min (roster seed 19) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 16 | ATC flow control at BLR, Sun 20 Dec 16:00-20:00: departures held 240 min (roster seed 19) | DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 17 | Fog at DEL, Mon 14 Dec 02:00-07:00: arrivals held 180 min (roster seed 23) | DGCA-FDP |
| 18 | ATC flow control at BOM, Fri 18 Dec 21:00-03:00: departures held 240 min (roster seed 11) | DGCA-DUTY-PERIOD, DGCA-FDP, DGCA-NIGHT-LANDINGS |
| 19 | Thunderstorms at BOM, Mon 14 Dec 00:00-05:00: arrivals held 240 min (roster seed 23) | DGCA-FDP |
| 20 | Fog at DEL, Mon 14 Dec 21:00-03:00: arrivals held 150 min (roster seed 11) | DGCA-DUTY-PERIOD, DGCA-FDP, DGCA-NIGHT-LANDINGS |
