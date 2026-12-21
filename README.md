# 계투정

서양 악보에서 선율을 골라 **정악대금·산조대금용 정간보**로 바꾸는 웹 앱입니다. 피아노 악보에서 연주할 성부를 선택하고, 6공 운지를 확인하며 키를 조절할 수 있습니다.

[사용 설명서](docs/guide.md) · [예제 악보](examples/) · [개발 현황과 계획](ROADMAP.md)

![물결 MusicXML을 정악대금용 정간보로 변환한 화면](docs/score.png)

## [설치 없이 계투정 열기 ↗](https://nelson915.github.io/gyetojeong/)

**두 손 피아노 예제 열기**를 누르거나 디지털 PDF·MusicXML·MXL·엑셀 악보를 선택하세요. 공개판은 회원가입 없이 사용합니다. 변환과 한글 문서 생성은 브라우저에서 실행하고 악보는 서버로 전송하지 않습니다. 처음 변환할 때 약 16MB의 실행 파일을 내려받습니다.

공개판의 입력 파일은 8MB까지입니다. 디지털 PDF는 SMuFL 표준 글꼴과 OpusStd·Maestro 등으로 만든 높은음자리표의 맨 위 선율을 30쪽까지 읽습니다. PDF 첫 변환 시 약 10MB의 판독기를 추가로 받습니다. 선명한 단선율 스캔·윤곽선 PDF는 **PDF 판독 방식 → 그림 판독**으로 10쪽까지 시도할 수 있습니다. 복잡한 스캔 PDF·사진, 피아노 PDF 성부 선택과 더 큰 파일은 아래 설치판을 사용하세요. [공개판 빌드와 배포 방법](website/README.md)

## 설치판으로 시작하기

Python 3.10 이상에서 저장소 폴더를 열고 실행하세요. 시스템에 따라 `python3` 대신 `python`을 사용하세요.

```sh
python3 -m pip install -r requirements.txt
python3 -m gyetojeong_file.web
```

1. [로컬 편집기](http://127.0.0.1:8080)를 열고 **두 손 피아노 예제 열기**를 누르세요.
2. 정악대금(임종 B♭4)과 산조대금(임종 C♯5)을 바꿔 보세요. 반음 또는 한 옥타브씩 최대 ±24반음까지 이조할 수 있습니다.
3. **6공 운지**에서 추천 키를 비교하세요. 율명을 누르면 운지를 보고 주변 음을 들으며 음높이와 길이를 고칠 수 있습니다.
4. **재생**으로 곡을 듣거나 연습할 마디와 빠르기를 정하고 **반복**을 켜세요. [대금 가상악기 연결과 MIDI 저장](docs/guide.md#구간-연습과-midi)도 지원합니다.
5. 편집본은 HTML로 저장하고, 한글에서 편집하려면 HWPX로 내보내세요. 인쇄용 PDF는 **PDF 저장 · 인쇄**에서 만들 수 있습니다.

## 내 악보 불러오기

| 입력 | 사용 방법 |
| --- | --- |
| MusicXML·MXL | 피아노 악보는 파트, 오선, 성부를 선택할 수 있습니다. [두손](examples/두손.musicxml) · [물결](examples/물결.musicxml) · [봄길](examples/봄길.musicxml) |
| 엑셀 | [산들바람](examples/산들바람.xlsx)의 열 구성을 따라 단선율을 입력하세요. |
| 디지털 PDF | [지원하는 악보 형식](docs/guide.md#디지털-pdf에서-바로-정간보-만들기)에서는 맨 위 선율을 직접 읽습니다. |
| 스캔 PDF·사진(JPG/PNG)·피아노 PDF | [스캔 인식 설치 방법](docs/guide.md#스캔-pdf와-사진에서-정간보-만들기)에 따라 Audiveris와 추가 패키지를 설치하세요. |

자동 인식한 악보는 원본과 대조해 음높이와 박자를 확인하세요. 특히 피아노 PDF는 양손의 오선이 잘못 분리될 수 있습니다.

## 개발 및 테스트

```sh
python3 -m pip install -r requirements-scan.txt
python3 -m playwright install chromium
python3 -m unittest
```
