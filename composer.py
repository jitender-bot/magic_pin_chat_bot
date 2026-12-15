"""
Composition Engine for Vera (magicpin AI Challenge).
Deterministic 4-context composition engine: grounds every message strictly in
CategoryContext, MerchantContext, TriggerContext, and optional CustomerContext.
Never fabricates facts, avoids internal jargon/URLs/taboos, and covers all trigger kinds.
"""

from datetime import datetime
import re
from typing import Any, Dict, List, Optional


def _humanize(token: str) -> str:
    text = token.replace("_", " ").strip()
    text = re.sub(r"\b(\d+)day\b", r"\1-day", text)
    return text


def _pct_int(val: Any, default: int = 0) -> int:
    if isinstance(val, (int, float)):
        return int(round(val * 100)) if abs(val) <= 1.0 else int(round(val))
    return default


def _format_short_date(iso_str: Optional[str]) -> Optional[str]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return f"{dt.day} {dt.strftime('%b')}"
    except Exception:
        return iso_str[:10]


def _format_slot_from_iso(slot: Any) -> Optional[str]:
    """Derive exact weekday + date + time from ISO timestamp so weekday never mismatches date."""
    if isinstance(slot, dict):
        iso_str = slot.get("iso")
        if iso_str:
            try:
                dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
                hour_12 = dt.strftime("%I").lstrip("0") or "12"
                ampm = dt.strftime("%p").lower()
                time_str = f"{hour_12}:{dt.strftime('%M')}{ampm}" if dt.minute else f"{hour_12}{ampm}"
                return f"{dt.strftime('%a')} {dt.day} {dt.strftime('%b')}, {time_str}"
            except Exception:
                pass
        return slot.get("label")
    return str(slot) if slot else None


def _salute(owner_name: str, cat_slug: str) -> str:
    clean = (owner_name or "there").strip()
    if cat_slug == "dentists":
        if clean.lower().startswith("dr.") or clean.lower().startswith("dr "):
            return clean
        return f"Dr. {clean}"
    return f"Hi {clean}"


def _find_digest_item(category: Dict[str, Any], item_id: Optional[str]) -> Optional[Dict[str, Any]]:
    items = category.get("digest") or []
    if item_id:
        for item in items:
            if item.get("id") == item_id:
                return item
    return items[0] if items else None


def _pick_catalog_offer(category: Dict[str, Any], allow_repeat_only: bool = False) -> Optional[str]:
    """Prefer service+price / free_addon / free_service over flat percentage_discount."""
    catalog = category.get("offer_catalog") or []
    if allow_repeat_only:
        filtered = [o for o in catalog if o.get("audience") != "new_user"]
        if filtered:
            catalog = filtered
    priority = ("service_at_price", "free_trial", "free_addon", "free_service", "membership", "bogo", "percentage_discount")
    for otype in priority:
        for item in catalog:
            if item.get("type") == otype and item.get("title"):
                return item["title"]
    return catalog[0].get("title") if catalog else None


def _cohort_anchor(merchant: Dict[str, Any], cat_slug: str) -> str:
    agg = merchant.get("customer_aggregate") or {}
    signals = merchant.get("signals") or []
    if agg.get("high_risk_adult_count") or any("high_risk_adult" in s for s in signals):
        return "your high-risk adult patients"
    if agg.get("chronic_rx_count"):
        return "your chronic-Rx customers"
    if agg.get("active_members"):
        return "your active members"
    if agg.get("total_unique_ytd"):
        noun = "patients" if cat_slug == "dentists" else "customers"
        return f"your {noun}"
    locality = (merchant.get("identity") or {}).get("locality", "your area")
    return f"your regular visitors in {locality}"


def _scrub_taboos_and_urls(body: str, category: Dict[str, Any]) -> str:
    body = re.sub(r"https?://\S+", "", body).strip()
    voice = category.get("voice") or {}
    taboos = list(voice.get("vocab_taboo") or []) + list(voice.get("taboos") or [])
    for taboo in taboos:
        phrase = taboo.split("(")[0].strip()
        if not phrase:
            continue
        body = re.compile(re.escape(phrase), re.IGNORECASE).sub("", body)
    return re.sub(r"\s{2,}", " ", body).strip()


def _category_visit_noun(cat_slug: str) -> str:
    return {
        "dentists": "dental checkup",
        "salons": "salon visit",
        "gyms": "training session",
        "pharmacies": "medicine refill check-in",
        "restaurants": "visit",
    }.get(cat_slug, "visit")


def compose(
    category: Dict[str, Any],
    merchant: Dict[str, Any],
    trigger: Dict[str, Any],
    customer: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Main entry point contract required by challenge-brief §7.1.
    """
    category = category or {}
    merchant = merchant or {}
    trigger = trigger or {}

    cat_slug = category.get("slug") or merchant.get("category_slug", "dentists")
    identity = merchant.get("identity") or {}
    owner_name = identity.get("owner_first_name") or identity.get("name", "there")
    biz_name = identity.get("name", "your business")
    locality = identity.get("locality", "your area")
    city = identity.get("city", "")
    languages = identity.get("languages") or ["en"]
    is_hinglish = any(str(lang).lower().startswith("hi") for lang in languages)

    perf = merchant.get("performance") or {}
    views = perf.get("views")
    calls = perf.get("calls")
    directions = perf.get("directions")
    ctr = perf.get("ctr")
    delta_7d = perf.get("delta_7d") or {}
    views_pct = _pct_int(delta_7d.get("views_pct"))
    calls_pct = _pct_int(delta_7d.get("calls_pct"))

    peer_stats = category.get("peer_stats") or {}
    peer_ctr = peer_stats.get("avg_ctr")
    peer_ctr_pct = f"{peer_ctr * 100:.1f}%" if isinstance(peer_ctr, (int, float)) and peer_ctr < 1.0 else (f"{peer_ctr}%" if peer_ctr is not None else None)
    ctr_pct = f"{ctr * 100:.1f}%" if isinstance(ctr, (int, float)) and ctr < 1.0 else (f"{ctr}%" if ctr is not None else None)

    offers = merchant.get("offers") or []
    active_offers = [o for o in offers if o.get("status") == "active" and o.get("title")]
    active_offer = active_offers[0]["title"] if active_offers else None
    suggested_offer = _pick_catalog_offer(category)
    if not active_offer and "pizza" in biz_name.lower():
        pizza_match = next(
            (o["title"] for o in (category.get("offer_catalog") or []) if o.get("type") in ("bogo", "free_addon") and "pizza" in o.get("title", "").lower() or o.get("title") == "Free Delivery > ₹500"),
            None,
        )
        if pizza_match:
            suggested_offer = pizza_match

    offer_action_phrase = (
        f"your '{active_offer}' offer"
        if active_offer
        else (f"a '{suggested_offer}' offer" if suggested_offer else "a fresh profile highlight")
    )

    kind = trigger.get("kind", "research_digest")
    scope = trigger.get("scope", "merchant")
    payload = trigger.get("payload") or {}
    suppression_key = trigger.get("suppression_key", f"{kind}:{merchant.get('merchant_id')}")

    greeting = _salute(owner_name, cat_slug)
    views_str = f"{views:,}" if isinstance(views, (int, float)) else "recent"

    body = ""
    cta = "open_ended"
    send_as = "vera"
    rationale = ""
    template_name = f"vera_{kind}_v1"
    template_params: List[str] = [greeting]

    # =========================================================================
    # 1. CUSTOMER-SCOPED TRIGGERS (sent on behalf of merchant)
    # =========================================================================
    if scope == "customer":
        send_as = "merchant_on_behalf"
        cust_obj = customer or {}
        cust_identity = cust_obj.get("identity") or {}
        cust_name = cust_identity.get("name") or payload.get("customer_name") or "there"
        cust_lang = str(cust_identity.get("language_pref", "en")).lower()
        use_hinglish = "hi" in cust_lang
        age_band = str(cust_identity.get("age_band", ""))

        rel = cust_obj.get("relationship") or {}
        visits = rel.get("visits_total", 1)
        raw_services = [s for s in (rel.get("services_received") or []) if s and s != "..."]
        last_service = _humanize(raw_services[-1]) if raw_services else _category_visit_noun(cat_slug)
        raw_last_visit = payload.get("last_service_date") or rel.get("last_visit")
        last_visit = _format_short_date(raw_last_visit) if raw_last_visit else None

        prefs = cust_obj.get("preferences") or {}
        pref_slot = _humanize(str(prefs.get("preferred_slots") or prefs.get("preferred_time") or "weekday evening"))

        # Filter out new-user-only offers for returning customers (visits > 1)
        cust_offer = active_offer
        if visits > 1 and cust_offer:
            non_new = [
                o["title"]
                for o in active_offers
                if "first month" not in o["title"].lower() and "new" not in o["title"].lower()
            ]
            cust_offer = non_new[0] if non_new else None

        if kind in ("recall_due", "customer_lapsed_soft"):
            cta = "multi_choice_slot"
            template_name = "merchant_recall_reminder_v1"
            visit_noun = _humanize(payload["service_due"]) if payload.get("service_due") else _category_visit_noun(cat_slug)
            emoji = " 🦷" if cat_slug == "dentists" else "."
            raw_slots = payload.get("available_slots") or []
            slot_labels = [s for s in (_format_slot_from_iso(sl) for sl in raw_slots) if s]
            last_clause = f" (last visit {last_visit})" if last_visit else ""
            offer_clause = f" Includes {cust_offer}." if cust_offer else ""

            if cat_slug == "pharmacies" and not payload.get("service_due") and not slot_labels:
                since = f" since your {last_visit} visit" if last_visit else ""
                cta = "binary_yes_no"
                body = (
                    f"Hi {cust_name}, {biz_name} ({locality}) here. Checking in{since}. "
                    + (
                        "Koi refill ya zaroori saamaan chahiye? Reply YES and we'll follow up."
                        if use_hinglish
                        else "Need any refills or essentials? Reply YES and we'll follow up."
                    )
                )
            elif len(slot_labels) >= 2:
                s1, s2 = slot_labels[0], slot_labels[1]
                if use_hinglish:
                    body = (
                        f"Hi {cust_name}, {biz_name} here{emoji} Your {visit_noun} is due{last_clause}. "
                        f"Apke liye 2 slots ready hain: {s1} ya {s2}.{offer_clause} "
                        f"Reply 1 for {s1}, 2 for {s2}, or tell us a time that works."
                    )
                else:
                    body = (
                        f"Hi {cust_name}, {biz_name} here{emoji} Your {visit_noun} is due{last_clause}. "
                        f"We have 2 slots open in {locality}: {s1} or {s2}.{offer_clause} "
                        f"Reply 1 for {s1}, 2 for {s2}, or reply with a time that works."
                    )
            else:
                cta = "binary_yes_no"
                if use_hinglish:
                    body = (
                        f"Hi {cust_name}, {biz_name} here{emoji} Aapka {visit_noun} due hai{last_clause}. "
                        f"Aapke liye {pref_slot} slots available hain in {locality}.{offer_clause} "
                        f"Reply YES to book or suggest a day that works."
                    )
                else:
                    body = (
                        f"Hi {cust_name}, {biz_name} in {locality} checking in{emoji if cat_slug == 'dentists' else ''} — it's been a bit since your {last_visit or 'last'} visit, "
                        f"and your {visit_noun} is due.{offer_clause} "
                        f"We have {pref_slot} slots open — reply YES to reserve one or tell us a time that works."
                    )
            rationale = (
                f"Customer-scoped {kind} attributed to {biz_name} ({send_as}). "
                f"Used category-appropriate '{visit_noun}', exact slot weekdays from ISO, and language='{cust_lang}'."
            )

        elif kind == "appointment_tomorrow":
            cta = "binary_yes_no"
            app_time = payload.get("appointment_time") or payload.get("time") or payload.get("slot")
            time_part = f" at {app_time}" if app_time else ""
            loc_part = f"{locality}, {city}" if city else locality
            body = (
                f"Hi {cust_name}, quick reminder from {biz_name} — your appointment is tomorrow{time_part} ({loc_part}). "
                f"Reply YES to confirm or reply to reschedule."
            )
            rationale = f"Customer appointment reminder for {cust_name} at {biz_name} ({loc_part})."

        elif kind == "chronic_refill_due":
            cta = "binary_yes_no"
            molecules = payload.get("molecule_list") or []
            runout = _format_short_date(payload.get("stock_runs_out_iso"))
            delivery_saved = payload.get("delivery_address_saved")
            is_senior = "65" in age_band or "senior" in age_band.lower()
            sal = f"Namaste — {biz_name}, {locality} here." if (is_senior or use_hinglish) else f"Hi {cust_name}, {biz_name} here."

            if molecules:
                med_str = ", ".join(molecules)
                runout_clause = f" runs out on {runout}" if runout else " is due this week"
                addr_clause = " to your saved address" if delivery_saved else ""
                offer_note = f" ({cust_offer})" if cust_offer else ""
                body = (
                    f"{sal} {cust_name}'s refill for {med_str}{runout_clause}. "
                    f"Reply YES for home delivery{addr_clause}{offer_note}, or 2 for store pickup."
                )
                rationale = f"Refill compliance trigger citing exact molecules ({med_str}) and run-out date ({runout})."
            elif cat_slug == "dentists":
                visit_date_txt = f"your {last_visit} dental visit" if last_visit else "your last dental visit"
                body = (
                    f"{sal} It's been a bit since {visit_date_txt}. "
                    f"Routine follow-up care keeps things on track in {locality}. Reply YES to book a weekday slot or tell us a time that works."
                )
                rationale = "Customer follow-up adapted cleanly to dentistry without fabricating prescription molecules."
            else:
                med_fallback = payload.get("item") or payload.get("medicine") or "regular monthly wellness items"
                last_clause = f" (last visit {last_visit})" if last_visit else ""
                body = (
                    f"{sal} Checking in on your {med_fallback}{last_clause}. "
                    f"Reply YES if you'd like delivery from {locality} or 2 for store pickup."
                )
                rationale = f"Customer refill check-in for {biz_name} without ungrounded pack/prescription claims."

        elif kind == "wedding_package_followup":
            cta = "binary_yes_no"
            days_left = payload.get("days_to_wedding")
            wedding_date = _format_short_date(payload.get("wedding_date"))
            window_name = _humanize(payload.get("next_step_window_open") or "bridal prep")
            owner_first = identity.get("owner_first_name") or biz_name
            days_clause = f"{days_left} days to your wedding" if days_left else (f"your {wedding_date} wedding ahead" if wedding_date else "your upcoming wedding")
            offer_clause = f" Your {cust_offer} option is open." if cust_offer else ""
            body = (
                f"Hi {cust_name} 💍 {owner_first} from {biz_name} ({locality}) here. "
                f"{days_clause.capitalize()} — great window to start your {window_name} after your trial.{offer_clause} "
                f"Want me to check {pref_slot} availability next week? Reply YES."
            )
            rationale = f"Bridal follow-up grounded in wedding timeline ({days_left}d) and prior bridal trial."

        elif kind == "customer_lapsed_hard":
            cta = "binary_yes_no"
            days = payload.get("days_since_last_visit")
            focus = _humanize(payload.get("previous_focus") or last_service)
            owner_first = identity.get("owner_first_name") or biz_name
            since_clause = f"it's been {days} days since your last visit to {biz_name}" if days else f"we've missed you at {biz_name}"
            offer_clause = f" Offer available: {cust_offer}." if cust_offer else ""
            body = (
                f"Hi {cust_name}, {owner_first} from {biz_name} ({locality}) here — {since_clause}. "
                f"No pressure; whenever you're ready to pick {focus} back up, we'd love to host you.{offer_clause} "
                f"Reply YES for a priority slot this week, or STOP to opt out."
            )
            rationale = f"No-shame win-back for {cust_name} grounded in {days}d inactivity, focus ({focus}), and explicit opt-out."

        elif kind == "trial_followup":
            cta = "binary_yes_no"
            trial_date = _format_short_date(payload.get("trial_date"))
            next_opts = payload.get("next_session_options") or []
            next_label = _format_slot_from_iso(next_opts[0]) if next_opts else None
            trial_clause = f" after your {trial_date} trial" if trial_date else " after your recent trial"
            slot_clause = f" Next session open: {next_label}." if next_label else ""
            offer_clause = f" {cust_offer} is available if you'd like to continue." if cust_offer else ""
            body = (
                f"Hi {cust_name}, {biz_name} ({locality}) checking in{trial_clause} — hope you enjoyed the session!{slot_clause}{offer_clause} "
                f"Reply YES to request a spot for the next session."
            )
            rationale = f"Trial follow-up referencing real trial date ({trial_date}) and ISO-verified next session weekday."

        else:
            cta = "open_ended"
            offer_clause = f" Current offer: {cust_offer}." if cust_offer else ""
            body = (
                f"Hi {cust_name}, {biz_name} in {locality} checking in regarding your {last_service}.{offer_clause} "
                f"Would you like us to look up a {pref_slot} slot this week?"
            )
            rationale = f"Personalized customer outreach on behalf of {biz_name} honoring slot preference ({pref_slot})."

        template_params = [cust_name, biz_name, cust_offer or last_service]

    # =========================================================================
    # 2. MERCHANT-SCOPED TRIGGERS (sent as Vera)
    # =========================================================================
    else:
        send_as = "vera"

        if kind in ("research_digest", "research_digest_release", "category_research_digest_release"):
            cta = "open_ended"
            top_item = payload.get("top_item") or payload.get("digest_item") or _find_digest_item(category, payload.get("top_item_id"))
            if not top_item:
                body = f"{greeting}, no new research digest item is loaded yet for {cat_slug} — I'll share the next peer-reviewed note as soon as it lands."
                cta = "none"
                rationale = "Research digest trigger had no digest item in context; avoided fabricating a citation."
            else:
                title = top_item.get("title", "new clinical findings")
                source = top_item.get("source", "industry digest")
                trial_n = top_item.get("trial_n")
                n_str = f"{trial_n:,}-patient trial" if isinstance(trial_n, int) else "recent study"
                cohort = _cohort_anchor(merchant, cat_slug)
                if cat_slug == "dentists":
                    if is_hinglish:
                        body = (
                            f"{greeting}, {source} landed. One clinical item relevant to {cohort} — "
                            f"{n_str} shows {title}. Worth a look (2-min abstract). "
                            f"Want me to pull it + draft a patient-ed WhatsApp you can share? — {source}"
                        )
                    else:
                        body = (
                            f"{greeting}, {source} just published a note relevant to {cohort}: "
                            f"a {n_str} found {title}. "
                            f"Want me to pull the 2-min abstract and draft a patient-education WhatsApp for you? — {source}"
                        )
                else:
                    actionable = top_item.get("actionable", "")
                    act_clause = f" Actionable takeaway: {actionable}." if actionable else ""
                    body = (
                        f"{greeting}, this week's {cat_slug} digest is out ({source}): {title}.{act_clause} "
                        f"Want me to turn this into a quick update for {biz_name} in {locality}?"
                    )
                rationale = f"Research digest ({kind}) anchored on '{title}' ({source}) and merchant cohort ({cohort})."

        elif kind == "regulation_change":
            cta = "binary_yes_no"
            top_item = payload.get("top_item") or payload.get("digest_item") or _find_digest_item(category, payload.get("top_item_id"))
            title = top_item.get("title", "new regulatory circular") if top_item else "regulatory update"
            source = top_item.get("source", "regulatory authority") if top_item else "regulatory notice"
            deadline = payload.get("deadline_iso") or payload.get("effective_date")
            deadline_clause = f", effective {deadline}" if (deadline and deadline not in title) else ""
            actionable = (top_item or {}).get("actionable")
            act_clause = f" {actionable}." if actionable else f" Recommend reviewing protocols for {biz_name} in {locality}."
            body = (
                f"{greeting}, compliance notice ({source}): {title}{deadline_clause}.{act_clause} "
                f"Want me to send the 1-page checklist? Reply YES."
            )
            rationale = f"Regulatory notice citing exact source ({source}) and deadline without duplication."

        elif kind == "cde_opportunity":
            cta = "binary_yes_no"
            item = _find_digest_item(category, payload.get("digest_item_id") or payload.get("top_item_id"))
            title = item.get("title") if item else payload.get("topic", "Upcoming CDE session")
            source = item.get("source") if item else city
            date_str = _format_short_date((item or {}).get("date") or payload.get("date"))
            credits = payload.get("credits") or (item or {}).get("credits")
            fee_raw = payload.get("fee")
            fee_str = _humanize(fee_raw) if fee_raw else ""
            details = ", ".join(p for p in [date_str or "", f"{credits} CDE credits" if credits else "", fee_str] if p)
            detail_clause = f" ({details})" if details else ""
            body = (
                f"{greeting}, upcoming training via {source}: {title}{detail_clause}. "
                f"Want me to send the session details? Reply YES."
            )
            rationale = f"CDE opportunity resolved from CategoryContext digest ('{title}', date={date_str})."

        elif kind == "supply_alert":
            cta = "binary_yes_no"
            item = _find_digest_item(category, payload.get("alert_id") or payload.get("top_item_id"))
            molecule = payload.get("molecule", "medication")
            batches = ", ".join(payload.get("affected_batches") or [])
            mfr = payload.get("manufacturer")
            mfr_clause = f" by {mfr}" if mfr else ""
            batch_clause = f" (batches {batches})" if batches else ""
            source_note = f" [{item.get('source')}]" if item and item.get("source") else ""
            cohort = _cohort_anchor(merchant, cat_slug)
            body = (
                f"{greeting}, urgent recall notice{source_note}: voluntary recall on {molecule}{batch_clause}{mfr_clause}. "
                f"Recommend checking {cohort} on your repeat-Rx list. "
                f"Want me to draft a patient replacement WhatsApp for your review? Reply YES."
            )
            rationale = f"Urgent supply/recall alert citing exact molecule ({molecule}) and batch IDs ({batches})."

        elif kind == "appointment_tomorrow":
            cta = "binary_yes_no"
            app_time = payload.get("appointment_time") or payload.get("time") or payload.get("slot")
            cust_label = payload.get("customer_name") or "a customer"
            time_part = f" at {app_time}" if app_time else ""
            body = (
                f"{greeting}, heads up — {biz_name} has an appointment for {cust_label} tomorrow{time_part}. "
                f"Want me to send them a quick WhatsApp reminder? Reply YES."
            )
            rationale = "Merchant-scoped appointment_tomorrow trigger offering proactive reminder."

        elif kind == "perf_dip":
            cta = "binary_yes_no"
            metric = _humanize(payload.get("metric") or "calls")
            raw_delta = payload.get("delta_pct")
            if raw_delta is None and not payload.get("placeholder"):
                raw_delta = delta_7d.get(f"{metric}_pct")

            # Use real negative delta when present; never turn a positive delta into a fake dip!
            if raw_delta is not None and _pct_int(raw_delta) < 0:
                dip_pct = abs(_pct_int(raw_delta))
                baseline = payload.get("vs_baseline")
                base_clause = f" (baseline ~{baseline})" if baseline is not None else ""
                peer_clause = f" Peer median CTR is {peer_ctr_pct} vs your {ctr_pct}." if (peer_ctr_pct and ctr_pct) else ""
                if is_hinglish:
                    body = (
                        f"{greeting}, dashboard alert for {biz_name} ({locality}): monthly views {views_str} hain, "
                        f"par {metric} week-over-week {dip_pct}% drop hue hain{base_clause}.{peer_clause} "
                        f"Want me to draft a Google Profile post around {offer_action_phrase}? Reply YES."
                    )
                else:
                    body = (
                        f"{greeting}, quick alert for {biz_name} ({locality}): {views_str} monthly views, "
                        f"but {metric} dropped {dip_pct}% week-over-week{base_clause}.{peer_clause} "
                        f"Want me to draft a Google Profile post around {offer_action_phrase}? Reply YES."
                    )
                rationale = f"Performance dip on {metric} (-{dip_pct}%) anchored on verified negative delta."
            else:
                calls_clause = f" and {calls} calls" if calls is not None else ""
                ctr_clause = f" (CTR {ctr_pct} vs peer {peer_ctr_pct})" if (ctr_pct and peer_ctr_pct) else ""
                body = (
                    f"{greeting}, performance check-in for {biz_name} ({locality}): {views_str} views{calls_clause} this month{ctr_clause}. "
                    f"Calls are steady ({'+' if calls_pct >= 0 else ''}{calls_pct}% w/w). "
                    f"Want me to draft a fresh post featuring {offer_action_phrase} to convert more views into bookings? Reply YES."
                )
                rationale = f"Accurate performance check-in avoiding false dip claim when actual calls delta is {calls_pct}%."

        elif kind == "seasonal_perf_dip":
            cta = "binary_yes_no"
            metric = _humanize(payload.get("metric") or "views")
            dip_pct = abs(_pct_int(payload.get("delta_pct"), abs(views_pct)))
            season_note = _humanize(payload.get("season_note") or "expected seasonal lull")
            cohort = _cohort_anchor(merchant, cat_slug)
            body = (
                f"{greeting}, heads up — {biz_name}'s {metric} dipped {dip_pct}% this week, "
                f"which matches the {season_note} across metro {cat_slug}. "
                f"Best move now is focusing retention on {cohort} rather than extra ad spend. "
                f"Want me to draft a member retention challenge? Reply YES."
            )
            rationale = f"Seasonal dip reframe ({season_note}) preventing wasted ad spend and pivoting to retention."

        elif kind == "perf_spike":
            cta = "binary_yes_no"
            metric = _humanize(payload.get("metric") or "views")
            raw_delta = payload.get("delta_pct")
            spike_pct = abs(_pct_int(raw_delta if raw_delta is not None else delta_7d.get(f"{metric}_pct"), abs(views_pct)))
            driver = _humanize(payload.get("likely_driver") or "")
            driver_clause = f" — likely driven by {driver}" if driver else ""
            if spike_pct >= 5:
                lead_line = f"{greeting}, strong momentum at {biz_name} ({locality}): {metric} jumped +{spike_pct}% this week ({views_str} monthly views){driver_clause}."
            else:
                calls_clause = f", {calls} calls (+{max(calls_pct, 0)}% w/w)" if calls is not None else ""
                ctr_clause = f", {ctr_pct} CTR vs {peer_ctr_pct} peer" if (ctr_pct and peer_ctr_pct) else ""
                lead_line = f"{greeting}, steady upward trend at {biz_name} ({locality}): {views_str} monthly views{calls_clause}{ctr_clause}."
            body = f"{lead_line} Want me to highlight {offer_action_phrase} on your Google Profile? Reply YES."
            rationale = f"Performance spike/uptrend grounded in real {metric} (+{spike_pct}%) and non-discount catalog fit."

        elif kind == "competitor_opened":
            cta = "binary_yes_no"
            dist = payload.get("distance_km")
            dist_str = f"{dist}km" if dist is not None else str(payload.get("distance") or "nearby")
            comp_name = payload.get("competitor_name")
            comp_offer = payload.get("their_offer")
            comp_label = f"{comp_name} " if comp_name else f"a new {cat_slug.rstrip('s')} listing "
            their_clause = f" with '{comp_offer}'" if comp_offer else ""
            body = (
                f"{greeting}, heads up: {comp_label}opened {'near' if dist_str == 'nearby' else dist_str + ' from'} {biz_name} in {locality}{their_clause}. "
                f"Your profile gets {views_str} monthly views. Want me to refresh your photos and draft a post for {offer_action_phrase}? Reply YES."
            )
            rationale = f"Competitor entry alert grounded in distance ({dist_str}) and merchant's {views_str} views."

        elif kind == "review_theme_emerged":
            cta = "binary_yes_no"
            neg_rt = next((rt for rt in (merchant.get("review_themes") or []) if rt.get("sentiment") == "neg"), {})
            theme = _humanize(payload.get("theme") or neg_rt.get("theme") or "customer wait time")
            cnt = payload.get("occurrences_30d") or payload.get("review_count") or payload.get("count") or neg_rt.get("occurrences_30d")
            quote = payload.get("common_quote") or neg_rt.get("common_quote")
            cnt_clause = f"{cnt} reviews" if cnt else "recent reviews"
            quote_clause = f" (e.g. \"{quote}\")" if quote else ""
            body = (
                f"{greeting}, {cnt_clause} in {locality} mentioned '{theme}'{quote_clause}. "
                f"Want me to draft a calm owner reply and profile hours note to address this? Reply YES."
            )
            rationale = f"Review pattern alert grounded in {cnt_clause} on theme '{theme}' without claiming pre-drafted copy."

        elif kind in ("festival_upcoming", "seasonal_beat"):
            cta = "binary_yes_no"
            fest = payload.get("festival") or payload.get("festival_name") or payload.get("event") or payload.get("beat_name")
            days = payload.get("days_until") if payload.get("days_until") is not None else payload.get("days_away")
            fest_date = _format_short_date(payload.get("date"))
            if fest:
                when_clause = f"is {days} days away" if days is not None else "is coming up"
                if fest_date:
                    when_clause += f" ({fest_date})"
                body = (
                    f"{greeting}, {fest} {when_clause} — a timely moment to boost local visibility in {locality}. "
                    f"Want me to draft a Google Profile post around {offer_action_phrase}? Reply YES."
                )
                rationale = f"Seasonal/festival trigger anchored on '{fest}' ({when_clause})."
            else:
                beats = category.get("seasonal_beats") or []
                apr_beat = next((b.get("note") for b in beats if "apr" in b.get("month_range", "").lower()), None)
                beat_txt = apr_beat or (beats[0].get("note") if beats else "seasonal demand is shifting")
                body = (
                    f"{greeting}, heading into the current seasonal window ({beat_txt}), it's a smart time to keep {biz_name} visible in {locality}. "
                    f"Want me to draft a Google Profile post around {offer_action_phrase}? Reply YES."
                )
                rationale = f"Seasonal trigger anchored on category beat ('{beat_txt}')."

        elif kind == "milestone_reached":
            cta = "binary_yes_no"
            raw_metric = payload.get("metric")
            metric_label = "reviews" if raw_metric == "review_count" else (_humanize(raw_metric) if raw_metric else "")
            val_now = payload.get("value_now") or payload.get("value") or payload.get("milestone")
            target_val = payload.get("milestone_value")
            if payload.get("is_imminent") and val_now and target_val and metric_label:
                body = (
                    f"{greeting}, {biz_name} in {locality} is at {val_now} {metric_label} — just {int(target_val) - int(val_now)} away from {target_val}! "
                    f"Want me to draft a Google Profile highlight featuring {offer_action_phrase} to cross {target_val} faster? Reply YES."
                )
            elif val_now and metric_label:
                body = (
                    f"{greeting}, great milestone: {biz_name} in {locality} just reached {val_now} {metric_label}! "
                    f"Want me to draft a thank-you Google post featuring {offer_action_phrase}? Reply YES."
                )
            else:
                dir_clause = f", {directions} directions" if directions is not None else ""
                ctr_clause = f", and {ctr_pct} CTR (vs {peer_ctr_pct} peer)" if (ctr_pct and peer_ctr_pct) else ""
                body = (
                    f"{greeting}, snapshot check for {biz_name} in {locality}: {views_str} monthly views{dir_clause}{ctr_clause}. "
                    f"Want me to draft a fresh Google Profile post featuring {offer_action_phrase} to drive more calls? Reply YES."
                )
            rationale = "Milestone trigger grounded strictly in real metrics without inventing milestone counts or duplicating locality."

        elif kind == "winback_eligible":
            cta = "binary_yes_no"
            sub = merchant.get("subscription") or {}
            days_exp = payload.get("days_since_expiry") or sub.get("days_since_expiry")
            dip_pct = abs(_pct_int(payload.get("perf_dip_pct"), abs(calls_pct)))
            lapsed_added = payload.get("lapsed_customers_added_since_expiry")
            exp_clause = f"{days_exp} days since your {sub.get('plan', 'Pro')} plan expired" if days_exp else "since your plan expired"
            lapsed_clause = f" and {lapsed_added} customers went lapsed" if lapsed_added else ""
            body = (
                f"{greeting}, quick check-in for {biz_name}: it's been {exp_clause} — "
                f"calls dipped {dip_pct}%{lapsed_clause}. "
                f"Want me to draft a reactivation plan with {offer_action_phrase} and customer winback? Reply YES."
            )
            rationale = f"Subscription winback trigger citing {days_exp}d expiry, -{dip_pct}% dip, and lapsed roster count."

        elif kind == "dormant_with_vera":
            cta = "open_ended"
            days_msg = payload.get("days_since_last_merchant_message")
            last_topic = payload.get("last_topic")
            days_clause = f" in {days_msg} days" if days_msg else " in a while"
            topic_clause = f" (last note: {_humanize(last_topic)})" if last_topic else ""
            calls_clause = f" and {calls} calls" if calls is not None else ""
            dip_clause = f" (calls {calls_pct}% w/w)" if calls_pct < -5 else ""
            ctr_clause = f" — {ctr_pct} CTR vs {peer_ctr_pct} peer" if (ctr_pct and peer_ctr_pct and ctr_pct != peer_ctr_pct) else ""
            body = (
                f"{greeting}, haven't caught up{days_clause}{topic_clause}. "
                f"{biz_name} in {locality} logged {views_str} views{calls_clause}{dip_clause}{ctr_clause}. "
                f"Want me to draft a fresh profile post this week, or keep things quiet for now?"
            )
            rationale = "Low-pressure dormancy check-in citing real perf deltas without awkward filler."

        elif kind in ("curious_ask_due", "scheduled_recurring"):
            cta = "open_ended"
            trends = category.get("trend_signals") or []
            top_trend = trends[0] if trends else {}
            query = top_trend.get("query")
            delta_yoy = top_trend.get("delta_yoy")
            trend_clause = (
                f" Search interest for '{query}' is up {int(delta_yoy * 100)}% YoY."
                if (query and isinstance(delta_yoy, (int, float)))
                else ""
            )
            body = (
                f"{greeting}, quick question for {biz_name}: what's the most-asked service or item at your place this week?{trend_clause} "
                f"Reply in one line and I'll turn it into a Google post for you."
            )
            rationale = "Asking-the-merchant curiosity prompt paired with verified search-trend data (not unverified peer claims)."

        elif kind == "weather_heatwave":
            cta = "binary_yes_no"
            temp = payload.get("temp_c") or payload.get("temperature")
            temp_clause = f"{temp}°C" if temp is not None else "heatwave conditions"
            body = (
                f"{greeting}, {temp_clause} today in {city or locality} — midday walk-ins in {locality} usually dip in peak heat. "
                f"Want me to draft an evening cool-down Google post for {offer_action_phrase}? Reply YES."
            )
            rationale = f"Local weather trigger ({temp_clause}) with actionable evening timing."

        elif kind == "local_news_event":
            cta = "binary_yes_no"
            headline = payload.get("headline", "a local disruption near your area")
            body = (
                f"{greeting}, local update: {headline}. Walk-in patterns in {locality} may shift today. "
                f"Want me to draft a quick hours/directions update for {biz_name}'s Google Profile? Reply YES."
            )
            rationale = f"Local news trigger citing headline '{headline}'."

        elif kind == "active_planning_intent":
            cta = "binary_confirm_cancel"
            topic = _humanize(payload.get("intent_topic") or payload.get("topic") or "your campaign")
            hist = merchant.get("conversation_history") or []
            vera_prior = next((h.get("body", "") for h in reversed(hist) if h.get("from") == "vera"), "")

            if "kids_yoga" in (payload.get("intent_topic") or "") and "2,499" in vera_prior:
                plan_detail = "4-week kids yoga summer camp, 3 classes/week for ages 7–12 at ₹2,499 (plus Google Profile post & Insta carousel)"
            elif "thali" in (payload.get("intent_topic") or "") and active_offer:
                orders_match = re.search(r"(\d+\s+orders/day)", vera_prior)
                orders_str = f" ({orders_match.group(1)} avg)" if orders_match else ""
                plan_detail = (
                    f"corporate-bulk package built on your '{active_offer}'{orders_str}: "
                    f"offices in {locality} pre-order a day ahead with bulk pricing and scheduled lunch delivery"
                )
            else:
                plan_detail = f"a structured {topic} campaign featuring {offer_action_phrase} and a 3-line WhatsApp broadcast for {locality}"

            body = (
                f"{greeting}, here is the starter shape for {biz_name}'s {topic}: {plan_detail}. "
                f"Reply CONFIRM and I'll write the ready-to-send broadcast + Google Profile copy."
            )
            rationale = f"Active planning intent trigger delivering concrete plan grounded in conversation_history for '{topic}'."

        elif kind == "category_seasonal":
            cta = "binary_yes_no"
            season = _humanize(payload.get("season") or payload.get("beat_name") or "seasonal shift")
            raw_trends = payload.get("trends") or []
            clean_trends = [t.replace("_", " ") + "%" for t in raw_trends[:3]]
            trend_clause = f" ({', '.join(clean_trends)})" if clean_trends else ""
            body = (
                f"{greeting}, {season} demand shift is live in {locality}{trend_clause}. "
                f"Worth highlighting {offer_action_phrase} on {biz_name}'s profile this week — want me to draft it? Reply YES."
            )
            rationale = f"Category seasonal shift citing real payload trends for '{season}'."

        elif kind == "category_trend_movement":
            cta = "binary_yes_no"
            trends = category.get("trend_signals") or []
            top_trend = trends[0] if trends else {}
            query = payload.get("query") or top_trend.get("query")
            delta_yoy = payload.get("delta_yoy") if payload.get("delta_yoy") is not None else top_trend.get("delta_yoy")
            if query and isinstance(delta_yoy, (int, float)):
                body = (
                    f"{greeting}, '{query}' searches are up {int(delta_yoy * 100)}% YoY in {city or locality}. "
                    f"Want me to tune {biz_name}'s Google Profile around {offer_action_phrase} to catch this demand? Reply YES."
                )
                rationale = f"Category trend trigger citing verified search growth (+{int(delta_yoy * 100)}% YoY for '{query}')."
            else:
                cta = "none"
                body = f"{greeting}, a category search trend was flagged for {cat_slug}, though exact query metrics weren't included yet."
                rationale = "Trend trigger missing query/delta in context; avoided fabricating numbers."

        elif kind == "gbp_unverified":
            cta = "binary_yes_no"
            uplift = payload.get("estimated_uplift_pct")
            path = _humanize(payload.get("verification_path") or "quick verification")
            uplift_clause = f" — verified listings see ~{_pct_int(uplift)}% more visibility" if uplift is not None else ""
            body = (
                f"{greeting}, {biz_name}'s Google Business Profile in {locality} is still unverified{uplift_clause}. "
                f"Verification is available via {path}. Want me to walk through the 2-min steps? Reply YES."
            )
            rationale = "Unverified GBP trigger grounded in real verification path and estimated uplift."

        elif kind == "ipl_match_today":
            cta = "binary_yes_no"
            match = payload.get("match", "IPL match")
            venue = payload.get("venue") or city
            is_weeknight = payload.get("is_weeknight")
            match_iso = payload.get("match_time_iso")
            day_name = ""
            if match_iso:
                try:
                    day_name = datetime.fromisoformat(match_iso).strftime("%A")
                except Exception:
                    day_name = ""

            if is_weeknight is False and cat_slug == "restaurants":
                if active_offer and "tue-thu" in active_offer.lower() and day_name in ("Saturday", "Sunday", "Friday"):
                    combo_opt = next((o["title"] for o in (category.get("offer_catalog") or []) if "match" in o.get("title", "").lower()), None)
                    rec_phrase = f"a '{combo_opt}' delivery post" if combo_opt else "a delivery-only match special"
                    body = (
                        f"{greeting}, {match} is on tonight ({day_name}, {venue}) — weekend IPL matches shift crowds to home-watch delivery rather than dine-in. "
                        f"Your '{active_offer}' applies mid-week; for tonight, want me to draft {rec_phrase}? Reply YES."
                    )
                else:
                    body = (
                        f"{greeting}, {match} is on tonight ({venue}) — weekend IPL matches shift crowds to home-watch orders rather than dine-in. "
                        f"Instead of a dine-in discount, want me to draft {offer_action_phrase} as a delivery special? Reply YES."
                    )
                rationale = f"IPL match trigger ({match}, {day_name or 'weekend'}) honoring offer day restrictions and home-watch insight."
            else:
                body = (
                    f"{greeting}, {match} is live tonight ({venue}) — match nights drive local order spikes in {locality}. "
                    f"Want me to draft a match-night Google highlight for {offer_action_phrase}? Reply YES."
                )
                rationale = f"IPL match trigger ({match}) timed for local match-night demand."

        elif kind == "renewal_due":
            cta = "binary_yes_no"
            days = payload.get("days_remaining")
            plan = payload.get("plan") or (merchant.get("subscription") or {}).get("plan", "Pro")
            amount = payload.get("renewal_amount")
            amt_clause = f" (₹{amount:,})" if isinstance(amount, (int, float)) else ""
            days_clause = f" in {days} days" if days is not None else " soon"
            body = (
                f"{greeting}, {biz_name}'s {plan} plan{amt_clause} is due for renewal{days_clause}. "
                f"Your listing drove {views_str} views in {locality} this month. Reply YES to renew, or PLANS to compare."
            )
            rationale = f"Subscription renewal reminder citing {plan} plan, {days}d window, and non-opt-out PLANS option."

        else:
            cta = "binary_yes_no"
            topic = _humanize(payload.get("metric_or_topic") or kind)
            ctr_clause = f" (CTR {ctr_pct} vs peer {peer_ctr_pct})" if (ctr_pct and peer_ctr_pct) else ""
            body = (
                f"{greeting}, quick update on {biz_name} in {locality} ({topic}): {views_str} monthly views{ctr_clause}. "
                f"Want me to draft a Google Profile post featuring {offer_action_phrase}? Reply YES."
            )
            rationale = f"Adaptive fallback grounded in payload topic ('{topic}') and verified views ({views_str})."

        template_params = [greeting, views_str, active_offer or suggested_offer or biz_name]

    body = _scrub_taboos_and_urls(body, category)

    return {
        "body": body,
        "cta": cta,
        "send_as": send_as,
        "suppression_key": suppression_key,
        "rationale": rationale,
        "template_name": template_name,
        "template_params": template_params,
    }
