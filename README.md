# 계투정

서양 악보에서 연주할 선율을 골라 **정악대금·산조대금용 정간보**로 바꿉니다. 브라우저에서 키를 바꾸고 6공 운지를 확인하며 원하는 마디를 반복 연습할 수 있습니다.

**[계투정 바로 열기 ↗](https://nelson915.github.io/gyetojeong/)** · [사용 설명서](docs/guide.md) · [예제 악보](examples/) · [개발 현황](ROADMAP.md)

**자동 변환**으로 정간보를 바로 보거나 [수동 편집](docs/guide.md#작업-모드-선택하기)으로 인식한 음표와 쉼표를 마디별로 고칠 수 있습니다. 작업 도중에도 두 모드를 오갈 수 있습니다. PDF나 이미지의 [전체 악보](docs/guide.md#원본-전체-보기)를 확대하고 쪽을 넘기면서 선택한 마디를 대조할 수 있습니다.

## 처음이라면 피아노 예제로 시작하세요

1. 사이트에서 **두 손 피아노 예제 열기**를 누르세요. 내 파일을 쓸 때는 악보를 고른 뒤 **정간보 만들기**를 누릅니다.
2. **정악대금**(임종 B♭4) 또는 **산조대금**(임종 C♯5)을 고르세요. [6공 운지와 추천 키](docs/guide.md#6공-운지와-키-추천)를 보면서 반음이나 옥타브 단위로 최대 ±24반음까지 옮길 수 있습니다.
3. PDF나 사진을 썼다면 **인식 확인**에서 원본과 대조하세요. 율명을 누르면 음높이와 길이를 고칠 수 있습니다.
4. **재생**으로 듣고 어려운 마디는 빠르기를 낮춰 **반복**하세요. [MIDI 저장과 가상악기 연결](docs/guide.md#구간-연습과-midi)도 지원합니다.
5. 다시 편집하거나 친구에게 보낼 때는 **HTML**, 한글에서 편집할 때는 **HWPX**, 인쇄할 때는 **PDF 저장 · 인쇄**를 선택하세요.

![물결 MusicXML을 정악대금용 정간보로 변환한 화면](docs/score.png)

## 어떤 파일을 올리면 좋을까요?

| 가진 악보 | 공개판에서 할 수 있는 일 |
| --- | --- |
| MusicXML · MXL | 피아노 양손 중 한쪽이나 특정 성부를 고를 수 있습니다. [두손](examples/두손.musicxml) · [물결](examples/물결.musicxml) · [봄길](examples/봄길.musicxml) |
| [디지털 PDF](docs/guide.md#공개판에서-pdf-열기) | 최대 30쪽에서 맨 위 선율을 읽습니다. SMuFL 표준 글꼴과 OpusStd·Maestro 등을 지원합니다. |
| [스캔 PDF](docs/guide.md#자동-재시도) | 최대 10쪽까지 그림으로 읽습니다. 디지털 판독에서 오선이나 음표를 찾지 못할 때도 자동으로 시도합니다. |
| [JPG · JPEG · PNG · WebP](docs/guide.md#공개판에서-악보-이미지-열기) | 한 번에 한 장을 읽습니다. 피아노 악보는 위 오선을 사용합니다. |
| XLSX | [산들바람 예제](examples/산들바람.xlsx)의 열 구성에 맞춰 단선율을 입력합니다. |

공개판은 회원가입 없이 **파일당 8MB**까지 사용합니다. 악보는 서버로 보내지 않고 브라우저에서 처리합니다. 첫 변환 시 실행 파일 약 16MB를 받고, PDF를 처음 열 때 판독기 약 10MB를 추가로 받습니다.

## 인식이 잘 안 될 때

- 원본 PDF가 있다면 화면을 캡처하지 말고 그대로 올리세요. 성부가 여러 개라면 MusicXML을 권장합니다.
- 박수가 맞지 않거나 곡 전체의 음이 어긋나면 그림 판독에서 박자와 조표를 직접 지정하세요. [미인식 마디 채우기](docs/guide.md#일부-마디만-읽히지-않을-때) · [반복 구간에 수정 적용하기](docs/guide.md#수정한-음을-반복-구간에-적용하기)
- 빠른 음표와 쉼표가 섞이거나 반주가 겹치면 오류가 남을 수 있습니다. [인식 시험 결과](docs/recognition.md)에서 합성 악보와 실제 곡의 차이를 확인하세요.

## 내 컴퓨터에서 실행하기

복잡한 스캔 악보를 Audiveris로 읽거나 큰 파일을 처리하려면 [설치판 안내](docs/guide.md#스캔-pdf와-사진에서-정간보-만들기)를 참고하세요. 기본 편집기는 Python 3.10 이상에서 저장소 최상위 폴더를 열고 실행합니다.

```sh
python3 -m pip install -r requirements.txt
python3 -m gyetojeong_file.web
```

[로컬 편집기 열기](http://127.0.0.1:8080) · [명령줄 사용법](docs/guide.md#설치판-시작하기)

## 개발 및 테스트

[공개판 빌드와 배포](website/README.md) · [인식 모델 학습과 평가](docs/recognition.md) · [GitHub Actions 실행 기록](https://github.com/nelson915/gyetojeong/actions/workflows/site.yml)

```sh
python3 -m pip install -r requirements-scan.txt
python3 -m playwright install chromium
python3 -m unittest
```
