# 오늘의 앱테크

네이버페이 적립 링크와 퀴즈 정답을 하루 한 번 모아 보여주는 핸드폰용 페이지입니다.

- 매일 한국 시간 오전 8시 40분쯤 GitHub Actions가 `scripts/update.py`를 실행합니다.
- 링크 클릭과 퀴즈 입력은 사람이 직접 합니다. 자동 클릭이나 자동 제출 기능은 없습니다.
- 완료 표시와 금액 기록은 보는 사람의 브라우저에만 저장됩니다.
- 갱신에 실패하면 지난 자료 대신 실패했다고 표시합니다. 날짜별 결과는 `history.json`에 있습니다.

출처: [다모앙 알뜰구매](https://damoang.net/economy), [QUIZDAY](https://quiz.jjyu.co.kr/today/)
