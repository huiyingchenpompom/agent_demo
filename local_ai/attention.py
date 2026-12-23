"""Small numerical examples only. No model weights, network or extra libraries."""
import argparse
import math


def softmax(scores):
    peak = max(scores)
    terms = [math.exp(s - peak) for s in scores]
    return [x / sum(terms) for x in terms]


def attention(q, keys, values):
    scale = math.sqrt(len(q))
    scores = [sum(x*y for x, y in zip(q, k, strict=True)) / scale for k in keys]
    weights = softmax(scores)
    context = [sum(w*x for w, x in zip(weights, col, strict=True))
               for col in zip(*values, strict=True)]
    return scores, weights, context


def cache_bytes(tokens, heads=8, bytes_per_value=2):
    # Single sequence, no allocator overhead or shared prefixes.
    return 2 * 36 * tokens * heads * 128 * bytes_per_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--focus", choices=["transport", "trigger"], default="transport")
    parser.add_argument("--tokens", type=int, default=4096)
    parser.add_argument("--temperature", type=float, default=1.0)
    args = parser.parse_args()
    if not 1 <= args.tokens <= 262144 or not 0.01 <= args.temperature <= 10:
        parser.error("tokens 1..262144, temperature 0.01..10")
    q = [1, 0] if args.focus == "transport" else [0, 1]
    scores, weights, context = attention(q, [[2, 0], [0, 2]], [[1, 0], [0, 1]])
    print("实验 1 · 手工构造单头，两个可见位置分别表示丢包、触发。并非读取模型内部。")
    for name, vector in [("Q", q), ("缩放分数", scores), ("注意力权重", weights), ("输出向量", context)]:
        print(name, [round(x, 4) for x in vector])
    print("实验 2 · 独立的下一 token 采样示例，假设三个分数为 2、1、0。")
    probs = softmax([x / args.temperature for x in [2, 1, 0]])
    print("温度", args.temperature, "概率", [round(x, 4) for x in probs])
    print("实验 3 · 假设 KV 采用 16 位数值，按 36 层、头维 128 估算单序列缓存")
    for heads in (8, 32):
        print(heads, "个 KV 头", cache_bytes(args.tokens, heads)/2**20, "MiB")


if __name__ == "__main__":
    main()
