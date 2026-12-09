"""แบ่งกลุ่มผู้ตอบแบบสอบถาม YouTube เพื่อวางแผน CRM."""

import argparse
import csv
import re
from collections import Counter
from itertools import combinations
from pathlib import Path
from statistics import mean, median


SOURCE = Path(__file__).with_name("แบบสอบถามสตรีมมิ่ง .csv")
FREQUENCY = {
    "ทุกวัน": 7,
    "5–6 วันต่อสัปดาห์": 5.5,
    "3–4 วันต่อสัปดาห์": 3.5,
    "1–2 วันต่อสัปดาห์": 1.5,
    "ไม่เคย": 0,
}
FIELDS = {
    "days": "ท่านใช้งาน YouTube บ่อยเพียงใด",
    "hours": "ในช่วง 7 วันที่ผ่านมา",
    "ad_free": "[การรับชมวิดีโอโดยไม่มีโฆษณา]",
    "disruption": "โฆษณาบน YouTube ส่งผลรบกวน",
    "budget": "ท่านยินดีจ่ายค่าบริการ",
    "satisfaction": "ท่านมีความพึงพอใจ",
    "reason": "เหตุผลหลักที่ท่านเลือกใช้",
}


def read_responses(path):
    try:
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        content = path.read_text(encoding="cp874")

    reader = csv.DictReader(content.splitlines(keepends=True))
    columns = {}
    for key, fragment in FIELDS.items():
        matches = [name for name in reader.fieldnames or [] if fragment in name]
        if len(matches) != 1:
            raise ValueError(f"ต้องมีคอลัมน์ที่ตรงกับ {fragment!r} เพียงคอลัมน์เดียว")
        columns[key] = matches[0]

    responses = []
    for number, row in enumerate(reader, start=1):
        try:
            if None in row or None in row.values():
                raise ValueError("จำนวนคอลัมน์ไม่ตรงกับหัวตาราง")
            values = {key: row[column].strip() for key, column in columns.items()}
            days = FREQUENCY[values["days"].replace("-", "–")]
            hours = float(values["hours"])
            ratings = [int(values[key]) for key in ("ad_free", "disruption", "satisfaction")]
            budget_range = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)\s*บาท", values["budget"])
            if not 0 <= hours <= 24 or any(not 1 <= rating <= 5 for rating in ratings):
                raise ValueError("ชั่วโมงต้องอยู่ในช่วง 0–24 และคะแนนต้องอยู่ในช่วง 1–5")
            if not budget_range:
                raise ValueError("ช่วงงบต้องอยู่ในรูปแบบ 1–59 บาท")
            low, high = map(int, budget_range.groups())
            if low > high:
                raise ValueError("ขอบล่างของช่วงงบสูงกว่าขอบบน")
        except (KeyError, ValueError) as error:
            raise ValueError(f"คำตอบลำดับ {number} มีข้อมูลไม่ถูกต้องหรือไม่ครบ ({error})") from error

        ad_free, disruption, satisfaction = ratings
        responses.append(dict(
            days=days, hours=hours, ad_free=ad_free, disruption=disruption,
            budget=(low + high) / 2, budget_band=f"{low}–{high} บาท",
            satisfaction=satisfaction, reason=values["reason"] or "ไม่ระบุ",
        ))
    if len(responses) < 3:
        raise ValueError("ต้องมีคำตอบอย่างน้อย 3 รายการ")
    return responses


def distance_matrix(responses):
    hours_scale = max(row["hours"] for row in responses) or 1
    budget_scale = max(row["budget"] for row in responses) or 1

    def distance(a, b):
        usage = (abs(a["days"] - b["days"]) / 7
                 + abs(a["hours"] - b["hours"]) / hours_scale) / 2
        ads = (abs(a["ad_free"] - b["ad_free"])
               + abs(a["disruption"] - b["disruption"])) / 8
        budget = abs(a["budget"] - b["budget"]) / budget_scale
        return mean((usage, ads, budget))

    return [[distance(a, b) for b in responses] for a in responses]


def cluster(distances):
    groups = [[index] for index in range(len(distances))]
    while len(groups) > 3:
        left, right = min(
            combinations(range(len(groups)), 2),
            key=lambda pair: mean(
                distances[i][j] for i in groups[pair[0]] for j in groups[pair[1]]
            ),
        )
        groups[left].extend(groups.pop(right))
    return groups


def silhouette(groups, distances):
    scores = []
    for group in groups:
        for i in group:
            if len(group) == 1:
                scores.append(0)
                continue
            within = mean(distances[i][j] for j in group if i != j)
            nearest = min(
                mean(distances[i][j] for j in other)
                for other in groups if other is not group
            )
            scale = max(within, nearest)
            scores.append((nearest - within) / scale if scale else 0)
    return mean(scores)


def print_profiles(groups, responses, use_names):
    names = GROUP_NAMES if use_names else ("กลุ่ม 1", "กลุ่ม 2", "กลุ่ม 3")
    for name, group in zip(names, groups):
        rows = [responses[i] for i in group]
        size = len(rows)
        print(f"\n{name} ({size} คน, {size / len(responses):.0%})")
        print(f"  รับชมเฉลี่ย {mean(r['hours'] for r in rows):.2f} ชม./วัน"
              f" | ใช้ทุกวัน {sum(r['days'] == 7 for r in rows)}/{size}")
        for key, label in (
            ("ad_free", "ความสำคัญของการดูแบบไม่มีโฆษณา"),
            ("disruption", "การรบกวนจากโฆษณา"),
            ("satisfaction", "ความพึงพอใจต่อบริการปัจจุบัน"),
        ):
            print(f"  {label} {mean(r[key] for r in rows):.2f}/5")
        print(f"  มัธยฐานจุดกึ่งกลางช่วงงบ {median(r['budget'] for r in rows):.2f} บาท/เดือน")
        for key, label in (("budget_band", "ช่วงงบที่ตอบ"), ("reason", "เหตุผลหลัก")):
            counts = Counter(r[key] for r in rows)
            print(f"  {label} " + ", ".join(f"{value} ({count})" for value, count in counts.most_common()))
        print("  ลำดับคำตอบใน CSV " + ", ".join(str(i + 1) for i in sorted(group)))


GROUP_NAMES = ("ขาประจำงบจำกัด", "ชอบดูแบบไร้โฆษณา งบหลากหลาย", "ดูหนักพร้อมจ่ายสูง")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="?", default=SOURCE)
    args = parser.parse_args()
    try:
        responses = read_responses(args.csv)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"อ่านแบบสอบถามไม่ได้: {error}\n")

    distances = distance_matrix(responses)
    groups = sorted(
        cluster(distances),
        key=lambda group: (
            mean(responses[i]["budget"] for i in group),
            mean(responses[i]["ad_free"] for i in group),
        ),
    )
    print(f"วิเคราะห์ {len(responses)} คำตอบ | Silhouette {silhouette(groups, distances):.3f}")
    print_profiles(groups, responses, args.csv.resolve() == SOURCE.resolve())


if __name__ == "__main__":
    main()
