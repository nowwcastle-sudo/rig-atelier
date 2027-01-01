[English](README.md) · [한국어](README.ko.md) · [스킬 명세](plugin/skills/live2d-pro-rig/SKILL.md) · [라이선스](LICENSE)

# Rig Atelier

**Cubism을 열기 전에 PSD와 `.moc3` 바이너리를 정밀 검수하고, WebSocket 실시간 포즈 구동과 픽셀 찢어짐 검사까지 표준 라이브러리 하나로 끝냅니다.**

Rig Atelier는 Claude Code, Codex, Antigravity에서 동작하는 AI 네이티브 Live2D 프로 리깅 공예·바이너리 QA 플러그인(`v1.0.0`)입니다. PSD 레이어 사전 검수, `.moc3` 및 런타임 JSON 감사, 진단 포즈 설계, 실시간 WebSocket 구동, RGBA 프레임 픽셀 비교 도구가 모두 외부 패키지 설치 없이 **Python 3.11+ 표준 라이브러리**(`struct`, `zlib`, `socket`, `json`, `hashlib`)만으로 오프라인에서 즉시 실행됩니다(NumPy 및 `live2d-py`·`p2l-player`가 설치된 환경에서는 선택적 가속·헤드리스 렌더 브리지를 지원합니다).

현재 버전 `v1.0.0` · MIT-NC 라이선스 · Python 3.11+ · Windows, macOS, Linux

## 왜 Rig Atelier인가

- **외부 의존성 0개, Cubism 실행 전 바이너리 즉시 검수.** `.psd`, `.moc3`, `.model3.json` 원시 바이트를 직접 파싱해 RGB/8비트 모드 불일치, 클리핑 누락·고아 픽셀 프린지, 좌우(L/R) 대칭 쌍 누락, `4096` 초과·비-POT 텍스처 아틀라스, VBridger ARKit 축 누락을 몇 밀리초 안에 찾아냅니다.
- **순수 표준 라이브러리 WebSocket 실시간 에디터·런타임 프로브.** 모델의 실제 파라미터 범위에서 24~32개 고신호 진단 포즈를 생성하고, 별도 SDK 없이 RFC 6455 WebSocket으로 Cubism Editor(`ws://127.0.0.1:22033`)나 VTube Studio(`ws://127.0.0.1:8001`)에 실시간 적용·재조회합니다.
- **알파 균열·정지 프레임·실루엣 튀김 픽셀 QA.** RGBA PNG 쌍과 연속 프레임을 디코딩해 내부 알파 찢어짐(크랙), 멈춘 모션 구간, 좌우 비대칭 편차, 경계 상자 급변을 수치로 잡아냅니다.
- **12편의 고밀도 프로 리깅 공예·엔지니어링 레퍼런스.** 두상·헤어 입체 볼륨 연속성, 입술 밀폐(Lip Seal)와 VBridger 구형, 진자 물리 연산 체인, 연기 호흡·복귀 비트, 런타임 파라미터 소유권 경계를 결정표 형태로 담았습니다.
- **3호스트 생명주기 훅 가드와 폐루프 학습.** Claude Code, Codex(Windows PowerShell 포함), Antigravity 공통 `PreToolUse`·`PostToolUse`·`Stop` 훅이 `.moc3`·`.psd`·`.cmo3` 바이너리 원본 훼손을 차단하고, JSON 설정 편집 뒤 `audit_model.py` 재검증을 안내하며, 반복 결함을 손상 격리형 `.rig-atelier/rig-lessons.jsonl`에 축적합니다.

## 5대 핵심 CLI 도구

모든 스크립트는 [`plugin/skills/live2d-pro-rig/scripts/`](plugin/skills/live2d-pro-rig/scripts)에 있으며 구조화된 JSON 보고서를 출력합니다(`종료 0` 통과, `종료 1` 검수 실패, `종료 2` 잘못되거나 안전하지 않은 경로).

| 스크립트 | 역할 | 검수 항목 |
| --- | --- | --- |
| `psd_preflight.py` | PSD 바이너리 사전 검수 | 8비트 RGB 헤더, `luni` 유니코드 레이어명, `lsct`/`lsdk` 폴더 트리, PackBits/ZIP 채널, 클리핑 베이스, 좌우 대칭 쌍, 캔버스 이탈 경계, 고아 픽셀 및 분리된 알파 프린지 |
| `audit_model.py` | `.model3.json` & `.moc3` 감사 | `.moc3` 바이너리 헤더·섹션 오프셋, `.model3.json`, `.vtube.json`, `.cdi3.json`, `.physics3.json`, `.exp3.json`, `.motion3.json`, PNG 아틀라스 크기(`<=4096`, POT), VBridger ARKit 축 커버리지, 기준선 비교 및 `.rig-atelier/rig-lessons.jsonl` 폐루프 기록 |
| `plan_poses.py` | 진단 포즈 자동 설계 | 파라미터 범위 또는 `.cdi3.json`·`.model3.json`에서 대각선·극단각·깜빡임·입모양·VBridger 발화 등 24~32개 핵심 진단 포즈 생성(`--force` 원자적 덮어쓰기 지원) |
| `cubism_pose.py` | 실시간 WebSocket 리그 프로브 | 루프백 전용 보안 경계와 로컬 토큰 재사용으로 Cubism Editor(`ws://127.0.0.1:22033`) 또는 VTube Studio(`ws://127.0.0.1:8001`)에 포즈를 주입하고 실제 적용값을 검증 |
| `visual_diff.py` | RGBA 픽셀·시퀀스 시각 QA | PNG 쌍 또는 리허설 프레임 시퀀스에서 내부 알파 균열, 정지 프레임, 실루엣 급변, 좌우 비대칭 이탈 탐지 |

## 설치

`PATH`에 **Python 3.11 이상**이 필요합니다. 사용하는 환경에 맞춰 한 가지 방식을 고르세요.

### 1. GitHub 마켓플레이스 (Claude Code · Codex)

Claude Code:

```text
/plugin marketplace add nowwcastle-sudo/rig-atelier#v1.0.0
/plugin install rig-atelier@rig-atelier-market
```

Codex:

```text
codex plugin marketplace add nowwcastle-sudo/rig-atelier --ref v1.0.0
codex plugin add rig-atelier@rig-atelier-market
```

### 2. 로컬 클론 (Claude Code · Codex · Antigravity)

```sh
git clone --branch v1.0.0 https://github.com/nowwcastle-sudo/rig-atelier.git
cd rig-atelier
```

- **Claude Code (단일 세션 또는 로컬 마켓플레이스):** `claude --plugin-dir ./plugin` 또는 `claude plugin marketplace add ./ && claude plugin install rig-atelier@rig-atelier-market`
- **Codex (로컬 마켓플레이스):** `codex plugin marketplace add . && codex plugin add rig-atelier@rig-atelier-market`

### 3. 단독 스킬 폴더 복사 (모든 에이전트 호스트)

[`plugin/skills/live2d-pro-rig/`](plugin/skills/live2d-pro-rig) 폴더 하나만 호스트의 `skills/` 경로로 복사해도 그대로 동작합니다. 상위 폴더 참조나 외부 파이썬 패키지 의존성이 전혀 없는 완전 자급형 스킬입니다.

## 빠른 시작

클론한 저장소나 설치된 스킬 폴더에서 바로 실행합니다.

```sh
python plugin/skills/live2d-pro-rig/scripts/psd_preflight.py character.psd
python plugin/skills/live2d-pro-rig/scripts/audit_model.py Export/character.model3.json --record-lessons
python plugin/skills/live2d-pro-rig/scripts/plan_poses.py Export/character.model3.json --out poses.json --force
python plugin/skills/live2d-pro-rig/scripts/cubism_pose.py --target vts --poses poses.json
python plugin/skills/live2d-pro-rig/scripts/visual_diff.py --frames renders/pose_00.png renders/pose_01.png
```

## 프로 리깅 공예 & 엔지니어링 레퍼런스

진입점인 [`SKILL.md`](plugin/skills/live2d-pro-rig/SKILL.md)에서 시작하거나 세부 가이드를 직접 열람할 수 있습니다.

| 프로 리깅 공예 가이드 | 자동화 엔지니어링 & QA 명세 |
| --- | --- |
| [디렉션 및 증거 경계](plugin/skills/live2d-pro-rig/references/direction.md) | [PSD & `.moc3` 모델 감사 규칙](plugin/skills/live2d-pro-rig/references/model-psd-audit.md) |
| [원화 디렉션 및 파츠 분리](plugin/skills/live2d-pro-rig/references/artwork.md) | [파라미터·VBridger·WebSocket 프로브](plugin/skills/live2d-pro-rig/references/parameters-vbridger.md) |
| [두상·헤어 입체 볼륨 연속성](plugin/skills/live2d-pro-rig/references/volume.md) | [리허설 캡처 및 픽셀 시각 QA](plugin/skills/live2d-pro-rig/references/rehearsal-visual-qa.md) |
| [표정 연기·입술 밀폐·VBridger](plugin/skills/live2d-pro-rig/references/face.md) | [쌍대 측정 및 에디터 프로브](plugin/skills/live2d-pro-rig/references/paired-tests.md) |
| [접촉·무게감·진자 물리 다이내믹스](plugin/skills/live2d-pro-rig/references/dynamics.md) | [에디터 리허설 규율](plugin/skills/live2d-pro-rig/references/rehearsal.md) |
| [연기 비트와 모션 복귀](plugin/skills/live2d-pro-rig/references/acting.md) | [런타임 소유권 및 내보내기 감사](plugin/skills/live2d-pro-rig/references/runtime.md) |

## 검증

저장소 루트에서 전체 오프라인 테스트 스위트(매니페스트 정합성, 3호스트 훅 및 Windows PowerShell 재생, PSD·`.moc3`·PNG 바이너리 검증, WebSocket 프레이밍, 격리 폴더 단독 스킬 스모크)를 실행합니다.

```sh
python -B -m unittest discover -s tests -v
```

## 제휴 아님

Rig Atelier는 독립 제작 도구이며 Live2D Inc. 및 DenchiSoft(VTube Studio)와 제휴하거나 보증받은 관계가 아닙니다.

## 라이선스

MIT 비상업 라이선스(`MIT-NC`). 개인·교육·연구 및 비상업적 목적으로 무료로 사용할 수 있으며, 상업적 이용·유료 서비스 제공·유상 재배포에는 저작권자의 사전 서면 허가가 필요합니다. 자세한 내용은 [LICENSE](LICENSE)를 참조하세요.
