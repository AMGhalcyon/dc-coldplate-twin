# Annual simulation, policy C (v1)

Model-estimated, under stated assumptions (SPEC §12); not a real-world saving. C2 is evaluated from the room dew point (the outdoor dew point, D28), not from RH_room.

**1 of 105120 problems are not clean. No annual total is published until the owner decides (D40).**

| site | workload | w_class | reason | hours |
|---|---|---|---|---|
| phoenix | inference | W40 | optimizer: not_verified | 1 |

All of them, with excess and history: `policy_c_v1_not_clean.csv`. The first 20:

| site | workload | w_class | time_local | reason | z | violations | history |
|---|---|---|---|---|---|---|---|
| phoenix | inference | W40 | 2025-08-30 21:00:00 | optimizer: not_verified | 4.645 | {"C1": 0.0018682665563147793} | [{"z": 1.645, "x": [39.99999999999989, 0.4146814891823082, 0.4010620846397513], "violations": {"C1": 0.007959705630426583}}, {"z": 2.145, "x": [39.9999999999952, 0.41473511597315205, 0.40107716260722837], "violations": {"C1": 0.006936612030841616}}, {"z": 2.645, "x": [39.99999999999711, 0.41479025779858814, 0.401092108294501], "violations": {"C1": 0.005915547821331302}}, {"z": 3.145, "x": [39.99999999996302, 0.41480365452781254, 0.4011095749700745], "violations": {"C1": 0.004905360589035013}}, {"z": 3.645, "x": [39.999999999983004, 0.41484994975474654, 0.4011249904768999], "violations": {"C1": 0.003890357324948468}}, {"z": 4.145, "x": [39.99999999995538, 0.4148091587306018, 0.4011458077921328], "violations": {"C1": 0.0028900374083207225}}, {"z": 4.645, "x": [39.99999999999526, 0.41487055001079187, 0.4011603658328997], "violations": {"C1": 0.0018682665563147793}}] |
