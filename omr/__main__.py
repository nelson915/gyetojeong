"""계투정 합성 악보 생성 및 인식 평가."""

import argparse
import json
from pathlib import Path

from .dataset import SPLITS, generate
from .evaluate import evaluate
from .report import write_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("generate", help="정답·PDF·이미지·YOLO 라벨 생성")
    make.add_argument("folder", type=Path)
    make.add_argument("--jazz", action="store_true", help="MuseJazz와 Petaluma도 생성")
    make.add_argument("--seed", type=int, default=915)
    for name, count in zip(SPLITS, (160, 16, 24)):
        make.add_argument("--" + name, type=int, default=count, help=f"{name} 곡 수")
    run = commands.add_parser("evaluate", help="정답 대조 및 오류 보고서 작성")
    run.add_argument("folder", type=Path)
    run.add_argument("--split", choices=SPLITS, default="val")
    run.add_argument("--guided", action="store_true", help="PNG 판독에 정답 박자와 조표 제공")
    run.add_argument("--compare", type=Path, help="이전 summary.json")
    args = parser.parse_args()
    try:
        if args.command == "generate":
            generate(args.folder, (args.train, args.val, args.test), args.seed, jazz=args.jazz)
            print(args.folder / "manifest.jsonl")
        else:
            old = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
            summary, rows = evaluate(args.folder, args.split, args.guided)
            print(write_report(args.folder, summary, rows, old))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
