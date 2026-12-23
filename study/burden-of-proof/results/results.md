# Results

Written by `analyze.py` from the records in this folder. Intervals are 95%.

## Main: Development sets, used to choose the rules

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 3/55, 5.5% (2% to 15%) | 6/55, 10.9% (5% to 22%) | -5.5% (-12.5% to +0.0%) | no |
| P2 catches | 22/25, 88.0% (70% to 96%) | 18/25, 72.0% (52% to 86%) | +16.0% (+0.0% to +37.0%) | yes |

## Main, adjudicated labels: Development sets, used to choose the rules

| | hunt, solve | strict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 0/52, 0.0% (0% to 7%) | 3/52, 5.8% (2% to 16%) | -5.8% (-13.2% to +0.0%) | no |
| P2 catches | 24/25, 96.0% (80% to 99%) | 20/25, 80.0% (61% to 91%) | +16.0% (+0.0% to +37.0%) | yes |

## Against the neutral verdict: Development sets, used to choose the rules

| | hunt, solve | verdict | Difference, by task | Holds |
| --- | --- | --- | --- | --- |
| P1 false rejections | 3/55, 5.5% (2% to 15%) | 3/55, 5.5% (2% to 15%) | +0.0% (-8.3% to +9.8%) | no |
| P2 catches | 22/25, 88.0% (70% to 96%) | 17/25, 68.0% (48% to 83%) | +20.0% (+4.3% to +37.9%) | yes |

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

61 submissions on 36 tasks: {'fail': 20, 'timeout': 1, 'pass': 40}. Adjudicated: {'fail: contested': 3, 'fail: specified': 17, 'pass: defect': 2}. First attempt:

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
