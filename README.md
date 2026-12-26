# CSV 요약·차트 도구

CSV 파일을 넣으면 요약 문서(`summary.md`)와 차트(PNG)를 만듭니다.

## 설치

Python 3.11 이상이 필요합니다.

```
python -m pip install -r requirements.txt
```

## 사용법

```
python csv_report.py examples/cafe_sales.csv
```

결과는 CSV 옆의 `<파일이름>_report` 폴더에 저장됩니다. 같은 이름의 결과가 있으면 덮어씁니다.

| 옵션 | 뜻 | 기본값 |
|---|---|---|
| `-o 폴더` | 결과를 저장할 폴더 | `<파일이름>_report` |
| `--agg mean` 또는 `--agg sum` | 추이 차트를 평균으로 그릴지 합계로 그릴지 | `mean` |

## 만들어지는 것

| 파일 | 내용 | 조건 |
|---|---|---|
| `summary.md` | 행 수, 빈 값, 중복, 열별 통계 | 항상 |
| `trend.png` | 기간별 추이. 길이에 따라 일, 월, 연도로 묶음 | 날짜 열과 숫자 열이 있을 때 |
| `distribution.png` | 숫자 열의 분포 | 숫자 열이 있을 때 |
| `categories.png` | 항목별 행 수, 상위 10개 | 값이 반복되는 글자 열이 있을 때 |

## 알아둘 점

- UTF-8과 CP949(한국어 Excel) 파일을 읽습니다.
- `1,234`는 숫자로, `01234`처럼 0으로 시작하는 값은 글자로 처리합니다.
- 날짜는 `2026-01-31`, `2026/01/31`, `2026.01.31`, `2026-01` 형식과 앞의 두 형식에 시각이 붙은 것을 인식합니다.
- 값이 하나라도 형식에 맞지 않으면 그 열은 글자로 처리합니다. 대부분 숫자인 열이면 알려 줍니다.
- 차트마다 앞의 6개 열까지만 그리고, 빠진 열은 알려 줍니다.
- 차트의 한글에는 맑은 고딕, Apple SD Gothic Neo, 나눔고딕, Noto Sans KR 중 설치된 글꼴을 씁니다.

`examples/cafe_sales.csv`는 프로그램으로 만든 가상 데이터입니다.

## 테스트

```
python -m pip install -r requirements-dev.txt
python -m pytest
```
