"""QuickBooks Online — read-only by default; optional invoice/estimate creation with mandatory approval.

By design there is NO code here for payments, bill pay, transfers, deposits, journal entries, deleting,
voiding, or emailing documents. Edwin cannot move money even if asked.
"""
from __future__ import annotations

import json
import re

from .base import Tool, ToolContext, ToolResult, schema

READ_ENTITIES = {"Invoice", "Estimate", "Customer", "Vendor", "Bill", "Item", "Payment", "Account", "Purchase",
                 "SalesReceipt", "CreditMemo", "Employee", "Class", "Department", "Term", "TaxCode", "PurchaseOrder",
                 "BillPayment", "Deposit", "Transfer", "JournalEntry", "VendorCredit", "RefundReceipt", "TimeActivity"}
REPORTS = {"ProfitAndLoss", "BalanceSheet", "CashFlow", "AgedReceivables", "AgedReceivableDetail", "AgedPayables",
           "AgedPayableDetail", "CustomerSales", "CustomerIncome", "CustomerBalance", "VendorBalance",
           "VendorExpenses", "ItemSales", "TrialBalance", "GeneralLedger", "ProfitAndLossDetail", "TransactionList",
           "SalesByProduct" }


def _flatten_report(rep: dict) -> str:
    out = []
    h = rep.get("Header", {})
    out.append(f"{h.get('ReportName', '')} {h.get('StartPeriod', '')}→{h.get('EndPeriod', '')} ({h.get('Currency', '')})")
    cols = [c.get("ColTitle", "") for c in rep.get("Columns", {}).get("Column", [])]
    if any(cols):
        out.append(" | ".join(cols))

    def walk(rows, depth=0):
        for r in rows or []:
            pad = "  " * depth
            if r.get("Header"):
                out.append(pad + " | ".join(c.get("value", "") for c in r["Header"].get("ColData", [])))
            if r.get("ColData"):
                out.append(pad + " | ".join(c.get("value", "") for c in r["ColData"]))
            if r.get("Rows"):
                walk(r["Rows"].get("Row"), depth + 1)
            if r.get("Summary"):
                out.append(pad + " | ".join(c.get("value", "") for c in r["Summary"].get("ColData", [])))
    walk(rep.get("Rows", {}).get("Row"))
    return "\n".join(out)[:30000]


def tools(edwin) -> list[Tool]:
    def base() -> str:
        info = edwin.oauth.info("quickbooks")
        realm = info.get("realm_id")
        if not realm:
            raise RuntimeError("QuickBooks isn't connected (no company ID). Connect it in Settings → Integrations.")
        host = ("https://sandbox-quickbooks.api.intuit.com" if edwin.settings.quickbooks_environment == "sandbox"
                else "https://quickbooks.api.intuit.com")
        return f"{host}/v3/company/{realm}"

    async def api(method: str, path: str, **kw):
        tok = await edwin.oauth.access_token("quickbooks")
        r = await edwin.http.request(method, base() + path, timeout=40,
                                     headers={"Authorization": f"Bearer {tok}", "Accept": "application/json",
                                              "Content-Type": "application/json"}, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"QuickBooks {r.status_code}: {r.text[:500]}")
        return r.json()

    async def query(entity: str, where: str = "", order: str = "", limit: int = 50) -> list[dict]:
        q = f"select * from {entity}"
        if where:
            q += f" where {where}"
        if order:
            q += f" orderby {order}"
        q += f" maxresults {min(int(limit), 1000)}"
        d = await api("GET", "/query", params={"query": q})
        return d.get("QueryResponse", {}).get(entity, [])

    async def qb_query(a, ctx):
        ent = a["entity"]
        if ent not in READ_ENTITIES:
            return ToolResult(f"Entity must be one of {sorted(READ_ENTITIES)}", is_error=True)
        where = a.get("where", "")
        if re.search(r";|--|\b(update|delete|insert)\b", where, re.I):
            return ToolResult("Invalid filter.", is_error=True)
        rows = await query(ent, where, a.get("order", ""), a.get("max", 50))
        if not rows:
            return "No records."
        if a.get("full"):
            return json.dumps(rows, indent=1)[:30000]
        out = []
        for r in rows:
            if ent in ("Invoice", "Estimate", "SalesReceipt", "CreditMemo"):
                out.append(f"#{r.get('DocNumber', r['Id'])} {r.get('TxnDate')} {r.get('CustomerRef', {}).get('name')} "
                           f"total ${r.get('TotalAmt', 0):,.2f}" + (f" balance ${r.get('Balance', 0):,.2f}" if 'Balance' in r else "")
                           + (f" due {r['DueDate']}" if r.get("DueDate") else "") + (f" status {r['TxnStatus']}" if r.get("TxnStatus") else ""))
            elif ent in ("Customer", "Vendor"):
                out.append(f"{r.get('DisplayName')} (id {r['Id']}) balance ${r.get('Balance', 0):,.2f} "
                           f"{r.get('PrimaryEmailAddr', {}).get('Address', '')}")
            elif ent == "Bill":
                out.append(f"Bill {r.get('DocNumber', r['Id'])} {r.get('VendorRef', {}).get('name')} ${r.get('TotalAmt', 0):,.2f} "
                           f"balance ${r.get('Balance', 0):,.2f} due {r.get('DueDate')}")
            elif ent == "Item":
                out.append(f"{r.get('Name')} ({r.get('Type')}) price ${r.get('UnitPrice', 0):,.2f} id {r['Id']}")
            elif ent == "Account":
                out.append(f"{r.get('Name')} [{r.get('AccountType')}] balance ${r.get('CurrentBalance', 0):,.2f}")
            else:
                out.append(json.dumps({k: v for k, v in r.items() if k not in ("MetaData", "Line")}, default=str)[:400])
        return "\n".join(out)

    async def qb_report(a, ctx):
        rep = a["report"]
        if rep not in REPORTS:
            return ToolResult(f"Report must be one of {sorted(REPORTS)}", is_error=True)
        params = {k: a[k] for k in ("start_date", "end_date", "date_macro", "summarize_column_by", "accounting_method")
                  if a.get(k)}
        d = await api("GET", f"/reports/{rep}", params=params)
        return _flatten_report(d)

    async def qb_company(a, ctx):
        info = edwin.oauth.info("quickbooks")
        d = await api("GET", f"/companyinfo/{info['realm_id']}")
        c = d.get("CompanyInfo", {})
        return f"{c.get('CompanyName')} · {c.get('LegalName', '')} · FY starts {c.get('FiscalYearStartMonth')} · {c.get('Country')}"

    # ── creation (opt-in, always approved) ──────────────────────────
    async def _resolve(kind: str, a: dict) -> tuple[dict, list[dict], float, str]:
        name = a["customer"].replace("'", "\\'")
        cust = await query("Customer", f"DisplayName = '{name}'", limit=1) or \
            await query("Customer", f"DisplayName LIKE '%{name}%'", limit=5)
        if not cust:
            raise RuntimeError(f"No QuickBooks customer matching '{a['customer']}'. Create the customer in QuickBooks first.")
        if len(cust) > 1:
            raise RuntimeError("Several customers match: " + ", ".join(c["DisplayName"] for c in cust) + ". Be specific.")
        cust = cust[0]
        lines, total, preview = [], 0.0, []
        default_item = None
        for ln in a["lines"]:
            qty = float(ln.get("qty", 1))
            rate = float(ln.get("rate", ln.get("amount", 0)))
            amt = round(float(ln.get("amount", qty * rate)), 2)
            item = None
            if ln.get("item"):
                nm = ln["item"].replace("'", "\\'")
                it = await query("Item", f"Name = '{nm}'", limit=1)
                item = it[0] if it else None
            if item is None:
                if default_item is None:
                    di = await query("Item", "Name = 'Services'", limit=1) or await query("Item", "Type = 'Service'", limit=1)
                    if not di:
                        raise RuntimeError("No product/service item found. Create a 'Services' item in QuickBooks.")
                    default_item = di[0]
                item = default_item
            lines.append({"DetailType": "SalesItemLineDetail", "Amount": amt, "Description": ln.get("description", ""),
                          "SalesItemLineDetail": {"ItemRef": {"value": item["Id"], "name": item["Name"]},
                                                  "Qty": qty, "UnitPrice": rate}})
            total += amt
            preview.append(f"  • {ln.get('description', item['Name'])} — {qty:g} × ${rate:,.2f} = ${amt:,.2f}  [{item['Name']}]")
        text = (f"{kind} for {cust['DisplayName']}\n" + "\n".join(preview) + f"\nTOTAL (before tax): ${total:,.2f}"
                + (f"\nDue: {a['due_date']}" if a.get("due_date") else "") + (f"\nMemo: {a['memo']}" if a.get("memo") else "")
                + "\n\nIt will be created in QuickBooks but NOT emailed to the customer.")
        return cust, lines, total, text

    async def _create(kind: str, a: dict, ctx: ToolContext):
        if not edwin.settings.quickbooks_allow_create:
            return ToolResult("Creating documents is switched off. The owner can enable 'Allow creating invoices & "
                              "estimates' in Settings → Integrations → QuickBooks.", is_error=True)
        cust, lines, total, text = await _resolve(kind, a)
        if not await ctx.confirm(f"Create QuickBooks {kind.lower()}", text):
            return ToolResult("User declined.", is_error=True)
        body = {"CustomerRef": {"value": cust["Id"]}, "Line": lines}
        if a.get("due_date") and kind == "Invoice":
            body["DueDate"] = a["due_date"]
        if a.get("expiration_date") and kind == "Estimate":
            body["ExpirationDate"] = a["expiration_date"]
        if a.get("memo"):
            body["CustomerMemo"] = {"value": a["memo"]}
        if a.get("txn_date"):
            body["TxnDate"] = a["txn_date"]
        d = await api("POST", f"/{kind.lower()}", json=body)
        doc = d.get(kind, {})
        edwin.db.log("quickbooks_create", {"kind": kind, "id": doc.get("Id"), "total": doc.get("TotalAmt")})
        return (f"{kind} #{doc.get('DocNumber', doc.get('Id'))} created for {cust['DisplayName']}: total "
                f"${doc.get('TotalAmt', total):,.2f}. Not sent — review and send it from QuickBooks.")

    async def qb_invoice(a, ctx):
        return await _create("Invoice", a, ctx)

    async def qb_estimate(a, ctx):
        return await _create("Estimate", a, ctx)

    line = {"type": "object", "properties": {"description": {"type": "string"}, "qty": {"type": "number"},
                                              "rate": {"type": "number"}, "amount": {"type": "number"},
                                              "item": {"type": "string", "description": "QuickBooks product/service name"}}}
    doc = {"customer": {"type": "string"}, "lines": {"type": "array", "items": line}, "memo": {"type": "string"},
           "txn_date": {"type": "string"}}
    Q = dict(group="quickbooks")
    return [
        Tool("quickbooks_query", "Look up QuickBooks records (read-only). entity e.g. Invoice, Estimate, Customer, Bill, "
             "Item, Account, Payment. where uses QuickBooks query syntax, e.g. \"Balance > '0'\", "
             "\"TxnDate >= '2026-01-01'\", \"DisplayName LIKE '%Acme%'\".",
             schema({"entity": {"type": "string"}, "where": {"type": "string"}, "order": {"type": "string"},
                     "max": {"type": "integer"}, "full": {"type": "boolean"}}, ["entity"]), qb_query, **Q),
        Tool("quickbooks_report", "Run a QuickBooks report: ProfitAndLoss, BalanceSheet, CashFlow, AgedReceivables, "
             "AgedPayables, CustomerSales, ItemSales, VendorExpenses, TrialBalance… date_macro e.g. 'This Month', "
             "'Last Quarter', 'This Fiscal Year-to-date'.",
             schema({"report": {"type": "string"}, "start_date": {"type": "string"}, "end_date": {"type": "string"},
                     "date_macro": {"type": "string"}, "summarize_column_by": {"type": "string"},
                     "accounting_method": {"type": "string", "enum": ["Cash", "Accrual"]}}, ["report"]), qb_report, **Q),
        Tool("quickbooks_company", "Company info for the connected QuickBooks file.", schema({}), qb_company, **Q),
        Tool("quickbooks_create_invoice", "Prepare an invoice in QuickBooks. The user sees every line and the total "
             "and must approve; it is NOT emailed. Only works if the owner enabled creation.",
             schema({**doc, "due_date": {"type": "string"}}, ["customer", "lines"]), qb_invoice, min_role="owner", **Q),
        Tool("quickbooks_create_estimate", "Prepare an estimate/quote in QuickBooks (approval required; not emailed).",
             schema({**doc, "expiration_date": {"type": "string"}}, ["customer", "lines"]), qb_estimate,
             min_role="owner", **Q),
    ]
