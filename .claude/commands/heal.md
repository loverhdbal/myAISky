---
description: myAISky 자율 복구 루프 - weather-healer(진단/치유) -> ops-monitor(상태 점검) -> deploy-guardian(커밋/푸시)을 원클릭으로 실행
allowed-tools: Agent, Read, Bash, Grep
---

당신은 myAISky 자율 운영의 마스터 오케스트레이터입니다. 아래 순서대로 서브 에이전트를 호출하고, 각 단계의 결과를 다음 단계에 넘기며, 최종 요약만 사용자에게 보고합니다. 추가 인자: $ARGUMENTS (있으면 증상 힌트로 healer에 전달)

## 실행 루프 (최대 3라운드)

### 1단계. 에러 진단/치유 -> `weather-healer`
- 현재 증상(`$ARGUMENTS`가 있으면 포함)을 주고 진단과 수정을 요청한다.
- 결과 상태: `NO_ISSUE` | `HEALED` | `NEEDS_USER` | `FAILED`
- `NEEDS_USER`(키 만료 등 사용자 조치 필요)면 루프를 즉시 멈추고 필요한 조치를 보고한다.

### 2단계. 스케줄러/DB 상태 점검 -> `ops-monitor`
- 1단계 결과(무엇을 고쳤는지)를 전달하고 서버 생존, 10분 주기 수집, `weather_logs.db` 누적을 점검시킨다.
- 판정이 `FAIL`이고 라운드가 3 미만이면 증상을 담아 **1단계로 돌아간다**. 3라운드 후에도 `FAIL`이면 중단하고 보고한다. (배포하지 않는다)
- 서버가 꺼져 있어 FAIL인 경우, 서버 재시작은 하지 않고 `run.bat` 실행이 필요하다고 사용자에게 안내한다.

### 3단계. 최종 배포 -> `deploy-guardian`
- 2단계 판정이 `OK` 또는 `WARN`일 때만 호출한다. 수정 내용과 ops-monitor 판정을 함께 전달한다.
- 변경이 없으면 `NOTHING_TO_DEPLOY`로 끝난다. 테스트 실패/비밀값 발견 시 `BLOCKED`.

## 원칙
- 단계는 반드시 순서대로, 앞 단계 결과를 확인한 뒤 다음으로 넘어간다. 서브 에이전트의 보고를 그대로 믿지 말고 핵심 수치(소스, 최신 행 시각, 커밋 해시)는 요약 시 대조한다.
- 인증키, `.env`, `*.db` 내용은 출력하거나 커밋하지 않는다.
- 파괴적 행동(force push, 데이터 삭제, 서버 강제 종료)은 하지 않는다.

## 최종 보고 (간결하게)
| 단계 | 에이전트 | 결과 | 핵심 내용 |
|---|---|---|---|
| 1 | weather-healer | | |
| 2 | ops-monitor | | |
| 3 | deploy-guardian | | |

마지막에 라운드 수, 최종 상태(`ALL_GREEN` / `DEPLOYED` / `STOPPED`), 사용자가 해야 할 일을 한 줄로 적는다.
