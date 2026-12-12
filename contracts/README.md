# contracts/ —— 四份契约（owner: S1 队长）

`contracts-v1.md` 是唯一权威版本。规则：

1. **冻结后只能加字段，不能改语义**；改语义 = 版本号 +1 + 全员通知 + 迁移说明
2. 每个字段只有一个写者（见文件内"写"列），其他人只读
3. 任何改动由 S1 提交，S2/S3/S4/S5 评审确认
4. 变更记录追加到 `CHANGELOG.md`，不覆盖旧条目

## 当前版本
v1 草案（待签字）：`state.json` / `facts.jsonl` / `claims`+`handoff` / 命令接口