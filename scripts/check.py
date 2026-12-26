"""data.json이 오늘 자료이고 둘 다 성공했는지 확인한다. 아니면 실행을 실패로 표시한다."""
import sys

from update import DATA, KST, datetime, load

sys.stdout.reconfigure(encoding="utf-8")
data = load(DATA, {})
bad = [f"{k}: {data.get(k, {}).get('error', '자료 없음')}"
       for k in ("links", "quiz") if not data.get(k, {}).get("ok")]
if data.get("date") != datetime.now(KST).date().isoformat():
    bad.append("오늘 자료가 아님")
print("\n".join(bad) or "정상")
sys.exit(bool(bad))
