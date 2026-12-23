# 虚构样例（synthetic vector-only bar demo, not real research data）.
# 用途：assets 演示与单元测试；提供 make_figure() 返回 matplotlib Figure。
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots(figsize=(3.3, 2.3))
    cats = ['A', 'B', 'C', 'D']
    vals = [2.4, 3.1, 1.7, 2.9]
    err = [0.2, 0.3, 0.15, 0.25]
    ax.bar(cats, vals, yerr=err, width=0.55, color='#4c72b0', edgecolor='black',
           linewidth=0.3, capsize=3, error_kw=dict(lw=0.3))
    ax.plot(cats, [v + 0.5 for v in vals], 'o-', lw=0.35, ms=3, color='#dd8452',
            label='trend')
    ax.set_ylabel('score (a.u.)', fontsize=8)
    ax.set_title('Vector-only demo', fontsize=9)
    ax.tick_params(labelsize=7)
    ax.legend(fontsize=6)
    ax.grid(True, axis='y', lw=0.25, alpha=0.5)
    fig.tight_layout()
    return fig
