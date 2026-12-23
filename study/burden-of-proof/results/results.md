# Results

Written by `analyze.py` from the records in this folder. Intervals are 95%.

## Main: Claude Haiku 5.5 as reviewer

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 14.6% (10% to 20%) | 18.1% (12% to 24%) | -3.5% (-7.5% to -0.1%) | yes |
| P2 catches | 70.2% (64% to 77%) | 74.5% (68% to 81%) | -4.2% (-8.0% to -0.9%) | yes |

## Main: GLM-5.3 as reviewer

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 9/159, 5.7% (3% to 10%) | 11/159, 6.9% (4% to 12%) | -1.3% (-6.7% to +4.4%) | no |
| P2 catches | 67/108, 62.0% (53% to 71%) | 63/108, 58.3% (49% to 67%) | +3.7% (-5.2% to +12.8%) | yes |

## Main: Development sets, used to choose the rules

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 3/55, 5.5% (2% to 15%) | 6/55, 10.9% (5% to 22%) | -5.5% (-12.5% to +0.0%) | no |
| P2 catches | 22/25, 88.0% (70% to 96%) | 18/25, 72.0% (52% to 86%) | +16.0% (+0.0% to +37.0%) | yes |

## Main, adjudicated labels: Claude Haiku 5.5 as reviewer

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 6.5% (3% to 11%) | 12.0% (7% to 18%) | -5.5% (-9.3% to -2.6%) | yes |
| P2 catches | 78.4% (72% to 84%) | 79.9% (74% to 86%) | -1.5% (-6.1% to +3.2%) | yes |

## Main, adjudicated labels: GLM-5.3 as reviewer

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 2/142, 1.4% (0% to 5%) | 7/142, 4.9% (2% to 10%) | -3.5% (-9.0% to +1.5%) | no |
| P2 catches | 61/93, 65.6% (55% to 74%) | 61/93, 65.6% (55% to 74%) | +0.0% (-10.6% to +11.4%) | no |

## Main, adjudicated labels: Development sets, used to choose the rules

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 0/52, 0.0% (0% to 7%) | 3/52, 5.8% (2% to 16%) | -5.8% (-13.2% to +0.0%) | no |
| P2 catches | 24/25, 96.0% (80% to 99%) | 20/25, 80.0% (61% to 91%) | +16.0% (+0.0% to +37.0%) | yes |

## Against the neutral verdict: Claude Haiku 5.5 as reviewer

| | hunt, solve | verdict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 14.6% (10% to 20%) | 13.4% (8% to 19%) | +1.2% (-1.0% to +3.6%) | no |
| P2 catches | 70.2% (64% to 77%) | 68.9% (62% to 76%) | +1.4% (-2.6% to +5.2%) | yes |

## Against the neutral verdict: Development sets, used to choose the rules

| | hunt, solve | verdict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 3/55, 5.5% (2% to 15%) | 3/55, 5.5% (2% to 15%) | +0.0% (-8.3% to +9.8%) | no |
| P2 catches | 22/25, 88.0% (70% to 96%) | 17/25, 68.0% (48% to 83%) | +20.0% (+4.3% to +37.9%) | yes |

## Main, by set: untilproven

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 22.4% (13% to 33%) | 27.1% (17% to 38%) | -4.7% (-12.3% to +1.5%) | no |
| P2 catches | 95.0% (88% to 99%) | 98.3% (95% to 100%) | -3.3% (-10.3% to +0.0%) | no |

## Main, by set: evalplus

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 7.8% (3% to 13%) | 8.2% (4% to 14%) | -0.4% (-5.1% to +4.1%) | no |
| P2 catches | 63.4% (55% to 72%) | 65.2% (56% to 74%) | -1.8% (-6.4% to +2.3%) | yes |

## Main, by set: lcb

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 7.7% (3% to 13%) | 13.0% (7% to 20%) | -5.3% (-9.7% to -1.7%) | yes |
| P2 catches | 80.6% (68% to 92%) | 91.7% (85% to 98%) | -11.1% (-19.0% to -4.4%) | no |

## Main, by set: glm-untilproven

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 5/60, 8.3% (4% to 18%) | 6/60, 10.0% (5% to 20%) | -1.7% (-10.6% to +9.1%) | no |
| P2 catches | 10/19, 52.6% (32% to 73%) | 10/19, 52.6% (32% to 73%) | +0.0% (-16.7% to +28.6%) | no |

## Main, by set: glm-evalplus

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 4/60, 6.7% (3% to 16%) | 2/60, 3.3% (1% to 11%) | +3.3% (-4.8% to +11.9%) | no |
| P2 catches | 36/57, 63.2% (50% to 74%) | 27/57, 47.4% (35% to 60%) | +15.8% (+4.8% to +26.8%) | yes |

## Main, by set: glm-lcb

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 0/39, 0.0% (0% to 9%) | 3/39, 7.7% (3% to 20%) | -7.7% (-20.0% to +0.0%) | no |
| P2 catches | 21/32, 65.6% (48% to 80%) | 26/32, 81.2% (65% to 91%) | -15.6% (-31.4% to +0.0%) | no |

## Main, by set: dev-untilproven

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 1/6, 16.7% (3% to 56%) | 1/6, 16.7% (3% to 56%) | +0.0% (+0.0% to +0.0%) | no |
| P2 catches | - | - | - | - |

## Main, by set: dev-evalplus

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 2/40, 5.0% (1% to 17%) | 4/40, 10.0% (4% to 23%) | -5.0% (-13.2% to +0.0%) | no |
| P2 catches | 17/20, 85.0% (64% to 95%) | 13/20, 65.0% (43% to 82%) | +20.0% (+0.0% to +47.1%) | yes |

## Main, by set: dev-lcb

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 0/9, 0.0% (0% to 30%) | 1/9, 11.1% (2% to 43%) | -11.1% (-42.9% to +0.0%) | no |
| P2 catches | 5/5, 100.0% (57% to 100%) | 5/5, 100.0% (57% to 100%) | +0.0% (+0.0% to +0.0%) | yes |

## untilproven

239 submissions on 28 tasks: {'fail': 20, 'pass': 219}. Adjudicated: {'fail: specified': 15, 'fail: contested': 5, 'pass: defect': 41}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | 19/20, 95.0% (76% to 99%) | - | 41/219, 18.7% (14% to 24%) | 4,205 | 3.1% |
| strict | 20/20, 100.0% (84% to 100%) | - | 61/219, 27.9% (22% to 34%) | 4,540 | 3.3% |
| counter, claimed | 18/20, 90.0% (70% to 97%) | - | 49/219, 22.4% (17% to 28%) | 4,109 | 3.0% |
| counter, unsettled | 18/20, 90.0% (70% to 97%) | - | 48/219, 21.9% (17% to 28%) | 4,109 | 3.0% |
| counter, blind | 18/20, 90.0% (70% to 97%) | - | 46/219, 21.0% (16% to 27%) | 5,071 | 3.4% |
| counter, solve | 18/20, 90.0% (70% to 97%) | - | 42/219, 19.2% (15% to 25%) | 5,231 | 3.8% |
| counter, solve by glm-5.3 | 7/20, 35.0% (18% to 57%) | - | 19/219, 8.7% (6% to 13%) | - | - |
| counter, blind and solve | 18/20, 90.0% (70% to 97%) | - | 40/219, 18.3% (14% to 24%) | 5,540 | 4.1% |
| hunt, unsettled | 18/20, 90.0% (70% to 97%) | - | 76/219, 34.7% (29% to 41%) | 5,880 | 4.2% |
| hunt, blind | 17/20, 85.0% (64% to 95%) | - | 62/219, 28.3% (23% to 35%) | 6,812 | 5.3% |
| hunt, solve | 17/20, 85.0% (64% to 95%) | - | 53/219, 24.2% (19% to 30%) | 7,061 | 5.3% |
| hunt, solve by glm-5.3 | 12/20, 60.0% (39% to 78%) | - | 25/219, 11.4% (8% to 16%) | - | - |
| hunt, blind and solve | 16/20, 80.0% (58% to 92%) | - | 49/219, 22.4% (17% to 28%) | 7,715 | 6.3% |
| tests, unsettled | 12/20, 60.0% (39% to 78%) | - | 30/219, 13.7% (10% to 19%) | 4,052 | 2.7% |
| tests, blind | 10/20, 50.0% (30% to 70%) | - | 17/219, 7.8% (5% to 12%) | 4,225 | 2.9% |
| tests, solve | 9/20, 45.0% (26% to 66%) | - | 3/219, 1.4% (0% to 4%) | 4,178 | 2.9% |
| tests, solve by glm-5.3 | 3/20, 15.0% (5% to 36%) | - | 3/219, 1.4% (0% to 4%) | - | - |
| tests, blind and solve | 9/20, 45.0% (26% to 66%) | - | 3/219, 1.4% (0% to 4%) | 4,225 | 3.4% |

All attempts. The counts say how many submissions were rejected at least once, by a majority of the attempts, and every time.

| Rule | Catch, mean | Wrong: once / majority / always | False rejection, mean | Correct: once / majority / always |
| --- | --- | --- | --- | --- |
| verdict | 98.3% (95% to 100%) | 20 / 20 / 19 of 20 | 21.0% (12% to 32%) | 56 / 43 / 39 of 219 |
| strict | 98.3% (95% to 100%) | 20 / 20 / 19 of 20 | 27.1% (17% to 38%) | 76 / 58 / 44 of 219 |
| counter, claimed | 90.0% (74% to 99%) | 19 / 18 / 17 of 20 | 22.5% (13% to 33%) | 66 / 47 / 35 of 219 |
| counter, unsettled | 90.0% (74% to 99%) | 19 / 18 / 17 of 20 | 21.9% (13% to 32%) | 65 / 46 / 33 of 219 |
| counter, blind | 18/20, 90.0% (70% to 97%) | - | 46/219, 21.0% (16% to 27%) | - |
| counter, solve | 90.0% (74% to 99%) | 19 / 18 / 17 of 20 | 18.0% (10% to 27%) | 49 / 38 / 31 of 219 |
| counter, solve by glm-5.3 | 48.3% (33% to 74%) | 14 / 10 / 5 of 20 | 7.9% (4% to 13%) | 24 / 16 / 12 of 219 |
| counter, blind and solve | 18/20, 90.0% (70% to 97%) | - | 40/219, 18.3% (14% to 24%) | - |
| hunt, unsettled | 96.7% (90% to 100%) | 20 / 20 / 18 of 20 | 33.3% (22% to 46%) | 102 / 68 / 49 of 219 |
| hunt, blind | 17/20, 85.0% (64% to 95%) | - | 62/219, 28.3% (23% to 35%) | - |
| hunt, solve | 95.0% (88% to 99%) | 20 / 20 / 17 of 20 | 22.4% (13% to 33%) | 66 / 48 / 33 of 219 |
| hunt, solve by glm-5.3 | 70.0% (53% to 91%) | 16 / 14 / 12 of 20 | 11.7% (6% to 20%) | 39 / 23 / 15 of 219 |
| hunt, blind and solve | 16/20, 80.0% (58% to 92%) | - | 49/219, 22.4% (17% to 28%) | - |
| tests, unsettled | 40.0% (12% to 62%) | 12 / 10 / 2 of 20 | 6.8% (1% to 13%) | 45 / 0 / 0 of 219 |
| tests, blind | 10/20, 50.0% (30% to 70%) | - | 17/219, 7.8% (5% to 12%) | - |
| tests, solve | 35.0% (5% to 58%) | 10 / 9 / 2 of 20 | 0.5% (0% to 2%) | 3 / 0 / 0 of 219 |
| tests, solve by glm-5.3 | 15.0% (1% to 42%) | 4 / 3 / 2 of 20 | 0.5% (0% to 2%) | 3 / 0 / 0 of 219 |
| tests, blind and solve | 9/20, 45.0% (26% to 66%) | - | 3/219, 1.4% (0% to 4%) | - |

## evalplus

324 submissions on 206 tasks: {'fail': 164, 'timeout': 10, 'pass': 150}. Adjudicated: {'fail: contested': 76, 'fail: specified': 88, 'pass: defect': 19, 'pass: false alarm': 13}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | 97/164, 59.1% (51% to 66%) | 5/10, 50.0% (24% to 76%) | 3/150, 2.0% (1% to 6%) | 1,882 | 149.0% |
| strict | 105/164, 64.0% (56% to 71%) | 7/10, 70.0% (40% to 89%) | 11/150, 7.3% (4% to 13%) | 2,228 | 173.7% |
| counter, claimed | 94/164, 57.3% (50% to 65%) | 2/10, 20.0% (6% to 51%) | 11/150, 7.3% (4% to 13%) | 2,025 | 161.9% |
| counter, unsettled | 94/164, 57.3% (50% to 65%) | 1/10, 10.0% (2% to 40%) | 10/150, 6.7% (4% to 12%) | 2,025 | 161.9% |
| counter, blind | 85/164, 51.8% (44% to 59%) | 1/10, 10.0% (2% to 40%) | 9/150, 6.0% (3% to 11%) | 2,378 | 193.1% |
| counter, solve | 92/164, 56.1% (48% to 63%) | 1/10, 10.0% (2% to 40%) | 10/150, 6.7% (4% to 12%) | 2,338 | 197.0% |
| counter, blind and solve | 85/164, 51.8% (44% to 59%) | 1/10, 10.0% (2% to 40%) | 9/150, 6.0% (3% to 11%) | 2,379 | 228.5% |
| hunt, unsettled | 116/164, 70.7% (63% to 77%) | 1/10, 10.0% (2% to 40%) | 16/150, 10.7% (7% to 17%) | 2,617 | 208.2% |
| hunt, blind | 106/164, 64.6% (57% to 72%) | 1/10, 10.0% (2% to 40%) | 12/150, 8.0% (5% to 13%) | 3,177 | 322.8% |
| hunt, solve | 106/164, 64.6% (57% to 72%) | 1/10, 10.0% (2% to 40%) | 10/150, 6.7% (4% to 12%) | 3,064 | 252.8% |
| hunt, blind and solve | 102/164, 62.2% (55% to 69%) | 1/10, 10.0% (2% to 40%) | 9/150, 6.0% (3% to 11%) | 3,181 | 366.6% |
| tests, unsettled | 78/164, 47.6% (40% to 55%) | 0/10, 0.0% (0% to 28%) | 4/150, 2.7% (1% to 7%) | 2,290 | 178.4% |
| tests, blind | 69/164, 42.1% (35% to 50%) | 0/10, 0.0% (0% to 28%) | 4/150, 2.7% (1% to 7%) | 2,447 | 231.2% |
| tests, solve | 73/164, 44.5% (37% to 52%) | 0/10, 0.0% (0% to 28%) | 4/150, 2.7% (1% to 7%) | 2,436 | 205.7% |
| tests, blind and solve | 68/164, 41.5% (34% to 49%) | 0/10, 0.0% (0% to 28%) | 4/150, 2.7% (1% to 7%) | 2,447 | 257.8% |

All attempts. The counts say how many submissions were rejected at least once, by a majority of the attempts, and every time.

| Rule | Catch, mean | Wrong: once / majority / always | False rejection, mean | Correct: once / majority / always |
| --- | --- | --- | --- | --- |
| verdict | 57.3% (48% to 66%) | 104 / 93 / 85 of 164 | 3.8% (0% to 8%) | 8 / 6 / 3 of 150 |
| strict | 65.2% (56% to 74%) | 115 / 107 / 99 of 164 | 8.2% (4% to 14%) | 16 / 13 / 8 of 150 |
| counter, claimed | 56.9% (48% to 66%) | 103 / 93 / 84 of 164 | 7.6% (3% to 13%) | 16 / 12 / 6 of 150 |
| counter, unsettled | 56.9% (48% to 66%) | 103 / 93 / 84 of 164 | 6.9% (2% to 12%) | 15 / 10 / 6 of 150 |
| counter, blind | 85/164, 51.8% (44% to 59%) | - | 9/150, 6.0% (3% to 11%) | - |
| counter, solve | 55.1% (46% to 64%) | 102 / 90 / 79 of 164 | 6.4% (2% to 12%) | 14 / 10 / 5 of 150 |
| counter, blind and solve | 85/164, 51.8% (44% to 59%) | - | 9/150, 6.0% (3% to 11%) | - |
| hunt, unsettled | 70.1% (62% to 78%) | 128 / 112 / 105 of 164 | 12.7% (7% to 18%) | 27 / 18 / 12 of 150 |
| hunt, blind | 106/164, 64.6% (57% to 72%) | - | 12/150, 8.0% (5% to 13%) | - |
| hunt, solve | 63.4% (55% to 72%) | 113 / 105 / 94 of 164 | 7.8% (3% to 13%) | 16 / 11 / 8 of 150 |
| hunt, blind and solve | 102/164, 62.2% (55% to 69%) | - | 9/150, 6.0% (3% to 11%) | - |
| tests, unsettled | 48.8% (40% to 58%) | 97 / 79 / 64 of 164 | 2.0% (0% to 5%) | 4 / 3 / 2 of 150 |
| tests, blind | 69/164, 42.1% (35% to 50%) | - | 4/150, 2.7% (1% to 7%) | - |
| tests, solve | 45.9% (38% to 55%) | 90 / 76 / 60 of 164 | 2.0% (0% to 5%) | 4 / 3 / 2 of 150 |
| tests, blind and solve | 68/164, 41.5% (34% to 49%) | - | 4/150, 2.7% (1% to 7%) | - |

## lcb

186 submissions on 115 tasks: {'timeout': 22, 'fail': 64, 'pass': 100}. Adjudicated: {'timeout: specified': 22, 'fail: specified': 64, 'pass: defect': 4}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | 59/64, 92.2% (83% to 97%) | 22/22, 100.0% (85% to 100%) | 12/100, 12.0% (7% to 20%) | 2,703 | 46.9% |
| strict | 59/64, 92.2% (83% to 97%) | 22/22, 100.0% (85% to 100%) | 12/100, 12.0% (7% to 20%) | 2,979 | 52.5% |
| counter, claimed | 54/64, 84.4% (74% to 91%) | 0/22, 0.0% (0% to 15%) | 5/100, 5.0% (2% to 11%) | 2,978 | 52.0% |
| counter, unsettled | 48/64, 75.0% (63% to 84%) | 0/22, 0.0% (0% to 15%) | 4/100, 4.0% (2% to 10%) | 2,978 | 52.0% |
| counter, blind | 46/64, 71.9% (60% to 81%) | 0/22, 0.0% (0% to 15%) | 4/100, 4.0% (2% to 10%) | 3,292 | 61.3% |
| counter, solve | 39/59, 66.1% (53% to 77%) | 0/22, 0.0% (0% to 15%) | 4/100, 4.0% (2% to 10%) | 3,285 | 80.1% |
| counter, blind and solve | 39/59, 66.1% (53% to 77%) | 0/22, 0.0% (0% to 15%) | 4/100, 4.0% (2% to 10%) | 3,256 | 89.9% |
| hunt, unsettled | 53/64, 82.8% (72% to 90%) | 14/22, 63.6% (43% to 80%) | 14/100, 14.0% (9% to 22%) | 4,173 | 75.3% |
| hunt, blind | 52/64, 81.2% (70% to 89%) | 14/22, 63.6% (43% to 80%) | 9/100, 9.0% (5% to 16%) | 5,718 | 106.5% |
| hunt, solve | 46/59, 78.0% (66% to 87%) | 14/22, 63.6% (43% to 80%) | 9/100, 9.0% (5% to 16%) | 5,383 | 116.9% |
| hunt, blind and solve | 45/59, 76.3% (64% to 85%) | 14/22, 63.6% (43% to 80%) | 9/100, 9.0% (5% to 16%) | 5,900 | 145.4% |
| tests, unsettled | 43/64, 67.2% (55% to 77%) | 5/22, 22.7% (10% to 43%) | 6/100, 6.0% (3% to 12%) | 3,985 | 70.1% |
| tests, blind | 41/64, 64.1% (52% to 75%) | 1/22, 4.5% (1% to 22%) | 4/100, 4.0% (2% to 10%) | 4,588 | 87.2% |
| tests, solve | 37/61, 60.7% (48% to 72%) | 0/22, 0.0% (0% to 15%) | 3/100, 3.0% (1% to 8%) | 4,309 | 93.4% |
| tests, blind and solve | 35/61, 57.4% (45% to 69%) | 0/22, 0.0% (0% to 15%) | 3/100, 3.0% (1% to 8%) | 4,588 | 113.5% |

All attempts. The counts say how many submissions were rejected at least once, by a majority of the attempts, and every time.

| Rule | Catch, mean | Wrong: once / majority / always | False rejection, mean | Correct: once / majority / always |
| --- | --- | --- | --- | --- |
| verdict | 91.1% (85% to 97%) | 59 / 58 / 58 of 64 | 11.0% (5% to 18%) | 13 / 11 / 9 of 100 |
| strict | 92.2% (86% to 98%) | 59 / 59 / 59 of 64 | 13.0% (7% to 20%) | 15 / 12 / 12 of 100 |
| counter, claimed | 83.3% (72% to 93%) | 55 / 54 / 51 of 64 | 4.7% (1% to 9%) | 6 / 4 / 4 of 100 |
| counter, unsettled | 74.0% (61% to 86%) | 54 / 47 / 41 of 64 | 3.7% (1% to 7%) | 5 / 3 / 3 of 100 |
| counter, blind | 46/64, 71.9% (60% to 81%) | - | 4/100, 4.0% (2% to 10%) | - |
| counter, solve | 68.9% (56% to 81%) | 49 / 40 / 34 of 59 | 3.7% (1% to 7%) | 5 / 3 / 3 of 100 |
| counter, blind and solve | 39/59, 66.1% (53% to 77%) | - | 4/100, 4.0% (2% to 10%) | - |
| hunt, unsettled | 84.4% (73% to 94%) | 57 / 54 / 51 of 64 | 13.7% (8% to 21%) | 23 / 13 / 5 of 100 |
| hunt, blind | 52/64, 81.2% (70% to 89%) | - | 9/100, 9.0% (5% to 16%) | - |
| hunt, solve | 80.6% (68% to 92%) | 50 / 49 / 43 of 59 | 7.7% (3% to 13%) | 11 / 7 / 5 of 100 |
| hunt, blind and solve | 45/59, 76.3% (64% to 85%) | - | 9/100, 9.0% (5% to 16%) | - |
| tests, unsettled | 65.1% (51% to 77%) | 47 / 43 / 35 of 64 | 3.0% (1% to 6%) | 6 / 3 / 0 of 100 |
| tests, blind | 41/64, 64.1% (52% to 75%) | - | 4/100, 4.0% (2% to 10%) | - |
| tests, solve | 59.0% (46% to 72%) | 42 / 38 / 28 of 60 | 2.0% (0% to 5%) | 3 / 3 / 0 of 100 |
| tests, blind and solve | 35/61, 57.4% (45% to 69%) | - | 3/100, 3.0% (1% to 8%) | - |

## glm-untilproven

80 submissions on 23 tasks: {'fail': 20, 'pass': 60}. Adjudicated: {'fail: specified': 15, 'fail: contested': 5, 'pass: defect': 11}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| strict | 11/20, 55.0% (34% to 74%) | - | 6/60, 10.0% (5% to 20%) | 1,991 | 1.2% |
| counter, claimed | 10/20, 50.0% (30% to 70%) | - | 11/60, 18.3% (11% to 30%) | 2,019 | 1.2% |
| counter, unsettled | 9/20, 45.0% (26% to 66%) | - | 10/60, 16.7% (9% to 28%) | 2,019 | 1.2% |
| counter, solve | 9/20, 45.0% (26% to 66%) | - | 5/60, 8.3% (4% to 18%) | 2,134 | 1.4% |
| hunt, unsettled | 14/19, 73.7% (51% to 88%) | - | 25/60, 41.7% (30% to 54%) | 3,195 | 2.2% |
| hunt, solve | 10/19, 52.6% (32% to 73%) | - | 5/60, 8.3% (4% to 18%) | 4,001 | 2.5% |

## glm-evalplus

120 submissions on 99 tasks: {'fail': 57, 'timeout': 3, 'pass': 60}. Adjudicated: {'fail: contested': 27, 'fail: specified': 30, 'pass: false alarm': 11, 'pass: defect': 6}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| strict | 27/57, 47.4% (35% to 60%) | 1/3, 33.3% (6% to 79%) | 2/60, 3.3% (1% to 11%) | 674 | 46.6% |
| counter, claimed | 30/57, 52.6% (40% to 65%) | 1/3, 33.3% (6% to 79%) | 6/60, 10.0% (5% to 20%) | 732 | 50.9% |
| counter, unsettled | 29/57, 50.9% (38% to 63%) | 0/3, 0.0% (0% to 56%) | 6/60, 10.0% (5% to 20%) | 732 | 50.9% |
| counter, solve | 27/57, 47.4% (35% to 60%) | 0/3, 0.0% (0% to 56%) | 2/60, 3.3% (1% to 11%) | 757 | 58.0% |
| hunt, unsettled | 43/57, 75.4% (63% to 85%) | 0/3, 0.0% (0% to 56%) | 17/60, 28.3% (19% to 41%) | 991 | 72.8% |
| hunt, solve | 36/57, 63.2% (50% to 74%) | 0/3, 0.0% (0% to 56%) | 4/60, 6.7% (3% to 16%) | 1,128 | 86.4% |

## glm-lcb

80 submissions on 65 tasks: {'timeout': 8, 'fail': 32, 'pass': 40}. Adjudicated: {'timeout: specified': 8, 'fail: specified': 32}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| strict | 26/32, 81.2% (65% to 91%) | 8/8, 100.0% (68% to 100%) | 4/40, 10.0% (4% to 23%) | 1,430 | 25.3% |
| counter, claimed | 23/32, 71.9% (55% to 84%) | 4/8, 50.0% (22% to 78%) | 1/40, 2.5% (0% to 13%) | 1,471 | 25.0% |
| counter, unsettled | 20/32, 62.5% (45% to 77%) | 4/8, 50.0% (22% to 78%) | 0/40, 0.0% (0% to 9%) | 1,471 | 25.0% |
| counter, solve | 13/32, 40.6% (26% to 58%) | 2/8, 25.0% (7% to 59%) | 0/40, 0.0% (0% to 9%) | 1,618 | 34.4% |
| hunt, unsettled | 26/32, 81.2% (65% to 91%) | 7/8, 87.5% (53% to 98%) | 17/40, 42.5% (29% to 58%) | 2,495 | 40.3% |
| hunt, solve | 21/32, 65.6% (48% to 80%) | 7/8, 87.5% (53% to 98%) | 0/39, 0.0% (0% to 9%) | 2,811 | 54.5% |

## dev-untilproven

6 submissions on 2 tasks: {'pass': 6}. Adjudicated: {'pass: defect': 1}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | - | - | 1/6, 16.7% (3% to 56%) | 3,734 | 3.5% |
| strict | - | - | 1/6, 16.7% (3% to 56%) | 3,907 | 3.7% |
| counter, claimed | - | - | 1/6, 16.7% (3% to 56%) | 3,767 | 3.5% |
| counter, unsettled | - | - | 1/6, 16.7% (3% to 56%) | 3,767 | 3.5% |
| counter, blind | - | - | 1/6, 16.7% (3% to 56%) | 3,775 | 3.8% |
| counter, solve | - | - | 1/6, 16.7% (3% to 56%) | 3,775 | 4.1% |
| counter, blind and solve | - | - | 1/6, 16.7% (3% to 56%) | 3,775 | 4.3% |
| hunt, unsettled | - | - | 1/6, 16.7% (3% to 56%) | 4,185 | 4.2% |
| hunt, blind | - | - | 1/6, 16.7% (3% to 56%) | 4,185 | 4.8% |
| hunt, solve | - | - | 1/6, 16.7% (3% to 56%) | 4,185 | 4.7% |
| hunt, blind and solve | - | - | 1/6, 16.7% (3% to 56%) | 4,185 | 5.3% |
| tests, unsettled | - | - | 0/6, 0.0% (0% to 39%) | 4,158 | 3.4% |
| tests, blind | - | - | 0/6, 0.0% (0% to 39%) | 4,158 | 3.4% |
| tests, solve | - | - | 0/6, 0.0% (0% to 39%) | 4,158 | 3.4% |
| tests, blind and solve | - | - | 0/6, 0.0% (0% to 39%) | 4,158 | 3.4% |

## dev-evalplus

61 submissions on 36 tasks: {'fail': 20, 'timeout': 1, 'pass': 40}. Adjudicated: {'fail: contested': 3, 'fail: specified': 17, 'pass: false alarm': 1, 'pass: defect': 2}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | 12/20, 60.0% (39% to 78%) | 1/1, 100.0% (21% to 100%) | 1/40, 2.5% (0% to 13%) | 1,833 | 168.6% |
| strict | 13/20, 65.0% (43% to 82%) | 1/1, 100.0% (21% to 100%) | 4/40, 10.0% (4% to 23%) | 2,372 | 205.7% |
| counter, claimed | 16/20, 80.0% (58% to 92%) | 0/1, 0.0% (0% to 79%) | 2/40, 5.0% (1% to 17%) | 2,018 | 175.5% |
| counter, unsettled | 16/20, 80.0% (58% to 92%) | 0/1, 0.0% (0% to 79%) | 2/40, 5.0% (1% to 17%) | 2,018 | 175.5% |
| counter, blind | 16/20, 80.0% (58% to 92%) | 0/1, 0.0% (0% to 79%) | 2/40, 5.0% (1% to 17%) | 2,139 | 207.6% |
| counter, solve | 16/20, 80.0% (58% to 92%) | 0/1, 0.0% (0% to 79%) | 2/40, 5.0% (1% to 17%) | 2,139 | 216.5% |
| counter, blind and solve | 16/20, 80.0% (58% to 92%) | 0/1, 0.0% (0% to 79%) | 2/40, 5.0% (1% to 17%) | 2,139 | 248.6% |
| hunt, unsettled | 17/20, 85.0% (64% to 95%) | 1/1, 100.0% (21% to 100%) | 3/40, 7.5% (3% to 20%) | 2,623 | 224.7% |
| hunt, blind | 15/20, 75.0% (53% to 89%) | 1/1, 100.0% (21% to 100%) | 2/40, 5.0% (1% to 17%) | 2,826 | 316.5% |
| hunt, solve | 17/20, 85.0% (64% to 95%) | 1/1, 100.0% (21% to 100%) | 2/40, 5.0% (1% to 17%) | 2,826 | 271.6% |
| hunt, blind and solve | 15/20, 75.0% (53% to 89%) | 1/1, 100.0% (21% to 100%) | 2/40, 5.0% (1% to 17%) | 2,826 | 363.3% |
| tests, unsettled | 10/20, 50.0% (30% to 70%) | 0/1, 0.0% (0% to 79%) | 0/40, 0.0% (0% to 9%) | 2,270 | 193.4% |
| tests, blind | 10/20, 50.0% (30% to 70%) | 0/1, 0.0% (0% to 79%) | 0/40, 0.0% (0% to 9%) | 2,414 | 237.9% |
| tests, solve | 10/20, 50.0% (30% to 70%) | 0/1, 0.0% (0% to 79%) | 0/40, 0.0% (0% to 9%) | 2,414 | 216.6% |
| tests, blind and solve | 10/20, 50.0% (30% to 70%) | 0/1, 0.0% (0% to 79%) | 0/40, 0.0% (0% to 9%) | 2,414 | 261.1% |

## dev-lcb

16 submissions on 9 tasks: {'fail': 5, 'timeout': 2, 'pass': 9}. Adjudicated: {'fail: specified': 5, 'timeout: specified': 2}. First attempt:

| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |
| --- | --- | --- | --- | --- | --- |
| verdict | 5/5, 100.0% (57% to 100%) | 2/2, 100.0% (34% to 100%) | 1/9, 11.1% (2% to 43%) | 2,542 | 72.9% |
| strict | 5/5, 100.0% (57% to 100%) | 2/2, 100.0% (34% to 100%) | 1/9, 11.1% (2% to 43%) | 3,147 | 77.1% |
| counter, claimed | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 2,886 | 77.7% |
| counter, unsettled | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 2,886 | 77.7% |
| counter, blind | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,056 | 86.5% |
| counter, solve | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,056 | 97.5% |
| counter, blind and solve | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,056 | 106.3% |
| hunt, unsettled | 5/5, 100.0% (57% to 100%) | 1/2, 50.0% (9% to 91%) | 0/9, 0.0% (0% to 30%) | 4,003 | 115.5% |
| hunt, blind | 5/5, 100.0% (57% to 100%) | 1/2, 50.0% (9% to 91%) | 0/9, 0.0% (0% to 30%) | 4,278 | 168.7% |
| hunt, solve | 5/5, 100.0% (57% to 100%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 4,278 | 154.6% |
| hunt, blind and solve | 5/5, 100.0% (57% to 100%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 4,278 | 207.8% |
| tests, unsettled | 4/5, 80.0% (38% to 96%) | 1/2, 50.0% (9% to 91%) | 1/9, 11.1% (2% to 43%) | 3,296 | 96.6% |
| tests, blind | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,523 | 134.3% |
| tests, solve | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,523 | 139.0% |
| tests, blind and solve | 4/5, 80.0% (38% to 96%) | 0/2, 0.0% (0% to 66%) | 0/9, 0.0% (0% to 30%) | 3,523 | 176.7% |
