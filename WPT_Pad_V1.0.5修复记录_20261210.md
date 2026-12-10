# V1.0.5 修复记录（启动页间距 / 仿真失败记录 / ARP 说明）

> 日期：2026-12-10  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.0.5`  
> 发布包：`dist\WPT-Pad-V1.0.5-win64.zip`

## 1. 启动页间距

原间距：Logo 下 28 px、分隔线 22 px、支持行 16 px、状态行 14 px、进度条 12 px。  
V1.0.5：Logo 下 10 px、分隔线 10 px、支持行 8 px、状态行 8 px、进度条 8 px；行高 1.3。

640×400 实测各块间距：

| 相邻块 | 间距 |
|---|---:|
| Logo → WPT Pad | 10 px |
| WPT Pad → 无线充设计器 | 10 px |
| 副标题 → 支持行 | 19 px（含分隔线） |
| 支持行 → 状态行 | 8 px |
| 状态行 → 进度条 | 8 px |

不再出现原来的大段空白。

## 2. 仿真失败记录

### 本次失败证据

- job：`j3d_153512_1`
- 结果：`C:\Users\dell\AppData\Local\WPT Pad\jobs_2d\jobs3d\j3d_153512_1.res.json`
- 错误：

```text
RuntimeError: Project: ui3d_153513, Design: ui3d,
[error] Unable to create child process: 3dedy.
[error] Simulation completed with execution error on server: Local Machine.
[error] Script macro error: Simulation for ui3d_153513 : ui3d : Setup1 has failed with execution error.
```

- 3D worker 日志：`j3d_153512_1.log`（PyAEDT 启动、建模、`Solving design setup Setup1`、`Error in Solving Setup Setup1`）。
- 结论：这是 AEDT 本机子进程/求解器错误（`3dedy`），不是 WPT Pad 参数校验或 Python 脚本崩溃。

### 原问题

失败时只在右侧 `stat3d` 和短时提示里显示，**没有写入工程 `runs`**；用户保存工程后也看不到失败记录。

### 修复

- 新增 `recordRunFailure(kind, jobId, error)`：
  - 写入 `runs`：`status:'failed'`、`jobId`、`error`、`ts`、`input` 快照；
  - 当前工程已打开时调用 `persistActiveProject()` 自动保存；
  - 仿真记录里显示“失败”标签、job_id 和完整错误；
  - 失败记录只允许删除，不提供“加载”以免误清空当前结果。
- 覆盖 3D 提交失败、3D 求解失败、状态连续查询失败三条路径。
- 回归：`tests/test_wpt_failure_record.py`，断言失败记录可写回工程文件并读回。

## 3. ARP 弹窗说明

截图中的“ARP 防护-ARP 攻击防御 / 发现网关欺骗，已拦截 / 攻击方伪装 IP 172.16.0.254”来自安全软件或局域网设备，不是 WPT Pad 发起的。

- WPT Pad 桥接只绑定 `127.0.0.1`（`wpt_bridge.py` 中 `ThreadingHTTPServer(("127.0.0.1", port))`），不做 ARP、不扫描局域网。
- 该提示表示局域网内有人/设备声称自己是网关 `172.16.0.254`，与 CAD/仿真程序无关。
- 建议：检查路由器/网关 MAC、是否有私接路由器/虚拟机桥接/ARP 欺骗设备；必要时在安全软件里查看拦截详情。
- 如果同一网段有同事在做网络测试，也可能是正常网关切换被安全软件误报。

## 4. 导出

V1.0.4 已修复：

- PDF：应用内 `#reportWrap` 预览 + 打印 / 另存为 PDF，不再打开外部 Edge 的 `blob:`。
- Word：启动器设置 `ALLOW_DOWNLOADS=True`，`.doc` 走 WebView2 下载。
- 回归：`tests/test_wpt_export.py`。

## 5. 发布

- 发布包：`dist\WPT-Pad-V1.0.5-win64.zip`
- SHA256：`2f613322182bc5252123eef781e1e084067344b3ff40d0dc11246a1474c9cd45`
- 大小：17,106,029 B；1139 个文件
- 干净目录 1138 项哈希匹配；`verify_release.ps1 -Full` 真实 2D `34.5 s`，`RELEASE SMOKE PASS`
- 桌面：`dist\WPT Pad` 已替换为 V1.0.5；旧版备份 `dist\WPT Pad V1.0-old-20261210g`；快捷方式 `WPT Pad 2026 R1.0.5.lnk`
- 全量测试：见最终验证记录
