"""The forms and lists of app.js in a real browser: what a second tap, a lost
answer or a page left early must not do. Needs Playwright with Chromium, as
tests/test_outbox_browser.py."""

from __future__ import annotations

import httpx
import pytest

from .test_app import H
from .test_outbox_browser import api, browser, outbox, page, sent, server  # noqa: F401  (fixtures)
from .test_shopping import add, items


@pytest.fixture(autouse=True)
def no_products(api):  # noqa: F811
    for p in products(api):
        api.delete(f"/api/products/{p['id']}")


def products(c: httpx.Client) -> list[dict]:
    return c.get("/api/products?verdict=all").json()["products"]


def product(c: httpx.Client, name: str = "Rye bread", **kw) -> dict:
    r = c.post("/api/products", json={"name": name} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def rating(c: httpx.Client, product_id: int, **kw) -> dict:
    r = c.post(f"/api/products/{product_id}/ratings", json={"buy_again": True} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def visit(page, hash_: str, view: str) -> None:  # noqa: F811
    page.evaluate("(hash) => { location.hash = hash; }", hash_)
    page.wait_for_selector(view)


def slow(page, part: str, ms: int = 500) -> None:  # noqa: F811
    """Answers to requests whose address holds `part` arrive late."""
    page.evaluate("""([part, ms]) => {
        const real = window.fetch;
        window.fetch = async (url, options) => {
            const res = await real(url, options);
            if (String(url).includes(part)) await new Promise((r) => setTimeout(r, ms));
            return res;
        };
    }""", [part, ms])


@pytest.mark.parametrize("answer", ["", "<html>Welcome to our Wi-Fi</html>"])
def test_an_answer_that_is_none_leaves_the_job_waiting(page, api, answer):  # noqa: F811
    page.route("**/api/products", lambda route: route.fulfill(status=200, body=answer))
    assert page.evaluate("""() => submitJob(newJob("Tea", [
        { ref: "product", method: "POST", path: "/api/products", body: { name: "Tea", client_id: uid() }, list: state.listId },
        { ref: "rating", method: "POST", path: "/api/products/{product}/ratings", body: { buy_again: true, client_id: uid() } },
    ]))""") == "queued"
    page.unroute("**/api/products")
    assert sent(page) == []
    assert [(p["name"], p["rating_count"]) for p in products(api)] == [("Tea", 1)]


def test_a_new_list_is_not_sent_again_after_a_lost_answer(page, api):  # noqa: F811
    def lose_answer(route, request):
        if request.method != "POST":
            return route.continue_()
        route.fetch()
        route.abort()

    visit(page, "#/manage", "#view-manage")
    page.route("**/api/lists", lose_answer)
    page.fill("#new-list-form [name=name]", "Lost and found")
    page.click("#new-list-form [type=submit]")
    page.wait_for_selector("#m-message.is-error")
    lists = [x for x in api.get("/api/lists").json()["lists"] if x["name"] == "Lost and found"]
    for x in lists:
        api.request("DELETE", f"/api/lists/{x['id']}", json={"confirm_name": x["name"]})
    assert len(lists) == 1


TWICE = "(form) => { form.requestSubmit(); form.requestSubmit(); }"


def test_a_second_tap_on_save_is_no_second_record(page, api):  # noqa: F811
    p = product(api)
    slow(page, f"/api/products/{p['id']}", 300)

    visit(page, f"#/product/{p['id']}/rate", "#view-rate")
    page.check("#rate-form [name=buy_again][value='1']", force=True)
    page.eval_on_selector("#rate-form", TWICE)
    page.wait_for_function("(hash) => location.hash === hash", arg=f"#/product/{p['id']}")
    # Saved, but the form shows until the product page is loaded.
    page.eval_on_selector("#rate-form", TWICE)
    page.wait_for_selector("#view-product")

    visit(page, f"#/product/{p['id']}/price", "#view-price")
    page.fill("#price-form [name=price]", "2.49")
    page.eval_on_selector("#price-form", TWICE)
    page.wait_for_selector("#view-product")

    visit(page, "#/new", "#view-product-form")
    page.fill("#product-form [name=name]", "Oat milk")
    page.eval_on_selector("#product-form", TWICE)
    page.wait_for_selector("#view-rate")

    visit(page, "#/shop", "#view-shop")
    page.fill("#shop-add [name=q]", "Candles")
    page.eval_on_selector("#shop-add", TWICE)
    page.wait_for_selector("#shop-open .shop-item")
    page.evaluate("async () => { await new Promise((r) => setTimeout(r, 300)); await shopChain; }")

    saved = api.get(f"/api/products/{p['id']}").json()
    assert (len(saved["ratings"]), len(saved["prices"])) == (1, 1)
    assert sorted(x["name"] for x in products(api)) == ["Oat milk", "Rye bread"]
    assert [i["name"] for i in items(api)] == ["Candles"]


def test_a_refused_form_can_be_saved_again(page, api):  # noqa: F811
    p = product(api)
    visit(page, f"#/product/{p['id']}/price", "#view-price")
    page.fill("#price-form [name=price]", "2.49")
    page.fill("#price-form [name=quantity]", "500")
    page.click("#price-form [type=submit]")
    page.wait_for_selector("#pr-message.is-error")
    page.fill("#price-form [name=unit]", "g")
    page.click("#price-form [type=submit]")
    page.wait_for_selector("#view-product")
    assert len(api.get(f"/api/products/{p['id']}").json()["prices"]) == 1


@pytest.mark.parametrize("event", ["window.dispatchEvent(new Event('online'))",
                                   "document.dispatchEvent(new Event('visibilitychange'))"])
def test_back_online_keeps_an_open_form(page, api, event):  # noqa: F811
    # Only the server is away: the browser itself never goes offline.
    page.route("**/api/**", lambda route: route.abort())
    page.reload()
    page.wait_for_function("() => state.offline")
    visit(page, "#/new", "#view-product-form")
    page.fill("#product-form [name=name]", "Oat milk")
    page.unroute("**/api/**")
    page.evaluate(event)
    page.wait_for_function("() => !state.offline && document.querySelector('#offline-bar').hidden")
    page.wait_for_timeout(300)
    assert page.input_value("#product-form [name=name]") == "Oat milk"
    page.click("#product-form [type=submit]")
    page.wait_for_selector("#view-rate")
    assert [p["name"] for p in products(api)] == ["Oat milk"]


def test_back_online_keeps_a_barcode_being_typed(page, api):  # noqa: F811
    page.route("**/api/**", lambda route: route.abort())
    page.reload()
    page.wait_for_function("() => state.offline")
    visit(page, "#/scan", "#view-scan")
    page.click("#manual summary")
    page.keyboard.type("40063813")
    page.unroute("**/api/**")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function("() => !state.offline && document.querySelector('#offline-bar').hidden")
    page.wait_for_timeout(300)
    assert page.input_value("#manual-form [name=barcode]") == "40063813"
    assert page.evaluate("document.activeElement.name") == "barcode"


def test_back_online_loads_a_page_that_failed_after_the_barcode_field(page, api):  # noqa: F811
    page.route("**/api/**", lambda route: route.abort())
    page.reload()
    page.wait_for_function("() => state.offline")
    visit(page, "#/scan", "#view-scan")
    page.click("#manual summary")
    page.evaluate("location.hash = '#/manage'")
    page.wait_for_function("() => document.querySelector('#scan-message').textContent")
    page.unroute("**/api/**")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_selector("#view-manage")


def test_back_online_loads_the_page_afresh(page, api):  # noqa: F811
    page.route("**/api/**", lambda route: route.abort())
    page.reload()
    page.wait_for_function("() => state.offline")
    add(api, text="Candles")
    page.unroute("**/api/**")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_selector("#shop-open .shop-item")


@pytest.fixture
def second_list(api):  # noqa: F811
    lid = api.post("/api/lists", json={"name": "Second"}).json()["id"]
    yield lid
    api.request("DELETE", f"/api/lists/{lid}", json={"confirm_name": "Second"})


def test_to_the_shopping_list_of_the_products_own_list(page, api, second_list):  # noqa: F811
    p = product(api)
    page.evaluate("(id) => loadLists().then(() => setList(id))", second_list)
    visit(page, f"#/product/{p['id']}", "#view-product")
    page.wait_for_function("() => state.product.ratings")
    page.click("#p-shop")
    page.wait_for_function("() => /is on the shopping list/.test(document.querySelector('#p-message').textContent)")
    assert [i["product_id"] for i in items(api)] == [p["id"]]


def test_to_the_shopping_list_says_when_it_failed(page, api):  # noqa: F811
    p = product(api)
    visit(page, f"#/product/{p['id']}", "#view-product")
    page.wait_for_function("() => state.product.ratings")
    page.route("**/api/shopping", lambda route: route.fulfill(status=409, json={"detail": "the list is full"}))
    page.click("#p-shop")
    page.wait_for_selector("#p-message.is-error")
    page.unroute("**/api/shopping")
    page.context.set_offline(True)
    page.click("#p-shop")
    page.wait_for_function("() => /Saved on this phone/.test(document.querySelector('#p-message').textContent)")
    page.context.set_offline(False)
    assert sent(page) == []
    assert [i["product_id"] for i in items(api)] == [p["id"]]


def test_rating_a_product_that_another_tab_sent(page, api):  # noqa: F811
    other = page.context.new_page()
    other.goto("/#/shop")
    other.wait_for_function("() => state.user && state.listId")
    visit(page, "#/new", "#view-product-form")
    page.context.set_offline(True)
    page.fill("#product-form [name=name]", "Oat milk")
    page.click("#product-form [type=submit]")
    page.wait_for_selector("#view-rate")
    page.context.set_offline(False)
    assert sent(other) == []
    assert page.evaluate("location.hash").startswith("#/pending/")
    page.check("#rate-form [name=buy_again][value='1']", force=True)
    page.click("#rate-form [type=submit]")
    page.wait_for_selector("#view-product")
    assert [(p["name"], p["rating_count"]) for p in products(api)] == [("Oat milk", 1)]
    other.close()


def open_edit(page, name: str) -> None:  # noqa: F811
    page.locator(".shop-item", has_text=name).locator(".edit").click()


def test_an_open_edit_form_stays_through_an_update(page, api):  # noqa: F811
    first = add(api, text="Bread").json()
    page.evaluate("loadShop()")
    open_edit(page, "Bread")
    page.fill(".shop-edit [name=quantity]", "3x")
    add(api, text="Milk")
    page.evaluate("loadShop()")
    page.wait_for_function("() => document.querySelectorAll('.shop-item').length === 2")
    assert page.input_value(".shop-edit [name=quantity]") == "3x"
    assert page.evaluate("document.activeElement.name") == "quantity"
    page.click(".shop-edit [type=submit]")
    page.evaluate("shopChain")
    assert next(i for i in items(api) if i["id"] == first["id"])["quantity"] == "3x"
    # Removed by another phone while its form is open: updates go on.
    open_edit(page, "Bread")
    api.delete(f"/api/shopping/{first['id']}")
    page.evaluate("loadShop()")
    page.wait_for_function("() => document.querySelectorAll('.shop-item').length === 1 && shop.editing === null")
    assert page.locator(".shop-edit").count() == 0


def test_the_order_is_saved_with_an_edit_form_open(page, api):  # noqa: F811
    for name in ("Bread", "Milk", "Salt"):
        add(api, text=name)
    page.evaluate("loadShop()")
    page.wait_for_function("() => document.querySelectorAll('.shop-item').length === 3")
    open_edit(page, "Bread")
    start = page.locator(".shop-item", has_text="Salt").locator(".handle").bounding_box()
    page.mouse.move(start["x"] + 5, start["y"] + 5)
    page.mouse.down()
    page.mouse.move(start["x"] + 5, page.locator(".shop-item", has_text="Bread").bounding_box()["y"] + 2, steps=5)
    page.mouse.up()
    page.evaluate("shopChain")
    assert page.locator("#shop-message").text_content() == ""
    ordered = sorted(items(api), key=lambda i: i["position"])
    assert [i["name"] for i in ordered] == ["Salt", "Bread", "Milk"]


def test_add_many_takes_the_same_product_in_a_second_list(page, api, second_list):  # noqa: F811
    first = page.evaluate("state.listId")
    visit(page, "#/scan", "#view-scan")
    page.evaluate("document.querySelector('#bulk-on').checked = true")
    for lid in (first, second_list):
        page.evaluate("(id) => loadLists().then(() => setList(id))", lid)
        page.evaluate("bulkScanned('4000000000018')")
        page.click("#bulk-ok")
        page.evaluate("bulkChain")
        found = api.get("/api/products?verdict=all", headers={"X-Buybutler-List": str(lid)}).json()["products"]
        assert [p["barcode"] for p in found] == ["4000000000018"]
    page.evaluate("bulkScanned('4000000000018')")
    assert page.evaluate("bulk.pending") is None


def test_the_copy_on_the_phone_follows_a_change(page, api):  # noqa: F811
    p = product(api, barcode="4000000000025")
    rating(api, p["id"])
    page.evaluate("Known.refresh(true)")
    assert page.evaluate("Known.byBarcode('4000000000025')")["name"] == "Rye bread"
    visit(page, f"#/product/{p['id']}/edit", "#view-product-form")
    page.fill("#product-form [name=name]", "Roggenbrot")
    page.click("#product-form [type=submit]")
    page.wait_for_selector("#view-product")
    page.wait_for_function("() => state.product.ratings && Known.copy.products[0].name === 'Roggenbrot'", timeout=5000)
    page.once("dialog", lambda d: d.accept())
    page.click("#p-delete")
    page.wait_for_selector("#view-lists")
    page.wait_for_function("() => Known.copy.products.length === 0", timeout=5000)


@pytest.mark.parametrize("waiting_for", ["access", "picture"])
def test_the_camera_stops_when_the_page_was_left_meanwhile(page, waiting_for):  # noqa: F811
    page.evaluate("""(waitingFor) => {
        const stream = document.createElement("canvas").captureStream();
        window.track = stream.getTracks()[0];
        window.asked = new Promise((resolve) => { window.answer = resolve; });
        navigator.mediaDevices.getUserMedia = async () => {
            if (waitingFor === "access") await window.asked;
            return stream;
        };
        const video = document.querySelector("#shop-video");
        video.play = () => (waitingFor === "picture" ? window.asked : Promise.resolve());
        window.starting = startCamera(SCANNERS.shop);
    }""", waiting_for)
    visit(page, "#/lists", "#view-lists")
    page.evaluate("async () => { window.answer(); await window.starting; }")
    assert page.evaluate("[camera, window.track.readyState]") == [None, "ended"]


def test_an_older_search_never_replaces_a_newer_one(page, api):  # noqa: F811
    product(api, "Rye bread")
    product(api, "Oat milk")
    visit(page, "#/lists?verdict=all", "#view-lists")
    page.wait_for_function("() => document.querySelectorAll('#l-items li').length === 2")
    slow(page, "q=r&")
    page.evaluate("""async () => {
        const { q } = document.querySelector("#filter-form");
        q.value = "r";
        const older = loadList();
        q.value = "oat";
        await Promise.all([older, loadList()]);
    }""")
    assert page.locator("#l-items .name").all_text_contents() == ["Oat milk"]


def test_an_older_shopping_list_never_replaces_a_newer_one(page, api):  # noqa: F811
    slow(page, "store=Old")
    page.evaluate("localStorage.setItem(STORE_KEY, 'Old')")
    page.evaluate("() => { window.older = loadShop(); }")
    page.wait_for_timeout(150)
    add(api, text="Candles")
    page.evaluate("async () => { localStorage.setItem(STORE_KEY, ''); await loadShop(); await window.older; }")
    assert [i["name"] for i in page.evaluate("shop.data.items")] == ["Candles"]


@pytest.mark.parametrize("left", ["product/{id}/rate", "product/{id}/price", "product/{id}/edit", "product/{id}",
                                  "manage", "manage/{list}"])
def test_a_page_left_while_loading_does_not_come_up(page, api, left):  # noqa: F811
    p = product(api)
    slow(page, "/api/lists" if left.startswith("manage") else f"/api/products/{p['id']}")
    left = left.format(id=p["id"], list=page.evaluate("state.listId"))
    page.evaluate("(hash) => { location.hash = hash; }", f"#/{left}")
    page.wait_for_timeout(100)
    visit(page, "#/account", "#view-account")
    page.wait_for_timeout(1500)
    assert page.evaluate("[...document.querySelectorAll('.view')].filter((v) => !v.hidden).map((v) => v.id)") == ["view-account"]


def test_a_picture_shows_when_the_browsers_storage_is_full(browser, api):  # noqa: F811
    worker = api.get("/sw.js").text
    blank = browser.new_page()
    assert blank.evaluate("""async (worker) => {
        const self = { addEventListener() {}, location };
        const caches = { open: async () => ({
            match: async () => undefined,
            put: async () => { throw new DOMException("full", "QuotaExceededError"); },
        }) };
        const picture = new Function("self", "caches", "fetch", `${worker}; return picture;`)(
            self, caches, async () => new Response("jpeg"));
        return (await picture("/images/products/x.jpg")).text();
    }""", worker) == "jpeg"
    blank.close()


def test_the_barcode_field_opens_with_a_tap(page, api):  # noqa: F811
    field = page.locator("#manual-form [name=barcode]")
    visit(page, "#/scan", "#view-scan")
    assert not field.is_visible()
    page.click("#manual summary")
    assert field.is_visible()
    assert page.evaluate("document.activeElement.name") == "barcode"
    # Closed again on the next visit, and with a second tap.
    visit(page, "#/shop", "#view-shop")
    visit(page, "#/scan", "#view-scan")
    assert not field.is_visible()
    page.click("#manual summary")
    page.click("#manual summary")
    assert not field.is_visible()
    known = product(api, name="Oat milk", barcode="4006381333931")
    page.click("#manual summary")
    field.fill("4006381333931")
    field.press("Enter")
    page.wait_for_selector("#view-product")
    assert page.evaluate("location.hash") == f"#/product/{known['id']}"
