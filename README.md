# 考古发掘资料管理系统

考古学家、发掘技师和文物修复师共同管理考古发掘探方，记录出土遗物遗存，鉴定修复后按发掘规程编制报告归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 遗址登记 | `site_register` | 遗址档案 | 遗址编号、遗址名称、所属年代 |
| 探方布设 | `trench_layout` | 探方档案 | 探方编号、所属遗址、边长尺寸 |
| 地层记录 | `stratum_record` | 地层档案 | 所属探方、层位编号、土层描述 |
| 遗物登记 | `artifact_register` | 遗物档案 | 遗物编号、出土地点、出土层位 |
| 遗迹记录 | `feature_record` | 遗迹档案 | 遗迹编号、所属探方、遗迹类型 |
| 摄影记录 | `photography_log` | 照片档案 | 拍摄对象、拍摄类型、拍摄角度 |
| 绘图档案 | `drawing_archive` | 绘图记录 | 绘图编号、绘图对象、绘图类型 |
| 土样采集 | `soil_sample_tag` | 土样档案 | 样品编号、取样探方、取样层位 |
| 测年鉴定 | `dating_test` | 测年记录 | 送检样品、测年方法、测年结果 |
| 文物修复 | `restoration_record` | 修复档案 | 修复对象、病害类型、修复方法 |
| 保存环境 | `conservation_env` | 环境记录 | 保存空间、温度读数、湿度读数 |
| 陶器类型学 | `ceramic_typology` | 类型记录 | 器物编号、器型类型、纹饰描述 |
| 发掘日志 | `daily_journal` | 日志档案 | 发掘日期、所属探方、工作内容 |
| 测绘记录 | `survey_mapping` | 测绘数据 | 测绘对象、测绘方法、控制点数量 |
| 田野报告 | `field_report` | 报告档案 | 报告编号、所属遗址、报告章节 |
| 学术论文 | `academic_paper` | 论文档案 | 论文标题、研究遗址、作者团队 |
| 合作团队 | `cooperation_team` | 团队档案 | 团队名称、所属机构、参与人员 |
| 公众传播 | `public_outreach` | 传播资料 | 资料名称、传播主题、目标受众 |
| 外审标本收件凭据 | `external_review_receipt` | 收件凭据 | 收件号、审查方、外审组、接收范围、外审意见、换号对照 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 外审标本收件凭据

`external_review_receipt` 管理送外审陶器标本的接收范围、签署意见回传、馆方换号与分期意见采纳。
凭据在导出时把每件标本当时的馆内编号连同不可变的遗物档案 id（`artifact_id`）一起固化；
回传、换号、采纳一律按 `artifact_id` 核到实际送出的残片，另一件恰好同名编号的库藏器物不能代签。

专用接口（前缀 `/api/external-review`）：

| 接口 | 作用 |
| --- | --- |
| `POST /receipts/export` | 新增标本导出，生成带接收范围的收件凭据（即交付审查方的收件凭据） |
| `POST /receipts/{id}/checkin` | 外审组签到 |
| `POST /receipts/{id}/opinions` | 用原号回传一份签署分期意见，结论分「已分期/未分期/检测无结论」三类可区分记录 |
| `POST /receipts/{id}/acknowledge` | 接收端确认回传意见的接收回执 |
| `POST /receipts/{id}/renumber` | 馆方补报标本换号，登记新旧编号对照并识别同名编号归属冲突 |
| `GET  /receipts/{id}/eligibility/{artifact_id}` | 归属冲突时返回原通道是否仍有手续资格、是否须等新对照签收 |
| `POST /receipts/{id}/cross-reference` | 需换签收件号时开具新对照，复用已签意见、不重新鉴定 |
| `POST /receipts/{id}/cross-reference/sign` | 审查方签收新对照 |
| `POST /receipts/{id}/adopt` | 采纳一份有效分期意见，并关联遗物入库与陶器分期回写 |
| `POST /receipts/reopen` | 已签原包按原收件号重开，固化的原标本编号不可擦去 |
| `GET  /receipts/by-code/{code}` | 按原收件号调阅凭据 |

领域规则核验脚本：`backend/scripts/verify_external_review.py`（使用独立临时库，45 项断言）。
