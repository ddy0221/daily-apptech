"""매일 아침 적립 링크와 퀴즈 정답을 모아 site/data.json을 만든다.

- 표준 라이브러리만 사용. 링크를 누르거나 퀴즈를 제출하는 기능은 없다.
- 읽어온 글은 자료로만 다룬다. 글 문장은 그대로 옮기지 않고 이름, 금액, 시각, 주소만 뽑는다.
- 막히면 우회하지 않고 실패로 기록한다.
- 링크 출처가 GitHub의 접속을 거절하므로 GitHub에서는 --quiz-only로 실행해 접속하지 않는다.
"""
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data.json"
HISTORY = ROOT / "history.json"
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (compatible; personal-page-updater/1.0)"

LINK_SITE = "https://damoang.net"
LINK_LIST = LINK_SITE + "/economy"
QUIZ_SITE = "https://quiz.jjyu.co.kr"
QUIZ_PAGE = QUIZ_SITE + "/today/"
# 더 쓰는 앱이 생기면 여기에 이름을 추가한다.
QUIZ_APPS = ("토스", "카카오뱅크", "케이뱅크")


class SourceError(Exception):
    """화면에 그대로 보여줄 수 있는 짧은 실패 이유."""


# ---------- 접속 ----------

def fetch(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as res:
                return res.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code < 500:
                raise SourceError(f"출처가 접속을 거절함 (HTTP {e.code})")
            reason = f"출처 서버 오류 (HTTP {e.code})"
        except (urllib.error.URLError, TimeoutError, OSError):
            reason = "출처에 연결하지 못함"
        if attempt < 2:
            time.sleep(10)
    raise SourceError(reason)


def check_robots(site, urls):
    rp = RobotFileParser()
    rp.parse(fetch(site + "/robots.txt").splitlines())
    if not all(rp.can_fetch(UA, u) for u in urls):
        raise SourceError("출처 robots.txt가 자동 수집을 금지함")


# ---------- 주소 검사 ----------

# 주소마다 허용하는 값의 이름까지 정한다. 목록에 없으면 버린다.
ALLOWED = {
    "campaign2.naver.com": {"eventId", "from"},
    "home.pay.naver.com": {"from"},
    "point.pay.naver.com": {"rank", "mssCode", "promoCode", "dataType", "pageKey",
                            "category", "rankType", "sortCompletedAdToLast"},
    "new-m.pay.naver.com": set(),
    "insurance.pay.naver.com": {"inflow"},
    "mycar.naver.com": {"from"},
    "mkt.naver.com": set(),
    "external-token.pay.naver.com": {"gd"},
    "ofw.adison.co": set(),
}
# 쇼핑라이브 공통 주소. 작성자와 날짜가 달라도 같은 값인 것을 확인했다. 다른 값은 버린다.
LIVE_GD = "ab8e18ef4ebebeddc0b3152ce9c9006e14fc05242e3fc9ce32246ea6a9543074"


def allowed_url(url):
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username or u.password or port or u.fragment:
        return False
    if u.hostname not in ALLOWED:
        return False
    params = parse_qsl(u.query, keep_blank_values=True)
    if any(k not in ALLOWED[u.hostname] for k, _ in params):
        return False
    if any(not re.fullmatch(r"[\w.\-]{1,80}", v) for _, v in params):
        return False
    if u.hostname == "ofw.adison.co":
        return bool(re.fullmatch(r"/u/naverpay/ads/\d+", u.path))
    if u.hostname == "external-token.pay.naver.com":
        return u.path == "/entry/pincrux" and params == [("gd", LIVE_GD)]
    return True


# ---------- 적립 링크 ----------

class PostParser(HTMLParser):
    """본문을 문단 단위 (글자, 링크들)로 나눈다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.text = []
        self.links = []

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.text)).strip()
        if text or self.links:
            self.rows.append((text, self.links))
        self.text, self.links = [], []

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "div", "br", "li"):
            self.flush()
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href.strip())

    def handle_endtag(self, tag):
        if tag in ("p", "div", "li"):
            self.flush()

    def handle_data(self, data):
        self.text.append(data)


# 신청이나 가입을 해야 적립되는 항목은 뺀다.
NEEDS_SIGNUP = re.compile(r"신청|가입|발급|상담|개설|대환|한도\s*조회|견적")


def event_date(url):
    """eventId에 적힌 날짜. 없으면 None."""
    event = dict(parse_qsl(urlsplit(url).query)).get("eventId", "")
    for pat, fmt in ((r"20\d{6}", "%Y%m%d"), (r"(?<=_)\d{6}(?=_|$)", "%y%m%d")):
        m = re.search(pat, event)
        if m:
            try:
                return datetime.strptime(m.group(), fmt).date()
            except ValueError:
                pass
    return None


def read_amount(head, text):
    """(표시할 금액, 정렬용 숫자)"""
    m = re.search(r"(\d+)\s*원\s*적립\s*(\d+)\s*건", text)
    if m:
        won, count = int(m[1]), int(m[2])
        return f"{won}원씩 {count}건", won * count
    m = re.search(r"(\d[\d,]*)\s*원", head) or re.search(r"(\d[\d,]*)\s*원", text)
    if m:
        won = int(m[1].replace(",", ""))
        return (f"최대 {won}원" if re.search(r"최대\s*[\d,]+\s*원", text) else f"{won}원"), won
    if re.search(r"[랜렌]덤", text):
        return "랜덤", 0
    return "미확인", 0


def read_open_time(text):
    m = re.search(r"(\d{1,2})(?:시(?:\s*(\d{1,2})분)?|:(\d{2}))\s*(?:오픈|부터|시작)", text)
    if not m:
        return None
    hour, minute = int(m[1]), int(m[2] or m[3] or 0)
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def read_notes(text, url, today):
    notes = []
    day = event_date(url)
    if day and day < today:
        notes.append(f"{day.month}월 {day.day}일에 나온 항목. 이미 받았으면 적립 안 됨")
    if re.search(r"보험|대출|카드|연금", text):
        notes.append("가입이나 신청 화면이 나오면 그만두기")
    if m := re.search(r"(\d+)\s*초", text):
        notes.append(f"{m[1]}초 머물러야 함")
    if "버튼" in text and "적립" in text:
        notes.append("열린 화면에서 적립 버튼을 눌러야 함")
    elif re.search(r"배너|하단.*클릭", text):
        notes.append("열린 화면에서 배너를 눌러야 함")
    if m := re.search(r"월\s*(\d+)\s*회", text):
        notes.append(f"한 달 {m[1]}회까지")
    if re.search(r"일주일|주\s*1회", text):
        notes.append("일주일에 한 번")
    if m := re.search(r"하루\s*(\d+(?:\s*~\s*\d+)?)\s*회", text):
        notes.append(f"하루 {m[1]}회")
    if "선착순" in text:
        notes.append("선착순이라 일찍 끝날 수 있음")
    if "이벤트 기간" in text:
        notes.append("행사 기간에만 적립")
    return notes


def read_name(head):
    name = re.sub(r"(?:최대\s*)?\d[\d,]*\s*원(?:\s*받기)?", "", head)
    name = re.sub(r"[랜렌]덤 포인트 받기", "랜덤 포인트", name)
    name = name.replace("Npay 여기 누르면", "네이버페이 홈")
    name = re.sub(r"\s+", " ", name).strip(" -:,")
    return name[:40]


def parse_links(page, today):
    start = page.find('id="economy-post-content"')
    end = page.find('data-slot="card-footer"', start)
    if start < 0 or end < 0:
        raise SourceError("출처 글의 구조가 바뀜")
    parser = PostParser()
    parser.feed(page[page.index(">", start) + 1:end])
    parser.flush()

    groups = []
    for text, links in parser.rows:
        if text.startswith("#"):
            groups.append([text.lstrip("# ").strip(), []])
        if groups:
            groups[-1][1].extend(links)

    items, seen = [], set()
    for text, links in groups:
        good = []
        for url in dict.fromkeys(links):
            if allowed_url(url):
                good.append(url)
            else:
                print("제외(주소):", url)
        if not good:
            continue
        if NEEDS_SIGNUP.search(text):
            print("제외(신청 필요):", text[:40])
            continue
        if re.search(r"퀴즈[는가]?\s*없", text):
            continue
        if good[0] in seen:
            continue
        seen.add(good[0])

        head = re.split(r"\s+-\s+", text, maxsplit=1)[0]
        amount, won = read_amount(head, text)
        notes = read_notes(text, good[0], today)
        quiz = re.match(r"(.*퀴즈)\s*정답\s*:\s*(.+)", head)
        if quiz:
            head = quiz[1]
            notes.insert(0, f"정답: {quiz[2][:40]}")
        day = event_date(good[0])
        items.append({
            "id": hashlib.sha256(good[0].encode()).hexdigest()[:10],
            "name": read_name(head) or "이름 없는 항목",
            "url": good[0],
            "alt": good[1:3],
            "amount": amount,
            "openAt": read_open_time(text),
            "notes": notes,
            # 금액을 모르고 시간이 걸리는 항목은 큰 버튼에서 빼고 따로 보여준다.
            "optional": amount == "미확인",
            "_order": (amount == "미확인", bool(day and day < today),
                       urlsplit(good[0]).hostname != "campaign2.naver.com", -won),
        })
    if not any(not i["optional"] for i in items):
        raise SourceError("출처 글에서 적립 링크를 찾지 못함")
    items.sort(key=lambda i: i["_order"])
    for i in items:
        del i["_order"]
    return items


def find_post(listing, today):
    """제목에 오늘 날짜가 적힌 네이버페이 글의 주소."""
    for m in re.finditer(r'<a\b[^>]*href="(/economy/\d+)"[^>]*>(.*?)</a>', listing, re.S):
        title = html.unescape(re.sub(r"<[^>]+>", " ", m[2]))
        if re.search(rf"{today.isoformat()}\s+네이버페이", title):
            return LINK_SITE + m[1]
    raise SourceError("오늘 날짜의 적립 글이 아직 없음")


def check_post_date(page, today):
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    if not title or today.isoformat() not in title[1]:
        raise SourceError("적립 글 제목의 날짜가 오늘이 아님")
    published = re.search(r'"datePublished":"(\d{4}-\d{2}-\d{2})T[^"]*\+09:00"', page)
    if not published or published[1] != today.isoformat():
        raise SourceError("적립 글 작성일이 오늘이 아님")


def collect_links(today):
    check_robots(LINK_SITE, [LINK_LIST, LINK_LIST + "/1"])
    post = find_post(fetch(LINK_LIST), today)
    time.sleep(2)
    page = fetch(post)
    check_post_date(page, today)
    return {"items": parse_links(page, today), "source": post}


# ---------- 퀴즈 ----------

def clean(fragment):
    text = re.sub(r"<!--.*?-->|<[^>]+>", "", fragment)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def copy_text(answer):
    """입력칸에 붙여넣을 값: 보기 번호와 괄호 설명을 뺀다."""
    text = re.sub(r"^(?:[①-⑳]|\d+번)\s*", "", answer)
    text = re.sub(r"^([OX])\s*\(.*\)$", r"\1", text)
    return text or answer


def parse_quiz(page, today):
    if f"{today.year}년 {today.month}월 {today.day}일" not in clean(page[:200000]):
        raise SourceError("퀴즈 자료 날짜가 오늘이 아님")
    blocks = page.split('<div class="ta-grp ')[1:]
    if not blocks:
        raise SourceError("퀴즈 페이지의 구조가 바뀜")
    groups = []
    for block in blocks:
        head = re.search(r"<b>(.*?)</b>", block, re.S)
        name = clean(head[1]) if head else ""
        app = next((a for a in QUIZ_APPS if a in name), None)
        if not app:
            continue
        won = re.search(r'class="ta-won">(.*?)</span>', block, re.S)
        rows = []
        for row in block.split('<li class="ta-row')[1:]:
            q = re.search(r'<a href="(/quiz/[\w-]+/(\d{4}-\d{2}-\d{2})/(\d+)/)"[^>]*>(.*?)</a>', row, re.S)
            if not q or q[2] != today.isoformat():
                continue
            label = re.search(r'class="ac-label">(.*?)</span>', row, re.S)
            answers = [clean(a) for a in re.findall(
                r'class="ac-chip[^"]*"[^>]*>\s*<span>(.*?)</span>', row, re.S)]
            answers = list(dict.fromkeys(a for a in answers if a))
            if not answers:
                continue
            rows.append({
                "round": int(q[3]),
                "question": clean(q[4]),
                "answers": [{"text": a, "copy": copy_text(a)} for a in answers],
                "check": len(answers) > 1 or not label or clean(label[1]) != "정답",
                "openAt": None,
            })
        # 카카오뱅크 이모지 퀴즈는 하루 3번(8시, 12시, 20시) 열린다.
        if "이모지" in name:
            have = {r["round"] for r in rows}
            for n, at in ((1, "08:00"), (2, "12:00"), (3, "20:00")):
                for r in rows:
                    if r["round"] == n:
                        r["openAt"] = at
                if n not in have:
                    rows.append({"round": n, "question": f"AI 이모지 퀴즈 {n}회차",
                                 "answers": [], "check": False, "openAt": at})
        if rows:
            rows.sort(key=lambda r: r["round"])
            groups.append({"app": app, "name": name,
                           "amount": clean(won[1]) if won else "미확인", "rows": rows})
    if not groups:
        raise SourceError("오늘 퀴즈 정답이 아직 없음")
    groups.sort(key=lambda g: QUIZ_APPS.index(g["app"]))
    return groups


def collect_quiz(today):
    check_robots(QUIZ_SITE, [QUIZ_PAGE])
    return {"items": parse_quiz(fetch(QUIZ_PAGE), today), "source": QUIZ_PAGE}


# ---------- 저장 ----------

def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8", newline="\n")


def skip_links(today):
    raise SourceError("PC가 아직 링크를 받지 않음. PC를 켜면 갱신돼요")


def main(quiz_only=False):
    now = datetime.now(KST)
    today = now.date()
    old = load(DATA, {})
    result = {"date": today.isoformat(), "updatedAt": now.isoformat(timespec="minutes")}
    for key, collect in (("links", skip_links if quiz_only else collect_links), ("quiz", collect_quiz)):
        try:
            result[key] = {"ok": True, "at": now.strftime("%H:%M"), **collect(today)}
        except Exception as e:  # 한쪽이 실패해도 다른 쪽은 살린다.
            reason = str(e) if isinstance(e, SourceError) else "자료를 읽는 중 오류"
            print(f"실패({key}): {type(e).__name__}: {e}")
            previous = old.get(key) or {}
            if old.get("date") == result["date"] and previous.get("ok"):
                result[key] = previous  # 오늘 이미 성공한 자료는 유지
            else:
                result[key] = {"ok": False, "error": reason, "items": []}
    save(DATA, result)

    history = load(HISTORY, {})
    history[result["date"]] = {k: result[k]["ok"] for k in ("links", "quiz")}
    save(HISTORY, history)
    print(result["updatedAt"], history[result["date"]],
          "링크", len(result["links"]["items"]), "퀴즈 앱", len(result["quiz"]["items"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main("--quiz-only" in sys.argv[1:])
