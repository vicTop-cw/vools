## BUG-1 [2026-11-26T04:47:20Z] [medium] OPEN
- summary: test_concurrent_submissions 间歇性 sqlite disk I/O error（Windows 并发写脆弱，非本批回归）
- detail: 用例：tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions（10 worker 并发写 sqlite）。

失败原文（逐字）：
E   sqlite3.OperationalError: disk I/O error
位置：vools/task/core/storage.py:45
FAILED tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions
1 failed, 17 deselected, 1 warning in 6.68s

复现与定性证据：
1) 同一环境连跑 3 次：2 绿 1 红（1 passed in 6.97s / 1 passed in 7.09s / 1 failed disk I/O error）——间歇性，非稳定失败；
2) 改动前基线 worktree（commit d29ba16，_SUBMODULES/conftest 改动之前）同样失败 → 非本批改动引入；
3) --noconftest 复跑亦失败 → 与 conftest rhop 注入无关；
4) team-lead 于当前 HEAD（95e4aec，含本批 e592356/7855667）直跑同一用例为绿（1 passed in 8.67s）。

结论：Windows 上 sqlite 10 并发写对磁盘负载/杀毒/Temp 状态敏感，属环境脆弱性，非功能回归。
建议后续独立叶修复：加重试退避、或降低并发度、或将并发测试 DB 隔离到独立临时目录（避免与共享 tasks.db 争用）。
- reported_by: fist-mbt-executor
- task_id: T0
## BUG-2 [2026-11-26T04:47:26Z] [medium] DUPLICATE →BUG-1
- summary: test_concurrent_submissions 间歇性 sqlite disk I/O error（Windows 并发写脆弱，非本批回归）
- detail: 用例：tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions（10 worker 并发写 sqlite）。

失败原文（逐字）：
E   sqlite3.OperationalError: disk I/O error
位置：vools/task/core/storage.py:45
FAILED tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions
1 failed, 17 deselected, 1 warning in 6.68s

复现与定性证据：
1) 同一环境连跑 3 次：2 绿 1 红（1 passed in 6.97s / 1 passed in 7.09s / 1 failed disk I/O error）——间歇性，非稳定失败；
2) 改动前基线 worktree（commit d29ba16，_SUBMODULES/conftest 改动之前）同样失败 → 非本批改动引入；
3) --noconftest 复跑亦失败 → 与 conftest rhop 注入无关；
4) team-lead 于当前 HEAD（95e4aec，含本批 e592356/7855667）直跑同一用例为绿（1 passed in 8.67s）。

结论：Windows 上 sqlite 10 并发写对磁盘负载/杀毒/Temp 状态敏感，属环境脆弱性，非功能回归。
建议后续独立叶修复：加重试退避、或降低并发度、或将并发测试 DB 隔离到独立临时目录（避免与共享 tasks.db 争用）。
- reported_by: fist-mbt-executor
- task_id: T0r2
## BUG-3 [2026-11-26T04:47:32Z] [medium] DUPLICATE →BUG-1
- summary: test_concurrent_submissions 间歇性 sqlite disk I/O error（Windows 并发写脆弱，非本批回归）
- detail: 用例：tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions（10 worker 并发写 sqlite）。

失败原文（逐字）：
E   sqlite3.OperationalError: disk I/O error
位置：vools/task/core/storage.py:45
FAILED tests/task/test_task_complete.py::TestEdgeCases::test_concurrent_submissions
1 failed, 17 deselected, 1 warning in 6.68s

复现与定性证据：
1) 同一环境连跑 3 次：2 绿 1 红（1 passed in 6.97s / 1 passed in 7.09s / 1 failed disk I/O error）——间歇性，非稳定失败；
2) 改动前基线 worktree（commit d29ba16，_SUBMODULES/conftest 改动之前）同样失败 → 非本批改动引入；
3) --noconftest 复跑亦失败 → 与 conftest rhop 注入无关；
4) team-lead 于当前 HEAD（95e4aec，含本批 e592356/7855667）直跑同一用例为绿（1 passed in 8.67s）。

结论：Windows 上 sqlite 10 并发写对磁盘负载/杀毒/Temp 状态敏感，属环境脆弱性，非功能回归。
建议后续独立叶修复：加重试退避、或降低并发度、或将并发测试 DB 隔离到独立临时目录（避免与共享 tasks.db 争用）。
- reported_by: fist-mbt-executor
- task_id: T0r3
