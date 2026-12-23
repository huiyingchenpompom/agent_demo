# 微调一个小型评审分类器

主评审使用本机 Qwen3 4B，检索使用 Qwen3 Embedding 0.6B。这个实验另外使用 [SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct)。三个角色彼此独立，适配器不加载到 Qwen。

## 真实训练步骤

以下命令从仓库根目录执行。主程序不需要安装训练依赖。模型和适配器均保存在 Git 忽略的 .local 目录。

```powershell
py -3.12 -m venv .local/review-train
$t = '.\.local\review-train\Scripts\python.exe'
& $t -m pip install -r dev_assistant/review/training/requirements.txt
# 已有本地模型时跳过，仅首次下载需要网络
& $t -c "from huggingface_hub import snapshot_download; snapshot_download('HuggingFaceTB/SmolLM2-135M-Instruct', revision='12fd25f77366fa6b3b4b768ec3050bf629380bac', local_dir='.local/smollm2-135m', allow_patterns=['config.json','tokenizer_config.json','tokenizer.json','model.safetensors'])"
# 先训练，已有输出时请使用新的 --out 目录
& $t dev_assistant/review/training/train.py
# 单独重新加载适配器验证
& $t dev_assistant/review/training/train.py --evaluate
```

[样本](cases.jsonl) 是自建英文规则和 C++ 条件表达式。A 表示满足所给规则，B 表示违反。程序检查完全重复的输入和跨集合的同组泄漏。训练使用 preview、frame、account、job 四组共 8 条，测试只含 packet、cache 两组共 6 条。示例有意包含只需要单条件、使用逻辑或的情况，避免把所有单条件都判断成错误。

[train.py](train.py) 只训练最后两层的 Q、V 投影上的 [LoRA](https://huggingface.co/docs/peft/developer_guides/lora) 低秩矩阵。r=4，alpha=8，15,360 个可训练参数，CPU，固定随机种子，AdamW 共 12 步。只从最后位置取空格加 A 和空格加 B 的两个 logit，计算二分类交叉熵。没有训练生成整段评语。

| 自建集合 | 原模型答对 | 加载适配器后答对 | 原损失 | 新损失 |
|---|---:|---:|---:|---:|
| 训练 | 4/8 | 6/8 | 0.72088 | 0.54114 |
| 留出测试 | 3/6 | 3/6 | 0.74413 | 0.68437 |

重新加载后得到相同结果。损失下降可能只是分数向正确方向移动，仍没有跨过决定标签的分界。数据太少，不能声称实际评审准确率提高，当前不接入主流程。

## 换成有授权的历史数据时

1. 在独立受控环境筛选已解决问题。保留触发变更、当时有效的约束、审查理由和修复验证。清理路径、身份、凭据、业务标识及客户数据。
2. 正负样本都要有证据。评审中没人评论不能直接标为正确。对争议样本由维护者复核，必要时排除。
3. 按问题簇、项目、时间切分。同一次修复的正反例放在同一集合。输入不能含修复后的结论。将简短审查规则转换为 group、split、rule、code、label 五个字段，按本地路径传入 --data。每条限 128 token。保留最终测试集，迭代参数另设验证集。
4. 对比静态规则、检索增强、适配器三种基线，统计误报、漏报、校准与成本。若要训练生成式审查模型，需要另外准备带引用和修改建议的完整答案，并对答案 token 计算训练损失。
5. 正式接入前做独立复测、版本记录和回退方案。数据、模型和适配器按内部权限管理，不上传公共仓库。
