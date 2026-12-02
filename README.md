# 雨滴谱观测帧剔除

引潮河谷水文观测站的纯后端工作流。小雨与阵雨的整体密度不同，用局部邻域识别粒径和速度形态失配的观测帧。向观测订正队交接疑点帧、邻域偏离和候选比例。

## 本机启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18249/healthz
curl --fail http://127.0.0.1:18249/api/workflow
```

直接访问 API 使用端口 19249，通过网关使用 18249，PostgreSQL 映射至 17749。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `disdrometer-R11-event.csv` 的合成观测及四种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-raindrop-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、开盲查轮次并定案、下载已发布产物 |
| reader | 查看观测、运行摘要和已发布产物 |
| auditor | 只填写盲查表：看得到帧的测量值，看不到原评分、原判定与所属层 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/rain-frames` 定位 `disdrometer-R11-event.csv`。自有批次通过 `POST /api/rain-frames` 以名称和 JSON 行导入。CSV 文件通过 `POST /api/rain-frames/csv?name=<文件名>` 上传，请求类型为 `text/csv`。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。通过 `GET /api/runs/{id}/triage` 分页取得待复核项。
5. 审核员检查 局部离群因子 LOF 指标 `candidate_fraction`。门槛为 ≤ 0.25，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

## 盲查漏判率

漏判率是**异常帧中原判正常的比例**。盲查员看不到原评分和判定，因此这一层流程独立于常规审核。

1. 审核员对一次 `succeeded` 运行调用 `POST /api/runs/{id}/audit` 锁定样本：按原判定分层（`flagged` / `normal`），按 `N_h/n_h` 固定抽样权重，`seed` 可复现。盲查员随后通过 `GET /api/audit/rounds/{id}/sheets` 只看到测量值。
2. `POST /api/audit/rounds/{id}/dispatch` 把抽中的疑点（`flagged` 层）照常发给订正队；发单与交卷按**确认序号**排序。
3. 盲查员逐帧 `POST /api/audit/rounds/{id}/sheets/{item_id}` 交卷，或 `.../void` 作废。重复提交同一答案只计一票，改答案被拒。
4. 以下帧按**未知**计，不补抽，仍按原抽样权重参与上下界：
   - `not_returned`：到期未回；
   - `voided`：作废；
   - `dispatched_first`：该帧的发单确认早于交卷确认。
5. `POST /api/audit/rounds/{id}/close` 冻结结果并给出漏判率上下界：下界把未知帧推到最有利一侧，上界把 `normal` 层的未知帧全部当作被漏掉的异常。
6. **上界过站定限值，或根本算不出（无可用分母），即停用该组参数**（`parameter_key` 由算法版本与参数规范化哈希而来），并开新批重审；新批达标（上界不超限）才解禁。停用期间：同一批不能再开盲查、不能批准或发布；已发出的交接照常回读。该次运行自身的盲查若判失败，即便参数组后来被新批解禁，这一次运行的产物也不能再被批准。

`GET /api/runs/eligibility?neighbors=<n>` 查询某组参数当前是否可用。默认限值 0.10、默认样本量 60，可在开轮次时覆盖。判定规则同时出现在 `/api/workflow` 的 `blind_audit`。

登录请求样例

```bash
curl --fail http://127.0.0.1:18249/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-raindrop-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `diameter_mm` | 0–8 |
| `fall_mps` | 0–15 |
| `small_fraction` | 0–1 |
| `drop_count` | 1–4000 |

调优字段为 `neighbors`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛和样本。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发可在宿主机运行 Python 3.11。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
