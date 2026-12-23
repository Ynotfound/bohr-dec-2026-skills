# 虚构样例（synthetic demo figure, not real research data）.
# 用途：assets 演示与单元测试；提供 make_figure() 返回 matplotlib Figure。
import matplotlib
matplotlib.use('Agg')
import numpy as np
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots(figsize=(3.6, 2.6))
    x = np.linspace(0, 10, 40)
    y = np.sin(x) * 2 + 3
    ax.plot(x, y, color='#1f4e79', lw=0.4, label='signal')
    ax.fill_between(x, y - 0.4, y + 0.4, color='#1f4e79', alpha=0.25)
    ax.errorbar(x[::4], y[::4], yerr=0.3, fmt='o', ms=3, lw=0.3, capsize=2,
                color='#c0392b', label='obs')
    ax.scatter(x[::5], y[::5] - 0.8, s=14, color='#27ae60', alpha=0.5)
    g = np.linspace(0, 1, 120)
    xx, yy = np.meshgrid(g, g)
    z = np.sin(xx * 6) * np.cos(yy * 5)
    ax.imshow(z, extent=(0, 2, 0, 1.2), origin='lower', cmap='viridis',
              aspect='auto', interpolation='bilinear', alpha=0.85)
    ax.text(6.0, 4.2, 'peak 3.1', fontsize=7, alpha=0.6, color='black')
    ax.set_xlabel('time (s)', fontsize=8)
    ax.set_ylabel('amplitude (mV)', fontsize=8)
    ax.set_title('Synthetic demo', fontsize=9)
    ax.grid(True, lw=0.3, alpha=0.4)
    ax.tick_params(labelsize=7)
    ax.legend(fontsize=6, frameon=True, loc='upper right')
    fig.tight_layout()
    return fig
