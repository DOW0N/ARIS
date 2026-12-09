"""iOS 화면 구조 뽑기: 상품 목록 → 더보기 → 로그인 → 상품 상세 → 장바구니 화면을 차례로 저장.
사용: Appium과 시뮬레이터를 켠 뒤  python scripts/ios_dump.py [UDID]
결과: ios_dump/ 폴더에 화면별 .xml(구조)과 .png(사진)
"""
import os
import sys

from appium import webdriver
from appium.options.ios import XCUITestOptions
from appium.webdriver.common.appiumby import AppiumBy

UDID = sys.argv[1] if len(sys.argv) > 1 else "3F6F8BB4-1EF4-46DB-A102-FCFAD94CA5B9"
OUT = "ios_dump"
os.makedirs(OUT, exist_ok=True)

o = XCUITestOptions()
o.udid = UDID
o.bundle_id = "com.saucelabs.mydemo.app.ios"
o.no_reset = True
o.new_command_timeout = 300
o.set_capability("appium:wdaLaunchTimeout", 600000)
d = webdriver.Remote("http://127.0.0.1:4723", options=o)
d.implicitly_wait(5)


def save(name):
    open(f"{OUT}/{name}.xml", "w").write(d.page_source)
    d.get_screenshot_as_file(f"{OUT}/{name}.png")
    print("저장:", name)


def tap(how, what):
    d.find_element(how, what).click()


# 화면마다 실패해도 다음 화면은 계속 뽑는다
steps = [
    ("1_catalog", lambda: tap(AppiumBy.ACCESSIBILITY_ID, "Catalog-tab-item")),
    ("2_more", lambda: tap(AppiumBy.ACCESSIBILITY_ID, "More-tab-item")),
    ("3_login", lambda: tap(AppiumBy.IOS_PREDICATE, "label CONTAINS[c] 'log in' OR name CONTAINS[c] 'login'")),
    ("4_detail", lambda: (tap(AppiumBy.ACCESSIBILITY_ID, "Catalog-tab-item"),
                          tap(AppiumBy.ACCESSIBILITY_ID, "Product Image"))),
    ("5_cart", lambda: tap(AppiumBy.ACCESSIBILITY_ID, "Cart-tab-item")),
]
for name, action in steps:
    try:
        action()
        save(name)
    except Exception as e:
        print("건너뜀:", name, "-", str(e).splitlines()[0][:120])

d.quit()
print("완료: ~/ARIS/" + OUT)
