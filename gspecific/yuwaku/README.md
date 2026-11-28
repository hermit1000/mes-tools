# 유혹 PC-98 한글 패치 도구

FM TOWNS 한글 번역을 PC-98 본편과 오마케에 적용하는 게임별 도구입니다.
이 폴더가 코드의 관리 위치입니다. 게임 원본, 편집 중인 번역·이미지,
분석 결과와 실행용 파일은 지정한 작업 폴더에 둡니다.

## 실행

`mes-tools` 폴더에서 실행합니다. Python 3.10 이상과 Pillow, Capstone,
Unicorn이 필요합니다. 현재 환경에서는 다음 Python을 사용합니다.

```powershell
Set-Location C:\work_han\mes-tools
$py = 'C:\Users\hyunx\miniconda3\python.exe'
$ws = 'C:\work_han\workspace1'
& $py -m gspecific.yuwaku --workspace $ws --help
& $py -m gspecific.yuwaku --workspace $ws --deploy build-main
& $py -m gspecific.yuwaku --workspace $ws validate-main
& $py -m gspecific.yuwaku --workspace $ws --deploy build-omake
& $py -m gspecific.yuwaku --workspace $ws validate-omake
```

`--deploy`를 생략하면 패치 출력만 빌드합니다. 지정하면 실행용 폴더에도
복사합니다. 기존 번역 JSON을 다시 생성한 번역으로 덮어쓰지 않으며,
인식되지 않은 실행용 바이너리 수정은 덮어쓰기 전에 검사합니다.
오마케 빌드는 본편 파일과 공용 실행 설정을 유지합니다.

## 작업 폴더

아래 각 폴더는 `YUWAKU`와 `OMAKE` 하위 폴더를 사용합니다.

| 폴더 | 용도 |
| --- | --- |
| `jpn-pc98` | 일본어 원본 |
| `script_init-pc98` | 초기 추출 일본어 JSON |
| `script-pc98` | 편집용 일본어·한글 JSON |
| `binary_inputs-pc98` | 편집 이미지와 인코딩한 교체 파일 |
| `kor-pc98` | 원본과 달라진 패치 파일 |
| `kor-pc98-dosbox-x` | 실행용 전체 게임 파일 |

추가 입력은 `fmtown-extracted/jpn`, `fmtown-extracted/kor`,
`fmtown-extracted/korean-code/tables.json`입니다. 기존 분석·정렬 보고서와
배포 이력은 `reverse/yuuwaku`, `reverse/yuuwaku-omake`에 유지합니다.
본편 빌드는 `opening_alignment`, `scenario_alignment`,
`startup_translation.json`, `load_translation.json`을 사용하며,
오마케 빌드는 `fm_dialogue_alignment`를 사용합니다. 이 자료는
게임 데이터에서 파생된 작업 자료이므로 도구 폴더에 복제하지 않았습니다.

## 이미지와 폰트

```powershell
# binary_inputs-pc98/OMAKE/<파일명>.DA1/<이름>.kor.png 편집 후
& $py -m gspecific.yuwaku --workspace $ws encode-omake-images
& $py -m gspecific.yuwaku --workspace $ws --deploy build-omake
& $py -m gspecific.yuwaku --workspace $ws validate-omake

# FM TOWNS 한글 폰트로 작업 폴더의 yuwaku.bmp 생성
& $py -m gspecific.yuwaku --workspace $ws build-font
```

이미지 변환은 작업 폴더에 받은
`Temptation-EnglishPatchFMTowns/custom_images_tools/da1_codec.py`를 사용합니다.
외부 저장소 코드는 여기에 복제하지 않았습니다. 자체 PC-98 엔진의
Unicorn 디코딩 결과와도 비교합니다. 한글 PNG는 원본 팔레트 색상을
정확히 사용해야 합니다. 그림을 다시 그리는 기능은 포함하지 않았습니다.

`build-font`는 `ThinDungGeunMo.bmp`의 한글 2,350칸을 `HAN16.FNT`와
`TMB.COM`의 합성 규칙으로 교체합니다. 영문·일본어·기호는 보존합니다.
코드표는 이 저장소의 `font_table/font_table-kor-jin.json`을 사용합니다.

## 추가 명령

| 명령 | 작업 |
| --- | --- |
| `decode-images` | PC-98 본편·FM TOWNS 이미지 디코딩 |
| `decode-omake-images` | 오마케 이미지 디코딩 |
| `apply-main-images` | FM 한글 이미지 5개를 본편에 적용·배포 |
| `extract-omake` | 백업 HDM에서 오마케 원본 추출 |
| `organize-pngs` | PNG 모음 정리·FM 한글의 동일 이미지 제외 |
| `align-openings` | 오프닝 번역 대응표 생성 |
| `align-scenarios` | 나머지 대사 번역 대응표 생성 |
| `validate-opening-alignment` | 오프닝 대응표 검증 |
| `prepare-load` | 로드 메뉴 대응표 생성 |
| `analyze-flow` | 본편 명령 흐름 분석 |
| `probe-choices` | 선택지 후보 분석 |

정렬 명령은 분석 보고서를 재생성합니다. 일반적인 번역 수정에는
빌드와 검증 명령만 사용하면 됩니다. `apply-main-images`는 FM 원본에서
교체 데이터를 다시 만들므로 수동 편집 이미지를 인코딩하는 용도가 아닙니다.

## 검증과 관리

```powershell
$env:YUWAKU_WORKSPACE = $ws
& $py -m unittest gspecific.yuwaku.tests.test_control_flow gspecific.yuwaku.tests.test_opening_alignment gspecific.yuwaku.tests.test_opening_patch
```

28개 테스트, 본편·오마케 빌드와 구조 검증, 오마케 이미지 인코딩,
폰트 재생성을 새 코드 위치에서 확인했습니다. 실제 플레이 검증은 별도입니다.

`data`에는 게임별 명시적 번역 보정만 보관합니다. `docs/FORMATS.md`에는
재삽입·폰트·이미지 처리 규칙을 정리했습니다. IDA DB, 로그, 백업,
지난 로고 시안 생성 코드와 세션 기록은 작업 폴더의 `reverse`에 남겼습니다.
기존 실행용 Python 파일은 이 패키지를 호출하는 호환 진입점으로 바꿉니다.
