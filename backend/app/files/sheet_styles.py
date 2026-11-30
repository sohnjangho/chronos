"""엑셀 시트의 병합 칸·칸 색 읽기 — 자식 프로세스로만 돈다(schedule_import 가 시간 한도를 두고 부른다).

python -m app.files.sheet_styles <xlsx 경로> <시트 이름>
→ stdout 에 JSON {"merges": [[첫 행, 첫 열, 끝 행, 끝 열], …], "fills": {"행": [열, …]}, "cf": 조건부 서식이 있나}.
값은 돌려주지 않는다(값은 부모가 read_only 로 읽는다). 병합 범위 수·색칠 칸 수가 STYLE_ITEMS_LIMIT 를 넘으면 종료 코드 3.
openpyxl 만 쓴다(네트워크·DB 없음). 통째 열기(read_only 아님)는 받은 파일에 따라 오래 걸리거나 메모리를 많이 쓸 수
있어 서버 프로세스 밖에서 한다.
"""

import json
import sys

from openpyxl import load_workbook

STYLE_ITEMS_LIMIT = 200_000  # 병합 범위 수·색칠 칸 수 상한(넘으면 값만 읽는 길)
OVER = 3  # 한도를 넘었을 때의 종료 코드


def coloured(cell) -> bool:
    """칸 색칠: solid 채움이고 앞색이 흰색·무색이 아니다. 테마·색인 색은 색칠로 본다."""
    if cell.fill.fill_type != "solid":
        return False
    color = cell.fill.fgColor
    return color.type != "rgb" or (color.rgb[-6:].upper() != "FFFFFF" and color.rgb != "00000000")


def read(path: str, sheet: str) -> dict | None:
    """병합·색칠·조건부 서식 여부. 한도를 넘으면 None."""
    with open(path, "rb") as f:  # 파일 객체로 연다: 경로를 주면 openpyxl 이 확장자를 본다
        ws = load_workbook(f, data_only=True)[sheet]
    merges = [[r.min_row, r.min_col, r.max_row, r.max_col] for r in ws.merged_cells.ranges]
    if len(merges) > STYLE_ITEMS_LIMIT:
        return None
    fills: dict[int, list[int]] = {}
    count = 0
    for row in ws.iter_rows():
        for cell in row:
            if coloured(cell):
                fills.setdefault(cell.row, []).append(cell.column)
                count += 1
                if count > STYLE_ITEMS_LIMIT:
                    return None
    return {"merges": merges, "fills": fills, "cf": bool(ws.conditional_formatting)}


def main(argv: list[str]) -> int:
    got = read(argv[1], argv[2])
    if got is None:
        return OVER
    sys.stdout.write(json.dumps(got, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
