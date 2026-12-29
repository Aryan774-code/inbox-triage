"""The content and label of every message in the evaluation set.

All of it is invented. The category is the label a person would give the
message. The tags name the hard case a message was written to cover.
"""

from __future__ import annotations

from emlwriter import HIGH, LIST, LIST_ID, Spec, forward

S = Spec

URGENT = [
    S("urgent", "Imani Okafor", "imani.okafor@ops.example.com",
      "URGENT: payments API down in eu-west",
      "Checkout is failing for every EU customer since 09:10.\n\n"
      "Please join the incident bridge immediately. We need a rollback decision in the next "
      "ten minutes."),
    S("urgent", "Rafael Duarte", "rafael.duarte@example.com",
      "Server room is flooding",
      "Water is coming through the ceiling of the server room on floor 2.\n\n"
      "Call me right away on 555-0142. We need to power down rack B now.",
      tags=("no-keyword-subject",)),
    S("urgent", "Database Team", "dba@example.com",
      "Critical: database failover in progress",
      "The primary went read-only at 14:02 and the failover has not completed.\n\n"
      "Stop all batch jobs immediately. Do not restart them until we confirm.",
      kind="html", tags=("html-only",)),
    S("urgent", "Security Desk", "security@example.com",
      "Customer data exposed in public bucket",
      "The exports bucket is open to the internet and holds customer records.\n\n"
      "We need it locked down immediately. Can you revoke the public policy now and call me "
      "when it is done?",
      headers=HIGH, tags=("no-keyword-subject",)),
    S("urgent", "Lena Fischer", "lena.fischer@example.com",
      "Fwd: Production outage - order service",
      forward("Need you on this right now, see below. Call me as soon as you have read it.",
              "Alerting <alerts@status.example.net>", "Production outage - order service",
              "Severity 1. The order service has returned errors for 100% of requests since "
              "07:55. No orders are being accepted."),
      tags=("forwarded",)),
    S("urgent", "Jörg Müller", "joerg.mueller@example.com",
      "Dringend / Urgent: Zürich office network outage",
      "The whole Zürich office lost its network at 08:30 and nobody can work.\n\n"
      "Please call the provider immediately; the contract number is on the wiki.",
      tags=("non-ascii",)),
    S("urgent", "Priya Nair", "priya.nair@example.com",
      "Re: Re: deploy tonight",
      "Stop the deploy immediately - the migration is corrupting rows. Roll back ASAP and "
      "tell me when it is done.\n\n"
      "On Mon, 21 Dec 2026 at 17:02, Alex Rivera wrote:\n"
      "> Starting the deploy now, should take twenty minutes.\n"
      "> Nothing urgent expected.",
      tags=("reply-chain",)),
    S("urgent", "Facilities", "facilities@example.com",
      "Emergency: gas leak reported at the Harbour Street warehouse",
      "A gas leak was reported at 11:20. Evacuate the building right away and call the site "
      "manager on 555-0177.\n\nDo not go back in until the fire service has cleared it."),
    S("urgent", "Pager", "alerts@status.example.net",
      "Incident INC-2291: login failures for all tenants",
      "Severity 1. Error rate 94% and rising.\n\nAcknowledge within 5 minutes or the page "
      "goes to the next person on call."),
    S("urgent", "Sofia Rivera", "sofia.rivera@example.org",
      "need you to call me - mum is in hospital",
      "Mum fell this morning and is at St. Aldric's.\n\n"
      "Please call me as soon as possible, I can't reach Dad.",
      tags=("no-keyword-subject",)),
    S("urgent", "Tomas Lindqvist", "tomas.lindqvist@example.com",
      "ASAP: client demo environment is down, demo in 30 minutes",
      "The demo environment gives a blank page and the client joins at 15:00.\n\n"
      "I need someone to restart it right now.",
      kind="plain-b64"),
    S("urgent", "Security Desk", "security@example.com",
      "Critical vulnerability in the VPN gateway – patch tonight",
      "A flaw in the gateway firmware is being actively exploited – see the vendor notice.\n\n"
      "We must patch immediately. Maintenance starts at 20:00; I need you online for it.",
      kind="plain-qp", tags=("non-ascii",)),
    S("urgent", "Chidi Eze", "chidi.eze@example.com",
      "prod is down",
      "Nothing is loading for customers. Paging you now, pick up.",
      tags=("no-keyword-subject", "no-keyword")),
    S("urgent", "Security Desk", "security@example.com",
      "Security alert: your admin account was used from a new country",
      "We have locked the account as a precaution.\n\n"
      "Call the security desk right away on 555-0100 to confirm whether this was you.",
      tags=("no-keyword-subject",)),
    S("urgent", "Data Centre Operations", "dc-ops@example.com",
      "Outage update: power failure at the Northfield data centre",
      "Both feeds are down and we are on generator. Fuel lasts about four hours.\n\n"
      "Start moving the tier-1 services to the second site immediately.",
      kind="alt"),
    S("urgent", "Travel Desk", "travel@example.com",
      "Flight cancelled - need to rebook you today",
      "Your 18:40 flight tonight was cancelled.\n\n"
      "Reply immediately with the option you prefer or the remaining seats will go: "
      "A) 20:15 tonight, B) 06:30 tomorrow.",
      tags=("no-keyword-subject",)),
    S("urgent", "Hannah Weiss", "hannah.weiss@example.com",
      "FW: Critical: backup job failed 3 nights running",
      forward("We have had no valid backup since Thursday. This needs fixing right away - "
              "can you take it today?",
              "Backup Service <backup@example.com>", "Critical: backup job failed",
              "Job nightly-full failed with exit code 12. No restore point was written.",
              style="outlook"),
      tags=("forwarded",)),
    S("urgent", "Marta Kowalczyk", "marta.kowalczyk@example.com",
      "Urgent - wrong figures sent to the auditors",
      "The Q3 file that went out an hour ago has the wrong revenue tab.\n\n"
      "I need the corrected file ASAP, before they open it."),
]

ACTION = [
    S("action-needed", "Tomas Lindqvist", "tomas.lindqvist@example.com",
      "Review needed: onboarding guide draft",
      "The draft of the onboarding guide is in the shared folder.\n\n"
      "Could you review it by Thursday? Comments in the document are fine."),
    S("action-needed", "People Team", "people@example.com",
      "Action required: complete your security training",
      "Our records show the annual security training is still open for you.\n\n"
      "You must complete it by 31 December 2026. It takes about 25 minutes."),
    S("action-needed", "Dana Kim", "dana.kim@example.com",
      "Please review: contract redlines",
      "Legal sent back the redlines on the Halden contract.\n\n"
      "Please review sections 4 and 7 and tell me if we can accept them.",
      attachments=("halden-contract-redlines.docx",)),
    S("action-needed", "Office Events", "events@example.com",
      "RSVP: team offsite 14 January",
      "The team offsite is on 14 January 2027 at the Lakeside centre.\n\n"
      "Please reply with yes or no by 5 January so we can book the catering."),
    S("action-needed", "Payroll", "payroll@example.com",
      "Reminder: timesheet due Friday",
      "Your timesheet for this period has not been submitted.\n\n"
      "Please submit it by Friday so it makes the January pay run."),
    S("action-needed", "Procurement", "procurement@example.com",
      "Approval needed: purchase request PR-883",
      "Purchase request PR-883 (two monitors, EUR 640) is waiting for you.\n\n"
      "Please approve or reject it in the procurement portal.",
      kind="html", tags=("html-only",)),
    S("action-needed", "Dana Kim", "dana.kim@example.com",
      "Slides for Thursday",
      "Can you send me the latest slides before the client call?\n\n"
      "I also need the speaker notes if you have them.",
      tags=("no-keyword-subject",)),
    S("action-needed", "Zoë Åkesson", "zoe.akesson@example.com",
      "Réunion budget – please confirm attendance",
      "The budget meeting moved to 7 January at 10:00.\n\n"
      "Please confirm whether you can attend.",
      header_encoding="q", tags=("non-ascii",)),
    S("action-needed", "Imani Okafor", "imani.okafor@ops.example.com",
      "Fwd: Vendor security questionnaire",
      forward("Could you fill in sections 3 and 4 by next Wednesday? Forwarding the original "
              "request.",
              "Halden Electrical <compliance@halden-electrical.example.net>",
              "Vendor security questionnaire",
              "Dear supplier, as part of our annual review we ask all vendors to complete "
              "the attached questionnaire.\n\nYou receive this message as a registered "
              "supplier. To unsubscribe from supplier notices, contact your account manager."),
      tags=("forwarded",)),
    S("action-needed", "Recruiting", "recruiting@example.com",
      "Response needed: interview availability next week",
      "We have three candidates for the platform role.\n\n"
      "Please send me the slots you can do next week, ideally two per day."),
    S("action-needed", "Marta Kowalczyk", "marta.kowalczyk@example.com",
      "Sign-off on release notes 4.2",
      "The release notes for 4.2 are attached.\n\nPlease approve them or send changes; "
      "they go out with the release on 6 January.",
      attachments=("release-notes-4.2.md",)),
    S("action-needed", "IT Helpdesk", "helpdesk@it.example.com",
      "Re: Laptop refresh",
      "Thanks, that model is in stock.\n\n"
      "Would you fill in the asset form so I can order it? The form is on the intranet.\n\n"
      "On Tue, 22 Dec 2026 at 09:14, Alex Rivera wrote:\n"
      "> My laptop is four years old, am I due a new one?",
      tags=("reply-chain",)),
    S("action-needed", "Access Governance", "access-review@example.com",
      "Quarterly access review",
      "The list of your direct reports' system access is ready.\n\n"
      "Go through it and mark anything that should be removed. The review closes on "
      "8 January.",
      tags=("no-keyword-subject", "no-keyword")),
    S("action-needed", "Travel Desk", "travel@example.com",
      "Reminder: passport copy for visa application",
      "The visa application for the March trip cannot be filed without your passport copy.\n\n"
      "You must upload it to the travel portal by 4 January 2027."),
    S("action-needed", "Facilities", "facilities@example.com",
      "Action required: confirm your delivery address",
      "The new chairs ship in the second week of January.\n\n"
      "Please confirm the delivery address for your team by replying to this message."),
    S("action-needed", "Chidi Eze", "chidi.eze@example.com",
      "Feedback on my draft?",
      "I finished the first version of the architecture proposal.\n\n"
      "Would you have time to read through it this week and tell me what you think?",
      tags=("no-keyword-subject",)),
    S("action-needed", "Jörg Müller", "joerg.mueller@example.com",
      "Bitte bestätigen: please confirm the Q1 training dates",
      "The trainer offered 12–13 January or 26–27 January for the Zürich team.\n\n"
      "Please confirm which dates work for you by the end of the week.",
      kind="html-b64", tags=("html-only", "non-ascii")),
    S("action-needed", "Finance Portal", "finance@example.com",
      "Expense report EX-2207 needs your approval",
      "Hannah Weiss submitted expense report EX-2207 (EUR 212.40).\n\n"
      "Please approve or reject it in the finance portal by 30 December 2026."),
]

INVOICE = [
    S("invoice", "Northwind Paper Accounts", "accounts@northwind-paper.example.com",
      "Invoice INV-3310 from Northwind Paper",
      "Hello,\n\nPlease find attached invoice INV-3310 for your November order.\n\n"
      "Amount due: EUR 318.00\nDue date: 12 January 2027",
      attachments=("invoice-INV-3310.pdf",)),
    S("invoice", "Kestrel Coffee Roasters", "orders@kestrel-coffee.example.com",
      "Your receipt from Kestrel Coffee Roasters",
      "Thank you for your order.\n\nReceipt number: 77120\n2 x House blend 1 kg: EUR 44.00\n"
      "Total paid: EUR 44.00",
      kind="html", tags=("html-only",)),
    S("invoice", "Cumulus Hosting Billing", "billing@cumulus-hosting.example.net",
      "Payment due: cloud hosting, December",
      "Your December usage has been calculated.\n\nAmount due: USD 1,204.77\n"
      "Payment will be taken from the card on file on 3 January 2027."),
    S("invoice", "Meridian Telecom", "statements@meridian-telecom.example.net",
      "Billing statement for account 55-1042",
      "Your billing statement for December is ready.\n\nBalance due: EUR 61.20\n"
      "Due date: 9 January 2027"),
    S("invoice", "Halden Electrical Accounts", "accounts@halden-electrical.example.net",
      "FINAL NOTICE: INVOICE 4471 OVERDUE!!!",
      "This is the third reminder for invoice 4471.\n\nAmount due: EUR 2,300.00\n\n"
      "Please pay immediately to avoid suspension of your account.",
      attachments=("invoice-4471.pdf",), tags=("looks-like-spam",)),
    S("invoice", "Bäckerei Grünwald", "buchhaltung@baeckerei-gruenwald.example.com",
      "Rechnung / Invoice Nr. 2026-118 – Bäckerei Grünwald",
      "Guten Tag,\n\nattached is our invoice for the December catering.\n\n"
      "Amount due: EUR 86,40\nPayable within 14 days.",
      attachments=("Rechnung-2026-118.pdf",), tags=("non-ascii",)),
    S("invoice", "Aldgate Card Services", "statements@aldgate-cards.example.com",
      "Your December statement is ready",
      "Your card statement for December is ready.\n\nTotal due: USD 412.18\n"
      "Minimum payment: USD 25.00\nPay by 10 January 2027.",
      tags=("no-keyword-subject",)),
    S("invoice", "Hannah Weiss", "hannah.weiss@example.com",
      "Fwd: Invoice 7781 - Halden Electrical",
      "For your records, the invoice is attached as a message. Nothing to do, it is paid.",
      kind="rfc822",
      forwarded=("Halden Electrical Accounts <accounts@halden-electrical.example.net>",
                 "Invoice 7781 - Halden Electrical",
                 "Invoice number 7781 for the rewiring work.\n\nAmount due: EUR 940.00\n"
                 "Due date: 20 December 2026"),
      tags=("forwarded",)),
    S("invoice", "Lumen Streaming", "receipts@lumen-streaming.example.com",
      "Receipt for your payment to Lumen Streaming",
      "We received your payment. Thank you.\n\nPlan: Standard, monthly\nTotal: USD 9.99\n"
      "Next payment: 23 January 2027",
      headers=LIST, tags=("list-headers",)),
    S("invoice", "Orchard Wholesale Treasury", "treasury@orchard-wholesale.example.com",
      "Remittance advice: payment of EUR 4,120.00",
      "We have paid EUR 4,120.00 to your account today.\n\n"
      "Invoices covered: INV-2991, INV-3004.\nValue date: 24 December 2026."),
    S("invoice", "Tollbridge Payments", "noreply@pay.tollbridge.example.net",
      "PAYMENT RECEIPT #88213",
      "Thank you for your payment of USD 6.50.\n\nCrossing: Eastgate bridge, 22 December "
      "2026.\nKeep this receipt for your records.",
      tags=("looks-like-spam",)),
    S("invoice", "Fernhill Garden Supplies", "sales@fernhill-garden.example.com",
      "Invoice #20417 for your order",
      "Thank you for your order.\n\nInvoice #20417\n3 x Cedar planter: EUR 135.00\n"
      "Total due: EUR 135.00\nPayment terms: 30 days.",
      kind="alt"),
    S("invoice", "Northwind Paper Accounts", "accounts@northwind-paper.example.com",
      "Credit note CN-104 against invoice INV-3187",
      "We have issued credit note CN-104 for the damaged boxes.\n\n"
      "It reduces invoice number INV-3187 by EUR 54.00. The new balance due is EUR 210.00.",
      attachments=("credit-note-CN-104.pdf",)),
    S("invoice", "Brightwater Energy", "billing@brightwater-energy.example.com",
      "Your electricity bill is ready",
      "Your bill for 20 November to 19 December is ready.\n\nAmount due: GBP 73.20\n"
      "It will be collected by direct debit on 4 January 2027.",
      kind="html-qp", tags=("html-only", "no-keyword-subject")),
    S("invoice", "Eastfield College Bursary", "bursary@eastfield-college.example.org",
      "Tuition fees: payment due 15 January",
      "The spring term fees are now payable.\n\nBalance due: GBP 1,850.00\n"
      "Due date: 15 January 2027"),
    S("invoice", "Oskar Lindgren", "oskar.lindgren@example.org",
      "Documents for December",
      "Please find attached.",
      attachments=("invoice_december.pdf", "receipt-december.pdf"),
      tags=("no-keyword-subject",)),
    S("invoice", "Cumulus Hosting Billing", "billing@cumulus-hosting.example.net",
      "Your invoice is attached - act now to avoid late fees!!!",
      "Invoice number CH-88104 is attached.\n\nAmount due: USD 1,180.40\n"
      "Pay within 7 days to avoid a late fee of 2%.",
      attachments=("invoice-CH-88104.pdf",), tags=("looks-like-spam",)),
    S("invoice", "Noor Haddad", "noor.haddad@example.org",
      "invoice for the logo work",
      "Hi Alex,\n\nhere's my invoice for the logo work - total due is 450. Bank details are "
      "on the PDF.\n\nThanks!\nNoor",
      attachments=("Invoice-014.pdf",)),
]

_FOOTER = "\n\nYou are receiving this because you signed up. Unsubscribe at any time."

NEWSLETTER = [
    S("newsletter", "The Weekly Build", "newsletter@weeklybuild.example.org",
      "The Weekly Build #88: faster test suites",
      "In this issue:\n- Why your test suite is slow\n- A field guide to cron\n"
      "- Reader question of the week" + _FOOTER,
      headers=LIST),
    S("newsletter", "Harbour Outfitters", "offers@harbour-outfitters.example.com",
      "URGENT: last chance - 50% off ends tonight",
      "Our winter sale ends at midnight.\n\nEverything in the outlet is half price. "
      "Shop the sale before it is gone." + _FOOTER,
      headers=LIST, tags=("looks-urgent",)),
    S("newsletter", "Plotline News", "news@plotline.example.com",
      "Critical update to our privacy policy",
      "We are updating our privacy policy on 1 February 2027.\n\n"
      "The main change is how long we keep usage logs. You do not need to do anything."
      + _FOOTER,
      tags=("looks-urgent",)),
    S("newsletter", "Fernhill Garden Supplies", "hello@fernhill-garden.example.com",
      "Winter planting ideas",
      "", kind="html",
      html="<html><head><title>Winter planting ideas</title><style>p{margin:0}</style></head>"
           "<body><p><a href=\"https://fernhill-garden.example.com/v/1\">View in browser</a></p>"
           "<h1>Winter planting ideas</h1><p>Five hardy plants that look good in January.</p>"
           "<table><tr><td>Hellebore</td><td>from EUR 6</td></tr>"
           "<tr><td>Witch hazel</td><td>from EUR 19</td></tr></table>"
           "<p>You get this email as a Fernhill customer. "
           "<a href=\"https://fernhill-garden.example.com/u\">Unsubscribe</a></p></body></html>",
      tags=("html-only",)),
    S("newsletter", "Trailhead Forum", "digest@trailhead-forum.example.org",
      "Your weekly digest from Trailhead Forum",
      "Top threads this week:\n1. Best winter routes under 10 km\n2. Boot repair, a guide\n"
      "3. Photo thread: December\n\nManage your preferences in your profile."),
    S("newsletter", "Café Société", "bonjour@cafe-societe.example.com",
      "Café Société – décembre newsletter",
      "Bonjour,\n\nthis month: a new winter menu, live jazz on Fridays and our holiday "
      "opening hours." + _FOOTER,
      headers=LIST, tags=("non-ascii",)),
    S("newsletter", "Plotline", "updates@plotline.example.com",
      "What's new in Plotline 3.2",
      "Plotline 3.2 is out.\n\n- Faster exports\n- Dark mode for the editor\n"
      "- Twelve bug fixes\n\nRead the full release notes on our site.",
      headers=LIST_ID),
    S("newsletter", "Automation Summit", "events@automation-summit.example.org",
      "ACT NOW: 3 seats left for the automation summit!!!",
      "Only three early-bird seats are left for the summit on 9 March 2027.\n\n"
      "Book today to keep the early-bird price." + _FOOTER,
      headers=LIST, tags=("looks-urgent", "looks-like-spam")),
    S("newsletter", "Millbrook Residents Association", "committee@millbrook-residents.example.org",
      "Community newsletter - December",
      "Dear neighbours,\n\nin this newsletter: the new recycling days, the result of the "
      "playground vote and a thank-you to the carol singers."),
    S("newsletter", "dev-list", "dev-list@lists.example.org",
      "[dev-list] Release candidate 2 available",
      "Release candidate 2 has been uploaded to the staging repository.\n\n"
      "Changes since RC1: two fixes in the scheduler, one in the docs.",
      headers=(("List-Id", "Developer list <dev-list.lists.example.org>"),
               ("Precedence", "list"))),
    S("newsletter", "Plotline Webinars", "webinars@plotline.example.com",
      "Reminder: webinar starts tomorrow",
      "Our webinar \"Charts that tell the truth\" starts tomorrow at 16:00 UTC.\n\n"
      "The joining link is in your calendar invitation." + _FOOTER,
      headers=LIST, tags=("looks-like-action",)),
    S("newsletter", "Ledgerly", "hello@ledgerly.example.com",
      "Invoice templates you'll love: 10 free designs",
      "We made ten new invoice templates for freelancers.\n\n"
      "Pick one, add your logo and send your next invoice in a minute." + _FOOTER,
      headers=LIST, tags=("looks-like-invoice",)),
    S("newsletter", "Uptime Journal", "editors@uptime-journal.example.org",
      "Outage postmortems: what we learned in 2026",
      "This month we read forty public outage postmortems so you do not have to.\n\n"
      "The three most common causes: expired certificates, bad config pushes and DNS."
      + _FOOTER,
      headers=LIST, tags=("looks-urgent",)),
    S("newsletter", "Kestrel Coffee Roasters", "club@kestrel-coffee.example.com",
      "New this month: a washed Ethiopian",
      "This month's coffee is a washed Ethiopian with notes of peach and jasmine.\n\n"
      "Club members get 10% off until the end of the month." + _FOOTER,
      kind="html-b64", headers=(("Precedence", "bulk"),), tags=("html-only",)),
    S("newsletter", "Aldgate Bank", "no-reply@aldgate-bank.example.com",
      "Your monthly account summary",
      "Here is what happened in your accounts in December: 14 payments in, 31 out.\n\n"
      "Log in to see the details. To change which summaries you get, manage your "
      "preferences in the app."),
    S("newsletter", "Eastfield Alumni", "alumni-news@eastfield-college.example.org",
      "Alumni news: winter edition",
      "In this edition: the new library opens, class of 2016 reunion photos and three "
      "alumni start-ups to watch.\n\nTo stop receiving these emails, update your profile.",
      tags=("no-keyword",)),
    S("newsletter", "Harbour Outfitters", "offers@harbour-outfitters.example.com",
      "Don't miss out: your cart is waiting",
      "", kind="html",
      html="<html><body><div><a href=\"https://harbour-outfitters.example.com/v/9\">View in "
           "browser</a></div><h2>Still thinking it over?</h2><div>The items in your cart are "
           "selling fast.</div><div><a href=\"https://harbour-outfitters.example.com/cart\">"
           "Return to your cart</a></div><div><small>Harbour Outfitters, 1 Quay Road. "
           "<a href=\"https://harbour-outfitters.example.com/u\">Unsubscribe</a></small></div>"
           "</body></html>",
      tags=("html-only",)),
    S("newsletter", "Meridian Telecom", "no-reply@meridian-telecom.example.net",
      "Could you spare 2 minutes? Tell us how we did",
      "You contacted our support team last week.\n\nCould you spare two minutes to rate the "
      "help you got? The survey has three questions." + _FOOTER,
      headers=LIST, tags=("looks-like-action",)),
]

SPAM = [
    S("spam-like", "International Prize Office", "claims@prize-office.example.net",
      "YOU HAVE WON 850,000 EUR",
      "Dear lucky winner,\n\nyour email address won 850,000 EUR in our annual draw. "
      "To claim your prize, send your full name and bank account details today."),
    S("spam-like", "Mr. Daniel Okoro", "d.okoro@private-office.example.net",
      "Confidential business proposal",
      "Dear friend,\n\nI am a bank officer and need a trusted partner to receive a wire "
      "transfer of 12.5 million USD. You keep 30%. Send me your bank account details to "
      "begin."),
    S("spam-like", "Euro Lottery Commission", "notify@euro-lottery-commission.example.net",
      "Lottery winning notification",
      "Your ticket number 44-7-19 won the second prize in the lottery.\n\n"
      "Contact our agent to claim. A small processing fee applies.",
      kind="html", tags=("html-only",)),
    S("spam-like", "Accounts Dept", "accounts@invoice-settle.example.net",
      "RE: your invoice",
      "Your invoice is overdue and has been passed to our legal team.\n\n"
      "To stop legal action, pay the processing fee by wire transfer today. Reply for the "
      "account number.",
      tags=("looks-like-invoice",)),
    S("spam-like", "Wíñner Çentre", "winners@winner-centre.example.net",
      "Çongratulations – you are our lucky winner",
      "You were chosen from 2 million addresses.\n\n"
      "You are our lucky winner of a new phone. Confirm your address within 24 hours.",
      header_encoding="raw8", tags=("non-ascii",)),
    S("spam-like", "Mail Security Team", "security@mail-verify.example.net",
      "URGENT!!! ACCOUNT SUSPENDED",
      "Your mailbox was suspended because of unusual activity.\n\n"
      "Verify your password immediately at http://mail-verify.example.net/login or the "
      "account will be deleted.",
      tags=("looks-urgent",)),
    S("spam-like", "Discount Pharmacy", "sales@cheap-meds.example.net",
      "Cheap meds, no prescription needed",
      "All the brands you know at 80% off. No prescription, discreet shipping worldwide.\n\n"
      "Order today and get 10 extra pills free.",
      tags=("no-keyword",)),
    S("spam-like", "Rewards Center", "gift@rewards-center.example.net",
      "You have been selected for a $500 gift card!!!",
      "Congratulations!!! You have been selected.\n\n"
      "Click the link to claim your prize before midnight."),
    S("spam-like", "Crypto Doubler", "team@crypto-doubler.example.net",
      "Double your bitcoin in 24 hours",
      "Send any amount of bitcoin to our wallet and get twice as much back in 24 hours. "
      "Guaranteed.\n\nOnly 100 places left - act now."),
    S("spam-like", "Barrister James Mensah", "j.mensah@chambers-law.example.net",
      "Inheritance of your late relative",
      "Dear beloved,\n\nI am the barrister of a late client who shares your surname. He left "
      "9.2 million USD. I will arrange the wire transfer once you send your bank account "
      "details and a copy of your passport."),
    S("spam-like", "Home Income System", "info@home-income.example.net",
      "MAKE $5000 A WEEK FROM HOME!!!",
      "No experience needed!!! Our members make $5000 a week from their kitchen table.\n\n"
      "Join today. To unsubscribe reply STOP."),
    S("spam-like", "Parcel Service", "tracking@parcel-redelivery.example.net",
      "Your parcel could not be delivered",
      "We tried to deliver your parcel today but nobody was home.\n\n"
      "Pay a processing fee of $1.99 to release it for redelivery: "
      "http://parcel-redelivery.example.net/pay"),
    S("spam-like", "National Lottery Board", "board@lottery-final-notice.example.net",
      "Final notification from the lottery commission",
      "This is the final notification of your lottery award of 1,000,000 GBP.\n\n"
      "Reply with your name, address and telephone number to start the claim.",
      kind="html-b64", tags=("html-only",)),
    S("spam-like", "HR Recruitment", "jobs@easy-hiring.example.net",
      "Work from home, earn big",
      "We are hiring payment assistants. You receive money and pass it on, keeping 10%.\n\n"
      "No interview. Send your bank account details to start this week."),
    S("spam-like", "Top Rank SEO", "sales@top-rank-seo.example.net",
      "Rank #1 on search engines, guaranteed",
      "Would you like more traffic? We put your website on page one in 30 days or you pay "
      "nothing.\n\nReply for a free audit.",
      tags=("no-keyword",)),
    S("spam-like", "Mailbox Administrator", "admin@quota-alert.example.net",
      "Final warning: your mailbox is full",
      "Your mailbox has used 99% of its storage.\n\n"
      "Click here within 24 hours to add free storage or incoming mail will be lost: "
      "http://quota-alert.example.net/upgrade",
      tags=("no-keyword",)),
    S("spam-like", "Good Luck Chain", "chain@good-luck-letters.example.net",
      "FW: FW: FW: you won't believe this!!!",
      forward("Forward this to 10 people in the next hour and you will be the next lucky "
              "winner!!!",
              "A friend <friend@good-luck-letters.example.net>",
              "FW: FW: you won't believe this!!!",
              "It worked for me. A man ignored it and lost everything.", style="outlook"),
      tags=("forwarded",)),
    S("spam-like", "Settlement Office", "office@fast-settlement.example.net",
      "Payment overdue - wire transfer required",
      "Our records show a payment of 3,400 USD is overdue.\n\n"
      "Make a wire transfer today. Send your bank account details and we will set it up "
      "for you.",
      attachments=("statement.pdf.exe",), tags=("looks-like-invoice",)),
]

PERSONAL = [
    S("personal", "Mina Park", "mina.park@example.org",
      "Dinner on Friday?",
      "We are trying the new Georgian place on Friday at 7. Jonas and Mei are coming too.\n\n"
      "Hope you can make it!"),
    S("personal", "Sofia Rivera", "sofia.rivera@example.org",
      "Happy birthday!",
      "Happy birthday, big brother! Hope the day is a good one.\n\nLove,\nSofia"),
    S("personal", "Jonas Berg", "jonas.berg@example.org",
      "Photos from the hike",
      "Here are the best ones from Saturday. The one at the summit came out great.",
      attachments=("summit.jpg", "ridge-panorama.jpg")),
    S("personal", "María José Ibáñez", "mariajose.ibanez@example.org",
      "¡Feliz año nuevo!",
      "¡Feliz año nuevo, Alex!\n\nHope you and the family are well. We think of you often.",
      header_encoding="latin1q", tags=("non-ascii",)),
    S("personal", "Mei Tanaka", "mei.tanaka@example.org",
      "Re: book recommendation",
      "I finished it last night and loved the ending. Thanks for the tip!\n\n"
      "On Sun, 20 Dec 2026 at 19:40, Alex Rivera wrote:\n"
      "> You should read it, please trust me on this one.\n"
      "> Could you lend me the other one when you are done?",
      tags=("reply-chain",)),
    S("personal", "Oskar Lindgren", "oskar.lindgren@example.org",
      "It's been a year - would you believe it?",
      "A whole year since we moved to Malmö. Would you believe it?\n\n"
      "The kids love the new school and I have finally learned to like herring.",
      kind="plain-latin1", tags=("non-ascii", "looks-like-action")),
    S("personal", "Dana Kim", "dana.kim@example.com",
      "Thanks for yesterday",
      "Just wanted to say thanks for covering the stand-up yesterday. It went well, I hear."),
    S("personal", "Jonas Berg", "jonas.berg@example.org",
      "Fwd: The Weekly Build #88: faster test suites",
      forward("Thought you'd enjoy the piece on cron in this one. No need to reply!",
              "The Weekly Build <newsletter@weeklybuild.example.org>",
              "The Weekly Build #88: faster test suites",
              "In this issue:\n- Why your test suite is slow\n- A field guide to cron\n\n"
              "You are receiving this because you signed up. Unsubscribe at any time."),
      tags=("forwarded",)),
    S("personal", "Mina Park", "mina.park@example.org",
      "running late",
      "Running 10 minutes late, see you there. Order me a coffee?",
      kind="html", tags=("html-only",)),
    S("personal", "Noor Haddad", "noor.haddad@example.org",
      "Congratulations on the new job!!!",
      "I just heard the news. So happy for you, you earned it.\n\nDrinks are on me next week.",
      tags=("looks-like-spam",)),
    S("personal", "Elena Rivera", "elena.rivera@example.org",
      "Mum's recipe",
      "Found it! Two cups of flour, one of sugar, three eggs and the zest of a lemon. "
      "Bake for forty minutes.\n\nShe says not to open the oven early."),
    S("personal", "Chidi Eze", "chidi.eze@example.com",
      "Lunch?",
      "Sushi at 12:30?"),
    S("personal", "Mei Tanaka", "mei.tanaka@example.org",
      "New number",
      "I dropped my phone in the lake, so I have a new number: 555-0199.\n\n"
      "Text me so I have yours again."),
    S("personal", "Rafael Duarte", "rafael.duarte@example.com",
      "Great talk today",
      "Really enjoyed your talk this afternoon, especially the part about flaky tests. "
      "A few people on my team said the same."),
    S("personal", "Elena Rivera", "elena.rivera@example.org",
      "Postcard from Lisbon",
      "Olá from Lisbon! The weather is perfect and the pastéis de nata are even better "
      "than you said.\n\nBack on the 2nd – see you then.",
      kind="plain-qp", tags=("non-ascii",)),
    S("personal", "Jonas Berg", "jonas.berg@example.org",
      "Weekend plans",
      "Nothing urgent, just wondering what you are up to this weekend. "
      "We might go to the coast if the weather holds.",
      tags=("looks-urgent",)),
    S("personal", "Sofia Rivera", "sofia.rivera@example.org",
      "Fwd: Fwd: family reunion photos",
      forward("Look at Dad's jumper in the third one. Uncle Pablo sent these on.",
              "Pablo Rivera <pablo.rivera@example.org>", "Fwd: family reunion photos",
              "Here are the photos from the reunion.\n\n> ---------- Forwarded message "
              "---------\n> From: Tía Carmen\n> The whole family in one picture, at last."),
      attachments=("reunion-1.jpg", "reunion-2.jpg", "reunion-3.jpg"),
      tags=("forwarded",)),
    S("personal", "Mina Park", "mina.park@example.org",
      "Running club: who's in on Sunday?",
      "Usual place, 9 o'clock, 8 km and then breakfast. Six of us so far."),
]

SPECS = URGENT + ACTION + INVOICE + NEWSLETTER + SPAM + PERSONAL
