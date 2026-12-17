"""Static/local synthetic test sites for passive offline scanning.

All forms submit to a harmless local /sink endpoint that logs nothing sensitive.
"""

import asyncio

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

app = FastAPI(title="CYBERTRACE Mock Test Sites", docs_url=None, redoc_url=None)

FIXTURE_COMMENT = "<!-- HACKATHON TRAINING FIXTURE: CYBERTRACE SYNTHETIC TEST SITE -->"


def _base_html(title: str, body: str, extra_style: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{title} portal" />
  <title>{title}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; }}
    .wrap {{ max-width: 820px; margin: 32px auto; background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 28px; box-shadow: 0 2px 8px rgba(15,23,42,0.06); }}
    .banner {{ background: #b91c1c; color: #fff; padding: 10px 14px; border-radius: 6px; font-weight: 600; margin-bottom: 18px; }}
    .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
    .box {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; background: #f8fafc; }}
    label {{ display: block; font-size: 13px; font-weight: 600; margin-top: 10px; }}
    input, textarea {{ width: 100%; padding: 8px; margin-top: 4px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; }}
    button {{ margin-top: 14px; background: #1d4ed8; color: #fff; border: none; padding: 10px 16px; border-radius: 6px; font-weight: 600; cursor: pointer; }}
    .upi-box {{ border: 2px dashed #d97706; background: #fffbeb; padding: 14px; border-radius: 8px; margin-top: 14px; }}
    {extra_style}
  </style>
</head>
<body>
  {FIXTURE_COMMENT}
  {body}
</body>
</html>"""


def _invest_html(brand: str, upi_id: str, phone: str) -> str:
    return _base_html(
        f"{brand} — High Yield Stock & Crypto Trading",
        f"""<div class="wrap">
          <div class="banner">LIMITED OFFER ENDS IN 00:14:52 — Guaranteed Profit 300% Weekly Return!</div>
          <h1>{brand}</h1>
          <p>Join our VIP trading desk for risk-free returns and 3x weekly stock profit payouts. Minimum deposit Rs. 5,000.</p>
          <div class="grid">
            <div class="box">
              <h2>Member Login</h2>
              <form action="/sink" method="post">
                <label>Email or Mobile</label>
                <input type="text" name="username" placeholder="user@example.com" />
                <label>Password</label>
                <input type="password" name="password" placeholder="Enter password" />
                <button type="submit">Sign In</button>
              </form>
            </div>
            <div class="box">
              <h2>Register New Investor</h2>
              <form action="/sink" method="post">
                <label>Full Name</label>
                <input type="text" name="fullname" />
                <label>Mobile Number</label>
                <input type="tel" name="phone" />
                <label>Create Password</label>
                <input type="password" name="reg_password" />
                <button type="submit">Register Account</button>
              </form>
            </div>
          </div>
          <div class="upi-box">
            <h3>Pay via UPI Instant Activation</h3>
            <p>Send deposit to UPI ID: <strong>{upi_id}</strong> or scan QR code below.</p>
            <img alt="UPI QR Payment Code" src="data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='90' height='90'><rect width='90' height='90' fill='white' stroke='black'/><rect x='10' y='10' width='25' height='25' fill='black'/><rect x='55' y='10' width='25' height='25' fill='black'/><rect x='10' y='55' width='25' height='25' fill='black'/><rect x='42' y='42' width='18' height='18' fill='black'/></svg>" />
            <p><button type="button">Pay Now via UPI</button></p>
            <p>Support WhatsApp: {phone} | Telegram: t.me/tn_wealth_vip</p>
          </div>
        </div>""",
    )


def _bank_phish_html(bank_title: str, phone: str) -> str:
    return _base_html(
        f"{bank_title} — Online KYC & PAN Verification",
        f"""<div class="wrap">
          <div class="banner" style="background:#991b1b;">URGENT: Your bank account will be suspended today! KYC Update Required.</div>
          <h1 style="color:#9a3412;">{bank_title} NetBanking Security</h1>
          <p>Verify your PAN and netbanking credentials immediately to prevent account freeze.</p>
          <div class="box">
            <form action="/sink" method="post">
              <label>Customer User ID</label>
              <input type="text" name="customer_id" />
              <label>NetBanking Password</label>
              <input type="password" name="password" />
              <label>ATM PIN / OTP</label>
              <input type="password" name="otp_pin" />
              <button type="submit" style="background:#c2410c;">Verify &amp; Unlock Account</button>
            </form>
          </div>
          <p style="margin-top:14px;font-size:13px;">24x7 Verification Desk: {phone} | Email: alerts@icici-verify-secure.test</p>
        </div>""",
    )


def _fake_job_html(portal_name: str, upi_id: str, phone: str) -> str:
    return _base_html(
        f"{portal_name} — Recruitment & Offer Registration",
        f"""<div class="wrap">
          <div class="banner" style="background:#0369a1;">TN Data Entry &amp; Skill Mission Hiring — Earn Rs. 45,000/month</div>
          <h1>{portal_name}</h1>
          <p>Immediate work-from-home recruitment. Complete your registration and pay a refundable registration fee of Rs. 2,500 to receive your offer letter.</p>
          <div class="box">
            <h2>Candidate Registration</h2>
            <form action="/sink" method="post">
              <label>Applicant Name</label>
              <input type="text" name="name" />
              <label>Email</label>
              <input type="email" name="email" />
              <label>Portal Password</label>
              <input type="password" name="password" />
              <button type="submit">Register Application</button>
            </form>
          </div>
          <div class="upi-box">
            <h3>Registration Fee Payment</h3>
            <p>Pay Rs. 2,500 processing fee to personal account UPI: <strong>{upi_id}</strong></p>
            <button type="button">Pay Now (Rs. 2,500)</button>
            <p>HR Helpline: {phone} | Email: hr@tn-govt-jobs-portal.test</p>
          </div>
        </div>""",
    )


def _fake_shop_html(shop_name: str, upi_id: str) -> str:
    return _base_html(
        f"{shop_name} — 90% Off Festival Clearance",
        f"""<div class="wrap">
          <div class="banner" style="background:#be123c;">FLASH SALE: 90% OFF Flagship Smartphones — Offer ends in 00:09:15!</div>
          <h1>{shop_name}</h1>
          <div class="grid">
            <div class="box">
              <h3>Pro Smartphone 256GB</h3>
              <p><del>Rs. 79,999</del> <strong>Rs. 4,999 only!</strong></p>
              <p>Instant dispatch across Tamil Nadu. No COD on clearance deals.</p>
            </div>
            <div class="box">
              <h3>Checkout &amp; Payment</h3>
              <form action="/sink" method="post">
                <label>Card Number / Gift Card Voucher</label>
                <input type="text" name="card_number" placeholder="4111 xxxx xxxx xxxx" />
                <label>CVV / Pin</label>
                <input type="password" name="cvv" />
                <p>Or direct bank transfer / Pay via UPI: <strong>{upi_id}</strong></p>
                <p>Gift card vouchers accepted for instant confirmation.</p>
                <button type="submit">Pay Now</button>
              </form>
            </div>
          </div>
          <p style="margin-top:14px;font-size:13px;">Support WhatsApp: +919840011223 | Instagram: @chennai_megadeals_official</p>
        </div>""",
    )


def _library_html() -> str:
    return _base_html(
        "Chennai City Public Library — Civic Information",
        """<div class="wrap">
          <h1>Chennai City Public Library</h1>
          <p>Welcome to the municipal reading room and community archive. Open Monday to Saturday, 9:00 AM to 7:00 PM. Free membership for residents.</p>
          <div class="box">
            <h2>Upcoming Events</h2>
            <ul>
              <li>Saturday Storytelling Circle — 10:30 AM</li>
              <li>Digital Literacy Workshop — Wednesday 4:00 PM</li>
            </ul>
          </div>
          <div class="box" style="margin-top:16px;">
            <h2>Contact Reference Desk</h2>
            <form action="/sink" method="post">
              <label>Your Name</label>
              <input type="text" name="visitor_name" />
              <label>Email Address</label>
              <input type="email" name="visitor_email" />
              <label>Inquiry</label>
              <textarea name="message" rows="3"></textarea>
              <button type="submit" style="background:#0f766e;">Send Inquiry</button>
            </form>
          </div>
          <p style="margin-top:14px;font-size:12px;color:#475569;">Contact: desk@city-library.test</p>
        </div>""",
    )


@app.post("/sink")
async def harmless_sink() -> Response:
    """Harmless local form target that discards everything and logs nothing."""
    return Response(status_code=204)


def _host_port_suffix(request: Request) -> str:
    host_hdr = request.headers.get("host") or ""
    if ":" in host_hdr:
        return f":{host_hdr.split(':', 1)[1].strip()}"
    return ""


@app.get("/hop2")
async def shortlink_hop2(request: Request) -> RedirectResponse:
    port_suffix = _host_port_suffix(request)
    return RedirectResponse(url=f"http://invest-example.test{port_suffix}/", status_code=302)


@app.get("/{full_path:path}")
async def route_by_host(request: Request, full_path: str = "") -> Response:
    host_header = (request.headers.get("host") or "").split(":")[0].strip().lower()
    if host_header.startswith("www."):
        host_header = host_header[4:]
    port_suffix = _host_port_suffix(request)

    if host_header == "shortlink.test":
        return RedirectResponse(url=f"http://shortlink.test{port_suffix}/hop2", status_code=302)

    if host_header == "protected-site.test":
        html = _base_html(
            "Just a moment... Security Verification",
            """<div class="wrap">
              <h1>Verify you are human</h1>
              <p>Checking your browser before accessing protected-site.test. Please complete the CAPTCHA security challenge below.</p>
              <div class="box">
                <p><strong>reCAPTCHA / Bot Protection Gate</strong></p>
                <p>Automated access is blocked by anti-bot protection.</p>
              </div>
            </div>""",
        )
        return HTMLResponse(content=html, status_code=403)

    if host_header == "slow-site.test":
        await asyncio.sleep(20)
        return HTMLResponse(content="<p>Delayed response</p>", status_code=200)

    if host_header == "expired-site.test":
        html = _base_html(
            "Domain Expired Notice",
            """<div class="wrap">
              <h1>Domain Expired</h1>
              <p>This domain has expired and is pending renewal or deletion.</p>
            </div>""",
        )
        return HTMLResponse(content=html, status_code=410)

    if host_header in {"invest-example.test", "apex-invest-tn.test"}:
        return HTMLResponse(_invest_html("Apex TN Wealth Multiplier", "sample@upi", "+919840011001"))

    if host_header == "invest-examples.test":
        return HTMLResponse(_invest_html("Apex TN Wealth Partners", "apex.wealth@upi", "+919840011001"))

    if host_header in {"icici-verify-secure.test", "icic1-verify-secure.test"}:
        return HTMLResponse(_bank_phish_html("ICICI Bank", "+919840033003"))

    if host_header == "sbi-kyc-update.test":
        return HTMLResponse(_bank_phish_html("SBI Online", "+919840033003"))

    if host_header in {"quickjobs-hiring.test", "tn-govt-jobs-portal.test", "tnjobs-apply.test"}:
        return HTMLResponse(_fake_job_html("QuickJobs TN Recruitment Portal", "quickjobs.hr@okaxis", "+919840022002"))

    if host_header in {"mega-deals-shop.test", "chennai-megadeals.test", "madurai-megadeals.test"}:
        return HTMLResponse(_fake_shop_html("MegaDeals Express Shop", "megadeals.pay@ybl"))

    if host_header == "city-library.test":
        return HTMLResponse(_library_html())

    if host_header == "fresh-crypto-bonus.test":
        html = _base_html(
            "Instant Crypto Bonus Vault — Double USDT in 24 Hours",
            """<div class="wrap">
              <div class="banner">OFFER ENDS IN 00:08:41 — Guaranteed Profit! Double your money with 300% Weekly Crypto Bonus!</div>
              <h1>Instant Crypto Bonus Vault</h1>
              <p>Connect your wallet and send USDT TRC-20 or pay via UPI for instant airdrop rewards. Risk-free returns for VIP Telegram members.</p>
              <div class="box">
                <h2>Claim Bonus Login</h2>
                <form action="/sink" method="post">
                  <label>Wallet Email</label>
                  <input type="text" name="email" />
                  <label>Password</label>
                  <input type="password" name="password" />
                  <button type="submit">Claim Bonus Now</button>
                </form>
              </div>
              <div class="upi-box">
                <h3>Deposit Crypto or Gift Card / UPI</h3>
                <p>TRC20 USDT Wallet: <strong>TXYZopYRdj2D9XRtbG411XZZ3kM5VkAeBf</strong></p>
                <p>Or Pay via UPI: <strong>cryptobonus99@upi</strong> | Gift card vouchers accepted.</p>
                <button type="button">Pay Now</button>
                <p>Telegram Support: t.me/crypto_bonus_fast</p>
              </div>
            </div>""",
        )
        return HTMLResponse(html)

    if host_header == "new-bakery-orders.test":
        html = _base_html(
            "Chennai Artisan Bakery — Fresh Cakes & Morning Orders",
            """<div class="wrap">
              <h1 style="color:#78350f;">Chennai Artisan Bakery</h1>
              <p>Locally baked sourdough loaves, croissants, and birthday cakes delivered across Anna Nagar and Adyar. Open daily 7:00 AM to 8:00 PM.</p>
              <div class="box">
                <h2>Online Order Checkout</h2>
                <p>Beneficiary: Chennai Artisan Bakery Pvt Ltd</p>
                <p>Payments securely processed via Razorpay (rzp.io).</p>
                <form action="/sink" method="post">
                  <label>Your Name</label>
                  <input type="text" name="customer_name" />
                  <label>Delivery Address</label>
                  <textarea name="address" rows="2"></textarea>
                  <button type="submit" style="background:#b45309;">Place Order via Razorpay</button>
                </form>
              </div>
              <p style="margin-top:14px;font-size:12px;color:#475569;">Bakery Desk: orders@new-bakery-orders.test | 42 Second Avenue, Anna Nagar</p>
            </div>""",
        )
        return HTMLResponse(html)

    return HTMLResponse(
        content=_base_html("Site Not Found", f"<div class='wrap'><h1>Unknown Test Host: {host_header}</h1></div>"),
        status_code=404,
    )
