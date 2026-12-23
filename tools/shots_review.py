"""سكرين شوتس لشاشة المراجعة عبر CDP — بتشغّل التطبيق على بورت 8798."""
import json
import sys
import time

sys.path.insert(0, "/workspace/technotech-studio/tools")
from cdp import Chrome  # noqa: E402

B = "http://127.0.0.1:8798"
VID = "20261223-151325-a1ea"
POST = "cap-20261223-141948-114b"

c = Chrome()
try:
    c.goto(B + "/?nointro=1&nover=1", 3.5)
    print("dashboard loaded:", c.js("document.querySelectorAll('[data-review]').length"), "review buttons")
    c.shot("/tmp/s1_dash.png")

    # 1) مراجعة فيديو من الداشبورد (كليك حقيقي على الزرار)
    print("click review:", c.click('[data-review="%s"]' % VID))
    time.sleep(3.0)
    print("sheet open:", c.js("!document.querySelector('#rvsheet').classList.contains('hidden')"))
    print("video src:", c.js("(document.querySelector('#rvvid')||{}).currentSrc || 'none'"))
    print("cards:", c.js("document.querySelectorAll('.rvcards img').length"))
    print("approve btn:", c.js("!!document.querySelector('#rvapprove')"))
    c.shot("/tmp/s2_review_video.png")
    print("scroll:", c.js("(()=>{const s=document.querySelector('#rvsheet'); s.scrollTop=s.scrollHeight; return s.scrollTop})()"))
    time.sleep(0.8)
    c.shot("/tmp/s3_review_bottom.png")

    # 2) موافقة من الشاشة → المفروض تدخل طابور النشر
    print("click approve:", c.click("#rvapprove"))
    time.sleep(2.5)
    print("sheet closed:", c.js("document.querySelector('#rvsheet').classList.contains('hidden')"))
    print("queue via js:", c.js("fetch('/api/queue').then(r=>r.json()).then(d=>JSON.stringify(d.counts))"))
    c.shot("/tmp/s4_approved_toast.png")
    c.js("goTab('review')")
    time.sleep(2.0)
    c.js("window.scrollTo(0,0)")
    time.sleep(0.6)
    c.shot("/tmp/s4_queue.png")
    print("queue dom:", c.js("document.querySelector('#queuebox').innerText.slice(0,200)"))

    # 3) مراجعة بوست (كابشن بس) من تاب الترندات
    c.js("closeReview(); goTab('trends')")
    time.sleep(2.5)
    c.js("window.scrollTo(0,0)")
    print("recent list:", c.js("document.querySelectorAll('#recentreviews [data-review]').length"), "buttons")
    c.shot("/tmp/s5_trends.png")
    print("recent titles:", c.js("[...document.querySelectorAll('#recentreviews .trend b')].map(x=>x.textContent).join(' | ')"))
    print("click post review:", c.click('#recentreviews [data-review="%s"]' % POST))
    time.sleep(2.5)
    print("post sheet:", c.js("document.querySelector('#rvcard').innerText.slice(0,120)"))
    c.shot("/tmp/s6_review_post.png")

    # 4) مراجعة بوست صفحة (draft) من تاب صفحتي
    c.js("closeReview(); goTab('page'); window.scrollTo(0,0)")
    time.sleep(1.2)
    print("click posttrend:", c.click("#posttrend"))
    time.sleep(4.0)
    print("draft sheet:", c.js("document.querySelector('#rvcard').innerText.slice(0,140)"))
    c.shot("/tmp/s7_review_draft.png")
finally:
    c.close()
print("done")
