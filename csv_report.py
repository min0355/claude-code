"""CSV 파일을 읽어 요약(summary.md)과 차트(PNG)를 만든다.

사용법: python csv_report.py 데이터.csv [-o 결과폴더] [--agg mean|sum]
"""

import argparse
import math
import re
import sys
import unicodedata
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

ENCODINGS = {"utf-8-sig": "UTF-8", "cp949": "CP949"}
DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m",
    "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S",
)
# 0으로 시작하는 값(전화번호, 우편번호)은 숫자로 보지 않는다.
NUMBER = re.compile(
    r"[+-]?(?=\.?\d)(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)?(?:\.\d+)?(?:[eE][+-]?\d+)?", re.ASCII
)
KOREAN_FONTS = (
    "Malgun Gothic", "Apple SD Gothic Neo", "AppleGothic",
    "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR",
)
MAX_PANELS = 6
TOP_CATEGORIES = 10
AGG_LABEL = {"mean": "평균", "sum": "합계"}

BLUE, GRAY = "#257de0", "#c2c2c2"
INK, INK_SOFT, GRID = "#191919", "#666666", "#e7e7e7"


class ReportError(Exception):
    """사용자에게 그대로 보여 줄 오류."""


# ---------- 읽기 ----------

def is_number(text):
    return NUMBER.fullmatch(text) is not None and math.isfinite(float(text.replace(",", "")))


def convert(column):
    """문자열 열을 숫자나 날짜로 바꾼다. 모든 값이 맞을 때만 바꾼다."""
    values = column.dropna()
    if values.empty:
        return column
    if values.map(is_number).all():
        return pd.to_numeric(column.str.replace(",", "")).astype(float)
    for fmt in DATE_FORMATS:
        dates = pd.to_datetime(column, format=fmt, errors="coerce")
        if dates.notna().sum() == len(values):
            return dates
    return column


def load_csv(path):
    """CSV를 읽어 (데이터프레임, 인코딩, 경고 목록)을 돌려준다."""
    for encoding, encoding_name in ENCODINGS.items():
        try:
            raw = pd.read_csv(path, dtype=str, encoding=encoding, skipinitialspace=True)
            break
        except UnicodeDecodeError:
            continue
        except pd.errors.EmptyDataError:
            raise ReportError("파일이 비어 있습니다.") from None
        except pd.errors.ParserError as error:
            raise ReportError(f"CSV 형식이 올바르지 않습니다: {error}") from None
        except OSError as error:
            raise ReportError(f"파일을 열 수 없습니다: {error}") from None
    else:
        raise ReportError("인코딩을 알 수 없습니다. UTF-8이나 CP949로 저장해 주세요.")

    # 데이터 칸이 제목보다 많으면 pandas가 첫 열을 인덱스로 돌려 열이 밀린다.
    if not isinstance(raw.index, pd.RangeIndex):
        raise ReportError("데이터 행의 칸 수가 제목 행보다 많습니다.")
    if raw.empty:
        raise ReportError("제목 행만 있고 데이터가 없습니다.")

    raw.columns = [str(name).strip() for name in raw.columns]
    raw = raw.apply(lambda column: column.str.strip())
    raw = raw.mask(raw == "")
    data = pd.DataFrame({name: convert(raw[name]) for name in raw.columns})

    warnings = []
    for name in kinds(data)["text"]:
        values = data[name].dropna()
        numeric = values.map(is_number).sum() if len(values) else 0
        if numeric > len(values) / 2:
            warnings.append(
                f"'{name}' 열은 대부분 숫자지만 숫자가 아닌 값이 {len(values) - numeric}개 있어 글자로 처리했습니다."
            )
    return data, encoding_name, warnings


def kinds(data):
    """열 이름을 종류별로 나눈다."""
    result = {"number": [], "date": [], "text": []}
    for name in data.columns:
        if pd.api.types.is_datetime64_any_dtype(data[name]):
            result["date"].append(name)
        elif pd.api.types.is_numeric_dtype(data[name]):
            result["number"].append(name)
        else:
            result["text"].append(name)
    return result


# ---------- 요약 ----------

def fmt(value):
    if pd.isna(value):
        return "-"
    if float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4g}"


def fmt_date(value):
    if pd.isna(value):
        return "-"
    return f"{value:%Y-%m-%d}" if value == value.normalize() else f"{value:%Y-%m-%d %H:%M:%S}"


def width(text):
    """터미널에서 차지하는 칸 수. 한글은 두 칸이다."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def table(header, rows):
    cells = [[str(c).replace("|", "\\|").replace("\n", " ") for c in row] for row in [header, *rows]]
    widths = [max(width(row[i]) for row in cells) for i in range(len(header))]
    lines = ["| " + " | ".join(c + " " * (w - width(c)) for c, w in zip(row, widths)) + " |" for row in cells]
    lines.insert(1, "|" + "|".join("-" * (w + 2) for w in widths) + "|")
    return "\n".join(lines)


def summarize(data, name, encoding, warnings=()):
    kind = kinds(data)
    missing = int(data.isna().sum().sum())
    parts = [
        f"# {name} 요약",
        f"- 행 {len(data):,}개, 열 {len(data.columns)}개\n"
        f"- 빈 값 {missing:,}개, 완전히 같은 중복 행 {int(data.duplicated().sum()):,}개\n"
        f"- 인코딩 {encoding}",
    ]
    if warnings:
        parts.append("\n".join(f"- 주의: {w}" for w in warnings))
    if kind["number"]:
        rows = []
        for column in kind["number"]:
            s = data[column]
            stats = (s.sum(), s.mean(), s.median(), s.std(), s.min(), s.max())
            rows.append([column, f"{s.count():,}", f"{s.isna().sum():,}", *map(fmt, stats)])
        header = ["열", "개수", "빈 값", "합계", "평균", "중앙값", "표준편차", "최소", "최대"]
        parts += ["## 숫자 열", table(header, rows)]
    if kind["date"]:
        rows = [
            [c, f"{data[c].count():,}", f"{data[c].isna().sum():,}", fmt_date(data[c].min()), fmt_date(data[c].max())]
            for c in kind["date"]
        ]
        parts += ["## 날짜 열", table(["열", "개수", "빈 값", "처음", "마지막"], rows)]
    if kind["text"]:
        rows = []
        for column in kind["text"]:
            s = data[column]
            top = ", ".join(f"{value} ({count:,})" for value, count in s.value_counts().head(3).items())
            rows.append([column, f"{s.count():,}", f"{s.isna().sum():,}", f"{s.nunique():,}", top or "-"])
        parts += ["## 글자 열", table(["열", "개수", "빈 값", "종류", "많은 값"], rows)]
    return "\n\n".join(parts) + "\n"


# ---------- 차트 ----------

def setup_style():
    """한글 글꼴을 찾아 적용하고, 글꼴 이름을 돌려준다. 없으면 None."""
    installed = {font.name for font in font_manager.fontManager.ttflist}
    font = next((name for name in KOREAN_FONTS if name in installed), None)
    plt.rcParams.update({
        "font.family": [font, "DejaVu Sans"] if font else ["DejaVu Sans"],
        "axes.unicode_minus": False,
        "text.parse_math": False,  # 열 이름의 $를 수식으로 읽지 않게 한다.
        "text.color": INK, "axes.titlecolor": INK,
        "axes.labelcolor": INK_SOFT, "xtick.color": INK_SOFT, "ytick.color": INK_SOFT,
        "axes.edgecolor": GRAY, "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0,
        "axes.titlesize": 12, "axes.titlelocation": "left", "axes.titlepad": 12,
    })
    return font


def shorten(text, limit=16):
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def draw_panels(columns, draw, title, path, panel_height=3.2):
    """열마다 한 칸씩 그려 PNG 한 장으로 저장한다."""
    ncols = min(2, len(columns))
    nrows = math.ceil(len(columns) / ncols)
    fig, axes = plt.subplots(
        nrows, ncols, figsize=(6 * ncols, panel_height * nrows + 0.6), squeeze=False, layout="constrained"
    )
    fig.get_layout_engine().set(w_pad=0.15, h_pad=0.12)
    fig.suptitle(title, x=0.01, ha="left", fontsize=15)
    for ax, column in zip(axes.flat, columns):
        draw(ax, column)
    for ax in axes.flat[len(columns):]:
        ax.set_visible(False)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


def number_axis(axis, integer=False):
    axis.set_major_locator(MaxNLocator(5, integer=integer, steps=[1, 2, 2.5, 5, 10]))
    low, high = axis.get_view_interval()
    if high - low >= 5:
        axis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))


def period_for(dates):
    """기간 길이에 맞는 묶음 단위를 고른다."""
    days = (dates.max() - dates.min()).days
    if days <= 62:
        return "D", "일별"
    if days <= 366 * 5:
        return "M", "월별"
    return "Y", "연도별"


def histogram_bins(values):
    count = min(20, max(5, math.ceil(math.sqrt(len(values)))))
    low, high = values.min(), values.max()
    if not (values % 1 == 0).all() or high - low > 1e12:
        return count
    # 정수는 구간마다 같은 개수의 정수가 들어가야 가짜 봉우리가 생기지 않는다.
    step = math.ceil((high - low + 1) / count)
    bins = math.ceil((high - low + 1) / step)
    return [low - 0.5 + step * i for i in range(bins + 1)]


def make_charts(data, outdir, agg="mean"):
    """그릴 수 있는 차트를 저장하고 (파일 목록, 안내 목록)을 돌려준다."""
    kind = kinds(data)
    files, notes = [], []

    def limit(columns, label):
        if len(columns) > MAX_PANELS:
            notes.append(f"{label} 차트는 앞의 {MAX_PANELS}개 열만 그렸습니다. 제외: {', '.join(columns[MAX_PANELS:])}")
        return columns[:MAX_PANELS]

    numbers = [c for c in kind["number"] if data[c].nunique() > 1]
    dated = next((c for c in kind["date"] if data[c].nunique() > 1), None)

    if dated and numbers:
        code, label = period_for(data[dated].dropna())

        def draw_trend(ax, column):
            rows = data[[dated, column]].dropna()
            grouped = rows.groupby(rows[dated].dt.to_period(code))[column].agg(agg)
            if not grouped.empty:
                # 데이터가 없는 기간은 0으로 채우지 않고 선을 끊어 보여 준다.
                grouped = grouped.reindex(pd.period_range(grouped.index.min(), grouped.index.max(), freq=code))
            ax.plot(grouped.index.to_timestamp(), grouped.values, color=BLUE, linewidth=2,
                    marker="o", markersize=5 if len(grouped) <= 40 else 2.5)
            ax.set_title(column)
            ax.grid(axis="y")
            number_axis(ax.yaxis)
            ticks = grouped.index[:: max(1, math.ceil(len(grouped) / 6))]
            ax.set_xticks(ticks.to_timestamp(), ticks.strftime({"D": "%m-%d", "M": "%Y-%m", "Y": "%Y"}[code]))

        columns = limit(numbers, "추이")
        title = f"{label} {AGG_LABEL[agg]} 추이 ({dated} 기준)"
        files.append(draw_panels(columns, draw_trend, title, outdir / "trend.png"))

    if numbers:
        def draw_distribution(ax, column):
            values = data[column].dropna()
            ax.hist(values, bins=histogram_bins(values), color=BLUE, edgecolor="white", linewidth=1.5)
            ax.set_title(column)
            ax.set_ylabel("행 수")
            ax.grid(axis="y")
            number_axis(ax.xaxis)
            number_axis(ax.yaxis, integer=True)

        columns = limit(numbers, "분포")
        files.append(draw_panels(columns, draw_distribution, "숫자 열의 분포", outdir / "distribution.png"))

    # 값이 모두 다른 열(이름, 번호)은 막대로 그려도 뜻이 없어 뺀다.
    texts = [c for c in kind["text"] if 1 < data[c].nunique() < data[c].count()]
    if texts:
        def draw_categories(ax, column):
            counts = data[column].value_counts()
            top = counts.head(TOP_CATEGORIES)
            labels, values, colors = [shorten(v) for v in top.index], list(top), [BLUE] * len(top)
            if len(counts) > len(top):
                labels.append(f"그 외 {len(counts) - len(top):,}종")
                values.append(counts.iloc[len(top):].sum())
                colors.append(GRAY)
            bars = ax.barh(range(len(values)), values, color=colors, height=0.45)
            ax.bar_label(bars, labels=[f"{v:,}" for v in values], padding=4, color=INK)
            ax.set_yticks(range(len(values)), labels)
            ax.set_ylim(len(values) - 0.4, -0.6)
            ax.set_title(column)
            ax.set_xticks([])
            ax.spines["bottom"].set_visible(False)
            ax.spines["left"].set_visible(True)
            ax.margins(x=0.12)

        columns = limit(texts, "항목별")
        files.append(draw_panels(columns, draw_categories, "항목별 행 수", outdir / "categories.png", 3.6))

    if not files:
        notes.append("차트로 그릴 만한 열이 없습니다.")
    return files, notes


# ---------- 실행 ----------

def main(argv=None):
    parser = argparse.ArgumentParser(description="CSV를 요약하고 차트를 만듭니다.")
    parser.add_argument("csv", type=Path, help="CSV 파일 경로")
    parser.add_argument("-o", "--output", type=Path, help="결과 폴더 (기본: CSV 옆의 <파일이름>_report)")
    parser.add_argument("--agg", choices=AGG_LABEL, default="mean", help="추이 차트의 계산 방법 (기본: mean)")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # Windows 콘솔이 못 쓰는 글자에서 멈추지 않게 한다.
            stream.reconfigure(errors="replace")

    outdir = args.output or args.csv.with_name(f"{args.csv.stem}_report")
    try:
        data, encoding, warnings = load_csv(args.csv)
        summary = summarize(data, args.csv.name, encoding, warnings)
        if setup_style() is None:
            print("주의: 한글 글꼴을 찾지 못해 차트의 한글이 깨질 수 있습니다.", file=sys.stderr)
        try:
            outdir.mkdir(parents=True, exist_ok=True)
            files, notes = make_charts(data, outdir, args.agg)
            report = summary
            if files:
                report += "\n## 차트\n\n" + "\n\n".join(f"![{f.stem}]({f.name})" for f in files) + "\n"
            (outdir / "summary.md").write_text(report, encoding="utf-8")
        except OSError as error:
            raise ReportError(f"결과를 저장할 수 없습니다: {error}") from None
    except ReportError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1

    print(summary)
    for note in notes:
        print(f"안내: {note}")
    for path in [outdir / "summary.md", *files]:
        print(f"저장: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
