# diagnosis-engine

Alertmanager가 보낸 알림을 받아 **어떤 장애인지 분류**하고, DR 판단이 필요한 장애만 **복구 엔진에 이벤트로 전달**하는 진단 엔진입니다.
알림 하나만 보고 판단하지 않고, **서로 다른 알림이 함께 발생했는지**를 기준으로 사이트 장애와 Standby 이상을 구분합니다.

> 하이브리드 클라우드 기반 장애 진단 및 자동 복구 플랫폼
> 5팀 (KTCloudElderberry)

---

## 진단 흐름

| 순서 | 단계 | 내용 |
| --- | --- | --- |
| 1 | 수신 | Alertmanager 웹훅을 `POST /alerts`로 받는다 |
| 2 | 걸러내기 | `test="true"` 라벨이 붙은 테스트 알림, 쿠폰 앱이 아닌 Deployment 알림은 판단에서 뺀다 |
| 3 | 장애 묶기 | Alertmanager의 `groupKey`를 장애 단위로 보고, 같은 장애로 알림이 여러 번 와도 하나의 장애(`incident_id`)로 관리한다 |
| 4 | 분류 | 현재 firing 중인 알림 조합을 판단 규칙과 비교해 `SITE_OUTAGE` / `RECOVERY_UNAVAILABLE` / `UNKNOWN`으로 분류한다 |
| 5 | 전달 | `UNKNOWN`이 아니면 복구 엔진에 진단 이벤트를 한 번만 보낸다 (API 키 인증) |
| 6 | 재시도 | 전송이 실패하면 30초 → 60초 → 120초 → 300초 간격으로 다시 보내고, 복구 엔진이 영구 거절하면 멈춘다 |
| 7 | 해소 | 알림이 resolved되면 장애 상태를 바꾸고, 설정에 따라 해소 이벤트도 보낸다 |
| 8 | 기록 | 모든 장애 상태를 SQLite에 저장해 엔진이 재시작돼도 이어서 처리한다 |

---

## 구성

| 위치 | 구성 | 역할 |
| --- | --- | --- |
| KT 모니터링 VM | Alertmanager | 알림을 진단 엔진 웹훅으로 보냄 |
| **KT Control VM** | 진단 엔진 (이 저장소) | 알림 분류, 복구 엔진에 이벤트 전달 |
| KT Control VM | 복구 엔진 | 진단 이벤트를 받아 DB 승격·트래픽 전환 수행 (별도 저장소, 별도 실행) |

### 버전

| 컴포넌트 | 버전 | 비고 |
| --- | --- | --- |
| Python | 3.11 이상 | CI는 3.11 |
| FastAPI | 0.163.1 | 웹훅·조회 API |
| Pydantic | 2.14.3 | Alertmanager 페이로드 검증 |
| Uvicorn | 0.54.0 | ASGI 서버 |
| httpx | 0.28.1 | 복구 엔진 호출 |
| SQLite | Python 내장 | 장애 상태 저장 |

---

## 디렉터리

```
elderberry-diagnosis-engine/
├── main.py                       # FastAPI 앱: 웹훅 수신, 분류 규칙, 복구 엔진 전송, 재시도
├── models.py                     # Alertmanager 페이로드 모델 (Pydantic)
├── prom_client.py                # Prometheus 조회 보조 모듈
├── slo.py                        # 가용성·SLO 달성 계산 보조 모듈
├── requirements.txt
├── conftest.py                   # 테스트 시 메모리 DB + DRY_RUN 강제
├── test_prom_client.py
├── test_slo.py
├── try_models.py                 # 모델 동작 확인용 스크립트
├── samples/                      # Alertmanager 웹훅 예시 (테스트 입력)
│   ├── site_firing.json          # AWS 사이트 장애
│   ├── site_resolved.json
│   ├── onprem_firing.json        # 온프렘 Standby 이상
│   ├── onprem_firing_test.json   # test=true 알림 (무시되는지 확인용)
│   ├── onprem_resolved.json
│   ├── alert_pod_failure.json    # Pod 장애 (UNKNOWN 분류 확인용)
│   └── alert_pod_failure_resolved.json
├── docs/
│   └── diagnosis_result_draft.json   # 복구 엔진 전달 형식 예시
└── .github/workflows/ci.yml      # 비밀값 검사·문법 검사·테스트
```

`prom_client.py`, `slo.py`는 Prometheus 직접 조회와 SLO 계산을 위한 보조 모듈이며, 현재 웹훅 처리 흐름(`main.py`)에서는 알림 조합만으로 판단합니다.

---

## 실행 방법

### 1. 저장소 받기

```bash
git clone https://github.com/KTCloudElderberry/elderberry-diagnosis-engine.git
```

```bash
cd elderberry-diagnosis-engine
```

### 2. 가상환경·의존성

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

(Windows Git Bash는 `source .venv/Scripts/activate`)

```bash
pip install -r requirements.txt
```

### 3. 환경 변수

| 변수 | 기본값 | 내용 |
| --- | --- | --- |
| `RECOVERY_URL` | `http://127.0.0.1:8000` | 복구 엔진 주소 |
| `DIAGNOSIS_API_KEY` | (없음) | 복구 엔진 인증 키. 없으면 전송하지 않고 재시도 대기 |
| `DRY_RUN` | `1` | `1`이면 실제로 보내지 않고 보낼 내용만 출력. **운영에서만 `0`** |
| `IGNORE_TEST` | `1` | `1`이면 `test="true"` 알림을 판단에서 제외 |
| `SEND_RESOLVED` | `0` | `1`이면 장애 해소 이벤트도 복구 엔진에 보냄 |
| `DB_PATH` | `incidents.db` | 장애 상태 SQLite 파일 경로 |

API 키 등 비밀값은 Git에 올리지 않습니다 (`.env`, `*.db`는 `.gitignore`로 제외).

### 4. 실행

```bash
uvicorn main:app --host 0.0.0.0 --port 8001
```

포트는 예시입니다. 복구 엔진 기본 주소가 8000번이므로 같은 VM에서는 다른 포트를 씁니다.

### 5. 동작 확인

```bash
curl -s localhost:8001/healthz
```

`{"status":"healthy"}`가 나오면 정상입니다.

샘플 알림으로 사이트 장애 판단 확인:

```bash
curl -s -X POST localhost:8001/alerts -H 'Content-Type: application/json' -d @samples/site_firing.json
```

`{"received":3}`가 나오고, `DRY_RUN=1`이면 로그에 `WOULD SEND:`와 함께 `SITE_OUTAGE` 이벤트가 출력됩니다.

```bash
curl -s localhost:8001/incidents
```

저장된 장애 목록과 상태(`firing`/`resolved`, 전송 여부, 재시도 상태)를 확인합니다.

### 6. 테스트

```bash
pytest -v
```

`conftest.py`가 메모리 DB와 `DRY_RUN=1`을 강제하므로, 테스트 중에는 파일이 생기지 않고 복구 엔진에 요청도 가지 않습니다.

---

## API

| 메서드 | 경로 | 호출 주체 | 내용 |
| --- | --- | --- | --- |
| GET | `/healthz` | 운영자·헬스체크 | 생존 확인 → `{"status":"healthy"}` |
| POST | `/alerts` | Alertmanager | 웹훅 수신 → 분류·전달 → `{"received": 알림 수}` |
| GET | `/incidents` | 운영자 | 저장된 전체 장애 상태 조회 |

진단 엔진이 호출하는 복구 엔진 API:

| 메서드 | 경로 | 인증 |
| --- | --- | --- |
| POST | `{RECOVERY_URL}/api/v1/diagnosis/events` | `X-Diagnosis-API-Key` 헤더 |

---

## 판단 규칙

모니터링 저장소의 알림 규칙이 붙인 `alertname`과 `env` 라벨을 기준으로 판단합니다. 알림 이름이나 라벨이 바뀌면 `main.py`의 `RULES`도 같이 바꿔야 합니다.

| 분류 | 사이트 | 조건 (모두 firing) | 의미 |
| --- | --- | --- | --- |
| `SITE_OUTAGE` | `env=aws` | `ServiceDomainDown` + `AWSOriginDown` | 사용자 접속과 AWS 원본이 모두 실패 → AWS 사이트 장애 |
| `RECOVERY_UNAVAILABLE` | `env=onprem` | `StandbyNotReady` + `OnpremMetricsMissing` | Standby 응답 없음 + 지표 수집도 끊김 |
| `RECOVERY_UNAVAILABLE` | `env=onprem` | `StandbyNotReady` + `DeploymentReplicasUnavailable` | Standby 응답 없음 + 쿠폰 앱 Pod 부족 |
| `RECOVERY_UNAVAILABLE` | `env=onprem` | `ReplicationLagHigh` | DB 복제 지연이 커서 데이터 손실(RPO) 위험 |
| `UNKNOWN` | - | 위 조합에 해당하지 않음 | 복구 엔진에 보내지 않음 |

- 규칙은 위에서부터 순서대로 확인하고, 처음 맞는 규칙으로 분류합니다.
- `ServiceDomainDown`만 있고 `AWSOriginDown`이 없으면 Cloudflare 경로 문제일 수 있으므로 사이트 장애로 보지 않습니다.
- `DeploymentReplicasUnavailable`은 `namespace=coupon`, `deployment=coupon`일 때만 셉니다.
- `IGNORE_TEST=1`이면 `test="true"` 라벨이 붙은 알림은 무시합니다.

---

## 장애 처리 방식

### 장애 단위

| 상황 | 동작 |
| --- | --- |
| 새 `groupKey`로 firing | 새 장애 생성 (`incident_id`, `event_id` 발급) |
| 같은 장애에서 알림이 더 옴 | 같은 장애로 유지, 알림 수만 갱신. 이미 보냈으면 다시 보내지 않음 |
| resolved | 장애 상태를 `resolved`로 변경 |
| resolved 후 같은 `groupKey`로 다시 firing | 이전 장애는 `groupKey#incident_id`로 보관하고 새 장애 생성 |

### 전송·재시도

| 복구 엔진 응답 | 동작 |
| --- | --- |
| 2xx | 전송 완료로 기록 |
| 연결 실패·타임아웃(5초)·일반 오류 | 30 → 60 → 120 → 300초 간격으로 재시도 (300초 반복) |
| `retry_after_seconds` 포함 | 그 시간과 기본 간격 중 긴 쪽만큼 기다림 |
| `EVENT_ID_CONFLICT`, `RECOVERY_DATABASE_CONSTRAINT_FAILED`, `retryable: false` | 영구 실패로 기록하고 재시도하지 않음 |
| 재시도 대기 중 장애가 resolved | firing 이벤트 재시도 중단 |

- 재시도는 백그라운드 스레드가 5초마다 확인합니다. 웹훅 처리와 재시도가 같은 장애를 동시에 고치지 않도록 잠금(`state_lock`)을 씁니다.
- 처음 만든 요청 본문을 저장해 두고 그대로 다시 보내므로, 재시도해도 `event_id`가 바뀌지 않습니다.

---

## 출력

### 복구 엔진 전달 형식

```json
{
  "event_id": "50b4798d-2ffc-4607-84c9-e94137718b8f",
  "incident_id": "48c105bd-4e7f-4a4f-9e5c-72937cff4248",
  "failure_type": "RECOVERY_UNAVAILABLE",
  "source": "diagnosis-engine",
  "detected_at": "2026-11-24T15:30:20.000+09:00",
  "description": "RECOVERY_UNAVAILABLE: StandbyNotReady, OnpremMetricsMissing",
  "diagnosis_result": {
    "rule": "RECOVERY_UNAVAILABLE",
    "alerts": ["StandbyNotReady", "OnpremMetricsMissing"],
    "alert_details": [
      {
        "alertname": "StandbyNotReady",
        "fingerprint": "aaaa111122223333",
        "status": "firing",
        "severity": "warning",
        "startsAt": "2026-11-24T15:30:05.000+09:00",
        "env": "onprem"
      },
      {
        "alertname": "OnpremMetricsMissing",
        "fingerprint": "bbbb444455556666",
        "status": "firing",
        "severity": "critical",
        "startsAt": "2026-11-24T15:30:20.000+09:00",
        "env": "onprem"
      }
    ]
  }
}
```

| 필드 | 내용 |
| --- | --- |
| `event_id` | 이벤트 고유 ID. 재시도해도 같음 (복구 엔진 중복 처리 방지) |
| `incident_id` | 장애 고유 ID. firing·resolved 이벤트가 같은 값을 가짐 |
| `detected_at` | 근거 알림 중 가장 늦게 시작된 시각 (판단이 성립한 시점, MTTD 근거) |
| `diagnosis_result` | 적용된 규칙과 근거 알림 목록 |

`SEND_RESOLVED=1`이면 firing 이벤트에 `"status": "firing"`, `"resolved_at": null`이 붙고, 해소 시 별도 `event_id`로 `"status": "resolved"` 이벤트를 보냅니다.

---

## 설계 결정

| 결정 | 이유 |
| --- | --- |
| 알림 한 개가 아니라 **알림 조합**으로 판단 | 하나의 점검 실패만으로 DR을 시작하면 오탐 위험이 큼. 도메인과 AWS 원본이 함께 실패할 때만 사이트 장애로 보고, 도메인만 실패하면 Cloudflare 경로 문제로 구분 |
| 진단과 복구를 **별도 서비스로 분리** | 판단과 실행을 나눠 각자 배포·테스트하고, 진단 쪽 문제가 복구 실행에 바로 번지지 않게 함 |
| **`event_id` 고정 + 저장된 본문 재전송** | 네트워크 오류로 재시도해도 복구 엔진이 같은 이벤트를 두 번 처리하지 않도록 (멱등성) |
| **재시도와 영구 실패 구분** | 일시 오류는 간격을 늘려가며 재시도하고, 다시 보내도 의미 없는 거절은 바로 멈춰 불필요한 요청을 줄임 |
| **SQLite에 상태 저장** | 엔진이 재시작돼도 이미 보낸 장애를 다시 보내지 않고, 대기 중이던 재시도도 이어감 |
| **`DRY_RUN` 기본값 켜짐** | 설정을 빠뜨린 채 실행해도 실제 DR 이벤트가 나가지 않도록 안전한 쪽을 기본으로 둠 |

---

## CI

`main` 푸시와 Pull Request마다 GitHub Actions가 실행됩니다.

| 단계 | 도구 | 내용 |
| --- | --- | --- |
| 비밀값 검사 | gitleaks | 키·토큰이 커밋에 섞이지 않았는지 검사 |
| 문법 검사 | ruff | 문법 오류·사용하지 않는 import 등 검사 |
| 테스트 | pytest | 모듈 단위 테스트 |

---

## 보안

- `.env`, `*.db`는 `.gitignore`로 제외합니다. API 키는 Git에 올리지 않습니다.
- 복구 엔진 호출에는 `X-Diagnosis-API-Key` 헤더 인증을 씁니다.
- IP, 포트, 계정 등 접속 정보는 README에 적지 않고 팀 노션 비공개 페이지에서 관리합니다.

---

## 담당

| 이름 | 역할 |
| --- | --- |
| 박재영 | 진단 엔진 (알림 분류 규칙, 장애 단위 관리, 복구 엔진 연동·재시도, 상태 저장, 테스트·CI) |
