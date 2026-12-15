# Cloud Run 部署（v2.3.6）

## 1. 前置条件

- 已选择 Google Cloud 项目和区域；下文以 `asia-east1` 为例。
- 已创建 Firestore Native mode 数据库。
- 本机已安装并登录 `gcloud`。
- 已准备 `DIDA_ACCESS_TOKEN`、`XTEINK_ACCESS_TOKEN`、可选的 `XTEINK_REFRESH_TOKEN`、`XTEINK_DEVICE_ID` 和可选的 `XTEINK_DEVICE_TYPE`。
- Open-Meteo 不需要 API Key；Cloud Run 必须允许访问其公开 HTTPS 接口。

请勿将授权令牌写进源码、命令参数或普通环境文件。Token 使用 Secret Manager；设备 ID 作为 Cloud Run 环境变量配置。

## 2. 启用服务和服务账号

```powershell
$PROJECT_ID = "your-project-id"
$REGION = "asia-east1"
$SERVICE = "xteink-page-sync"
$RUNTIME_SA = "page-sync-runtime"
$SCHEDULER_SA = "page-sync-scheduler"

gcloud config set project $PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com

gcloud iam service-accounts create $RUNTIME_SA --display-name="Xteink ToDo runtime"
gcloud iam service-accounts create $SCHEDULER_SA --display-name="Xteink ToDo scheduler"

gcloud projects add-iam-policy-binding $PROJECT_ID --member="serviceAccount:$RUNTIME_SA@$PROJECT_ID.iam.gserviceaccount.com" --role="roles/datastore.user"


```

如果同名账号已经存在，不要重复创建；先用 `gcloud iam service-accounts describe` 回读，再只补缺失的权限或配置。

## 3. 创建 Secret

逐条运行，按提示从标准输入提供 Token；不要把值放进命令行：

```powershell
gcloud secrets create dida-access-token --replication-policy=automatic --data-file=-
gcloud secrets create xteink-access-token --replication-policy=automatic --data-file=-
gcloud secrets create xteink-refresh-token --replication-policy=automatic --data-file=-
```

如果没有阅星瞳 refresh token，跳过第三条，并在后续部署命令中删除相应 `--set-secrets` 项。

仅给运行账号授予所用的 Secret 读取权限。未配置刷新令牌时，从下列列表中移除最后一项。

```powershell
foreach ($secretName in @("dida-access-token", "xteink-access-token", "xteink-refresh-token")) {
    gcloud secrets add-iam-policy-binding $secretName --member="serviceAccount:$RUNTIME_SA@$PROJECT_ID.iam.gserviceaccount.com" --role="roles/secretmanager.secretAccessor"
}
```

## 4. 部署 Cloud Run

在本目录执行：

```powershell
gcloud run deploy $SERVICE --source . --region=$REGION --service-account="$RUNTIME_SA@$PROJECT_ID.iam.gserviceaccount.com" --no-allow-unauthenticated --timeout=240 --memory=512Mi --cpu=1 --concurrency=1 --min-instances=0 --max-instances=1 --set-env-vars="XTEINK_DEVICE_ID=your-device-id,XTEINK_DEVICE_TYPE=your-device-type,STATE_DOCUMENT=dual-v2" --set-secrets="DIDA_ACCESS_TOKEN=dida-access-token:latest,XTEINK_ACCESS_TOKEN=xteink-access-token:latest,XTEINK_REFRESH_TOKEN=xteink-refresh-token:latest"

$SERVICE_URL = gcloud run services describe $SERVICE --region=$REGION --format="value(status.url)"

gcloud run services add-iam-policy-binding $SERVICE --region=$REGION --member="serviceAccount:$SCHEDULER_SA@$PROJECT_ID.iam.gserviceaccount.com" --role="roles/run.invoker"
```

服务保持禁止匿名访问。首次部署后先不要创建每分钟作业，先完成手动验收。

## 5. 手动调用验收

```powershell
$IDENTITY_TOKEN = gcloud auth print-identity-token
Invoke-RestMethod -Method Post -Uri "$SERVICE_URL/tick" -Headers @{ Authorization = "Bearer $IDENTITY_TOKEN" }
gcloud run services logs read $SERVICE --region=$REGION --limit=50
```

第一次 `/tick` 每次最多发布一个频道；如果 Todo 和 Weather 同时待发布，至少间隔 60 秒再次手动调用，直到两个频道都完成。正式调度同样每 60 秒执行一个完整 Tick；Weather 仍只在 `next_fetch_at` 到期时请求，每 30 分钟一次。

预期状态：

- `published`：已创建新版；
- `unchanged`：已拉取滴答，页面哈希未变化，未访问阅星瞳；
- `skipped`：另一个调用持有租约；
- `publish_deferred`：上传、删除确认或创建未完成，将在后续调用重试。

在手机 App 中确认两个独立路径 `/Pushed Images/ToDo-List.xth` 与 `/Pushed Images/Weather.xth`；其它手动任务不得被删除。让 X3 分别查收并确认两个页面尺寸、中文字体和内容正确。

## 6. 创建每分钟调度

```powershell
gcloud scheduler jobs create http page-sync-minute --location=$REGION --schedule="* * * * *" --time-zone="Asia/Shanghai" --http-method=POST --uri="$SERVICE_URL/schedule" --oidc-service-account-email="$SCHEDULER_SA@$PROJECT_ID.iam.gserviceaccount.com" --oidc-token-audience="$SERVICE_URL" --attempt-deadline=240s
```

启用调度后，先回读一次作业：

```powershell
gcloud scheduler jobs describe page-sync-minute --location=$REGION
```

修改一条会影响页面的滴答任务，等待至少两个调度周期，确认旧 pending 任务被删除且新版出现。仅改变项目名或修改时间不应触发新版；终端查收也不应触发新版。

## 7. Token 更新

滴答授权当前没有自动 refresh 路径。重新 OAuth 授权后添加 Secret 新版本，并更新 Cloud Run 修订版本：

```powershell
gcloud secrets versions add dida-access-token --data-file=-
gcloud run services update $SERVICE --region=$REGION --update-secrets="DIDA_ACCESS_TOKEN=dida-access-token:latest"
```

阅星瞳 Token 自动刷新后会写入 Firestore 状态文档，后续调用优先使用 Firestore 中的值。

阅星瞳接口是按当前 App 行为验证的非公开契约。每次 App 或服务端协议发生变化后，都应重新执行“手动调用验收”，确认上传、精确删除、回读和创建四个接口仍兼容，再恢复每分钟调度。
