"""Realistic Brilliant Directories Solution Center seed articles and SVG screenshot fixtures.

Each article includes structured HTML (headings, steps, tables, breadcrumbs) and
several include SVG screenshots containing UI labels that do NOT appear in the
HTML body text, specifically to test multimodal screenshot retrieval."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedImageFixture:
    filename: str
    svg_bytes: bytes


@dataclass(frozen=True)
class SeedArticle:
    url: str
    last_modified: str
    category: str
    folder: str
    html: str
    images: dict[str, SeedImageFixture]


def _make_ui_svg(title: str, breadcrumb: str, controls: list[tuple[str, str]]) -> bytes:
    rows = []
    y = 95
    for label, state in controls:
        rows.append(
            f'<rect x="30" y="{y}" width="540" height="36" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>'
            f'<text x="45" y="{y + 23}" font-family="Arial, sans-serif" font-size="13" fill="#0f172a">{label}</text>'
            f'<rect x="415" y="{y + 6}" width="140" height="24" rx="4" fill="#2563eb"/>'
            f'<text x="485" y="{y + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" fill="#ffffff">{state}</text>'
        )
        y += 46
    height = max(240, y + 25)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="{height}" viewBox="0 0 600 {height}">'
        f'<rect width="600" height="{height}" fill="#ffffff" stroke="#94a3b8" stroke-width="2"/>'
        f'<rect width="600" height="44" fill="#1e293b"/>'
        f'<text x="20" y="27" font-family="Arial, sans-serif" font-size="15" font-weight="bold" fill="#ffffff">{title}</text>'
        f'<text x="20" y="72" font-family="Arial, sans-serif" font-size="12" fill="#475569">Navigation Path: {breadcrumb}</text>'
        + "".join(rows)
        + "</svg>"
    )
    return svg.encode("utf-8")


SEED_ARTICLES: list[SeedArticle] = [
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001001-upload-website-logo-and-favicon",
        last_modified="2026-10-01T10:00:00Z",
        category="Design & Branding",
        folder="Header & Logo",
        html="""
        <html><head><title>How to Upload Your Website Logo and Favicon</title></head><body>
        <nav class="breadcrumb"><a href="#">Design & Branding</a><a href="#">Header & Logo</a></nav>
        <article>
          <h1>How to Upload Your Website Logo and Favicon</h1>
          <h2>Steps to Update the Site Logo</h2>
          <p>You can replace the default template logo from the admin Design Settings area without writing code.</p>
          <ol>
            <li>Log in to your Admin Dashboard and open the Design Settings panel shown below.</li>
            <li>Upload a transparent PNG or SVG file (recommended width 250px to 400px, max 2 MB).</li>
            <li>Click Save Changes and clear website cache to verify the live header.</li>
          </ol>
          <img src="https://support.brilliantdirectories.com/assets/logo-settings-screen.svg" alt="Design Settings logo upload screen" />
          <h2>Updating the Browser Favicon</h2>
          <p>Upload a square 32x32 or 64x64 PNG icon under the Favicon tab. Browser caches may take up to 15 minutes to refresh.</p>
        </article></body></html>
        """,
        images={
            "https://support.brilliantdirectories.com/assets/logo-settings-screen.svg": SeedImageFixture(
                filename="logo-settings-screen.svg",
                svg_bytes=_make_ui_svg(
                    "Admin - Design Settings",
                    "Settings > Design Settings > General > Website Logos",
                    [
                        ("Header Website Logo Uploader (PNG/SVG)", "Upload Header Logo"),
                        ("Sticky Header Menu on Scroll", "Toggle: ON"),
                        ("Mobile Header Logo Max Height (px)", "48 px"),
                    ],
                ),
            )
        },
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001002-configure-stripe-and-paypal-gateways",
        last_modified="2026-10-03T12:00:00Z",
        category="Payments & Billing",
        folder="Payment Gateways",
        html="""
        <html><head><title>Connecting Stripe and PayPal Payment Gateways</title></head><body>
        <nav class="breadcrumb"><a href="#">Payments & Billing</a><a href="#">Payment Gateways</a></nav>
        <article>
          <h1>Connecting Stripe and PayPal Payment Gateways</h1>
          <h2>Supported Gateways</h2>
          <p>Brilliant Directories natively integrates with Stripe, PayPal Express, Authorize.net, and Paystack for membership subscriptions and lead purchases.</p>
          <table>
            <tr><th>Gateway</th><th>Recurring Billing</th><th>3D Secure / SCA</th><th>Setup Requirement</th></tr>
            <tr><td>Stripe</td><td>Yes</td><td>Yes (Built-in)</td><td>Publishable & Secret Live Keys</td></tr>
            <tr><td>PayPal Express</td><td>Yes</td><td>Handled by PayPal</td><td>REST Client ID & Secret</td></tr>
            <tr><td>Authorize.net</td><td>Yes</td><td>Optional</td><td>API Login ID & Transaction Key</td></tr>
          </table>
          <h2>Activation Steps</h2>
          <ol>
            <li>Open Finance from the left sidebar and select Payment Settings.</li>
            <li>Follow the exact button and webhook configuration shown in the gateway screenshot below.</li>
            <li>Run a $1 test transaction in Test Mode before switching to Live Mode.</li>
          </ol>
          <img src="https://support.brilliantdirectories.com/assets/stripe-gateway-screen.svg" alt="Stripe gateway setup panel" />
        </article></body></html>
        """,
        images={
            "https://support.brilliantdirectories.com/assets/stripe-gateway-screen.svg": SeedImageFixture(
                filename="stripe-gateway-screen.svg",
                svg_bytes=_make_ui_svg(
                    "Finance - Payment Gateway Setup",
                    "Finance > Payment Settings > Active Gateway: Stripe",
                    [
                        ("Primary Action Button", "Connect Live Stripe Account"),
                        ("Enable 3D Secure / SCA Checkout", "Checkbox: Checked"),
                        ("Webhook Endpoint Path", "/api/v2/webhooks/stripe"),
                    ],
                ),
            )
        },
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001003-troubleshooting-failed-payments",
        last_modified="2026-10-04T09:30:00Z",
        category="Payments & Billing",
        folder="Troubleshooting Billing",
        html="""
        <html><head><title>Troubleshooting Failed Recurring Payments and Webhooks</title></head><body>
        <nav class="breadcrumb"><a href="#">Payments & Billing</a><a href="#">Troubleshooting Billing</a></nav>
        <article>
          <h1>Troubleshooting Failed Recurring Payments and Webhooks</h1>
          <h2>Common Causes of Failed Charges</h2>
          <ul>
            <li>Expired or declined credit card on the member's saved billing profile.</li>
            <li>Stripe webhook endpoint returning HTTP 403 or 500 due to Cloudflare firewall rules.</li>
            <li>Switching from Stripe Test Mode keys to Live Mode keys without updating the webhook signing secret.</li>
          </ul>
          <h2>Diagnostic Steps</h2>
          <ol>
            <li>Go to Finance &gt; Transaction History and inspect the Gateway Response Code (e.g., card_declined or authentication_required).</li>
            <li>In Stripe Dashboard &gt; Developers &gt; Webhooks, verify delivery status for invoice.payment_failed and invoice.payment_succeeded.</li>
            <li>Whitelisting Stripe webhook IPs or disabling Bot Fight Mode on /api/v2/webhooks/* resolves most 403 errors.</li>
          </ol>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001004-refunds-and-subscription-cancellations",
        last_modified="2026-10-05T14:00:00Z",
        category="Payments & Billing",
        folder="Refunds & Cancellations",
        html="""
        <html><head><title>Subscription Cancellations and Refund Policy</title></head><body>
        <nav class="breadcrumb"><a href="#">Payments & Billing</a><a href="#">Refunds & Cancellations</a></nav>
        <article>
          <h1>Subscription Cancellations and Refund Policy</h1>
          <h2>How Members Cancel Subscriptions</h2>
          <p>Members can cancel auto-renewal from their Account Dashboard under Billing Details &gt; Manage Subscription. Canceling stops future renewals while keeping access active until the end of the paid period.</p>
          <h2>Refund Policy and Manual Approval</h2>
          <p>Full or prorated refunds are never issued automatically by the support system. All refund requests must be reviewed by an authorized Billing Manager directly inside the payment gateway (Stripe or PayPal) and Finance &gt; Transaction History.</p>
          <ul>
            <li>Monthly plan refunds within 7 days of renewal require billing team verification.</li>
            <li>Custom development deposits and completed add-on setup fees are non-refundable unless specified in the signed Statement of Work.</li>
            <li>Support agents must never promise or confirm a refund amount without human billing approval.</li>
          </ul>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001005-member-search-filters-and-location-radius",
        last_modified="2026-10-06T08:15:00Z",
        category="Search & Filters",
        folder="Member Search",
        html="""
        <html><head><title>Configuring Member Search Filters and Radius Search</title></head><body>
        <nav class="breadcrumb"><a href="#">Search & Filters</a><a href="#">Member Search</a></nav>
        <article>
          <h1>Configuring Member Search Filters and Radius Search</h1>
          <h2>Built-in Search Options</h2>
          <p>Brilliant Directories includes built-in sidebar and header search widgets that support keyword matching, top-level category dropdowns, sub-category filtering, and Google Maps location radius search (miles or kilometers).</p>
          <h2>Limitations and Custom Work</h2>
          <ul>
            <li>Faceted multi-select attribute filters (such as custom checkboxes combined with real-time price sliders) require enabling the Dynamic Category Filtering settings or custom widget development.</li>
            <li>Semantic AI vector search (natural-language synonym ranking like "affordable family dentist open Sunday") is NOT built into the core platform and requires custom API integration.</li>
            <li>Default search queries paginate at 10, 20, or 50 results per page; catalogs above 50,000 listings benefit from indexed database tuning.</li>
          </ul>
          <img src="https://support.brilliantdirectories.com/assets/search-settings-screen.svg" alt="Search settings configuration panel" />
        </article></body></html>
        """,
        images={
            "https://support.brilliantdirectories.com/assets/search-settings-screen.svg": SeedImageFixture(
                filename="search-settings-screen.svg",
                svg_bytes=_make_ui_svg(
                    "Settings - Member Search Configuration",
                    "Settings > Advanced Settings > Search Settings",
                    [
                        ("Search - Member - Search Type", "Dropdown: Keyword + Location"),
                        ("Dynamic Category Filtering Add-On", "Toggle: Enabled"),
                        ("Default Search Radius Unit", "Miles (25 mi default)"),
                    ],
                ),
            )
        },
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001006-mobile-responsive-layout-settings",
        last_modified="2026-10-06T10:20:00Z",
        category="Design & Branding",
        folder="Mobile Experience",
        html="""
        <html><head><title>Mobile Responsive Layout and Header Drawer Settings</title></head><body>
        <nav class="breadcrumb"><a href="#">Design & Branding</a><a href="#">Mobile Experience</a></nav>
        <article>
          <h1>Mobile Responsive Layout and Header Drawer Settings</h1>
          <h2>Built-in Responsive Controls</h2>
          <p>All standard Brilliant Directories themes use a responsive Bootstrap grid. You can toggle the mobile slide-out menu drawer, adjust mobile search bar visibility, and hide secondary sidebar widgets on viewports below 768px.</p>
          <h2>When Custom CSS or Frontend Work Is Needed</h2>
          <p>Custom sticky bottom filter drawers, native iOS/Android apps, or bespoke card layouts beyond standard widget blocks require custom CSS/HTML widget overrides.</p>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001007-email-templates-and-order-notifications",
        last_modified="2026-10-07T11:00:00Z",
        category="Email & Notifications",
        folder="Email Templates",
        html="""
        <html><head><title>Customizing Email Templates and Automated Notifications</title></head><body>
        <nav class="breadcrumb"><a href="#">Email & Notifications</a><a href="#">Email Templates</a></nav>
        <article>
          <h1>Customizing Email Templates and Automated Notifications</h1>
          <h2>Built-in Automated Emails</h2>
          <p>Navigate to Emails &gt; Email Templates to edit member welcome emails, password resets, billing receipts, lead notifications, and digital product purchase confirmations.</p>
          <h2>Variables and Limitations</h2>
          <ul>
            <li>Supported template variables include %first_name%, %company%, %invoice_total%, and %order_id%.</li>
            <li>SMS/WhatsApp transactional notifications are NOT built into the core email engine and require an external provider such as Twilio via webhooks.</li>
          </ul>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001008-email-deliverability-spf-dkim",
        last_modified="2026-10-08T15:10:00Z",
        category="Email & Notifications",
        folder="Deliverability",
        html="""
        <html><head><title>Fixing Email Deliverability with SPF, DKIM, and Custom SMTP</title></head><body>
        <nav class="breadcrumb"><a href="#">Email & Notifications</a><a href="#">Deliverability</a></nav>
        <article>
          <h1>Fixing Email Deliverability with SPF, DKIM, and Custom SMTP</h1>
          <h2>Preventing Emails from Landing in Spam</h2>
          <ol>
            <li>Add the platform's SPF TXT record and DKIM CNAME records in your DNS registrar (Cloudflare, GoDaddy, or Namecheap).</li>
            <li>Use a matching From address on your verified domain (e.g., support@yourdomain.com) rather than a free Gmail/Yahoo sender.</li>
            <li>For high-volume transactional mail, configure custom SMTP credentials (SendGrid, Postmark, or Amazon SES) under Settings &gt; Email Settings.</li>
          </ol>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001009-custom-domain-and-ssl-setup",
        last_modified="2026-10-09T09:00:00Z",
        category="Domain & SSL",
        folder="DNS Configuration",
        html="""
        <html><head><title>Connecting a Custom Domain and Enabling Free SSL</title></head><body>
        <nav class="breadcrumb"><a href="#">Domain & SSL</a><a href="#">DNS Configuration</a></nav>
        <article>
          <h1>Connecting a Custom Domain and Enabling Free SSL</h1>
          <h2>DNS Records Required</h2>
          <p>Point your root domain A record to the assigned platform IP address and set the www CNAME record to your staging hostname. Propagation usually completes within 1 to 4 hours.</p>
          <h2>SSL Certificate Activation</h2>
          <p>Free Let's Encrypt SSL certificates are provisioned automatically once DNS points to the platform. If using Cloudflare, set SSL/TLS mode to Full (Strict) after certificate issuance to avoid redirect loops.</p>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001010-import-export-members-csv",
        last_modified="2026-10-10T13:20:00Z",
        category="Member Management",
        folder="Import & Export",
        html="""
        <html><head><title>Importing and Exporting Member Listings via CSV</title></head><body>
        <nav class="breadcrumb"><a href="#">Member Management</a><a href="#">Import & Export</a></nav>
        <article>
          <h1>Importing and Exporting Member Listings via CSV</h1>
          <h2>CSV Import Limits and Format</h2>
          <table>
            <tr><th>Column Name</th><th>Required</th><th>Notes</th></tr>
            <tr><td>email</td><td>Yes</td><td>Must be unique per member account</td></tr>
            <tr><td>subscription_id</td><td>Yes</td><td>Numeric membership plan ID</td></tr>
            <tr><td>company</td><td>No</td><td>Displayed on public business listing</td></tr>
          </table>
          <p>Upload UTF-8 CSV files under Members &gt; Import Members. Large files above 500 rows are automatically batched in background chunks.</p>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001011-form-manager-custom-profile-fields",
        last_modified="2026-10-11T11:45:00Z",
        category="Member Management",
        folder="Forms & Fields",
        html="""
        <html><head><title>Adding Custom Profile Fields with the Form Manager</title></head><body>
        <nav class="breadcrumb"><a href="#">Member Management</a><a href="#">Forms & Fields</a></nav>
        <article>
          <h1>Adding Custom Profile Fields with the Form Manager</h1>
          <h2>Steps</h2>
          <ol>
            <li>Open Toolbox &gt; Form Manager and edit the Listing - Contact Details or Additional Details form.</li>
            <li>Add a new field (Text, Dropdown, Checkbox, or File Upload) and assign a unique database variable name.</li>
            <li>Save the form and enable Display on Public Profile if visitors should see the field.</li>
          </ol>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001012-rest-api-and-webhooks",
        last_modified="2026-10-11T16:00:00Z",
        category="API & Integrations",
        folder="Webhooks & REST API",
        html="""
        <html><head><title>Using REST API v2 and Outbound Webhooks</title></head><body>
        <nav class="breadcrumb"><a href="#">API & Integrations</a><a href="#">Webhooks & REST API</a></nav>
        <article>
          <h1>Using REST API v2 and Outbound Webhooks</h1>
          <h2>Available Webhook Events</h2>
          <p>Under Developer &gt; Webhooks, you can trigger outbound JSON payloads to Zapier, Make, or custom endpoints for member_signup, member_updated, payment_succeeded, and lead_submitted.</p>
          <h2>Integration Boundaries</h2>
          <p>Two-way real-time inventory synchronization with external ERP/POS systems (such as SAP, NetSuite, or Shopify multi-warehouse stock) is NOT available out of the box and requires custom middleware built on the REST API.</p>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001013-ecommerce-digital-products-and-checkout",
        last_modified="2026-10-12T08:40:00Z",
        category="Payments & Billing",
        folder="Checkout & Products",
        html="""
        <html><head><title>Selling Digital Products, Coupons, and Checkout Behavior</title></head><body>
        <nav class="breadcrumb"><a href="#">Payments & Billing</a><a href="#">Checkout & Products</a></nav>
        <article>
          <h1>Selling Digital Products, Coupons, and Checkout Behavior</h1>
          <h2>What Checkout Supports Built-in</h2>
          <ul>
            <li>Single-step member plan signup checkout with promo/coupon codes and tax/VAT percentage rules.</li>
            <li>Selling downloadable digital products or pay-per-post listings via member plans.</li>
          </ul>
          <h2>Known Checkout Limitations</h2>
          <p>A multi-item, multi-vendor shopping cart with real-time shipping carrier rate calculations (UPS/FedEx/DHL) and split vendor payouts is NOT built-in and requires custom development or an external e-commerce integration.</p>
        </article></body></html>
        """,
        images={},
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001014-admin-roles-and-two-factor-auth",
        last_modified="2026-10-12T10:15:00Z",
        category="Security & Accounts",
        folder="Permissions & 2FA",
        html="""
        <html><head><title>Managing Admin Staff Roles and Two-Factor Authentication</title></head><body>
        <nav class="breadcrumb"><a href="#">Security & Accounts</a><a href="#">Permissions & 2FA</a></nav>
        <article>
          <h1>Managing Admin Staff Roles and Two-Factor Authentication</h1>
          <h2>Setting Staff Access Levels</h2>
          <p>Go to Settings &gt; Admin Accounts to invite staff members and restrict access by module. Only Super Admins can view API keys or export full billing data.</p>
          <img src="https://support.brilliantdirectories.com/assets/admin-roles-screen.svg" alt="Admin role permissions screen" />
        </article></body></html>
        """,
        images={
            "https://support.brilliantdirectories.com/assets/admin-roles-screen.svg": SeedImageFixture(
                filename="admin-roles-screen.svg",
                svg_bytes=_make_ui_svg(
                    "Settings - Admin Account Permissions",
                    "Settings > Admin Accounts > Edit Staff Role",
                    [
                        ("Role Preset Options", "Billing Manager / Content Editor / Super Admin"),
                        ("Require 2FA Authenticator App", "Toggle: Mandatory"),
                        ("Allow CSV Member Export", "Permission: Super Admin Only"),
                    ],
                ),
            )
        },
    ),
    SeedArticle(
        url="https://support.brilliantdirectories.com/support/solutions/articles/1200001015-seo-sitemap-and-page-caching",
        last_modified="2026-10-13T12:00:00Z",
        category="Performance & SEO",
        folder="Caching & Sitemaps",
        html="""
        <html><head><title>Page Caching, WebP Images, and XML Sitemap SEO</title></head><body>
        <nav class="breadcrumb"><a href="#">Performance & SEO</a><a href="#">Caching & Sitemaps</a></nav>
        <article>
          <h1>Page Caching, WebP Images, and XML Sitemap SEO</h1>
          <h2>Improving Page Speed</h2>
          <p>Enable Global Page Caching and Automatic WebP Image Compression under Settings &gt; General Settings &gt; Performance. Clear Website Cache after modifying CSS or header logos so changes appear immediately.</p>
          <h2>XML Sitemap</h2>
          <p>Your public XML sitemap is generated automatically at /sitemap.xml and updates daily as new member profiles and blog posts are published.</p>
        </article></body></html>
        """,
        images={},
    ),
]
