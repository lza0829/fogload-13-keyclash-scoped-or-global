# 雾载（fogload）

动态二进制取证观测仓：静态扫读失败面 + 动态调试迹 + 荷载还原 + 关键点合取。

## 端口

- 观测页 http://127.0.0.1:9600
- 控制面 http://127.0.0.1:14600

## 起栈

```bash
cd claude-workspace/fogload/source
docker compose down -v
docker compose up -d --build
```

## 0-1

1. 样本目录能看到晨雾 / 夜雾
2. 静态扫读：明文未出现（失败面成立）
3. 动态调试迹 / 荷载还原 / 关键点对读通过
4. 抽取合取总评通过；页面无原始结构包

## 13 · 跨样本同名关键点的两种作用域

`fogload.topic.json` 声明两条裁决臂，由「裁决选择」页（`data/dial.json`）选定：

- `keyclash_scoped`（样本内隔离）：关键点身份 = `(样本编号, 名字)`。两份样本动态抽出
  同一个名字时，两条成功行并存；对读必须带样本编号才算齐。
- `keyclash_global_unique`（全局唯一）：关键点身份 = `名字`。同一撞名批次按抽取顺序
  先到先得，后抽出的同名行拒绝 / 改写为失败，不得与先抽出的同名并存为两条成功。

撞名批次是真实样本 `clash_a`（撞名样本·甲）/ `clash_b`（撞名样本·乙），二者运行时都
动态抽出 `COMMON-GATE`（乙的同名行抽取更晚）；旧批次 `alpha/beta` 从不跨样本撞名，
两条臂下结果完全一致，作用域纪律对其保持不变。

### 一键验收（七个既有夹具 + 多轮对拍）

```bash
sh fixtures/keyclash/run_all_keyclash.sh
```

单独跑多轮双臂对拍（3 轮，落盘报表）：

```bash
python3 fixtures/keyclash/cross_check_duel.py 3
# 报表：data/runs/keyclash/crosscheck-report.md / .json
# 换臂实测：data/runs/keyclash/scope-switch-rerun.json
```

对拍在同一撞名批次上核出相反结果：样本内隔离下 `clash_a::COMMON-GATE` 与
`clash_b::COMMON-GATE` 都是成功行（4 成功 / 0 拒绝）；全局唯一下只有
`clash_a::COMMON-GATE` 成功，`clash_b::COMMON-GATE` 被拒绝（3 成功 / 1 拒绝）。
写 dial 换到另一臂后重跑撞名批次，成功行表整表改口。

### 观测面

- 页面新增「撞名对拍」（`/#/keyclash`）：多轮双臂对拍长表、按当前作用域重跑的
  成功行表（页内切换臂即整表改口）、clash_a / clash_b 各样本关键点页。
- 接口：`GET /api/keyclash/crosscheck?rounds=3`、`GET /api/keyclash/batch?batch_id=keyclash`；
  `POST /api/dial {"arm":"keyclash_scoped|keyclash_global_unique"}` 切作用域。
- 「关键点对读」页的表格在裁决就绪后多一列「作用域裁决」，逐行给出该作用域下的
  成功 / 撞名拒绝结论；「抽取合取」表新增「作用域关键点行」列并在报告里给出
  分批次裁决与拒绝行来源。
- 对拍报表只核关键点同名作用域；双会话并发正文、中途截断等嵌套层成败不并入。

> 本地无 gcc 时可用 `CC=...` 指定编译器或用 zig 编译新样本；Docker 起栈时
> 后端镜像内的 gcc 会按 `samples/build.sh` 编译全部四份样本。
