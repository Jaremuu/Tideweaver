# toolbox/ —— 环境事实手册（owner: S2）

> **只写"有什么、怎么调、不能干什么"，不写打法。**
> 打法由模型自己发散决定；这里只负责让它不浪费时间试不存在的东西。
>
> 对应镜像 `tideweaver:v1`（本轮验证构建 tag 为 `tideweaver:v2`）。
> 版本号以原清单为基础，镜像内用 `verify.sh` 复核；不一致时以镜像为准并回填。
> 镜像升级后必须回来同步这份清单 —— 它是 worker 判断"能不能用"的唯一依据。

## 文件

| 文件 | 内容 |
|---|---|
| `ENVIRONMENT.md` | 给 worker 的环境卡（10 行内，派活时注入任务书） |
| `inventory.md` | 全量工具清单（版本 / 路径 / 能干什么） |
| `limits.md` | 硬限制：没有外网、没有包管理器、没有什么工具 |
| `verify.sh` | 只读自查：工具、版本、缺失项 |

## 规矩

- 不写"先扫端口再打后台"这类顺序建议 —— 那是打法，不是事实
- 每条工具说明必须可复制执行（示例命令真实跑过）
- 缺失的工具要明确写"没有"，避免模型再三尝试

## 镜像自查

镜像内：

```bash
bash /opt/agent/toolbox/verify.sh
```

宿主机（ENTRYPOINT 会吞参数，必须覆盖）：

```bash
docker run --rm --entrypoint bash "${TAG:-tideweaver:v1}" /opt/agent/toolbox/verify.sh
```

只读：列出工具、版本、缺失项；缺失或与 `inventory.md` 不符时退出码非 0。改完镜像先跑这个，再改清单。
