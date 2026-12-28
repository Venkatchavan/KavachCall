"""Read known QR images without connecting to a bank, website or AI provider."""

from decimal import Decimal
from io import BytesIO

import pytest
import qrcode  # type: ignore[import-untyped]
from PIL import Image

from app.modules.upi import check_qr, inspect_payload
from app.uploads import UploadError
from tests.fakes import image_bytes

_PAY = "upi://pay?pa=example%40sample&pn=Demo%20Store&am=128.90&cu=INR"


def qr_image(payload: str = _PAY, fmt: str = "PNG", *, multiple: bool = False) -> bytes:
    """Return a fictional QR fixture, optionally beside a second code."""
    code = qrcode.make(payload).convert("RGB")
    if multiple:
        canvas = Image.new("RGB", (code.width * 2, code.height), "white")
        canvas.paste(code)
        canvas.paste(qrcode.make("unrelated").convert("RGB"), (code.width, 0))
        code = canvas
    out = BytesIO()
    code.save(out, fmt)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP", "TIFF", "PDF"])
def test_inert_payment_details(fmt: str) -> None:
    result = check_qr("example." + fmt, qr_image(fmt=fmt))
    assert result.status == "qr_pay" and result.payment and not result.sample
    assert result.payment.handle == "example@sample" and result.payment.name == "Demo Store"
    assert result.payment.amount == Decimal("128.90")
    assert "example" not in repr(result) and "128" not in repr(result)


@pytest.mark.parametrize("suffix", ["", "&am=0", "&am=0.00"])
def test_static_upi_and_indic_name(suffix: str) -> None:
    data = "UPI://PAY?pa=sample@testing&pn=ಮಾದರಿ+ಅಂಗಡಿ" + suffix
    result = inspect_payload(data.encode())
    assert result.payment and result.payment.name == "ಮಾದರಿ ಅಂಗಡಿ"
    assert result.payment.amount is None


@pytest.mark.parametrize(
    "query",
    [
        "",
        "pn=Name",
        "pa=broken",
        "pa=@bank",
        "pa=demo@ex%20ample",
        "pa=x@demo&PA=y@demo",
        "pa=x@demo&%70a=y@demo",
        "pa=x@demo&am=1&am=2",
        "pa=x@demo&cu=USD",
        "pa=x@demo&pn=abc%0Ahi",
        "pa=x@demo&pn=abc%E2%80%AE",
        "pa=x@demo&am=-300",
        "pa=x@demo&am=1e3",
        "pa=x@demo&am=0.009",
        "pa=x@demo&am=NaN",
        "pa=x@demo&pn=%FF",
        "pa=x@demo&pn=%23%zz",
        "pa=x@demo&pn=%3Cscript%3E",
        "pa=x@demo#old",
        "pa=abc@demo&am=11;am=5",
    ],
)
def test_ambiguous_inputs_never_fall_back_to_a_payee(query: str) -> None:
    result = inspect_payload(("upi://pay?" + query).encode())
    assert result.status == "qr_invalid" and result.payment is None


def test_no_code_multiple_codes_and_other_qrs() -> None:
    assert check_qr("plain.jpg", image_bytes()).status == "qr_missing"
    assert check_qr("two.png", qr_image(multiple=True)).status == "qr_multiple"
    for payload in ("https://example.org/", "upi://mandate?pa=x@demo", "upi://pay.now?pa=a@b"):
        result = check_qr("one.png", qr_image(payload))
        assert (
            result.status == "qr_other" and result.payment is None and payload not in repr(result)
        )
    with pytest.raises(UploadError):
        check_qr("bad.png", b"bad bytes")


def test_only_relevant_fields_are_retained() -> None:
    result = inspect_payload(
        (_PAY + "&tn=private-note&url=https%3A%2F%2Fexample.com%2Fprivate").encode()
    )
    assert result == inspect_payload(_PAY.encode())
    assert inspect_payload(b"\xff").status == "qr_invalid"
