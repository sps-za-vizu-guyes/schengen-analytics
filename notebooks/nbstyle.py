"""Общий вид графиков в ноутбуках: один синий оттенок для величин, спокойные оси и сетка."""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

SURFACE = "#fcfcfb"
INK, INK_2, MUTED = "#0b0b0b", "#52514e", "#898781"
GRID, AXIS = "#e1e0d9", "#c3c2b7"
BLUE, BLUE_LIGHT = "#2a78d6", "#86b6ef"
# От фона к тёмно-синему: чем больше значение, тем темнее ячейка.
BLUES = LinearSegmentedColormap.from_list("blues", [SURFACE, "#cde2fb", "#6da7ec", "#2a78d6", "#0d366b"])


def setup() -> None:
    plt.rcParams.update({
        "figure.dpi": 110, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE, "font.family": ["Helvetica Neue", "Arial", "DejaVu Sans"],
        "font.size": 10, "text.color": INK, "axes.edgecolor": AXIS, "axes.labelcolor": INK_2,
        "axes.titlecolor": INK, "axes.titlesize": 12, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "axes.titlepad": 12, "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
        "grid.color": GRID, "grid.linewidth": 0.6, "xtick.color": MUTED, "ytick.color": INK_2,
        "xtick.major.size": 0, "ytick.major.size": 0, "legend.frameon": False,
    })
    pd.set_option("display.max_colwidth", 80)
    pd.set_option("display.width", 200)


def number(value: float, digits: int = 0) -> str:
    """12345.6 -> «12 346»: пробел между разрядами, запятая в дробной части."""
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def percent(series: pd.Series, digits: int = 0) -> pd.Series:
    """Доли 0..1 -> строки «55%» для таблиц."""
    return series.map(lambda v: f"{v:.{digits}%}".replace(".", ","))


def hbar(series: pd.Series, title: str, digits: int = 0, figsize=(9, 5)):
    """Горизонтальные столбцы по убыванию; значение подписано у конца столбца, ось X скрыта."""
    data = series.iloc[::-1]
    fig, ax = plt.subplots(figsize=figsize)
    ax.barh(data.index, data.values, color=BLUE, height=0.6)
    ax.set_title(title)
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.set_xticks([])
    ax.margins(x=0.1)
    for y, value in enumerate(data.values):
        ax.annotate(number(value, digits), (value, y), xytext=(5, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK_2)
    fig.tight_layout()
    return ax


def heatmap(table: pd.DataFrame, title: str, digits: int = 0, as_percent: bool = False, figsize=(9, 5)):
    """Таблица чисел цветом: чем больше значение, тем темнее ячейка; пустые ячейки остаются фоном."""
    values = table.to_numpy(dtype=float)
    fig, ax = plt.subplots(figsize=figsize)
    ax.imshow(np.ma.masked_invalid(values), cmap=BLUES, aspect="auto", vmin=0)
    ax.set_title(title)
    ax.set_xticks(range(table.shape[1]), table.columns)
    ax.set_yticks(range(table.shape[0]), table.index)
    ax.xaxis.tick_top()
    ax.grid(False)
    for side in ax.spines.values():
        side.set_visible(False)
    # Просвет в цвет фона между ячейками.
    ax.set_xticks(np.arange(-0.5, table.shape[1]), minor=True)
    ax.set_yticks(np.arange(-0.5, table.shape[0]), minor=True)
    ax.grid(which="minor", color=SURFACE, linewidth=2)
    ax.tick_params(which="minor", length=0)
    dark = np.nanmax(values) * 0.55
    for (row, column), value in np.ndenumerate(values):
        if np.isfinite(value):
            label = f"{value:.{digits}%}".replace(".", ",") if as_percent else number(value, digits)
            ax.text(column, row, label, ha="center", va="center", fontsize=9,
                    color="white" if value > dark else INK)
    fig.tight_layout()
    return ax
