# diagnosis-engine

<!-- TODO 표시가 있는 곳은 실제 코드 기준으로 채우거나 지워 주세요. 제출 전 `TODO`로 검색해서 남은 게 없는지 확인. -->

Alertmanager가 보낸 **AWS 사이트 장애·품질 저하 알림**을 받아, Prometheus 지표로 **실제 사이트 장애인지**와 **온프레미스 Standby로 넘어가도 안전한지**를 판단하는 진단 엔진입니다.
판단 결과와 근거를 Discord로 알리고, DR이 필요하면 복구 엔진에 넘깁니다.

> 하이브리드 클라우드 기반 장애 진단 및 자동 복구 플랫폼
> 5팀 (KTCloudElderberry)

---

## 진단 흐름

| 순서 | 단계 | 내용 |
| --- | --- | --- |
| 1 | 수신 | Alertmanager 웹훅(`category=site` / `quality`)을 받는다 |
| 2 | 중복 정리 | 같은 장애로 여러 알림이 들어와도 한 번만 진단한다 <!-- TODO: 실제로 하는지, 기준(fingerprint/시간창) --> |
| 3 | 사이트 장애 판단 | Blackbox 결과(도메인·ALB), Agent 지표 끊김, SLI·Error Budget 소진 속도를 Prometheus에서 조회해 일시적 오류인지 사이트 장애인지 구분한다 |
| 4 | Standby 안전 판단 | 온프렘 Standby 점검, Tailscale 터널, CNPG **복제 지연(RPO)**, 대기 Pod Ready를 확인한다 |
| 5 | 결론 | `TODO` 판단 결과 종류 (예: FAILOVER 권고 / HOLD / 정상) |
| 6 | 전달 | 판단 결과와 근거를 Discord로 알리고, DR이 필요하면 복구 엔진에 넘긴다 (운영자 승인 요청 포함) |
| 7 | 기록 | 알림 수신·판단 시각을 남겨 MTTD 근거로 쓴다 <!-- TODO: 어디에 남기는지 (로그/DB/지표) --> |

---

## 구성

| 위치 | 구성 | 비고 |
| --- | --- | --- |
| **KT Control VM** | 진단 엔진 컨테이너 (이 저장소) | 복구 엔진과 별도 컨테이너 |
| KT 모니터링 VM | Prometheus, Alertmanager | 알림을 웹훅으로 보내고, 진단 시 조회 대상 |
| KT Control VM | 복구 엔진 | 진단 결과를 받아 DB 승격·트래픽 전환 수행 |
| 외부 | Discord | 판단 결과·근거 알림 |

### 버전

| 컴포넌트 | 버전 | 비고 |
| --- | --- | --- |
| Python | 3.12 | |
| FastAPI | `TODO` | |
| Uvicorn | `TODO` | |
| HTTP 클라이언트 | `TODO` (httpx / requests) | Prometheus 조회용 |
| 베이스 이미지 | `TODO` (예: `python:3.12-slim`) | |

### 컨테이너 리소스

| 항목 | 값 |
| --- | --- |
| 메모리 제한 | `TODO` |
| 포트 | `TODO` (Tailscale 내부에서만 접근) |

---

## 디렉터리

<!-- TODO: 실제 트리로 교체. `tree -I '__pycache__|.venv' -L 3` 출력 붙여넣기 -->

```
diagnosis-engine/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example                  # 비밀값 목록 (실제 .env는 Git 제외)
└── app/
    ├── main.py                   # FastAPI 앱, 엔드포인트
    ├── prometheus.py             # Prometheus 조회
    ├── rules.py                  # 사이트 장애·Standby 판단 규칙
    └── notify.py                 # Discord·복구 엔진 전달
```

---

## 실행 방법

모든 명령은 `TODO 경로`(예: `/opt/diagnosis-engine`)에서 실행합니다.

### 1. 저장소 받기

```bash
git clone https://github.com/KTCloudElderberry/TODO-저장소이름.git /opt/diagnosis-engine
```

```bash
cd /opt/diagnosis-engine
```

### 2. 비밀값·설정

```bash
cp .env.example .env
```

| 변수 | 내용 |
| --- | --- |
| `PROMETHEUS_URL` | 조회할 Prometheus 주소 (Tailscale) <!-- TODO: 실제 변수명 --> |
| `DISCORD_WEBHOOK_URL` | 판단 결과 알림용 |
| `RECOVERY_ENGINE_URL` | 복구 엔진 수신 주소 |
| `TODO` | 판단 임계값 등 |

### 3. 실행

```bash
docker compose up -d --build
```

```bash
docker compose ps
```

컨테이너가 `Up`이면 정상입니다.

### 4. 동작 확인

```bash
curl -s localhost:TODO포트/healthz
```

`{"status":"ok"}` <!-- TODO: 실제 응답 --> 가 나오면 정상입니다.

테스트 알림 보내기 (Alertmanager 웹훅 형식):

```bash
curl -s -X POST localhost:TODO포트/TODO-웹훅경로 \
  -H 'Content-Type: application/json' \
  -d @tests/sample_alert.json
```

<!-- TODO: 샘플 파일이 없으면 이 블록 삭제 -->

---

## API

| 메서드 | 경로 | 호출 주체 | 내용 |
| --- | --- | --- | --- |
| GET | `/healthz` | 운영자·Docker | 생존 확인 |
| POST | `TODO` | Alertmanager | 알림 수신 → 진단 시작 |
| `TODO` | `TODO` | 복구 엔진 / 운영자 | 진단 결과 조회 등 |

---

## 판단 규칙

진단 엔진은 모니터링 저장소의 **라벨 규칙**(`env`, `service`, `category`, `target_name`)을 기준으로 Prometheus를 조회합니다. 라벨이 바뀌면 이 엔진의 쿼리도 같이 바꿔야 합니다.

### 1. 사이트 장애 여부

| 확인 항목 | 근거 지표 / 알림 | 장애로 보는 조건 |
| --- | --- | --- |
| 서비스 도메인 | Blackbox `target_name="service-domain"` | `TODO` (예: N분 연속 실패) |
| AWS ALB 원본 | Blackbox `target_name="aws-alb"` | `TODO` |
| AWS 지표 수신 | `AWSMetricsMissing` | `TODO` |
| 가용성 SLI | `service="coupon"` recording rule | `TODO` (예: 목표 미달) |
| Error Budget 소진 속도 | burn rate recording rule | `TODO` (예: 단기·장기 창 모두 초과) |

| 결과 조합 | 판단 |
| --- | --- |
| 도메인 실패 + ALB 실패 | AWS 원본 장애 → 사이트 장애 |
| 도메인 실패 + ALB 정상 | Cloudflare 경로 문제 → DR 대상 아님 |
| `TODO` | `TODO` |

### 2. Standby 안전 여부

| 확인 항목 | 근거 지표 | 안전 조건 |
| --- | --- | --- |
| 온프렘 수신 준비 | Blackbox `target_name="onprem-standby"` | 성공 |
| KT ↔ 온프렘 터널 | Blackbox `target_name="tunnel-onprem"` | 성공 |
| DB 복제 지연 | CNPG 복제 지연 | `TODO` 초 이하 (RPO 목표) |
| 대기 Pod | kube-state-metrics (온프렘) | 모두 Ready |

하나라도 실패하면 Failover하지 않고 **HOLD**로 판단해 운영자에게 알립니다. <!-- TODO: 실제 동작 확인 -->

### 3. 최종 결론

| 사이트 장애 | Standby 안전 | 결론 | 다음 동작 |
| --- | --- | --- | --- |
| 아니오 | - | `TODO` (예: 정상/관찰) | Discord 알림만 |
| 예 | 예 | `TODO` (예: FAILOVER 권고) | 승인 요청 → 복구 엔진 전달 |
| 예 | 아니오 | HOLD | DR 불가 경고 |

---

## 출력

### Discord 메시지

<!-- TODO: 실제 메시지 예시나 스크린샷 넣기 (포트폴리오에서 가장 눈에 띄는 부분) -->

```
TODO 예시 메시지
```

### 복구 엔진 전달 형식

```json
{
  "TODO": "실제 payload 붙여넣기"
}
```

---

## 설계 결정

<!-- 포트폴리오·면접에서 가장 중요한 섹션. 왜 그렇게 만들었는지 2~4개만 -->

| 결정 | 이유 |
| --- | --- |
| 진단과 복구를 별도 컨테이너로 분리 | `TODO` (예: 판단과 실행을 나눠 잘못된 자동 복구 방지, 각자 배포·장애 격리) |
| 자동 Failover 전에 운영자 승인 | `TODO` |
| Standby 상태가 나쁘면 HOLD | `TODO` (예: 데이터 손실 위험이 있는 DR은 장애보다 더 나쁠 수 있음) |
| `TODO` | `TODO` |

---

## 보안

- `.env`는 `.gitignore`로 제외합니다. 웹훅 URL 등 비밀값은 Git에 올리지 않습니다.
- IP, 포트, 계정 등 접속 정보는 README에 적지 않고 팀 노션 비공개 페이지에서 관리합니다.
- 엔진 포트는 공인 IP에 열지 않고 Tailscale 내부에서만 접근합니다. <!-- TODO: 확인 -->

---

## 담당

| 이름 | 역할 |
| --- | --- |
| TODO 이름 | 진단 엔진 (알림 수신, 사이트 장애·Standby 안전 판단, Prometheus 조회, 복구 엔진 연동) |
