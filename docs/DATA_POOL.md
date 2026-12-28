# 仿真草稿数据池（离线接口）

本模块随开发分支提供，不改变当前安装包或启动流程。页面和求解服务尚未启用自动入池。不要把合成测试视为真实仿真或校准结果。

## 从提交到回包

1. 由工程保存接口提供稳定的工程标识。不要用工程名、路径或当前选中的工程代替。以工程、来源、运行标识作为一条记录的身份。
2. 提交时调用 `submit_run`，冻结输入、解析结果、公式版本。未测量的值用缺失表示，不要用零补齐。已提交的输入不能从当前页面重新读取。
3. 拿到桥接排队响应后，绑定其真实任务号。每个进程共用一个 `JobBook`。轮询时路由到发起任务保存的句柄，不能拿回包内的任务号直接替代预期任务号。

```python
from wpt_pool_intake import submit_run
from wpt_pool_jobs import JobBook

book = JobBook(pool)
submission = submit_run(
    pool, project_id=project_id, run_id=run_id, source="fem3d",
    input=frozen_input, analytic=analytic, formula_version=version,
)
# 排队响应和后续状态来自同一任务。示例省略实际求解请求与轮询。
binding = book.bind(submission, job_id=queued["id"])
record = book.route(binding.job_id, final_status, final_status.get("result"))
```

只有终态 done、结果 ok 严格为 true、且无失败或取消标记，才允许创建仿真草稿。收敛不等于成功，成功也不代表已签核。状态的 id 是桥接任务号，结果体的普通 id 不是。显式回显身份冲突须拒绝；被取消的任务即使残留成功结果也不能入池。任务已成功时只允许相同结果重放。

**边界：** 文件锁仅覆盖单进程内的线程；一个池不要同时开启多个写进程。绑定表不跨进程恢复，重启后拒绝陌生任务号。取消或失败可能保留待处理提交，但不产生完成记录；不可自动重绑。2D 同步响应需要独立的发起上下文和可靠的取消判定，不能从结果文件推断成功。入池接口仅创建不训练的草稿，实测只用于验证。

## 历史迁移与恢复

- `convert_project_history` 只处理归属明确的工程历史。顶层工程与期望标识必须一致，每条结果还需本次运行或该结果自身明确归属；另存复制的旧历史不能靠新文件名认领。
- `convert_legacy_payload` 用于单独提供的旧记录，不能代替严格工程入口。旧 fem 与 fem2d 同值去重、异值冲突；fem3d 单列。
- `preview_legacy_fixture` 仅预演。仅在隔离副本上，显式指定源目录、文件列表、独立目标池，并传入 `apply=True` 才可用 `apply_legacy_fixture`。一次只写一个工程；回滚只清理本次写入。恢复失败须停止写入并保留恢复副本供人工核对。
- 多工程查询必须显式选择范围。锁定后不得用不同内容覆盖。导入先用 `import_data(..., dry_run=True)` 检查冲突；导出和快照不代表在途作业可以续跑。

## 离线核验

在源码根目录执行 `python -B -X utf8 -m unittest discover -s tests -p "test_*pool*.py"`。完整离线回归用 `python -B -X utf8 wpt_ci.py`，另覆盖身份迁移、三来源乱序、任务重放、取消和真实状态序列化函数。测试使用合成输入和临时目录，不启动 AEDT。
