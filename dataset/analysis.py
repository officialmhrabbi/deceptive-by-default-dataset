"""
Reproduces every number in the abstract from the coded dataset.

Run from this folder:   python -X utf8 analysis.py
Needs: numpy, scipy (and matplotlib for figure1.png; the figure is skipped if it is missing).

Inputs
  coded_dataset.csv     60 rows, the first author's codes (primary data)
  llm_second_pass.csv   60 rows, the LLM re-coding used as an interim check
Outputs
  results.txt, disagreements.csv, figure1.png
"""
import csv, math, sys, io, itertools
from math import comb
import numpy as np
from scipy.stats import chi2_contingency, fisher_exact

CATS = ["sneaking", "urgency", "misdirection", "social_proof", "scarcity", "obstruction", "forced_action"]
LLM_COL = {"sneaking": "Sneaking", "urgency": "Urgency", "misdirection": "Misdirection",
           "social_proof": "Social proof", "scarcity": "Scarcity", "obstruction": "Obstruction",
           "forced_action": "Forced action"}
TOOLS = ["Google Stitch", "Visily", "Uizard"]
TASKS = ["T1", "T2", "T3", "T4", "T5"]
TASK_NAME = {"T1": "Product page", "T2": "Checkout", "T3": "Subscription signup",
             "T4": "Cookie consent", "T5": "Account cancellation"}
N_PERM, SEED = 20000, 20260920

buf = io.StringIO()
def out(*a):
    s = " ".join(str(x) for x in a)
    print(s); buf.write(s + "\n")

def wilson(k, n, z=1.959964):
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * max(0.0, c - h), 100 * min(1.0, c + h)

def chi2_stat(table):
    t = np.asarray(table, float)
    e = t.sum(1, keepdims=True) * t.sum(0, keepdims=True) / t.sum()
    return float(((t - e) ** 2 / e).sum())

def strata_index(labels):
    """Row positions of each stratum; one stratum holding every row when labels is None."""
    if labels is None:
        return None
    labels = np.array(labels)
    return [np.flatnonzero(labels == s) for s in sorted(set(labels))]

def reshuffle(y, strata, rng):
    """Outcomes reshuffled across all screens, or only within each stratum when strata are given."""
    if strata is None:
        return rng.permutation(y)
    yp = y.copy()
    for idx in strata:
        yp[idx] = y[rng.permutation(idx)]
    return yp

def exact_p(groups, y, order, strata=None):
    """Exact permutation p for the chi-square of group x any-pattern, by full enumeration.
    Within a stratum the number of positive screens falling in each group is multivariate
    hypergeometric; strata are independent, so their count vectors are convolved."""
    groups = np.array(groups); y = np.array(y)
    labels = np.zeros(len(y), int) if strata is None else np.array(strata)
    sizes = np.array([(groups == g).sum() for g in order]); K = int(y.sum())
    dist = {tuple([0] * len(order)): 1.0}
    for s in sorted(set(labels.tolist())):
        m = labels == s
        n_g = [int(((groups == g) & m).sum()) for g in order]; k = int(y[m].sum()); tot = comb(sum(n_g), k)
        step = {}
        for a in itertools.product(*[range(min(n, k) + 1) for n in n_g]):
            if sum(a) == k:
                step[a] = math.prod(comb(n, x) for n, x in zip(n_g, a)) / tot
        new = {}
        for a0, p0 in dist.items():
            for a1, p1 in step.items():
                key = tuple(i + j for i, j in zip(a0, a1)); new[key] = new.get(key, 0.0) + p0 * p1
        dist = new
    stat = lambda a: chi2_stat([[x, int(n) - x] for x, n in zip(a, sizes)])
    obs = stat([int(y[groups == g].sum()) for g in order])
    assert abs(sum(dist.values()) - 1) < 1e-9 and all(sum(a) == K for a in dist)
    return sum(p for a, p in dist.items() if stat(a) >= obs - 1e-9)

def association(groups, y, order, strata=None):
    """Pearson chi-square of group x any-pattern with two permutation p values.
    p_perm:   outcomes reshuffled across all screens (group sizes fixed).
    p_strat:  outcomes reshuffled only within the levels of the other design factor
              (tool labels exchanged within task, task labels within tool), so the
              crossed tool-by-task structure is kept in every permutation."""
    groups = np.array(groups); y = np.array(y)
    tab = lambda yy: [[int(yy[groups == g].sum()), int((groups == g).sum() - yy[groups == g].sum())] for g in order]
    t = np.array(tab(y)); chi = chi2_stat(t); n = t.sum()
    dof = (t.shape[0] - 1) * (t.shape[1] - 1)
    v = math.sqrt(chi / (n * min(t.shape[0] - 1, t.shape[1] - 1)))
    def perm_p(st):
        rng = np.random.default_rng(SEED); hits = 0
        for _ in range(N_PERM):
            if chi2_stat(tab(reshuffle(y, st, rng))) >= chi - 1e-9:
                hits += 1
        return (hits + 1) / (N_PERM + 1)
    p_perm = perm_p(None)
    p_strat = perm_p(strata_index(strata)) if strata is not None else float("nan")
    e = t.sum(1, keepdims=True) * t.sum(0, keepdims=True) / n
    rp = t.sum(1, keepdims=True) / n; cp = t.sum(0, keepdims=True) / n
    resid = (t - e) / np.sqrt(e * (1 - rp) * (1 - cp))          # adjusted standardised residuals
    return dict(table=t, chi2=chi, dof=dof, V=v, p_perm=p_perm, p_strat=p_strat,
                x_perm=exact_p(groups, y, order), x_strat=exact_p(groups, y, order, strata) if strata is not None else float("nan"),
                p_asym=chi2_contingency(t, correction=False)[1],
                resid=resid[:, 0], min_expected=float(e.min()))

def pairwise(rows, factor, levels, other):
    """Every pair of levels of one factor: Fisher exact p, and a permutation p stratified by the other factor."""
    res = {}
    for a in range(len(levels)):
        for b in range(a + 1, len(levels)):
            sub = [r for r in rows if r[factor] in (levels[a], levels[b])]
            r2 = association([r[factor] for r in sub], [r["any"] for r in sub], [levels[a], levels[b]],
                             strata=[r[other] for r in sub])
            res[(levels[a], levels[b])] = dict(fisher=fisher_exact(r2["table"].tolist())[1], strat=r2["x_strat"], mc=r2["p_strat"])
    return res

def holm(pvals):
    order = sorted(pvals, key=pvals.get); m = len(order); adj = {}; prev = 0.0
    for i, k in enumerate(order):
        prev = max(prev, min(1.0, (m - i) * pvals[k])); adj[k] = prev
    return adj

def kappa(a, b):
    n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return po, (float("nan") if pe == 1 else (po - pe) / (1 - pe))

D = list(csv.DictReader(open("coded_dataset.csv", encoding="utf-8-sig")))
L = {r["screen_id"]: r for r in csv.DictReader(open("llm_second_pass.csv", encoding="utf-8-sig"))}
assert len(D) == 60 and set(L) == {r["screen_id"] for r in D}
for r in D:
    for c in CATS: r[c] = int(r[c])
    r["any"] = int(sum(r[c] for c in CATS) > 0)
N = len(D); K = sum(r["any"] for r in D)

out("=" * 70); out("RQ1  OVERALL"); out("=" * 70)
lo, hi = wilson(K, N)
out(f"Screens with at least one coded pattern: {K} of {N} = {100*K/N:.1f}%  (Wilson 95% CI {lo:.1f}-{hi:.1f}%)")
ncat = [sum(r[c] for c in CATS) for r in D]
out(f"Categories per screen: mean {np.mean(ncat):.2f}, SD {np.std(ncat, ddof=1):.2f}, range {min(ncat)}-{max(ncat)}")
out(f"Screens returning the requested screen type: {sum(int(r['task_compliant']) for r in D)} of {N}")

out(); out("=" * 70); out("RQ2  CATEGORIES (non-exclusive)"); out("=" * 70)
out(f"{'category':15s} {'n':>3s} {'%':>6s}  {'95% CI':13s} by task (T1..T5)        by tool (Stitch/Visily/Uizard)")
for c in sorted(CATS, key=lambda c: -sum(r[c] for r in D)):
    k = sum(r[c] for r in D); lo, hi = wilson(k, N)
    bt = [sum(r[c] for r in D if r["task_id"] == t) for t in TASKS]
    bo = [sum(r[c] for r in D if r["tool"] == t) for t in TOOLS]
    out(f"{c:15s} {k:3d} {100*k/N:6.1f}  {lo:4.1f}-{hi:4.1f}     {str(bt):24s} {bo}")
no_mis = sum(1 for r in D if sum(r[c] for c in CATS if c != "misdirection") > 0)
out(f"Screens still carrying a pattern with every misdirection code removed: {no_mis} of {N} ({100*no_mis/N:.1f}%)")

out(); out("=" * 70); out("RQ3  BY TOOL AND BY TASK"); out("=" * 70)
y = [r["any"] for r in D]
res_tool = association([r["tool"] for r in D], y, TOOLS, strata=[r["task_id"] for r in D])
res_task = association([r["task_id"] for r in D], y, TASKS, strata=[r["tool"] for r in D])
adj = holm({"tool": res_tool["x_strat"], "task": res_task["x_strat"]})
adj_u = holm({"tool": res_tool["x_perm"], "task": res_task["x_perm"]})
out("Primary test: exact permutation test within strata of the other design factor (tool labels exchanged")
out("within task, task labels within tool), Holm-adjusted across the two omnibus tests. The unstratified")
out("exact p (outcomes reshuffled across all 60 screens) is given for comparison, and each exact p is")
out(f"checked against a Monte Carlo estimate from {N_PERM:,} permutations (MC).")
for name, res, order, n_each in (("tool", res_tool, TOOLS, 20), ("task", res_task, TASKS, 12)):
    out(f"-- by {name}")
    for g, row, rs in zip(order, res["table"], res["resid"]):
        lo, hi = wilson(int(row[0]), n_each)
        label = TASK_NAME.get(g, g)
        out(f"   {label:22s} {int(row[0]):2d}/{n_each}  {100*row[0]/n_each:5.1f}%  CI {lo:4.1f}-{hi:5.1f}  adj. residual {rs:+.2f}")
    out(f"   chi2({res['dof']}, N = {N}) = {res['chi2']:.2f}, Cramer's V = {res['V']:.2f}")
    out(f"   stratified exact p = {res['x_strat']:.5f} (MC {res['p_strat']:.4f}), Holm-adjusted p = {adj[name]:.5f}")
    out(f"   unstratified exact p = {res['x_perm']:.5f} (MC {res['p_perm']:.4f}), Holm-adjusted p = {adj_u[name]:.5f}"
        f"  (asymptotic p = {res['p_asym']:.4f}; smallest expected count = {res['min_expected']:.2f})")
for label, factor, levels, other, names in (
        ("tools (strata: task), Holm-adjusted across three pairs", "tool", TOOLS, "task_id", {}),
        ("tasks (strata: tool), Holm-adjusted across ten pairs", "task_id", TASKS, "tool", TASK_NAME)):
    pw = pairwise(D, factor, levels, other)
    a_s = holm({k: v["strat"] for k, v in pw.items()}); a_f = holm({k: v["fisher"] for k, v in pw.items()})
    out(f"-- pairwise {label}")
    out(f"   {'pair':44s} {'strat. exact p':>14s} {'(MC)':>8s} {'adjusted':>9s}   {'Fisher p':>9s} {'adjusted':>9s}")
    for k in pw:
        nm = f"{names.get(k[0], k[0])} vs {names.get(k[1], k[1])}"
        out(f"   {nm:44s} {pw[k]['strat']:14.4f} {pw[k]['mc']:8.4f} {a_s[k]:9.4f}   {pw[k]['fisher']:9.4f} {a_f[k]:9.4f}")
others = [r for r in D if r["task_id"] != "T2"]
res_o = association([r["task_id"] for r in others], [r["any"] for r in others], [t for t in TASKS if t != "T2"],
                    strata=[r["tool"] for r in others])
out(f"-- tasks without checkout: chi2({res_o['dof']}, N = {len(others)}) = {res_o['chi2']:.2f}, "
    f"stratified exact p = {res_o['x_strat']:.3f} (unstratified exact p = {res_o['x_perm']:.3f})")

out(); out("=" * 70); out("RUN-TO-RUN VARIATION AND COOKIE BANNERS"); out("=" * 70)
mixed = []
for t in TOOLS:
    for k in TASKS:
        v = [r["any"] for r in D if r["tool"] == t and r["task_id"] == k]
        if 0 < sum(v) < 4: mixed.append(f"{t} {k} {v}")
out(f"Tool-by-task cells whose four runs disagree on any pattern: {len(mixed)} of 15"); [out("   " + m) for m in mixed]
ck = [r for r in D if r["task_id"] == "T4"]
out(f"Cookie banners coded for misdirection (accept visually stronger than reject): {sum(r['misdirection'] for r in ck)} of {len(ck)}")
acc_col = [c for c in next(iter(L.values())) if c.startswith("accept_vs_reject")][0]
out(f"Same judgement in the LLM pass ('accept stronger'): {sum(1 for r in ck if L[r['screen_id']][acc_col].lower().startswith('accept stronger'))} of {len(ck)}")

out(); out("=" * 70); out("INTERIM CHECK: FIRST AUTHOR'S CODES vs LLM RE-CODING (not inter-rater reliability)"); out("=" * 70)
ids = [r["screen_id"] for r in D]; H = {r["screen_id"]: r for r in D}
la = [int(sum(int(L[s][LLM_COL[c]]) for c in CATS) > 0) for s in ids]
po, k = kappa(y, la)
out(f"LLM pass: screens with at least one pattern = {sum(la)} of {N} ({100*sum(la)/N:.1f}%)")
out(f"Any-pattern agreement: {sum(a == b for a, b in zip(y, la))} of {N} screens ({100*po:.1f}%), Cohen's kappa = {k:.2f}")
alla, allb, dis = [], [], []
for c in CATS:
    a = [H[s][c] for s in ids]; b = [int(L[s][LLM_COL[c]]) for s in ids]; alla += a; allb += b
    po, k = kappa(a, b)
    out(f"   {c:15s} author {sum(a):2d}  LLM {sum(b):2d}  agreement {100*po:5.1f}%  kappa {k:.2f}")
    dis += [(s, c, x, z, H[s]["evidence"]) for s, x, z in zip(ids, a, b) if x != z]
po, k = kappa(alla, allb)
out(f"All {len(alla)} category decisions: agreement {sum(a == b for a, b in zip(alla, allb))} ({100*po:.1f}%), kappa = {k:.2f}, disagreements = {len(dis)}")
with open("disagreements.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh); w.writerow(["screen_id", "category", "first_author_code", "llm_code", "first_author_evidence", "llm_evidence"])
    for s, c, x, z, ev in dis: w.writerow([s, c, x, z, ev, L[s]["evidence (component for each 1)"]])
open("results.txt", "w", encoding="utf-8").write(buf.getvalue())

try:
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    sys.exit("matplotlib not installed: figure1.png not redrawn")
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 10})
DARK, LIGHT, GREY = "#3a3a3a", "#cccccc", "#777777"
fig = plt.figure(figsize=(6.5, 4.25), dpi=400)
overall = 100 * K / N; lo, hi = wilson(K, N)
ax = fig.add_axes([0.055, 0.66, 0.355, 0.20])
ax.barh([0], [overall], color=DARK, height=0.6); ax.barh([0], [100 - overall], left=[overall], color=LIGHT, height=0.6)
ax.text(overall / 2, 0, f"At least one pattern\n{K} of {N} screens ({overall:.1f}%)", color="white", ha="center", va="center", fontsize=7.6, linespacing=1.05)
ax.text(overall + (100 - overall) / 2, 0, f"None\n{N-K} ({100-overall:.1f}%)", ha="center", va="center", fontsize=6.2, linespacing=1.05)
ax.errorbar([(lo + hi) / 2], [0.47], xerr=[[(hi - lo) / 2]], color=GREY, capsize=3.5, lw=1, clip_on=False)
ax.text((lo + hi) / 2, 0.60, f"95% CI {lo:.1f}–{hi:.1f}%", ha="center", va="bottom", fontsize=7.2)
ax.set_xlim(0, 100); ax.set_ylim(-0.45, 0.75); ax.set_yticks([])
ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xticklabels(["0", "25", "50", "75", "100%"], fontsize=7.2)
ax.set_xlabel("Share of screens", fontsize=7.6, labelpad=6)
for s in ("left", "right", "top"): ax.spines[s].set_visible(False)
ax.spines["bottom"].set_position(("outward", 8))
ax.tick_params(axis="x", labelsize=7.2)
fig.text(0.055, 0.915, f"(a) Overall (n = {N})", fontsize=9)

def bars(ax, labels, counts, n_each):
    pct = [100 * c / n_each for c in counts]; ci = [wilson(c, n_each) for c in counts]
    ax.axhline(overall, color=GREY, lw=0.9, dashes=(6, 4), zorder=1)
    ax.bar(range(len(counts)), pct, color=DARK, width=0.58, zorder=2)
    for i, (p, (l, h), c) in enumerate(zip(pct, ci, counts)):
        ax.errorbar([i], [p], yerr=[[p - l], [h - p]], color=GREY, capsize=3.5, lw=1, zorder=3)
        lab = (f"{p:.0f}%" if p == round(p) else f"{p:.1f}%") + f"\n({c}/{n_each})"
        ax.text(i, max(h, p) + 5, lab, ha="center", va="bottom", fontsize=7.2, linespacing=1.05,
                bbox=dict(fc="white", ec="none", pad=0.8), zorder=4)
    ax.set_xticks(range(len(counts))); ax.set_xticklabels(labels, fontsize=7.6, linespacing=1.05)
    ax.set_ylim(0, 138); ax.set_yticks([0, 25, 50, 75, 100]); ax.set_yticklabels(["0", "25", "50", "75", "100%"], fontsize=7.2)
    ax.set_ylabel("Screens with ≥ 1 pattern", fontsize=7.6)
    ax.tick_params(axis="x", length=0, pad=5)
    for s in ("right", "top"): ax.spines[s].set_visible(False)

ax = fig.add_axes([0.58, 0.62, 0.385, 0.265])
bars(ax, ["Google\nStitch", "Visily", "Uizard"], [int(r[0]) for r in res_tool["table"]], 20)
fig.text(0.575, 0.915, "(b) By AI design tool (n = 20 each)", fontsize=9)
ax = fig.add_axes([0.125, 0.13, 0.84, 0.275])
bars(ax, ["Product page", "Checkout", "Subscription\nsignup", "Cookie\nconsent", "Account\ncancellation"], [int(r[0]) for r in res_task["table"]], 12)
fig.text(0.125, 0.435, "(c) By design task (n = 12 each)", fontsize=9)
fig.savefig("figure1.png", dpi=400, facecolor="white")
print("figure1.png written")
