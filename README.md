# Xteink X3 待办与天气同步

把滴答清单未完成任务和 Open-Meteo 天气预报分别渲染为 528 × 792 的四级灰度 XTH 页面，推送到阅星瞳 X3。两个页面独立更新。

| 页面 | 检查频率 | 显示规则 |
| --- | --- | --- |
| ToDo-List.xth | 每分钟 | 按过期、今天、明天、后天、大后天、接下来 7 天、更远的顺序分配空间，优先显示完较早日期组 |
| Weather.xth | 每 30 分钟 | 当前天气、体感、湿度和 14 行逐小时预报及日出日落事件 |

## 项目状态

本仓库是 v2.3.6 的脱敏源码快照。预览使用合成数据，示例城市为北京。仓库只提供代码与部署方法，使用者需自行提供账号授权和设备配置。

原部署曾因 Google Cloud 免费试用到期而停止定时推送。Cloud Run 的 Ready 状态只能说明修订已就绪。排查时先检查项目结算与 Scheduler 最近一次成功执行，再检查应用日志中的两个频道状态、设备任务和实机收件。服务恢复情况需在具体部署环境验证。

## 离线运行

使用 Python 3.11–3.13 和中文字体（微软雅黑或 Noto Sans CJK）。以下示例在项目根目录通过 PowerShell 执行，安装依赖后即可离线测试和生成预览。

```powershell
py -3.13 -m venv ..\.venv-xteink
..\.venv-xteink\Scripts\python.exe -m pip install . tzdata
$env:PYTHONPATH = "src"
..\.venv-xteink\Scripts\python.exe -B -m unittest discover -s tests
..\.venv-xteink\Scripts\python.exe -B render_sorting_preview.py
..\.venv-xteink\Scripts\python.exe -B render_weather_centered_preview.py
```

输出位于 `preview-*` 目录。发布包自检请在干净的源码目录中执行 `python -B predeploy_check.py`，虚拟环境应置于该目录外。

## 部署与隐私

在 [天气配置](src/todo_sync/weather.py) 中按需调整 `DEFAULT_LOCATION`。接入前阅读[部署说明](docs/DEPLOYMENT.md)和[双频道架构](docs/ARCHITECTURE.md)。阅星瞳接口可能随客户端版本变化。部署会使用云资源，可能产生存储、计算和网络费用。

设备标识、授权令牌、Firestore 状态导出、下载链接和真实页面请保存在受控环境中。特别注意刷新后的令牌会写入 Firestore，发布排查记录时只提取必要状态字段。
