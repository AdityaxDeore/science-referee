"""Toy: does 'midpoint thresholding' beat 'prior-aware (Bayes) thresholding'?

Two 1-D gaussian classes (means 0 and 1.5, sd 1), minority class has prob `imbalance`.
Effect = score(midpoint) - score(bayes). The sign depends on the metric:
accuracy favours Bayes, balanced_accuracy favours midpoint.
Params (JSON on stdin): n_train, label_noise, imbalance, metric, seed.
"""
import json, math, random, sys

P = json.load(sys.stdin)
rng = random.Random(P["seed"])
MU = (0.0, 1.5)


def sample(n, p, r):
    ys = [1 if r.random() < p else 0 for _ in range(n)]
    return [r.gauss(MU[y], 1.0) for y in ys], ys


xs, ys = sample(int(P["n_train"]), P["imbalance"], rng)
ys = [(1 - y) if rng.random() < P["label_noise"] else y for y in ys]   # noisy train labels
g0 = [x for x, y in zip(xs, ys) if y == 0] or [0.0]
g1 = [x for x, y in zip(xs, ys) if y == 1] or [1.0]
m0, m1 = sum(g0) / len(g0), sum(g1) / len(g1)
p_hat = min(max(len(g1) / len(xs), 1e-3), 1 - 1e-3)
mid = (m0 + m1) / 2
bayes = mid + math.log((1 - p_hat) / p_hat) / max(m1 - m0, 1e-6)

tx, ty = sample(4000, P["imbalance"], random.Random(P["seed"] + 10_000))


def score(t):
    tp = sum(1 for x, y in zip(tx, ty) if y == 1 and x > t)
    tn = sum(1 for x, y in zip(tx, ty) if y == 0 and x <= t)
    n1 = sum(ty); n0 = len(ty) - n1
    if P["metric"] == "accuracy":
        return (tp + tn) / len(ty)
    return (tp / max(n1, 1) + tn / max(n0, 1)) / 2


print(json.dumps({"effect": score(mid) - score(bayes)}))
