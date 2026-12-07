"""Playwright UI 테스트 — 실제 브라우저(Chromium)로 To-Do 화면을 조작한다.

    pytest ui-tests --html=ui_report/report.html --self-contained-html            # 개인 서버(기본값)
    pytest ui-tests --base-url http://127.0.0.1:8000 --headed --slowmo 300         # 로컬, 화면 보면서

실제 서버 데이터를 쓰므로 이번 실행에서 만든 항목에만 고유 접두어를 붙이고, 테스트마다 지운다.
"""
import re
import uuid

import pytest
from playwright.sync_api import Locator, Page, expect

PREFIX = f"ui-{uuid.uuid4().hex[:6]}"


@pytest.fixture
def todo_page(page: Page):
    page.goto("/")
    expect(page.locator("#count")).not_to_be_empty()         # 첫 목록 로딩 완료
    yield page
    for todo in page.request.get("/todos", params={"q": PREFIX}).json():
        page.request.delete(f"/todos/{todo['id']}")


def add(page: Page, title, description="", due="", priority="medium"):
    page.fill("#title", title)
    if description or due or priority != "medium":
        page.locator("#options-toggle").click()
        page.fill("#description", description)
        page.fill("#due", due)
        page.select_option("#priority", priority)
    page.get_by_role("button", name="추가").click()
    row = item(page, title)
    expect(row).to_be_visible()
    return row


def choose_action(row: Locator, label: str):
    if not row.locator("details").evaluate("details => details.open"):
        row.locator("summary").click()
    row.get_by_role("button", name=label, exact=True).click()


def item(page: Page, title):
    return page.locator("#todo-list li", has_text=title)


# ---------- 화면 기본 ----------

def test_initial_screen(todo_page: Page, shot):
    expect(todo_page).to_have_title("To-Do List")
    expect(todo_page.get_by_role("heading", level=1)).to_have_text("To-Do")
    expect(todo_page.locator("#title")).to_be_visible()
    expect(todo_page.locator("#agenda")).to_be_hidden()
    expect(todo_page.locator("#task-options")).to_be_hidden()
    expect(todo_page.locator("#priority")).to_have_value("medium")           # 우선순위 기본값 = 보통
    expect(todo_page.locator("#sort")).to_have_value("created")
    expect(todo_page.get_by_placeholder("제목 또는 #태그 검색")).to_be_visible()
    expect(todo_page.locator("#todo-form button[type=submit]")).to_be_disabled()   # 제목이 비어 있으면 비활성
    expect(todo_page.locator("#filters button[aria-pressed=true]")).to_have_text("전체")
    shot("첫화면")


def test_mobile_layout_has_no_horizontal_scroll(todo_page: Page, shot):
    todo_page.set_viewport_size({"width": 375, "height": 812})
    add(todo_page, f"{PREFIX} 모바일에서도 긴 제목이 화면 밖으로 넘치지 않는지 확인하는 항목입니다", "설명")
    overflow = todo_page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0
    shot("모바일")


def test_eight_short_tasks_fit_first_mobile_screen(todo_page: Page):
    page = todo_page
    page.set_viewport_size({"width": 390, "height": 700})
    # Fix the list size independently of any other records on the server.
    rows = [dict(id=i, title=f"할 일 {i}", due_date=None, completed=i > 5,
                 priority="medium", tags=[], description="") for i in range(1, 9)]
    page.route("**/todos?sort=created", lambda route: route.fulfill(json=rows))
    page.reload()
    tasks = page.locator("#todo-list li")
    expect(tasks).to_have_count(8)
    for selector in ["h1", "#stat-meter", "#title", "#search", "#filters", "#todo-list li:last-child"]:
        expect(page.locator(selector)).to_be_in_viewport(ratio=1)


# ---------- 추가 ----------

def test_add_todo(todo_page: Page, shot):
    row = add(todo_page, f"{PREFIX} 보고서 작성", "5주차 과제", "2099-10-06")
    expect(row.get_by_text("5주차 과제")).to_be_hidden()
    row.locator("summary").click()
    expect(row.get_by_text("5주차 과제")).to_be_visible()
    expect(row.locator("time")).to_have_attribute("datetime", "2099-10-06")
    expect(row).to_contain_text("2099-10-06 마감")
    expect(todo_page.locator("#title")).to_have_value("")                    # 입력칸 초기화
    expect(todo_page.locator("#todo-form button[type=submit]")).to_be_disabled()
    shot("추가완료")


def test_add_button_disabled_without_title(todo_page: Page, shot):
    expect(todo_page.locator("#description")).to_be_hidden()
    todo_page.locator("#options-toggle").click()
    todo_page.fill("#description", "제목 없이 설명만")
    expect(todo_page.locator("#todo-form button[type=submit]")).to_be_disabled()
    todo_page.fill("#title", "   ")                                          # 공백만 입력
    expect(todo_page.locator("#todo-form button[type=submit]")).to_be_disabled()
    todo_page.fill("#title", f"{PREFIX} 제목")
    expect(todo_page.get_by_role("button", name="추가")).to_be_enabled()
    shot("버튼활성화")


def test_duplicate_todo_preserves_details_and_resets_completion(todo_page: Page, shot):
    title = f"{PREFIX} " + "가" * (99 - len(PREFIX))
    original = todo_page.request.post("/todos", data={
        "title": title,
        "description": "매주 반복하는 작업",
        "due_date": "2099-11-17",
        "priority": "high",
        "tags": ["과제"],
        "completed": True,
    }).json()
    todo_page.reload()
    choose_action(item(todo_page, title), "복제")

    duplicate_title = title[:95] + " (복사)"
    row = item(todo_page, duplicate_title)
    row.locator("summary").click()
    expect(row.get_by_text("매주 반복하는 작업")).to_be_visible()
    expect(row).to_contain_text("2099-11-17")
    expect(row).to_contain_text("높음")
    expect(row.get_by_role("button", name="#과제")).to_be_visible()
    expect(row.get_by_role("checkbox")).not_to_be_checked()
    expect(item(todo_page, title).get_by_role("checkbox")).to_be_checked()

    items = todo_page.request.get("/todos", params={"q": duplicate_title}).json()
    assert len(items) == 1
    assert items[0]["id"] != original["id"]
    shot("할일복제")


def test_overdue_label(todo_page: Page, shot):
    row = add(todo_page, f"{PREFIX} 지난 마감", due="2020-01-01")
    expect(row.locator(".due")).to_have_text("2020-01-01 기한 지남")
    expect(row.locator(".due")).to_have_class(re.compile("overdue"))
    shot("기한지남")


# ---------- 검색 (v4.0.0) ----------

def test_search_filters_by_title_and_shows_count(todo_page: Page, shot):
    add(todo_page, f"{PREFIX} 장보기")
    add(todo_page, f"{PREFIX} DevOps 과제 제출")
    add(todo_page, f"{PREFIX} devops 발표 준비")

    todo_page.fill("#search", f"{PREFIX} DEVOPS")                            # 대소문자 무시
    expect(todo_page.locator("#todo-list li")).to_have_count(2)
    expect(item(todo_page, f"{PREFIX} 장보기")).to_have_count(0)
    expect(todo_page.locator("#count")).to_have_text(re.compile(r"^검색 결과 2개 · 전체 \d+개$"))
    expect(todo_page.locator("#todo-list mark").first).to_have_text(re.compile(f"{PREFIX} devops", re.I))
    shot("검색결과")

    todo_page.fill("#search", "")                                            # 검색어 지우면 원래대로
    expect(todo_page.locator("#count")).to_have_text(re.compile(r"^전체 \d+개$"))
    expect(item(todo_page, f"{PREFIX} 장보기")).to_be_visible()


def test_search_no_result_message(todo_page: Page, shot):
    todo_page.fill("#search", f"{PREFIX}-없는검색어")
    expect(todo_page.locator("#todo-list li")).to_have_count(0)
    expect(todo_page.locator("#empty")).to_be_visible()
    expect(todo_page.locator("#empty")).to_contain_text("검색 결과가 없습니다")
    expect(todo_page.locator("#count")).to_have_text(re.compile(r"^검색 결과 0개"))
    shot("검색결과없음")


def test_search_combined_with_filter(todo_page: Page, shot):
    todo_page.set_viewport_size({"width": 390, "height": 844})
    add(todo_page, f"{PREFIX} 필터A")
    done = add(todo_page, f"{PREFIX} 필터B")
    done.get_by_role("checkbox").check()
    expect(done.locator(".title")).to_have_class(re.compile("done"))

    todo_page.fill("#search", f"{PREFIX} 필터")
    todo_page.get_by_role("button", name="완료", exact=True).click()
    expect(todo_page.locator("#todo-list li")).to_have_count(1)
    expect(item(todo_page, f"{PREFIX} 필터B")).to_be_visible()
    shot("검색+완료필터")


# ---------- 우선순위 (v5.0.0) ----------

def test_add_with_priority_shows_badge(todo_page: Page, shot):
    row = add(todo_page, f"{PREFIX} 급한 일", priority="high")
    expect(row.locator(".badge")).to_be_hidden()
    row.locator("summary").click()
    expect(row.locator(".badge")).to_be_visible()
    expect(row.locator(".badge")).to_have_text("높음")
    expect(row.locator(".badge")).to_have_class(re.compile("high"))
    expect(todo_page.locator("#priority")).to_have_value("medium")           # 추가 후 기본값으로 돌아감
    shot("우선순위배지")


def test_sort_by_priority(todo_page: Page, shot):
    add(todo_page, f"{PREFIX} 정렬 낮음", priority="low")
    add(todo_page, f"{PREFIX} 정렬 보통")
    add(todo_page, f"{PREFIX} 정렬 높음", priority="high")
    todo_page.fill("#search", f"{PREFIX} 정렬")
    titles = todo_page.locator("#todo-list li .title")
    expect(titles).to_have_text([f"{PREFIX} 정렬 낮음", f"{PREFIX} 정렬 보통", f"{PREFIX} 정렬 높음"])   # 등록순

    todo_page.locator(".preferences > summary").click()
    todo_page.select_option("#sort", "priority")
    expect(titles).to_have_text([f"{PREFIX} 정렬 높음", f"{PREFIX} 정렬 보통", f"{PREFIX} 정렬 낮음"])
    shot("우선순위정렬")


def test_edit_priority(todo_page: Page):
    row = add(todo_page, f"{PREFIX} 우선순위 변경")
    choose_action(row, "편집")
    expect(todo_page.locator("#edit-priority")).to_have_value("medium")
    todo_page.select_option("#edit-priority", "low")
    todo_page.locator("#edit-dialog").get_by_role("button", name="저장").click()
    expect(item(todo_page, f"{PREFIX} 우선순위 변경").locator(".badge")).to_have_text("낮음")


# ---------- 완료 / 필터 ----------

def test_complete_and_filter(todo_page: Page, shot):
    todo_page.set_viewport_size({"width": 390, "height": 844})
    row = add(todo_page, f"{PREFIX} 완료할 일")
    row.get_by_role("checkbox").check()
    expect(row.locator(".title")).to_have_class(re.compile("done"))

    todo_page.locator("#filters").get_by_role("button", name="미완료").click()
    expect(item(todo_page, f"{PREFIX} 완료할 일")).to_have_count(0)
    todo_page.get_by_role("button", name="완료", exact=True).click()
    expect(item(todo_page, f"{PREFIX} 완료할 일")).to_be_visible()
    expect(todo_page.locator("#filters button[aria-pressed=true]")).to_have_text("완료")
    shot("완료필터")


# ---------- 편집 ----------

def test_edit_todo_with_sheet(todo_page: Page, shot):
    row = add(todo_page, f"{PREFIX} 수정 전", "원래 설명")
    choose_action(row, "편집")
    dialog = todo_page.locator("#edit-dialog")
    expect(dialog).to_be_visible()
    expect(todo_page.locator("#edit-title")).to_have_value(f"{PREFIX} 수정 전")
    todo_page.fill("#edit-title", f"{PREFIX} 수정 후")
    todo_page.fill("#edit-description", "바뀐 설명")
    shot("편집시트")

    dialog.get_by_role("button", name="저장").click()
    expect(dialog).to_be_hidden()
    expect(item(todo_page, f"{PREFIX} 수정 후")).to_contain_text("바뀐 설명")
    expect(item(todo_page, f"{PREFIX} 수정 전")).to_have_count(0)
    shot("편집완료")


def test_edit_cancel_keeps_original(todo_page: Page):
    row = add(todo_page, f"{PREFIX} 취소 테스트")
    choose_action(row, "편집")
    todo_page.fill("#edit-title", "바뀌면 안 됨")
    todo_page.get_by_role("button", name="취소").click()
    expect(todo_page.locator("#edit-dialog")).to_be_hidden()
    expect(item(todo_page, f"{PREFIX} 취소 테스트")).to_be_visible()


# ---------- 삭제 ----------

def test_delete_confirm_and_dismiss(todo_page: Page, shot):
    row = add(todo_page, f"{PREFIX} 삭제할 일")

    todo_page.once("dialog", lambda d: d.dismiss())                         # 확인창에서 취소
    choose_action(row, "삭제")
    expect(row).to_be_visible()

    todo_page.once("dialog", lambda d: d.accept())                          # 확인창에서 확인
    choose_action(row, "삭제")
    expect(item(todo_page, f"{PREFIX} 삭제할 일")).to_have_count(0)
    shot("삭제완료")


def test_week_schedule_crosses_year_and_filters_unfinished(todo_page: Page):
    page = todo_page
    page.clock.set_fixed_time("2027-01-01T12:00:00Z")
    title = f"{PREFIX} 연말 정리"
    existing = sum(not todo["completed"] and todo["due_date"] == "2026-12-31"
                   for todo in page.request.get("/todos").json())
    for suffix, completed, due in [(" 진행", False, "2026-12-31"), (" 완료", True, "2026-12-31"), (" 새해", False, "2027-01-01")]:
        page.request.post("/todos", data={"title": title + suffix, "completed": completed, "due_date": due})
    page.reload()
    page.locator("#week-view").click()
    days = page.locator("#week-days .day")
    expect(days).to_have_count(7)
    expect(days.first).to_have_attribute("data-date", "2026-12-28")
    expect(days.last).to_have_attribute("data-date", "2027-01-03")
    day = page.locator('[data-date="2026-12-31"]')
    expect(day).to_have_accessible_name(re.compile(f"미완료 {existing + 1}건$"))
    day.click()
    expect(page.locator("#scope")).to_be_visible()
    expect(item(page, title + " 진행")).to_be_visible()
    expect(item(page, title + " 완료")).to_have_count(0)
    expect(item(page, title + " 새해")).to_have_count(0)

    item(page, title + " 진행").get_by_role("checkbox").check()
    expect(item(page, title + " 진행")).to_have_count(0)
    page.locator("#week-view").click()
    expect(day).to_have_accessible_name(re.compile(f"미완료 {existing}건$"))
    page.locator("#list-view").click()
    page.locator("#scope").click()
    expect(item(page, title + " 완료")).to_be_visible()
    page.locator("#week-view").click()
    page.get_by_role("button", name="다음 주").click()
    expect(days.first).to_have_attribute("data-date", "2027-01-04")
    page.get_by_role("button", name="이전 주").click()
    expect(days.first).to_have_attribute("data-date", "2026-12-28")
    page.get_by_role("button", name="이전 주").click()
    page.get_by_role("button", name="이번 주").click()
    expect(days.first).to_have_attribute("data-date", "2026-12-28")


def test_today_and_priority_shortcuts_with_search_and_tags(todo_page: Page):
    page = todo_page
    page.clock.set_fixed_time("2027-01-05T12:00:00Z")
    title = f"{PREFIX} 바로가기"
    for name, priority, due, completed in [
        ("오늘", "high", "2027-01-05", False),
        ("내일", "high", "2027-01-06", False),
        ("보통", "medium", "2027-01-05", False),
        ("완료", "high", "2027-01-05", True),
    ]:
        page.request.post("/todos", data={"title": title + name, "priority": priority, "due_date": due,
                                          "completed": completed, "tags": ["바로가기"] if name == "오늘" else []})
    page.reload()
    page.fill("#search", title)
    page.locator(".preferences > summary").click()
    page.locator("[data-filter=today]").click()
    expect(page.locator("#todo-list li")).to_have_count(2)
    expect(item(page, title + "보통")).to_be_visible()
    page.locator("[data-filter=high]").click()
    expect(item(page, title + "내일")).to_be_visible()
    page.locator("#tags-toggle").click()
    page.locator("#tag-filters").get_by_role("button", name=re.compile("바로가기")).click()
    expect(page.locator("#todo-list li")).to_have_count(1)
    expect(item(page, title + "오늘")).to_be_visible()


def test_task_actions_keyboard_and_dismissal(todo_page: Page):
    row = add(todo_page, f"{PREFIX} 메뉴 확인")
    summary = row.locator("summary")
    expect(row.get_by_role("button", name="삭제")).to_be_hidden()
    summary.focus()
    summary.press("Enter")
    expect(row.get_by_role("button", name="편집")).to_be_visible()
    summary.press("Escape")
    expect(summary).to_be_focused()
    expect(row.get_by_role("button", name="편집")).to_be_hidden()
    summary.click()
    todo_page.locator("#search").click()
    expect(row.get_by_role("button", name="삭제")).to_be_hidden()


def test_laptop_groups_and_week_chart(todo_page: Page):
    page = todo_page
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.set_fixed_time("2026-12-09T12:00:00Z")
    title = f"{PREFIX} 보드"
    for name, due, done in [("지연", "2026-12-08", False), ("오늘", "2026-12-09", False),
                            ("예정", "2026-12-10", False), ("미지정", None, False),
                            ("완료", "2026-12-09", True)]:
        page.request.post("/todos", data={"title": title + name, "due_date": due, "completed": done,
                                          "tags": [PREFIX]})
    page.reload()
    page.keyboard.press("/")
    expect(page.locator("#search")).to_be_focused()
    page.keyboard.type("#" + PREFIX.upper())
    for lane, expected in [("now", ["지연", "오늘"]), ("next", ["예정", "미지정"]), ("done", ["완료"])]:
        rows = page.locator(f".lane.{lane} li")
        expect(rows.locator(".title")).to_have_text([title + name for name in expected])
        expect(rows.last).to_be_in_viewport(ratio=1)
    expect(page.locator("#filters")).to_be_hidden()
    bar = page.locator('#week-bars [aria-current="date"]')
    bar.click()
    expect(page.locator("#todo-list li .title")).to_have_text([title + "오늘"])
    bar.click()
    row = item(page, title + "지연")
    row.get_by_role("checkbox").check()
    expect(page.locator(".lane.done")).to_contain_text(title + "지연")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("#todo-list li")).to_have_count(5)


def test_quick_due_buttons_share_the_form_date(todo_page: Page):
    page = todo_page
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.set_fixed_time("2026-12-31T12:00:00Z")
    tomorrow = page.get_by_role("button", name="내일", exact=True)
    tomorrow.click()
    expect(page.locator("#due")).to_have_value("2027-01-01")
    tomorrow.click()
    expect(page.locator("#due")).to_have_value("")
    page.locator("#options-toggle").click()
    page.fill("#due", "2026-12-31")
    expect(page.get_by_role("button", name="오늘", exact=True)).to_have_attribute("aria-pressed", "true")
    tomorrow.click()
    title = f"{PREFIX} 새해 마감"
    page.fill("#title", title)
    page.locator("#title").press("Enter")
    expect(item(page, title).locator("time")).to_have_attribute("datetime", "2027-01-01")
    expect(tomorrow).to_have_attribute("aria-pressed", "false")
