# v2.3.6 双频道架构

## 协调循环

```text
Cloud Scheduler 每分钟调用 /schedule
  │ 每分钟一个完整 Tick，不创建延迟任务
  ▼
Firestore 单租约
  ├─ Todo：每 Tick 拉取、规范化、页面哈希
  └─ Weather：到 next_fetch_at 才请求，间隔 30 分钟
       │
       ▼
待发布仲裁：staged 优先，其次 pending_since 最早
       │ 每 Tick 最多一个频道、全局最短 60 秒
       ▼
共享 XTH 编码与阅星瞳客户端
  ├─ /Pushed Images/ToDo-List.xth
  └─ /Pushed Images/Weather.xth
```

## 状态 schema v4

全局字段保存租约、Token、上海日期、滴答请求计数、阅星瞳上传计数和 `last_upload_at`。`channels.todo` 与 `channels.weather` 分别保存：

- `last_published_hash`；
- `pending_publish_hash`、`pending_publish_since`；
- `staged_publication`；
- `active_task_id`、`owned_pending_task_ids`；
- `last_published_at`、`last_error`。

Weather 额外保存 `cached_weather`、`last_success_at`、`next_fetch_at`、`retry_at` 和 `stale`。

从 v3 平面状态迁移时，旧的 Todo 发布字段只进入 `channels.todo`，不会误作为 Weather 状态。正式切换默认使用新文档 `xteink_sync/dual-v2`，因此旧版本仍可回滚。

## 发布事务与隔离

1. 生成并校验 528×792、4 灰阶、无压缩 XTH。
2. 全局上传计数未到 200 且距上次上传至少 60 秒时，上传频道专属对象名。
3. 将 URL、哈希、XTH SHA-256、大小和请求 Task ID 写入本频道 staged 状态。
4. 回读最多 500 个设备任务；只删除本频道 owned ID 中仍为 pending 且保存路径匹配的任务。
5. 删除后再次回读确认，再创建新的固定路径任务。
6. 创建失败时保留 staged 状态；源内容更新时淘汰旧 staged，并由新内容重新上传。

两个频道共享每日 200 次上传额度，严格先到先得，不做频道预留。单频道的请求、渲染或发布失败记录在该频道状态中，不阻断另一频道在后续 Tick 继续工作。

## 天气契约

Open-Meteo 单次请求包含当前温度、体感、WMO 天气代码、昼夜、逐小时温度/降水概率，以及日最高最低和日出日落。页面从下一个整点开始，将逐小时预报和日出日落事件排入 14 行。

页面哈希基于完整规范化渲染输入，因此显示的更新时间变化会触发新版；原始接口元数据和本地抓取日志不参与哈希。
