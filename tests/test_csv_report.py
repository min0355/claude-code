import csv
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import csv_report as cr

SAMPLE = ROOT / "examples" / "cafe_sales.csv"


@pytest.fixture(autouse=True)
def korean_style():
    cr.setup_style()


def write(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "자료.csv"
    path.write_bytes(text.encode(encoding))
    return path


def test_summary_matches_independent_calculation():
    """pandas를 쓰지 않고 다시 계산한 값과 비교한다."""
    with SAMPLE.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    sales = [int(r["매출"].replace(",", "")) for r in rows]
    data, _, _ = cr.load_csv(SAMPLE)
    text = cr.summarize(data, "x", "utf-8")
    line = next(l for l in text.splitlines() if l.startswith("| 매출"))
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[1:5] == [str(len(rows)), "0", f"{sum(sales):,}", cr.fmt(sum(sales) / len(sales))]
    assert cells[7:] == [f"{min(sales):,}", f"{max(sales):,}"]
    assert data["지역"].isna().sum() == sum(r["지역"] == "" for r in rows) == 3


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp949"])
def test_korean_encodings(tmp_path, encoding):
    data, _, _ = cr.load_csv(write(tmp_path, "지역,매출\n서울,10\n부산,20\n", encoding))
    assert list(data.columns) == ["지역", "매출"]
    assert list(data["지역"]) == ["서울", "부산"]


def test_column_types(tmp_path):
    text = '날짜,금액,우편번호,비고\n2026.01.02,"1,234",01234,a\n2026.02.03,-5.5,06000,\n'
    data, _, _ = cr.load_csv(write(tmp_path, text))
    assert cr.kinds(data) == {"number": ["금액"], "date": ["날짜"], "text": ["우편번호", "비고"]}
    assert list(data["금액"]) == [1234, -5.5]
    assert data["우편번호"][0] == "01234"


@pytest.mark.parametrize("text, expected", [
    ("0", True), (".5", True), ("-1,234.5", True), ("1.2E+05", True),
    ("e5", False), ("007", False), ("1,23", False), ("1e999", False), ("-", False), ("", False),
])
def test_is_number(text, expected):
    assert cr.is_number(text) is expected


def test_warns_when_number_column_has_bad_value(tmp_path):
    _, _, found = cr.load_csv(write(tmp_path, "금액\n1\n2\n3\n미정\n"))
    assert len(found) == 1 and "1개" in found[0]


@pytest.mark.parametrize("text, message", [
    ("", "비어"),
    ("a,b\n", "데이터가 없습니다"),
    ("a,b\n1,2,3\n4,5,6\n", "칸 수"),
    ("a,b\n1,2\n4,5,6\n", "형식"),
])
def test_bad_files_give_clear_error(tmp_path, capsys, text, message):
    assert cr.main([str(write(tmp_path, text))]) == 1
    assert message in capsys.readouterr().err


def test_missing_file(tmp_path, capsys):
    assert cr.main([str(tmp_path / "없음.csv")]) == 1
    assert "열 수 없습니다" in capsys.readouterr().err


def test_trend_uses_requested_aggregation_and_keeps_gaps(tmp_path, monkeypatch):
    lines = []
    original = cr.plt.Axes.plot
    monkeypatch.setattr(cr.plt.Axes, "plot", lambda ax, x, y, **k: lines.append(list(y)) or original(ax, x, y, **k))
    data, _, _ = cr.load_csv(write(tmp_path, "날짜,값\n2026-01-01,10\n2026-01-09,20\n2026-04-01,7\n"))
    cr.make_charts(data, tmp_path, "sum")
    cr.make_charts(data, tmp_path, "mean")
    assert [lines[0][0], lines[0][3]] == [30, 7]
    assert [lines[1][0], lines[1][3]] == [15, 7]
    assert all(v != v for v in lines[0][1:3])  # 2월과 3월은 NaN


@pytest.mark.parametrize("high", [2, 7, 25, 100])
def test_histogram_of_even_integers_is_flat(high):
    """1부터 high까지 똑같이 나온 정수는 (잘린 마지막 구간 외에) 높이가 같아야 한다."""
    values = cr.pd.Series(list(range(1, high + 1)) * 4, dtype=float)
    edges = cr.histogram_bins(values)
    counts = [((values > a) & (values < b)).sum() for a, b in zip(edges, edges[1:])]
    assert sum(counts) == len(values)
    assert len(set(counts[:-1])) <= 1 and counts[-1] <= counts[0]


def test_many_columns_are_limited_and_reported(tmp_path):
    header = ",".join(f"n{i}" for i in range(8))
    data, _, _ = cr.load_csv(write(tmp_path, f"{header}\n1,2,3,4,5,6,7,8\n2,3,4,5,6,7,8,9\n"))
    _, notes = cr.make_charts(data, tmp_path)
    assert "n6, n7" in notes[0]


def test_charts_have_no_missing_glyphs(tmp_path):
    if cr.setup_style() is None:
        pytest.skip("한글 글꼴이 설치되어 있지 않음")
    data, _, _ = cr.load_csv(SAMPLE)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        files, _ = cr.make_charts(data, tmp_path)
    assert [f.name for f in files] == ["trend.png", "distribution.png", "categories.png"]


def test_command_line_with_cp949_console(tmp_path):
    """한국어 Windows 콘솔과 같은 출력 인코딩에서도 멈추지 않는다."""
    source = write(tmp_path, "이름,값\n가😀,1\n가😀,2\n나,3\n")
    result = subprocess.run(
        [sys.executable, str(ROOT / "csv_report.py"), str(source)],
        capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp949"},
    )
    assert result.returncode == 0, result.stderr.decode("cp949")
    assert "행 3개" in result.stdout.decode("cp949")
    assert "가😀" in (tmp_path / "자료_report" / "summary.md").read_text(encoding="utf-8")
