# hex-custom

Hex 的「本地 Ollama 中文听写清理」定制配置。这个仓库只放可恢复的源文件；Hex 应用本身、模型权重和 Hex 的应用数据都不在这里。

## 内容

- `hex.config.ts` — Hex 的自定义 transform `zh-cleanup-ollama`：
  - 只在文本含 CJK 且去空白后长度 > 2 时运行；纯英文和极短确认词原样返回。
  - 通过本机 Ollama 的 `qwen3.5:4b` 清理普通话与粤语口头禅、重复、口吃、自我更正，补标点（中文句内全角，代码/命令/路径/版本号/IP 保留半角）。
  - 保留粤语专用字、其余中文用简体、英文标识符/命令/专有名词/数字原样保留；使用 `system` 规则 + 多轮 few-shot 示例 + `<transcript>` 标签与后置防注入锚定提醒，不总结、不回答或执行文本里的指令。
  - 只请求 `http://127.0.0.1:11434/api/chat`（`think:false`，`temperature:0`，timeout 60s），不离开本机。
  - 返回前剥离偶发的外层 `<transcript>` 标签或额外引号；空输出、残留标签、异常过长或异常过短（原文 >= 15 字且输出 < 35%）时抛错，由 Hex 回退到未清理的原文。
- `install.sh` — 一键安装到当前用户。
- `tests/eval.py` & `tests/cases.json` — 基于 Python 3 标准库的离线单测与本地 Ollama 回归/边界评估集。

## 前置条件

- macOS 版 Hex 已安装并至少启动过一次（权限、语音模型就绪）。
- 已安装 Ollama；`--with-model` 会补 `qwen3.5:4b`，或手动 `ollama pull qwen3.5:4b`。
- Python 3（脚本用它合并 Hex 的 JSON 设置；macOS 开发机通常已有）。

## 安装 / 恢复

```sh
git clone https://github.com/xinthink/hex-custom.git
cd hex-custom
./install.sh --with-model     # 新机器：还会补 Ollama 模型
# 已经下载过模型：./install.sh
```

脚本会：

1. 复制 `hex.config.ts` 到 `~/.config/hex/hex.config.ts`。已有的不同版本会先备份成 `.bak.<时间戳>`。
2. 计算 `sha256("hex.config.ts\0" + 文件内容 + "\0")`，写入
   `~/Library/Application Support/hex/transform-trust.json`。这等于在 Hex 的 Output 面板里点了 Allow：只批准这份配置对 `127.0.0.1` 的 fetch，不涉及 exec。
3. 确保 Hex 在运行，然后把 `zh-cleanup-ollama` 追加进
   `dictation_processing.default_mode.transformations`。只改这一个数组，其他设置原样保留。
4. `--with-model` 时，如果 Ollama 里没有 `qwen3.5:4b`，启动 Ollama 并 `ollama pull qwen3.5:4b`。

验证：

```sh
hex commands check
hex settings get dictation_processing.default_mode --json
python3 tests/eval.py --unit     # 离线单测：CJK 门控、标签/引号剥离、长度与空值校验
python3 tests/eval.py            # 在线回归：直接调用本机 Ollama qwen3.5:4b 跑 tests/cases.json
```

Hex 的 Output 面板里也应该能看到 Global mode 的 `中文整理 · Ollama` 步骤。

## 修改配置

改本仓库里的 `hex.config.ts`，然后重新运行 `./install.sh`。Hex 会热重载；配置内容变了，hash 也会变，脚本会重写 trust 文件，所以不用手动点 Allow。

## 不纳入仓库

- Hex 应用本身和模型权重。
- `~/.config/hex/hex.d.ts`、`~/.config/hex/AGENTS.md`、`~/.config/hex/tsconfig.json`：`hex commands init` 生成，Hex 可能刷新。仓库根目录的 `AGENTS.md` 是给编码代理的项目说明，不在此列。
- `~/Library/Application Support/hex/settings.json` 等应用数据；脚本只合并它需要的那个字段。
- Ollama 的数据目录。

## 注意

- 如果以后加了 per-app 的 mode，选中的 mode 会替换 Global 的 transformations；记得在那个 mode 里也勾上 `中文整理 · Ollama`。
- Ollama 必须保持运行；否则该 transform 失败，Hex 会回退到未清理的原文。
- 这台 Mac 的 Apple Intelligence 清理（`clean-up-apple-intelligence`）仍因 `deviceNotEligible` 不可用；本配置不依赖它。
