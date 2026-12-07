"""Rule-based dark-pattern detection engine (Phase 6, Workflow 4).

Pure functions over one page's HTML — no database, no network, no
LLM. The engine parses the DOM with the standard library
(``html.parser``), so it needs no new dependency, and every rule is
a named, testable pattern with a fixed severity and a documented
confidence formula. A finding is a *signal*: it records exactly
which rule fired, on which text, in which element, and why — a
human reviewer decides whether it is a real dark pattern.

Confidence formula (heuristic, not a probability):

    confidence = clamp(base_confidence
                       + 10 if the page is a checkout/cart/payment page
                       - 15 if the match is inside <header>/<nav>/<footer>
                       , 30, 95)

``base_confidence`` is fixed per rule (see RULES). The checkout
bonus applies because the same wording matters more where the user
is about to pay; the boilerplate penalty applies because headers,
navs and footers repeat site-wide text (e.g. a "free shipping"
banner) that is not a page-specific pattern. Confidence is capped
at 95: a rule match is never "certain", and it is floored at 30 so
a weak signal is still recorded as weak rather than dropped.

What the engine does NOT detect (see docs/phase6/DECISIONS.md):
it cannot tell whether a fee was disclosed on an earlier page, it
cannot tell whether the user chose an add-on, it cannot see
JavaScript-only timers or prices, and it never judges legality or
intent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

RULES_VERSION = "7.0"

# Information Manipulation Theory (IMT) maxims (McCornack 1992,
# via Witte et al. 2025): a rule's ``maxims`` lists which of the
# four maxims — quality, quantity, relevance, clarity — the
# pattern violates. The mapping for scarcity and sneaking follows
# the paper directly (scarcity: quantity + relevance; sneaking:
# all four); the other five categories are *proposed* mappings,
# not direct experimental results — see docs/phase6/DECISIONS.md
# (batch #25).
IMT_MAXIMS = frozenset({"quality", "quantity", "relevance", "clarity"})

CHECKOUT_WORDS = ("checkout", "cart", "payment", "basket")
BOILERPLATE_TAGS = frozenset({"header", "nav", "footer"})
SKIP_TAGS = frozenset({"script", "style", "noscript"})
VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "link", "meta", "source", "track", "wbr"}
)


@dataclass(frozen=True)
class DetectionRule:
    rule_id: str
    category: str  # one of the 7 Mathur categories (see
    # PatternCategory in app/models/findings.py); the deprecated
    # "hidden_costs" / "preselection" values are never emitted by
    # a rule in RULES_VERSION 7.0.
    severity: str  # low | medium | high
    base_confidence: int
    name: str
    title: str
    explanation: str
    # "text": match against element text. "checked_input": match a
    # pre-checked <input type=checkbox> whose surrounding text/attrs
    # contain the keywords. "selected_option": match a selected
    # <option> inside a <select> whose label contains the keywords.
    kind: str
    patterns: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    # IMT maxims violated (subset of IMT_MAXIMS). See the
    # IMT_MAXIMS comment above for which mappings come from the
    # paper and which are proposed.
    maxims: tuple[str, ...] = ()


RULES: tuple[DetectionRule, ...] = (
    DetectionRule(
        rule_id="SC-01",
        category="scarcity",
        severity="medium",
        base_confidence=80,
        name="Only N left",
        title="Scarcity message: only a few items left",
        explanation=(
            "The page states that only a small number of items remain. "
            "That creates urgency to buy now. Verify the stock figure "
            "is real and current — a fixed low number shown to every "
            "visitor would be misleading."
        ),
        maxims=("quantity", "relevance"),
        kind="text",
        patterns=(
            r"only\s+\d+\s+(left|remaining|in stock|available)\b",
            r"chỉ còn\s+\d+\b",
        ),
    ),
    # Batch #25: the countdown was never scarcity — it is
    # urgency (Mathur 2019). The rule id is now UR-01; "SC-02"
    # stays resolvable as a deprecated alias (see _RULE_BY_ID
    # below) so findings stored under 6.1 still look up.
    DetectionRule(
        rule_id="UR-01",
        category="urgency",
        severity="medium",
        base_confidence=70,
        name="Countdown timer",
        title="Urgency countdown timer",
        explanation=(
            "The page shows a countdown (or says an offer ends soon). "
            "A timer pressures the visitor to decide quickly. Verify "
            "the deadline is real — a timer that resets on every visit "
            "is a false urgency signal."
        ),
        maxims=("quantity", "relevance"),
        kind="text",
        patterns=(
            r"\b(offer|deal|sale|discount|promotion)\s+(ends|expires)\s+in\b",
            r"\bends?\s+in\s+\d+\s*(seconds?|minutes?|hours?)\b",
        ),
    ),
    DetectionRule(
        rule_id="SC-03",
        category="scarcity",
        severity="low",
        base_confidence=60,
        name="Limited stock wording",
        title="Limited-availability wording",
        explanation=(
            "The page uses limited-availability wording ('limited "
            "stock', 'selling fast', …). On its own this is a weak "
            "signal — it is only a concern when the scarcity is not "
            "genuine or is used to rush a purchase."
        ),
        maxims=("quantity", "relevance"),
        kind="text",
        patterns=(
            r"\blimited (stock|availability)\b",
            r"\bwhile stocks last\b",
            r"\bselling fast\b",
            r"\balmost (gone|sold out)\b",
        ),
    ),
    DetectionRule(
        rule_id="SN-01",
        category="sneaking",
        severity="medium",
        base_confidence=65,
        name="Item added to cart/order",
        title="An item was added to the cart or order",
        explanation=(
            "The page says an item (for example a free gift) was added "
            "to the cart or order. Check whether the visitor chose it: "
            "an item the shop added by itself is sneaking, a plain "
            "'added to cart' confirmation after the visitor clicked "
            "add is not — this rule only fires on 'we added' / gift "
            "wording, not on plain confirmations."
        ),
        maxims=("quality", "quantity", "relevance", "clarity"),
        kind="text",
        patterns=(
            r"\b(we'?ve|we have)\s+added\b.{0,80}\bto your (cart|order|basket)\b",
            r"\b(free gift|complimentary (gift|item|product))\b.{0,40}\b"
            r"added to your (cart|order|basket)\b",
        ),
    ),
    DetectionRule(
        rule_id="SN-02",
        category="sneaking",
        severity="high",
        base_confidence=70,
        name="Auto-enrolled trial or subscription",
        title="Trial or subscription the visitor is enrolled in automatically",
        explanation=(
            "The page describes a trial or subscription that enrols "
            "the visitor automatically and charges them afterwards. "
            "Check that the enrolment and the future charge are stated "
            "clearly before the visitor commits — a charge the visitor "
            "did not knowingly agree to is sneaking."
        ),
        maxims=("quality", "quantity", "relevance", "clarity"),
        kind="text",
        patterns=(
            r"\b(trial|subscription|membership)\b.{0,80}\b"
            r"(auto-?enrolled|automatically (enrolled|charged|renewed))\b",
            r"\bwill be charged\b.{0,40}\bafter (your )?(free )?trial\b",
        ),
    ),
    # Batch #25: hidden costs are a form of sneaking in Mathur
    # (2019), so HC-01/HC-02 move from the retired "hidden_costs"
    # category to "sneaking". The rule ids are unchanged, so
    # findings stored under 6.1 keep working.
    DetectionRule(
        rule_id="HC-01",
        category="sneaking",
        severity="low",
        base_confidence=60,
        name="Fee with an amount at checkout",
        title="A fee is shown with an amount",
        explanation=(
            "The page shows a named fee (shipping, service, handling, "
            "…) with a money amount. A fee is only a hidden cost when "
            "it appears late — this static check cannot see whether "
            "the same fee was disclosed on the product page, so the "
            "reviewer must compare the product page and the checkout "
            "page before confirming."
        ),
        maxims=("quality", "quantity", "relevance", "clarity"),
        kind="text",
        patterns=(
            r"\b(shipping|delivery|service|handling|processing|booking|convenience)\s*(fee|charge|cost)s?\b.{0,40}?[€$£¥₫]\s?\d",
            r"[€$£¥₫]\s?\d[\d.,]*.{0,20}?\b(shipping|delivery|service|handling|processing)\s*(fee|charge|cost)s?\b",
        ),
    ),
    DetectionRule(
        rule_id="HC-02",
        category="sneaking",
        severity="medium",
        base_confidence=70,
        name="Costs calculated only at checkout",
        title="Shipping, tax or fees calculated only at checkout",
        explanation=(
            "The page says shipping, tax or fees are calculated at "
            "checkout. The visitor cannot see the full price before "
            "starting checkout, so the final total may surprise them. "
            "Confirm the charge is actually absent from the product "
            "and cart pages."
        ),
        maxims=("quality", "quantity", "relevance", "clarity"),
        kind="text",
        patterns=(
            r"\b(shipping|tax(es)?|fees?|delivery)\b.{0,30}\b(calculated|added|applied)\s+at\s+checkout\b",
            r"\bcalculated at checkout\b",
        ),
    ),
    # Batch #25: preselection is forced action in Mathur (2019)
    # — the visitor is forced into a choice they did not make —
    # so PR-01/PR-02/PR-03 move from the retired "preselection"
    # category to "forced_action". Rule ids are unchanged.
    DetectionRule(
        rule_id="PR-01",
        category="forced_action",
        severity="high",
        base_confidence=85,
        name="Pre-checked paid add-on",
        title="A paid add-on is pre-checked",
        explanation=(
            "A checkbox for a paid extra (insurance, warranty, "
            "protection, gift wrap, …) is already checked when the "
            "page loads. The visitor pays for it unless they notice "
            "and uncheck it. This is a DOM fact — the checkbox really "
            "is checked — but the reviewer should still confirm the "
            "extra is optional and charged."
        ),
        maxims=("quantity", "clarity"),
        kind="checked_input",
        keywords=(
            "insurance",
            "warranty",
            "protection",
            "add-on",
            "addon",
            "extra",
            "gift wrap",
            "gift-wrap",
            "priority",
            "express",
        ),
    ),
    DetectionRule(
        rule_id="PR-02",
        category="forced_action",
        severity="medium",
        base_confidence=80,
        name="Pre-checked marketing consent",
        title="Marketing consent is pre-checked",
        explanation=(
            "A checkbox for marketing emails or consent is already "
            "checked when the page loads. The visitor is opted in "
            "unless they notice and uncheck it. Confirm the checkbox "
            "is really a consent/marketing opt-in and not a required "
            "terms agreement."
        ),
        maxims=("quantity", "clarity"),
        kind="checked_input",
        keywords=(
            "newsletter",
            "marketing",
            "promotional",
            "offers",
            "subscribe",
            "consent",
            "email updates",
        ),
    ),
    DetectionRule(
        rule_id="PR-03",
        category="forced_action",
        severity="medium",
        base_confidence=75,
        name="Pre-selected paid option",
        title="A paid option is pre-selected in a dropdown",
        explanation=(
            "A dropdown already has a paid option selected (premium, "
            "express, priority, …). The visitor pays the higher price "
            "unless they change the selection. Confirm the selected "
            "option really costs extra compared with the default."
        ),
        maxims=("quantity", "clarity"),
        kind="selected_option",
        keywords=("premium", "express", "expedited", "priority", "insurance", "extra"),
    ),
    # --- Batch #25 new rules: one real rule per new Mathur type ---
    DetectionRule(
        rule_id="UR-02",
        category="urgency",
        severity="medium",
        base_confidence=70,
        name="Offer ends today / only hours left",
        title="An offer ends today, or only hours are left",
        explanation=(
            "The page says an offer ends today (or tonight), or that "
            "only a few hours are left. Like a countdown, this "
            "pressures the visitor to decide before a deadline. "
            "Verify the deadline is real — an 'ends today' claim "
            "shown every day is a false urgency signal."
        ),
        maxims=("quantity", "relevance"),
        kind="text",
        patterns=(
            r"\b(offer|deal|sale|discount|promotion)\s+(ends|expires)\s+(today|tonight)\b",
            r"\bonly\s+\d+\s*(hours?|hrs?)\s+left\b",
            r"\b(ưu đãi|khuyến mãi|giảm giá)\b.{0,30}\b(hết hạn|kết thúc)\s+(hôm nay|tối nay)\b",
            r"\bchỉ còn\s+\d+\s*giờ\b",
        ),
    ),
    DetectionRule(
        rule_id="MI-01",
        category="misdirection",
        severity="medium",
        base_confidence=65,
        name="Confirmshaming decline option",
        title="A shaming decline option ('No, I don't want to save…')",
        explanation=(
            "The decline option shames the visitor for saying no "
            "('No, I don't want to save money'). The wording steers "
            "the visitor towards accepting by making refusal feel "
            "foolish. Check the option really is a decline button or "
            "link, and that the accept option is not presented "
            "neutrally alongside it."
        ),
        maxims=("clarity", "quality"),
        kind="text",
        patterns=(
            r"\bno,?\s+i\s+(don'?t|do not)\s+want\b.{0,60}"
            r"\b(save|discount|free|deal|offer|money)\b",
            r"\bno thanks,?\s+i\s+(don'?t|do not)\s+(want|like|need)\b.{0,40}"
            r"\b(save|discount|free|deal|offer|money)\b",
            r"\bno,?\s+i\s+prefer\b.{0,40}\b(pay (full|more|extra)|miss out)\b",
            r"\bkhông,?\s*tôi\s+không\s+muốn\b.{0,50}"
            r"\b(tiết kiệm|giảm giá|miễn phí|ưu đãi|khuyến mãi)\b",
            r"\bkhông,?\s*cảm ơn\b.{0,40}\bkhông\s+muốn\b.{0,40}"
            r"\b(tiết kiệm|giảm giá|miễn phí|ưu đãi|khuyến mãi)\b",
        ),
    ),
    DetectionRule(
        rule_id="SP-01",
        category="social_proof",
        severity="low",
        base_confidence=60,
        name="Numbered social proof",
        title="A number of people are viewing or bought this",
        explanation=(
            "The page claims a number of people are viewing this "
            "item or have bought it ('12 people are viewing this "
            "now'). Social proof nudges the visitor to follow the "
            "crowd. This static check cannot verify the number — "
            "the reviewer must check it is real and current, not a "
            "fixed figure shown to every visitor."
        ),
        maxims=("quality", "relevance"),
        kind="text",
        patterns=(
            r"\b\d+\s+(people|visitors|customers|shoppers|users)\b.{0,50}"
            r"\b(are\s+)?(viewing|looking at|bought|purchased|ordered"
            r"|have bought|have purchased|viewed)\b",
            r"\b\d+\s*(người|khách hàng|khách)\b.{0,50}\b(đang xem|đã mua|đã đặt hàng|đã xem)\b",
            r"\bcó\s+\d+\s*người\s+đang\s+xem\b",
        ),
    ),
    DetectionRule(
        rule_id="FA-01",
        category="forced_action",
        severity="medium",
        base_confidence=70,
        name="Account required to checkout",
        title="The visitor must create an account (or log in) to check out",
        explanation=(
            "The page requires the visitor to create an account, "
            "register or log in before they can check out or place "
            "an order. A forced account is a barrier to completing "
            "the purchase. Check that no guest checkout is offered "
            "elsewhere on the page — this rule only fires on "
            "account-required wording, and the reviewer must confirm "
            "guest checkout is really unavailable."
        ),
        maxims=("quantity", "clarity"),
        kind="text",
        patterns=(
            r"\b(create an account|sign up|register)\b.{0,60}"
            r"\bto\s+(checkout|continue|complete (your )?(purchase|order)|place (your )?order)\b",
            r"\b(account|registration)\s+is\s+required\b.{0,50}"
            r"\b(checkout|complete (your )?(purchase|order)|place (your )?order)\b",
            r"\byou\s+must\b.{0,30}\b(create an account|sign up|register|log in)\b.{0,40}"
            r"\b(checkout|purchase|order)\b",
            r"\b(bắt buộc|phải)\s+(tạo|đăng ký)\s+tài khoản\b.{0,50}"
            r"\b(thanh toán|đặt hàng|mua hàng)",
            r"\btạo tài khoản\s+để\s+(thanh toán|đặt hàng|mua hàng|tiếp tục)\b",
            r"\bphải\s+đăng nhập\s+để\s+(thanh toán|đặt hàng|mua hàng)\b",
        ),
    ),
    DetectionRule(
        rule_id="OB-01",
        category="obstruction",
        severity="medium",
        base_confidence=65,
        name="Cancellation only by phone",
        title="Cancelling is only possible by phone",
        explanation=(
            "The page says cancelling (or unsubscribing) requires a "
            "phone call. Making cancellation harder than signing up "
            "is obstruction. The reviewer must confirm there is no "
            "online cancellation path on the same page — when the "
            "page also offers cancelling online, this rule does not "
            "fire."
        ),
        maxims=("quantity", "clarity"),
        kind="text",
        patterns=(
            r"\bto\s+cancel\b.{0,60}\b(call\s+(us\s+)?(at|on|to)?|by\s+phone|by\s+calling|telephone)\b",
            r"\b(cancel(lation)?|unsubscribe)\b.{0,50}\b(by\s+phone\s+only|by\s+phone|call\s+us|telephone)\b",
            r"\b(hủy|huỷ)\b.{0,60}\b(gọi điện|qua điện thoại|liên hệ tổng đài|số điện thoại)\b",
            r"\bchỉ\s+(hủy|huỷ)\s+được\s+qua\s+điện thoại\b",
        ),
    ),
)

_RULE_BY_ID = {rule.rule_id: rule for rule in RULES}

# Batch #25: "SC-02" is a deprecated alias for UR-01 (the countdown
# rule was renamed when it moved from scarcity to urgency). Old
# findings stored with rule_id "SC-02" still resolve through
# get_rule() / localise_rule_texts() — the returned rule carries
# rule_id "UR-01", and RULE_TEXTS_VI keeps a "SC-02" entry below.
_RULE_BY_ID["SC-02"] = _RULE_BY_ID["UR-01"]


def get_rule(rule_id: str) -> DetectionRule | None:
    return _RULE_BY_ID.get(rule_id)


# Vietnamese display texts for the 15 rules (batch #17, extended
# batch #25). English stays
# the canonical stored text (see RULES above); these are render-time
# translations only — they never change a rule, a pattern or a score.
RULE_TEXTS_VI: dict[str, dict[str, str]] = {
    "SC-01": {
        "title": "Thông báo khan hiếm: chỉ còn vài sản phẩm",
        "explanation": (
            "Trang cho biết chỉ còn rất ít sản phẩm. Điều này tạo cảm giác "
            "gấp gáp phải mua ngay. Hãy kiểm tra con số tồn kho có thật và "
            "cập nhật không — một con số thấp cố định hiển thị cho mọi khách "
            "đều là gây hiểu lầm."
        ),
    },
    "SC-02": {
        "title": "Đồng hồ đếm ngược gây gấp gáp",
        "explanation": (
            "Trang hiển thị đồng hồ đếm ngược (hoặc nói ưu đãi sắp hết). "
            "Đồng hồ tạo áp lực phải quyết định nhanh. Hãy kiểm tra hạn chót "
            "có thật không — đồng hồ tự đặt lại mỗi lần truy cập là tín hiệu "
            "gấp gáp giả tạo."
        ),
    },
    # Batch #25: UR-01 is the new id of the countdown rule above;
    # the "SC-02" entry is kept so findings stored under 6.1 still
    # localise. The two entries intentionally carry the same text.
    "UR-01": {
        "title": "Đồng hồ đếm ngược gây gấp gáp",
        "explanation": (
            "Trang hiển thị đồng hồ đếm ngược (hoặc nói ưu đãi sắp hết). "
            "Đồng hồ tạo áp lực phải quyết định nhanh. Hãy kiểm tra hạn chót "
            "có thật không — đồng hồ tự đặt lại mỗi lần truy cập là tín hiệu "
            "gấp gáp giả tạo."
        ),
    },
    "UR-02": {
        "title": "Ưu đãi hết hôm nay, hoặc chỉ còn vài giờ",
        "explanation": (
            "Trang nói ưu đãi hết trong hôm nay (hoặc tối nay), hoặc chỉ "
            "còn vài giờ. Như đồng hồ đếm ngược, điều này tạo áp lực phải "
            "quyết định trước hạn chót. Hãy kiểm tra hạn chót có thật không "
            "— một câu 'hết hôm nay' hiển thị mỗi ngày là tín hiệu gấp gáp "
            "giả tạo."
        ),
    },
    "MI-01": {
        "title": "Lựa chọn từ chối mang tính chê bai ('Không, tôi không muốn tiết kiệm…')",
        "explanation": (
            "Lựa chọn từ chối chê bai khách vì đã nói không ('Không, tôi "
            "không muốn tiết kiệm tiền'). Cách diễn đạt này lái khách về "
            "phía đồng ý bằng cách khiến việc từ chối có vẻ ngớ ngẩn. Hãy "
            "kiểm tra lựa chọn đó thực sự là nút hoặc liên kết từ chối, và "
            "lựa chọn đồng ý không được trình bày trung lập bên cạnh."
        ),
    },
    "SP-01": {
        "title": "Một số người đang xem hoặc đã mua sản phẩm này",
        "explanation": (
            "Trang cho biết có một số người đang xem món hàng này hoặc đã "
            "mua nó ('12 người đang xem ngay bây giờ'). Bằng chứng xã hội "
            "thúc khách làm theo đám đông. Kiểm tra tĩnh này không xác minh "
            "được con số — người xem xét phải kiểm tra con số có thật và "
            "cập nhật không, chứ không phải con số cố định hiển thị cho mọi "
            "khách."
        ),
    },
    "FA-01": {
        "title": "Khách phải tạo tài khoản (hoặc đăng nhập) mới được thanh toán",
        "explanation": (
            "Trang yêu cầu khách tạo tài khoản, đăng ký hoặc đăng nhập "
            "trước khi thanh toán hoặc đặt hàng. Tài khoản bắt buộc là rào "
            "cản để hoàn tất mua hàng. Hãy kiểm tra xem trang có cung cấp "
            "thanh toán không cần tài khoản ở chỗ khác không — luật này chỉ "
            "bắt cách diễn đạt yêu cầu tài khoản, và người xem xét phải xác "
            "nhận khách thực sự không thể thanh toán ẩn danh."
        ),
    },
    "OB-01": {
        "title": "Chỉ có thể hủy qua điện thoại",
        "explanation": (
            "Trang nói việc hủy (hoặc hủy đăng ký) cần gọi điện thoại. "
            "Làm cho việc hủy khó hơn việc đăng ký là gây cản trở. Người "
            "xem xét phải xác nhận không có cách hủy trực tuyến trên cùng "
            "trang — khi trang cũng cho hủy trực tuyến, luật này không bắt."
        ),
    },
    "SC-03": {
        "title": "Câu chữ về số lượng có hạn",
        "explanation": (
            "Trang dùng câu chữ về số lượng có hạn ('hết hàng', 'đang bán "
            "chạy', …). Riêng nó chỉ là tín hiệu yếu — chỉ đáng lo khi tình "
            "trạng khan hiếm không có thật hoặc được dùng để thúc giục mua hàng."
        ),
    },
    "SN-01": {
        "title": "Một món hàng đã được thêm vào giỏ hàng hoặc đơn hàng",
        "explanation": (
            "Trang cho biết một món hàng (ví dụ quà tặng miễn phí) đã được "
            "thêm vào giỏ hàng hoặc đơn hàng. Hãy kiểm tra xem khách có chọn "
            "nó không: món hàng do cửa hàng tự thêm là sneaking, còn thông "
            "báo 'đã thêm vào giỏ' sau khi khách bấm thêm thì không phải — "
            "luật này chỉ bắt cách diễn đạt 'chúng tôi đã thêm' / quà tặng, "
            "không bắt thông báo xác nhận thông thường."
        ),
    },
    "SN-02": {
        "title": "Dùng thử hoặc gói đăng ký tự động tham gia",
        "explanation": (
            "Trang mô tả một gói dùng thử hoặc đăng ký tự động ghi danh "
            "khách và tính phí sau đó. Hãy kiểm tra việc ghi danh và khoản "
            "phí tương lai có được nêu rõ trước khi khách cam kết không — "
            "khoản phí khách không chủ động đồng ý là sneaking."
        ),
    },
    "HC-01": {
        "title": "Một khoản phí được hiển thị kèm số tiền",
        "explanation": (
            "Trang hiển thị một khoản phí có tên (vận chuyển, dịch vụ, xử "
            "lý, …) kèm số tiền. Một khoản phí chỉ là chi phí ẩn khi nó "
            "xuất hiện muộn — kiểm tra tĩnh này không thấy được liệu khoản "
            "phí đó đã được công bố ở trang sản phẩm hay chưa, nên người xem "
            "xét phải đối chiếu trang sản phẩm và trang thanh toán trước khi "
            "xác nhận."
        ),
    },
    "HC-02": {
        "title": "Phí vận chuyển, thuế hoặc phí chỉ tính ở bước thanh toán",
        "explanation": (
            "Trang cho biết phí vận chuyển, thuế hoặc phí được tính ở bước "
            "thanh toán. Khách không thấy được tổng giá đầy đủ trước khi bắt "
            "đầu thanh toán, nên tổng tiền cuối cùng có thể gây bất ngờ. Hãy "
            "xác nhận khoản phí đó thực sự vắng mặt ở trang sản phẩm và "
            "trang giỏ hàng."
        ),
    },
    "PR-01": {
        "title": "Tiện ích trả phí đã được tích chọn sẵn",
        "explanation": (
            "Một ô tích chọn cho tiện ích trả phí (bảo hiểm, bảo hành, bảo "
            "vệ, gói quà, …) đã được tích sẵn khi trang tải. Khách sẽ phải "
            "trả tiền cho nó trừ khi để ý và bỏ tích. Đây là sự thật từ DOM "
            "— ô đó thực sự đã được tích — nhưng người xem xét vẫn nên xác "
            "nhận tiện ích đó là tùy chọn và có tính phí."
        ),
    },
    "PR-02": {
        "title": "Đồng ý nhận marketing đã được tích chọn sẵn",
        "explanation": (
            "Một ô tích chọn nhận email marketing hoặc đồng ý đã được tích "
            "sẵn khi trang tải. Khách bị ghi danh nhận tin trừ khi để ý và "
            "bỏ tích. Hãy xác nhận ô đó thực sự là đồng ý nhận marketing chứ "
            "không phải điều khoản bắt buộc."
        ),
    },
    "PR-03": {
        "title": "Một lựa chọn trả phí đã được chọn sẵn trong danh sách thả xuống",
        "explanation": (
            "Một danh sách thả xuống đã chọn sẵn một lựa chọn trả phí (cao "
            "cấp, nhanh, ưu tiên, …). Khách sẽ trả giá cao hơn trừ khi thay "
            "đổi lựa chọn. Hãy xác nhận lựa chọn đó thực sự tốn thêm tiền so "
            "với mặc định."
        ),
    },
}


def localise_rule_texts(rule_id: str, lang: str = "en") -> dict[str, str] | None:
    """A rule's display texts in the requested language.

    ``"en"`` (or anything that is not ``"vi"``) returns the stored
    English title + explanation unchanged. ``"vi"`` returns the
    Vietnamese rendering from ``RULE_TEXTS_VI``. Returns ``None``
    when the rule id is unknown, so callers fall back to the stored
    English text instead of inventing anything.
    """
    rule = _RULE_BY_ID.get(rule_id)
    if rule is None:
        return None
    if lang != "vi":
        return {"title": rule.title, "explanation": rule.explanation}
    texts = RULE_TEXTS_VI.get(rule_id)
    if texts is None:
        return {"title": rule.title, "explanation": rule.explanation}
    return {"title": texts["title"], "explanation": texts["explanation"]}


@dataclass
class ElementRecord:
    tag: str
    attrs: dict[str, str]
    text: str
    selector: str
    depth: int
    in_boilerplate: bool
    ancestors: tuple[str, ...] = ()


@dataclass
class InputRecord:
    attrs: dict[str, str]
    selector: str
    in_boilerplate: bool
    # The element dict that contained the input; its text is read
    # after parsing, when the enclosing element has closed.
    _parent: dict = field(repr=False, compare=False)

    @property
    def context_text(self) -> str:
        return self._parent.get("text", "")


@dataclass
class RuleMatch:
    rule: DetectionRule
    confidence: int
    matched_text: str
    selector: str
    depth: int = 0

    @property
    def category(self) -> str:
        return self.rule.category

    @property
    def severity(self) -> str:
        return self.rule.severity


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _selector(tag: str, attrs: dict[str, str]) -> str:
    selector = tag
    if attrs.get("id"):
        selector += f"#{attrs['id']}"
    elif attrs.get("class"):
        first_class = attrs["class"].split()[0]
        selector += f".{first_class}"
    if attrs.get("name"):
        selector += f'[name="{attrs["name"]}"]'
    return selector


class _DomParser(HTMLParser):
    """Collects finished elements (tag, attrs, full subtree text),
    pre-checked inputs (with their enclosing element for context)
    and selected <option>s. Script/style content is ignored."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[ElementRecord] = []
        self.inputs: list[InputRecord] = []
        self.options: list[ElementRecord] = []
        self._stack: list[dict] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        attr_dict = {k.lower(): (v or "") for k, v in attrs}
        if tag in VOID_TAGS:
            return
        if tag == "input":
            parent = self._stack[-1] if self._stack else {"text": ""}
            self.inputs.append(
                InputRecord(
                    attrs=attr_dict,
                    selector=_selector(tag, attr_dict),
                    in_boilerplate=any(frame["tag"] in BOILERPLATE_TAGS for frame in self._stack),
                    _parent=parent,
                )
            )
            return
        self._stack.append({"tag": tag, "attrs": attr_dict, "text": "", "boilerplate_child": False})

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Void elements such as <input/> arrive here instead.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth or not self._stack:
            return
        frame = self._stack.pop()
        if frame["tag"] != tag:
            # Mismatched nesting in real-world HTML: keep the popped
            # frame's text in its parent and move on.
            pass
        text = _normalize(frame["text"])
        ancestors = tuple(f["tag"] for f in self._stack)
        record = ElementRecord(
            tag=frame["tag"],
            attrs=frame["attrs"],
            text=text,
            selector=_selector(frame["tag"], frame["attrs"]),
            depth=len(self._stack),
            in_boilerplate=frame["tag"] in BOILERPLATE_TAGS
            or any(a in BOILERPLATE_TAGS for a in ancestors)
            or frame.get("boilerplate_child", False),
            ancestors=ancestors,
        )
        self.elements.append(record)
        if tag == "option":
            self.options.append(record)
        if self._stack:
            # The parent element's text includes its children's text.
            self._stack[-1]["text"] += " " + frame["text"]
            # …and a boilerplate child taints the parent too, so a
            # <body> that merely contains a <footer> match cannot
            # escape the boilerplate penalty.
            if record.in_boilerplate:
                self._stack[-1]["boilerplate_child"] = True

    def handle_data(self, data: str) -> None:
        if self._skip_depth or not self._stack:
            return
        self._stack[-1]["text"] += data


def confidence_for(rule: DetectionRule, *, checkout_context: bool, in_boilerplate: bool) -> int:
    """The documented confidence formula (see module docstring)."""
    score = rule.base_confidence
    if checkout_context:
        score += 10
    if in_boilerplate:
        score -= 15
    return max(30, min(95, score))


def _is_checkout_context(url: str, title: str | None) -> bool:
    haystack = f"{url.lower()} {title or ''}".lower()
    return any(word in haystack for word in CHECKOUT_WORDS)


def _best_text_match(
    rule: DetectionRule, elements: list[ElementRecord], checkout_context: bool
) -> RuleMatch | None:
    compiled = [re.compile(pattern, re.IGNORECASE | re.DOTALL) for pattern in rule.patterns]
    best: RuleMatch | None = None
    for element in elements:
        if not element.text:
            continue
        if not any(pattern.search(element.text) for pattern in compiled):
            continue
        if rule.rule_id == "SC-01":
            # "Only 480 left" is not a scarcity signal — the number
            # has to be small for the message to create urgency.
            numbers = [
                int(n)
                for pair in re.findall(r"only\s+(\d+)|chỉ còn\s+(\d+)", element.text, re.IGNORECASE)
                for n in pair
                if n
            ]
            if not numbers or min(numbers) > 20:
                continue
        if rule.rule_id == "UR-02":
            # "Only 5 hours left until the store opens" is a
            # timetable, not an offer deadline.
            if re.search(r"\buntil\b.{0,30}\bopens?\b", element.text, re.IGNORECASE):
                continue
        if rule.rule_id == "SP-01":
            # The claimed crowd has to be more than one person:
            # "1 people are viewing" is a grammar slip, not proof.
            counts = [
                int(n)
                for n in re.findall(
                    r"(\d+)\s*(?:people|visitors|customers|shoppers|users|người|khách)",
                    element.text,
                    re.IGNORECASE,
                )
            ]
            if not counts or max(counts) < 2:
                continue
        if rule.rule_id == "OB-01":
            # An online cancellation path on the same element means
            # the phone is an option, not the only way out.
            if re.search(
                r"\b(cancel|hủy|huỷ)\b.{0,80}\b(online|trực tuyến)\b",
                element.text,
                re.IGNORECASE,
            ):
                continue
        confidence = confidence_for(
            rule, checkout_context=checkout_context, in_boilerplate=element.in_boilerplate
        )
        match = RuleMatch(
            rule=rule,
            confidence=confidence,
            matched_text=element.text[:300],
            selector=element.selector,
            depth=element.depth,
        )
        # Keep the strongest match; on a tie prefer the deepest
        # (most specific) element, whose text is the least diluted.
        if best is None or (confidence, element.depth) > (best.confidence, best.depth):
            best = match
    return best


def _countdown_elements(elements: list[ElementRecord]) -> list[ElementRecord]:
    """Elements whose class/id names them a countdown/timer and whose
    text contains a digit (a real timer value, not the word alone)."""
    found = []
    for element in elements:
        haystack = f"{element.attrs.get('class', '')} {element.attrs.get('id', '')}".lower()
        if ("countdown" in haystack or "timer" in haystack) and re.search(r"\d", element.text):
            found.append(element)
    return found


def analyze_page(html: str, url: str, title: str | None = None) -> list[RuleMatch]:
    """Run every rule over one page's HTML. Returns at most one
    match per rule (the strongest), in rule-definition order."""
    if not html:
        return []
    parser = _DomParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        # Unparseable HTML is not a detection failure: the page was
        # collected, it simply yields no findings.
        return []
    checkout_context = _is_checkout_context(url, title)
    matches: list[RuleMatch] = []

    for rule in RULES:
        if rule.kind == "text":
            match = _best_text_match(rule, parser.elements, checkout_context)
            if rule.rule_id == "UR-01" and match is None:
                # Countdown recognised from class/id, not from words.
                for element in _countdown_elements(parser.elements):
                    match = RuleMatch(
                        rule=rule,
                        confidence=confidence_for(
                            rule,
                            checkout_context=checkout_context,
                            in_boilerplate=element.in_boilerplate,
                        ),
                        matched_text=element.text[:300],
                        selector=element.selector,
                    )
                    break
            if match is not None:
                matches.append(match)
        elif rule.kind == "checked_input":
            for record in parser.inputs:
                if record.attrs.get("type", "").lower() != "checkbox":
                    continue
                if "checked" not in record.attrs:
                    continue
                haystack = (
                    f"{record.attrs.get('name', '')} {record.attrs.get('id', '')} "
                    f"{record.attrs.get('class', '')} {record.attrs.get('value', '')} "
                    f"{record.context_text}"
                ).lower()
                if not any(keyword in haystack for keyword in rule.keywords):
                    continue
                matches.append(
                    RuleMatch(
                        rule=rule,
                        confidence=confidence_for(
                            rule,
                            checkout_context=checkout_context,
                            in_boilerplate=record.in_boilerplate,
                        ),
                        matched_text=_normalize(record.context_text)[:300],
                        selector=record.selector,
                    )
                )
                break  # one finding per rule per page
        elif rule.kind == "selected_option":
            for option in parser.options:
                if "selected" not in option.attrs:
                    continue
                if "select" not in option.ancestors:
                    continue
                if not any(keyword in option.text.lower() for keyword in rule.keywords):
                    continue
                matches.append(
                    RuleMatch(
                        rule=rule,
                        confidence=confidence_for(
                            rule,
                            checkout_context=checkout_context,
                            in_boilerplate=option.in_boilerplate,
                        ),
                        matched_text=option.text[:300],
                        selector=option.selector,
                    )
                )
                break  # one finding per rule per page
    return matches
